"""Quality, reliability, planning and research methods against a second calculation that takes another way.

Random made-up data. As in test_safety_methods_second_calculation.py this shows that the code does what it says, not that
a method suits a real case.
"""
from __future__ import annotations

import itertools
import math
from datetime import datetime, timedelta
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest
from scipy import integrate, stats

import industrial_platform as platform
import industrial_platform_excellence as excellence
import shoir_experiment_engine as experiment
import shoir_target_engines as engines


@pytest.mark.parametrize("seed", range(40))
def test_p_and_u_chart(seed):  # M-11, with fractions and the squared rule |rate - centre|^2 > 9 variance.
    rng = np.random.default_rng(seed)
    kind, count = "pu"[seed % 2], int(rng.integers(3, 25))
    sizes = rng.integers(5, 200, count).tolist()
    found = [min(int(rng.poisson(size * rng.choice([0.05, 0.05, 0.3]))), size) for size in sizes]
    if not 0 < sum(found) < sum(sizes):
        return
    centre = Fraction(sum(found), sum(sizes))
    table = excellence.proportion_chart(found, sizes, kind)
    for row, defects, size in zip(table.to_dict("records"), found, sizes):
        variance = centre / size if kind == "u" else centre * (1 - centre) / size
        assert row["OutOfControl"] == ((Fraction(defects, size) - centre) ** 2 > 9 * variance)
        assert row["UCL"] == pytest.approx(min(float(centre) + 3 * math.sqrt(variance), math.inf if kind == "u" else 1))
        assert row["LCL"] == pytest.approx(max(float(centre) - 3 * math.sqrt(variance), 0))


@pytest.mark.parametrize("seed", range(25))
def test_gage_study(seed):  # M-13: sums of squares as distances between fitted models, variances from the expected mean squares.
    rng = np.random.default_rng(seed)
    p, o, r = int(rng.integers(2, 9)), int(rng.integers(2, 5)), int(rng.integers(2, 5))
    noise, crossed, person = rng.uniform(0.1, 1), rng.choice([0, 1.0]), rng.choice([0, 0.8])
    base, bias, mixed = rng.normal(10, 3, p), rng.normal(0, person, o), rng.normal(0, crossed, (p, o))
    cells = list(itertools.product(range(p), range(o), range(r)))
    y = np.array([base[i] + bias[j] + mixed[i, j] + rng.normal(0, noise) for i, j, _ in cells])

    def left_over(*groups):
        columns = [np.ones(len(y))] + [np.array([float(key(cell) == level) for cell in cells]) for key in groups for level in {key(cell) for cell in cells}]
        design = np.column_stack(columns)
        return float(((y - design @ np.linalg.lstsq(design, y, rcond=None)[0]) ** 2).sum())

    part, operator, both = (lambda cell: cell[0]), (lambda cell: cell[1]), (lambda cell: cell[:2])
    ms_part = (left_over() - left_over(part)) / (p - 1)
    ms_operator = (left_over() - left_over(operator)) / (o - 1)
    ms_both = (left_over(part, operator) - left_over(both)) / ((p - 1) * (o - 1))
    ms_error = left_over(both) / (p * o * (r - 1))
    expected = np.linalg.solve([[1, 0, 0, 0], [1, r, 0, 0], [1, r, p * r, 0], [1, r, 0, o * r]], [ms_error, ms_both, ms_operator, ms_part]).clip(0)
    result = engines.analyze_crossed_gage_rr([{"part": f"p{i}", "operator": f"o{j}", "trial": f"t{k}", "measurement": value} for (i, j, k), value in zip(cells, y)], tolerance=20)
    gage = expected[0] + expected[1] + expected[2]
    assert result["repeatability_sd"] == pytest.approx(math.sqrt(expected[0]))
    assert result["reproducibility_sd"] == pytest.approx(math.sqrt(expected[1] + expected[2]), abs=1e-9)
    assert result["part_to_part_sd"] == pytest.approx(math.sqrt(expected[3]), abs=1e-9)
    assert result["gage_rr_percent_study_variation"] == pytest.approx(100 * math.sqrt(gage / (gage + expected[3])))
    assert result["percent_tolerance"] == pytest.approx(100 * 6 * math.sqrt(gage) / 20)
    assert result["number_of_distinct_categories"] == math.floor(1.41 * math.sqrt(expected[3] / gage))


