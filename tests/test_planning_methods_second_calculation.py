"""Optimisation, site, simulation, forecast and ranking methods against a second calculation that takes another way.

Random made-up data. This shows that the code does what it says, not that a method suits a real case.
"""
from __future__ import annotations

import itertools
import math
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest
from scipy import stats

import shoir_app_calculations as calc
import shoir_engine_studio as studio
import shoir_forecasting as forecasting
import shoir_optimization as optimization
import shoir_target_engines as engines


def corners(rows, limits):
    """Every corner of {x: rows x <= limits}, from each choice of as many rows as there are variables."""
    rows, limits = np.asarray(rows, float), np.asarray(limits, float)
    for chosen in itertools.combinations(range(len(rows)), rows.shape[1]):
        block = rows[list(chosen)]
        if abs(np.linalg.det(block)) > 1e-9:
            point = np.linalg.solve(block, limits[list(chosen)])
            if (rows @ point <= limits + 1e-7).all():
                yield point


def boxed(rows, limits, top):
    size = len(rows[0])
    return np.vstack([rows, np.eye(size), -np.eye(size)]), np.r_[limits, np.full(size, top), np.zeros(size)]


@pytest.mark.parametrize("seed", range(30))
def test_linear_program_and_whole_numbers(seed):  # M-31: every corner, and every whole-number point.
    rng = np.random.default_rng(seed)
    size, sense = int(rng.integers(2, 4)), "min" if seed % 2 else "max"
    rows, cost = rng.integers(-3, 7, (3, size)).astype(float), rng.integers(-5, 9, size).astype(float)
    limits = rows @ rng.integers(0, 5, size) + rng.integers(0, 6, 3)  # At least one point is allowed.
    names = ["A 1", "A_1", "A-1"][:size]
    variables = pd.DataFrame({"Variable": names, "Lower": 0, "Upper": 6, "Objective Coef": cost, "Integer": False, "Binary": False})
    flip = rng.random(3) < 0.5  # The same rule written the other way round.
    constraints = pd.DataFrame([{**{name: (-value if turn else value) for name, value in zip(names, row)}, "Constraint": f"c{i}", "Sense": ">=" if turn else "<=", "RHS": -limit if turn else limit}
                                for i, (row, limit, turn) in enumerate(zip(rows, limits, flip))])
    best = min if sense == "min" else max
    values, about = studio.solve_lp_or_milp(variables, constraints, sense, "LP")
    assert about["Objective"] == pytest.approx(best(cost @ point for point in corners(*boxed(rows, limits, 6))), abs=1e-6)
    assert (rows @ values["Value"] <= limits + 1e-6).all() and cost @ values["Value"] == pytest.approx(about["Objective"], abs=1e-6)
    values, about = studio.solve_lp_or_milp(variables.assign(Integer=True), constraints, sense, "MILP")
    grid = np.array(list(itertools.product(range(7), repeat=size)))
    assert about["Objective"] == pytest.approx(best(grid[(grid @ rows.T <= limits + 1e-9).all(axis=1)] @ cost), abs=1e-6)
    assert (rows @ values["Value"] <= limits + 1e-6).all() and np.allclose(values["Value"], values["Value"].round())


@pytest.mark.parametrize("seed", range(30))
def test_convex_quadratic_program(seed):  # M-32: every set of rules that may hold with equality, solved exactly.
    rng = np.random.default_rng(seed)
    size = int(rng.integers(2, 4))
    root = rng.normal(size=(size, size))
    curve, slope = root @ root.T + 0.1 * np.eye(size), rng.normal(0, 4, size)
    rows = rng.integers(-3, 7, (2, size)).astype(float)
    limits = rows @ rng.uniform(0, 4, size) + rng.uniform(0, 3, 2)
    every, bounds = boxed(rows, limits, 5)
    best = math.inf
    for count in range(size + 1):
        for active in map(list, itertools.combinations(range(len(every)), count)):
            system = np.block([[curve, every[active].T], [every[active], np.zeros((count, count))]])
            if abs(np.linalg.det(system)) > 1e-10:
                point = np.linalg.solve(system, np.r_[-slope, bounds[active]])[:size]
                if (every @ point <= bounds + 1e-8).all():
                    best = min(best, slope @ point + 0.5 * point @ curve @ point)
    result = optimization.solve_quadratic_program(slope, curve, A_ub=rows, b_ub=limits, bounds=[(0, 5)] * size)
    assert result["proven_optimal"] and result["objective"] == pytest.approx(best, rel=2e-6, abs=2e-6)
    assert (every @ result["variables"] <= bounds + 1e-5).all()


