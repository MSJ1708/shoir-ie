"""The freight and warehouse plans against a second calculation that shares no code with them.

Distances come from the angle between two vectors, not from the haversine formula. The freight plan is compared with the
HiGHS solver of SciPy, the warehouse plan with every possible assignment. All data is made up.
"""
from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from scipy.optimize import linprog

import shoir_app_calculations as calc


def km(a, b):
    def vector(place):
        lat, lon = math.radians(place["lat"]), math.radians(place["lon"])
        return np.array([math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)])

    one, two = vector(a), vector(b)
    return 6371.0 * math.atan2(float(np.linalg.norm(np.cross(one, two))), float(one @ two))


def places(rng, count):
    return [{"lat": float(rng.uniform(-60, 60)), "lon": float(rng.uniform(-180, 180))} for _ in range(count)]


@pytest.mark.parametrize("seed", range(40))
def test_freight_plan(seed):
    rng = np.random.default_rng(seed)
    hubs = [{**place, "name": f"H{i}", "capacity_tons": float(rng.integers(0, 900))} for i, place in enumerate(places(rng, rng.integers(1, 6)))]
    markets = [{**place, "market": f"M{i}", "demand_tons_yr": float(rng.integers(0, 400))} for i, place in enumerate(places(rng, rng.integers(1, 7)))]
    rate = float(rng.uniform(0.01, 2))
    cost = np.array([[km(hub, market) * rate for market in markets] for hub in hubs])
    supply, demand = np.array([hub["capacity_tons"] for hub in hubs]), np.array([market["demand_tons_yr"] for market in markets])
    # First as much as possible is delivered, then at the lowest cost. The total delivered is fixed, so no penalty is needed.
    delivered = min(supply.sum(), demand.sum())
    n, m = cost.shape
    upper = [[float(row == i) for row in range(n) for _ in range(m)] for i in range(n)] + [[float(col == j) for _ in range(n) for col in range(m)] for j in range(m)]
    best = linprog(cost.ravel(), A_ub=upper, b_ub=[*supply, *demand], A_eq=[[1.0] * (n * m)], b_eq=[delivered], method="highs")
    assert best.success
    plan = calc.freight_plan(hubs, markets, rate)
    assert plan["unmet_tons"] == pytest.approx(demand.sum() - delivered, abs=1e-3)
    assert plan["total_cost"] == pytest.approx(best.fun, rel=1e-6, abs=0.02)
    lanes = plan["lanes"]
    if len(lanes):
        assert (lanes.groupby("Origin Hub")["Annual Flow (Tons)"].sum() <= [hubs[int(name[1:])]["capacity_tons"] + 1e-3 for name in sorted(lanes["Origin Hub"].unique())]).all()
        assert lanes["Annual Freight Cost ($)"].sum() == pytest.approx(plan["total_cost"], abs=0.01 * len(lanes) + 0.01)
        for row in lanes.to_dict("records"):
            hub, market = hubs[int(row["Origin Hub"][1:])], markets[int(row["Destination Market"][1:])]
            assert row["Distance (km)"] == pytest.approx(km(hub, market), rel=1e-9, abs=1e-6)
            assert row["Annual Freight Cost ($)"] == pytest.approx(km(hub, market) * rate * row["Annual Flow (Tons)"], rel=1e-5, abs=0.02)


@pytest.mark.parametrize("seed", range(100))  # In few cases a wrong weighting picks another plan, so there are many.
def test_warehouse_plan(seed):
    rng = np.random.default_rng(1000 + seed)
    customers = [{**place, "Customer": f"C{i}", "Demand": float(rng.integers(0, 60))} for i, place in enumerate(places(rng, rng.integers(1, 6)))]
    sites = [{**place, "name": f"W{i}", "capacity": float(rng.integers(20, 200)), "fixed_cost": float(rng.integers(0, 300_000))} for i, place in enumerate(places(rng, rng.integers(1, 5)))]
    w_cost, w_carbon = [(1.0, 0.0), (0.0, 1.0), (0.5, 0.5), (0.9, 0.1)][seed % 4]
    options = []
    for chosen in itertools.product(range(len(sites)), repeat=len(customers)):
        load = [sum(customer["Demand"] for customer, site in zip(customers, chosen) if site == j) for j in range(len(sites))]
        if all(amount <= site["capacity"] for amount, site in zip(load, sites)):
            unit_km = sum(km(customer, sites[site]) * customer["Demand"] for customer, site in zip(customers, chosen))
            options.append((sum(sites[site]["fixed_cost"] for site in set(chosen)) + 1.25 * unit_km, 0.22 * unit_km))
    plan = calc.solve_warehouse_plan(customers, sites, w_cost, w_carbon)
    if not options:
        assert plan["status"] == "Infeasible" and plan["total_cost"] is None
        return
    least_cost, least_carbon = min(cost for cost, _ in options), min(carbon for _, carbon in options)

    def score(cost, carbon):
        return w_cost * cost / (least_cost or 1.0) + w_carbon * carbon / (least_carbon or 1.0)

    assert plan["status"] == "Optimal" and plan["minimum_cost"] == pytest.approx(least_cost, rel=1e-6)
    assert score(plan["total_cost"], plan["total_carbon_kg"]) == pytest.approx(min(score(*option) for option in options), rel=1e-6)
    # The rows tell the customer where to send what. They must give the totals and respect the capacity.
    by_name = {site["name"]: site for site in sites}
    served = [by_name[row["Assigned Warehouse"]] for row in plan["rows"]]
    assert [row["Customer"] for row in plan["rows"]] == [customer["Customer"] for customer in customers]
    assert plan["warehouses_open"] == sorted({site["name"] for site in served})
    for site in sites:
        assert sum(customer["Demand"] for customer, one in zip(customers, served) if one is site) <= site["capacity"]
    distances = [km(customer, site) for customer, site in zip(customers, served)]
    transport = [1.25 * distance * customer["Demand"] for distance, customer in zip(distances, customers)]
    assert [row["Distance (km)"] for row in plan["rows"]] == pytest.approx(distances, abs=0.006)
    assert [row["Transport Cost ($)"] for row in plan["rows"]] == pytest.approx(transport, abs=0.006)
    assert plan["total_cost"] == pytest.approx(sum(transport) + sum(by_name[name]["fixed_cost"] for name in plan["warehouses_open"]), rel=1e-9)
    assert any(plan["total_cost"] == pytest.approx(cost, rel=1e-9) and plan["total_carbon_kg"] == pytest.approx(carbon, rel=1e-9) for cost, carbon in options)
