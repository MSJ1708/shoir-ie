"""Reference checks for the platform, workbook, experiment, forecast and optimisation calculations.

Expected values are worked by hand in the comments, taken from a published formula, or
computed with a method the code under test does not use.
"""
from __future__ import annotations

import math
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings, strategies as st
from scipy import stats
from streamlit.testing.v1 import AppTest

import industrial_platform as platform
import industrial_platform_excellence as excellence
import shoir_engine_studio as studio
import shoir_experiment_engine as experiment
import shoir_forecasting as forecasting
import shoir_optimization as optimization
from shoir_industrial_workbook import SafeFormulaEngine
from shoir_target_engines import calculate_oee as single_run_oee

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2026, 1, 5)


# --------------------------------------------------------------------------- OEE

def oee_rows(*rows):
    return pd.DataFrame(rows, columns=["PlannedMin", "DowntimeMin", "IdealCycleSec", "TotalCount", "GoodCount"])


def test_oee_over_two_products_uses_each_products_own_cycle_time():
    # Product A: 100 min planned, no stops, 60 s ideal, 90 made, 90 good  -> 90 ideal min, 90 good
    # Product B: 100 min planned, 20 min down, 6 s ideal, 600 made, 540 good -> 60 ideal min, 54 good
    # Availability 180/200 = 90%. Performance (90+60)/180 = 83.33%. Quality 144/150 = 96%.
    # OEE = 144 good ideal minutes / 200 planned minutes = 72%.
    result = platform.oee_from_events(oee_rows([100, 0, 60, 90, 90], [100, 20, 6, 600, 540]))
    assert result["Availability %"] == pytest.approx(90)
    assert result["Performance %"] == pytest.approx(83.3333, abs=1e-3)
    assert result["Quality %"] == pytest.approx(96)
    assert result["OEE %"] == pytest.approx(72)
    assert result["Good units %"] == pytest.approx(630 / 690 * 100)


def test_oee_shows_performance_above_100_percent_with_a_warning():
    # 120 units at an ideal 60 s in 100 min of run time = 120%: the ideal cycle time is wrong.
    result = platform.oee_from_events(oee_rows([100, 0, 60, 120, 120]))
    assert result["Performance %"] == pytest.approx(120)
    assert "above 100%" in result["Warning"]


@pytest.mark.parametrize("row, message", [
    ([480, None, 30, 800, 760], "Row 2 has an empty"),
    ([480, 500, 30, 800, 760], "Row 2 has more downtime"),
    ([480, 45, 30, 800, 801], "Row 2 has more good units"),
    ([0, 0, 30, 800, 760], "Row 2 needs planned time"),
    ([480, 480, 30, 10, 10], "Row 2 has output but no run time"),
])
def test_oee_refuses_a_bad_row_and_names_it(row, message):
    with pytest.raises(ValueError, match=message):
        platform.oee_from_events(oee_rows([480, 45, 30, 800, 760], row))


def test_oee_refuses_impossible_percentages():
    with pytest.raises(ValueError, match="0 to 100%"):
        platform.calculate_oee(120, 95, 98)


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.integers(100, 1000), st.integers(0, 90), st.integers(1, 60), st.integers(1, 900), st.floats(0, 1)), min_size=1, max_size=5))
def test_oee_equals_good_ideal_minutes_over_planned_minutes(runs):
    rows = [[planned, down, cycle, total, math.floor(total * share)] for planned, down, cycle, total, share in runs]
    result = platform.oee_from_events(oee_rows(*rows))
    expected = 100 * sum(r[2] * r[4] for r in rows) / 60 / sum(r[0] for r in rows)
    assert result["OEE %"] == pytest.approx(expected, abs=1e-9)
    if len(rows) == 1:
        planned, down, cycle, total, good = rows[0]
        assert result["OEE %"] == pytest.approx(single_run_oee(planned, down, cycle / 60, total, good, time_unit="minutes")["oee_pct"])


# --------------------------------------------------------------------------- SPC and capability

FIVE = [10.0, 10.2, 9.8, 10.1, 9.9]
# Moving ranges 0.2, 0.4, 0.3, 0.2 -> mean 0.275 -> within sigma 0.275/1.128 = 0.2437943.
# Overall: squared deviations 0+.04+.04+.01+.01 = 0.1, /4 = 0.025 -> sigma 0.1581139.
SHIFTED = [9.9, 10.1, 9.9, 10.1, 10.9, 11.1, 10.9, 11.1]
# Moving ranges six of 0.2 and one of 0.8 -> 2.0/7 = 0.2857143 -> within sigma 0.2532928.
# Overall: mean 10.5, squared deviations 4(.36)+4(.16) = 2.08, /7 = 0.2971429 -> sigma 0.5451081.


def test_individuals_limits_come_from_the_moving_range():
    limits = platform.spc_limits(FIVE)
    assert limits["sigma"] == pytest.approx(0.2437943, abs=1e-6)
    assert (limits["lcl"], limits["ucl"]) == pytest.approx((9.268617, 10.731383), abs=1e-5)
    assert limits["overall_std"] == pytest.approx(0.1581139, abs=1e-6)
    assert limits["mr_ucl"] == pytest.approx(3.267 * 0.275)
    for name in ("I-MR", "Individuals"):
        chart = excellence.control_chart(FIVE, name)
        assert chart["UCL"].iloc[0] == pytest.approx(10.731383, abs=1e-5)
        assert chart["Z"].iloc[1] == pytest.approx(0.2 / 0.2437943, abs=1e-5)


def test_capability_separates_short_term_from_overall():
    # Limits 8 and 12: Cp = 4/(6 x 0.2532928) = 2.6320, Cpk = 1.5/(3 x 0.2532928) = 1.9740.
    #                  Pp = 4/(6 x 0.5451081) = 1.2230, Ppk = 1.5/(3 x 0.5451081) = 0.9172.
    simple = platform.capability(SHIFTED, 8, 12)
    full = excellence.capability_extended(SHIFTED, 8, 12)
    for result in (simple, full):
        assert result["Cp"] == pytest.approx(2.6320, abs=1e-4)
        assert result["Cpk"] == pytest.approx(1.9740, abs=1e-4)
        assert result["Pp"] == pytest.approx(1.2230, abs=1e-4)
        assert result["Ppk"] == pytest.approx(0.9172, abs=1e-4)
    # In pairs, every pair has variance 0.02, so within sigma = 0.1414214 and Cp = 4/(6 x 0.1414214) = 4.7140.
    assert excellence.capability_extended(SHIFTED, 8, 12, subgroup_size=2)["Cp"] == pytest.approx(4.7140, abs=1e-4)


def test_z_bench_counts_both_tails():
    # Mean 10, sigma sqrt(4/3); limits two sigma away on each side. Normal table: 2 x 0.02275 = 0.0455 outside,
    # and the one-sided z for 0.0455 is 1.690. Three times Ppk would give 2.
    sigma = math.sqrt(4 / 3)
    result = excellence.capability_extended([9, 11, 9, 11], 10 - 2 * sigma, 10 + 2 * sigma)
    assert result["Zbench"] == pytest.approx(1.690, abs=1e-3)


@pytest.mark.parametrize("values", [[10, 10, 10, 10], [10, 11], [10, "bad", 11, 12]])
def test_spc_and_capability_refuse_unusable_readings(values):
    for call in (lambda: platform.spc_limits(values), lambda: platform.capability(values, 9, 12), lambda: excellence.capability_extended(values, 9, 12)):
        with pytest.raises(ValueError):
            call()


def test_p_and_u_charts_use_the_entered_sample_size_and_refuse_bad_counts():
    # 50 defective in 8 x 50 units: p-bar 0.125, UCL = 0.125 + 3 sqrt(0.125 x 0.875/50) = 0.26531.
    counts = [5, 7, 4, 9, 6, 5, 8, 6]
    assert excellence.proportion_chart(counts, [50] * 8, "p")["UCL"].iloc[0] == pytest.approx(0.26531, abs=1e-5)
    # u chart, same counts: UCL = 0.125 + 3 sqrt(0.125/50) = 0.275.
    assert excellence.proportion_chart(counts, [50] * 8, "u")["UCL"].iloc[0] == pytest.approx(0.275)
    for bad_counts, sizes, kind in [([5, None], [50, 50], "p"), ([5, 7], [50, 0], "u"), ([5, 7], [50], "p"), ([5, 51], [50, 50], "p"), ([5, 2.5], [50, 50], "u")]:
        with pytest.raises(ValueError):
            excellence.proportion_chart(bad_counts, sizes, kind)


