"""Reference, refusal and screen tests for the calculations that app.py shows.

Expected values are worked by hand in the comments, come from a published table, or are found by
listing every possibility. The screen tests open the real app and check that invented results are gone.
"""
import itertools
import json
import math
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "shoir-app-check" / "scripts"))

import shoir_app_calculations as calc


# --------------------------------------------------------------------------- lean and quality

def test_oee_is_the_product_of_the_three_rates():
    # 0.925 x 0.880 x 0.972 = 0.814 x 0.972 = 0.791208. The old screen showed 79.8%.
    assert calc.oee_from_rates(92.5, 88.0, 97.2) == pytest.approx(79.1208)
    with pytest.raises(ValueError, match="between 0 and 100"):
        calc.oee_from_rates(101, 90, 90)


def test_process_cycle_efficiency_uses_working_time():
    # 300 s of work in 10.5 days of 8 h: 300 / (10.5 x 8 x 3600 = 302,400) = 0.0992%.
    assert calc.process_cycle_efficiency(300, 10.5, 8) == pytest.approx(300 / 302_400 * 100)
    for arguments in ((300, 0, 8), (300, 1, 25), (100_000, 1, 8)):
        with pytest.raises(ValueError):
            calc.process_cycle_efficiency(*arguments)


def test_xbar_r_limits_from_the_shewhart_constants():
    # n = 5: A2 = 0.577, D3 = 0, D4 = 2.114. Grand mean 50, mean range 4.
    # X-bar limits 50 +/- 2.308. R limits 0 and 8.456.
    chart = calc.xbar_r_limits([50, 52.4, 47.6], [4, 5, 3], 5)
    assert (chart["xbar_ucl"], chart["xbar_lcl"]) == (pytest.approx(52.308), pytest.approx(47.692))
    assert (chart["range_ucl"], chart["range_lcl"]) == (pytest.approx(8.456), 0)
    assert chart["xbar_signals"] == [1, 2]
    # Mean range 4, so a range of 9 is above 8.456.
    assert calc.xbar_r_limits([50, 50, 50, 50], [9, 2, 2, 3], 5)["range_signals"] == [0]


@pytest.mark.parametrize("means, ranges, size", [([50], [4], 5), ([50, 51], [4, -1], 5), ([50, 51], [0, 0], 5), ([50, 51], [4, 4], 11)])
def test_xbar_r_refuses_data_it_cannot_chart(means, ranges, size):
    with pytest.raises(ValueError):
        calc.xbar_r_limits(means, ranges, size)


def test_capability_of_a_three_sigma_process():
    # Limits three standard deviations each side: Cp = Cpk = 1 and 2,700 ppm outside (normal tables).
    result = calc.capability_from_parameters(10, 1, 7, 13)
    assert (result["cp"], result["cpk"], round(result["expected_ppm"])) == (pytest.approx(1), pytest.approx(1), 2700)
    with pytest.raises(ValueError):
        calc.capability_from_parameters(10, 0, 7, 13)


def test_rank_biserial_sign_and_size():
    # Mann-Whitney U counts pairs won by the first group. (1, 2) against (3, 4) wins none of 4: r = -1.
    # (1, 4) against (2, 3) wins 2 of 4: r = 0.
    assert (calc.rank_biserial(0, 2, 2), calc.rank_biserial(2, 2, 2), calc.rank_biserial(4, 2, 2)) == (-1, 0, 1)
    with pytest.raises(ValueError):
        calc.rank_biserial(5, 2, 2)


# --------------------------------------------------------------------------- regression, NIST reference data

LONGLEY_Y = [60323, 61122, 60171, 61187, 63221, 63639, 64989, 63761, 66019, 67857, 68169, 66513, 68655, 69564, 69331, 70551]
LONGLEY_X = pd.DataFrame({
    "deflator": [83.0, 88.5, 88.2, 89.5, 96.2, 98.1, 99.0, 100.0, 101.2, 104.6, 108.4, 110.8, 112.6, 114.2, 115.7, 116.9],
    "gnp": [234289, 259426, 258054, 284599, 328975, 346999, 365385, 363112, 397469, 419180, 442769, 444546, 482704, 502601, 518173, 554894],
    "unemployed": [2356, 2325, 3682, 3351, 2099, 1932, 1870, 3578, 2904, 2822, 2936, 4681, 3813, 3931, 4806, 4007],
    "armed_forces": [1590, 1456, 1616, 1650, 3099, 3594, 3547, 3350, 3048, 2857, 2798, 2637, 2552, 2514, 2572, 2827],
    "population": [107608, 108632, 109773, 110929, 112075, 113270, 115094, 116219, 117388, 118734, 120445, 121950, 123366, 125368, 127852, 130081],
    "year": range(1947, 1963),
})
NORRIS = [
    (0.1, 0.2), (338.8, 337.4), (118.1, 118.2), (888.0, 884.6), (9.2, 10.1), (228.1, 226.5), (668.5, 666.3), (998.5, 996.3),
    (449.1, 448.6), (778.9, 777.0), (559.2, 558.2), (0.3, 0.4), (0.1, 0.6), (778.1, 775.5), (668.8, 666.9), (339.3, 338.0),
    (448.9, 447.5), (10.8, 11.6), (557.7, 556.0), (228.3, 228.1), (998.0, 995.8), (888.8, 887.6), (119.6, 120.2), (0.3, 0.3),
    (0.6, 0.3), (557.6, 556.8), (339.3, 339.1), (888.0, 887.2), (998.5, 999.0), (778.9, 779.0), (10.2, 11.1), (117.6, 118.3),
    (228.9, 229.2), (668.4, 669.1), (449.2, 448.9), (0.2, 0.5),
]


def test_regression_reproduces_the_nist_longley_values():
    # Certified by the NIST Statistical Reference Datasets project (Longley, higher level of difficulty).
    fit = calc.ordinary_least_squares(LONGLEY_X, LONGLEY_Y)
    table = fit["coefficients"]
    assert table["Coefficient"].tolist() == pytest.approx([
        -3482258.63459582, 15.0618722713733, -0.0358191792925910, -2.02022980381683, -1.03322686717359, -0.0511041056535807, 1829.15146461355,
    ], rel=1e-7)
    assert table["Std Error"].tolist() == pytest.approx([
        890420.383607373, 84.9149257747669, 0.0334910077722432, 0.488399681651699, 0.214274163161675, 0.226073200069370, 455.478499142212,
    ], rel=1e-7)
    assert fit["residual_sd"] == pytest.approx(304.854073561965, rel=1e-8)
    assert fit["r_squared"] == pytest.approx(0.995479004577296, rel=1e-10)
    assert fit["f_statistic"] == pytest.approx(330.285339234588, rel=1e-8)


