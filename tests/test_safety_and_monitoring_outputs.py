"""Reference and refusal tests for safety, monitoring and optimiser-status outputs.

Expected values are worked by hand in the comments or found by listing every plan.
"""
import itertools
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "shoir-app-check" / "scripts"))

import shoir_enterprise_layer as layer
import shoir_enterprise_ops as ops
import shoir_investor_demo as demo
import shoir_resilience_suite as rs
import shoir_target_engines as engines
import shoir_venture_studio as venture


# --------------------------------------------------------------------------- optimiser status

CUTTING = (12, [{"name": "A", "length": 6, "quantity": 4}])
NETWORK = (
    [{"supplier": "S1", "supply_capacity": 60}, {"supplier": "S2", "supply_capacity": 60}],
    [{"site": "A", "demand": 50}, {"site": "B", "demand": 40}],
    [{"supplier": s, "site": d, "unit_cost": c, "capacity": 100, "available": True}
     for s, d, c in (("S1", "A", 1), ("S1", "B", 3), ("S2", "A", 2), ("S2", "B", 2))],
)
DIAGNOSTICS = (
    {"x": {"low": 0, "up": 10, "category": "Integer"}},
    {"x": 3},
    [{"name": "at_least", "coefficients": {"x": 1}, "sense": ">=", "rhs": 4}],
)
FACILITY = (
    [{"id": "F1", "fixed_opening_cost": 10, "capacity": 10}],
    [{"id": "C1", "demand": 5}],
    [{"facility": "F1", "customer": "C1", "unit_cost": 2, "capacity": 10}],
)


@pytest.fixture
def cbc_times_out(monkeypatch):
    """Make CBC's solution file start the way it does when the time limit ends the search."""
    from pulp.apis.coin_api import COIN_CMD

    parse = COIN_CMD.get_status

    def stopped(self, filename):
        lines = Path(filename).read_text().split("\n")
        lines[0] = "Stopped on time - objective value 1.00000000"
        Path(filename).write_text("\n".join(lines))
        return parse(self, filename)

    monkeypatch.setattr(COIN_CMD, "get_status", stopped)


@pytest.mark.parametrize("solve, args, options", [
    (engines.solve_cutting_stock, CUTTING, {}),
    (engines.optimize_supply_chain_network, NETWORK, {"unmet_demand_penalty_per_unit": 1000}),
    (engines.run_solver_diagnostics, DIAGNOSTICS, {}),
    (engines.optimize_facility_location_flow, FACILITY, {}),
])
def test_a_timed_out_solution_is_not_called_optimal(cbc_times_out, solve, args, options):
    result = solve(*args, **options)
    assert result["status"] == "FEASIBLE_NOT_PROVEN_OPTIMAL"
    assert "not proven optimal" in " ".join(str(result.get(k, "")) for k in ("message", "warning", "interpretation", "warnings")).lower()


@pytest.mark.parametrize("solve, args, options, expected", [
    (engines.solve_cutting_stock, CUTTING, {}, "OPTIMAL"),
    (engines.optimize_supply_chain_network, NETWORK, {"unmet_demand_penalty_per_unit": 1000}, "OPTIMAL"),
    (engines.run_solver_diagnostics, DIAGNOSTICS, {}, "OPTIMAL_FEASIBLE"),
    (engines.optimize_facility_location_flow, FACILITY, {}, "OPTIMAL_FEASIBLE"),
])
def test_a_finished_search_is_still_called_optimal(solve, args, options, expected):
    assert solve(*args, **options)["status"] == expected


# --------------------------------------------------------------------------- supply and relief allocation

def relief(**options):
    data = rs._default_data(rs.HUMANITARIAN)
    # The screen opens with demand up 10%: 462 + 418 + 330 = 1,210 units.
    return rs.solve_transport_allocation(data["suppliers"], data["demands"], demand_scale=1.1, **options)


def test_relief_that_arrives_late_is_not_service():
    # Lead days are 8, 12 and 5. Due days are 2, 3 and 5. Only the 5-day hub reaches Region C in
    # time, and its 420 units cover the 330 needed. Service = 330 / 1,210 = 27.27%.
    result = relief()
    m = result["metrics"]
    assert m["service_level_pct"] == pytest.approx(330 / 1210 * 100)
    assert (m["on_time_units"], m["late_units"], m["delivered"], m["unmet_demand"]) == (330, 0, 330, 880)
    assert result["unreachable_on_time"] == ["Relief Region A", "Relief Region B"]


def test_late_relief_is_used_only_on_request_and_shown_apart():
    # Total capacity is 1,670, so everything can be delivered: 330 on time and 880 late.
    m = relief(allow_late_routes=True)["metrics"]
    assert m["service_level_pct"] == pytest.approx(330 / 1210 * 100)
    assert m["delivered_pct"] == pytest.approx(100)
    assert (m["on_time_units"], m["late_units"], m["unmet_demand"]) == (330, 880, 0)


SMALL_SUPPLY = pd.DataFrame({
    "Supplier": ["S1", "S2"], "Capacity": [4, 3], "Unit Cost": [5.0, 2.0], "Lead Days": [2, 6],
    "Risk %": [0, 0], "Carbon kg/unit": [0, 0], "Local Share %": [100, 100],
})
SMALL_DEMAND = pd.DataFrame({"Destination": ["A", "B"], "Demand": [3, 4], "Priority": [2, 5], "Due Days": [3, 7]})