# --------------------------------------------------------------------------- Weibull

TIMES, RUNNING = [10, 20, 30, 40, 50, 65, 80], [False] * 4 + [True] * 3


def weibull_log_likelihood(beta, eta, times, running):
    return sum(-((t / eta) ** beta) + (0 if alive else math.log(beta / eta) + (beta - 1) * math.log(t / eta)) for t, alive in zip(times, running))


def test_weibull_uses_units_that_are_still_running():
    result = excellence.reliability_summary(TIMES, RUNNING)
    # SciPy's own censored fit, a general optimiser, is the independent reference.
    data = stats.CensoredData(uncensored=TIMES[:4], right=TIMES[4:])
    beta, _, eta = stats.weibull_min.fit(data, floc=0)
    assert (result["Beta"], result["Eta"]) == pytest.approx((beta, eta), rel=1e-4)
    assert (result["Beta"], result["Eta"]) == pytest.approx((1.183, 69.53), abs=1e-2)
    # B10 is the time by which 10% fail: 1 - exp(-(t/eta)^beta) = 0.1.
    assert 1 - math.exp(-((result["B10"] / result["Eta"]) ** result["Beta"])) == pytest.approx(0.1)
    best = weibull_log_likelihood(result["Beta"], result["Eta"], TIMES, RUNNING)
    for b, e in [(1.02, 1), (0.98, 1), (1, 1.02), (1, 0.98)]:
        assert weibull_log_likelihood(result["Beta"] * b, result["Eta"] * e, TIMES, RUNNING) < best
    assert platform.weibull_analysis(TIMES, RUNNING)["Scale (Eta)"] == pytest.approx(result["Eta"])


@settings(max_examples=40, deadline=None)
@given(st.lists(st.tuples(st.integers(1, 5000), st.booleans()), min_size=6, max_size=25), st.floats(0.01, 100))
def test_weibull_fit_does_not_depend_on_the_time_unit(units, factor):
    times, running = [t for t, _ in units], [alive for _, alive in units]
    failed = [t for t, alive in units if not alive]
    if len(failed) < 3 or len(set(failed)) < 2:
        with pytest.raises(ValueError):
            excellence.reliability_summary(times, running)
        return
    hours, scaled = excellence.reliability_summary(times, running), excellence.reliability_summary([t * factor for t in times], running)
    assert scaled["Beta"] == pytest.approx(hours["Beta"], rel=1e-6)
    assert scaled["Eta"] == pytest.approx(hours["Eta"] * factor, rel=1e-6)


@pytest.mark.parametrize("times, running", [
    ([10, 20, 30, 40], [False, False, True, True]),
    ([10, 20, 30], [False, False]),
    ([10, 20, None, 40], [False] * 4),
    ([10, 20, 0, 40], [False] * 4),
])
def test_weibull_refuses_too_few_failures_and_bad_times(times, running):
    with pytest.raises(ValueError):
        excellence.reliability_summary(times, running)


# --------------------------------------------------------------------------- Queue

def test_queue_refuses_arrivals_at_or_above_capacity():
    for arrivals in (40, 50):
        with pytest.raises(ValueError, match="never settles"):
            platform.queue_simulation(arrivals, 20, servers=2)


def test_queue_arrivals_and_waits_match_theory():
    # Poisson arrivals: 4 per hour for one hour has mean 4 and variance 4. They were cut off at 5.
    arrivals = platform.queue_simulation(4, 20, 1, duration_min=60, replications=3000)["Arrivals"]
    assert arrivals.mean() == pytest.approx(4, abs=0.15)
    assert arrivals.var() == pytest.approx(4, abs=0.4)
    # M/M/1 with 10 arriving and 20 served per hour: Wq = 10/(20 x (20-10)) h = 3 min.
    long_run = platform.queue_simulation(10, 20, 1, duration_min=60_000, replications=6)
    assert long_run["Mean Wait Min"].mean() == pytest.approx(3, rel=0.08)
    # No arrivals means no waiting time to report, not a waiting time of zero.
    quiet = platform.queue_simulation(0.001, 20, 1, duration_min=1, replications=1)
    assert quiet["Arrivals"].iloc[0] == 0 and math.isnan(quiet["Mean Wait Min"].iloc[0])


# --------------------------------------------------------------------------- Pareto

def test_a_row_with_a_missing_objective_neither_joins_nor_shrinks_the_frontier():
    # A (100, 80) and C (90, 90) trade off. B has no cost, so nothing can be said about it.
    data = pd.DataFrame({"Option": ["A", "B", "C"], "Cost": [100, None, 90], "Carbon": [80, 70, 90]})
    fronts = [
        platform.pareto_frontier(data, ["Cost", "Carbon"]),
        excellence.pareto_frontier_v2(data, ["Cost", "Carbon"], [True, True]),
        studio.pareto_candidates(data, {"Cost": True, "Carbon": True}),
    ]
    assert [front["Option"].tolist() for front in fronts] == [["A", "C"]] * 3
    assert [front.attrs["incomplete_rows"] for front in fronts] == [1] * 3
    sweep = optimization.pareto_weight_sweep(data, ["Cost", "Carbon"]).set_index("Option")
    assert sweep["Pareto Candidate"].to_dict() == {"A": True, "B": False, "C": True}


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(*[st.one_of(st.none(), st.integers(0, 4))] * 3), min_size=1, max_size=9))
def test_the_frontier_is_exactly_the_complete_undominated_rows(rows):
    data = pd.DataFrame(rows, columns=["Cost", "Carbon", "Service"], dtype=float)
    costs = [(a, b, -c) if None not in (a, b, c) else None for a, b, c in rows]
    expected = [i for i, mine in enumerate(costs) if mine and not any(
        other and all(o <= m for o, m in zip(other, mine)) and other != mine for other in costs)]
    front = platform.pareto_frontier(data.assign(Row=range(len(rows))), ["Cost", "Carbon", "Service"], [True, True, False])
    assert front["Row"].tolist() == expected


# --------------------------------------------------------------------------- Line balance

SERIAL = pd.DataFrame({"Element": ["A", "B", "C", "D"], "TimeMin": [3, 4, 2, 1], "Predecessors": ["", "A", "B", "C"]})


def test_line_balance_respects_precedence():
    # Takt 5, in order: A alone (3+4 > 5), B alone (4+2 > 5), then C+D. Three stations: 10/15 = 66.67%, 5 min idle.
    # Ignoring the order would pack B+D and A+C into two stations at 100%, which cannot be built.
    table, metrics = platform.line_balance(SERIAL, 5)
    assert table["Elements"].tolist() == ["A", "B", "C, D"]
    assert metrics["Stations"] == 3 and metrics["Idle Min"] == pytest.approx(5)
    assert metrics["Balance Efficiency %"] == pytest.approx(66.6667, abs=1e-3)
    assert metrics["Theoretical minimum stations"] == 2
    free = platform.line_balance(SERIAL.drop(columns="Predecessors"), 5)[1]
    assert free["Stations"] == 2 and "order was not entered" in free["Method"]


def test_line_balance_gives_no_efficiency_when_an_element_is_longer_than_takt():
    table, metrics = platform.line_balance(SERIAL, 3.5)
    assert table.empty and metrics["Status"] == "NOT FEASIBLE"
    assert metrics["Stations"] is None and metrics["Balance Efficiency %"] is None
    with pytest.raises(ValueError, match="above zero for: B"):
        platform.line_balance(SERIAL.assign(TimeMin=[3, None, 2, 1]), 5)


# --------------------------------------------------------------------------- Scheduling

def orders(**changes):
    base = {"Order": ["A", "B", "C"], "Product": ["P"] * 3, "Qty": [1, 1, 1], "DueDate": ["2026-01-05 23:00"] * 3,
            "ProcessingMin": [300, 240, 180], "Machine": ["M1"] * 3, "Priority": [3, 2, 1]}
    return pd.DataFrame({**base, **changes})


def test_schedule_uses_quantity_when_a_time_per_unit_is_given():
    # 100 units x 0.5 min + 10 min setup = 60 min.
    one = pd.DataFrame({"Order": ["A"], "Product": ["P"], "Qty": [100], "DueDate": ["2026-01-05 00:30"], "ProcessingMin": [None], "MinutesPerUnit": [0.5], "SetupMin": [10]})
    row = platform.finite_schedule(one, start_time=START).iloc[0]
    assert (row["Finish"] - row["Start"]).total_seconds() == 3600 and row["LateMin"] == 30
    assert excellence.constrained_schedule(one.assign(Machine="M1"), start_time=START)[0].iloc[0]["LateMin"] == 30