@pytest.mark.parametrize("seed", range(25))
def test_weibull_life(seed):  # M-15: the likelihood equation for the shape, solved by halving an interval.
    rng = np.random.default_rng(seed)
    times = (rng.uniform(50, 5000) * rng.weibull(rng.uniform(0.6, 5), int(rng.integers(6, 60)))).tolist()
    logs, top = [math.log(time) for time in times], max(times)

    def slope(shape):
        weights = [(time / top) ** shape for time in times]
        return math.fsum(w * log for w, log in zip(weights, logs)) / math.fsum(weights) - 1 / shape - math.fsum(logs) / len(logs)

    low, high = 1e-3, 100.0
    for _ in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if slope(middle) < 0 else (low, middle)
    scale = top * (math.fsum((time / top) ** middle for time in times) / len(times)) ** (1 / middle)
    result = engines.analyze_weibull_reliability(times)
    assert result["shape_beta"] == pytest.approx(middle, rel=1e-3) and result["scale_eta"] == pytest.approx(scale, rel=1e-3)
    assert 1 - math.exp(-((result["B10_life"] / scale) ** middle)) == pytest.approx(0.1, rel=5e-3)
    mean = integrate.quad(lambda t: math.exp(-((t / scale) ** middle)), 0, scale * 700 ** (1 / middle), points=[scale], limit=500)[0]
    assert result["mean_time_to_failure"] == pytest.approx(mean, rel=5e-3)


@pytest.mark.parametrize("seed", range(30))
def test_line_balance_is_possible(seed):  # M-21
    rng = np.random.default_rng(seed)
    count, cycle = int(rng.integers(2, 15)), float(rng.integers(10, 30))
    tasks = [{"task_id": f"T{i}", "duration": float(rng.integers(1, 11)), "predecessors": [f"T{j}" for j in range(i) if rng.random() < 0.2]} for i in range(count)]
    result = engines.balance_production_line([tasks[i] for i in rng.permutation(count)], cycle)
    place = {row["Task"]: (row["Station"], row["Sequence in station"]) for row in result["task_assignment"].to_dict("records")}
    assert len(place) == count and all(place[before] < place[task["task_id"]] for task in tasks for before in task["predecessors"])
    loads = [sum(task["duration"] for task in tasks if place[task["task_id"]][0] == station + 1) for station in range(result["station_count"])]
    assert min(loads) > 0 and max(loads) <= cycle
    assert all(one + two > cycle for one, two in zip(loads, loads[1:]))  # Two neighbours never fit into one station.
    assert result["station_summary"].filter(like="Idle time").iloc[:, 0].tolist() == pytest.approx([cycle - load for load in loads])
    assert result["efficiency_pct"] == pytest.approx(100 * sum(loads) / (cycle * len(loads)))
    assert result["theoretical_minimum_stations"] == math.ceil(sum(loads) / cycle) <= len(loads)


@pytest.mark.parametrize("seed", range(25))
def test_material_requirements_through_all_levels(seed):  # M-27: total need = demand x (I - B)^-1.
    rng = np.random.default_rng(seed)
    count = int(rng.integers(3, 9))
    per = np.triu(rng.integers(0, 4, (count, count)) * (rng.random((count, count)) < 0.5), 1).astype(float)
    demand = rng.integers(0, 50, 2).astype(float)
    bom = pd.DataFrame([{"Parent": f"I{i}", "Component": f"I{j}", "QtyPer": per[i, j]} for i in range(count) for j in range(count) if per[i, j]], columns=["Parent", "Component", "QtyPer"])
    outside = np.zeros(count)
    outside[:2] = demand
    need = outside @ np.linalg.inv(np.eye(count) - per) - outside
    result = platform.mrp_explode(pd.DataFrame({"Product": ["I0", "I1"], "DemandQty": demand}), bom)
    total = result.groupby("Component")["Gross Requirement"].sum()
    assert [total.get(f"I{j}", 0.0) for j in range(count)] == pytest.approx(need.tolist())


