"""Independent regression tests for advanced supply-chain methods."""
from __future__ import annotations

import math

import pandas as pd
import pytest

from shoir_supply_chain_advanced import (
    analyze_abc_xyz,
    analyze_inventory_ageing,
    analyze_supplier_price_variance,
    identify_slow_moving_inventory,
    match_inventory_transfers,
    optimize_multi_sku_multi_location,
    optimize_multi_period_network,
    reconcile_physical_counts,
)


def test_inventory_ageing_flags_aged_expired_and_expiring_batches():
    frame = pd.DataFrame([
        {"item_id": "A", "location": "L1", "batch_id": "B1", "quantity": 10, "unit": "each", "received_date": "2026-01-01", "expiry_date": "2026-12-10"},
        {"item_id": "A", "location": "L1", "batch_id": "B2", "quantity": 5, "unit": "each", "received_date": "2026-10-01", "expiry_date": "2026-11-30"},
        {"item_id": "B", "location": "L2", "batch_id": "B3", "quantity": 7, "unit": "kg", "received_date": "2026-11-01", "expiry_date": ""},
    ])
    result = analyze_inventory_ageing(
        frame, as_of_date="2026-12-05", ageing_warning_days=180, expiry_warning_days=30
    )
    assert result["batches"]["expiry_status"].tolist() == [
        "EXPIRING_SOON", "EXPIRED", "NO_EXPIRY_DATE"
    ]
    assert result["batches"]["ageing_status"].tolist()[0] == "AGED_REVIEW"
    assert result["summary"]["on_hand_quantity"].sum() == 22


def test_inventory_ageing_rejects_mixed_currency_for_same_stock_balance():
    frame = pd.DataFrame([
        {"item_id": "A", "location": "L1", "batch_id": "B1", "quantity": 10, "unit": "each", "received_date": "2026-01-01", "unit_cost": 2, "currency": "SAR"},
        {"item_id": "A", "location": "L1", "batch_id": "B2", "quantity": 5, "unit": "each", "received_date": "2026-02-01", "unit_cost": 3, "currency": "USD"},
    ])
    with pytest.raises(ValueError, match="different currencies"):
        analyze_inventory_ageing(frame, as_of_date="2026-12-05")


def test_ageing_rejects_future_receipt_dates_and_invalid_expiry_dates():
    future = pd.DataFrame([{
        "item_id": "A", "location": "L1", "batch_id": "B1", "quantity": 1,
        "unit": "each", "received_date": "2026-12-06",
    }])
    with pytest.raises(ValueError, match="after the selected as-of date"):
        analyze_inventory_ageing(future, as_of_date="2026-12-05")
    invalid = future.copy()
    invalid["received_date"] = "2026-12-01"
    invalid["expiry_date"] = "not-a-date"
    with pytest.raises(ValueError, match="invalid non-empty"):
        analyze_inventory_ageing(invalid, as_of_date="2026-12-05")


def test_slow_moving_inventory_requires_explicit_last_movement_date():
    frame = pd.DataFrame([
        {"item_id": "A", "location": "L1", "quantity": 10, "unit": "each", "last_movement_date": "2026-04-01"},
        {"item_id": "B", "location": "L2", "quantity": 5, "unit": "kg", "last_movement_date": "2026-11-20"},
    ])
    result = identify_slow_moving_inventory(
        frame, as_of_date="2026-12-05", slow_days=90, obsolete_days=180
    )
    assert result["records"]["movement_status"].tolist() == ["OBSOLETE_REVIEW", "RECENT_MOVEMENT"]
    with pytest.raises(ValueError, match="last_movement_date"):
        identify_slow_moving_inventory(frame.drop(columns=["last_movement_date"]), as_of_date="2026-12-05")