@pytest.mark.parametrize("seed", range(25))
def test_worst_case_and_expected_cost(seed):  # M-33: corners of the plan with the worst cost as an extra variable; corners of the plan.
    rng = np.random.default_rng(seed)
    scenarios, need = rng.integers(1, 10, (3, 2)).astype(float), float(rng.integers(2, 8))
    rows, limits = boxed([[-1.0, -1.0]], [-need], 6)
    lifted = np.vstack([np.c_[scenarios, -np.ones(3)], np.c_[rows, np.zeros(len(rows))]])
    worst = min(point[2] for point in corners(lifted, np.r_[np.zeros(3), limits]))
    result = optimization.solve_robust_linear_program(scenarios, A_ub=[[-1, -1]], b_ub=[-need], bounds=[(0, 6)] * 2)
    assert result["worst_case_objective"] == pytest.approx(worst) == pytest.approx(max(scenarios @ result["variables"]))
    chance = rng.integers(1, 5, 3).astype(float)
    result = optimization.solve_stochastic_linear_program(scenarios, chance, A_ub=[[-1, -1]], b_ub=[-need], bounds=[(0, 6)] * 2)
    assert result["objective"] == pytest.approx(min(sum(p * (row @ point) for p, row in zip(chance, scenarios)) / chance.sum() for point in corners(rows, limits)))


def angle(a, b):
    """Angle between two places from their directions in space."""
    one, two = ([math.cos(math.radians(lat)) * math.cos(math.radians(lon)), math.cos(math.radians(lat)) * math.sin(math.radians(lon)), math.sin(math.radians(lat))] for lat, lon in (a, b))
    return math.atan2(math.hypot(*np.cross(one, two)), float(np.dot(one, two)))


@pytest.mark.parametrize("seed", range(25))
def test_site_with_the_least_transport(seed):  # M-36 and M-37: no place in a net that gets finer is better.
    rng = np.random.default_rng(seed)
    centre = rng.uniform(-60, 60), rng.uniform(-150, 150)
    markets = [(centre[0] + rng.uniform(-12, 12), centre[1] + rng.uniform(-12, 12), float(rng.uniform(1, 9))) for _ in range(int(rng.integers(3, 8)))]
    assert calc.haversine_km(*markets[0][:2], *markets[1][:2]) == pytest.approx(6371.0 * angle(markets[0][:2], markets[1][:2]), rel=1e-9)

    def total(lat, lon):
        return sum(weight * 6371.0 * angle((lat, lon), (one, two)) for one, two, weight in markets)

    here, step = min((market[:2] for market in markets), key=lambda place: total(*place)), 4.0
    while step > 1e-5:
        near = min(((here[0] + i * step, here[1] + j * step) for i in (-1, 0, 1) for j in (-1, 0, 1)), key=lambda place: total(*place))
        here, step = (near, step) if total(*near) < total(*here) else (here, step / 2)
    assert total(*calc.lowest_tonne_km_site(markets)) <= total(*here) * (1 + 1e-9)
    assert total(*calc.lowest_tonne_km_site(markets)) == pytest.approx(total(*here), rel=1e-6)


@pytest.mark.parametrize("seed", range(30))
def test_ranking_without_a_better_row(seed):  # M-39 and M-38
    rng = np.random.default_rng(seed)
    table, low = rng.integers(0, 5, (12, 3)).astype(float), (rng.random(3) < 0.5).tolist()
    table[rng.random((12, 3)) < 0.05] = np.nan
    keep, _ = optimization.pareto_mask(table, low)

    def better(a, b):
        pairs = [(x, y) if small else (y, x) for x, y, small in zip(a, b, low)]
        return all(x <= y for x, y in pairs) and any(x < y for x, y in pairs)

    whole = [row for row in table.tolist() if not any(math.isnan(x) for x in row)]
    assert keep.tolist() == [row in whole and not any(better(other, row) for other in whole) for row in table.tolist()]
    offers = [{"Supplier": f"S{i}", "Price": float(rng.integers(1, 50)), "Days": float(rng.integers(1, 9))} for i in range(5)]
    weights = {"Price": float(rng.integers(1, 5)), "Days": float(rng.integers(0, 5))}

    def score(offer):
        parts = 0
        for name, weight in weights.items():
            column = sorted(other[name] for other in offers)
            parts += weight * (1 if column[0] == column[-1] else (column[-1] - offer[name]) / (column[-1] - column[0]))
        return 100 * parts / sum(weights.values())

    found = calc.rank_suppliers(offers, weights).set_index("Supplier")["Weighted Score"]
    assert found.to_dict() == pytest.approx({offer["Supplier"]: score(offer) for offer in offers}) and found.is_monotonic_decreasing