def test_schedules_do_not_treat_missing_data_as_zero_or_on_time():
    for build in (platform.finite_schedule, excellence.constrained_schedule):
        with pytest.raises(ValueError, match="processing time above zero for: B"):
            build(orders(ProcessingMin=[300, None, 180]), start_time=START)
        with pytest.raises(ValueError, match="quantity above zero for: C"):
            build(orders(Qty=[1, 1, None]), start_time=START)
    undated = orders(DueDate=["2026-01-05 23:00", None, "2026-01-05 23:00"])
    schedule = platform.finite_schedule(undated, start_time=START).set_index("Order")
    assert schedule["LateMin"].isna().to_dict() == {"A": False, "C": False, "B": True}
    assert excellence.constrained_schedule(undated, start_time=START)[1]["feasible"] is False
    with pytest.raises(ValueError, match="no machine capacity limits"):
        platform.finite_schedule(orders(), {"M1": 8})


def test_constrained_schedule_uses_up_labor_hours():
    # 8 h of labor on M1. A takes 5 h (3 left), B needs 4 h and is blocked, C takes 3 h (0 left).
    schedule, result = excellence.constrained_schedule(orders(), labor={"M1": 8}, start_time=START)
    assert schedule["Order"].tolist() == ["A", "C"]
    assert result["blocked"] == [{"Order": "B", "Reason": "Labor shortfall on M1: need 4.00 h, 3.00 h left"}]
    assert result["labor_hours_left"]["M1"] == pytest.approx(0)
    assert result["feasible"] is False and result["on_time_rate"] == pytest.approx(200 / 3)


def test_a_schedule_with_late_orders_is_not_feasible():
    # Three 10 h orders on one machine, all due at 08:00: they finish 2, 12 and 22 h late = 2,160 min.
    late = orders(ProcessingMin=[600] * 3, DueDate=["2026-01-05 08:00"] * 3)
    _, result = excellence.constrained_schedule(late, labor={"M1": 30}, start_time=START)
    assert result["total_late_min"] == 2160
    assert result["feasible"] is False and result["capacity_feasible"] is True and result["due_dates_met"] is False
    assert excellence.constrained_schedule(orders(), labor={"M1": 12}, start_time=START)[1]["feasible"] is True
    # With no labor at all the table is empty but keeps its columns for the chart.
    nothing, _ = excellence.constrained_schedule(late, labor={"M1": 1}, start_time=START)
    assert nothing.empty and {"Start", "Finish", "Machine", "LateMin"} <= set(nothing.columns)


# --------------------------------------------------------------------------- Maintenance

LIMITS = pd.DataFrame({"AssetClass": ["Pump"], "Temperature Alert": [70], "Temperature Action": [100], "Vibration Alert": [3], "Vibration Action": [8], "Service Hours": [4000]})


def fleet(**changes):
    return pd.DataFrame({"Asset": ["P1"], "AssetClass": ["Pump"], "Temperature": [60], "Vibration": [2], "RuntimeHours": [1000], **changes})


def condition(readings, limits=LIMITS):
    return platform.predictive_maintenance_score(readings, limits).iloc[0]


def test_maintenance_score_is_measured_against_the_entered_limits():
    # 60/100 = 60%, 2/8 = 25%, 1000/4000 = 25% -> the closest to its limit is temperature, 60%.
    below = condition(fleet())
    assert below["Condition"] == "Below entered limits" and below["Risk Score"] == pytest.approx(60)
    assert condition(fleet(Vibration=[3]))["Condition"] == "Alert limit reached"
    failing = condition(fleet(Vibration=[8]))
    assert failing["Condition"] == "Action limit reached" and failing["Risk Score"] == pytest.approx(100)
    # A whole fleet over its limits is all flagged; ranking against the fleet median called half of it normal.
    worn = pd.concat([fleet(Asset=[f"P{i}"], Vibration=[9 + i]) for i in range(5)])
    assert set(platform.predictive_maintenance_score(worn, LIMITS)["Condition"]) == {"Action limit reached"}


def test_maintenance_gives_no_score_without_a_reading_or_a_limit():
    missing = condition(fleet(Vibration=[None]))
    assert missing["Condition"] == "Insufficient data" and math.isnan(missing["Risk Score"])
    unlimited = condition(fleet(AssetClass=["Fan"]))
    assert unlimited["Condition"] == "No limits entered" and math.isnan(unlimited["Risk Score"])
    assert condition(fleet(), None)["Condition"] == "No limits entered"
    # A missing sensor must not hide another one that is over its action limit.
    assert condition(fleet(Temperature=[None], Vibration=[9]))["Condition"] == "Action limit reached"
    with pytest.raises(ValueError, match="above its action limit"):
        condition(fleet(), LIMITS.assign(**{"Vibration Alert": 9}))


# --------------------------------------------------------------------------- Factorial experiments

def test_factorial_analysis_needs_more_runs_than_terms():
    rng = np.random.default_rng(0)
    three = pd.DataFrame([(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)], columns=["__code__A", "__code__B", "__code__C"])
    # Six runs of pure noise and seven terms: this used to report R2 = 1 and p-values near 1e-15.
    with pytest.raises(ValueError, match="7 terms but only 6 runs"):
        studio.analyze_factorial(three.assign(Response=rng.normal(size=8)).head(6), "Response", list("ABC"))
    # Eight runs and eight terms with the three-way interaction: effects can be worked out, their uncertainty cannot.
    # A: mean of the last four minus mean of the first four = 15 - 11 = 4. B: 14 - 12 = 2. Everything else is 0.
    full = three.assign(Response=[10, 10, 12, 12, 14, 14, 16, 16])
    effects, _, summary = studio.analyze_factorial(full, "Response", list("ABC"), max_interaction_order=3)
    assert effects["Effect (2×coef)"].tolist()[1:] == pytest.approx([4, 2, 0, 0, 0, 0, 0])
    assert effects[["Std Error", "p_value", "CI Lower", "CI Upper"]].isna().all().all()
    assert summary["R2"] is None and "no p-values" in summary["Inference"]


def test_factorial_p_value_matches_a_t_test_when_there_are_spare_runs():
    # One factor with four runs a side is an ordinary two-sample t-test with 6 degrees of freedom.
    low, high = [10, 11, 9, 12], [13, 15, 14, 13]
    data = pd.DataFrame({"__code__A": [-1] * 4 + [1] * 4, "Response": low + high})
    effects, _, summary = studio.analyze_factorial(data, "Response", ["A"])
    assert summary["Residual DF"] == 6
    assert effects["p_value"].iloc[1] == pytest.approx(stats.ttest_ind(high, low).pvalue)
    assert math.isnan(effects["Effect (2×coef)"].iloc[0])  # The intercept is a mean, not an effect.


def test_factor_effect_is_high_minus_low_whatever_the_row_order():
    # Yield 60, 72 at 180 degrees and 54, 68 at 220: the effect of heat is 61 - 66 = -5.
    # Pressure Low averages 57 and High 70: +13.
    data = pd.DataFrame({"Temp": [180, 180, 220, 220], "Pressure": ["Low", "High", "Low", "High"], "Yield": [60, 72, 54, 68]})
    for ordered in (data, data.iloc[::-1]):
        effects, _ = experiment.factorial_effects(ordered, "Yield", ["Temp", "Pressure"])
        table = effects.set_index("Term")
        assert table.loc["Temp", "Effect"] == pytest.approx(-5)
        assert table.loc["Pressure", "Effect"] == pytest.approx(13)
        assert (table.loc["Temp", "Low level"], table.loc["Temp", "High level"]) == ("180", "220")


def test_factor_effects_are_refused_when_the_runs_cannot_separate_them():
    # Temp and Pressure always change together, so their effects cannot be told apart.
    tied = pd.DataFrame({"Temp": [1, 2, 1, 2, 1, 2], "Pressure": [5, 9, 5, 9, 5, 9], "Yield": [1, 3, 2, 4, 1, 5]})
    with pytest.raises(ValueError, match="cannot separate"):
        experiment.factorial_effects(tied, "Yield", ["Temp", "Pressure"])


# --------------------------------------------------------------------------- Optimisation