def test_physical_count_reconciliation_reports_variances_without_adjusting_ledger():
    ledger = pd.DataFrame([
        {"item_id": "A", "location": "L1", "unit": "each", "ending_on_hand": 10},
        {"item_id": "B", "location": "L1", "unit": "each", "ending_on_hand": -2},
    ])
    counts = pd.DataFrame([
        {"item_id": "A", "location": "L1", "unit": "each", "counted_quantity": 8},
        {"item_id": "C", "location": "L2", "unit": "each", "counted_quantity": 4},
    ])
    result = reconcile_physical_counts(ledger, counts)
    assert result["variance_rows"] == 1
    assert result["unmatched_ledger_rows"] == 1
    assert result["unmatched_count_rows"] == 1
    assert result["adjustment_applied"] is False
    row_b = result["records"].loc[result["records"]["item_id"] == "B"].iloc[0]
    assert row_b["ending_on_hand"] == -2


def test_transfer_matching_uses_only_explicit_transfer_id_and_checks_quantity_and_time():
    frame = pd.DataFrame([
        {"movement_id": "M1", "transfer_id": "T1", "item_id": "A", "location": "L1", "event_date": "2026-12-01", "event_type": "TRANSFER_OUT", "quantity": 10, "unit": "each"},
        {"movement_id": "M2", "transfer_id": "T1", "item_id": "A", "location": "L2", "event_date": "2026-12-02", "event_type": "TRANSFER_IN", "quantity": 10, "unit": "each"},
        {"movement_id": "M3", "transfer_id": "T2", "item_id": "B", "location": "L1", "event_date": "2026-12-01", "event_type": "TRANSFER_OUT", "quantity": 5, "unit": "each"},
        {"movement_id": "M4", "transfer_id": "T2", "item_id": "B", "location": "L2", "event_date": "2026-12-02", "event_type": "TRANSFER_IN", "quantity": 4, "unit": "each"},
    ])
    result = match_inventory_transfers(frame)
    assert result["matched_count"] == 1
    assert result["unmatched_count"] == 1
    t2 = result["records"].loc[result["records"]["transfer_id"] == "T2"].iloc[0]
    assert t2["status"] == "QUANTITY_VARIANCE_REQUIRES_REVIEW"


def test_transfer_matching_refuses_missing_transfer_id():
    frame = pd.DataFrame([{
        "movement_id": "M1", "transfer_id": "", "item_id": "A", "location": "L1",
        "event_date": "2026-12-01", "event_type": "TRANSFER_OUT", "quantity": 1, "unit": "each",
    }])
    with pytest.raises(ValueError, match="explicit transfer_id"):
        match_inventory_transfers(frame)


def test_abc_xyz_requires_aligned_periods_and_reports_classes():
    frame = pd.DataFrame([
        {"sku": "A", "period": "P1", "qty": 100, "price": 2, "unit": "each", "currency": "SAR"},
        {"sku": "A", "period": "P2", "qty": 100, "price": 2, "unit": "each", "currency": "SAR"},
        {"sku": "A", "period": "P3", "qty": 100, "price": 2, "unit": "each", "currency": "SAR"},
        {"sku": "B", "period": "P1", "qty": 10, "price": 1, "unit": "each", "currency": "SAR"},
        {"sku": "B", "period": "P2", "qty": 12, "price": 1, "unit": "each", "currency": "SAR"},
        {"sku": "B", "period": "P3", "qty": 8, "price": 1, "unit": "each", "currency": "SAR"},
        {"sku": "C", "period": "P1", "qty": 1, "price": 1, "unit": "each", "currency": "SAR"},
        {"sku": "C", "period": "P2", "qty": 8, "price": 1, "unit": "each", "currency": "SAR"},
        {"sku": "C", "period": "P3", "qty": 1, "price": 1, "unit": "each", "currency": "SAR"},
    ])
    result = analyze_abc_xyz(
        frame, item_column="sku", period_column="period", quantity_column="qty",
        unit_cost_column="price",
    )
    classes = result["classification"].set_index("item_id")
    assert classes.loc["A", "ABC"] == "A"
    assert classes.loc["A", "XYZ"] == "X"
    assert "ABC_XYZ" in result["classification"].columns