def test_regression_reproduces_the_nist_norris_values():
    data = np.array(NORRIS)
    fit = calc.ordinary_least_squares(pd.DataFrame({"x": data[:, 1]}), data[:, 0])
    table = fit["coefficients"]
    assert table["Coefficient"].tolist() == pytest.approx([-0.262323073774029, 1.00211681802045], rel=1e-9)
    assert table["Std Error"].tolist() == pytest.approx([0.232818234301152, 0.429796848199937e-3], rel=1e-9)
    assert (fit["residual_sd"], fit["r_squared"]) == (pytest.approx(0.884796396144373, rel=1e-9), pytest.approx(0.999993745883712, rel=1e-12))
    # 95% interval with 34 degrees of freedom: t = 2.0322.
    assert table.loc["x", "Upper 95%"] - table.loc["x", "Coefficient"] == pytest.approx(2.032245 * 0.429796848199937e-3, rel=1e-5)


@pytest.mark.parametrize("x, y, message", [
    ({"a": [1, 1, 1, 1]}, [1, 2, 3, 4], "same value in every row"),
    ({"a": [1, 2, 3, 5], "b": [2, 4, 6, 10]}, [1, 2, 3, 5], "exact combination"),
    ({"a": [1, 2, 3, 4]}, [7, 7, 7, 7], "nothing to explain"),
    ({"a": [1, 2]}, [1, 2], "complete rows"),
])
def test_regression_refuses_data_that_cannot_identify_a_model(x, y, message):
    with pytest.raises(ValueError, match=message):
        calc.ordinary_least_squares(pd.DataFrame(x), y)


# --------------------------------------------------------------------------- economics

@pytest.mark.parametrize("years, factor", [(3, 2.0), (5, 2.0), (7, 2.0), (10, 2.0), (15, 1.5), (20, 1.5)])
def test_macrs_matches_the_declining_balance_rule(years, factor):
    # IRS method behind Table A-1: 200% (150% for 15 and 20 years) declining balance, half a year in
    # year 1, changing to straight line over the remaining life when that is larger.
    left, expected = 100.0, []
    for year in range(1, years + 2):
        remaining_life = years - max(0.0, year - 1.5)
        portion = 0.5 if year == 1 else min(1.0, remaining_life)
        charge = min(left, max(left * factor / years * (0.5 if year == 1 else 1.0), left / remaining_life * portion))
        expected.append(charge)
        left -= charge
    # The IRS table alternates its last digit so that the total is exactly 100%, hence 0.01 points.
    assert calc.macrs_schedule(100, years) == pytest.approx(expected, abs=0.0101)
    assert sum(calc.macrs_schedule(100, years)) == pytest.approx(100)


def test_macrs_refuses_a_life_without_a_table():
    with pytest.raises(ValueError, match="3, 5, 7, 10, 15 and 20"):
        calc.macrs_schedule(100_000, 6)


def flows(*values):
    return [{"year": year, "cash_flow": value} for year, value in enumerate(values)]


def test_investment_measures_worked_by_hand():
    # -100, 60, 60 at 10%. NPV = -100 + 54.5455 + 49.5868 = 4.1322.
    # IRR: 60v + 60v^2 = 100, v = (-60 + sqrt(3600 + 24000)) / 120 = 0.884437, so 13.0662%.
    # MIRR: 60 x 1.1 + 60 = 126 after two years on 100, sqrt(1.26) - 1 = 12.2497%.
    # Payback: 45.4545 is left after year 1, and 45.4545 / 49.5868 = 0.9167 of year 2.
    result = calc.investment_measures(flows(-100, 60, 60), 10)
    assert result["npv"] == pytest.approx(4.13223, abs=1e-5)
    assert result["irr_pct"] == pytest.approx(13.06624, abs=1e-4)
    assert result["mirr_pct"] == pytest.approx(12.24972, abs=1e-5)
    assert result["discounted_payback_years"] == pytest.approx(1 + 11 / 12)


def test_no_single_irr_or_payback_is_reported_when_none_exists():
    # -100, 230, -132 is zero at both 10% and 20%, so there is no single IRR.
    two_rates = calc.investment_measures(flows(-100, 230, -132), 10)
    assert two_rates["irr_pct"] is None and "change sign 2 times" in two_rates["irr_note"]
    never = calc.investment_measures(flows(-100, 20, 20), 10)
    assert never["discounted_payback_years"] is None and "not paid back" in never["payback_note"]
    with pytest.raises(ValueError, match="entered twice"):
        calc.yearly_cash_flows([{"year": 0, "cash_flow": -5}, {"year": 0, "cash_flow": 9}])


def test_break_even_exists_only_with_a_positive_margin():
    assert calc.break_even_units(12_000, 40) == 300
    assert calc.break_even_units(12_000, 0) is None and calc.break_even_units(12_000, -5) is None


def test_cost_sensitivity_moves_one_driver_at_a_time():
    # Transport 50,000 x 20% = 10,000. Labor 35,000 x 10% = 3,500.
    # Volume moves all transport and 60% of labor: (50,000 + 21,000) x 15% = 10,650.
    table = calc.cost_sensitivity([
        {"Cost component": "Transport", "Annual cost ($)": 50_000, "Swing (+/- %)": 20, "Moves with volume (%)": 100},
        {"Cost component": "Labor", "Annual cost ($)": 35_000, "Swing (+/- %)": 10, "Moves with volume (%)": 60},
    ], 15).set_index("Driver")["Cost change ($)"]
    assert table.to_dict() == {"Labor": 3500, "Transport": 10_000, "Demand volume": 10_650}
    with pytest.raises(ValueError):
        calc.cost_sensitivity([], 15)


# --------------------------------------------------------------------------- inventory and planning

def test_safety_stock_by_echelon():
    # z(95%) = 1.644854. SD 30 a week over 1 week: 49.35. SD 90 over 3 weeks: 1.644854 x 90 x 1.732051 = 256.41.
    result = calc.echelon_safety_stock([
        {"Supply Chain Echelon": "Retail", "Nodes Count": 12, "Echelon Lead Time (wks)": 1, "Weekly Demand SD / Node": 30},
        {"Supply Chain Echelon": "DC", "Nodes Count": 3, "Echelon Lead Time (wks)": 3, "Weekly Demand SD / Node": 90},
    ], 95)
    assert result["Safety Stock / Node"].tolist() == pytest.approx([49.3456, 256.4073], abs=1e-3)
    assert result["Safety Stock, all nodes"].tolist() == pytest.approx([592.148, 769.222], abs=1e-2)