def test_a_non_convex_problem_is_not_called_optimal():
    # Minimise x+y-(x²+y²)/2 with x+y <= 10. At (10,0): 10-50 = -40. At (0,0): 0. The old answer was (0,0), "Optimal".
    result = optimization.solve_quadratic_program([1, 1], [[-1, 0], [0, -1]], A_ub=[[1, 1]], b_ub=[10])
    assert result["objective"] == pytest.approx(-40, abs=1e-4)
    assert "not proven" in result["status"] and result["proven_optimal"] is False
    variables = pd.DataFrame({"Variable": ["x", "y"], "Linear Coef": [1, 1], "Quadratic Coef": [-1, -1], "Lower": [0, 0], "Upper": [10, 10]})
    limit = pd.DataFrame({"Constraint": ["Total"], "Sense": ["<="], "RHS": [10], "x": [1], "y": [1]})
    _, summary = studio.solve_nonlinear_quadratic(variables, limit, "min")
    assert summary["Objective"] == pytest.approx(-40, abs=1e-4) and summary["Proven optimal"] is False


def test_a_convex_problem_is_proven_optimal():
    # Closest point to (3, 4) with x+y <= 5 is (2, 3). f = x²+y²-6x-8y = 4+9-12-24 = -23.
    result = optimization.solve_quadratic_program([-6, -8], [[2, 0], [0, 2]], A_ub=[[1, 1]], b_ub=[5])
    assert result["variables"] == pytest.approx([2, 3], abs=1e-4)
    assert result["objective"] == pytest.approx(-23, abs=1e-5)
    assert result["status"] == "Optimal" and result["proven_optimal"] is True


def test_infeasible_unbounded_and_open_ended_problems_are_refused():
    impossible = optimization.solve_quadratic_program([1], [[1]], A_ub=[[1], [-1]], b_ub=[1, -3])
    assert impossible["status"] == "Infeasible" and not impossible["success"] and np.isnan(impossible["objective"])
    endless = optimization.solve_quadratic_program([-1], [[0]])
    assert endless["status"] == "Unbounded" and not endless["success"]
    with pytest.raises(ValueError, match="not convex"):
        optimization.solve_quadratic_program([1], [[-1]])


@settings(max_examples=40, deadline=None)
@given(st.lists(st.tuples(st.floats(-50, 50), st.floats(0.1, 20), st.floats(0, 5), st.floats(0.1, 10)), min_size=1, max_size=5))
def test_separable_quadratic_matches_its_closed_form(terms):
    # Each variable minimises c x + q x²/2 between its bounds: x = -c/q, moved to the nearer bound if outside.
    c, q, low, width = map(np.array, zip(*terms))
    result = optimization.solve_quadratic_program(c, np.diag(q), bounds=list(zip(low, low + width)))
    best = np.clip(-c / q, low, low + width)
    assert result["proven_optimal"]
    assert result["objective"] == pytest.approx(float(c @ best + 0.5 * q @ best**2), abs=1e-3)


# --------------------------------------------------------------------------- Forecast band

def series(values, freq="MS"):
    return pd.DataFrame({"Date": pd.date_range("2022-01-01", periods=len(values), freq=freq), "Output": values})


def band_of(result):
    rows = result.dropna(subset=["Forecast"])  # The table also lists the history.
    return rows["Forecast"].to_numpy(), rows["Lower 95%"].to_numpy(), rows["Upper 95%"].to_numpy()


def test_forecast_band_widens_and_is_never_narrower_than_the_regression_formula():
    y = np.array([102, 99, 107, 104, 111, 108, 115, 113, 117, 122], dtype=float)
    result, _ = forecasting.engineering_forecast(series(y, "D"), "Date", "Output", horizon=6)
    forecast, low, high = band_of(result)
    # Textbook straight-line fit and 95% prediction interval, over all ten records.
    x, future = np.arange(10.0), np.arange(10.0, 16.0)
    slope, intercept = np.polyfit(x, y, 1)
    s = math.sqrt(((y - intercept - slope * x) ** 2).sum() / 8)
    textbook = 2.3060 * s * np.sqrt(1 + 1 / 10 + (future - 4.5) ** 2 / 82.5)
    assert forecast == pytest.approx(intercept + slope * future)
    assert ((high - low) / 2 >= textbook - 1e-3).all()
    assert (np.diff(high - low) >= -1e-9).all() and high[-1] - low[-1] > high[0] - low[0]
    studio_table, _ = studio.forecast_series(series(y, "D"), "Date", "Output", horizon=6)
    _, low, high = band_of(studio_table)
    assert high[-1] - low[-1] > high[0] - low[0]


def test_forecast_band_holds_the_share_it_claims():
    """Coverage over 60 simulated three-year series. The old band held 85% of steady trends and 43% of random walks."""
    rng, held = np.random.default_rng(11), {"trend": [], "walk": []}
    for _ in range(60):
        noise = rng.normal(0, 5, 48)
        for name, y in {"trend": 1000 + 2 * np.arange(48) + noise, "walk": 1000 + np.cumsum(noise)}.items():
            _, low, high = band_of(forecasting.engineering_forecast(series(y).head(36), "Date", "Output", horizon=12)[0])
            held[name].append(((y[36:] >= low) & (y[36:] <= high)).mean())
    assert np.mean(held["trend"]) >= 0.92
    assert np.mean(held["walk"]) >= 0.75


def test_forecast_reports_measured_coverage_and_refuses_too_little_data():
    y = 100 + 2 * np.arange(30) + np.random.default_rng(1).normal(0, 3, 30)
    # Independent count: forecast the last six records from the first 24, then see how many fall inside the band.
    _, low, high = band_of(forecasting.engineering_forecast(series(y).head(24), "Date", "Output", horizon=6)[0])
    inside = int(((y[24:] >= low) & (y[24:] <= high)).sum())
    for metrics in (forecasting.engineering_forecast(series(y), "Date", "Output")[1], studio.forecast_series(series(y), "Date", "Output")[1]):
        assert metrics["Held-back Points Inside Band"] == f"{inside} of 6"
        assert metrics["Measured Band Coverage %"] == pytest.approx(100 * inside / 6)
        assert "drift at random" in metrics["Band"]
    # The Copilot reply reads "MAE"; without that key it always said the forecast had failed.
    metrics = platform.ml_demand_forecast(series(y), "Date", "Output")[1]
    assert metrics["MAE"] == metrics["MAE (in-sample)"]
    with pytest.raises(ValueError):
        forecasting.engineering_forecast(series([1.0, 2.0]), "Date", "Output")


def test_forecast_keeps_negative_values_when_the_history_has_them():
    # A steady fall of 5 a month through zero must continue below zero: the next value is 50 - 5 x 24 = -70.
    result, _ = studio.forecast_series(series(50.0 - 5 * np.arange(24)), "Date", "Output", horizon=1)
    assert result["Forecast"].iloc[-1] == pytest.approx(-70)


# --------------------------------------------------------------------------- Workbook formulas

def formula(text):
    return SafeFormulaEngine({"S": pd.DataFrame({"A": [10, 12, 14, 16]})}).evaluate(text, "S")


@pytest.mark.parametrize("text, expected", [
    ("=NPV(0.1,-100,60,60)", 3.756574),          # Excel: -100/1.1 + 60/1.21 + 60/1.331
    ("=CAPEX_NPV(100,0.1,60,60)", 4.132231),     # -100 + 60/1.1 + 60/1.21
    ("=OEE(0.9,1.02,0.98)", 0.89964),            # Performance of 102%, all as fractions
    ("=OEE(90,102,98)", 0.89964),                # The same, all as percentages
    ("=FORECAST_DEMAND(10,12,14,16)", 18.0),     # Four months of history, rising by 2
])
def test_workbook_formulas_match_hand_calculation(text, expected):
    assert formula(text) == pytest.approx(expected, abs=1e-5)


@pytest.mark.parametrize("text", [
    "=OEE(90,0.95,98)", "=OEE(1.2,0.9,0.9)", "=NPV(0.1,-100,\"n/a\",60)", "=CAPEX_NPV(-100,0.1,60,60)",
    "=FORECAST_DEMAND(A1:A4,30)", "=FORECAST_DEMAND(A1:A4,2.5)",
])
def test_workbook_formulas_refuse_mixed_units_and_bad_arguments(text):
    with pytest.raises(ValueError):
        formula(text)


def test_workbook_forecast_takes_a_horizon_after_a_range():
    assert formula("=FORECAST_DEMAND(A1:A4,2)") == pytest.approx([18, 20])


# --------------------------------------------------------------------------- Screens

