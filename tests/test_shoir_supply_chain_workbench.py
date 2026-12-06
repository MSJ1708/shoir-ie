"""Tests for calculations composed by the general customer supply-chain workbench."""
import pandas as pd
import pytest

from shoir_ieom_competition import (
    analyze_inventory_movements,
    analyze_purchase_orders,
    analyze_stockout_events,
    calculate_reorder_policy,
)


def test_inventory_ledger_reconciles_receipts_and_matched_transfer():
    frame = pd.DataFrame([
        {"movement_id":"M1","item_id":"SKU1","event_date":"2026-01-01","event_type":"OPENING_BALANCE","quantity":10,"unit":"each","location":"A"},
        {"movement_id":"M2","transfer_id":"T1","item_id":"SKU1","event_date":"2026-01-02","event_type":"TRANSFER_OUT","quantity":3,"unit":"each","location":"A"},
        {"movement_id":"M3","item_id":"SKU1","event_date":"2026-01-03","event_type":"RECEIPT","quantity":5,"unit":"each","location":"A"},
        {"movement_id":"M4","transfer_id":"T1","item_id":"SKU1","event_date":"2026-01-04","event_type":"TRANSFER_IN","quantity":3,"unit":"each","location":"B"},
    ])
    result = analyze_inventory_movements(frame)
    balances = result["item_location_summary"].set_index("location")["ending_on_hand"]
    assert balances.to_dict() == {"A": 12.0, "B": 3.0}
    assert result["transfer_validation"]["matched_count"] == 1
    assert result["transfer_validation"]["unmatched_count"] == 0


def test_inventory_ledger_counts_returns_and_balances_two_sided_transfers_once():
    from shoir_supply_chain_advanced import match_inventory_transfers

    frame = pd.DataFrame([
        {"movement_id": "M1", "item_id": "A", "event_date": "2026-01-01", "event_type": "OPENING_BALANCE", "quantity": 10, "unit": "each", "location": "L1"},
        {"movement_id": "M2", "item_id": "A", "event_date": "2026-01-02", "event_type": "RECEIPT", "quantity": 5, "unit": "each", "location": "L1"},
        {"movement_id": "M3", "item_id": "A", "event_date": "2026-01-03", "event_type": "ISSUE", "quantity": 2, "unit": "each", "location": "L1"},
        {"movement_id": "M4", "transfer_id": "T1", "item_id": "A", "event_date": "2026-01-04", "event_type": "TRANSFER_OUT", "quantity": 3, "unit": "each", "location": "L1"},
        {"movement_id": "M5", "transfer_id": "T1", "item_id": "A", "event_date": "2026-01-05", "event_type": "TRANSFER_IN", "quantity": 3, "unit": "each", "location": "L2"},
        {"movement_id": "M6", "item_id": "A", "event_date": "2026-01-06", "event_type": "ADJUSTMENT_IN", "quantity": 1, "unit": "each", "location": "L1"},
        {"movement_id": "M7", "item_id": "A", "event_date": "2026-01-07", "event_type": "ADJUSTMENT_OUT", "quantity": 2, "unit": "each", "location": "L1"},
        {"movement_id": "M8", "item_id": "A", "event_date": "2026-01-08", "event_type": "RETURN", "quantity": 4, "unit": "each", "location": "L1"},
    ])
    result = analyze_inventory_movements(frame)
    balances = result["item_location_summary"].set_index("location")["ending_on_hand"]
    assert balances.to_dict() == {"L1": 13.0, "L2": 3.0}
    assert result["item_location_summary"]["ending_on_hand"].sum() == 16
    transfer_result = match_inventory_transfers(frame.assign(transfer_id=frame.get("transfer_id", "")))
    assert transfer_result["matched_count"] == 1


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("event_date", "not-a-date", "invalid or missing dates"),
        ("quantity", "", "missing or non-numeric"),
        ("movement_id", "M1", "must be unique"),
    ],
)
def test_inventory_ledger_rejects_invalid_dates_missing_quantity_and_duplicate_ids(
    column, value, message
):
    frame = pd.DataFrame([
        {"movement_id": "M1", "item_id": "A", "event_date": "2026-01-01", "event_type": "OPENING_BALANCE", "quantity": 10, "unit": "each", "location": "L1"},
        {"movement_id": "M2", "item_id": "A", "event_date": "2026-01-02", "event_type": "ISSUE", "quantity": 1, "unit": "each", "location": "L1"},
    ])
    frame[column] = frame[column].astype(str)
    frame.loc[1, column] = value
    with pytest.raises(ValueError, match=message):
        analyze_inventory_movements(frame)