@pytest.mark.parametrize("seed", range(25))
def test_line_of_stations_with_fixed_times(seed):  # M-30: each job takes the server that is free first, station after station.
    rng = np.random.default_rng(seed)
    gap, jobs, skip = float(rng.integers(1, 6)), int(rng.integers(5, 30)), int(rng.integers(0, 4))
    stations = [(int(rng.integers(1, 4)), float(rng.integers(1, 12))) for _ in range(int(rng.integers(1, 4)))]
    begin = [job * gap for job in range(jobs)]
    ready, waits = list(begin), [0.0] * jobs
    for servers, work in stations:
        free = [0.0] * servers
        for job in range(jobs):
            start = max(ready[job], min(free))
            waits[job] += start - ready[job]
            free[free.index(min(free))] = ready[job] = start + work
    result = engines.simulate_discrete_event_process([{"station": f"S{i}", "servers": servers, "mean_service_time": work} for i, (servers, work) in enumerate(stations)],
                                                     job_count=jobs, mean_interarrival_time=gap, warmup_jobs=skip)
    row = result["replication_results"].iloc[0]
    assert row["Average total queue wait (minutes)"] == pytest.approx(np.mean(waits[skip:]))
    assert row["Average flow time (minutes)"] == pytest.approx(np.mean(np.subtract(ready, begin)[skip:]))
    assert row["Throughput (jobs/minutes)"] == pytest.approx((jobs - skip) / (max(ready) - begin[skip]))
    use = [100 * jobs * work / (servers * max(ready)) for servers, work in stations]
    assert result["station_summary"]["Mean utilization across replications (%)"].tolist() == pytest.approx(use)


def test_line_of_stations_with_random_times():  # M-30: waiting in a single random queue in the long run.
    result = engines.simulate_discrete_event_process([{"station": "one", "mean_service_time": 6.0, "service_distribution": "exponential"}], job_count=8000,
                                                     mean_interarrival_time=10.0, arrival_distribution="exponential", warmup_jobs=500, replications=12)
    waits = result["replication_results"]["Average total queue wait (minutes)"]
    assert abs(waits.mean() - 9.0) < 4 * waits.std(ddof=1) / math.sqrt(12) < 1.5


@pytest.mark.parametrize(("mean", "sd", "lead"), [(100, 10, 9), (20, 4, 2.5), (5, 0, 4)])
def test_demand_over_the_lead_time(mean, sd, lead):  # M-25: spread of a sum of independent days.
    draws = calc.simulate_lead_time_demand(mean, sd, lead, 200_000, 7)
    assert draws.mean() == pytest.approx(mean * lead, rel=0.005) and draws.std() == pytest.approx(sd * math.sqrt(lead), rel=0.01, abs=1e-9)
    assert np.quantile(draws, 0.95) == pytest.approx(mean * lead + 1.644854 * sd * math.sqrt(lead), rel=0.005)


@pytest.mark.parametrize("seed", range(20))
def test_work_sampling(seed):  # M-19: the limits are where the observed share is exactly z standard errors away.
    rng = np.random.default_rng(seed)
    counts = {name: int(rng.integers(0, 60)) + (name == "a") for name in "abc"}
    result, total, z = engines.analyze_work_sampling(counts, 0.95, 4.0), sum(counts.values()), 1.959963985
    for row in result["activity_summary"].to_dict("records"):
        share = counts[row["Activity"]] / total
        low, high = (row[f"95.0% Wilson {end} (%)"] / 100 for end in ("lower", "upper"))
        assert low <= share <= high
        for edge in (low, high):
            assert edge in (0, 1) or (share - edge) ** 2 == pytest.approx(z**2 * edge * (1 - edge) / total, abs=1e-9)
    n = result["minimum_observations_for_target_margin"]
    assert z * math.sqrt(0.25 / n) <= 0.04 < z * math.sqrt(0.25 / (n - 1))


