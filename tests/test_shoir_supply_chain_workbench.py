"""Tests for calculations composed by the general customer supply-chain workbench."""
import pandas as pd
import pytest

from shoir_ieom_competition import (
    analyze_inventory_movements,
    analyze_purchase_orders,
    analyze_stockout_events,
    calculate_reorder_policy,
)


def test_inventory_ledger_reconciles_receipts_and_transfer_outs():
    frame = pd.DataFrame([
        {"movement_id":"M1","item_id":"SKU1","event_date":"2026-01-01","event_type":"OPENING_BALANCE","quantity":10,"unit":"each","location":"A"},
        {"movement_id":"M2","item_id":"SKU1","event_date":"2026-01-02","event_type":"TRANSFER_OUT","quantity":3,"unit":"each","location":"A"},
        {"movement_id":"M3","item_id":"SKU1","event_date":"2026-01-03","event_type":"RECEIPT","quantity":5,"unit":"each","location":"A"},
    ])
    result = analyze_inventory_movements(frame)
    assert result["item_location_summary"].iloc[0]["ending_on_hand"] == 12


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
