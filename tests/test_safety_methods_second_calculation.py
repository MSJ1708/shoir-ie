"""The safety-related methods and the facility plan against a second calculation written only from their description.

Each method is worked out in another way (every possible plan, another solver, a step-by-step balance, plain Python) on
random made-up data. It shows that the code does what it says. It does not show that a method suits a real case.
"""
from __future__ import annotations

import itertools
import math
import statistics

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import linprog

import industrial_platform as platform
import shoir_app_calculations as calc
import shoir_enterprise_ops as ops
import shoir_resilience_suite as resilience
import shoir_target_engines as engines


# M-05 ------------------------------------------------------------------------------------------------

def every_plan(capacity, demand):
    """All ways to send whole units from the suppliers to the places, as {(supplier, place): units}."""
    pairs = [(i, j) for i in range(len(capacity)) for j in range(len(demand))]
    for units in itertools.product(*(range(min(capacity[i], demand[j]) + 1) for i, j in pairs)):
        plan = dict(zip(pairs, units))
        if all(sum(plan[i, j] for j in range(len(demand))) <= capacity[i] for i in range(len(capacity))) \
                and all(sum(plan[i, j] for i in range(len(capacity))) <= demand[j] for j in range(len(demand))):
            yield plan


@pytest.mark.parametrize("late_allowed", [False, True])
@pytest.mark.parametrize("seed", range(40))
def test_supply_allocation(seed, late_allowed):
    """People first: as much weighted need as possible on time, a late unit counting half, and only then the lowest cost."""
    rng = np.random.default_rng(seed)
    capacity, demand = rng.integers(0, 6, 2).tolist(), rng.integers(1, 4, 2 + seed % 2).tolist()
    suppliers = pd.DataFrame({"Supplier": ["S1", "S2"], "Capacity": capacity, "Unit Cost": rng.integers(1, 90, 2), "Lead Days": rng.integers(1, 9, 2),
                              "Risk %": rng.integers(0, 60, 2), "Carbon kg/unit": rng.integers(0, 9, 2), "Local Share %": 0})
    places = pd.DataFrame({"Destination": [f"D{j}" for j in range(len(demand))], "Demand": demand,
                           "Priority": rng.integers(1, 6, len(demand)), "Due Days": rng.integers(1, 9, len(demand))})
    weights = {"cost_weight": 1.0, "lead_weight": 0.35, "risk_weight": 0.25, "carbon_weight": 0.5}

    def on_time(i, j):
        return suppliers["Lead Days"][i] <= places["Due Days"][j]

    def worth(plan):
        need = sum(units * (5 + places["Priority"][j]) * (2 if on_time(i, j) else 1) for (i, j), units in plan.items())
        price = sum(units * (suppliers["Unit Cost"][i] + 0.35 * suppliers["Lead Days"][i] + 0.25 * suppliers["Risk %"][i] + 0.5 * suppliers["Carbon kg/unit"][i])
                    for (i, j), units in plan.items())
        return need, -round(price, 6)

    best = max(worth(plan) for plan in every_plan(capacity, demand) if late_allowed or all(on_time(*pair) for pair, units in plan.items() if units))
    result = resilience.solve_transport_allocation(suppliers, places, allow_late_routes=late_allowed, **weights)
    found = {(i, j): 0 for i in range(2) for j in range(len(demand))}
    for row in result["routes"].to_dict("records"):
        found[int(row["Supplier"][1:]) - 1, int(row["Destination"][1:])] += int(row["Allocated units"])
    assert found in list(every_plan(capacity, demand)) and worth(found) == pytest.approx(best)
    in_time = sum(units for pair, units in found.items() if on_time(*pair))
    metrics = result["metrics"]
    assert metrics["service_level_pct"] == pytest.approx(100 * in_time / sum(demand))
    assert metrics["delivered"] == sum(found.values()) and metrics["unmet_demand"] == sum(demand) - sum(found.values())
    assert late_allowed or metrics["late_units"] == 0