@pytest.mark.parametrize("allow_late", [False, True])
def test_allocation_matches_a_list_of_every_plan(allow_late):
    cost, lead, due, capacity, demand, priority = [5, 2], [2, 6], [3, 7], [4, 3], [3, 4], [2, 5]
    routes = list(itertools.product(range(2), range(2)))
    best = None
    for plan in itertools.product(range(5), repeat=4):
        units = dict(zip(routes, plan))
        sent = [units[i, 0] + units[i, 1] for i in range(2)]
        received = [units[0, j] + units[1, j] for j in range(2)]
        late = [sum(units[i, j] for i in range(2) if lead[i] > due[j]) for j in range(2)]
        if any(sent[i] > capacity[i] for i in range(2)) or any(received[j] > demand[j] for j in range(2)):
            continue
        if sum(late) and not allow_late:
            continue
        # Priority-weighted need left open comes first (a late unit leaves half of it open), then cost.
        need = sum((demand[j] - received[j] + 0.5 * late[j]) * (1 + priority[j] / 5) for j in range(2))
        spend = sum(units[i, j] * cost[i] for i, j in routes)
        if best is None or (round(need, 9), spend) < best[0]:
            best = ((round(need, 9), spend), units, sum(received) - sum(late), sum(late))

    result = rs.solve_transport_allocation(
        SMALL_SUPPLY, SMALL_DEMAND, lead_weight=0, risk_weight=0, carbon_weight=0, allow_late_routes=allow_late,
    )
    assert result["status"] == "Optimal"
    m = result["metrics"]
    assert (m["on_time_units"], m["late_units"], m["modeled_cost"]) == (best[2], best[3], best[0][1])
    table = result["routes"]
    for (i, j), units in best[1].items():
        row = table[table["Supplier"].eq(f"S{i + 1}") & table["Destination"].eq("AB"[j])]
        assert row["Allocated units"].sum() == units


def test_an_unknown_date_is_never_on_time_and_is_named():
    supply, demand = SMALL_SUPPLY.astype({"Lead Days": float}), SMALL_DEMAND.astype({"Due Days": float})
    supply.loc[0, "Lead Days"] = np.nan
    demand.loc[1, "Due Days"] = np.nan
    # S1 has no lead time, and S2 (6 days) misses A (3 days). B has no due date.
    result = rs.solve_transport_allocation(supply, demand, allow_late_routes=True)
    assert result["metrics"]["on_time_units"] == 0
    assert {"S1: Lead Days", "B: Due Days"} <= set(result["data_gaps"])
    assert "Timing unknown" in set(result["routes"]["Arrival"])


def test_a_blank_demand_leaves_service_unknown():
    demand = SMALL_DEMAND.astype({"Demand": float})
    demand.loc[1, "Demand"] = np.nan
    result = rs.solve_transport_allocation(SMALL_SUPPLY, demand)
    assert math.isnan(result["metrics"]["service_level_pct"])
    assert "B: Demand" in result["data_gaps"]
    assert math.isnan(rs.solve_transport_allocation(SMALL_SUPPLY, SMALL_DEMAND.iloc[0:0])["metrics"]["service_level_pct"])


def test_allocation_stopped_by_the_time_limit_says_so(monkeypatch):
    solve = rs.milp

    def stopped(*args, **kwargs):
        result = solve(*args, **kwargs)
        result.status, result.success, result.mip_gap = 1, False, 0.07
        return result

    monkeypatch.setattr(rs, "milp", stopped)
    result = rs.solve_transport_allocation(SMALL_SUPPLY, SMALL_DEMAND)
    assert result["status"] == "Best found within the time limit (not proven optimal)"
    assert result["metrics"]["optimality_gap_pct"] == pytest.approx(7)


def test_local_capability_counts_only_parts_that_arrive_in_time():
    data = rs._default_data(rs.LSIMS)
    suppliers = data["suppliers"].copy()
    suppliers.loc[suppliers["Part family"].str.startswith("Polymer"), "Lead days"] = 30
    # Demand is 240 + 260 + 190 = 690. The 190 polymer parts now need 30 days against 10.
    strict = rs.analyze_local_capability(suppliers, data["demands"])["metrics"]
    late = rs.analyze_local_capability(suppliers, data["demands"], allow_late_routes=True)["metrics"]
    assert strict["demand_fulfilled_pct"] == late["demand_fulfilled_pct"] == pytest.approx(500 / 690 * 100)
    assert (strict["delivered_pct"], late["delivered_pct"]) == (pytest.approx(500 / 690 * 100), pytest.approx(100))
    assert late["late_units"] == 190


# --------------------------------------------------------------------------- asset health

HOT_ASSET = {"Asset": "Pump", "Vibration mm/s": 12.0, "Temperature C": 95.0, "Operating load %": 95.0, "Availability %": 85.0}


def test_readings_beyond_the_limits_raise_an_alarm_whatever_the_index_says():
    # Index = 100 x (0.30 x (12/12)/1.5 + 0.25 x (75/100)/1.5 + 0.20 x 0.95 + 0.25 x 0.15)
    #       = 20 + 12.5 + 19 + 3.75 = 55.25, below the 65 that used to be the only trigger.
    result = rs.score_asset_health(pd.DataFrame([HOT_ASSET]))
    row = result["results"].iloc[0]
    assert row["Modeled risk index %"] == pytest.approx(55.25)
    assert row["Condition status"] == "Alarm"
    assert "Vibration" in row["Alarm reasons"] and "Temperature" in row["Alarm reasons"]
    assert (result["metrics"]["assets_in_alarm"], result["metrics"]["high_risk_assets"]) == (1, 1)


@pytest.mark.parametrize("vibration, expected", [(7.09, "No limit exceeded"), (7.1, "Alarm")])
def test_the_alarm_starts_at_the_limit(vibration, expected):
    asset = {**HOT_ASSET, "Vibration mm/s": vibration, "Temperature C": 40.0}
    assert rs.score_asset_health(pd.DataFrame([asset]))["results"]["Condition status"].iloc[0] == expected


def test_a_lost_sensor_is_insufficient_data_and_never_lowers_the_risk():
    lost = {**HOT_ASSET, "Asset": "Fan", "Vibration mm/s": np.nan, "Temperature C": "n/a"}
    result = rs.score_asset_health(pd.DataFrame([HOT_ASSET, lost]))
    row = result["results"].iloc[1]
    assert row["Condition status"] == "Insufficient data"
    assert math.isnan(row["Modeled risk index %"]) and math.isnan(row["Modeled health index %"])
    assert row["Missing readings"] == "Vibration mm/s, Temperature C"
    # Six of the eight readings are there. The mean covers the one asset with an index: 100 - 55.25.
    assert result["metrics"]["telemetry_coverage_pct"] == pytest.approx(75)
    assert result["metrics"]["asset_health_index_pct"] == pytest.approx(44.75)
    assert result["metrics"]["assets_insufficient_data"] == 1