@pytest.fixture
def open_app(monkeypatch, tmp_path):
    """Open a module in the real app with the account service replaced; restore everything afterwards."""
    import durable_account_store

    monkeypatch.syspath_prepend(str(ROOT / ".claude" / "skills" / "shoir-app-check" / "scripts"))
    monkeypatch.setattr(durable_account_store, "_edge_call", durable_account_store._edge_call)
    monkeypatch.chdir(tmp_path)
    yield lambda name: __import__("open_module").open_module(name)
    sys.modules.pop("open_module", None)


def metrics_of(at):
    return {m.label: m.value for m in at.metric}


def press(at, key):
    at.button(key=key).click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_quality_screen_shows_both_kinds_of_capability_and_the_users_life_data(open_app):
    at = open_app("Quality Engineering & Reliability")
    at.session_state["quality_df"] = pd.DataFrame({"Sample": range(1, 9), "Measurement": SHIFTED})
    at.session_state["weibull_df"] = pd.DataFrame({"Hours": TIMES, "Failed": [not r for r in RUNNING]})
    at.session_state["quality_lsl"], at.session_state["quality_usl"] = 8.0, 12.0
    press(at.run(), "quality_spc_run")
    shown = metrics_of(at)
    assert (shown["Cp"], shown["Cpk"], shown["Pp"], shown["Ppk"]) == ("2.632", "1.974", "1.223", "0.917")
    press(at, "weibull_run")
    shown = metrics_of(at)
    assert (shown["Shape (beta)"], shown["Failures"], shown["Still running"]) == ("1.18", "4", "3")
    # Second round: readings that cannot be used clear the old numbers instead of leaving them on screen.
    at.session_state["quality_df"] = pd.DataFrame({"Sample": range(1, 5), "Measurement": [10.0] * 4})
    press(at.run(), "quality_spc_run")
    assert "Cpk" not in metrics_of(at) and any("no variation" in e.value for e in at.error)


def test_maintenance_screen_asks_for_limits_before_it_scores(open_app):
    at = press(open_app("Predictive Maintenance Digital Twin"), "maint_run")
    assert set(at.session_state["maint_result"]["Condition"]) == {"No limits entered"}
    assert at.session_state["maint_result"]["Risk Score"].isna().all()
    classes = ["CNC machine", "Press", "Packing line"]
    at.session_state["maint_limits_df"] = pd.concat([LIMITS.assign(AssetClass=c) for c in classes], ignore_index=True)
    press(at.run(), "maint_run")
    result = at.session_state["maint_result"].set_index("Asset")
    assert result.loc["Press-02", "Condition"] == "Alert limit reached"   # 82 °C and 3.8 mm/s against 70 and 3
    assert result.loc["CNC-01", "Risk Score"] == pytest.approx(65)        # 65 °C against 100


def test_workforce_screen_balances_in_order_and_explains_an_impossible_takt(open_app):
    at = press(open_app("Workforce Engineering"), "balance_run")
    assert at.session_state["balance_metrics"]["Stations"] == 3
    at.number_input(key="takt").set_value(3.0).run()
    press(at, "balance_run")
    assert any("Longer than takt: Assemble" in e.value for e in at.error)
    assert at.session_state["balance_metrics"]["Balance Efficiency %"] is None


def test_simulation_screen_refuses_an_overloaded_queue(open_app):
    at = press(open_app("Industrial Simulation Lab"), "sim_des_run")
    assert len(at.session_state["sim_des_result"]) == 10
    at.number_input(key="sim_ar").set_value(60.0).run()
    press(at, "sim_des_run")
    assert any("never settles" in e.value for e in at.error)
    assert "sim_des_result" not in at.session_state


def test_planning_and_oee_screens_name_the_row_to_fix(open_app):
    at = open_app("Advanced Planning & Scheduling")
    at.session_state["aps_orders"] = orders(ProcessingMin=[300, None, 180])
    press(at.run(), "aps_schedule")
    assert any("processing time above zero for: B" in e.value for e in at.error)
    at.session_state["aps_orders"] = orders()
    press(at.run(), "aps_schedule")
    assert at.session_state["aps_schedule_result"]["Order"].tolist() == ["A", "B", "C"]

    at = open_app("Manufacturing Execution System")
    at.session_state["mes_oee_df"] = oee_rows([100, 0, 60, 90, 90], [100, 20, 6, 600, 540])
    press(at.run(), "mes_oee_run_v2")
    assert (metrics_of(at)["Performance"], metrics_of(at)["OEE"]) == ("83.3%", "72.0%")
    at.session_state["mes_oee_df"] = oee_rows([100, 0, 60, 90, 95])
    press(at.run(), "mes_oee_run_v2")
    assert "OEE" not in metrics_of(at) and any("more good units" in e.value for e in at.error)


def _said(at, *kinds):
    return " ".join(str(item.value) for kind in kinds for item in getattr(at, kind))


def test_dispatch_tab_lists_only_a_schedule_that_was_built_and_says_what_it_leaves_out(open_app):
    """It said "Dispatch uses the validated finite schedule as the release list" over an empty table, and nothing was validated.

    The schedule puts one order at a time on each machine and ignores shifts, labor and material, so a release list needs
    those checked by the planner. Worked by hand with three orders on one machine (300 + 240 + 180 minutes of work): due in 2099
    none is late, due in 2020 all three are.
    """
    def release_text():
        return next((i.value for i in at.info if i.value.startswith(("Release list:", "No schedule has been built"))), None)

    at = open_app("Advanced Planning & Scheduling")
    assert not at.exception and release_text().startswith("No schedule has been built for these orders")
    assert "Dispatch uses the validated finite schedule" not in _said(at, "info")
    at.session_state["aps_orders"] = orders(DueDate=["2099-01-01 00:00"] * 3)
    press(at.run(), "aps_schedule")
    text = release_text()
    assert text.startswith("Release list: 3 order(s)") and "0 of 3 order(s) with a due date finish after it" in text
    assert "shifts, labor and material are not considered" in text.lower() and "validated" not in text
    at.session_state["aps_orders"] = orders(DueDate=["2020-01-01 00:00"] * 3)
    press(at.run(), "aps_schedule")
    assert "3 of 3 order(s) with a due date finish after it" in release_text()
    # Orders with no due date: lateness is not known, and the list does not call it zero.
    at.session_state["aps_orders"] = orders(DueDate=[None] * 3)
    press(at.run(), "aps_schedule")
    assert "No order has a due date, so lateness is not known" in release_text()
    # Typing other orders removes the schedule built from the old ones, and the release list stops showing it.
    at.session_state["aps_orders"] = orders(ProcessingMin=[10, 20, 30])
    at.run()
    assert not at.exception and "aps_schedule_result" not in at.session_state
    assert _said(at, "info").count("The inputs have changed") == 1
    assert release_text().startswith("No schedule has been built for these orders")


def _stored_readings(at):
    return next((d.value for d in at.dataframe if {"asset_id", "ts", "metric", "value"} <= set(d.value.columns)), None)


def test_twin_screen_stores_each_reading_once_and_claims_no_sync_it_did_not_do(open_app):
    """It said "Twin state synchronized from persisted telemetry." on every view, stored nothing until the button was pressed,
    and stored every row again at each press. Three sample rows: the first press stores 3, the second stores none."""
    at = open_app("Live Industrial Digital Twin")
    assert not at.exception
    page = _said(at, "success", "info", "caption")
    assert "synchronized" not in page, "nothing is stored yet"
    assert "No sensor feed is connected" in page and "No readings are stored in this workspace yet" in page
    assert _stored_readings(at) is None
    press(at, "twin_update")
    assert "Stored 3 new reading(s)" in _said(at, "success")
    assert len(_stored_readings(at)) == 3
    press(at, "twin_update")
    assert "3 reading(s) were already stored" in _said(at, "info") and "Stored" not in _said(at, "success")
    assert len(_stored_readings(at)) == 3, "the same three readings were entered twice"
    at.run()
    assert not at.exception and len(_stored_readings(at)) == 3 and "synchronized" not in _said(at, "success", "info", "caption")