def test_safety_stock_needs_demand_variation_and_a_service_level():
    row = {"Supply Chain Echelon": "Retail", "Nodes Count": 12, "Echelon Lead Time (wks)": 1}
    with pytest.raises(ValueError, match="Weekly demand SD"):
        calc.echelon_safety_stock([row], 95)
    with pytest.raises(ValueError, match="Service level"):
        calc.echelon_safety_stock([{**row, "Weekly Demand SD / Node": 30}], 100)


def test_lead_time_demand_spreads_with_the_square_root_of_time():
    # Mean 150 x 4 = 600, SD 25 x 2 = 50. The 95% point is 600 + 1.644854 x 50 = 682.24.
    assert calc.lead_time_demand_level(150, 25, 4, 95) == pytest.approx(682.2427, abs=1e-3)
    draws = calc.simulate_lead_time_demand(150, 25, 4, 200_000, 7)
    assert (draws.mean(), draws.std()) == (pytest.approx(600, abs=0.5), pytest.approx(50, abs=0.4))
    assert np.percentile(draws, 95) == pytest.approx(682.24, abs=0.7)
    assert (draws == calc.simulate_lead_time_demand(150, 25, 4, 200_000, 7)).all()


def test_reorder_point_simulation_day_by_day():
    # Demand 10 a day, start 25, reorder at 15, order 30, lead 2 days.
    # Day 1: 15, order (arrives day 3). Day 2: 5, order still open. Day 3: 5 + 30 - 10 = 25.
    # Day 4: 15, order (arrives day 6). Day 5: 5. Day 6: 25.
    run = calc.simulate_reorder_point_stock(6, 25, 10, 0, 15, 30, 2, 1)
    assert run["Closing stock"].tolist() == [15, 5, 25, 15, 5, 25]
    assert run["Order arrived"].tolist() == [0, 0, 30, 0, 0, 30]
    # A lead time longer than one order covers needs several open orders, and stock never goes negative.
    slow = calc.simulate_reorder_point_stock(5, 10, 10, 0, 10, 10, 3, 1)
    assert slow["Demand met"].tolist() == [10, 0, 0, 10, 10] and slow["Closing stock"].min() == 0


def test_aggregate_plan_costs():
    # 100, 300, 200 units, 10 per worker, 10 workers. Chase crews 10, 30, 20: hire 20, lay off 10.
    # Cost 20 x 500 + 10 x 400 = 14,000.
    # Level: the average need by month is 100, 200, 200, so 200 a month with 20 workers. Hire 10 = 5,000.
    # Ending stock 100, 0, 0 at $2 = 200.
    plan = calc.aggregate_plan([100, 300, 200], 10, 10, 500, 400, 2)
    assert (plan["chase"]["hired"], plan["chase"]["laid_off"], plan["chase"]["cost"]) == (20, 10, 14_000)
    assert (plan["level"]["output"], plan["level"]["ending_inventory"], plan["level"]["cost"]) == (200, [100, 0, 0], 5200)


# --------------------------------------------------------------------------- locations, freight and assignment

def test_distance_of_one_degree():
    # One degree along the equator: 6,371 x pi / 180 = 111.195 km. At 60 degrees north a degree of longitude is about half.
    assert calc.haversine_km(0, 0, 0, 1) == pytest.approx(111.195, abs=0.001)
    assert calc.haversine_km(60, 0, 60, 1) == pytest.approx(55.6, abs=0.05)


def test_weighted_average_position_is_not_the_lowest_tonne_km_site():
    # Loads 10, 1 and 1 on the equator at 0, 1 and 8 degrees. The centroid is at 9 / 12 = 0.75.
    # With more than half the load at 0, the lowest tonne-km is at 0 itself.
    points = [(0, 0, 10), (0, 1, 1), (0, 8, 1)]
    assert calc.demand_weighted_centroid(points) == (pytest.approx(0), pytest.approx(0.75))
    lat, lon = calc.lowest_tonne_km_site(points)
    assert (lat, lon) == (pytest.approx(0, abs=0.01), pytest.approx(0, abs=0.01))
    assert calc.tonne_km(lat, lon, points) < calc.tonne_km(0, 0.75, points)


def test_freight_respects_hub_capacity():
    # Hub A holds 50 t and is 1 degree (111.195 km) from both markets. Hub B is 3 degrees away.
    # Each market needs 50 t, so B must serve one: (50 x 1 + 50 x 3) x 111.195 x $0.1 = $2,223.90.
    hubs = [{"name": "A", "lat": 0, "lon": 1, "capacity_tons": 50}, {"name": "B", "lat": 0, "lon": 5, "capacity_tons": 500}]
    markets = [{"market": "M1", "lat": 0, "lon": 0, "demand_tons_yr": 50}, {"market": "M2", "lat": 0, "lon": 2, "demand_tons_yr": 50}]
    plan = calc.freight_plan(hubs, markets, 0.1)
    assert plan["total_cost"] == pytest.approx(200 * 111.1949 * 0.1, abs=0.01) and plan["unmet_tons"] == 0
    short = calc.freight_plan([hubs[0]], markets, 0.1)
    assert short["unmet_tons"] == pytest.approx(50)


CUSTOMERS = [
    {"Customer": f"C{i}", "Demand": demand, "lat": lat, "lon": lon}
    for i, (demand, lat, lon) in enumerate([(150, 24.71, 46.68), (200, 24.67, 46.72), (120, 24.74, 46.57), (180, 24.79, 46.62)])
]
WAREHOUSES = [
    {"name": "North", "lat": 24.80, "lon": 46.65, "capacity": 400, "fixed_cost": 900},
    {"name": "South", "lat": 24.68, "lon": 46.60, "capacity": 450, "fixed_cost": 700},
    {"name": "East", "lat": 24.70, "lon": 46.78, "capacity": 700, "fixed_cost": 1500},
]


def every_plan():
    """Cost and kg of every assignment of the four customers that fits the capacities."""
    for choice in itertools.product(range(3), repeat=4):
        load = [sum(CUSTOMERS[i]["Demand"] for i in range(4) if choice[i] == j) for j in range(3)]
        if any(load[j] > WAREHOUSES[j]["capacity"] for j in range(3)):
            continue
        unit_km = sum(CUSTOMERS[i]["Demand"] * calc.haversine_km(CUSTOMERS[i]["lat"], CUSTOMERS[i]["lon"], WAREHOUSES[j]["lat"], WAREHOUSES[j]["lon"]) for i, j in enumerate(choice))
        yield sum(WAREHOUSES[j]["fixed_cost"] for j in set(choice)) + 1.25 * unit_km, 0.22 * unit_km