def test_abc_xyz_does_not_silently_fill_missing_periods():
    frame = pd.DataFrame([
        {"sku": "A", "period": "P1", "qty": 5, "price": 2, "unit": "each", "currency": "SAR"},
        {"sku": "A", "period": "P2", "qty": 5, "price": 2, "unit": "each", "currency": "SAR"},
        {"sku": "A", "period": "P3", "qty": 5, "price": 2, "unit": "each", "currency": "SAR"},
        {"sku": "B", "period": "P1", "qty": 1, "price": 1, "unit": "each", "currency": "SAR"},
        {"sku": "B", "period": "P2", "qty": 2, "price": 1, "unit": "each", "currency": "SAR"},
    ])
    with pytest.raises(ValueError, match="absent"):
        analyze_abc_xyz(
            frame, item_column="sku", period_column="period", quantity_column="qty",
            unit_cost_column="price",
        )
    result = analyze_abc_xyz(
        frame, item_column="sku", period_column="period", quantity_column="qty",
        unit_cost_column="price", missing_periods_as_zero=True,
    )
    assert result["missing_periods_filled_as_zero"] is True


def test_abc_xyz_rejects_mixed_currency_and_inconsistent_item_units():
    frame = pd.DataFrame([
        {"sku": "A", "period": "P1", "qty": 2, "price": 5, "unit": "each", "currency": "SAR"},
        {"sku": "A", "period": "P2", "qty": 3, "price": 5, "unit": "kg", "currency": "SAR"},
        {"sku": "A", "period": "P3", "qty": 4, "price": 5, "unit": "each", "currency": "USD"},
    ])
    with pytest.raises(ValueError, match="one common currency"):
        analyze_abc_xyz(
            frame, item_column="sku", period_column="period", quantity_column="qty",
            unit_cost_column="price",
        )
    frame.loc[2, "currency"] = "SAR"
    with pytest.raises(ValueError, match="one consistent measurement unit"):
        analyze_abc_xyz(
            frame, item_column="sku", period_column="period", quantity_column="qty",
            unit_cost_column="price",
        )


def test_supplier_price_variance_never_compares_different_currencies():
    frame = pd.DataFrame([
        {"item_id": "A", "supplier_id": "S1", "unit": "each", "currency": "SAR", "unit_price": 10},
        {"item_id": "A", "supplier_id": "S2", "unit": "each", "currency": "SAR", "unit_price": 12},
        {"item_id": "A", "supplier_id": "S3", "unit": "each", "currency": "USD", "unit_price": 5},
    ])
    result = analyze_supplier_price_variance(frame)
    assert set(result["supplier_summary"]["currency"]) == {"SAR", "USD"}
    usd = result["supplier_summary"].loc[result["supplier_summary"]["currency"] == "USD"].iloc[0]
    assert pd.isna(usd["variance_pct_from_observed_median"])


