"""A value that nobody entered is refused, left out or named. It never becomes a silent zero. Slotting is checked against every arrangement."""
from __future__ import annotations

import itertools
import json
import random

import pandas as pd
import pytest

from shoir_target_engines import (
    analyze_safety_incident_trends, analyze_spare_parts_criticality, build_value_stream_map, optimize_facility_location_flow,
    optimize_warehouse_slotting, plan_material_requirements, plan_preventive_maintenance, prioritize_maintenance_backlog, reconcile_sop_plan,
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
    assert "Jan: scheduled receipts 0; Jan: no limit on production capacity; Jan: target safety stock 0" in warning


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


def test_a_rounding_error_does_not_order_a_whole_lot_more():
    from fractions import Fraction

    bom = [{"component": "Resin", "qty_per_parent": 1, "lead_time_periods": 0, "lot_size_multiple": 500}]
    row = plan_material_requirements(bom, 964, inventory={"Resin": {"on_hand": 22.0, "scheduled_receipts": 18.9, "safety_stock": 76.9}})["components"].iloc[0]
    assert (row["Net requirement"], row["Planned order receipt"]) == (1000, 1000)
    source = random.Random(5)
    for _ in range(500):
        stock = {name: source.randint(0, 900) / 10 for name in ("on_hand", "scheduled_receipts", "safety_stock")}
        demand, lot = source.randint(1, 400), source.choice([1, 7, 25, 100])
        exact = max(Fraction(0), demand + Fraction(str(stock["safety_stock"])) - Fraction(str(stock["on_hand"])) - Fraction(str(stock["scheduled_receipts"])))
        row = plan_material_requirements([{**bom[0], "lot_size_multiple": lot}], demand, inventory={"Resin": stock})["components"].iloc[0]
        assert row["Planned order receipt"] == -(-exact // lot) * lot


def test_a_sales_plan_says_when_no_capacity_was_entered_and_gives_no_service_without_demand():
    base = {"scheduled_receipts": 0, "target_safety_stock": 0}
    result = reconcile_sop_plan([{**base, "period": "Jan", "demand": 100, "planned_production": 0, "production_capacity": 9}, {**base, "period": "Feb", "demand": 0, "planned_production": 0}])
    assert "assumed: Feb: no limit on production capacity." in result["warning"]
    assert pd.isna(result["period_plan"]["Demand service level (%)"][1])
    assert (result["periods_below_full_service"], result["periods_with_backlog"]) == (1, 2)


def test_a_step_that_is_too_slow_for_the_demand_is_named():
    step = {"step": "Cut", "cycle_time": 10, "changeover_time": 0, "batch_size": 1, "uptime_pct": 100, "wip_units": 50, "value_added": True}
    assert "more time for each unit than demand allows (4 minutes), so the real queues and the lead time are longer: Cut." in build_value_stream_map([step], 100, 400)["warning"]
    assert "than demand allows" not in build_value_stream_map([{**step, "cycle_time": 4}], 100, 400)["warning"]


def test_slotting_says_what_the_total_leaves_out():
    result = optimize_warehouse_slotting([ITEM, {**ITEM, "sku": "B", "picks_per_day": 9, "current_distance_m": 1}], [SLOT])
    assert result["estimated_round_trip_distance_change_m_per_day"] == -140 and "leaves out the SKUs without a slot: B." in result["warning"]


@pytest.mark.parametrize("blank", [None, "", "absent"])
def test_groups_that_nobody_entered(blank):
    rows = [without(row, "compatibility_group") if blank == "absent" else {**row, "compatibility_group": blank} for row in (ITEM, SLOT)]
    result = optimize_warehouse_slotting([rows[0]], [rows[1]])
    assert result["assigned_count"] == 1 and "No compatibility groups were entered" in result["warning"]
    assert "compatibility groups were" not in optimize_warehouse_slotting([ITEM], [SLOT])["warning"]
    assert optimize_warehouse_slotting([{**ITEM, "compatibility_group": "Food"}], [{**SLOT, "compatibility_group": "food"}])["assigned_count"] == 1


def test_an_empty_name_is_not_a_part_called_none_and_long_lists_say_so():
    with pytest.raises(ValueError):
        analyze_spare_parts_criticality([{**PART, "part": None}])
    warning = analyze_spare_parts_criticality([{**without(PART, "unit_cost"), "part": f"P{n:02d}"} for n in range(15)])["warning"]
    assert "P09 and 5 more." in warning


def test_maintenance_without_a_duration_or_a_skill():
    task = {"asset": "Press", "task": "Oil", "last_completed_date": "2026-01-01", "interval_days": 30, "estimated_duration_hours": 2}
    result = plan_preventive_maintenance([task, {**without(task, "estimated_duration_hours"), "task": "Belt"}], "2026-02-01")
    assert result["total_estimated_labor_hours"] is None and "no duration: Press / Belt." in result["warning"]
    assert plan_preventive_maintenance([task], "2026-02-01")["total_estimated_labor_hours"] == 2
    job = {"work_order_id": "W1", "task": "Wire", "criticality_score": 5, "days_until_due": 0, "estimated_hours": 1}
    result = prioritize_maintenance_backlog([job], 8, available_skills=["mechanical"])
    assert result["selected_work_orders"]["Skill available"][0] is None and "it was not checked: W1." in result["warning"]
    assert prioritize_maintenance_backlog([{**job, "required_skill": "electrical"}], 8, available_skills=["mechanical"])["deferred_count"] == 1
    assert "not checked" not in prioritize_maintenance_backlog([job], 8)["warning"]


def test_a_route_without_a_capacity_is_not_given_one():
    result = optimize_facility_location_flow([{"id": "F", "capacity": 500, "fixed_opening_cost": 1}], [{"id": "C", "demand": 400}], [{"facility": "F", "customer": "C", "unit_cost": 1}])
    assert result["status"] == "OPTIMAL_FEASIBLE" and pd.isna(result["flow_table"]["Route capacity"][0])
    assert "no limit was assumed: F → C." in result["warning"]


# The same rule in the other calculation files.
LAYOUT = pd.DataFrame({"Asset": ["Lathe", "Press"], "X": [0, 50], "Y": [0, 50], "Length": [4, 4], "Width": [4, 4]})


def test_a_machine_without_a_place_is_not_at_zero():
    from industrial_platform_excellence import bbox_collision_check, flow_distance

    assert bbox_collision_check(LAYOUT).empty and bbox_collision_check(pd.concat([LAYOUT, pd.DataFrame([{"Asset": None}])])).empty
    no_place = LAYOUT.assign(X=[0, None], Y=[0, None])
    with pytest.raises(ValueError, match="for: Press"):
        bbox_collision_check(no_place)  # It was reported as a collision with the lathe.
    with pytest.raises(ValueError, match="for: Press"):
        flow_distance(no_place, ["Lathe", "Press"])
    with pytest.raises(ValueError, match="no asset named Pres"):
        flow_distance(LAYOUT, ["Lathe", "Pres"])
    assert flow_distance(LAYOUT, ["Lathe", "Press"])["Total Distance"] == pytest.approx(50 * 2**0.5)


def test_a_vehicle_keeps_its_fields_and_gets_no_invented_battery_or_place():
    from types import SimpleNamespace

    from industrial_platform import sanitize_module_session_state

    st = SimpleNamespace(session_state={"agv_fleet": [{"id": "V1", "x": 3, "y": 4, "battery": 40, "payload": "Pallet", "destination": "Dock"}, {"id": "V2"}, {"id": "V3", "battery": "?", "x": None}]})
    sanitize_module_session_state(st)
    first, second, third = st.session_state["agv_fleet"]
    assert (first["agv_id"], first["x"], first["battery"], first["payload"], first["destination"]) == ("V1", 3, 40, "Pallet", "Dock")
    assert second["battery"] is None and third["battery"] is None and "x" not in second and "x" not in third


def test_a_cost_that_was_not_entered_is_not_free():
    from shoir_enterprise_services import calculate_tco

    costs = pd.DataFrame({"Driver": ["Energy", "Labor", None], "Annual Cost": [10.0, None, None], "Year 1 Cost": [0.0, 0.0, None]})
    with pytest.raises(ValueError, match="where there is none: Labor"):
        calculate_tco(costs)
    assert calculate_tco(costs.assign(**{"Annual Cost": [10.0, 5.0, None]}), 1, 0)[1]["TCO (Nominal)"] == 15


def test_a_disruption_study_without_a_cost_gives_no_cost():
    from shoir_remaining_tool_engines import simulate_industrial_disruptions

    base = {"baseline_capacity": 100, "baseline_demand": 90, "scenarios": [{"scenario": "no orders", "demand_change_pct": -100}, {"scenario": "outage", "capacity_loss_pct": 50}]}
    result = simulate_industrial_disruptions(base)
    assert result["results"][["throughput_cost", "lead_time_hours"]].isna().all(axis=None) and "No unit cost" in result["warning"] and "No lead time" in result["warning"]
    assert pd.isna(result["results"]["service_level_pct"][1]) and result["best_service_scenario"] == "outage"
    assert simulate_industrial_disruptions({**base, "scenarios": base["scenarios"][:1]})["best_service_scenario"] is None
    assert simulate_industrial_disruptions({**base, "unit_cost": 2})["results"]["throughput_cost"][0] == 180


def module_table(family, rows):
    from unittest.mock import patch

    import industrial_experience as experience

    blueprint = {**experience.fallback_module_blueprint("Synthetic"), "family": family}
    with patch.object(experience, "fallback_module_blueprint", lambda module: blueprint):
        result = experience.analyze_fallback_module("Synthetic", pd.DataFrame(rows))
    return result, next(value for value in result.values() if isinstance(value, pd.DataFrame))


def test_a_missing_sensor_reading_does_not_lower_the_risk():
    rows = [{"Asset": f"A{n}", "Temperature_C": 50 + n, "Vibration_mm_s": float(n)} for n in range(10)]
    full = module_table("maintenance", rows)[1]["Relative_Triage_Index_0_100"][9]
    rows[9]["Vibration_mm_s"] = None
    result, table = module_table("maintenance", rows)
    assert full == 100 and table["Relative_Triage_Index_0_100"][9] == 100  # It was 50.
    assert "Rows with a missing indicator" in str(result)


def test_a_missing_lead_time_is_not_enough_stock():
    rows = [{"SKU": "A", "On_Hand_Units": 5, "Daily_Demand_Units": 2, "Lead_Time_Days": None}, {"SKU": "B", "On_Hand_Units": 5, "Daily_Demand_Units": 2, "Lead_Time_Days": 4}]
    result, table = module_table("inventory", rows)
    assert pd.isna(table["Reorder_Review"][0]) and bool(table["Reorder_Review"][1])
    assert "SKUs without a reorder point (missing numbers)': 1" in str(result)


def test_totals_leave_out_and_count_the_rows_with_a_gap():
    result, table = module_table("economics", [{"Project": "A", "CapEx": 100, "Annual_Benefit": 50, "Annual_Operating_Cost": 10}, {"Project": "B", "CapEx": 900, "Annual_Benefit": 50, "Annual_Operating_Cost": None}])
    assert "'Rows left out (missing numbers)': 1" in str(result) and "'Total annual net benefit': 40.0" in str(result) and "'Weighted simple payback (years)': 2.5" in str(result)
    result, table = module_table("schedule", [{"Order": "A", "Processing_Min": 30, "Setup_Min": 5}, {"Order": "B", "Processing_Min": None, "Setup_Min": 5}])
    assert pd.isna(table["Work_Content_Minutes"][1]) and "'Total work content (min)': 35.0" in str(result)
    # B has no scenario value, so its baseline must not count as a saving.
    result, _ = module_table("sustainability", [{"Activity": "A", "Baseline_tCO2e": 10, "Scenario_tCO2e": 9}, {"Activity": "B", "Baseline_tCO2e": 10, "Scenario_tCO2e": None}])
    assert "'Scenario change (%)': -10.0" in str(result)


def test_an_empty_target_is_saved_as_empty(tmp_path, monkeypatch):
    import sqlite3

    import shoir_unified_product as product

    monkeypatch.setattr(product, "_db", lambda: sqlite3.connect(tmp_path / "synthetic.db"))
    monkeypatch.setattr(product, "ensure_unified_db", lambda: None)
    with product._db() as conn:
        conn.execute("CREATE TABLE unified_implementation_actions(action_id TEXT PRIMARY KEY,study_id TEXT,action TEXT,owner TEXT,due_date TEXT,status TEXT,kpi TEXT,baseline REAL,target REAL,actual REAL,notes TEXT,created_at TEXT,updated_at TEXT)")
    product._save_implementation("S", pd.DataFrame([{"Action": "Measure", "Baseline": 5.0, "Target": 0.0, "Actual": None}]))
    saved = product._implementation_df("S").iloc[0]
    assert (saved["Baseline"], saved["Target"]) == (5, 0) and pd.isna(saved["Actual"])
    assert product._implementation_df("S")["Actual"].dtype == float  # The table keeps a number column.
    with pytest.raises(ValueError, match="Actual needs a number such as 5.5, not: 5,5"):
        product._save_implementation("S", pd.DataFrame([{"Action": "Measure", "Actual": "5,5"}]))
    assert product._implementation_df("S").iloc[0]["Baseline"] == 5  # Nothing was lost.
    product._save_implementation("S", pd.DataFrame([{"Action": "Measure", "Actual": "7"}]))
    assert product._implementation_df("S").iloc[0]["Actual"] == 7


@pytest.mark.parametrize("need, lot, order", [(1_000_000_000, 1, 1_000_000_000), (5_000_000_000, 7, 5_000_000_005), (1, 1_000_000_000, 1_000_000_000)])
def test_very_large_orders_are_not_rounded_down(need, lot, order):
    bom = [{"component": "Pin", "qty_per_parent": 1, "lead_time_periods": 0, "lot_size_multiple": lot}]
    assert plan_material_requirements(bom, need)["components"]["Planned order receipt"].tolist() == [order]


def test_slotting_does_not_describe_a_total_that_is_not_given():
    warning = optimize_warehouse_slotting([without(ITEM, "current_distance_m"), {**ITEM, "sku": "B", "picks_per_day": 1}], [SLOT])["warning"]
    assert "not given in total" in warning and "leaves out" not in warning


def test_a_measurement_without_a_part_is_refused():
    from shoir_target_engines import analyze_crossed_gage_rr

    rows = [{"part": part, "operator": person, "trial": trial, "measurement": 1 + trial / 10 + (part is None)} for part in ("A", None) for person in ("X", "Y") for trial in (1, 2)]
    with pytest.raises(ValueError):
        analyze_crossed_gage_rr(rows, part_field="part", operator_field="operator", trial_field="trial", measurement_field="measurement")


def test_an_unreadable_number_in_a_constraint_is_not_zero():
    from shoir_engine_studio import _constraint_system

    row = {"Constraint": "Steel", "Sense": "<=", "RHS": 10, "x": 2, "y": None}
    assert _constraint_system(pd.DataFrame([row]), ["x", "y"])[0][3] == {"x": 2, "y": 0}
    with pytest.raises(ValueError, match="number of x in constraint Steel cannot be read: 2,5"):
        _constraint_system(pd.DataFrame([{**row, "x": "2,5"}]), ["x", "y"])
    with pytest.raises(ValueError, match="needs a number in RHS"):
        _constraint_system(pd.DataFrame([{**row, "RHS": None}]), ["x"])


def test_the_twin_names_a_buffer_without_a_stock_entry():
    from shoir_enterprise_ops import run_twin_what_if

    queues = pd.DataFrame([{"queue_id": "Q", "station": "S", "arrival_rate": 5, "service_rate": 6}])
    buffers = pd.DataFrame([{"buffer_id": "B1", "to_ws": "S", "current_wip": 4}, {"buffer_id": "B2", "to_ws": "S", "current_wip": None}])
    result = run_twin_what_if(queues, buffers, pd.DataFrame(), ticks=2)
    table = result if isinstance(result, pd.DataFrame) else next(value for value in (result.values() if isinstance(result, dict) else result) if isinstance(value, pd.DataFrame))
    assert set(table["Buffers Without a Stock Entry"]) == {"B2"}


@pytest.mark.parametrize("family, rows, name, value", [
    ("facility", [{"Department": "A", "Flow": 10, "Distance": 2}, {"Department": "B", "Flow": None, "Distance": 3}], "Total weighted flow-distance (flow × metres)", 20.0),
    ("facility", [{"Department": "A", "Flow": 10, "Distance": None}], "Total weighted flow-distance (flow × metres)", None),
    ("facility", [{"Department": "A", "Area": None}], "Total listed area (m²)", None),
    ("workforce", [{"Task": "A", "Cycle_Time": 5, "Headcount": None}], "Total listed headcount", None),
    ("simulation", [{"Scenario": "A", "Demand": 9, "Capacity": 5}, {"Scenario": "B", "Demand": None, "Capacity": 5}], "Total capacity shortfall units", 4.0),
    ("production", [{"Line": "A", "Planned_Units": 10, "Good_Units": 9}, {"Line": "B", "Planned_Units": 10, "Good_Units": None}], "Weighted good-unit yield (%)", 90.0),
    ("logistics", [{"Route": "A", "Distance": None, "Cost_per_km": 2}], "Estimated transport cost (table currency)", None),
    ("sustainability", [{"Activity": "A", "Baseline_tCO2e": 1, "Scenario_tCO2e": None}], "Baseline total tCO2e", None),
    ("economics", [{"Project": "A", "CapEx": None, "Annual_Benefit": 5}], "Total initial CapEx", None),
    ("schedule", [{"Machine": "A", "Processing_Min": None}], "Total work content (min)", None),
])
def test_totals_say_what_they_leave_out_and_are_not_zero_without_numbers(family, rows, name, value):
    metrics = module_table(family, rows)[0]["metrics"]
    assert metrics[name] == value and metrics["Rows left out (missing numbers)"] == 1


def test_rows_left_out_are_counted_once_and_an_unmeasured_part_has_not_failed():
    rows = [{"Activity": "A", "Quantity": None, "Emission_Factor": 1, "Baseline_tCO2e": 1, "Scenario_tCO2e": 1}, {"Activity": "B", "Quantity": 1, "Emission_Factor": 1, "Baseline_tCO2e": None, "Scenario_tCO2e": 1}]
    assert module_table("sustainability", rows)[0]["metrics"]["Rows left out (missing numbers)"] == 2
    _, table = module_table("quality", [{"Part": "A", "Measurement": 5, "LSL": 4, "USL": 6}, {"Part": "B", "Measurement": None, "LSL": 4, "USL": 6}])
    assert bool(table["Within_Spec"][0]) and pd.isna(table["Within_Spec"][1])
    _, table = module_table("schedule", [{"Machine": "A", "Processing_Min": 5}, {"Machine": "B", "Processing_Min": None}])
    assert pd.isna(table["Total_Work_Content_Min"][1])