def test_procurement_keeps_open_orders_out_of_delivery_performance():
    frame = pd.DataFrame([
        {"po_id":"P1","item_id":"SKU1","supplier_id":"S1","order_date":"2026-01-01","order_quantity":10,"unit":"each","requested_delivery_date":"2026-01-05","actual_delivery_date":"2026-01-05"},
        {"po_id":"P2","item_id":"SKU1","supplier_id":"S1","order_date":"2026-01-02","order_quantity":10,"unit":"each","requested_delivery_date":"2026-01-06","actual_delivery_date":""},
    ])
    result = analyze_purchase_orders(frame)
    assert result["summary"]["open_orders"] == 1
    assert result["summary"]["delivered_orders"] == 1
    assert result["summary"]["on_time_delivery_pct_of_delivered"] == 100.0


def test_stockout_metrics_keep_backorders_separate_from_lost_demand():
    frame = pd.DataFrame([{
        "event_id":"E1","item_id":"SKU1","location":"A","event_start":"2026-01-01",
        "requested_quantity":10,"fulfilled_quantity":7,"backorder_quantity":2,
        "lost_demand_quantity":1,"unit":"each",
    }])
    result = analyze_stockout_events(frame)
    assert result["summary"]["unfulfilled_quantity"] == 3
    assert result["summary"]["backorder_quantity_recorded"] == 2
    assert result["summary"]["lost_demand_quantity_recorded"] == 1


def test_reorder_policy_discloses_its_normal_approximation():
    result = calculate_reorder_policy(
        mean_daily_demand=10, std_daily_demand=2, mean_lead_time_days=5,
        quantity_unit="each",
    )
    assert result["reorder_point_units"] > result["expected_protection_period_demand"]
    assert any("normal approximation" in item.lower() for item in result["assumptions"])



def test_procurement_reports_partial_receipts_fill_rate_and_outstanding_quantity():
    frame = pd.DataFrame([
        {
            "po_id": "P1", "item_id": "SKU1", "supplier_id": "S1",
            "order_date": "2026-01-01", "order_quantity": "10", "unit": "each",
            "requested_delivery_date": "2026-01-05", "actual_delivery_date": "2026-01-05",
            "received_quantity": "6", "unit_price": "2.5", "currency": "SAR",
        },
        {
            "po_id": "P2", "item_id": "SKU1", "supplier_id": "S1",
            "order_date": "2026-01-02", "order_quantity": "10", "unit": "each",
            "requested_delivery_date": "2026-01-06", "actual_delivery_date": "",
            "received_quantity": "0", "unit_price": "2.0", "currency": "SAR",
        },
    ])
    result = analyze_purchase_orders(frame)
    assert result["summary"]["ordered_quantity"] == 20
    assert result["summary"]["received_quantity_recorded"] == 6
    assert result["summary"]["outstanding_quantity_known"] == 14
    assert result["summary"]["mean_po_fill_rate_pct_of_orders_with_recorded_receipts"] == 30
    assert result["summary"]["receipt_quantity_unknown_orders"] == 0
    statuses = result["purchase_orders"]["receipt_status"].tolist()
    assert statuses == ["PARTIAL", "NOT_RECEIVED"]
    fill = result["supplier_item_fill_summary"].iloc[0]
    assert fill["aggregate_fill_rate_pct"] == 30
    spend = result["supplier_item_spend_summary"].iloc[0]
    assert spend["ordered_spend"] == 45
    assert spend["received_spend_recorded"] == 15


def test_procurement_does_not_treat_missing_receipt_quantity_as_zero():
    frame = pd.DataFrame([
        {
            "po_id": "P1", "item_id": "SKU1", "supplier_id": "S1",
            "order_date": "2026-01-01", "order_quantity": "10", "unit": "each",
            "requested_delivery_date": "2026-01-05", "actual_delivery_date": "",
            "received_quantity": "",
        },
        {
            "po_id": "P2", "item_id": "SKU1", "supplier_id": "S1",
            "order_date": "2026-01-02", "order_quantity": "10", "unit": "each",
            "requested_delivery_date": "2026-01-06", "actual_delivery_date": "",
            "received_quantity": "4",
        },
    ])
    result = analyze_purchase_orders(frame)
    assert result["purchase_orders"]["receipt_status"].tolist() == [
        "RECEIPT_QUANTITY_UNKNOWN", "PARTIAL"
    ]
    assert result["summary"]["receipt_quantity_unknown_orders"] == 1
    assert result["summary"]["received_quantity_recorded"] == 4
    assert result["summary"]["outstanding_quantity_known"] == 6
    assert result["summary"]["mean_po_fill_rate_pct_of_orders_with_recorded_receipts"] == 40