def test_warehouse_plan_equals_the_best_of_every_plan():
    plans = list(every_plan())
    lowest_cost, lowest_carbon = min(p[0] for p in plans), min(p[1] for p in plans)
    cheapest = calc.solve_warehouse_plan(CUSTOMERS, WAREHOUSES, 1, 0)
    assert (cheapest["status"], cheapest["total_cost"]) == ("Optimal", pytest.approx(lowest_cost, abs=0.01))
    assert calc.solve_warehouse_plan(CUSTOMERS, WAREHOUSES, 0, 1)["total_carbon_kg"] == pytest.approx(lowest_carbon, abs=0.01)
    mixed = calc.solve_warehouse_plan(CUSTOMERS, WAREHOUSES, 0.5, 0.5)
    best = min(plans, key=lambda p: p[0] / lowest_cost + p[1] / lowest_carbon)
    assert (mixed["total_cost"], mixed["total_carbon_kg"]) == (pytest.approx(best[0], abs=0.01), pytest.approx(best[1], abs=0.01))
    # The cost shown is the cost of the rows shown, plus the open warehouses.
    fixed = sum(w["fixed_cost"] for w in WAREHOUSES if w["name"] in mixed["warehouses_open"])
    assert mixed["total_cost"] == pytest.approx(fixed + sum(r["Transport Cost ($)"] for r in mixed["rows"]), abs=0.05)


def test_an_impossible_warehouse_plan_has_no_cost():
    plan = calc.solve_warehouse_plan(CUSTOMERS, [{**WAREHOUSES[0], "capacity": 100}], 1, 0)
    assert (plan["status"], plan["total_cost"], plan["total_carbon_kg"]) == ("Infeasible", None, None)
    with pytest.raises(ValueError, match="at least one weight"):
        calc.solve_warehouse_plan(CUSTOMERS, WAREHOUSES, 0, 0)


# --------------------------------------------------------------------------- comparison and carbon

def supplier(name, cost, lead, carbon=5, risk=5):
    return dict(zip(("Supplier", *calc.SUPPLIER_CRITERIA), (name, cost, lead, carbon, risk)))


def test_supplier_scores_are_min_max_weighted():
    # Cost 40, 50, 60 scores 100, 50, 0. Lead 20, 10, 15 scores 0, 100, 50. Carbon and risk are equal: 100 for all.
    # Weights 3, 1, 0, 0: A = 75, B = (150 + 100) / 4 = 62.5, C = 12.5.
    ranked = calc.rank_suppliers([supplier("A", 40, 20), supplier("B", 50, 10), supplier("C", 60, 15)], dict(zip(calc.SUPPLIER_CRITERIA, (3, 1, 0, 0))))
    assert dict(zip(ranked["Supplier"], ranked["Weighted Score"])) == {"A": 75, "B": 62.5, "C": 12.5}
    with pytest.raises(ValueError, match="Unit Cost"):
        calc.rank_suppliers([supplier("A", None, 20), supplier("B", 50, 10)], dict(zip(calc.SUPPLIER_CRITERIA, (1, 1, 1, 1))))


def test_only_a_policy_beaten_on_both_measures_is_dominated():
    # P6 (13,900, 3.5%) is beaten by P1 (12,450, 3.2%). The old screen called P3 and P5 dominated,
    # but no other policy is both cheaper and safer than either of them.
    table = pd.DataFrame({"cost": [12450, 13800, 11200, 15100, 10900, 13900], "risk": [3.2, 1.5, 8.4, 0.8, 11.2, 3.5]})
    assert calc.non_dominated(table, ["cost", "risk"]) == [True, True, True, True, True, False]
    with pytest.raises(ValueError):
        calc.non_dominated(table.assign(risk=[1, 2, 3, None, 5, 6]), ["cost", "risk"])


def activity(**changes):
    return {"Scope": "Scope 2", "Activity": "Electricity", "Amount": 900_000, "Unit": "kWh", "Factor (kg CO2e per unit)": 0.55,
            "Factor source": "Grid operator", "Factor date": "2026-01-01", **changes}


def test_emissions_are_amount_times_factor():
    # 900,000 kWh x 0.55 kg = 495,000 kg = 495 t.
    assert calc.emissions_table([activity()])["Emissions (t CO2e)"].tolist() == [pytest.approx(495)]
    for missing in ({"Factor (kg CO2e per unit)": None}, {"Factor source": ""}, {"Amount": -1}):
        with pytest.raises(ValueError):
            calc.emissions_table([activity(**missing)])


# --------------------------------------------------------------------------- hashes and records

