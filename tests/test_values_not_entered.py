"""A value that nobody entered is refused, left out or named. It never becomes a silent zero. Slotting is checked against every arrangement."""
from __future__ import annotations

import itertools
import json
import random

import pandas as pd
import pytest

from shoir_target_engines import (
    analyze_safety_incident_trends, analyze_spare_parts_criticality, build_value_stream_map, optimize_warehouse_slotting,
    plan_material_requirements, reconcile_sop_plan,
)

PART = {"part": "Bearing", "average_daily_demand": 2, "lead_time_days": 5, "safety_stock": 10, "scheduled_receipts": 0, "on_hand": 5, "unit_cost": 20, "criticality_score": 5}


def without(record, *names):
    return {key: value for key, value in record.items() if key not in names}


@pytest.mark.parametrize("missing", [None, "", "absent"])
def test_a_part_without_a_price_is_not_free(missing):
    other = {**PART, "part": "Seal", "unit_cost": missing} if missing != "absent" else {**without(PART, "unit_cost"), "part": "Seal"}
    result = analyze_spare_parts_criticality([PART, other])
    assert result["estimated_replenishment_value"] is None and "no unit cost: Seal" in result["warning"]
    values = result["priority_table"].set_index("Part")["Replenishment value"]
    assert values["Bearing"] == 300 and pd.isna(values["Seal"])
    enough = analyze_spare_parts_criticality([PART, {**other, "on_hand": 500}])
    assert enough["estimated_replenishment_value"] == 300 and "unit cost" not in enough["warning"]  # Nothing to buy, so no price is needed.


@pytest.mark.parametrize("name", ["average_daily_demand", "on_hand", "lead_time_days", "criticality_score"])
def test_a_part_needs_its_demand_and_stock(name):
    with pytest.raises(ValueError, match="must be a finite number"):
        analyze_spare_parts_criticality([without(PART, name)])


def test_assumed_values_are_named_and_a_part_that_is_out_of_stock_is_shown():
    result = analyze_spare_parts_criticality([without(PART, "safety_stock"), {**PART, "part": "Crankshaft", "average_daily_demand": 0, "safety_stock": 0, "on_hand": 0}])
    assert "assumed: Bearing: safety stock 0." in result["warning"] and "scheduled receipts" not in result["warning"]
    assert result["parts_with_none_in_stock"] == 1 and "none in stock, although no order is due by the reorder point: Crankshaft" in result["warning"]
    assert "values were assumed" not in analyze_spare_parts_criticality([PART])["warning"]


def test_spare_parts_against_a_second_calculation():
    source = random.Random(7)
    parts = [{"part": f"P{n}", "average_daily_demand": source.randint(0, 9) / 2, "lead_time_days": source.randint(0, 60), "safety_stock": source.randint(0, 20),
              "on_hand": source.randint(0, 150), "scheduled_receipts": source.randint(0, 40), "unit_cost": source.randint(1, 900) / 4, "criticality_score": source.randint(1, 5)} for n in range(200)]
    result = analyze_spare_parts_criticality(parts)
    table, value = result["priority_table"].set_index("Part"), 0.0
    for part in parts:
        # Day by day: what is left when an order that is placed today arrives, less what must stay as safety stock.
        left = part["on_hand"] + part["scheduled_receipts"]
        for _ in range(part["lead_time_days"]):
            left -= part["average_daily_demand"]
        short = max(0.0, part["safety_stock"] - left)
        assert table.loc[part["part"], "Suggested replenishment quantity"] == pytest.approx(short)
        value += short * part["unit_cost"]
    assert result["estimated_replenishment_value"] == pytest.approx(value)
    order = [(not row["Below reorder point"], not row["None in stock"], -row["Criticality (1–5)"]) for _, row in result["priority_table"].iterrows()]
    assert order == sorted(order)


def test_lost_workdays_that_were_not_entered_are_not_zero():
    periods = [{"period": "Q1", "incidents_by_category": {"Slip": 1}, "work_hours": 10_000, "lost_workdays": 4}, {"period": "Q2", "incidents_by_category": {"Slip": 1}, "work_hours": 10_000}]
    result = analyze_safety_incident_trends(periods)
    assert result["total_lost_workdays"] is None and "not entered for Q2" in result["warning"] and result["total_incidents"] == 2
    assert result["period_trend"]["Lost-workday rate per base hours"].tolist()[0] == 80 and pd.isna(result["period_trend"]["Lost-workday rate per base hours"][1])
    assert analyze_safety_incident_trends(periods[:1])["total_lost_workdays"] == 4


def test_value_stream_and_sales_plan_name_what_they_assume():
    step = {"step": "Cut", "cycle_time": 1, "changeover_time": 0, "batch_size": 1, "uptime_pct": 90, "wip_units": 5, "value_added": "false"}
    result = build_value_stream_map([step], 100, 400)
    assert "assumed" not in result["warning"] and result["value_added_time"] == 0  # The word "false" is not true.
    assert build_value_stream_map([{**step, "value_added": True}], 100, 400)["value_added_time"] == 1
    warning = build_value_stream_map([without(step, "uptime_pct", "wip_units", "value_added")], 100, 400)["warning"]
    assert "Cut: uptime percentage 100; Cut: WIP units 0; Cut: not value-adding" in warning
    with pytest.raises(ValueError, match="true or false"):
        build_value_stream_map([{**step, "value_added": "perhaps"}], 100, 400)
    warning = reconcile_sop_plan([{"period": "Jan", "demand": 5, "planned_production": 5}])["warning"]
    assert "Jan: scheduled receipts 0; Jan: target safety stock 0" in warning