def test_one_reading_is_enough_for_an_alarm():
    asset = {"Asset": "Fan", "Vibration mm/s": 9.0}
    result = rs.score_asset_health(pd.DataFrame([asset]))
    assert result["results"]["Condition status"].iloc[0] == "Alarm"
    assert math.isnan(result["metrics"]["asset_health_index_pct"])


def test_an_asset_can_have_its_own_limit_and_the_general_one_must_be_confirmed():
    asset = {**HOT_ASSET, "Temperature C": 40.0, "Vibration limit mm/s": 15.0}
    result = rs.score_asset_health(pd.DataFrame([asset]))
    assert result["results"]["Condition status"].iloc[0] == "No limit exceeded"
    note = result["limits"]["note"]
    assert "7.1 mm/s" in note and "not from a standard" in note and "Confirm" in note
    with pytest.raises(ValueError, match="above zero"):
        rs.score_asset_health(pd.DataFrame([asset]), vibration_limit_mm_s=0)


# --------------------------------------------------------------------------- urban mobility

@pytest.mark.parametrize("options, expected", [
    ({}, 2010.0),                                # 680 + 510 + 430 + 390, as entered
    ({"demand_shock_pct": 50}, 3015.0),          # 1.5 x the car trips
    ({"demand_shock_pct": 100}, 4020.0),         # still rising when the roads are full
    ({"car_mode_share_pct": 31}, 1005.0),        # half of the 62% reference share
])
def test_emissions_follow_car_trips(options, expected):
    junctions = rs._default_data(rs.URBAN_MOBILITY)["junctions"]
    result = rs.analyze_urban_mobility(junctions, **options)
    assert result["metrics"]["modeled_emissions_kg_hr"] == pytest.approx(expected)


def test_no_demand_is_not_full_service():
    junctions = rs._default_data(rs.URBAN_MOBILITY)["junctions"].assign(**{"Passenger demand/hr": 0})
    assert math.isnan(rs.analyze_urban_mobility(junctions)["metrics"]["served_demand_pct"])


# --------------------------------------------------------------------------- venture evidence

def test_detection_rate_cannot_pass_100_percent():
    result = venture.quality_evidence_calculation({"issues_detected": 10, "issues_confirmed": 5})
    assert math.isnan(result["error_detection_rate_percent"])
    assert "Check both counts" in result["error_detection_note"]
    # 8 of 10 true errors detected = 80%.
    assert venture.quality_evidence_calculation({"issues_detected": 8, "issues_confirmed": 10})["error_detection_rate_percent"] == 80
    empty = venture.quality_evidence_calculation({})
    assert math.isnan(empty["error_detection_rate_percent"]) and math.isnan(empty["rework_avoided_hours"])


def test_return_and_payback_are_unknown_without_data():
    result = venture.value_summary(pd.DataFrame())
    assert math.isnan(result["roi_percent"]) and math.isnan(result["payback_months"])
    # A priced change of zero with a cost of 100 loses all of it, and never pays back.
    row = {"baseline_value": 5, "post_value": 5, "unit_value": 2, "currency": "SAR", "implementation_cost": 100}
    result = venture.value_summary(pd.DataFrame([row]))
    assert result["roi_percent"] == pytest.approx(-100)
    assert math.isnan(result["payback_months"])


# --------------------------------------------------------------------------- control tower

@pytest.mark.parametrize("text, level", [
    ("CRITICAL FAILURE", "Attention"), ("critical_failure", "Attention"), ("not running", "Attention"),
    ("abnormal", "Attention"), ("Unhealthy", "Attention"), ("Maintenance", "Review"),
    ("Running", "Healthy"), ("No fault", None), ("100% scrap", None), ("Observed", None), ("Ready", None),
    ("inactive", None), ("", None), (None, None),
])
def test_only_a_stated_condition_is_read_as_one(text, level):
    assert layer.recorded_health_state(text) == level


def test_control_tower_reads_the_recorded_state(tmp_path, monkeypatch):
    monkeypatch.setattr(layer, "DEFAULT_DB", str(tmp_path / "tower.db"))
    monkeypatch.setattr(layer, "_remote", lambda: False)
    for kind, name, state in (
        ("Maintenance", "Press", {"state": "CRITICAL FAILURE"}),
        ("Quality", "Line 1", {"state": "100% scrap"}),
        ("Energy", "Meter 1", {"status": "Normal"}), ("Energy", "Meter 2", {"kwh": 5}),
        ("Carbon", "Stack", {"status": "Normal"}),
    ):
        layer.upsert_canonical_entity("alice", kind, name, "test", state, workspace="plant")
    tower = layer.build_control_tower_health_from_canonical("alice", "plant").set_index("Area")
    assert (tower.at["Maintenance", "Status"], tower.at["Maintenance", "Health %"]) == ("Attention", 0)
    assert tower.at["Quality", "Status"] == "No health data" and math.isnan(tower.at["Quality", "Health %"])
    # One of two energy meters states its condition, so the area is not reported as healthy.
    assert tower.at["Energy", "Status"] == "Review" and tower.at["Energy", "Records with a stated condition"] == 1
    assert (tower.at["Carbon", "Status"], tower.at["Carbon", "Health %"]) == ("Healthy", 100)
    assert tower.at["Workforce", "Status"] == "No Data" and math.isnan(tower.at["Workforce", "Health %"])


def test_records_alone_are_not_health():
    health = layer.build_control_tower_health({"Quality": {"records": 40, "status": "Ready"}}).set_index("Area")
    assert health.at["Quality", "Health"] == "No health data"
    assert math.isnan(health.at["Quality", "Health Score"])