def test_network_optimizer_solves_multiple_skus_locations_and_suppliers_with_constraints():
    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 10, "initial_inventory": 2, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 0.9, "delivery_window_periods": 1, "storage_capacity_units": 20},
        {"sku": "B", "location": "L2", "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 5, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "delivery_window_periods": 1, "storage_capacity_units": 10},
    ])
    lanes = pd.DataFrame([
        {"sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 2, "currency": "SAR", "lead_time_periods": 1, "supplier_capacity_per_period": 20, "minimum_order_quantity": 5, "order_multiple": 2},
        {"sku": "B", "location": "L2", "supplier_id": "S2", "unit": "each", "unit_cost": 3, "currency": "SAR", "lead_time_periods": 1, "supplier_capacity_per_period": 10, "minimum_order_quantity": 1, "order_multiple": 1},
    ])
    result = optimize_multi_sku_multi_location(
        demand, lanes, scenario_id="base", budget=100
    )
    assert result["status"] == "OPTIMAL"
    assert result["recommended_decisions"] is True
    assert result["orders"]["sku"].nunique() == 2
    assert set(item["status"] for item in result["feasibility_checks"]) == {"PASSED"}
    assert result["optimized"]["service_level"] >= 0.9


def test_network_optimizer_refuses_nonoptimal_or_infeasible_solution_recommendation():
    demand = pd.DataFrame([{
        "sku": "A", "location": "L1", "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 10,
        "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100,
        "service_level": 1.0, "delivery_window_periods": 1,
    }])
    lanes = pd.DataFrame([{
        "sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 1, "currency": "SAR",
        "lead_time_periods": 5, "supplier_capacity_per_period": 20,
        "minimum_order_quantity": 1, "order_multiple": 1,
    }])
    result = optimize_multi_sku_multi_location(demand, lanes, scenario_id="base")
    assert result["status"] == "NOT_OPTIMAL"
    assert result["recommended_decisions"] is False


def test_network_optimizer_rejects_incompatible_units_in_shared_capacity():
    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 2, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "delivery_window_periods": 1},
        {"sku": "B", "location": "L2", "scenario_id": "base", "cost_currency": "SAR", "unit": "kg", "demand_qty": 2, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "delivery_window_periods": 1},
    ])
    lanes = pd.DataFrame([
        {"sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 1, "currency": "SAR", "lead_time_periods": 0, "supplier_capacity_per_period": 10, "minimum_order_quantity": 1, "order_multiple": 1},
        {"sku": "B", "location": "L2", "supplier_id": "S2", "unit": "kg", "unit_cost": 1, "currency": "SAR", "lead_time_periods": 0, "supplier_capacity_per_period": 10, "minimum_order_quantity": 1, "order_multiple": 1},
    ])
    with pytest.raises(ValueError, match="one explicit quantity unit"):
        optimize_multi_sku_multi_location(demand, lanes, scenario_id="base")



def test_time_phased_optimizer_respects_supplier_lead_times_period_balances_and_service_targets():
    from shoir_supply_chain_advanced import optimize_multi_period_network

    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 5, "initial_inventory": 5, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 20},
        {"sku": "A", "location": "L1", "period": 2, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 8, "initial_inventory": 5, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 20},
        {"sku": "B", "location": "L2", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 2, "initial_inventory": 2, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 10},
        {"sku": "B", "location": "L2", "period": 2, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 3, "initial_inventory": 2, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 10},
    ])
    lanes = pd.DataFrame([
        {"sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 2, "currency": "SAR", "lead_time_periods": 1, "supplier_capacity_per_period": 20, "minimum_order_quantity": 4, "order_multiple": 2},
        {"sku": "B", "location": "L2", "supplier_id": "S2", "unit": "each", "unit_cost": 3, "currency": "SAR", "lead_time_periods": 1, "supplier_capacity_per_period": 10, "minimum_order_quantity": 3, "order_multiple": 1},
    ])
    result = optimize_multi_period_network(
        demand, lanes, scenario_id="base", total_budget=100,
    )
    assert result["status"] == "OPTIMAL"
    assert result["recommended_decisions"] is True
    assert set(result["orders"]["sku"]) == {"A", "B"}
    assert set(result["orders"]["order_period"]) == {1}
    assert result["orders"].set_index("sku").loc["A", "order_quantity"] == pytest.approx(8)
    assert result["orders"].set_index("sku").loc["B", "order_quantity"] == pytest.approx(3)
    assert (result["inventory_plan"]["ending_inventory"] >= 0).all()
    assert (result["inventory_plan"]["unmet_qty"] == 0).all()
    assert all(item["status"] == "PASSED" for item in result["feasibility_checks"])
    assert result["optimized"]["service_level"] == pytest.approx(1.0)


def test_time_phased_optimizer_refuses_lead_time_that_misses_first_period_service_need():
    from shoir_supply_chain_advanced import optimize_multi_period_network

    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 3, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0},
        {"sku": "A", "location": "L1", "period": 2, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 2, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0},
    ])
    lanes = pd.DataFrame([{
        "sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 1, "currency": "SAR",
        "lead_time_periods": 1, "supplier_capacity_per_period": 10,
        "minimum_order_quantity": 1, "order_multiple": 1,
    }])
    result = optimize_multi_period_network(demand, lanes, scenario_id="base")
    assert result["status"] == "NOT_OPTIMAL"
    assert result["recommended_decisions"] is False