# M-02, M-17 ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(30))
def test_rest_brings_the_average_down_to_the_limit(seed):
    rng = np.random.default_rng(seed)
    work, limit = float(rng.uniform(1.6, 15)), float(rng.uniform(1.6, 7))
    low, high = 0.0, 60.0
    for _ in range(80):  # Halve the interval until the hour of work and rest at 1.5 kcal/min averages to the limit.
        rest = (low + high) / 2
        low, high = (rest, high) if (work * (60 - rest) + 1.5 * rest) / 60 > limit else (low, rest)
    assert calc.murrell_rest_minutes_per_hour(work, limit) == pytest.approx(rest, abs=1e-6)


@pytest.mark.parametrize("seed", range(60))
def test_trend_reaches_the_limit_on_the_stated_day(seed):
    rng = np.random.default_rng(seed)
    days = rng.permutation(np.cumsum(rng.uniform(0.5, 9, int(rng.integers(3, 25)))))
    readings = 5 + rng.uniform(-0.2, 0.6) * days + rng.normal(0, 2, len(days))
    limit = float(rng.uniform(5, 60))
    middle, average = math.fsum(days) / len(days), math.fsum(readings) / len(days)
    slope = math.fsum((day - middle) * (value - average) for day, value in zip(days, readings)) / math.fsum((day - middle) ** 2 for day in days)
    result = calc.trend_to_limit(days.tolist(), readings.tolist(), limit)
    today = average + slope * (max(days) - middle)
    assert result["rise_per_day"] == pytest.approx(slope) and result["line_today"] == pytest.approx(today)
    if max(today, readings[int(np.argmax(days))]) >= limit:
        assert result["days_left"] == 0
    elif slope <= 0:
        assert result["days_left"] is None and result["note"]
    else:
        assert average + slope * (max(days) + result["days_left"] - middle) == pytest.approx(limit)


# M-03 ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(20))
def test_maintenance_condition(seed):
    rng = np.random.default_rng(seed)
    limits = pd.DataFrame({"AssetClass": ["pump", "fan"], "Temperature Alert": [60, 50], "Temperature Action": [80, 70], "Vibration Alert": [4.5, 2.8],
                           "Vibration Action": [7.1, 4.5], "Service Hours": [4000, np.nan if seed % 3 == 0 else 9000]})
    count = 60
    table = pd.DataFrame({"Asset": [f"A{i}" for i in range(count)], "AssetClass": rng.choice(["pump", "FAN ", "crane"], count, p=[0.5, 0.4, 0.1]),
                          "Temperature": rng.choice([49, 50, 60, 70, 80, 95, np.nan], count), "Vibration": rng.choice([1.0, 2.8, 4.5, 7.1, 9.0, -1.0, np.inf], count, p=[0.3, 0.2, 0.2, 0.1, 0.1, 0.05, 0.05]),
                          "RuntimeHours": rng.choice([10, 3999, 4000, 9500, np.nan], count, p=[0.4, 0.3, 0.1, 0.1, 0.1])})
    result = platform.predictive_maintenance_score(table, limits).set_index("Asset")
    seen = set()
    for row in table.to_dict("records"):
        own = {name.lower(): values for name, values in zip(limits["AssetClass"], limits.to_dict("records"))}.get(row["AssetClass"].strip().lower())
        parts = [(row["Temperature"], "Temperature Alert", "Temperature Action"), (row["Vibration"] if row["Vibration"] >= 0 else math.nan, "Vibration Alert", "Vibration Action"),
                 (row["RuntimeHours"], "Service Hours", "Service Hours")]
        valid = [math.isfinite(value) for value, _, _ in parts]
        if own and any(ok and value >= own[action] for ok, (value, _, action) in zip(valid, parts)):
            expected = "Action limit reached"
        elif not all(valid):
            expected = "Insufficient data"
        elif not own or math.isnan(own["Service Hours"]):
            expected = "No limits entered"
        elif any(value >= own[alert] for value, alert, _ in parts):
            expected = "Alert limit reached"
        else:
            expected = "Below entered limits"
        seen.add(expected)
        assert result.loc[row["Asset"], "Condition"] == expected, row
        complete = all(valid) and own and not math.isnan(own["Service Hours"])
        score = result.loc[row["Asset"], "Risk Score"]
        assert score == pytest.approx(100 * max(value / own[action] for value, _, action in parts)) if complete else math.isnan(score)
    assert len(seen) >= 4