def test_module_tables_give_health_only_where_they_measure_it():
    tower = ops.build_control_tower_health({
        "workstations": [{"status": "Running"}, {"status": "Running"}, {"status": "Breakdown"}, {"status": "Unknown"}],
        "quality": [{"defects": 100}] * 5,
        "energy": [{"machine": "Press", "kwh_per_hr": 1e9}],
        "carbon": [{"facility": "Plant", "scope_1_tco2": 1e9}],
        "supply": [{"name": "Hub", "utilization": None}],
        "inventory": [{"Optimal Safety Stock / Node": 30, "Nodes Count": 3}],
        "maintenance": [{"health": 95, "status": "Healthy"}, {"health": 95, "status": "Critical"}],
    }).set_index("Area")
    # Two of the three workstations with a stated condition are running, and one is in fault.
    assert tower.at["Production", "Health %"] == pytest.approx(200 / 3)
    assert tower.at["Production", "Status"] == "Attention"
    # The mean of 95 hides a critical asset. The stated fault wins.
    assert tower.at["Maintenance", "Status"] == "Attention"
    for area in ("Quality", "Energy", "Carbon", "Supply", "Inventory"):
        assert tower.at[area, "Status"] == "No health data", area
        assert pd.isna(tower.at[area, "Health %"]), area


def test_operator_status_keeps_unknown_apart_from_bad():
    health = pd.DataFrame({
        "Health %": [np.nan, np.nan, 95.0, 95.0, 50.0, 100.0],
        "Status": ["No Data", "No health data", "Attention", "Observed", "Observed", "Review"],
    })
    assert ops.control_tower_operator_status(health, 70).tolist() == [
        "No Data", "No health data", "Attention", "Healthy", "Attention", "Review",
    ]


# --------------------------------------------------------------------------- twin what-if

def test_each_queue_is_simulated_on_its_own():
    # Q1: 50 in, 40 served: 125%, and it grows by 10 each tick. Q2: 10 in, 60 served, stays empty.
    # Pooled, 60 in against 100 served looked like 60% with nothing waiting.
    queues = pd.DataFrame({"queue_id": ["Q1", "Q2"], "arrival_rate": [50, 10], "service_rate": [40, 60]})
    run = ops.run_twin_what_if(queues, None, None, ticks=5)
    assert run["Utilization %"].tolist() == [125.0] * 5
    assert run["WIP"].tolist() == [10, 20, 30, 40, 50]
    assert set(run["Bottleneck Queue"]) == {"Q1"}


def test_stock_starts_at_the_queue_it_feeds_and_gaps_are_named():
    queues = pd.DataFrame({
        "queue_id": ["Q1", "Q2", "Q3"], "station": ["Mill", "Weld", "Paint"],
        "arrival_rate": [5, 5, None], "service_rate": [10, 5, 5],
    })
    buffers = pd.DataFrame({"to_ws": ["Mill", "Weld", "Store"], "current_wip": [12, 7, 3]})
    run = ops.run_twin_what_if(queues, buffers, None, ticks=3)
    # Mill clears 5 a tick: 12, 7, 2, 0. Weld is in balance and keeps 7. The 3 in the store stay there.
    assert run["WIP · Q1"].tolist() == [7, 2, 0]
    assert run["WIP · Q2"].tolist() == [7, 7, 7]
    assert run["WIP"].tolist() == [17, 12, 10]
    assert run["WIP Outside Simulated Queues"].iloc[0] == 3
    assert run["Queues Not Simulated"].iloc[0] == "Q3"


# --------------------------------------------------------------------------- telemetry anomalies

def test_one_extreme_reading_in_ten_is_an_anomaly():
    # Ordinary z = 2.846 here, and it can never pass (10-1)/sqrt(10) = 2.846. The median is 50 and the
    # MAD is 0, so the mean absolute deviation, 495, sets the scale: 4950 / (1.253314 x 495) = 7.98.
    out = ops.build_realtime_monitoring(pd.DataFrame({"Value": [50.0] * 9 + [5000.0]}))
    assert out["Anomaly"].tolist() == [False] * 9 + [True]
    assert out["Robust Z-Score"].iloc[-1] == pytest.approx(7.979, abs=0.001)


def test_the_score_is_built_on_the_median_and_mad():
    # Median 14.5. Sorted distances: 0.5 0.5 1.5 1.5 2.5 2.5 3.5 3.5 4.5 85.5, so MAD = 2.5.
    # z(100) = 0.6745 x 85.5 / 2.5 = 23.068 and z(10) = -0.6745 x 4.5 / 2.5 = -1.214.
    out = ops.build_realtime_monitoring(pd.DataFrame({"Value": [10, 11, 12, 13, 14, 15, 16, 17, 18, 100]}))
    assert out["Robust Z-Score"].iloc[-1] == pytest.approx(23.068, abs=0.001)
    assert out["Robust Z-Score"].iloc[0] == pytest.approx(-1.214, abs=0.001)
    assert out["Anomaly"].sum() == 1


def test_each_asset_and_metric_is_judged_against_itself():
    # 80 is normal for B and impossible for A. Pooled, A's 80 sits among B's readings.
    steady = [10.0, 10.2, 9.9, 10.1, 9.8, 10.0, 10.1, 9.9, 10.2]
    frame = pd.DataFrame({
        "Asset": ["A"] * 10 + ["B"] * 10, "Metric": ["Temp"] * 20,
        "Value": steady + [80.0] + [x + 70 for x in steady] + [80.1],
    })
    out = ops.build_realtime_monitoring(frame)
    assert out.index[out["Anomaly"]].tolist() == [9]


def test_too_few_or_missing_readings_are_not_called_normal():
    out = ops.build_realtime_monitoring(pd.DataFrame({"Value": [1.0, 1.0, 900.0, None]}))
    assert out["Anomaly Status"].tolist() == ["Insufficient data (3 of 10 readings)"] * 3 + ["No reading"]
    assert out["Robust Z-Score"].isna().all()


def test_each_sensor_is_held_to_its_own_limit():
    sensors = pd.DataFrame({
        "sensor_id": ["S1", "S2", "S3"], "type": ["Vibration", "Pressure", "Temperature"],
        "reading": [5.1, 182.0, None], "threshold": [4.5, 210.0, 85.0],
    })
    breach = ops.build_realtime_monitoring(sensors)["Threshold Breach"]
    assert breach.iloc[0] and not breach.iloc[1] and pd.isna(breach.iloc[2])