def test_twin_screen_names_the_rows_it_cannot_store_instead_of_failing_or_storing_a_zero(open_app):
    """Row 1 is complete. Row 2 has no value, row 3 no asset, row 4 a value that is not a finite number, row 5 text for a value."""
    at = open_app("Live Industrial Digital Twin")
    at.session_state["twin_tel"] = pd.DataFrame({
        "Asset": ["CNC-01", "CNC-01", "", "Press-02", "Press-03"],
        "Timestamp": ["2026-01-05T08:00:00"] * 5,
        "Metric": ["Temperature", "Vibration", "Temperature", "Pressure", "Pressure"],
        "Value": [65.0, None, 70.0, float("inf"), "high"],
        "Source": ["manual entry"] * 5,
    })
    press(at.run(), "twin_update")
    assert "Stored 1 new reading(s)" in _said(at, "success")
    warning = _said(at, "warning")
    for expected in ("Row 2: no value", "Row 3: no asset", "Row 4: the value is not a finite number", "Row 5: the value is not a number"):
        assert expected in warning, (expected, warning)
    stored = _stored_readings(at)
    assert stored[["asset_id", "metric", "value", "source"]].values.tolist() == [["CNC-01", "Temperature", 65.0, "manual entry"]]


def test_twin_screen_with_an_empty_table_says_so(open_app):
    at = open_app("Live Industrial Digital Twin")
    at.session_state["twin_tel"] = pd.DataFrame({"Asset": [], "Timestamp": [], "Metric": [], "Value": [], "Source": []})
    press(at.run(), "twin_update")
    assert "The table has no readings to store" in _said(at, "warning") and _stored_readings(at) is None


def test_optimisation_and_forecast_studios_say_what_was_proven():
    at = AppTest.from_string("import shoir_engine_studio as s\ns.render_optimization_studio('Enterprise Plus Tier', 'synthetic-user')", default_timeout=60).run()
    press(at, "optimization_nl_run")
    assert any("best possible answer" in s.value for s in at.success)
    at.session_state["optimization_nonlinear_variables"] = pd.DataFrame({"Variable": ["x", "y"], "Linear Coef": [1.0, 2.0], "Quadratic Coef": [-0.08, -0.12], "Lower": [0.0, 0.0], "Upper": [100.0, 100.0]})
    press(at.run(), "optimization_nl_run")
    assert any("Local solution" in w.value for w in at.warning)
    at.session_state["optimization_candidates_df"] = pd.DataFrame({"Scenario": ["A", "B", "C"], "Cost": [100, None, 90], "Carbon": [80, 70, 90], "Service": [94, 99, 94]})
    press(at.run(), "optimization_pareto_run")
    assert at.session_state["optimization_pareto_df"]["Scenario"].tolist() == ["A", "C"]
    assert any("1 candidate(s) left out" in w.value for w in at.warning)

    at = AppTest.from_string("import shoir_engine_studio as s\ns.render_forecasting_studio('Enterprise Plus Tier', 'synthetic-user')", default_timeout=60).run()
    for horizon in (12, 6):
        at.number_input(key="forecast_universal_horizon").set_value(horizon).run()
        press(at, "forecast_universal_run")
        assert at.session_state["forecast_universal_result"]["Forecast"].notna().sum() == horizon
        assert any("held-back points fell inside" in c.value for c in at.caption)


def test_forecast_screen_lets_the_user_name_the_series_and_forecasts_only_that_one():
    # "Rig" is a heading nobody foresaw: without the user's choice the screen refuses, and it never pools the rigs.
    months = pd.date_range("2026-01-01", periods=12, freq="MS")
    table = pd.DataFrame({"Date": list(months) * 2, "Rig": ["A"] * 12 + ["B"] * 12, "Demand": list(np.arange(100.0, 112.0)) + list(np.arange(5000.0, 5012.0))})
    at = AppTest.from_string("import shoir_engine_studio as s\ns.render_forecasting_studio('Enterprise Plus Tier', 'synthetic-user')", default_timeout=60)
    at.session_state["forecast_universal_df"] = table
    at.run()
    press(at, "forecast_universal_run")
    assert "forecast_universal_result" not in at.session_state and at.error
    at.selectbox(key=next(s.key for s in at.selectbox if s.label == "Column that names the series")).select("Rig").run()
    at.selectbox(key=next(s.key for s in at.selectbox if s.label == "Forecast which Rig")).select("A").run()
    press(at, "forecast_universal_run")
    result = at.session_state["forecast_universal_result"]
    assert result["Actual"].dropna().max() == 111.0 and any("Rig = A" in s.value for s in at.success)
    # A second interaction: choosing the other rig forecasts that one alone, with no trace of the first.
    at.selectbox(key=next(s.key for s in at.selectbox if s.label == "Forecast which Rig")).select("B").run()
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_result"]["Actual"].dropna().min() == 5000.0


def _two_rig_table(extra=None):
    months = pd.date_range("2026-01-01", periods=12, freq="MS")
    table = pd.DataFrame({"Date": list(months) * 2, "Rig": ["A"] * 12 + ["B"] * 12, "Demand": list(np.arange(100.0, 112.0)) + list(np.arange(5000.0, 5012.0))})
    return table if extra is None else table.assign(**extra)


def _studio(table):
    at = AppTest.from_string("import shoir_engine_studio as s\ns.render_forecasting_studio('Enterprise Plus Tier', 'synthetic-user')", default_timeout=60)
    at.session_state["forecast_universal_df"] = table
    return at.run()


def _box(at, label):
    return next(s for s in at.selectbox if s.label == label)


def test_studio_never_shows_one_series_forecast_under_another_selection():
    # Review finding 5. Run rig A, then pick rig B without pressing the button: A's forecast must not stay on screen.
    at = _studio(_two_rig_table())
    _box(at, "Column that names the series").select("Rig").run()
    _box(at, "Forecast which Rig").select("A").run()
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_result"]["Series name"].eq("Rig = A").all()
    assert at.session_state["forecast_universal_metrics"]["Series"] == "Rig = A"
    assert any("Forecast of Demand: Rig = A" in c.value for c in at.caption)
    _box(at, "Forecast which Rig").select("B").run()
    assert "forecast_universal_result" not in at.session_state and not any("Forecast of Demand" in c.value for c in at.caption)
    assert any("earlier forecast was removed" in i.value for i in at.info)
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_result"]["Series name"].eq("Rig = B").all()
    assert at.session_state["forecast_universal_result"]["Actual"].dropna().min() == 5000.0


def test_studio_does_not_pick_a_series_for_the_user():
    # Review finding 5: the first name used to be preselected, so naming only the column chose a rig.
    at = _studio(_two_rig_table())
    _box(at, "Column that names the series").select("Rig").run()
    assert _box(at, "Forecast which Rig").value is None
    press(at, "forecast_universal_run")
    assert "forecast_universal_result" not in at.session_state and any("Choose which value of 'Rig'" in e.value for e in at.error)


def test_studio_sets_aside_the_columns_the_user_says_only_describe_the_rows():
    # Rig A has the first 12 months and rig B the next 12, so rig A alone is clean except for a Colour that alternates.
    months = pd.date_range("2026-01-01", periods=24, freq="MS")
    table = pd.DataFrame({"Date": months, "Rig": ["A"] * 12 + ["B"] * 12, "Colour": ["red", "blue"] * 12, "Demand": list(np.arange(100.0, 112.0)) + list(np.arange(5000.0, 5012.0))})
    at = _studio(table)
    _box(at, "Column that names the series").select("Rig").run()
    _box(at, "Forecast which Rig").select("A").run()
    press(at, "forecast_universal_run")
    assert any("'Colour' holds 2 different values" in e.value for e in at.error)
    next(m for m in at.multiselect if m.label.startswith("Columns that only describe")).select("Colour").run()
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_result"]["Forecast"].notna().sum() == 12


def test_studio_forgets_a_choice_made_for_a_table_with_other_headings():
    # A choice of 'Rig' must not carry over to a table that has a different set of columns.
    at = _studio(_two_rig_table())
    _box(at, "Column that names the series").select("Rig").run()
    other = _two_rig_table().rename(columns={"Rig": "Plant"})
    at.session_state["forecast_universal_df"] = other
    at.run()
    assert _box(at, "Column that names the series").value == "(none: the table is one series)"
    press(at, "forecast_universal_run")  # With no choice the unlisted heading is refused, not pooled.
    assert "forecast_universal_result" not in at.session_state and at.error


def test_the_forecast_screen_a_customer_reaches_offers_the_chooser_and_takes_an_imported_table(open_app):
    # Review finding 1. "Advanced ML Demand Forecasting" opens the studio, and an imported table is applied to the studio's own table.
    import industrial_platform as platform

    at = open_app("Advanced ML Demand Forecasting")
    assert not at.exception and "forecast_universal_df" in at.session_state
    slug = platform._module_slug("Advanced ML Demand Forecasting")
    at.session_state[f"{slug}_import_df"] = _two_rig_table()
    at.session_state[f"{slug}_import_source"] = "rigs.csv"
    at.run()
    at.button(key=f"{slug}_apply_import").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert {"Date", "Rig", "Demand"} <= set(at.session_state["forecast_universal_df"].columns)
    _box(at, "Column that names the series").select("Rig").run()
    _box(at, "Forecast which Rig").select("A").run()
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_result"]["Actual"].dropna().max() == 111.0


