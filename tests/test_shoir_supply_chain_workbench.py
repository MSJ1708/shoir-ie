"""Tests for calculations composed by the general customer supply-chain workbench."""
import pandas as pd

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