# --------------------------------------------------------------------------- freight

def test_freight_cost_uses_a_rate_and_great_circle_distance():
    # One degree of longitude at 60 degrees north: 6371 x pi/180 x cos(60) = 55.60 km, not 111.
    # 55.597 km x 1,000 t x $0.18 per t-km = $10,007.5.
    nodes = pd.DataFrame([{"name": "Hub", "lat": 60.0, "lon": 10.0}, {"name": "Lost", "lat": None, "lon": 10.0}])
    markets = pd.DataFrame([
        {"market": "M", "lat": 60.0, "lon": 11.0, "demand_tons_yr": 1000},
        {"market": "N", "lat": 60.0, "lon": 11.0, "demand_tons_yr": None},
    ])
    routes, skipped = ops.freight_options(nodes, markets, 0.18)
    assert routes["Distance km"].iloc[0] == pytest.approx(55.597, abs=0.001)
    assert routes["Scenario Freight Cost"].iloc[0] == pytest.approx(10007.5, abs=0.5)
    assert math.isnan(routes["Scenario Freight Cost"].iloc[1])
    assert skipped == ["Lost"]


# --------------------------------------------------------------------------- the same results on the screens

@pytest.fixture
def app(monkeypatch, tmp_path):
    """Open modules in the real app, with the working directory and the edge call restored afterwards."""
    import durable_account_store

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(durable_account_store, "_edge_call", durable_account_store._edge_call)
    from open_module import open_module

    return open_module


def metrics(at):
    return {m.label: m.value for m in at.metric}


def texts(at, *kinds):
    return " ".join(str(e.value) for kind in kinds for e in getattr(at, kind))


def by_key(elements, ending):
    return next(e for e in elements if str(e.key).endswith(ending))


def table_with(at, column):
    return next(d.value for d in at.dataframe if column in d.value.columns)


def test_relief_screen_separates_on_time_from_delivered(app):
    at = app(rs.HUMANITARIAN)
    assert not at.exception
    assert (metrics(at)["On-time service"], metrics(at)["Delivered in total"]) == ("27.3%", "27.3%")
    assert "Relief Region A, Relief Region B" in texts(at, "error")
    by_key(at.checkbox, "allow_late").check().run()
    assert not at.exception
    assert (metrics(at)["On-time service"], metrics(at)["Delivered in total"]) == ("27.3%", "100.0%")
    assert metrics(at)["Delivered late"] == "880.0 units"


def test_a_blank_demand_shows_as_not_available_and_can_be_saved(app):
    at = app(rs.HUMANITARIAN)
    demands = rs._default_data(rs.HUMANITARIAN)["demands"].astype({"Demand": float})
    demands.loc[0, "Demand"] = np.nan
    at.session_state[rs._state_key(rs.HUMANITARIAN, "data_demands")] = demands
    at.run()
    assert not at.exception
    assert metrics(at)["On-time service"] == "n/a"
    assert "Relief Region A: Demand" in texts(at, "warning")
    by_key(at.button, "save_snapshot").click().run()
    assert not at.exception
    assert "Saved run" in texts(at, "success")


def test_asset_screen_shows_alarms_and_the_limits_used(app):
    at = app(rs.AKDT)
    assert not at.exception
    # CNC cell B (7.6 mm/s) and compressor D (8.8 mm/s, 92 °C) are over the starting limits.
    assert metrics(at)["Assets in alarm"] == "2 of 4"
    assert "Confirm them for your machine class" in texts(at, "warning")
    by_key(at.number_input, "vibration_limit").set_value(8.0)
    by_key(at.checkbox, "limits_confirmed").check().run()
    assert not at.exception
    assert metrics(at)["Assets in alarm"] == "1 of 4"
    assert "Confirm them for your machine class" not in texts(at, "warning")


def test_urban_screen_emissions_rise_with_demand(app):
    at = app(rs.URBAN_MOBILITY)
    assert metrics(at)["Emissions proxy"] == "2,010 kg/hr"
    by_key(at.slider, "mobility_shock").set_value(50).run()
    assert not at.exception
    assert metrics(at)["Emissions proxy"] == "3,015 kg/hr"


def test_venture_screen_refuses_an_impossible_rate(app):
    at = app("Venture Studio")
    assert not at.exception
    assert metrics(at)["Pilot ROI"] == "n/a"

    def save(detected, total):
        next(n for n in at.number_input if n.label.startswith("True errors detected")).set_value(detected)
        next(n for n in at.number_input if n.label.startswith("All true errors")).set_value(total)
        next(t for t in at.text_input if t.label == "Quality evidence source reference").set_value("Audit 1")
        next(b for b in at.button if "Save quality evidence" in b.label).click().run()

    save(10, 5)
    assert "Nothing was saved" in texts(at, "error")
    assert "Error detection rate" not in metrics(at)
    save(8, 10)
    assert not at.exception
    assert (metrics(at)["Error detection rate"], metrics(at)["Rework avoided"]) == ("80.0%", "n/a")


def test_investor_demo_calls_its_outcome_simulated(app):
    at = app("Industrial Control Center")
    by_key(at.button, "preset_flagship").click().run()
    by_key(at.button, "investor_control_center_full").click().run()
    assert not at.exception
    outcome = table_with(at, "Simulated outcome")
    assert "Verified" not in outcome.columns
    # OTIF is the expected value less 0.25 points. It is arithmetic, not a measurement.
    otif = outcome.set_index("KPI").loc["OTIF %"]
    assert otif["Simulated outcome"] == pytest.approx(otif["Expected"] - 0.25, abs=0.011)
    assert metrics(at)["Measured KPIs"] == "None"
    # The demo story follows "Preventive Rescue", and the optimiser picks something else.
    assert metrics(at)["Optimizer's choice"] == "Capacity Expansion"
    assert "The optimizer did not choose that plan" in texts(at, "info")
    assert "Optimizer recommendation" not in texts(at, "success")
    at.run()
    assert not at.exception