def test_procurement_refuses_received_quantity_above_ordered_quantity():
    frame = pd.DataFrame([{
        "po_id": "P1", "item_id": "SKU1", "supplier_id": "S1",
        "order_date": "2026-01-01", "order_quantity": "10", "unit": "each",
        "requested_delivery_date": "2026-01-05", "received_quantity": "11",
    }])
    import pytest
    with pytest.raises(ValueError, match="cannot exceed order_quantity"):
        analyze_purchase_orders(frame)


def test_procurement_spend_requires_unit_price_and_currency_together():
    frame = pd.DataFrame([{
        "po_id": "P1", "item_id": "SKU1", "supplier_id": "S1",
        "order_date": "2026-01-01", "order_quantity": "10", "unit": "each",
        "requested_delivery_date": "2026-01-05", "unit_price": "2.5",
    }])
    import pytest
    with pytest.raises(ValueError, match="unit_price and currency"):
        analyze_purchase_orders(frame)



def test_procurement_workbench_evidence_combines_delivery_receipt_and_spend_tables():
    from shoir_supply_chain_workbench import _combine_procurement_outputs

    result = {
        "supplier_summary": pd.DataFrame([{"supplier_id": "S1", "orders": 2}]),
        "supplier_item_fill_summary": pd.DataFrame([{"supplier_id": "S1", "item_id": "A", "aggregate_fill_rate_pct": 75.0}]),
        "supplier_item_spend_summary": pd.DataFrame([{"supplier_id": "S1", "item_id": "A", "currency": "SAR", "ordered_spend": 100.0}]),
    }
    combined = _combine_procurement_outputs(result)
    assert combined["metric_type"].tolist() == [
        "SUPPLIER_DELIVERY", "SUPPLIER_ITEM_FILL", "SUPPLIER_ITEM_SPEND"
    ]
    assert combined.loc[combined["metric_type"] == "SUPPLIER_ITEM_FILL", "aggregate_fill_rate_pct"].iloc[0] == 75.0
    assert combined.loc[combined["metric_type"] == "SUPPLIER_ITEM_SPEND", "currency"].iloc[0] == "SAR"


def test_network_scenario_comparison_keeps_costs_and_units_explicit():
    from shoir_supply_chain_workbench import build_network_scenario_comparison

    scenarios = {
        "base": {
            "status": "OPTIMAL",
            "recommended_decisions": True,
            "cost_currency": "SAR",
            "quantity_unit": "each",
            "objective_value": 32,
            "cost_components": {
                "purchase_cost": 25,
                "holding_cost": 7,
                "shortage_penalty": 0,
            },
            "optimized": {"total_cost": 32, "service_level": 1.0},
            "orders": pd.DataFrame([{"order_quantity": 2}]),
        },
        "stress": {
            "status": "NOT_OPTIMAL",
            "recommended_decisions": False,
            "cost_currency": "SAR",
            "quantity_unit": "each",
            "solver_status": 2,
            "orders": pd.DataFrame(),
        },
    }
    comparison = build_network_scenario_comparison(scenarios).set_index("scenario_id")
    assert comparison.loc["base", "total_cost"] == 32
    assert comparison.loc["base", "quantity_unit"] == "each"
    assert comparison.loc["stress", "status"] == "NOT_OPTIMAL"
    assert not bool(comparison.loc["stress", "recommended_decisions"])



def test_purchase_order_template_price_field_is_accepted_for_spend_analysis():
    frame = pd.DataFrame([{
        "po_id": "P-TEMPLATE",
        "item_id": "SKU-T",
        "supplier_id": "SUP-T",
        "order_date": "2026-01-01",
        "order_quantity": "4",
        "unit": "each",
        "requested_delivery_date": "2026-01-05",
        "actual_delivery_date": "2026-01-04",
        "received_quantity": "3",
        "unit_purchase_price": "12.50",
        "currency": "SAR",
    }])
    result = analyze_purchase_orders(frame)
    assert result["summary"]["spend_available"] is True
    spend = result["supplier_item_spend_summary"].iloc[0]
    assert spend["currency"] == "SAR"
    assert spend["ordered_spend"] == 50
    assert spend["received_spend_recorded"] == 37.5
    assert result["purchase_orders"].loc[0, "unit_price"] == 12.5