def test_stock_under_another_spelling_is_not_lost():
    bom = [{"component": "Bolt", "qty_per_parent": 2, "lead_time_periods": 1, "lot_size_multiple": 1}]
    stock = {"on_hand": 30, "scheduled_receipts": 0, "safety_stock": 0}
    assert plan_material_requirements(bom, 10, inventory={" bolt": stock})["components"]["Net requirement"].tolist() == [0]
    with pytest.raises(ValueError, match="not in the bill of materials: Bolts"):
        plan_material_requirements(bom, 10, inventory={"Bolts": stock})
    with pytest.raises(ValueError, match="twice"):
        plan_material_requirements(bom, 10, inventory={"Bolt": stock, "BOLT": stock})
    assert "Bolt: no inventory record, so no stock" in plan_material_requirements(bom, 10)["warning"]


ITEM = {"sku": "A", "picks_per_day": 10, "storage_units": 1, "compatibility_group": "*", "current_distance_m": 9}
SLOT = {"slot_id": "S1", "distance_m": 2, "capacity_units": 5, "compatibility_group": "*"}


def test_a_distance_that_was_not_entered_gives_no_change():
    result = optimize_warehouse_slotting([ITEM, {**without(ITEM, "current_distance_m"), "sku": "B"}], [SLOT, {**SLOT, "slot_id": "S2"}])
    assert result["estimated_round_trip_distance_change_m_per_day"] is None and "missing for B" in result["warning"]
    assert optimize_warehouse_slotting([ITEM], [SLOT])["estimated_round_trip_distance_change_m_per_day"] == -140


def test_a_missing_group_is_not_taken_as_fits_everywhere():
    with pytest.raises(ValueError, match="No compatibility group is given for A"):
        optimize_warehouse_slotting([without(ITEM, "compatibility_group")], [{**SLOT, "compatibility_group": "chemical"}])
    assert optimize_warehouse_slotting([without(ITEM, "compatibility_group")], [without(SLOT, "compatibility_group")])["assigned_count"] == 1


def test_a_sku_is_not_left_out_when_all_fit():
    """The nearest slot is the only one for B. Taking it for A, which is picked more, would leave B without a slot."""
    result = optimize_warehouse_slotting([ITEM, {**ITEM, "sku": "B", "picks_per_day": 1, "storage_units": 9}], [{**SLOT, "capacity_units": 9}, {**SLOT, "slot_id": "S2", "distance_m": 3}])
    assert dict(zip(result["assignments"]["SKU"], result["assignments"]["Slot"])) == {"A": "S2", "B": "S1"}
    full = optimize_warehouse_slotting([ITEM, {**ITEM, "sku": "B", "picks_per_day": 1}, {**ITEM, "sku": "C", "storage_units": 99}], [SLOT])
    assert full["unassigned_items"].set_index("SKU")["Reason"].to_dict() == {
        "B": "All slots that fit are needed for other SKUs", "C": "No slot meets the capacity and compatibility constraints"}


def test_slotting_against_every_arrangement():
    source = random.Random(3)
    for _ in range(60):
        items = [{"sku": f"I{n}", "picks_per_day": source.randint(0, 20), "storage_units": source.randint(1, 5), "compatibility_group": source.choice(["*", "a", "b"]), "current_distance_m": 5}
                 for n in range(source.randint(1, 5))]
        slots = [{"slot_id": f"S{n}", "distance_m": source.randint(0, 30), "capacity_units": source.randint(1, 6), "compatibility_group": source.choice(["*", "a", "b"])} for n in range(source.randint(1, 5))]
        farthest = max(slot["distance_m"] for slot in slots) or 1

        def fits(item, slot):
            return item["storage_units"] <= slot["capacity_units"] and (item["compatibility_group"] == slot["compatibility_group"] or "*" in (item["compatibility_group"], slot["compatibility_group"]))

        def rating(pairs):
            return -sum(slot is not None for _, slot in pairs), sum(item["picks_per_day"] * (slot["distance_m"] if slot else 2 * farthest) for item, slot in pairs)

        best = min(rating(list(zip(items, order))) for order in set_of_orders(slots, len(items)) if all(slot is None or fits(item, slot) for item, slot in zip(items, order)))
        found = optimize_warehouse_slotting(items, slots)["assignments"]
        place = dict(zip(found["SKU"], found["Slot"])) if len(found) else {}
        assert len(set(place.values())) == len(place)
        pairs = [(item, next((slot for slot in slots if slot["slot_id"] == place.get(item["sku"])), None)) for item in items]
        assert all(slot is None or fits(item, slot) for item, slot in pairs)
        assert rating(pairs) == pytest.approx(best)


def set_of_orders(slots, count):
    return itertools.permutations([*slots, *[None] * count], count)


def test_a_blank_price_in_an_uploaded_file_stays_unknown():
    from shoir_tool_file_intake import TOOL_FILE_TARGETS, map_uploaded_table

    target = TOOL_FILE_TARGETS["T045"][0]
    frame = pd.DataFrame([PART, {**PART, "part": "Seal", "unit_cost": None}])
    records = json.loads(map_uploaded_table(frame, target, column_mapping={field["name"]: field["name"] for field in target["fields"]}))
    assert analyze_spare_parts_criticality(records)["estimated_replenishment_value"] is None
