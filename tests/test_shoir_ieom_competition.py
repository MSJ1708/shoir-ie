"""Independent checks for IEOM 2027 research/supply-chain/simulation helpers."""
from __future__ import annotations

import io
import json
import zipfile

import pandas as pd
import pytest
from pptx import Presentation
from pptx.util import Inches

from shoir_ieom_competition import (
    analyze_inventory_movements,
    analyze_purchase_orders,
    analyze_stockout_events,
    assess_competition_readiness,
    build_poster_exports,
    build_simul8_companion_bundle,
    calculate_reorder_policy,
    optimize_multi_period_inventory,
    poster_readiness,
    validate_simul8_output_import,
)


def test_inventory_reconstruction_preserves_item_location_units_and_flags_negative_stock():
    source = pd.DataFrame([
        {"movement_id":"M1","item_id":"A","event_date":"2026-01-01","event_type":"OPENING_BALANCE","quantity":10,"unit":"each","location":"L1"},
        {"movement_id":"M2","item_id":"A","event_date":"2026-01-02","event_type":"ISSUE","quantity":8,"unit":"each","location":"L1"},
        {"movement_id":"M3","item_id":"A","event_date":"2026-01-02","event_type":"RECEIPT","quantity":3,"unit":"each","location":"L1"},
        {"movement_id":"M4","item_id":"B","event_date":"2026-01-02","event_type":"ISSUE","quantity":2,"unit":"box","location":"L2"},
    ])
    original = source.copy(deep=True)
    result = analyze_inventory_movements(source)
    assert result["status"] == "RECONSTRUCTED_WITH_WARNINGS"
    summary = result["item_location_summary"].set_index("item_id")
    assert summary.loc["A", "ending_on_hand"] == pytest.approx(5)
    assert summary.loc["A", "opening_balance_present"]
    assert summary.loc["B", "ending_on_hand"] == pytest.approx(-2)
    assert summary.loc["B", "negative_balance_events"] == 1
    assert any("No OPENING_BALANCE" in warning for warning in result["warning"])
    pd.testing.assert_frame_equal(source, original)


def test_inventory_reconstruction_rejects_duplicate_opening_balance_and_unknown_event():
    rows = [
        {"movement_id":"M1","item_id":"A","event_date":"2026-01-01","event_type":"OPENING_BALANCE","quantity":5,"unit":"each","location":"L1"},
        {"movement_id":"M2","item_id":"A","event_date":"2026-01-02","event_type":"OPENING_BALANCE","quantity":2,"unit":"each","location":"L1"},
    ]
    with pytest.raises(ValueError, match="Multiple OPENING_BALANCE"):
        analyze_inventory_movements(pd.DataFrame(rows))
    rows[1]["event_type"] = "UNKNOWN"
    with pytest.raises(ValueError, match="Unsupported event_type"):
        analyze_inventory_movements(pd.DataFrame(rows))


def test_purchase_order_lead_time_and_blank_open_order_dates():
    frame = pd.DataFrame([
        {"po_id":"P1","item_id":"A","supplier_id":"S1","order_date":"2026-01-01","order_quantity":10,"unit":"each","requested_delivery_date":"2026-01-05","actual_delivery_date":"2026-01-06"},
        {"po_id":"P2","item_id":"A","supplier_id":"S1","order_date":"2026-01-10","order_quantity":5,"unit":"each","requested_delivery_date":"2026-01-15","actual_delivery_date":""},
    ])
    result = analyze_purchase_orders(frame)
    assert result["status"] == "DELIVERY_METRICS_COMPUTED"
    assert result["summary"]["orders"] == 2
    assert result["summary"]["delivered_orders"] == 1
    assert result["summary"]["mean_actual_lead_time_days"] == pytest.approx(5)
    assert result["summary"]["on_time_delivery_pct_of_delivered"] == pytest.approx(0)
    assert pd.isna(result["purchase_orders"].iloc[1]["actual_delivery_date"])


def test_stockout_analysis_reports_fill_and_does_not_double_count_backorder_or_lost_demand():
    frame = pd.DataFrame([
        {"event_id":"E1","item_id":"A","location":"L1","event_start":"2026-02-01T08:00:00","event_end":"2026-02-01T14:00:00","requested_quantity":20,"fulfilled_quantity":15,"backorder_quantity":4,"lost_demand_quantity":1,"unit":"each"},
    ])
    result = analyze_stockout_events(frame)
    assert result["summary"]["fill_rate_pct"] == pytest.approx(75)
    assert result["summary"]["unfulfilled_quantity"] == pytest.approx(5)
    assert result["summary"]["backorder_quantity_recorded"] == pytest.approx(4)
    assert result["summary"]["lost_demand_quantity_recorded"] == pytest.approx(1)
    assert result["summary"]["mean_event_duration_hours"] == pytest.approx(6)


def test_reorder_policy_uses_stated_lead_time_and_review_period_uncertainty():
    result = calculate_reorder_policy(
        mean_daily_demand=5, std_daily_demand=2, mean_lead_time_days=4,
        quantity_unit="each",
        std_lead_time_days=1, review_period_days=1, service_level=0.95,
    )
    assert result["status"] == "CALCULATED_NORMAL_APPROXIMATION"
    assert result["protection_period_days"] == pytest.approx(5)
    assert result["demand_during_protection_period_std"] == pytest.approx((45) ** 0.5)
    assert result["reorder_point_units"] == pytest.approx(25 + 1.6448536269514722 * (45 ** 0.5))
    with pytest.raises(ValueError, match="service_level"):
        calculate_reorder_policy(mean_daily_demand=5, std_daily_demand=2, mean_lead_time_days=4, quantity_unit="each", service_level=1.0)