@pytest.mark.parametrize("seed", range(20))
def test_forecast_and_its_band(seed):  # M-45: the normal equations, and the band rebuilt from its description.
    rng = np.random.default_rng(seed)
    n, horizon = int(rng.integers(10, 45)), int(rng.integers(2, 9))
    dates = pd.date_range("2022-01-01", periods=n + horizon, freq="MS")
    yearly = n >= 12
    months = 2 * np.pi * dates.month.to_numpy() / 12

    def terms(count):
        return np.column_stack([np.ones(count), np.arange(count), *([np.sin(months[:count]), np.cos(months[:count])] if yearly else [])])

    y = 100 + 2 * np.arange(n) + 10 * np.sin(months[:n]) + rng.normal(0, 5, n).cumsum() * 0.5
    x = terms(n + horizon)

    def solve(rows):
        return np.linalg.solve(x[:rows].T @ x[:rows], x[:rows].T @ y[:rows])

    beta, free = solve(n), n - x.shape[1]
    spread = math.sqrt(((y - x[:n] @ beta) ** 2).sum() / free)
    ahead = x[n:]
    wide = spread * np.sqrt(1 + np.einsum("ij,ji->i", ahead, np.linalg.solve(x[:n].T @ x[:n], ahead.T)))
    first = max(x.shape[1] - 1 + 3, n // 2, 12 if yearly else 0)
    missed = [[y[start + step] - x[start + step] @ solve(start) for start in range(first, n) if start + step < n] for step in range(horizon)]
    tested = [math.sqrt(np.mean(np.square(errors))) for errors in missed if len(errors) >= 4]
    for step in range(horizon):
        if tested:
            wide[step] = max(wide[step], tested[step] if step < len(tested) else tested[-1] * math.sqrt((step + 1) / len(tested)))
    wide = np.maximum.accumulate(wide) * stats.t.ppf(0.975, free)
    table, _ = forecasting.engineering_forecast(pd.DataFrame({"Date": dates[:n], "Output": y}), "Date", "Output", horizon=horizon)
    found = table[table["Series"] == "Forecast"]
    assert pd.DatetimeIndex(found["Date"]).equals(pd.DatetimeIndex(dates[n:]))
    assert found["Forecast"].tolist() == pytest.approx((ahead @ beta).tolist())
    assert ((found["Upper 95%"] - found["Lower 95%"]) / 2).tolist() == pytest.approx(wide.tolist())


@pytest.mark.parametrize("seed", range(20))
def test_regression_with_several_columns(seed):  # M-46: normal equations with exact fractions of the given numbers.
    rng = np.random.default_rng(seed)
    x, y = rng.integers(-9, 10, (9, 2)), rng.integers(-20, 21, 9)
    full = [[Fraction(1), *map(Fraction, row.tolist())] for row in x]
    square = [[sum(row[i] * row[j] for row in full) for j in range(3)] + [Fraction(i == j) for j in range(3)] for i in range(3)]
    for i in range(3):  # Gauss-Jordan; the matrix is positive definite, so no pivot is zero.
        square[i] = [value / square[i][i] for value in square[i]]
        square = [line if k == i else [a - line[i] * b for a, b in zip(line, square[i])] for k, line in enumerate(square)]
    inverse = [line[3:] for line in square]
    right = [sum(row[i] * int(value) for row, value in zip(full, y)) for i in range(3)]
    beta = [sum(a * b for a, b in zip(line, right)) for line in inverse]
    variance = sum((int(value) - sum(a * b for a, b in zip(row, beta))) ** 2 for row, value in zip(full, y)) / 6
    result = calc.ordinary_least_squares(pd.DataFrame(x, columns=["a", "b"]), y)
    assert result["coefficients"]["Coefficient"].tolist() == pytest.approx([float(value) for value in beta])
    assert result["coefficients"]["Std Error"].tolist() == pytest.approx([math.sqrt(variance * inverse[i][i]) for i in range(3)])
    t_values = [float(value) / math.sqrt(variance * inverse[i][i]) for i, value in enumerate(beta)]
    assert result["coefficients"]["P-Value"].tolist() == pytest.approx([stats.t.cdf(-abs(t), 6) + stats.t.sf(abs(t), 6) for t in t_values])
    assert result["adjusted_r_squared"] == pytest.approx(1 - float(variance) / np.var(y, ddof=1))
    shared = np.corrcoef(x.T)[0, 1] ** 2
    assert result["vif"]["VIF"].tolist() == pytest.approx([1 / (1 - shared)] * 2)


def test_solver_diagnostics_keep_similar_names_apart():
    result = engines.run_solver_diagnostics({"A 1": {"low": 0, "up": 3}, "A_1": {"low": 0, "up": 3}}, {"A 1": 1, "A_1": 2},
                                                    [{"name": "r 1", "coefficients": {"A 1": 1, "A_1": 1}, "sense": ">=", "rhs": 4}, {"name": "r_1", "coefficients": {"A 1": 1}, "sense": "<=", "rhs": 2}])
    assert result["objective_value"] == pytest.approx(6), result


@pytest.mark.parametrize("method", ["LP", "MILP"])
def test_a_rule_with_equality_is_kept_exactly(method):  # x + y = 4 at 2 and 3 each: a rule read as "at most" would give 0.
    variables = pd.DataFrame({"Variable": ["x", "y"], "Objective Coef": [2, 3], "Lower": 0, "Upper": 3, "Integer": method == "MILP", "Binary": False})
    values, about = studio.solve_lp_or_milp(variables, pd.DataFrame({"Constraint": ["all"], "Sense": ["="], "RHS": [4], "x": [1], "y": [1]}), "min", method)
    assert values["Value"].tolist() == pytest.approx([3, 1]) and about["Objective"] == pytest.approx(9)


def test_a_yes_or_no_variable_stays_between_0_and_1():
    variables = pd.DataFrame({"Variable": ["x", "y"], "Objective Coef": [5, 1], "Lower": 0, "Upper": 9, "Integer": False, "Binary": [True, False]})
    values, _ = studio.solve_lp_or_milp(variables, pd.DataFrame({"Constraint": ["all"], "Sense": ["<="], "RHS": [4], "x": [1], "y": [1]}), "max", "MILP")
    assert values["Value"].tolist() == pytest.approx([1, 3])


@pytest.mark.parametrize("found", [("Optimal", False), ("Not Solved", True)])
def test_an_answer_that_is_not_proven_is_no_answer(monkeypatch, found):
    pulp = studio.pulp
    status, proven = found

    def stopped(problem, solver=None):  # What CBC reports when its time is up with a plan in hand.
        for variable in problem.variables():
            variable.varValue = 1.0
        problem.status, problem.sol_status = getattr(pulp, "LpStatus" + status.replace(" ", "")), pulp.LpSolutionOptimal if proven else pulp.LpSolutionIntegerFeasible
        return problem.status

    monkeypatch.setattr(pulp.LpProblem, "solve", stopped)
    variables = pd.DataFrame({"Variable": ["x"], "Objective Coef": [1], "Lower": 0, "Upper": 9, "Integer": True, "Binary": False})
    with pytest.raises(ValueError, match="No proven optimal answer"):
        studio.solve_lp_or_milp(variables, pd.DataFrame({"Constraint": ["a"], "Sense": [">="], "RHS": [1], "x": [1]}), "min", "MILP")


def test_names_that_do_not_fit_are_said():
    variables = pd.DataFrame({"Variable": [1, 2], "Objective Coef": [1, 1], "Lower": 0, "Upper": 9, "Integer": True, "Binary": False})
    rules = pd.DataFrame([["a", ">=", 3, 1, 1]], columns=["Constraint", "Sense", "RHS", 1, 2])
    assert studio.solve_lp_or_milp(variables, rules, "min", "MILP")[1]["Objective"] == pytest.approx(3)
    with pytest.raises(ValueError, match="No column of the constraint table"):
        studio.solve_lp_or_milp(variables, rules.rename(columns={1: "x", 2: "y"}), "min", "MILP")
    with pytest.raises(ValueError, match="listed twice"):
        studio.solve_lp_or_milp(variables.assign(Variable="x"), rules.rename(columns={1: "x"}), "min", "LP")


@pytest.mark.parametrize("method", ["LP", "MILP"])
def test_a_misspelt_variable_in_a_rule_is_refused(method):
    variables = pd.DataFrame({"Variable": ["Pump", "Valve", None, None], "Objective Coef": [1, 1, None, None], "Lower": [0, 0, None, None], "Upper": [5, 6, None, None], "Integer": False, "Binary": False})
    rules = pd.DataFrame([["Sum", "<=", 5, 1, 1, "agreed"]], columns=["Constraint", "Sense", "RHS", "Pump", "Vavle", "Comment"])
    with pytest.raises(ValueError, match="numbers under Vavle"):
        studio.solve_lp_or_milp(variables, rules, "max", method)
    _, about = studio.solve_lp_or_milp(variables, rules.rename(columns={"Vavle": "Valve"}), "max", method)
    assert about["Objective"] == pytest.approx(5) and about["Variables In No Constraint"] == ""
    _, about = studio.solve_lp_or_milp(variables, rules.drop(columns="Vavle"), "max", method)
    assert about["Objective"] == pytest.approx(11) and about["Variables In No Constraint"] == "Valve"
    with pytest.raises(ValueError, match="two columns named Pump"):
        studio.solve_lp_or_milp(variables, rules.rename(columns={"Vavle": "Pump "}), "max", method)


@pytest.mark.parametrize("cell, fits", [("1,5", False), ("-2", False), ("1.000,5", False), ("1 000", False), ("\u22121", False), ("5 %", False), (".5", False), ("1e3", False), ("01.02.2026", True), ("1.2.3", True), ("one", True), ("0", True), ("", True), ("2026-04-03", True)])
def test_a_coefficient_written_as_text_is_noticed(cell, fits):
    variables = pd.DataFrame({"Variable": ["Pump", "Valve"], "Linear Coef": [-1.0, -1.0], "Quadratic Coef": 0.0, "Lower": 0.0, "Upper": [5.0, 6.0]})
    rules = pd.DataFrame([["Sum", "<=", 5, 1, cell]], columns=["Constraint", "Sense", "RHS", "Pump", "Vavle"])
    if fits:
        assert studio.solve_nonlinear_quadratic(variables, rules)[1]["Variables In No Constraint"] == "Valve"
    else:
        with pytest.raises(ValueError, match="numbers under Vavle"):
            studio.solve_nonlinear_quadratic(variables, rules)


def test_a_variable_with_numbers_needs_a_name():
    linear = pd.DataFrame({"Variable": ["Pump", " "], "Objective Coef": [1, 50], "Lower": [0, 2], "Upper": [5, 9], "Integer": False, "Binary": False})
    square = pd.DataFrame({"Variable": ["Pump", None], "Linear Coef": [1, 50], "Quadratic Coef": [0, 0], "Lower": [0, 2], "Upper": [5, 9]})
    for solve, table in ((studio.solve_lp_or_milp, linear), (studio.solve_nonlinear_quadratic, square)):
        with pytest.raises(ValueError, match="numbers but no name"):
            solve(table, pd.DataFrame())
        twice = table.assign(Variable="Pump")
        with pytest.raises(ValueError, match="listed twice"):
            solve(twice, pd.DataFrame())


def test_pareto_score_by_hand():  # Shares of the range: cost 0, 1/4, 1 and time 1, 1/2, 0. Weights 3 and 1.
    table = pd.DataFrame({"Plan": ["a", "b", "c"], "Cost": [10, 20, 50], "Hours": [9, 7, 5]})
    scores = optimization.pareto_weight_sweep(table, ["Cost", "Hours"], weights=[3, 1]).set_index("Plan")["Composite Score"]
    assert scores.to_dict() == pytest.approx({"a": 1 / 4, "b": 3 / 4 * 1 / 4 + 1 / 4 * 1 / 2, "c": 3 / 4})


def test_risk_makes_the_uncertain_choice_dearer():  # A costs 0 or 8 (mean 4, spread 4), B always 5. With risk 1: 8 against 5.
    def plan(risk):
        return optimization.solve_stochastic_linear_program([[0, 5], [8, 5]], [1, 1], risk_aversion=risk, A_ub=[[-1, -1]], b_ub=[-2], bounds=[(0, 9)] * 2)

    assert plan(0)["variables"] == pytest.approx([2, 0]) and plan(0)["objective"] == pytest.approx(8)
    assert plan(1)["variables"] == pytest.approx([0, 2]) and plan(1)["objective"] == pytest.approx(10)


def test_solver_diagnostics_name_a_broken_rule():
    result = engines.run_solver_diagnostics({"A": {"low": 0, "up": 9}}, {"A": 1}, [{"name": "most", "coefficients": {"A": 1}, "sense": "<=", "rhs": 2}, {"name": "least", "coefficients": {"A": 1}, "sense": ">=", "rhs": 4}])
    table = result["constraint_diagnostics"]
    assert result["status"] == "INFEASIBLE" and "VIOLATED" in set(table["Status"])
    assert ((table["Violation"] > 1e-6) == (table["Status"] == "VIOLATED")).all()
