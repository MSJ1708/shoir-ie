"""Synthetic end-to-end acceptance of the customer Supply Chain workbench."""
from __future__ import annotations

import hashlib
import io
import json
import zipfile

import pandas as pd
import pytest
from openpyxl import load_workbook

from shoir_ieom_competition import (
    analyze_inventory_movements,
    analyze_purchase_orders,
    analyze_stockout_events,
    calculate_reorder_policy,
)
from shoir_research_data import safe_csv_bytes
from shoir_supply_chain_advanced import (
    analyze_abc_xyz,
    calculate_economic_order_quantity,
    calculate_inventory_turnover,
    optimize_multi_period_network,
)
from shoir_supply_chain_workbench import (
    _build_input_evidence_zip,
    _load_table,
    build_network_scenario_comparison,
    build_supply_chain_evidence_bundle,
    read_supply_chain_upload,
    safe_xlsx_bytes,
)
from shoir_validation_center import validate_time_phased_network_solution
from workspace_persistence import load_user_workspace, save_user_workspace


class Upload:
    def __init__(self, name: str, raw: bytes):
        self.name = name
        self._raw = raw

    def getvalue(self) -> bytes:
        return self._raw


def _csv_upload(name: str, records: list[dict[str, object]]) -> tuple[pd.DataFrame, bytes]:
    raw = pd.DataFrame(records).to_csv(index=False).encode("utf-8")
    return read_supply_chain_upload(Upload(name, raw))