def test_time_phased_optimizer_rejects_mixed_units_before_aggregating_supplier_capacity():
    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 1, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 10, "service_level": 1},
        {"sku": "B", "location": "L2", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "kg", "demand_qty": 1, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 10, "service_level": 1},
    ])
    lanes = pd.DataFrame([
        {"sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "currency": "SAR", "unit_cost": 1, "lead_time_periods": 0, "supplier_capacity_per_period": 10, "minimum_order_quantity": 1, "order_multiple": 1},
        {"sku": "B", "location": "L2", "supplier_id": "S2", "unit": "kg", "currency": "SAR", "unit_cost": 1, "lead_time_periods": 0, "supplier_capacity_per_period": 10, "minimum_order_quantity": 1, "order_multiple": 1},
    ])
    with pytest.raises(ValueError, match="one explicit quantity unit"):
        optimize_multi_period_network(demand, lanes, scenario_id="base")


def test_time_phased_optimizer_requires_full_period_panel_and_consistent_initial_stock():
    from shoir_supply_chain_advanced import optimize_multi_period_network

    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 1, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 10, "service_level": 0.9},
        {"sku": "A", "location": "L1", "period": 3, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 1, "initial_inventory": 0, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 10, "service_level": 0.9},
    ])
    lanes = pd.DataFrame([{
        "sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 1, "currency": "SAR",
        "lead_time_periods": 0, "supplier_capacity_per_period": 10,
        "minimum_order_quantity": 1, "order_multiple": 1,
    }])
    with pytest.raises(ValueError, match="contiguous"):
        optimize_multi_period_network(demand, lanes, scenario_id="base")



def test_time_phased_optimizer_returns_valid_inventory_evidence_when_no_orders_are_needed():
    from shoir_supply_chain_advanced import optimize_multi_period_network

    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "period": 1, "scenario_id": "stocked", "cost_currency": "SAR", "unit": "each", "demand_qty": 2, "initial_inventory": 10, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0},
        {"sku": "A", "location": "L1", "period": 2, "scenario_id": "stocked", "cost_currency": "SAR", "unit": "each", "demand_qty": 3, "initial_inventory": 10, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0},
    ])
    lanes = pd.DataFrame([{
        "sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 2, "currency": "SAR",
        "lead_time_periods": 1, "supplier_capacity_per_period": 10,
        "minimum_order_quantity": 1, "order_multiple": 1,
    }])
    result = optimize_multi_period_network(demand, lanes, scenario_id="stocked")
    assert result["status"] == "OPTIMAL"
    assert result["recommended_decisions"] is True
    assert result["orders"].empty
    assert len(result["inventory_plan"]) == 2
    assert result["optimized"]["unfulfilled_qty"] == pytest.approx(0)



def test_inventory_turnover_uses_supplied_cogs_and_open_close_average_value():
    from shoir_supply_chain_advanced import calculate_inventory_turnover

    frame = pd.DataFrame([
        {
            "item_id": "A", "location": "L1", "currency": "SAR",
            "period_id": "2026-Q1", "beginning_inventory_value": 1000,
            "ending_inventory_value": 1500, "cogs_value": 5000, "period_days": 90,
        },
        {
            "item_id": "A", "location": "L1", "currency": "SAR",
            "period_id": "2026-Q2", "beginning_inventory_value": 1500,
            "ending_inventory_value": 1000, "cogs_value": 6000, "period_days": 91,
        },
    ])
    result = calculate_inventory_turnover(frame)
    rows = result["records"]
    assert result["status"] == "TURNOVER_CALCULATED"
    assert rows["average_inventory_value"].tolist() == [1250, 1250]
    assert rows["inventory_turnover_ratio"].tolist() == pytest.approx([4.0, 4.8])
    assert rows["days_inventory_on_hand"].tolist() == pytest.approx([22.5, 91 / 4.8])