def test_digital_twin_screen_checks_each_sensor_on_its_own_readings(open_app):
    # V11-17 and the second review. The check is on the IoT Telemetry tab. Sensors entered through the form get a new random
    # sensor_id every time, so the sensors are told apart by name and type, never by that id.
    at = open_app("Digital Twin & Discrete-Event Simulation")
    assert not at.exception, [e.value for e in at.exception]
    shown = metrics_of(at)
    assert (shown["Samples"], shown["Anomalies"], shown["Not assessed for anomalies"]) == ("3", "n/a", "3")  # Three sensors, one reading each.
    assert any("SNS-901 to SNS-903 are example readings" in c.value for c in at.caption)  # Sample data says so.
    at.session_state["iot_sensors"] = []
    at.run()
    # Ten readings: enough to be judged if they were pooled, so the 45 would then be called an anomaly.
    for name, reading in [("Motor", v) for v in (2.0, 2.1, 1.9, 2.0, 2.2, 1.8, 2.0, 2.1, 1.9)] + [("Hammer mill", 45.0)]:
        next(t for t in at.text_input if t.label == "Sensor Asset Name").set_value(name)
        next(n for n in at.number_input if n.label == "Reading").set_value(reading)
        next(b for b in at.button if b.label == "📥 Register IoT Sensor").click().run()
        assert not at.exception, [e.value for e in at.exception]
    shown = metrics_of(at)
    # Nine readings of the motor and one of the mill: neither can be judged, and the 45 is not compared with the motor.
    assert (shown["Samples"], shown["Anomalies"], shown["Not assessed for anomalies"]) == ("10", "n/a", "10")
    picker = next(m for m in at.multiselect if m.label.startswith("Columns that name the machine"))
    assert picker.value == ["name", "type"]
    picker.unselect("name").unselect("type").run()
    assert metrics_of(at)["Anomalies"] == "1"  # Pooled, the 45 is called an anomaly: this table does show the difference.
    next(m for m in at.multiselect if m.label.startswith("Columns that name the machine")).select("name").select("type").run()
    assert metrics_of(at)["Anomalies"] == "n/a"
    # Several readings of each: the check judges each sensor against itself.
    steady = [0, 1, -1, 0, 2, -2, 0, 1, -1, 0, 1, 0]
    rows = [{"sensor_id": f"SNS-{i + (100 if name == 'Rig B' else 0)}", "name": name, "type": "Temperature (°C)", "reading": base + d, "threshold": 1000.0, "status": "Normal"}
            for name, base, last in (("Rig A", 20, 20), ("Rig B", 520, 900)) for i, d in enumerate(steady[:-1] + [last - base])]
    at.session_state["iot_sensors"] = rows
    at.run()
    assert not at.exception and metrics_of(at)["Samples"] == "24" and metrics_of(at)["Anomalies"] == "1"  # Rig B's 900 among its own readings near 520.
    next(m for m in at.multiselect if m.label.startswith("Columns that name the machine")).unselect("name").unselect("type").run()
    assert metrics_of(at)["Anomalies"] == "n/a"  # The names hold the readings apart: nothing is judged until the user confirms.
    next(c for c in at.checkbox if c.label.startswith("These groups are right")).check().run()
    assert metrics_of(at)["Anomalies"] == "0"  # The user cleared the choice and confirmed it: judged with Rig A's readings near 20, the 900 hides.


def _blocks_table():
    days = pd.date_range("2026-01-01", periods=24, freq="D")
    return pd.DataFrame({"Date": days, "Rig": ["A"] * 12 + ["B"] * 12, "Demand": [100.5] * 12 + [5000.5] * 12})


def test_studio_keeps_the_choice_when_a_column_is_added_and_says_when_it_has_to_remove_one():
    # Second review, finding 2. A column added to the table must not cost the user their choice; a choice that can no longer
    # be offered is removed with a warning above the controls, never silently turned into "the whole table".
    at = _studio(_blocks_table())
    _box(at, "Column that names the series").select("Rig").run()
    _box(at, "Forecast which Rig").select("A").run()
    at.session_state["forecast_universal_df"] = _blocks_table().assign(Extra="x")
    at.run()
    assert _box(at, "Column that names the series").value == "Rig" and _box(at, "Forecast which Rig").value == "A"
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_metrics"]["Series"] == "Rig = A"
    assert not any("no longer available" in w.value for w in at.warning)
    # Rig is a whole-number code in this table, and it becomes the forecast KPI: it cannot name the series any more.
    at2 = _studio(_blocks_table().assign(Rig=[1] * 12 + [2] * 12))
    _box(at2, "Forecast KPI").select("Demand").run()  # The first number column is the default KPI, and a KPI cannot name the series.
    _box(at2, "Column that names the series").select("Rig").run()
    next(b for b in at2.selectbox if b.label == "Forecast KPI").select("Rig").run()
    assert any("Your earlier choice of Rig is no longer available" in w.value for w in at2.warning)
    assert _box(at2, "Forecast KPI").value == "Rig"


def test_studio_says_so_when_the_value_chosen_is_no_longer_in_the_table():
    at = _studio(_blocks_table())
    _box(at, "Column that names the series").select("Rig").run()
    _box(at, "Forecast which Rig").select("B").run()
    at.session_state["forecast_universal_df"] = _blocks_table().assign(Rig=["A"] * 12 + ["C"] * 12)
    at.run()
    assert _box(at, "Forecast which Rig").value is None
    assert any("The value you chose is no longer in 'Rig'" in w.value for w in at.warning)


def test_studio_removes_a_forecast_when_the_table_or_the_horizon_changed_and_keeps_an_older_one_with_a_note():
    at = _studio(_blocks_table())
    _box(at, "Column that names the series").select("Rig").run()
    _box(at, "Forecast which Rig").select("A").run()
    press(at, "forecast_universal_run")
    assert "forecast_universal_result" in at.session_state
    at.session_state["forecast_universal_df"] = _blocks_table().assign(Demand=lambda t: t["Demand"] + 1.0)  # One value of the table changed.
    at.run()
    assert "forecast_universal_result" not in at.session_state and any("earlier forecast was removed" in i.value for i in at.info)
    at = _studio(_blocks_table())
    _box(at, "Column that names the series").select("Rig").run()
    _box(at, "Forecast which Rig").select("A").run()
    press(at, "forecast_universal_run")
    at.number_input(key="forecast_universal_horizon").set_value(7).run()
    assert "forecast_universal_result" not in at.session_state
    # A forecast saved before the app recorded its inputs is kept, and the screen says it cannot vouch for it.
    press(at, "forecast_universal_run")
    del at.session_state["forecast_universal_inputs"]
    at.run()
    assert "forecast_universal_result" in at.session_state and any("saved before the app recorded" in i.value for i in at.info)


def _forecast_captions(at):
    return " ".join(c.value for c in at.caption if c.value.startswith(("Forecast of", "This forecast")))


def test_an_older_forecast_is_never_labelled_with_the_current_selection():
    # N6. The forecast was made for Demand; the KPI on screen is then changed to Other.
    table = pd.DataFrame({"Date": pd.date_range("2026-01-01", periods=24), "Demand": np.linspace(100.0, 160.0, 24), "Other": np.linspace(5.5, 9.5, 24)})
    at = _studio(table)
    press(at, "forecast_universal_run")
    del at.session_state["forecast_universal_inputs"]
    _box(at, "Forecast KPI").select("Other").run()
    assert "forecast_universal_result" in at.session_state
    assert "Forecast of Other" not in _forecast_captions(at) and "Demand" in _forecast_captions(at)  # The name the result itself recorded.
    # A result that recorded neither: the screen says so and names nothing.
    at.session_state["forecast_universal_metrics"] = {"Horizon": 12}
    at.run()
    assert "The KPI and the series it was made for were not recorded" in _forecast_captions(at)
    assert "Other" not in _forecast_captions(at) and "whole table" not in _forecast_captions(at)
    # Made again, it is labelled with what it was made from.
    press(at, "forecast_universal_run")
    assert "Forecast of Other: The whole table, as one series" in _forecast_captions(at)