@pytest.mark.parametrize("seed", range(40))
def test_one_level_requirements(seed):  # M-27: add one lot at a time until the need is covered.
    rng = np.random.default_rng(seed)
    parents, per, stock, coming, safety, lot, lead = (int(rng.integers(low, high)) for low, high in ((1, 90), (1, 6), (0, 200), (0, 80), (0, 50), (1, 40), (0, 5)))
    row = engines.plan_material_requirements([{"component": "bolt", "qty_per_parent": per}], parents, due_period=3, inventory={"Bolt": {
        "on_hand": stock, "scheduled_receipts": coming, "safety_stock": safety, "lot_size_multiple": lot, "lead_time_periods": lead}})["components"].iloc[0]
    order = 0
    while stock + coming + order - parents * per < safety:
        order += lot
    assert row["Planned order receipt"] == order and row["Planned order release period"] == 3 - lead and row["Release before current period"] == (lead > 3)


@pytest.mark.parametrize("seed", range(40))
def test_schedule_minute_by_minute(seed):  # M-28: move each order forward one minute at a time until its whole run is free.
    rng = np.random.default_rng(seed)
    start = datetime(2026, 1, 5, 6)
    count = int(rng.integers(2, 9))
    orders = pd.DataFrame({"Order": [f"O{i}" for i in range(count)], "Product": rng.choice(["A", "B"], count), "Qty": rng.integers(1, 20, count), "Priority": rng.integers(1, 4, count),
                           "DueDate": [start + timedelta(minutes=int(x)) for x in rng.permutation(900)[:count]], "ProcessingMin": rng.integers(5, 90, count), "SetupMin": rng.integers(0, 15, count),
                           "Machine": rng.choice(["M1", "M2"], count), "MaterialReady": [start + timedelta(minutes=int(x)) if x < 150 else pd.NaT for x in rng.integers(0, 300, count)]})
    stops = [(str(rng.choice(["M1", "M2"])), int(begin), int(begin + rng.integers(5, 80))) for begin in rng.integers(0, 400, 3)]
    hours, material = {"M1": float(rng.uniform(1, 5))}, {"A": int(rng.integers(10, 60))}
    plan, about = excellence.constrained_schedule(orders, pd.DataFrame([{"Machine": m, "Start": start + timedelta(minutes=a), "End": start + timedelta(minutes=b)} for m, a, b in stops]),
                                                  labor=hours, materials=material, start_time=start)
    free, left, stock, expected = {"M1": 0, "M2": 0}, hours["M1"] * 60, material["A"], {}
    for row in sorted(orders.to_dict("records"), key=lambda one: (-one["Priority"], one["DueDate"])):
        run = row["ProcessingMin"] + row["SetupMin"]
        if (row["Product"] == "A" and row["Qty"] > stock) or (row["Machine"] == "M1" and run > left + 1e-6):
            continue
        minute = free[row["Machine"]]
        if pd.notna(row["MaterialReady"]):
            minute = max(minute, int((row["MaterialReady"] - start).total_seconds() // 60))
        while any(machine == row["Machine"] and minute < b and minute + run > a for machine, a, b in stops):
            minute += 1
        expected[row["Order"]] = (minute, minute + run, max(0.0, minute + run - (row["DueDate"] - start).total_seconds() / 60))
        free[row["Machine"]] = minute + run
        left -= run if row["Machine"] == "M1" else 0
        stock -= row["Qty"] if row["Product"] == "A" else 0
    found = {row["Order"]: ((row["Start"] - start).total_seconds() / 60, (row["Finish"] - start).total_seconds() / 60, row["LateMin"]) for row in plan.to_dict("records")}
    assert found == expected and about["blocked_orders"] == count - len(expected)
    assert about["feasible"] == (len(expected) == count and all(late == 0 for _, _, late in expected.values()))
    assert about["on_time_rate"] == pytest.approx(100 * sum(late == 0 for _, _, late in expected.values()) / count)


def test_an_order_without_a_due_date_is_not_on_time():
    orders = pd.DataFrame({"Order": ["a", "b"], "Product": "A", "Qty": 1, "Priority": 1, "DueDate": [pd.Timestamp(2026, 1, 9), pd.NaT], "ProcessingMin": 10, "SetupMin": 0, "Machine": "M1"})
    _, about = excellence.constrained_schedule(orders, start_time=datetime(2026, 1, 5, 6))
    assert not about["feasible"]


@pytest.mark.parametrize(("arrival", "service"), [(1, 10), (5, 10), (8, 10), (9, 10), (0.3, 0.4), (47, 50)])
def test_single_queue(arrival, service):  # M-29: the balance of a queue of up to 2,000, solved state by state.
    share = np.cumprod(np.r_[1.0, np.full(2000, arrival / service)])
    share /= share.sum()
    inside, waiting = float(np.arange(2001) @ share), float(np.maximum(np.arange(2001) - 1, 0) @ share)
    result = engines.analyze_mm1_queue(arrival, service)
    assert [result[key] for key in ("mean_customers_in_system", "mean_customers_waiting", "mean_time_in_system", "mean_waiting_time_in_queue")] == \
        pytest.approx([inside, waiting, inside / arrival, waiting / arrival])


@pytest.mark.parametrize("arrival", [10, 10.5])
def test_a_queue_that_cannot_keep_up_gives_no_numbers(arrival):
    with pytest.raises(ValueError, match="unstable"):
        engines.analyze_mm1_queue(arrival, 10)


@pytest.mark.parametrize("seed", range(40))
def test_assignment(seed):  # M-34: every way to give tasks to different people.
    rng = np.random.default_rng(seed)
    tasks, people = int(rng.integers(1, 6)), int(rng.integers(1, 6))
    cost = rng.integers(0, 40, (tasks, people))
    result = engines.optimize_task_resource_assignment([f"T{i}" for i in range(tasks)], [f"P{i}" for i in range(people)], cost.tolist())
    if tasks <= people:
        best = min(sum(cost[i, j] for i, j in enumerate(chosen)) for chosen in itertools.permutations(range(people), tasks))
    else:
        best = min(sum(cost[i, j] for j, i in enumerate(chosen)) for chosen in itertools.permutations(range(tasks), people))
    pairs = result["assignments"]
    assert result["total_assignment_cost"] == best and len(pairs) == min(tasks, people)
    assert pairs["Task"].is_unique and pairs["Resource"].is_unique
    assert sum(cost[int(row["Task"][1:]), int(row["Resource"][1:])] for row in pairs.to_dict("records")) == best


@pytest.mark.parametrize("seed", range(20))
def test_two_level_factorial(seed):  # M-48: effects as differences between averages; the error from the repeated runs.
    rng = np.random.default_rng(seed)
    repeats = int(rng.integers(2, 5))
    design = pd.DataFrame([(a, b, float(3 + 2 * a - b + 0.7 * a * b + rng.normal())) for a, b in itertools.product([-1, 1], repeat=2) for _ in range(repeats)], columns=["A", "B", "y"])
    effects = experiment.factorial_effects(design.sample(frac=1, random_state=seed), "y", ["A", "B"], bootstrap=0)[0].set_index("Term")
    signs = {"A": design["A"], "B": design["B"], "A × B": design["A"] * design["B"]}
    pure = sum(float(((cell["y"] - cell["y"].mean()) ** 2).sum()) for _, cell in design.groupby(["A", "B"])) / (4 * (repeats - 1))
    for term, sign in signs.items():
        effect = design["y"][sign > 0].mean() - design["y"][sign < 0].mean()
        assert effects.loc[term, "Effect"] == pytest.approx(effect)
        t = effect / math.sqrt(pure * 4 / len(design))
        assert effects.loc[term, "p-value"] == pytest.approx(2 * stats.t.sf(abs(t), 4 * (repeats - 1)))


@pytest.mark.parametrize(("effect", "alpha", "power"), [(0.8, 0.05, 0.8), (0.5, 0.05, 0.9), (0.3, 0.01, 0.8), (1.5, 0.05, 0.95), (2.5, 0.1, 0.8)])
def test_sample_size(effect, alpha, power):  # M-49: the chance to pass the t limit, averaged over the measured spread.
    def reached(n):
        free, limit, shift = 2 * n - 2, stats.t.ppf(1 - alpha / 2, 2 * n - 2), effect * math.sqrt(n / 2)

        def given(square):
            edge = limit * math.sqrt(square / free)
            return (stats.norm.sf(edge - shift) + stats.norm.cdf(-edge - shift)) * stats.chi2.pdf(square, free)

        return integrate.quad(given, 0, stats.chi2.ppf(1 - 1e-13, free), limit=300)[0]

    result = engines.plan_two_sample_t_sample_size(effect, alpha, power)
    n = result["required_n_per_group"]
    assert reached(n) >= power > (reached(n - 1) if n > 2 else 0) and result["achieved_power"] == pytest.approx(reached(n), rel=1e-6)


@pytest.mark.parametrize(("good", "bad", "producer", "consumer"), [(0.01, 0.08, 0.05, 0.1), (0.02, 0.1, 0.05, 0.1), (0.005, 0.05, 0.01, 0.05), (0, 0.2, 0.05, 0.1), (0.1, 0.5, 0.1, 0.1)])
def test_acceptance_sampling(good, bad, producer, consumer):  # M-50: exact binomial sums, smallest sample first.
    def accepted(n, c, share):
        share = Fraction(str(share))
        return sum(math.comb(n, k) * share**k * (1 - share) ** (n - k) for k in range(c + 1))

    size, limit = next((n, c) for n in range(1, 200) for c in range(min(n, 9) + 1) if accepted(n, c, good) >= 1 - Fraction(str(producer)) and accepted(n, c, bad) <= Fraction(str(consumer)))
    result = engines.plan_acceptance_sampling(good, bad, producer, consumer)
    assert (result["sample_size"], result["acceptance_number"]) == (size, limit)
    assert result["reject_if_defectives_at_least"] == limit + 1
    assert result["actual_producer_risk_at_aql"] == pytest.approx(float(1 - accepted(size, limit, good)), abs=1e-12)
    assert result["probability_of_acceptance_at_ltpd"] == pytest.approx(float(accepted(size, limit, bad)))


def test_a_share_has_no_limit_above_one():  # Centre 9/12; three standard errors of 4 pieces are 0.65.
    assert excellence.proportion_chart([3, 3, 3], [4, 4, 4], "p")["UCL"].tolist() == [1, 1, 1]


def test_gage_study_says_which_variance_was_negative():
    """Two parts, two people, two trials. The cell averages cross, the operators agree."""
    cells = {("p1", "o1"): (1, 5), ("p1", "o2"): (2, 4), ("p2", "o1"): (11, 15), ("p2", "o2"): (12, 14)}
    result = engines.analyze_crossed_gage_rr([{"part": p, "operator": o, "trial": k, "measurement": value} for (p, o), pair in cells.items() for k, value in enumerate(pair)])
    # Repeats: 2 x (4^2 + 2^2) / 2 = 20 with 4 degrees, 5 each. Operators and the interaction: 0. Parts: 2 x 4 x 5^2 = 200.
    assert result["negative_component_truncations"] and any("truncated at zero" in text for text in result["warnings"])
    pooled = 20 / 5  # The interaction adds 0 with one degree.
    share = 100 * math.sqrt(pooled / (pooled + (200 - pooled) / 4))
    assert any(f"{share:.2f}%" in text for text in result["warnings"]), (share, result["warnings"])


def test_weibull_median_and_table():
    result = engines.analyze_weibull_reliability([5, 9, 12, 20, 31, 44])
    shape, scale = result["shape_beta"], result["scale_eta"]
    assert math.exp(-((result["B50_median_life"] / scale) ** shape)) == pytest.approx(0.5)
    for row in result["reliability_percentiles"].to_dict("records"):
        left = 100 * math.exp(-((row["Time at percentile"] / scale) ** shape))
        assert row["Reliability (%)"] == pytest.approx(left) and row["Failure probability (%)"] == pytest.approx(100 - left)


def test_requirements_say_what_was_missing():
    result = engines.plan_material_requirements([{"component": "bolt", "qty_per_parent": 2}], 5, due_period=3, inventory={"bolt": {}})
    assert "Not entered, so these values were assumed" in result["warning"] and "bolt" in result["warning"]
    demand = pd.DataFrame({"Product": ["A"], "DemandQty": [1]})
    with pytest.raises(ValueError, match="A > B > A"):
        platform.mrp_explode(demand, pd.DataFrame({"Parent": ["A", "B"], "Component": ["B", "A"], "QtyPer": [1, 1]}))
    plan = platform.mrp_explode(pd.DataFrame({"Product": ["A", "Z"], "DemandQty": [1, 1]}), pd.DataFrame({"Parent": ["A"], "Component": ["B"], "QtyPer": [1]}))
    assert "Z" in plan.attrs["warnings"][0] and "A" not in plan.attrs["warnings"][0].split(":")[1]


def test_schedule_adds_the_change_from_one_product_to_the_next():
    """From 06:00: O1 (product A) 10 minutes, change to B 7 minutes, O2 10 minutes until 06:27. Due at 06:05 and 06:20: 5 + 7 minutes late."""
    start = datetime(2026, 1, 5, 6)
    orders = pd.DataFrame({"Order": ["O1", "O2", "O3"], "Product": ["A", "B", "C"], "Qty": [1, 1, 9], "Priority": [3, 2, 1], "Machine": "M1", "ProcessingMin": 10, "SetupMin": 0,
                           "DueDate": [start + timedelta(minutes=x) for x in (5, 20, 90)]})
    plan, about = excellence.constrained_schedule(orders, setup_matrix={("A", "B"): 7}, materials={"C": 1}, start_time=start)
    assert plan.set_index("Order")["LateMin"].to_dict() == {"O1": 5, "O2": 7} and about["total_late_min"] == 12
    assert [row["Order"] for row in about["blocked"]] == ["O3"]


def test_shares_and_leftovers_are_told():
    assert engines.analyze_mm1_queue(3, 12)["utilization_pct"] == 25
    result = engines.optimize_task_resource_assignment(["T1", "T2"], ["P1"], [[5], [1]])
    assert result["unassigned_tasks"] == ["T1"] and result["assignments"]["Task"].tolist() == ["T2"]


def test_factorial_effect_against_the_spread_within_the_levels():
    """Low: 1 and 3, high: 5 and 9, twice. Effect 5, squares within the levels 4 and 16, with 6 degrees."""
    design = pd.DataFrame({"A": [0, 0, 1, 1] * 2, "y": [1, 3, 5, 9] * 2})
    row = experiment.factorial_effects(design, "y", ["A"], bootstrap=0)[0].set_index("Term").loc["A"]
    assert row["Effect"] == pytest.approx(5) and [float(value) for value in row.filter(like="ohen")] == pytest.approx([5 / math.sqrt(20 / 6)])