def test_synthetic_supply_chain_workflow_import_analyze_compare_persist_reload_export(
    tmp_path,
):
    movement_records = [
        {"movement_id": "M1", "item_id": "0010", "event_date": "2026-01-01", "event_type": "OPENING_BALANCE", "quantity": 10, "unit": "each", "location": "L1"},
        {"movement_id": "M2", "item_id": "0010", "event_date": "2026-01-02", "event_type": "RECEIPT", "quantity": 5, "unit": "each", "location": "L1"},
        {"movement_id": "M3", "item_id": "0010", "event_date": "2026-01-03", "event_type": "ISSUE", "quantity": 2, "unit": "each", "location": "L1"},
        {"movement_id": "M4", "transfer_id": "T1", "item_id": "0010", "event_date": "2026-01-04", "event_type": "TRANSFER_OUT", "quantity": 3, "unit": "each", "location": "L1"},
        {"movement_id": "M5", "transfer_id": "T1", "item_id": "0010", "event_date": "2026-01-05", "event_type": "TRANSFER_IN", "quantity": 3, "unit": "each", "location": "L2"},
        {"movement_id": "M6", "item_id": "0010", "event_date": "2026-01-06", "event_type": "ADJUSTMENT_IN", "quantity": 1, "unit": "each", "location": "L1"},
        {"movement_id": "M7", "item_id": "0010", "event_date": "2026-01-07", "event_type": "ADJUSTMENT_OUT", "quantity": 2, "unit": "each", "location": "L1"},
        {"movement_id": "M8", "item_id": "0010", "event_date": "2026-01-08", "event_type": "RETURN", "quantity": 4, "unit": "each", "location": "L1"},
        {"movement_id": "M9", "item_id": "0007", "event_date": "2026-01-01", "event_type": "OPENING_BALANCE", "quantity": 5, "unit": "each", "location": "L1"},
        {"movement_id": "M10", "item_id": "0007", "event_date": "2026-01-02", "event_type": "RECEIPT", "quantity": 2, "unit": "each", "location": "L1"},
        {"movement_id": "M11", "item_id": "0007", "event_date": "2026-01-03", "event_type": "ISSUE", "quantity": 1, "unit": "each", "location": "L1"},
    ]
    movement_frame, movement_raw = _csv_upload("movements.csv", movement_records)
    movement_result = analyze_inventory_movements(movement_frame)
    movement_table = movement_result["item_location_summary"]
    movement_balances = movement_table.set_index(["item_id", "location"])["ending_on_hand"]
    assert movement_balances[("0010", "L1")] == 13
    assert movement_balances[("0010", "L2")] == 3
    assert movement_balances[("0007", "L1")] == 6
    assert movement_table["ending_on_hand"].sum() == 22

    po_records = [
        {"po_id": "P1", "item_id": "0010", "supplier_id": "S1", "order_date": "2026-01-01", "order_quantity": 10, "unit": "each", "requested_delivery_date": "2026-01-05", "actual_delivery_date": "2026-01-06", "received_quantity": 6, "unit_purchase_price": 2.5, "currency": "SAR"},
        {"po_id": "P2", "item_id": "0007", "supplier_id": "S2", "order_date": "2026-01-02", "order_quantity": 8, "unit": "each", "requested_delivery_date": "2026-01-07", "actual_delivery_date": "2026-01-07", "received_quantity": 8, "unit_purchase_price": 3, "currency": "SAR"},
        {"po_id": "P3", "item_id": "0020", "supplier_id": "S1", "order_date": "2026-01-03", "order_quantity": 20, "unit": "kg", "requested_delivery_date": "2026-01-10", "actual_delivery_date": "", "received_quantity": "", "unit_purchase_price": 4, "currency": "SAR"},
    ]
    po_frame, po_raw = _csv_upload("purchase_orders.csv", po_records)
    po_result = analyze_purchase_orders(po_frame)
    assert po_result["summary"]["delivered_orders"] == 2
    assert po_result["summary"]["open_orders"] == 1
    assert po_result["summary"]["on_time_delivery_pct_of_delivered"] == 50
    assert po_result["purchase_orders"]["receipt_status"].tolist() == [
        "PARTIAL", "COMPLETE", "RECEIPT_QUANTITY_UNKNOWN"
    ]
    assert po_result["summary"]["ordered_quantity"] is None
    po_unit_rows = {row["unit"]: row for row in po_result["summary"]["quantity_by_unit"]}
    assert po_unit_rows["each"]["received_quantity_recorded"] == 14
    assert po_unit_rows["kg"]["received_quantity_recorded"] is None

    stockout_records = [
        {"event_id": "E1", "item_id": "0010", "location": "L1", "event_start": "2026-01-09", "requested_quantity": 10, "fulfilled_quantity": 6, "backorder_quantity": 3, "lost_demand_quantity": 1, "unit": "each"},
        {"event_id": "E2", "item_id": "0020", "location": "L2", "event_start": "2026-01-10", "requested_quantity": 5, "fulfilled_quantity": 2, "backorder_quantity": 2, "lost_demand_quantity": 1, "unit": "kg"},
    ]
    stockout_frame, stockout_raw = _csv_upload("stockouts.csv", stockout_records)
    stockout_result = analyze_stockout_events(stockout_frame)
    assert stockout_result["summary"]["requested_quantity"] is None
    assert {
        row["unit"]: row["fill_rate_pct"]
        for row in stockout_result["summary"]["quantity_by_unit"]
    } == {"each": 60, "kg": 40}

    demand_records = []
    for scenario_id, a_period_two, b_period_two in (
        ("base", 8, 3),
        ("stress", 12, 4),
    ):
        for sku, location, p1, p2, opening, storage in (
            ("0010", "L1", 5, a_period_two, 5, 20),
            ("0007", "L2", 2, b_period_two, 2, 10),
        ):
            for period, qty in ((1, p1), (2, p2)):
                demand_records.append({
                    "sku": sku, "location": location, "period": period,
                    "scenario_id": scenario_id, "cost_currency": "SAR",
                    "unit": "each", "demand_qty": qty,
                    "initial_inventory": opening, "holding_cost_per_unit": 1,
                    "shortage_penalty_per_unit": 100, "service_level": 1,
                    "storage_capacity_units": storage,
                })
    lane_records = [
        {"sku": "0010", "location": "L1", "supplier_id": "S1", "unit": "each", "currency": "SAR", "unit_cost": 2, "lead_time_periods": 1, "supplier_capacity_per_period": 20, "minimum_order_quantity": 4, "order_multiple": 2},
        {"sku": "0007", "location": "L2", "supplier_id": "S2", "unit": "each", "currency": "SAR", "unit_cost": 3, "lead_time_periods": 1, "supplier_capacity_per_period": 10, "minimum_order_quantity": 3, "order_multiple": 1},
    ]
    demand_frame, demand_raw = _csv_upload("demand.csv", demand_records)
    lane_frame, lane_raw = _csv_upload("supplier_lanes.csv", lane_records)
    base_result = optimize_multi_period_network(
        demand_frame, lane_frame, scenario_id="base", total_budget=40
    )
    stress_result = optimize_multi_period_network(
        demand_frame, lane_frame, scenario_id="stress", total_budget=40
    )
    assert base_result["status"] == stress_result["status"] == "OPTIMAL"
    assert base_result["objective_value"] == pytest.approx(25)
    assert stress_result["objective_value"] == pytest.approx(36)
    assert base_result["orders"].set_index("sku")["order_quantity"].to_dict() == {
        "0007": 3.0, "0010": 8.0
    }
    for scenario_id, result in (("base", base_result), ("stress", stress_result)):
        report = validate_time_phased_network_solution(
            demand_frame, lane_frame, result, scenario_id=scenario_id,
            total_budget=40,
        )
        assert report["status"] == "REQUIRES_REVIEW"
        assert report["counts"]["failed"] == 0
    scenarios = build_network_scenario_comparison({
        "base": base_result,
        "stress": stress_result,
    }).set_index("scenario_id")
    assert scenarios["total_cost"].to_dict() == {"base": 25.0, "stress": 36.0}

    abc_records = [
        {"item_id": item, "period": period, "demand_qty": quantity,
         "unit_cost": cost, "unit": "each", "currency": "SAR"}
        for item, quantities, cost in (
            ("0010", (100, 100, 100), 2),
            ("0007", (10, 12, 8), 1),
            ("0030", (1, 8, 1), 1),
        )
        for period, quantity in zip(("P1", "P2", "P3"), quantities)
    ]
    abc_frame, abc_raw = _csv_upload("abc_xyz.csv", abc_records)
    abc_result = analyze_abc_xyz(
        abc_frame, item_column="item_id", period_column="period",
        quantity_column="demand_qty", unit_cost_column="unit_cost",
    )
    abc = abc_result["classification"].set_index("item_id")
    assert abc.loc["0010", "ABC_XYZ"] == "A-X"
    assert abc.loc["0007", "ABC_XYZ"] == "B-X"
    assert abc.loc["0030", "ABC_XYZ"] == "C-Z"
    assert abc.loc["0010", "annual_usage_value"] == 600

    reorder = calculate_reorder_policy(
        mean_daily_demand=10, std_daily_demand=2, mean_lead_time_days=5,
        std_lead_time_days=1, review_period_days=2, service_level=0.95,
        quantity_unit="each",
    )
    expected_safety_stock = 1.6448536269514722 * (128 ** 0.5)
    assert reorder["expected_protection_period_demand"] == 70
    assert reorder["safety_stock_units"] == pytest.approx(expected_safety_stock)
    assert reorder["reorder_point_units"] == pytest.approx(70 + expected_safety_stock)

    eoq = calculate_economic_order_quantity(
        annual_demand_units=12000, order_cost_per_order=50,
        annual_holding_cost_per_unit=2, cost_currency="SAR",
        quantity_unit="each", working_days_per_year=240,
        supplier_lead_time_days=5, safety_stock_units=20,
        minimum_order_quantity=300, order_multiple=50,
    )
    assert eoq["eoq_unrounded_units"] == pytest.approx(600000 ** 0.5)
    assert eoq["recommended_order_quantity_scenario"] == 800
    assert eoq["reorder_point_units"] == 270
    assert eoq["annual_relevant_cost_excluding_purchase_spend"] == 1590

    turnover_frame, turnover_raw = _csv_upload("turnover.csv", [{
        "item_id": "0010", "location": "L1", "currency": "SAR",
        "period_id": "2026-Q1", "beginning_inventory_value": 1000,
        "ending_inventory_value": 1500, "cogs_value": 5000, "period_days": 90,
    }])
    turnover = calculate_inventory_turnover(turnover_frame)["records"].iloc[0]
    assert turnover["inventory_turnover_ratio"] == 4
    assert turnover["days_inventory_on_hand"] == 22.5

    artifacts = {
        "inventory_movements": {
            "label": "Synthetic inventory ledger",
            "table_json": movement_table.to_json(orient="split", date_format="iso"),
            "summary": movement_result["item_location_summary"].to_dict(orient="records"),
            "source_file_name": "movements.csv",
            "source_sha256": hashlib.sha256(movement_raw).hexdigest(),
            "provenance": "SYNTHETIC",
        },
        "procurement": {
            "label": "Synthetic procurement",
            "table_json": po_result["purchase_orders"].to_json(orient="split", date_format="iso"),
            "summary": po_result["summary"],
            "source_sha256": hashlib.sha256(po_raw).hexdigest(),
        },
        "stockouts": {
            "label": "Synthetic stockout events",
            "table_json": stockout_result["events"].to_json(orient="split", date_format="iso"),
            "summary": stockout_result["summary"],
            "source_sha256": hashlib.sha256(stockout_raw).hexdigest(),
        },
        "abc_xyz": {
            "label": "Synthetic ABC/XYZ",
            "table_json": abc_result["classification"].to_json(orient="split", date_format="iso"),
            "summary": {"status": abc_result["status"], "currency": abc_result["currency"]},
            "source_sha256": hashlib.sha256(abc_raw).hexdigest(),
        },
    }
    artifacts["network_base"] = {
        "label": "Base network plan",
        "table_json": base_result["orders"].to_json(orient="split"),
        "summary": {
            "status": base_result["status"],
            "objective_value": base_result["objective_value"],
            "cost_components": base_result["cost_components"],
        },
        "source_sha256": "network-inputs-retained-in-separate-evidence-bundle",
    }
    artifacts["network_stress"] = {
        "label": "Stress network plan",
        "table_json": stress_result["orders"].to_json(orient="split"),
        "summary": {
            "status": stress_result["status"],
            "objective_value": stress_result["objective_value"],
            "cost_components": stress_result["cost_components"],
        },
        "source_sha256": "network-inputs-retained-in-separate-evidence-bundle",
    }
    workspace = {
        "shoir_supply_chain_analysis_artifacts": artifacts,
        "shoir_supply_chain_network_scenarios": {
            "base": base_result,
            "stress": stress_result,
        },
    }
    db_path = str(tmp_path / "supply-chain-workspace.sqlite")
    assert save_user_workspace("synthetic-owner", workspace, db_path)
    restored = {}
    assert load_user_workspace("synthetic-owner", restored, db_path)

    restored_inventory = _load_table(
        restored["shoir_supply_chain_analysis_artifacts"]["inventory_movements"]
    )
    assert restored_inventory.set_index(["item_id", "location"]).loc[("0010", "L1"), "ending_on_hand"] == 13
    reproduced = analyze_inventory_movements(movement_frame)["item_location_summary"]
    pd.testing.assert_frame_equal(
        restored_inventory.reset_index(drop=True),
        reproduced.reset_index(drop=True),
        check_dtype=False,
    )

    export = safe_xlsx_bytes(restored_inventory, "Inventory")
    workbook = load_workbook(io.BytesIO(export), data_only=False)
    sheet = workbook["Inventory"]
    assert sheet.max_row == len(restored_inventory) + 1
    assert [cell.value for cell in sheet[1]] == list(restored_inventory.columns)
    item_column = list(restored_inventory.columns).index("item_id") + 1
    assert {sheet.cell(row=row, column=item_column).value for row in range(2, sheet.max_row + 1)} == {"0010", "0007"}

    network_inputs = _build_input_evidence_zip(
        [("demand/demand.csv", demand_raw), ("supplier_lanes/lanes.csv", lane_raw)],
        {"scenario_ids": ["base", "stress"], "currency": "SAR", "quantity_unit": "each"},
    )
    network_artifact = {
        "label": "Synthetic network plan",
        "source_file_name": "network_inputs.zip",
        "source_sha256": hashlib.sha256(network_inputs).hexdigest(),
        "status": "OPTIMAL",
        "solver_status": 0,
        "assumptions": ["Synthetic planning scenario only"],
    }
    evidence = build_supply_chain_evidence_bundle(
        network_artifact, base_result["orders"], network_inputs
    )
    with zipfile.ZipFile(io.BytesIO(evidence)) as bundle:
        assert {"source/network_inputs.zip", "analysis/result.csv", "analysis/result.xlsx", "manifest.json"} == set(bundle.namelist())
        manifest = json.loads(bundle.read("manifest.json"))
        assert manifest["source_sha256"] == hashlib.sha256(network_inputs).hexdigest()
        exported = load_workbook(io.BytesIO(bundle.read("analysis/result.xlsx")), data_only=False)
        assert exported.active.max_row == len(base_result["orders"]) + 1

    csv_result = pd.read_csv(io.BytesIO(safe_csv_bytes(restored_inventory)), dtype=str)
    assert "0010" in csv_result["item_id"].tolist()
    assert movement_raw and po_raw and stockout_raw and abc_raw and turnover_raw