def test_inventory_turnover_marks_zero_denominator_undefined_and_rejects_mixed_currency():
    from shoir_supply_chain_advanced import calculate_inventory_turnover

    frame = pd.DataFrame([{
        "item_id": "A", "location": "L1", "currency": "SAR",
        "period_id": "Q1", "beginning_inventory_value": 0,
        "ending_inventory_value": 0, "cogs_value": 100, "period_days": 90,
    }])
    result = calculate_inventory_turnover(frame)
    assert result["records"].iloc[0]["turnover_status"] == "UNDEFINED_ZERO_AVERAGE_INVENTORY"
    assert pd.isna(result["records"].iloc[0]["inventory_turnover_ratio"])

    frame.loc[0, "currency"] = ""
    with pytest.raises(ValueError, match="currency contains blank"):
        calculate_inventory_turnover(frame)


def test_eoq_respects_user_cost_assumptions_moq_multiple_and_reorder_point():
    from shoir_supply_chain_advanced import calculate_economic_order_quantity

    result = calculate_economic_order_quantity(
        annual_demand_units=12000,
        order_cost_per_order=50,
        annual_holding_cost_per_unit=2,
        cost_currency="SAR",
        quantity_unit="each",
        working_days_per_year=240,
        supplier_lead_time_days=5,
        safety_stock_units=20,
        minimum_order_quantity=300,
        order_multiple=50,
    )
    assert result["eoq_unrounded_units"] == pytest.approx(math.sqrt(600000))
    assert result["recommended_order_quantity_scenario"] >= 300
    assert result["recommended_order_quantity_scenario"] % 50 == 0
    assert result["reorder_point_units"] == pytest.approx(270)
    assert result["annual_safety_stock_holding_cost"] == pytest.approx(40)
    assert result["annual_holding_cost_at_scenario_quantity"] == pytest.approx(
        result["annual_cycle_stock_holding_cost"] + 40
    )
    assert "Planning estimate only" in result["warning"]


def test_eoq_rejects_missing_currency_or_nonpositive_cost_assumptions():
    from shoir_supply_chain_advanced import calculate_economic_order_quantity

    with pytest.raises(ValueError, match="cost_currency"):
        calculate_economic_order_quantity(
            annual_demand_units=1000, order_cost_per_order=10,
            annual_holding_cost_per_unit=2, cost_currency="",
            quantity_unit="each",
            working_days_per_year=250, supplier_lead_time_days=5,
        )
    with pytest.raises(ValueError, match="annual_holding_cost_per_unit"):
        calculate_economic_order_quantity(
            annual_demand_units=1000, order_cost_per_order=10,
            annual_holding_cost_per_unit=0, cost_currency="SAR", working_days_per_year=250,
            quantity_unit="each",
            supplier_lead_time_days=5,
        )



def test_time_phased_network_optimizer_refuses_mixed_cost_currencies():
    from shoir_supply_chain_advanced import optimize_multi_period_network

    demand = pd.DataFrame([{
        "sku": "A", "location": "L1", "period": 1, "scenario_id": "base",
        "cost_currency": "SAR", "unit": "each", "demand_qty": 5, "initial_inventory": 0,
        "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100,
        "service_level": 1.0,
    }])
    lanes = pd.DataFrame([{
        "sku": "A", "location": "L1", "supplier_id": "S1",
        "unit": "each", "currency": "USD", "unit_cost": 2, "lead_time_periods": 0,
        "supplier_capacity_per_period": 10, "minimum_order_quantity": 1,
        "order_multiple": 1,
    }])
    with pytest.raises(ValueError, match="same single currency"):
        optimize_multi_period_network(demand, lanes, scenario_id="base")