def _run_the_demo(app):
    at = app("Industrial Control Center")
    by_key(at.button, "preset_flagship").click().run()
    by_key(at.button, "investor_control_center_full").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_investor_demo_shows_no_time_saving_that_nobody_measured(app):
    """V7-030. The impact stage showed a fixed 7.0 h analyst time, a fixed 8 min platform time and the saving between them.
    Nobody measured either time, so until the visitor types their own two times the screen shows no saving at all."""
    at = _run_the_demo(app)
    shown = metrics(at)
    assert "Manual analyst estimate" not in shown and "Shoir-IE demo workflow" not in shown
    assert "Time saved with your figures" not in shown and "7.0 h" not in " ".join(shown.values())
    assert "Estimated time saved" not in texts(at, "success", "info", "warning", "markdown", "caption")
    assert "Enter both times" in texts(at, "info")


def test_investor_demo_works_out_the_time_difference_from_the_visitors_own_two_times(app):
    """Worked by hand. 2.0 h is 120 min; 30 min on the platform leaves 90 min = 1.5 h, and 90 / 120 = 75%.
    A second pair, so that the arithmetic is not one remembered answer: 5.0 h = 300 min and 40 min leave 260 min = 4.33 h
    (shown as 4.3 h), and 260 / 300 = 86.7% (shown as 87%)."""
    at = _run_the_demo(app)
    by_key(at.number_input, "_input_manual_hours").set_value(2.0).run()
    assert not at.exception and "Time saved with your figures" not in metrics(at), "one time is not enough"
    by_key(at.number_input, "_input_platform_minutes").set_value(30.0).run()
    assert not at.exception
    assert (metrics(at)["Time saved with your figures"], metrics(at)["Share of your analyst time"]) == ("1.5 h", "75%")
    by_key(at.number_input, "_input_manual_hours").set_value(5.0).run()
    by_key(at.number_input, "_input_platform_minutes").set_value(40.0).run()
    assert (metrics(at)["Time saved with your figures"], metrics(at)["Share of your analyst time"]) == ("4.3 h", "87%")
    # The platform taking longer than the analyst is not shown as a saving.
    by_key(at.number_input, "_input_platform_minutes").set_value(400.0).run()
    assert not at.exception and "Time saved with your figures" not in metrics(at)
    assert "not faster" in texts(at, "warning")


def test_the_time_difference_needs_two_usable_times():
    assert demo._time_difference(2.0, 30.0) == pytest.approx({"saved_hours": 1.5, "share": 0.75})
    assert demo._time_difference(2.0, 120.0) == pytest.approx({"saved_hours": 0.0, "share": 0.0})
    for manual, platform in ((0.0, 30.0), (2.0, 0.0), (-1.0, 30.0), (2.0, -5.0), (None, 30.0), (2.0, None),
                             ("two", 30.0), (float("nan"), 30.0), (2.0, float("inf"))):
        assert demo._time_difference(manual, platform) is None, (manual, platform)


def _rescue(avoided, cost):
    return {"rescue_case": {"baseline": {"Financial exposure SAR": 100.0}, "avoided_exposure": avoided, "intervention_cost": cost}}


def test_the_demo_roi_is_a_number_only_when_there_was_a_cost():
    # By hand: net value 150 - 50 = 100, and 100 / 50 = 2.0 = 200%.
    assert demo._impact(_rescue(150.0, 50.0))["roi"] == pytest.approx(200.0)
    # With no cost there is nothing to return a ratio on. It used to divide by 1 and report 50 000% for an avoided 500.
    assert demo._impact(_rescue(500.0, 0.0))["roi"] is None
    assert not {"manual_hours", "shoir_minutes", "time_saved_hours"} & set(demo._impact(_rescue(150.0, 50.0)))


def test_control_tower_screen_does_not_turn_unknown_into_attention(app):
    at = app("Control Tower")
    assert not at.exception
    at.session_state["maintenance_assets"] = [{"health": 95, "status": "Critical"}, {"health": 95, "status": "Healthy"}]
    at.session_state["energy_units"] = [{"machine": "Press", "kwh_per_hr": 78.0}]
    by_key(at.slider, "ct_attention_threshold").set_value(40).run()
    assert not at.exception
    status = table_with(at, "Operator Status").set_index("Area")["Operator Status"]
    assert (status["Maintenance"], status["Energy"], status["Quality"]) == ("Attention", "No health data", "No Data")


def _monitoring_page():
    import pandas as pd
    import streamlit as st
    import shoir_enterprise_ops as ops

    ops._load_persisted_telemetry = lambda *args: pd.DataFrame()
    st.session_state.setdefault("iot_sensors", [
        {"sensor_id": "S1", "type": "Vibration", "reading": 5.1, "threshold": 4.5},
        {"sensor_id": "S2", "type": "Pressure", "reading": 182.0, "threshold": 210.0},
    ])
    ops.render_realtime_monitoring_extension()


def _twin_page():
    import streamlit as st
    import shoir_enterprise_ops as ops

    st.session_state["des_queues"] = [
        {"queue_id": "Q1", "arrival_rate": 50, "service_rate": 40}, {"queue_id": "Q2", "arrival_rate": 10, "service_rate": 60},
    ]
    ops.render_digital_twin_extension()


def _freight_page():
    import streamlit as st
    import shoir_enterprise_ops as ops

    st.session_state["supply_nodes"] = [{"name": "Hub", "lat": 60.0, "lon": 10.0}]
    st.session_state["demand_markets"] = [{"market": "M", "lat": 60.0, "lon": 11.0, "demand_tons_yr": 1000}]
    ops.render_geospatial_extension()


def _two_rigs_page():
    import numpy as np
    import pandas as pd
    import shoir_enterprise_ops as ops

    steady = [20.0, 20.1, 19.9, 20.2, 19.8, 20.0, 20.1, 19.9, 20.0, 20.1, 19.9, 20.0]
    # Rig A holds near 20; rig B holds near 520 and its last reading (900) is the one real fault.
    values = steady + [v + 500 for v in steady[:11]] + [900.0]
    ops.render_realtime_monitoring_extension(pd.DataFrame({"Rig": ["A"] * 12 + ["B"] * 12, "Metric": "Temp", "Value": np.array(values)}), "Two Rigs")