def test_sha256_is_sha256():
    # Published test vector (FIPS 180-2) for the text "abc".
    assert calc.sha256_hex("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_changing_a_record_breaks_the_chain():
    chain = []
    for entry in ("first", "second", "third"):
        chain = calc.add_chain_record(chain, timestamp="2026-01-01T00:00:00Z", user="u", entry=entry)
    assert calc.first_broken_record(chain) is None
    assert calc.first_broken_record([chain[0], {**chain[1], "Entry": "changed"}, chain[2]]) == 2
    assert calc.first_broken_record([chain[0], chain[2]]) == 2
    with pytest.raises(ValueError):
        calc.add_chain_record(chain, timestamp="t", user="u", entry=" ")


def test_the_check_script_accepts_the_files_and_reports_a_change(tmp_path):
    packages = f"numpy=={metadata.version('numpy')}"
    (tmp_path / "data.csv").write_bytes(b"a,b\n1,2\n")
    (tmp_path / "manifest.json").write_text(calc.reproducibility_manifest({"packages": packages}, {"data.csv": b"a,b\n1,2\n"}, "SHA3-512"))
    (tmp_path / "verify_files.py").write_text(calc.VERIFY_SCRIPT)

    def check():
        return subprocess.run([sys.executable, str(tmp_path / "verify_files.py")], capture_output=True, text=True)

    assert (check().returncode, "No differences found" in check().stdout) == (0, True)
    (tmp_path / "data.csv").write_bytes(b"a,b\n1,3\n")
    assert check().returncode == 1 and "CHANGED  data.csv" in check().stdout


# --------------------------------------------------------------------------- research pages

def test_by_product_price_splits_the_gain():
    # The supplier saves 40, the buyer saves 100 and spends 60: gain 80, so 40 each at a price of 0.
    even = calc.byproduct_exchange(40, 100, 60)
    assert (even["gain"], even["price"], even["supplier_gain"], even["buyer_gain"]) == (80, 0, 40, 40)
    # It is the Nash solution: no other price gives a larger product of the two gains.
    best = max(np.arange(-40, 40, 0.5), key=lambda price: (price + 40) * (100 - 60 - price))
    assert best == even["price"]
    assert calc.byproduct_exchange(10, 20, 40)["price"] is None


def test_a_prediction_outside_its_tolerance_is_contradicted():
    rows = [{"Prediction": name, "Predicted value": 4, "Measured value": measured, "Tolerance (+/- %)": 10} for name, measured in (("near", 4.3), ("far", 5.2))]
    # |4.3 - 4| / 4 = 7.5%. |5.2 - 4| / 4 = 30%.
    result = calc.check_predictions(rows)
    assert result["Error (%)"].tolist() == pytest.approx([7.5, 30]) and result["Result"].tolist() == ["Not contradicted", "Contradicted"]
    with pytest.raises(ValueError, match="other than zero"):
        calc.check_predictions([{**rows[0], "Predicted value": 0}])


def test_lowest_qubo_energy_is_the_cheapest_assignment():
    costs = pd.DataFrame([[4, 1, 3], [2, 0, 5], [3, 2, 2]])
    result = calc.assignment_qubo(costs)
    matrix = result["qubo"].to_numpy()
    energy = min(np.array(bits) @ matrix @ np.array(bits) for bits in itertools.product((0, 1), repeat=9)) + result["offset"]
    by_listing = min(sum(costs.iloc[i, j] for i, j in enumerate(order)) for order in itertools.permutations(range(3)))
    assert energy == pytest.approx(by_listing) == result["minimum_cost"] == 5
    with pytest.raises(ValueError):
        calc.assignment_qubo(costs.iloc[:2])


def test_shocks_change_demand_and_supply_only_in_their_periods():
    # Steady 100 in and out with 50 in stock. In periods 2 and 3 demand is 150 and supply 50:
    # period 2 has 100 to sell against 150 (50 short), period 3 has 50 against 150 (100 short).
    run = calc.simulate_shocks(4, "Normal", 100, 0, 50, 100, [
        {"Shock": "s", "First period": 2, "Last period": 3, "Demand change (%)": 50, "Supply change (%)": -50}], 1)
    assert run["Unmet demand"].tolist() == [0, 0, 0, 0]
    assert run["Unmet demand with shocks"].tolist() == [0, 50, 100, 0]
    assert run["Stock with shocks"].tolist() == [50, 0, 0, 0]


@pytest.mark.parametrize("shape", [s for s in calc.DEMAND_SHAPES if s != "Poisson"])
def test_every_demand_shape_has_the_mean_and_spread_entered(shape):
    sample = calc.simulate_shocks(2000, shape, 120, 18, 0, 0, [], 3)["Demand"]
    assert (sample.mean(), sample.std()) == (pytest.approx(120, abs=1.5), pytest.approx(18, abs=1.2))


def test_code_is_read_and_not_run(tmp_path):
    marker = tmp_path / "ran"
    functions, assertions = calc.code_structure(f"open({str(marker)!r}, 'w')\ndef f(a, b):\n    assert a >= b\n    for i in range(3):\n        if i: pass\n    return a\n")
    assert not marker.exists()
    assert functions.iloc[0][["Function", "Arguments", "Branches", "Loops", "Assertions", "Returns"]].tolist() == ["f", "a, b", 1, 1, 1, 1]
    assert assertions.to_dict("records") == [{"Line": 3, "Condition checked": "a >= b"}]
    with pytest.raises(ValueError, match="Line 1"):
        calc.code_structure("def f(:")


ITEMS = [{"Item": "A", "Cost per unit": 5, "Minimum": 0, "Maximum": 60}, {"Item": "B\nimport os", "Cost per unit": 3, "Minimum": 10, "Maximum": 50.5}]


@pytest.mark.parametrize("kind, total", [("Continuous", 399.0), ("Integer", 400.0)])
def test_generated_pulp_model_solves_to_the_hand_answer(capsys, kind, total):
    # 100 units needed. B is cheaper: 50.5 x 3 + 49.5 x 5 = 399. In whole units 50 x 3 + 50 x 5 = 400.
    exec(compile(calc.cost_model_code("PuLP (Python)", ITEMS, 100, kind), "model", "exec"), {})
    printed = capsys.readouterr().out
    assert "Status: Optimal" in printed and f"Total cost: {total}" in printed


def test_generated_code_is_valid_and_refuses_an_impossible_total():
    for language in calc.MODEL_LANGUAGES:
        code = calc.cost_model_code(language, ITEMS, 100, "Integer")
        assert "\nimport os" not in code
        if "Python" in language:
            compile(code, language, "exec")
    with pytest.raises(ValueError, match="No solution exists"):
        calc.cost_model_code("AMPL", ITEMS, 200, "Continuous")


def test_draft_script_runs_and_the_draft_paper_is_well_formed(capsys):
    title = 'A "quoted" 50% & $x_1$ \\ {title}'
    script = calc.draft_smoothing_script(title)
    exec(compile(script, "draft", "exec"), {"__name__": "__main__"})
    # Exponential smoothing with alpha 0.3 leaves alpha / (2 - alpha) = 0.176 of the variance.
    ratio = float(capsys.readouterr().out.rsplit(":", 1)[1])
    assert ratio == pytest.approx(0.3 / 1.7, abs=0.03)

    paper = calc.draft_paper_latex(title, [{"Source Domain": "F&M"}])
    begins = [line for line in paper.splitlines() if "\\begin{" in line]
    assert "\\begin{title}" not in paper and paper.count("\\title{") == 1 and paper.count("\\maketitle") == 1
    assert len(begins) == sum("\\end{" in line for line in paper.splitlines())
    assert "UNVERIFIED DRAFT" in paper and "proving that" not in paper and "F\\&M" in paper


def test_bibtex_reads_what_is_there_and_invents_nothing():
    text = '@article{lee19,\n  title = {A {Big} Study\n   of things},\n  author = "Lee, K. and Wu, B.", year = 2019}\n@book{b2, title={T}}'
    assert calc.parse_bibtex(text) == [
        {"key": "lee19", "author": "Lee, K. and Wu, B.", "title": "A Big Study of things", "year": "2019", "doi": ""},
        {"key": "b2", "author": "", "title": "T", "year": "", "doi": ""},
    ]
    assert calc.parse_bibtex(calc.bibtex_entry("b2", {"title": "T", "year": ""})) == [{"key": "b2", "author": "", "title": "T", "year": "", "doi": ""}]


def test_trend_to_the_alarm_limit():
    # 5.0, 5.5, 6.0 on days 0, 5, 10: 0.1 a day, 3 mm/s to go, 30 days.
    assert calc.trend_to_limit([0, 5, 10], [5.0, 5.5, 6.0], 9)["days_left"] == pytest.approx(30)
    assert calc.trend_to_limit([0, 5, 10], [6.0, 5.5, 5.0], 9)["days_left"] is None
    assert calc.trend_to_limit([0, 5, 10], [5.0, 5.5, 9.5], 9)["days_left"] == 0
    with pytest.raises(ValueError, match="three different days"):
        calc.trend_to_limit([0, 0, 1], [5, 5, 6], 9)


# --------------------------------------------------------------------------- the screens

RESEARCH = "Research Pack Tier"


@pytest.fixture
def app(monkeypatch, tmp_path):
    """Open modules in the real app, with the working directory and the edge call restored afterwards."""
    import durable_account_store

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(durable_account_store, "_edge_call", durable_account_store._edge_call)
    from open_module import open_module

    def open_it(name, tier="Enterprise Plus Tier", **options):
        # The menu section has to list the module, or the next run falls back to another one.
        if tier == RESEARCH or name == "Inventory Playback":
            options["section"] = "RESEARCH" if tier == RESEARCH else "OPTIMIZE"
        return open_module(name, tier=tier, **options)

    return open_it


def run_again(at):
    """Rerun the page, as any click does, and check that it is still the same page without an error."""
    module = at.session_state["selected_module"]
    at.run()
    assert not at.exception and at.session_state["selected_module"] == module
    return at


def metrics(at):
    return {m.label: m.value for m in at.metric}


def everything(at):
    """All text on the page that a user can read."""
    parts = [str(e.value) for kind in ("title", "header", "subheader", "markdown", "caption", "info", "success", "warning", "error", "code", "json") for e in getattr(at, kind)]
    parts += [f"{m.label} {m.value} {m.delta}" for m in at.metric] + [b.label for b in at.button]
    text = " ".join(parts + [d.value.to_csv() for d in at.dataframe])
    return re.sub(r"<style>.*?</style>", "", text, flags=re.DOTALL)


def press(at, name):
    next(b for b in at.button if b.key == name or name in b.label).click()
    return run_again(at)


# Module, tier, claims that must be gone, text that must be there.
SCREENS = [
    ("AGV Fleet Dispatcher", None, ["Collision-Free", "E-STOP", "HALT", "96.4%", "Live Sync", "Auto-Recharge", "A* Routing"], ["cannot move, stop or locate", "physical emergency stop"]),
    ("Carbon Accounting", None, ["1,420.5", "SBTi", "SGS Assurance", "On Track", "68%"], ["No outside body has checked it", "sample data"]),
    ("IoT Digital Twin", None, ["48 / 50", "99.85%", "MQTT Broker", "Dispatch Command"], ["No sensor is connected", "sample data"]),
    ("Persistence", None, ["4.2 MB", "AEGIS_Production", "Snapshot_2026", "Mohammed", "Fully Indexed"], ["Save workspace now", "Your Recent Activity"]),
    ("FastAPI Gateway", None, ["200 OK", "Latency", "Active Worker Nodes"], ["sends no request", "curl -X POST"]),
    ("Agentic Workflows", None, ["24 / 24", "2,840", "$124,500", "Launch Agent"], ["No agent runs from this page"]),
    ("Predictive Maintenance Hub", None, ["Telemetry Active", "Live Telemetry", "Weibull failure distributions"], ["No sensor is connected"]),
    ("Autonomous Cognitive Operations & Zero-Knowledge Mesh (ACO-ZKMS)", RESEARCH, ["Zero Information Leakage", "+38.2%", "0.018%", "1,000 Hz"], ["Zero-knowledge proofs, encrypted sharing"]),
    ("🔄 Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)", RESEARCH, ["Zero Empirical Drift", "zero drift violations"], ["does not prove the prediction"]),
    ("🔌 Edge-Connected IoT Digital Twin Bridge", RESEARCH, ["Ultra-Stable", "0.02%", "~4.2 ms", "Initialize Live"], ["No gateway is connected"]),
    ("Decentralized Cryptographic Reproducibility Vault", RESEARCH, ["100% Certified", "Bit-for-Bit", "Unforgeable", "BLAKE3"], ["do not show that the study is correct"]),
    ("Automated Code-to-Formal-Proof Verifier", RESEARCH, ["PASSED", "Z3 SMT", "Counterexample Found"], ["makes no proof"]),
    ("Real-Time Quantum-Classical Hybrid Optimization Router", RESEARCH, ["12.4x", "Speedup", "zero penalty violations"], ["No quantum computer or emulator is connected"]),
    ("Automated Theory-to-Code Formalizer", RESEARCH, ["O(n² log n)", "1,420 vertices", "Convex Verified"], ["does not read or interpret text"]),
    ("Adversarially Stressed Synthetic Industrial Twins", RESEARCH, ["certified safe", "Privacy Budget"], ["One simulated run", "no privacy protection is applied"]),
    ("Adversarial Chaos & Shock Injector", RESEARCH, ["Resilience Index", "Certified", "Privacy Budget"], ["One simulated run"]),
    ("Live Reproducible Paper Canvas", RESEARCH, ["8f4c29a", "Verified Reproducible"], ["does not show that the model is right"]),
    ("Adversarial AI Peer-Review Swarm", RESEARCH, ["Desk-Rejection", "Novelty Index", "Convene"], ["No AI or reviewer reads your manuscript"]),
]


@pytest.mark.parametrize("module, tier, gone, shown", SCREENS, ids=[s[0][:40] for s in SCREENS])
def test_invented_results_are_gone(app, module, tier, gone, shown):
    at = app(module, tier=tier or "Enterprise Plus Tier")
    assert not at.exception
    text = everything(at)
    assert [claim for claim in gone if claim in text] == []
    assert [line for line in shown if line not in text] == []
    run_again(at)


def test_prediction_check_starts_from_worked_out_values_and_says_the_measurements_are_samples(app):
    at = app("🔄 Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)", tier=RESEARCH)
    assert not at.exception
    # Smoothing: S = a*X + (1 - a)*S_before with uncorrelated X of variance 1 is the sum of a*(1 - a)^k * X_k, so
    # Var(S) = a^2 * sum((1 - a)^(2k)) = 0.09 * (1 + 0.49 + 0.49^2 + ...) = 0.09 / 0.51 = 17.647 %. Summed term by term here.
    alpha = 0.3
    kept_variance = 100 * sum(alpha**2 * (1 - alpha) ** (2 * k) for k in range(400))
    # M/M/1 at load 0.8, in units of one service time (mean 1, second moment 2): Pollaczek-Khinchine gives the wait
    # in the queue as arrival rate * second moment / (2 * (1 - load)) = 0.8 * 2 / (2 * 0.2) = 4.
    load = 0.8
    wait_in_queue = load * 2 / (2 * (1 - load))
    table = next(d.value for d in at.dataframe if "Result" in d.value.columns)
    assert table["Predicted value"].tolist() == pytest.approx([kept_variance, wait_in_queue], abs=0.05)
    assert "18" not in table["Prediction"].iloc[0], "the claim must not state a typed, rounded percentage"
    # The sample outcome still shows one prediction that holds and one that is contradicted: |19.1 - 17.6| / 17.6 = 8.5 % <= 10 %,
    # |5.2 - 4| / 4 = 30 % > 10 %.
    assert table["Result"].tolist() == ["Not contradicted", "Contradicted"]
    shown = metrics(at)
    assert (shown["Predictions Checked"], shown["Contradicted"]) == ("2", "1")
    assert "The measured values are sample numbers, not measurements" in everything(at)
    run_again(at)


def test_agv_simulation_steps_and_survives_a_visit_to_the_digital_twin(app):
    at = app("AGV Fleet Dispatcher")
    # AMR-01 drives from (1, 2) toward (10, 10): one cell each way, sqrt(2) m, on top of 142.5 m.
    press(at, "Step Simulation Tick")
    first = at.session_state["agv_fleet"][0]
    assert (first["x"], first["y"]) == (2, 3) and first["dist_traveled"] == pytest.approx(142.5 + math.sqrt(2))
    press(at, "agv_simulation_idle_btn")
    assert "No vehicle received a command" in everything(at)
    # The Digital Twin page stores the fleet under other field names.
    at.session_state["agv_fleet"] = [{"agv_id": "AGV-9", "task": "Move", "status": "IDLE", "battery": 50}]
    run_again(at)
    assert not at.exception and at.session_state["agv_fleet"][0]["id"] == "AGV-9"


def test_webhook_page_builds_a_payload_and_does_not_claim_to_send(app):
    at = app("Webhook Alerts")
    at.selectbox(key="webhook_format").set_value("Plain JSON")
    at.text_area(key="webhook_details").set_value("Dock 3")
    run_again(at)
    payload = json.loads(next(c.value for c in at.code if '"event"' in c.value))
    assert (payload["event"], payload["details"]) == ("Stockout Risk Breached", "Dock 3")
    text = everything(at)
    assert "does not send webhooks" in text
    assert not any(claim in text for claim in ("Delivered", "200 OK", "dispatched", "Send Test"))


def test_carbon_page_adds_up_its_own_table(app):
    # 250,000 x 0.18 + 30,000 x 2.7 = 126 t. 900,000 x 0.55 = 495 t. 1.2m x 0.1 + 150 x 1,900 = 405 t.
    shown = metrics(app("Carbon Accounting"))
    assert [shown[k] for k in ("Scope 1", "Scope 2", "Scope 3", "Total Emissions")] == ["126.0 t CO2e", "495.0 t CO2e", "405.0 t CO2e", "1,026.0 t CO2e"]


def test_ledger_detects_an_edited_record(app):
    at = app("Cryptographic Ledger")
    for batch in ("B-1", "B-2"):
        at.text_input(key="ledger_batch_id").set_value(batch)
        at.text_input(key="ledger_supplier").set_value("Acme").run()
        press(at, "ledger_add_btn")
    assert "All 2 hashes match" in everything(at)
    at.session_state["ledger_history"][0]["Entry"] = "Batch B-1; supplier Someone Else"
    run_again(at)
    assert "Record 1 does not match" in everything(at)
    assert "a3f8b92c" not in everything(at) and "validated" not in everything(at).lower()


def test_activity_list_shows_only_the_signed_in_user(app):
    at = app("Persistence", user="tenant-a")
    import sqlite3

    with sqlite3.connect("enterprise_full_workspace.db") as conn:
        conn.executemany("INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-01', ?, ?)", [("tenant-a", "own-action"), ("tenant-b", "secret-action")])
    run_again(at)
    text = everything(at)
    assert "own-action" in text and "secret-action" not in text


def test_lean_and_quality_figures_come_from_their_tables(app):
    lean = app("Lean Manufacturing & Shop Floor Operations")
    assert not lean.exception
    text = everything(lean)
    assert "79.1" in text and "28%" not in text and "0.099" in text
    quality = app("Quality Control, Six Sigma & Reliability")
    assert not quality.exception
    # Five values per subgroup: X-bar limits are A2 = 0.577 mean ranges from the centre, and the
    # range chart ends at D4 = 2.114 mean ranges. The old page used three standard
    # deviations of the means, and drew no range chart.
    sample = quality.session_state["spc_samples"]
    charts = " ".join(chart.proto.spec for chart in quality.get("plotly_chart"))
    assert f"UCL {sample['Mean'].mean() + 0.577 * sample['Range'].mean():.2f}" in charts
    assert f"UCL {2.114 * sample['Range'].mean():.2f}" in charts
    assert "2 subgroup(s) outside the control limits: SG-14, SG-15" in everything(quality)


def test_economics_shows_irr_payback_and_the_irs_table(app):
    at = run_again(app("Engineering Economics & Finance"))
    # -100, 25, 35, 45, 55 thousand at 10%. Discounted inflows 22.727, 28.926, 33.809, 37.566 less 100 = 23.028.
    # After year 3, 14.538 is left and 14.538 / 37.566 = 0.39 of year 4 repays it.
    # At 18.93% the inflows are worth 21.02 + 24.75 + 26.75 + 27.49 = 100.0, so that is the IRR.
    shown = metrics(at)
    assert (shown["Net Present Value (NPV)"], shown["Discounted Payback"], shown["Internal Rate of Return"]) == ("$23,027.80", "3.39 Yrs", "18.93%")
    # Five-year property costing $150,000: 20, 32, 19.2, 11.52, 11.52 and 5.76 percent.
    table = next(d.value for d in at.dataframe if "MACRS" in d.value.columns)
    assert table["MACRS"].tolist() == pytest.approx([30_000, 48_000, 28_800, 17_280, 17_280, 8_640])


def test_meio_page_calculates_from_demand_variation(app):
    at = press(app("MEIO Matrix"), "run_meio_opt_btn")
    run_again(at)  # The result stays on the page.
    # 1.644854 x (12 x 30 x 1 + 3 x 90 x sqrt(3) + 1 x 220 x sqrt(6)) = 592.1 + 769.2 + 886.4 = 2,247.8.
    assert metrics(at)["Safety Stock, all nodes"] == "2,248 units"
    assert "Converged" not in everything(at)


def test_monte_carlo_page_reports_a_reorder_point(app):
    at = press(app("Monte Carlo Sim"), "run_monte_carlo_btn")
    run_again(at)
    assert "682.2 units" in everything(at)
    shown = float(metrics(at)["Reorder Point for 95% Cover"].replace(",", "").split()[0])
    assert shown == pytest.approx(682.24, abs=12)


def test_milp_page_reports_the_cost_of_its_plan_and_refuses_an_impossible_one(app):
    at = press(app("MILP Solvers"), "run_milp_solver_btn_tab1")
    run_again(at)
    assert metrics(at)["Total Cost of This Plan"] == "$14,995.18"
    at.session_state["warehouses_list"] = [{**w, "capacity": 10} for w in at.session_state["warehouses_list"]]
    run_again(at)
    assert "No plan exists" in " ".join(e.value for e in at.error) and "Total Cost of This Plan" not in metrics(at)


def test_supplier_page_ranks_with_relative_weights(app):
    at = app("Supplier Risk Matrix")
    for key, value in (("supplier_weight_cost", 0), ("supplier_weight_lead", 100), ("supplier_weight_carbon", 0), ("supplier_weight_geo", 0)):
        at.slider(key=key).set_value(value)
    run_again(at)
    # Only lead time counts. The sample has 5, 3, 7 and 4 days, which score 50, 100, 0 and 75: average 56.25.
    top = next(m for m in at.metric if m.label.endswith("Highest Score"))
    assert (top.value, top.delta) == ("Apex Logistics Hub", "Score 100.0 of 100")
    assert float(next(v for k, v in metrics(at).items() if k.endswith("Average Composite Score"))) == pytest.approx(56.25, abs=0.06)


@pytest.mark.parametrize("module", ["Geospatial Network Designer", "Warehouse Heatmap", "Scenarios", "Green IE & Sustainability", "Production Planning & Control (PPC)"])
def test_other_changed_pages_open_twice(app, module):
    at = app(module)
    assert not at.exception
    text = everything(at)
    assert [claim for claim in ("Aisle 3, Rack 7-9", "14.2%", "Multi-Level Verified", "ESG Verified", "Class A-", "1420.5", "98.5%") if claim in text] == []
    run_again(at)


def test_sensitivity_page_uses_the_costs_in_its_table(app):
    # Costs that move with volume: 50,000 + 60% of 35,000 + 80% of 20,000 = 87,000. A 15% swing is $13,050.
    at = app("Sensitivity Analysis")
    top = next(m for m in at.metric if m.label == "Largest Driver")
    assert (top.value, top.delta) == ("Demand volume", "+/- $13,050")
    at.slider(key="sensitivity_demand_swing").set_value(0)
    run_again(at)
    # Transport is now the largest: 50,000 x 20%.
    assert next(m for m in at.metric if m.label == "Largest Driver").delta == "+/- $10,000"


def test_inventory_playback_follows_the_inputs(app):
    # 800 in stock and exactly 20 sold a day. Stock is 240 after day 28, below the reorder point of
    # 250, and that order arrives after day 30. Day 30 ends with 800 - 600 = 200 and no shortage.
    at = app("Inventory Playback")
    at.number_input(key="inv_demand_sd").set_value(0.0)
    run_again(at)
    shown = " ".join(f"{m.label} {m.value}" for m in at.metric)
    assert "Ending Inventory 200 Units" in shown and "Days with a Shortage 0 of 30" in shown


def test_sample_manuscript_reports_no_invented_finding(app):
    at = app("LaTeX Document Formatter", tier=RESEARCH)
    assert not at.exception
    assert "14.2%" not in everything(at) + " ".join(t.value for t in at.text_area)


def test_queue_page_simulates_and_keeps_the_result(app):
    at = press(app("Digital Twin & Discrete-Event Simulation"), "run_des_queue_btn")
    run_again(at)
    assert "seed 42" in everything(at) and "MES Synchronized" not in everything(at)


def test_the_plant_floor_is_drawn_and_not_shown_as_code(app):
    at = app("Digital Twin & Discrete-Event Simulation")
    drawing = next(item.value for item in at.markdown if "<svg" in item.value)
    # Markdown (CommonMark) shows a line indented by four spaces, and the lines after a blank one, as code.
    assert not any(line.startswith("    ") for line in drawing.splitlines()) and "\n\n" not in drawing.strip()
    placed = [agv for agv in at.session_state["agv_fleet"] if agv["x"] is not None and agv["y"] is not None]
    assert drawing.count("<g transform") == len(at.session_state["dt_workstations"]) + len(placed) > 0


def test_regression_page_fits_without_statsmodels(app):
    at = press(app("Advanced Regression Analysis", tier=RESEARCH), "Fit Regression")
    run_again(at)
    assert not at.error and "R-Squared ($R^2$)" in metrics(at)


def test_ucmie_page_creates_a_draft_that_runs(app):
    at = press(app("🔌 Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)", tier=RESEARCH), "ucmie_create_draft_btn")
    run_again(at)
    text = everything(at)
    assert "unverified draft" in text
    assert not any(claim in text for claim in ("8.4", "99.4%", "99.2%", "-482.91", "proving that", "match verified"))
    compile(at.session_state["ucmie_generated_artifacts"]["code"], "draft", "exec")


def test_surrogate_page_calls_no_undominated_policy_dominated(app):
    at = app("Autonomous Parametric Surrogate Swarm", tier=RESEARCH)
    assert metrics(at)["Policies Not Dominated"] == "5 of 6"
    assert not any(claim in everything(at) for claim in ("0.984", "340x"))


def test_literature_page_starts_empty_and_drops_the_invented_papers(app):
    at = app("Literature & Citation Matrix", tier=RESEARCH)
    assert metrics(at)["Papers"] == "0"
    at.session_state["lit_matrix_df"] = pd.DataFrame([
        {"Paper ID": "Smith_2025", "Authors (Year)": "Smith & Doe (2025)", "Primary Findings": "Bottleneck mitigation"},
        {"Paper ID": "Own_2020", "Authors (Year)": "Own (2020)", "Primary Findings": "Mine"},
    ])
    run_again(at)
    assert not at.exception and at.session_state["lit_matrix_df"]["Paper ID"].tolist() == ["Own_2020"]
    for key, value in (("lit_new_authors", "Lee, K."), ("lit_new_year", "2019"), ("lit_new_title", "A study")):
        at.text_input(key=key).set_value(value)
    run_again(at)
    press(at, "lit_add_paper_btn")
    assert at.session_state["lit_matrix_df"]["Authors (Year)"].tolist() == ["Own (2020)", "Lee, K. (2019)"]