def test_multi_period_inventory_milp_reconciles_orders_receipts_and_backlog():
    result = optimize_multi_period_inventory(
        [5, 5, 5],
        initial_inventory=5,
        purchase_cost_per_unit=2,
        holding_cost_per_unit_period=1,
        shortage_cost_per_unit_period=100,
        supplier_capacity_per_period=10,
        lead_time_periods=1,
        minimum_order_quantity=5,
        order_multiple=5,
        allow_backorders=False,
    )
    assert result["status"] == "OPTIMAL"
    assert result["solver_status"] == "OPTIMAL"
    assert result["optimality_proven"]
    assert result["independent_feasibility_check"]
    assert result["orders_total"] == pytest.approx(10)
    assert result["ending_backorder"] == pytest.approx(0)
    assert result["objective_cost"] == pytest.approx(20)
    assert result["plan"]["Receipts available"].tolist() == pytest.approx([0, result["plan"].iloc[0]["Orders placed"], result["plan"].iloc[1]["Orders placed"]])
    assert result["max_constraint_violation"] <= 1e-6
    assert result["max_variable_bound_violation"] <= 1e-6


def test_multi_period_inventory_reports_infeasible_budget_and_rejects_bad_inputs():
    result = optimize_multi_period_inventory(
        [5], initial_inventory=0, purchase_cost_per_unit=2,
        holding_cost_per_unit_period=1, shortage_cost_per_unit_period=100,
        supplier_capacity_per_period=10, total_budget=1, allow_backorders=False,
    )
    assert result["status"] == "INFEASIBLE"
    assert not result["optimality_proven"]
    with pytest.raises(ValueError, match="must have 2 values"):
        optimize_multi_period_inventory(
            [1, 2], initial_inventory=0, purchase_cost_per_unit=[1],
            holding_cost_per_unit_period=1, shortage_cost_per_unit_period=1,
            supplier_capacity_per_period=2,
        )


def test_simul8_companion_is_not_a_native_model_and_keeps_approval_not_requested():
    raw = build_simul8_companion_bundle()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = archive.namelist()
        assert "model_specification.json" in names
        assert "templates/activities.csv" in names
        assert "templates/simul8_outputs_import_template.csv" in names
        assert not any(name.lower().endswith(".s8") for name in names)
        spec = json.loads(archive.read("model_specification.json"))
        assert spec["native_shoir_simulation_approval_status"] == "NOT_REQUESTED"
        assert spec["native_shoir_simulation_may_replace_simul8"] is False
        assert "not a native Simul8 project" in spec["file_format_note"]
        readme = archive.read("README.txt").decode()
        assert "Do not copy SHOIR-IE native simulator outputs" in readme
        assert "email" not in readme.lower()


def test_simul8_output_import_checks_schema_and_uniqueness_but_not_authenticity():
    frame = pd.DataFrame([{
        "run_id":"R1","scenario_id":"BASE","replication":1,"metric_name":"Throughput",
        "metric_value":10.5,"unit":"units/hour","simul8_version":"v1",
    }])
    report = validate_simul8_output_import(frame)
    assert report["status"] == "STRUCTURE_VALIDATED_ONLY"
    assert report["provenance"] == "EXTERNAL_SIMUL8_OUTPUT_USER_SUPPLIED"
    assert "does not authenticate" in report["warning"]
    duplicate = pd.concat([frame, frame], ignore_index=True)
    with pytest.raises(ValueError, match="Duplicate"):
        validate_simul8_output_import(duplicate)


def test_competition_readiness_does_not_mark_synthetic_data_as_real_research():
    report = assess_competition_readiness({
        "title":"Illustrative study","problem_statement":"Synthetic only",
        "data_provenance":"SYNTHETIC","student_first_author":True,
        "student_primary_researcher":True,
    })
    assert report["daikin"]["status"] == "GAPS_REMAIN"
    assert any("Genuine research dataset" in item for item in report["daikin"]["gaps"])
    assert any("Real-life institutional" in item for item in report["supply_chain"]["gaps"])
    assert report["simulation"]["native_shoir_approval_status"] == "NOT_REQUESTED"
    assert "do not authenticate data" in report["integrity_note"]


def test_poster_export_is_30x40_portrait_and_prominently_marked_as_draft():
    project = {
        "title":"Inventory replenishment research",
        "authors_affiliation":"Undergraduate researcher | University",
        "overview":"Research overview",
        "objectives":"Objective 1",
        "methodology":"Method description",
        "results_summary":"No verified results yet",
        "conclusion":"Conclusion pending",
        "limitations":"Limitations documented",
        "references":"Verified references pending",
        "validation_evidence":"",
        "validation_completed":False,
        "data_provenance":"SYNTHETIC",
        "chart_title":"Monthly issues",
        "chart_series_label":"Units",
        "chart_labels":["January","February","March"],
        "chart_values":[12,15,11],
        "chart_unit":"units",
        "chart_source":"Uploaded synthetic fixture; illustrative only",
    }
    assert poster_readiness(project)["status"] == "DRAFT_ONLY"
    exports = build_poster_exports(project)
    presentation = Presentation(io.BytesIO(exports["pptx"]))
    assert presentation.slide_width == Inches(30)
    assert presentation.slide_height == Inches(40)
    assert any(shape.has_chart for shape in presentation.slides[0].shapes)
    assert exports["pdf"].startswith(b"%PDF-")
    assert exports["readiness"]["status"] == "DRAFT_ONLY"
    # Visible draft banner is part of both authored artifacts.
    assert b"DRAFT" in exports["pdf"]