def test_conflicting_legacy_and_template_po_price_columns_are_refused():
    frame = pd.DataFrame([{
        "po_id": "P-TEMPLATE",
        "item_id": "SKU-T",
        "supplier_id": "SUP-T",
        "order_date": "2026-01-01",
        "order_quantity": "4",
        "unit": "each",
        "requested_delivery_date": "2026-01-05",
        "unit_purchase_price": "12.50",
        "unit_price": "10.00",
        "currency": "SAR",
    }])
    with pytest.raises(ValueError, match="conflicting values"):
        analyze_purchase_orders(frame)



def test_procurement_reports_no_metrics_when_all_receipt_quantities_are_unknown():
    frame = pd.DataFrame([{
        "po_id": "P1",
        "item_id": "SKU1",
        "supplier_id": "S1",
        "order_date": "2026-01-01",
        "order_quantity": "10",
        "unit": "each",
        "requested_delivery_date": "2026-01-05",
        "actual_delivery_date": "",
        "received_quantity": "",
    }])
    result = analyze_purchase_orders(frame)
    assert result["status"] == "NO_KNOWN_DELIVERY_OR_RECEIPT_METRICS"
    assert result["summary"]["receipt_quantity_unknown_orders"] == 1
    assert result["summary"]["received_quantity_recorded"] is None
    assert result["summary"]["outstanding_quantity_known"] is None


def test_procurement_never_totals_quantities_across_incompatible_units():
    frame = pd.DataFrame([
        {"po_id": "P-each", "item_id": "A", "supplier_id": "S1", "order_date": "2026-01-01", "order_quantity": 10, "unit": "each", "requested_delivery_date": "2026-01-05", "received_quantity": 6},
        {"po_id": "P-kg", "item_id": "B", "supplier_id": "S2", "order_date": "2026-01-01", "order_quantity": 4, "unit": "kg", "requested_delivery_date": "2026-01-05", "received_quantity": 2},
    ])
    result = analyze_purchase_orders(frame)
    assert result["summary"]["ordered_quantity"] is None
    assert result["summary"]["received_quantity_recorded"] is None
    assert result["summary"]["outstanding_quantity_known"] is None
    assert result["summary"]["quantity_by_unit"] == [
        {
            "unit": "each",
            "purchase_orders": 1,
            "ordered_quantity": 10.0,
            "receipt_quantity_known_orders": 1,
            "received_quantity_recorded": 6.0,
            "outstanding_quantity_known": 4.0,
        },
        {
            "unit": "kg",
            "purchase_orders": 1,
            "ordered_quantity": 4.0,
            "receipt_quantity_known_orders": 1,
            "received_quantity_recorded": 2.0,
            "outstanding_quantity_known": 2.0,
        },
    ]


def test_stockout_metrics_are_unit_scoped_and_reject_double_counted_unfulfilled_demand():
    mixed = pd.DataFrame([
        {"event_id": "E1", "item_id": "A", "location": "L1", "event_start": "2026-01-01", "requested_quantity": 10, "fulfilled_quantity": 7, "backorder_quantity": 2, "lost_demand_quantity": 1, "unit": "each"},
        {"event_id": "E2", "item_id": "B", "location": "L1", "event_start": "2026-01-01", "requested_quantity": 5, "fulfilled_quantity": 2, "backorder_quantity": 2, "lost_demand_quantity": 1, "unit": "kg"},
    ])
    result = analyze_stockout_events(mixed)
    assert result["summary"]["requested_quantity"] is None
    assert result["summary"]["fill_rate_pct"] is None
    by_unit = {row["unit"]: row for row in result["summary"]["quantity_by_unit"]}
    assert by_unit["each"]["fill_rate_pct"] == 70
    assert by_unit["kg"]["unfulfilled_quantity"] == 3

    mixed.loc[0, "backorder_quantity"] = 3
    with pytest.raises(ValueError, match="cannot exceed unfulfilled_quantity"):
        analyze_stockout_events(mixed)