def test_monitoring_screen_follows_the_users_choice_of_series_column(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(tmp_path)
    at = AppTest.from_function(_two_rigs_page, default_timeout=60).run()
    assert not at.exception
    # "Rig" is not a heading the screen knows, but it holds the readings apart: nothing is judged until the user decides.
    assert metrics(at)["Anomalies"] == "n/a"
    _confirm(at)  # As one series, rig A's spread hides the fault in rig B.
    assert metrics(at)["Anomalies"] == "0"
    picker = next(m for m in at.multiselect if m.label.startswith("Columns that name the machine"))
    assert picker.value == []
    picker.select("Rig").run()
    assert not at.exception and metrics(at)["Anomalies"] == "1"
    # A second interaction: taking the choice away asks again, with no trace of the last choice or confirmation.
    next(m for m in at.multiselect if m.label.startswith("Columns that name the machine")).unselect("Rig").run()
    assert metrics(at)["Anomalies"] == "n/a"
    _confirm(at)
    assert metrics(at)["Anomalies"] == "0"


def _table_page():
    import streamlit as st
    import shoir_enterprise_ops as ops

    ops.render_realtime_monitoring_extension(st.session_state["page_table"], "Test Page")


def _confirm(at):
    next(c for c in at.checkbox if c.label.startswith("These groups are right")).check().run()


def _picker(at):
    return next(m for m in at.multiselect if m.label.startswith("Columns that name the machine"))


def _steady(offset, n=12):
    return [offset + d for d in (0, 1, -1, 0, 2, -2, 0, 1, -1, 0, 1, 0)][:n]


def _page(table, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(tmp_path)
    at = AppTest.from_function(_table_page, default_timeout=60)
    at.session_state["page_table"] = table
    return at.run()


def test_monitoring_starts_from_every_column_the_headings_name_even_a_flag_or_hundreds_of_names(monkeypatch, tmp_path):
    # Review finding 2. A True/False "Line" and 501 machine names are not usual series columns, but the headings name them.
    # Line True holds near 20; Line False holds near 520 and its last reading (900) is the one fault. Pooled, the fault hides.
    flag = pd.DataFrame({"Line": [True] * 12 + [False] * 12, "Value": _steady(20) + _steady(520)[:11] + [900.0]})
    at = _page(flag, tmp_path, monkeypatch)
    assert not at.exception and _picker(at).value == ["Line"] and metrics(at)["Anomalies"] == "1"
    many = pd.DataFrame({"Machine": [f"M{i}" for i in range(501) for _ in range(10)], "Value": (_steady(20)[:9] + [20.0]) * 500 + _steady(20)[:9] + [90.0]})
    at = _page(many, tmp_path, monkeypatch)
    assert not at.exception and _picker(at).value == ["Machine"] and metrics(at)["Anomalies"] == "1"  # Only M500's last 90.


def _two_measures():
    return pd.DataFrame({
        "Rig": ["A"] * 12 + ["B"] * 12,
        "Temperature": _steady(20) + _steady(520)[:11] + [900],
        "Pressure": _steady(100) + _steady(600)[:11] + [1000],
    })


def test_monitoring_choice_survives_a_change_of_measure_and_a_dropped_choice_is_reported(monkeypatch, tmp_path):
    # Review finding 4. The columns on offer change with the measure (the other whole-number column is on offer only for one of them).
    at = _page(_two_measures(), tmp_path, monkeypatch)
    _picker(at).select("Rig").run()
    assert metrics(at)["Anomalies"] == "1"
    by_key(at.selectbox, "rt_metric_Test Page").select("Pressure").run()
    assert _picker(at).value == ["Rig"] and metrics(at)["Anomalies"] == "1" and not at.warning
    # The table changes so that Rig can no longer be offered (one value only): the choice is removed and the user is told.
    at.session_state["page_table"] = _two_measures().assign(Rig="A")
    at.run()
    assert _picker(at).value == [] and any("'Rig'" in w.value or "Rig" in w.value for w in at.warning)
    assert any("earlier choice of Rig" in w.value for w in at.warning)
    assert metrics(at)["Anomalies"] == "0"  # One series of 24 readings: 520s and 900 are no longer judged against A's 20s.


def test_monitoring_keeps_the_choice_when_a_column_is_added(monkeypatch, tmp_path):
    # Second review, finding 2c: adding a Remark column used to empty the picker, with no warning.
    at = _page(_two_measures(), tmp_path, monkeypatch)
    _picker(at).select("Rig").run()
    assert metrics(at)["Anomalies"] == "1"
    at.session_state["page_table"] = _two_measures().assign(Remark=["ok", "check"] * 12)
    at.run()
    assert _picker(at).value == ["Rig"] and metrics(at)["Anomalies"] == "1" and not at.warning


NOTHING_CHOSEN = "Nothing is chosen: the whole table is treated as one series"


def _fault_in_b(column):
    # A holds near 20, B near 520 with one fault at 900. Judged apart: one anomaly. Pooled: none, A hides it.
    return pd.DataFrame({column: ["A"] * 12 + ["B"] * 12, "Value": _steady(20) + _steady(520)[:11] + [900]})


def _swap(at, table):
    at.session_state["page_table"] = table
    return at.run()


def test_monitoring_follows_the_headings_of_a_new_table_when_the_user_chose_nothing(monkeypatch, tmp_path):
    # N4a: a table of one series, then a table of two machines.
    at = _page(pd.DataFrame({"Value": _steady(20)}), tmp_path, monkeypatch)
    assert _picker(at).value == []
    _swap(at, _fault_in_b("Machine"))
    assert _picker(at).value == ["Machine"] and metrics(at)["Anomalies"] == "1"
    # N4b: readings typed into the sensor form, then stored telemetry with other headings.
    form = pd.DataFrame({"name": ["Motor"] * 10 + ["Hammer mill"], "type": "pump", "sensor_id": [f"SNS-{i:04d}" for i in range(11)], "Value": _steady(20, 10) + [450]})
    at = _page(form, tmp_path, monkeypatch)
    _swap(at, _fault_in_b("Asset").assign(Metric="Temp", Timestamp=pd.date_range("2026-01-01", periods=24, freq="h")))
    assert _picker(at).value == ["Asset"] and metrics(at)["Anomalies"] == "1" and not at.warning
    at.run()
    assert _picker(at).value == ["Asset"] and metrics(at)["Anomalies"] == "1"


def test_monitoring_goes_back_to_the_headings_when_the_users_columns_are_gone(monkeypatch, tmp_path):
    # N4c. The user chose Rig; the next table has no Rig but names its machines.
    at = _page(_fault_in_b("Rig"), tmp_path, monkeypatch)
    _picker(at).select("Rig").run()
    _swap(at, _fault_in_b("Machine"))
    assert _picker(at).value == ["Machine"] and metrics(at)["Anomalies"] == "1"
    assert any("earlier choice of Rig" in w.value for w in at.warning)


def test_monitoring_keeps_what_is_left_of_the_users_choice(monkeypatch, tmp_path):
    table = _fault_in_b("Rig").assign(Bay=["x", "y"] * 12, Machine=["M", "N"] * 12)
    at = _page(table, tmp_path, monkeypatch)
    assert _picker(at).value == ["Machine"]
    _picker(at).unselect("Machine").select("Rig").select("Bay").run()
    _swap(at, table.drop(columns="Bay"))
    assert _picker(at).value == ["Rig"] and metrics(at)["Anomalies"] == "1" and any("earlier choice of Bay" in w.value for w in at.warning)
    # The headings now name Rig's replacement too, but the choice is the user's: it does not move.
    _swap(at, table.drop(columns=["Bay", "Machine"]).assign(Asset=["P", "Q"] * 12))
    assert _picker(at).value == ["Rig"] and metrics(at)["Anomalies"] == "1"


def test_monitoring_says_on_every_run_that_nothing_is_chosen(monkeypatch, tmp_path):
    at = _page(_fault_in_b("Machine"), tmp_path, monkeypatch)
    assert not any(NOTHING_CHOSEN in c.value for c in at.caption)
    _picker(at).unselect("Machine").run()
    assert metrics(at)["Anomalies"] == "n/a"
    _confirm(at)
    for _ in range(2):
        at.run()
        assert _picker(at).value == [] and metrics(at)["Anomalies"] == "0" and any(NOTHING_CHOSEN in c.value for c in at.caption)
    # A column added to the same table does not undo the user's choice; a table with other machines starts again.
    _swap(at, _fault_in_b("Machine").assign(Remark=["ok", "check"] * 12))
    assert _picker(at).value == [] and any(NOTHING_CHOSEN in c.value for c in at.caption)
    _swap(at, _fault_in_b("Asset"))
    assert _picker(at).value == ["Asset"] and metrics(at)["Anomalies"] == "1"
    # A table with nothing to choose from needs no reminder.
    assert not any(NOTHING_CHOSEN in c.value for c in _page(pd.DataFrame({"Value": [v + 0.5 for v in _steady(20)]}), tmp_path, monkeypatch).caption)


def test_monitoring_refuses_a_table_with_two_columns_of_one_name_and_names_stored_telemetry(monkeypatch, tmp_path):
    twice = pd.DataFrame([[1.0, 2.0]] * 12, columns=["Value", "Value"])
    at = _page(twice, tmp_path, monkeypatch)
    assert not at.exception and any("two columns headed Value" in w.value for w in at.warning)
    stored = pd.DataFrame({"Asset": ["P1"] * 12, "Timestamp": pd.date_range("2026-01-01", periods=12), "Metric": "Temp", "Value": _steady(20), "Source": "simulated"})
    monkeypatch.setattr(ops, "_load_persisted_telemetry", lambda: stored)
    at = _page(pd.DataFrame({"name": ["A"] * 3, "reading": [1.0, 2.0, 3.0]}), tmp_path, monkeypatch)
    assert not at.exception
    assert any("Checking the 12 stored telemetry rows (source: simulated). Some of these rows are simulated." in c.value for c in at.caption)


def test_monitoring_chart_draws_the_chosen_series_not_the_guessed_ones(monkeypatch, tmp_path):
    import json

    at = _page(_two_measures(), tmp_path, monkeypatch)
    def traces(app):
        return len(json.loads(app.get("plotly_chart")[0].proto.spec)["data"])
    assert traces(at) == 1  # Rig is not a heading it knows, so one line.
    _picker(at).select("Rig").run()
    assert traces(at) == 2  # A line for each rig.


def test_operations_panels_show_the_corrected_results(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ops, "_load_persisted_telemetry", ops._load_persisted_telemetry)

    at = AppTest.from_function(_monitoring_page, default_timeout=60).run()
    assert not at.exception
    # Two readings cannot show an anomaly, and one of them is over its own limit.
    assert metrics(at)["Anomalies"] == "n/a"
    assert (metrics(at)["Not assessed for anomalies"], metrics(at)["Threshold breaches"]) == ("2", "1")
    by_key(at.number_input, "rt_threshold_Digital Twin & DES").set_value(1.0).run()
    assert not at.exception
    assert metrics(at)["Threshold breaches"] == "2"

    at = AppTest.from_function(_twin_page, default_timeout=60).run()
    by_key(at.slider, "twin_ext_downtime").set_value(0.0).run()
    by_key(at.button, "twin_ext_run").click().run()
    assert not at.exception
    assert "Q1 is loaded to 125%" in texts(at, "error")

    at = AppTest.from_function(_freight_page, default_timeout=60).run()
    assert not at.exception
    assert table_with(at, "Scenario Freight Cost")["Scenario Freight Cost"].iloc[0] == pytest.approx(10007.5, abs=0.5)
    by_key(at.number_input, "geo_ext_rate").set_value(2.0).run()
    assert table_with(at, "Scenario Freight Cost")["Scenario Freight Cost"].iloc[0] == pytest.approx(20015, abs=1)