def _set_aside(at):
    return next(m for m in at.multiselect if m.label.startswith("Columns that only describe"))


def test_a_column_set_aside_for_one_table_is_not_set_aside_for_another():
    # N5. Rig alternates in both tables; the user set it aside for the first one only.
    days = pd.date_range("2026-01-01", periods=24)
    first = pd.DataFrame({"Date": days, "Rig": ["A", "B"] * 12, "Demand": [100.5, 5000.5] * 12})
    at = _studio(first)
    _set_aside(at).select("Rig").run()
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_metrics"]["Columns set aside by you"] == ["Rig"]
    assert any("Columns set aside by you: Rig" in c.value for c in at.caption)
    assert next(e for e in at.expander if e.label.startswith("Several products")).proto.expanded
    # A change to another column keeps the setting.
    at.session_state["forecast_universal_df"] = first.assign(Demand=first["Demand"] + 1.0)
    at.run()
    assert _set_aside(at).value == ["Rig"] and not at.warning
    # Another table with a column of the same name does not.
    at.session_state["forecast_universal_df"] = pd.DataFrame({"Date": days, "Rig": ["X", "Y"] * 12, "Demand": [20.5, 9000.5] * 12})
    at.run()
    assert _set_aside(at).value == [] and any("You set aside Rig, but the values have changed" in w.value for w in at.warning)
    press(at, "forecast_universal_run")
    assert "forecast_universal_result" not in at.session_state and any("'Rig' holds 2 different values" in e.value for e in at.error)
    # Set aside again for this table, it stays so.
    _set_aside(at).select("Rig").run()
    press(at, "forecast_universal_run")
    assert "forecast_universal_result" in at.session_state and _set_aside(at).value == ["Rig"]


def test_a_column_set_aside_can_then_be_chosen_as_the_series():
    at = _studio(_blocks_table())
    _set_aside(at).select("Rig").run()
    _box(at, "Column that names the series").select("Rig").run()
    assert not at.exception and "Rig" not in _set_aside_or_nothing(at)
    _box(at, "Forecast which Rig").select("A").run()
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_metrics"]["Series"] == "Rig = A"
    assert "Columns set aside by you" not in at.session_state["forecast_universal_metrics"]


def _set_aside_or_nothing(at):
    return next((m.value for m in at.multiselect if m.label.startswith("Columns that only describe")), [])


def test_time_columns_are_never_plain_numbers_and_real_dates_come_first():
    # N3. "Lead Time", "Downtime" and "Cycle Time" are measurements; "Overdate" does not hold the word "date".
    days = pd.date_range("2026-01-05", periods=12)
    table = pd.DataFrame({
        "Lead Time": range(3, 15), "Downtime": np.linspace(0.5, 6.0, 12), "Late date": [True, False] * 6,
        "Written": days.strftime("%Y-%m-%d"), "Order_Date": days.strftime("%d %b"), "Overdate": ["x", "y"] * 6, "Finished": days, "Demand": np.arange(12.0),
    })
    assert studio._time_column_choices(table) == ["Finished", "Order_Date", "Written"]
    # Dates count when nine in ten of the cells that are filled in can be read, wherever in the table the others are.
    mostly = [d for d in pd.date_range("2025-01-01", periods=270).strftime("%Y-%m-%d")]
    assert studio._time_column_choices(pd.DataFrame({"Written": mostly + ["soon"] * 30})) == ["Written"]
    assert studio._time_column_choices(pd.DataFrame({"Written": mostly + ["soon"] * 31})) == []


def test_a_table_without_dates_is_not_forecast_from_a_number_column():
    at = _studio(pd.DataFrame({"Lead Time": range(3, 27), "Demand": np.linspace(100.0, 160.0, 24)}))
    assert not at.exception and any("no column of dates" in w.value for w in at.warning)
    press(at, "forecast_universal_run")
    assert "forecast_universal_result" not in at.session_state and at.error


def test_studio_names_the_text_columns_it_took_as_labels():
    months = pd.date_range("2024-01-01", periods=36, freq="MS")
    table = pd.DataFrame({"Date": months, "Season": pd.Series(months.quarter).map({1: "Winter", 2: "Spring", 3: "Summer", 4: "Autumn"}), "Demand": np.linspace(100.0, 135.0, 36)})
    at = _studio(table)
    press(at, "forecast_universal_run")
    assert any("Text columns taken as labels, not as series: Season (its values follow from the date)" in c.value for c in at.caption)


def test_an_imported_table_whose_time_column_is_not_called_date_can_be_forecast(open_app):
    import industrial_platform as platform
    from shoir_engine_studio import _time_column_choices

    at = open_app("Advanced ML Demand Forecasting")
    slug = platform._module_slug("Advanced ML Demand Forecasting")
    months = pd.date_range("2026-01-01", periods=24, freq="MS").strftime("%Y-%m-%d")
    at.session_state[f"{slug}_import_df"] = pd.DataFrame({"Month": months, "Demand": np.linspace(100.0, 160.0, 24)})
    at.session_state[f"{slug}_import_source"] = "months.csv"
    at.run()
    at.button(key=f"{slug}_apply_import").click().run()
    assert not at.exception, [e.value for e in at.exception]
    table = at.session_state["forecast_universal_df"]
    assert _time_column_choices(table) == ["Month"]  # The sample's blank Date column is not offered.
    assert _box(at, "Time column").options == ["Month"]
    press(at, "forecast_universal_run")
    assert at.session_state["forecast_universal_result"]["Forecast"].notna().sum() == 12


def test_experiment_screen_opens_and_names_the_levels_behind_each_effect():
    # The screen used to crash on opening, because its data lookup used a name that did not exist.
    at = AppTest.from_string("import shoir_experiment_engine as e\ne.render_experiment_engine('Experiment Lab', 'synthetic-user')", default_timeout=60).run()
    press(at, "experiment_generate_factorial")
    design = at.session_state["experiment_doe_design"]
    factors = [c for c in design.columns if design[c].nunique() == 2 and c not in {"Response", "Replicate", "Replication"}]
    first = factors[0]
    high = experiment.order_levels(design[first].unique())[1]
    at.session_state["experiment_doe_design"] = design.assign(Response=[20.0 if v == high else 10.0 for v in design[first]]).iloc[::-1].reset_index(drop=True)
    press(at.run(), "experiment_factorial_analyze")
    row = at.session_state["experiment_factorial_effects"].set_index("Term").loc[first]
    assert row["Effect"] == pytest.approx(10) and row["High level"] == str(high)
    press(at, "experiment_factorial_analyze")


def test_workbench_asks_for_sample_size_and_running_units(monkeypatch, tmp_path):
    import durable_account_store

    monkeypatch.setattr(durable_account_store, "_edge_call", lambda action, payload=None: {"ok": True})
    monkeypatch.chdir(tmp_path)
    at = AppTest.from_file(str(ROOT / "pages" / "Industrial_Engineering_Workbench.py"), default_timeout=60)
    for key, value in {
        "current_user": "synthetic-user", "authenticated": True, "user_tier": "Enterprise Plus Tier",
        "subscription_expires_at": "2099-01-01T00:00:00+00:00",
    }.items():
        at.session_state[key] = value
    module = at.run().selectbox(key="workbench_module_selector")
    module.select(next(o for o in module.options if o.endswith("Quality Engineering & Reliability"))).run()

    def click(label):
        next(b for b in at.button if b.label == label).click().run()
        assert not at.exception, [e.value for e in at.exception]

    next(s for s in at.selectbox if s.label == "Chart type").select("p").run()
    click("📊 Build control chart")
    assert "wb_spc" not in at.session_state and any("how many units were inspected" in e.value for e in at.error)
    at.text_input(key="wb_sample_size").set_value("50").run()
    click("📊 Build control chart")
    assert at.session_state["wb_spc"]["UCL"].iloc[0] == pytest.approx(0.26531, abs=1e-5)

    at.text_area(key="wb_capability_readings").set_value(",".join(map(str, FIVE))).run()
    click("📐 Calculate capability")
    # Limits 9 and 11: Cp = 2/(6 x 0.2437943) = 1.367, Pp = 2/(6 x 0.1581139) = 2.108.
    assert (metrics_of(at)["Cp"], metrics_of(at)["Pp"]) == ("1.367", "2.108")

    click("📉 Fit reliability model")
    assert metrics_of(at)["Beta"] == "1.183"
    at.text_area(key="wb_running_times").set_value("50,oops").run()
    click("📉 Fit reliability model")
    assert any("'oops' is not a number" in e.value for e in at.error)