# M-04 ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(30))
def test_unusual_readings(seed):
    rng = np.random.default_rng(seed)
    rows = []
    for asset in ("P1", "P2", "P3"):
        for _ in range(int(rng.integers(7, 30))):
            value = float(np.round(rng.normal(50, 3 if seed % 3 else 0), 1)) + (float(rng.choice([-40, 60])) if rng.random() < 0.08 else 0)
            rows.append({"Asset": asset, "Vibration": math.nan if rng.random() < 0.05 else value})
    table = pd.DataFrame(rows).sample(frac=1, random_state=seed).reset_index(drop=True)
    result = ops.build_realtime_monitoring(table, series_by=["Asset"])
    for asset in ("P1", "P2", "P3"):
        part = result[result["Asset"] == asset]
        known = [value for value in part["Vibration"] if not math.isnan(value)]
        middle = statistics.median(known)
        spread = statistics.median(abs(value - middle) for value in known)
        mean_spread = statistics.fmean(abs(value - middle) for value in known)
        for row in part.to_dict("records"):
            if math.isnan(row["Vibration"]):
                assert row["Anomaly Status"] == "No reading" and not row["Anomaly"]
            elif len(known) < 10:
                assert row["Anomaly Status"].startswith("Insufficient data") and not row["Anomaly"]
            else:
                away = abs(row["Vibration"] - middle)
                # Iglewicz and Hoaglin: 0.6745 x distance / median distance, or distance / (1.253314 x mean distance) when that is zero.
                score = 0.6745 * away / spread if spread else away / (1.253314 * mean_spread) if mean_spread else 0.0
                assert abs(row["Robust Z-Score"]) == pytest.approx(score)
                assert row["Anomaly"] == (score > 3.5) and row["Anomaly Status"] == ("Anomaly" if score > 3.5 else "Within range")


# M-35 ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(60))
def test_facility_location_and_flow(seed):
    rng = np.random.default_rng(seed)
    n, m = int(rng.integers(1, 5)), int(rng.integers(1, 6))
    size, opening, need = rng.integers(20, 120, n).astype(float), rng.integers(0, 900, n).astype(float), rng.integers(5, 50, m).astype(float)
    price, lane, use = rng.integers(1, 30, (n, m)).astype(float), rng.integers(5, 60, (n, m)).astype(float), rng.random((n, m)) < 0.9
    use[0, 0] = True
    routes = [{"facility": f"F{i}", "customer": f"C{j}", "unit_cost": price[i, j], "capacity": lane[i, j], "available": bool(use[i, j])}
              for i in range(n) for j in range(m) if use[i, j] or (i + j) % 2]
    result = engines.optimize_facility_location_flow([{"id": f"F{i}", "capacity": size[i], "fixed_opening_cost": opening[i]} for i in range(n)],
                                                     [{"id": f"C{j}", "demand": need[j]} for j in range(m)], routes)
    costs = []
    for choice in itertools.product([0, 1], repeat=n):  # Every set of open facilities, each with the cheapest flows.
        flows = linprog(price.ravel(), A_ub=np.kron(np.eye(n), np.ones(m)), b_ub=size * choice, A_eq=np.kron(np.ones(n), np.eye(m)), b_eq=need,
                        bounds=[(0, lane[i, j] if use[i, j] else 0) for i in range(n) for j in range(m)], method="highs")
        if flows.status == 0:
            costs.append(flows.fun + float(opening @ choice))
    if costs:
        assert result["status"] == "OPTIMAL_FEASIBLE" and result["objective_value"] == pytest.approx(min(costs), rel=1e-6)
    else:
        assert result["status"] == "INFEASIBLE"
