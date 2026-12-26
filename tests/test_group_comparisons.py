"""Comparing groups and fitting lines: one calculation on every screen, no conclusion without a test, no effect of the unit."""
from __future__ import annotations

import ast
import itertools
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import integrate, special, stats
from streamlit.testing.v1 import AppTest

import industrial_platform as platform
import research_quality as quality
import research_statistics as research
import shoir_experiment_engine as experiment
import shoir_optimization as optimization
import shoir_target_engines as engines

ROOT = Path(__file__).resolve().parents[1]


def table(groups):
    return pd.DataFrame([{"Group": name, "Value": value} for name, values in groups.items() for value in values])


def compare(groups, test="One-way ANOVA", a="a", b="b"):
    return quality.hypothesis_test(table(groups), test, 0.05, "Value", "Group", a, b)


@pytest.mark.parametrize("seed", range(20))
def test_every_analysis_of_variance_agrees_with_a_second_calculation(seed):
    rng = np.random.default_rng(seed)
    groups = {name: (rng.normal(rng.uniform(0, 2), 1, int(rng.integers(2, 9)))).tolist() for name in "abcd"[: int(rng.integers(2, 5))]}
    values = sum(groups.values(), [])
    # From pairs of readings: the sum of squares of a set is the sum of all squared differences divided by its size.
    def squares(some):
        return sum((x - y) ** 2 for x, y in itertools.combinations(some, 2)) / len(some)

    within, total = sum(map(squares, groups.values())), squares(values)
    one, two = len(groups) - 1, len(values) - len(groups)
    f = (total - within) / one / (within / two)
    p = special.betainc(two / 2, one / 2, two / (two + one * f))
    studio_result = engines.run_one_way_anova(groups)
    assert (studio_result["f_statistic"], studio_result["p_value"], studio_result["eta_squared"]) == pytest.approx((f, p, 1 - within / total))
    screen = platform.one_way_anova(table(groups), "Group", "Value")
    assert (screen["F"], screen["p_value"], screen["groups"]) == pytest.approx((f, p, len(groups)))
    page = compare(groups)
    assert (page["statistic"], page["p_value"], page["effect_metric"], page["n"]) == pytest.approx((f, p, 1 - within / total, len(values)))
    assert page["effect_measure"] == "Eta squared"


@pytest.mark.parametrize("seed", range(15))
def test_welch_against_the_density_of_t(seed):
    rng = np.random.default_rng(seed)
    a, b = rng.normal(0, 1, int(rng.integers(2, 12))), rng.normal(1, 3, int(rng.integers(2, 12)))
    pa, pb = stats.tvar(a) / len(a), stats.tvar(b) / len(b)
    free = (pa + pb) ** 2 / (pa**2 / (len(a) - 1) + pb**2 / (len(b) - 1))
    t = (a.mean() - b.mean()) / math.sqrt(pa + pb)
    scale = math.exp(math.lgamma((free + 1) / 2) - math.lgamma(free / 2)) / math.sqrt(free * math.pi)
    p = 1 - 2 * integrate.quad(lambda x: scale * (1 + x * x / free) ** (-(free + 1) / 2), 0, abs(t))[0]
    result = compare({"a": a, "b": b}, "Independent two-sample t-test")
    assert (result["statistic"], result["degrees_of_freedom"], result["p_value"]) == pytest.approx((t, free, p), abs=1e-7)


def test_the_effect_of_mann_whitney_has_the_same_sign_as_in_the_other_tool():
    low_first = compare({"a": [1, 2, 3], "b": [4, 5, 6]}, "Mann-Whitney U")
    assert low_first["effect_metric"] == -1 and low_first["effect_measure"] == "Rank-biserial correlation"
    pairs = [(x > y) - (x < y) for x in [1, 5, 9] for y in [2, 6, 4, 4]]
    assert compare({"a": [1, 5, 9], "b": [2, 6, 4, 4]}, "Mann-Whitney U")["effect_metric"] == pytest.approx(sum(pairs) / len(pairs))


@pytest.mark.parametrize("test", ["One-way ANOVA", "Independent two-sample t-test", "Mann-Whitney U"])
def test_no_conclusion_without_spread(test):
    with pytest.raises(ValueError):
        compare({"a": [1, 1, 1], "b": [1, 1, 1]}, test)
    with pytest.raises(ValueError, match="two different groups"):
        compare({"a": [1, 2, 3], "b": [1, 2, 4]}, "Mann-Whitney U", "a", "a")
    with pytest.raises(ValueError):
        quality.hypothesis_test(pd.DataFrame({"Value": [2, 2, 2]}), "One-sample t-test", value_col="Value", expected=[1])


def test_a_group_with_one_value_is_named_and_left_out():
    data = {"a": [1, 2], "b": [3, 5], "c": [9], "d": [None, "x"]}
    screen = platform.one_way_anova(table(data), "Group", "Value")
    assert screen["groups"] == 2 and screen["left_out"] == ["c (1 value)", "d (0 values)"]
    assert compare(data)["left_out"] == ["c (1 value)", "d (0 values)"]
    for few in ({"a": [1], "b": [2], "c": [3]}, {"a": [1, 1], "b": [2, 2]}):
        with pytest.raises(ValueError):
            platform.one_way_anova(table(few), "Group", "Value")


def test_long_numbers_stay_separate_groups():
    names = research.groups_from_column(pd.DataFrame({"g": [1234567, 1234568, 0.1234567, 0.1234568, 2.0, None]}), "g")
    assert names.nunique() == 5 and names[0] == "1234567" and names[4] == "2" and pd.isna(names[5])
    assert research.groups_from_column(pd.DataFrame({"g": ["A ", "A", " ", None]}), "g").nunique() == 1


@pytest.mark.parametrize("unit", [1e-9, 1e-6, 1e6])
def test_results_do_not_depend_on_the_unit(unit):
    rng = np.random.default_rng(3)
    a, b = rng.normal(5, 1, 8), rng.normal(6, 1, 8)

    def anova(k):
        return engines.run_one_way_anova({"a": (a * k).tolist(), "b": (b * k).tolist()})["p_value"]

    def welch(k):
        return engines.run_welch_t_test((a * k).tolist(), (b * k).tolist())["p_value"]

    def line(k):
        result = engines.fit_simple_linear_regression([{"x": x * k, "y": y * k} for x, y in zip(a, b)])
        return result["slope_p_value"], result["r_squared"], result["anova_table"]["p-value"][0]

    def gage(k):
        readings = np.random.default_rng(1).normal(0, 0.1, (4, 2, 2)) + np.arange(4)[:, None, None]
        return engines.analyze_crossed_gage_rr([{"part": f"p{i}", "operator": f"o{j}", "trial": f"t{m}", "measurement": (10 + readings[i, j, m]) * k}
                                                for i, j, m in np.ndindex(4, 2, 2)])["gage_rr_percent_study_variation"]

    runs = pd.DataFrame([(x, z, 2 * x + z) for x, z in itertools.product([-1, 1], repeat=2) for _ in range(3)], columns=["A", "B", "y"])
    runs["y"] += np.random.default_rng(2).normal(0, 1, len(runs))

    def effects(k):
        found, summary = experiment.factorial_effects(runs.assign(y=runs["y"] * k), "y", ["A", "B"], bootstrap=0)
        return *found["p-value"], summary["R2"]

    def studio_effects(k):
        rows = runs.assign(y=runs["y"] * k).to_dict("records")
        result = engines.analyze_full_factorial_2level(rows, factor_fields=["A", "B"], response_field="y")
        return *result["effects"]["p-value"], result["r_squared"]

    for work in (anova, welch, line, gage, effects, studio_effects):
        assert work(unit) == pytest.approx(work(1)), work.__name__


@pytest.mark.parametrize("degree", [1, 2, 3])
def test_regression_names_every_term(degree):
    rng = np.random.default_rng(1)
    data = pd.DataFrame({"X1": rng.uniform(0, 4, 40), "X2": rng.uniform(0, 4, 40)})
    data["Response"] = 3 + 2 * data["X1"] - data["X2"] + (data["X1"] * data["X2"] if degree > 1 else 0)
    terms, metrics, points = quality.regression_analysis(data, "Response", ["X1", "X2"], degree)
    found = terms.set_index("Feature")["Coefficient"]
    assert len(found) == {1: 3, 2: 6, 3: 10}[degree] and metrics["R2"] == pytest.approx(1)
    assert (found["Intercept"], found["X1"], found["X2"]) == pytest.approx((3, 2, -1), abs=1e-6)
    assert degree == 1 or found["X1 X2"] == pytest.approx(1, abs=1e-6)
    assert points["Residual"].abs().max() < 1e-6


def test_regression_refuses_what_it_cannot_separate():
    both = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6.0], "y": [1, 3, 2, 5, 4, 6.0]}).assign(twice=lambda d: 2 * d["x"])
    for fit in (quality.regression_analysis, platform.regression_fit):
        with pytest.raises(ValueError, match="combination"):
            fit(both, "y", ["x", "twice"])
        with pytest.raises(ValueError, match="at least"):  # As many terms as rows would always fit perfectly.
            fit(both.head(3).assign(z=[1, 0, 2]), "y", ["x", "z"])
    coefficients, metrics = platform.regression_fit(both, "y", ["x"])
    slope, intercept = np.polyfit(both["x"], both["y"], 1)
    assert coefficients["Coefficient"][0] == pytest.approx(slope) and metrics["Intercept"] == pytest.approx(intercept)


@pytest.mark.parametrize("weights", [[2, -1], [float("nan"), 1], [float("inf"), 1], [0, 0], [1]])
def test_scenario_weights_must_be_usable(weights):
    with pytest.raises(ValueError, match="probabilit"):
        optimization.solve_stochastic_linear_program([[1, 2], [3, 1]], weights, bounds=[(0, 5), (0, 5)])
    with pytest.raises(ValueError, match="[Rr]isk"):
        optimization.solve_stochastic_linear_program([[1, 2], [3, 1]], [1, 1], risk_aversion=-1, bounds=[(0, 5), (0, 5)])


@pytest.fixture
def signed_in(monkeypatch):
    import durable_account_store

    monkeypatch.setattr(durable_account_store, "_edge_call", lambda action, payload=None: {"ok": True, "state_json": None, "updated_at": None})

    def open_app(path, **state):
        at = AppTest.from_file(str(ROOT / path), default_timeout=120)
        for key, value in {"authenticated": True, "current_user": "synthetic-user", "user_tier": "Research Pack Tier", "user_role": "User",
                           "remote_session_token": "synthetic-token", "subscription_expires_at": "2999-01-01T00:00:00+00:00", **state}.items():
            at.session_state[key] = value
        return at.run()

    return open_app


def words(at):
    return " ".join(str(item.value) for kind in (at.error, at.warning, at.info, at.success) for item in kind)


def test_the_research_page_calculates_and_drops_an_old_result(signed_in):
    at = signed_in("pages/Research_Quality_Center.py", user_tier="Starter Tier ($29) + Research Pack ($30 add-on)")
    pick = next(box for box in at.selectbox if box.label == "Test")
    pick.set_value("One-way ANOVA").run()
    at.button(key="rq_anova").click().run()
    assert not at.exception and any(item.label == "p-value" for item in at.metric)
    next(box for box in at.selectbox if box.label == "Test").set_value("Mann-Whitney U").run()
    assert not any(item.label == "p-value" for item in at.metric) and "earlier result was removed" in words(at)
    at.button(key="rq_reg").click().run()
    assert not at.exception and any(item.label == "R²" for item in at.metric), words(at)
    next(item for item in at.slider if item.label == "Polynomial degree").set_value(2).run()
    at.button(key="rq_reg").click().run()
    assert not at.exception and any(item.label == "R²" for item in at.metric), words(at)
    at.button(key="rq_surrogate").click().run()
    assert not at.exception and any("R2_test" in frame.value for frame in at.dataframe), words(at)


@pytest.mark.parametrize(("rows", "said"), [
    ("a,1\na,1\nb,1\nb,1\n", "could not be completed"), ("a,1\na,2\nb,3\nb,5\nc,9\n", "c (1 value)")])
def test_the_statistics_screen_says_what_was_not_calculated(signed_in, rows, said):
    at = signed_in("app.py", _shoir_requested_module="Statistical Hypothesis Testing", shoir_shell_section="RESEARCH")
    at.file_uploader(key="stats_upload").upload("runs.csv", ("Team,Score\n" + rows).encode(), "text/csv").run()
    at.selectbox(key="stats_test_type").set_value("One-Way ANOVA").run()
    at.button(key="stats_run").click().run()
    assert not at.exception and said in words(at), words(at)
    assert ("Fail to reject" in words(at)) == ("could" not in said)


def test_repeated_decimals_give_no_conclusion():
    """0.1 is not exact in a computer: the mean of equal values differs from them in the last digit."""
    with pytest.raises(ValueError, match="same"):
        research.one_sample_t_test([0.1] * 6, 0.2)
    with pytest.raises(ValueError, match="zero variance"):
        research.paired_t_test([0.3, 0.7, 1.1], [0.2, 0.6, 1.0])
    with pytest.raises(ValueError, match="exactly zero"):
        research.paired_t_test([0.1 + 0.2] * 4, [0.3] * 4)
    with pytest.raises(ValueError, match="same"):
        research.rank_test([[0.1 + 0.2] * 5, [0.3] * 5])
    with pytest.raises(ValueError, match="two values in a group"):
        research.levene_test([[1.1, 2.3], [3.3, 5.9], [4.1, 4.2]])
    with pytest.raises(ValueError):
        engines.run_welch_t_test([0.1] * 3, [0.3] * 3)
    design = pd.DataFrame({"A": [0, 0, 0, 1, 1, 1], "Y": [0.7, 0.7, 0.7, 0.9, 0.9, 0.9]})
    effects, _ = experiment.factorial_effects(design, "Y", ["A"], bootstrap=0)
    assert effects["Effect"].iloc[0] == pytest.approx(0.2) and effects["p-value"].isna().all() and not effects["Significant @ alpha"].any()


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("alternative", ["two-sided", "less", "greater"])
def test_the_tests_of_the_statistics_screen_agree_with_the_density_of_t(seed, alternative):
    rng = np.random.default_rng(seed)
    x, y = rng.normal(5, 1, 7), rng.normal(5.4, 2, 7)

    def share(statistic, freedom):
        scale = math.exp(special.gammaln((freedom + 1) / 2) - special.gammaln(freedom / 2)) / math.sqrt(freedom * math.pi)
        below = 0.5 + integrate.quad(lambda t: scale * (1 + t * t / freedom) ** (-(freedom + 1) / 2), 0, statistic)[0]
        return {"two-sided": 2 * min(below, 1 - below), "less": below, "greater": 1 - below}[alternative]

    def spread(values):
        middle = math.fsum(values) / len(values)
        return middle, math.fsum((value - middle) ** 2 for value in values) / (len(values) - 1)

    middle, variance = spread(x)
    found = research.one_sample_t_test(x, 5.2, alternative)
    assert found["statistic"] == pytest.approx((middle - 5.2) / math.sqrt(variance / 7)) and found["p_value"] == pytest.approx(share(found["statistic"], 6), abs=1e-8)
    middle, variance = spread([one - two for one, two in zip(x, y)])
    found = research.paired_t_test(x, y, alternative)
    assert found["statistic"] == pytest.approx(middle / math.sqrt(variance / 7)) and found["p_value"] == pytest.approx(share(found["statistic"], 6), abs=1e-8)
    found = engines.run_welch_t_test(x.tolist(), y.tolist(), alternative=alternative)
    assert found["p_value"] == pytest.approx(share(found["t_statistic"], found["degrees_of_freedom"]), abs=1e-8)
    distances = {name: [abs(value - sorted(values)[3]) for value in values] for name, values in {"x": x.tolist(), "y": y.tolist()}.items()}
    anova = engines.run_one_way_anova(distances)
    found = research.levene_test([x, y])
    assert (found["statistic"], found["p_value"]) == (pytest.approx(anova["f_statistic"]), pytest.approx(anova["p_value"]))


def test_small_spread_on_large_numbers_is_real():
    result = engines.run_one_way_anova({"a": [1e12, 1e12 + 1, 1e12 + 2], "b": [1e12 + 5, 1e12 + 6, 1e12 + 7]})
    assert result["f_statistic"] == pytest.approx(37.5)


def test_one_absurd_reading_does_not_hide_the_others():
    readings = 50 + np.random.default_rng(1).normal(0, 1, 30)
    readings[5], readings[9] = 90, 1e20
    rows = [{"timestamp": f"2026-01-{day + 1:02d}", "value": value} for day, value in enumerate(readings)]
    found = engines.detect_equipment_anomalies(rows)
    assert {90, 1e20} <= set(found["anomaly_table"]["Value"])
    assert "median absolute deviation" in found["method"] and found["anomaly_count"] < 6


def test_blanks_around_a_name_make_no_new_group():
    frame = pd.DataFrame({"Shift": ["A"] * 6 + ["A "] * 6 + ["B"] * 12, "Result": ["ok"] * 6 + ["bad"] * 6 + ["ok", "bad"] * 6})
    found = research.chi_square_independence(frame, "Shift", "Result")
    assert (found["df"], found["n"], found["p_value"]) == (1, 24, pytest.approx(1))
    with pytest.raises(ValueError, match="two different names"):
        research.chi_square_independence(frame.assign(Shift="A"), "Shift", "Result")


def test_rows_that_are_not_used_are_counted():
    frame = pd.DataFrame({"G": ["a", "a", "b", "b", None, " ", "a", None], "V": [1, 2, 3, 5, 90, 95, "1,5", None]})
    assert research.rows_not_used(frame, ["V"], ["G"]) == 3
    assert quality.hypothesis_test(frame, "One-way ANOVA", 0.05, "V", "G")["rows_not_used"] == 3
    assert platform.one_way_anova(frame, "G", "V")["rows_not_used"] == 3


@pytest.mark.parametrize(("settings", "degree", "left_out", "kept"), [
    ([0, 1], 2, ["A^2"], ["A"]), ([-1, 1], 3, ["A^2", "A^3"], ["A"]), ([1, 2, 3], 3, ["A^3"], ["A", "A^2"])])
def test_powers_that_say_nothing_new_are_left_out_and_named(settings, degree, left_out, kept):
    a = np.array(settings * 6, dtype=float)
    y = 2 + 3 * a + np.random.default_rng(2).normal(0, 0.1, len(a))
    coefficients, metrics, _ = quality.regression_analysis(pd.DataFrame({"A": a, "Y": y}), "Y", ["A"], degree)
    assert metrics["terms_left_out"] == left_out and coefficients["Feature"].tolist()[1:] == kept


LONG = {"stats_ind_layout": 1}


@pytest.mark.parametrize(("test", "header", "rows", "choose", "said"), [
    ("One-Sample t-Test", "Team,Score", "a,0.1\n" * 3 + "b,0.1\n" * 3, {}, "All values are the same"),
    ("Independent Two-Sample t-Test", "Team,Score", "a,0.1\n" * 3 + "b,0.3\n" * 3, LONG, "zero estimated uncertainty"),
    ("Independent Two-Sample t-Test", "Team,Score", "a,1\na,2\nb,3\nb,5\n", {**LONG, "stats_ind_g2": "a"}, "two different groups"),
    ("Independent Two-Sample t-Test", "Team,Score", "a,1\na,2\nb,3\nb,5\n,90\n,95\n", LONG, "2 row(s)"),
    ("Paired t-Test", "Before,After", "0.3,0.2\n0.7,0.6\n1.1,1.0\n", {}, "zero variance"),
    ("Paired t-Test", "Before,After", "1,2\n3,5\n4,9\n5,\n", {}, "1 row(s)"),
    ("One-Sample t-Test", "Team,Score", "".join(f"a,{x + 0.1 - x!r}\n" for x in (1000.1, 1000.3, 1200.7, 985.4, 1100.9, 1033.3)), {}, "All values are the same"),
    ("Paired t-Test", "ID,State,Score", "1,x,1\n1,y,2\n2,x,3\n2,y,5\n5,x,4\n5,y,9\n3,x,7\n4,y,8\n", {"stats_paired_layout": 1, "stats_paired_target": "Score"}, "2 row(s) were not used, because the same ID"),
    ("Mann-Whitney U Test", "Team,Score", "a,1\na,2\nb,3\nb,5\n,90\n", LONG, "1 row(s)"),
    ("Kruskal-Wallis H-Test", "Team,Score", "a,1\na,2\nb,3\nb,5\n,90\n", {}, "1 row(s)"),
    ("Levene's Homogeneity Test", "Team,Score", "a,1.1\na,2.3\nb,3.3\nb,5.9\nc,4.1\nc,4.2\n", {}, "two values in a group"),
    ("Chi-Square Test of Independence", "Shift,Result", "A,ok\nA,ok\nA ,bad\nA ,bad\nB,ok\nB,bad\nB,ok\nB,bad\n,bad\n", {}, "1 row(s)"),
])
def test_the_statistics_screen_uses_the_guarded_tests(signed_in, test, header, rows, choose, said):
    at = signed_in("app.py", _shoir_requested_module="Statistical Hypothesis Testing", shoir_shell_section="RESEARCH")
    at.file_uploader(key="stats_upload").upload("runs.csv", (header + "\n" + rows).encode(), "text/csv").run()
    category = {"M": "Non-Parametric", "K": "Non-Parametric", "L": "Variance & Goodness", "C": "Variance & Goodness"}.get(test[0], "Parametric")
    at.selectbox(key="stats_category").set_value(category).run()
    at.selectbox(key="stats_test_type").set_value(test).run()
    for key, value in choose.items():
        if key.endswith("_layout"):
            at.radio(key=key).set_value(at.radio(key=key).options[value]).run()
        else:
            at.selectbox(key=key).set_value(value).run()
    at.button(key="stats_run").click().run()
    assert not at.exception and said in words(at), words(at)
    assert ("H₀" in words(at)) == ("row(s)" in said)


def test_no_screen_writes_to_the_key_of_a_button():
    """Streamlit refuses such a write, so the result of the button could never be shown."""
    fixed = {"button", "form_submit_button", "download_button", "file_uploader", "data_editor"}
    clashes = []
    for path in [*ROOT.glob("*.py"), *(ROOT / "pages").glob("*.py")]:
        widgets, written = set(), set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute) and node.func.attr in fixed:
                    widgets |= {item.value.value for item in node.keywords if item.arg == "key" and isinstance(item.value, ast.Constant)}
                if isinstance(node.func, ast.Name) and node.func.id == "_run_result" and isinstance(node.args[0], ast.Constant):
                    written.add(node.args[0].value)
            for target in node.targets if isinstance(node, ast.Assign) else []:
                owner = getattr(target, "value", None)
                if isinstance(owner, ast.Attribute) and owner.attr == "session_state":
                    written.add(target.attr if isinstance(target, ast.Attribute) else getattr(target.slice, "value", None))
        clashes += [f"{path.name}: {key}" for key in widgets & written if key]
    assert not clashes


def test_pairs_need_both_conditions():
    table = pd.DataFrame({"ID": ["a", "a ", "b", "b", "c", " ", None, "d"], "State": ["x", "y", "x", "y", "x", "x", "y", "z"], "Score": [1, 2, 3, 5, 9, 9, 9, 9]})
    pairs = research.paired_from_long(table, "Score", "ID", "State", "x", "y")
    assert pairs.to_numpy().tolist() == [[1, 2], [3, 5]] and pairs.attrs["without_partner"] == 1
    assert research.paired_from_long(table[table["State"] == "x"], "Score", "ID", "State", "x", "y").attrs["without_partner"] == 3


@pytest.mark.parametrize("kruskal", [False, True])
def test_ranks_do_not_depend_on_the_last_digit(kruskal):
    noisy, exact, other = [0.1 + 0.2] * 6, [0.3] * 6, [0.3] * 5 + [0.31]
    assert research.rank_test([noisy, other], kruskal=kruskal) == research.rank_test([exact, other], kruskal=kruskal)
    small = research.rank_test([[1e-6, 2e-6], [3e-6, 4e6]], kruskal=kruskal)
    assert small == research.rank_test([[1, 2], [3, 4]], kruskal=kruskal), "a small number beside a large one keeps its rank"
    assert research.rank_test([[1e12, 1e12 + 1], [1e12 + 2, 1e12 + 3]], kruskal=kruskal) == small


@pytest.mark.parametrize("seed", range(50))
def test_a_column_of_differences_holds_no_spread_of_its_own(seed):
    rng = np.random.default_rng(seed)
    first = rng.uniform(900, 1300, 6).round(1)
    column = (first + 0.1) - first
    with pytest.raises(ValueError, match="All values are the same"):
        research.one_sample_t_test(column, 0.2)
    with pytest.raises(ValueError):
        engines.run_welch_t_test(column.tolist(), ((first + 0.3) - first).tolist())


def test_a_calculated_column_from_excel_is_doubted_and_real_readings_are_not():
    from shoir_numbers import rounding_note

    excel = [0.100000000000023, 0.100000000000023, 0.0999999999999091, 0.100000000000023, 0.0999999999999091, 0.100000000000136]
    assert "rounding error" in rounding_note([excel]) and "rounding error" in rounding_note([[1, 2, 3], excel])
    for readings in ([0.1, 0.11, 0.12], [5.0, 5.0], [1000000000.0011, 1000000000.0012, 1000000000.05], [24.713551, 24.713552], [1767225600123, 1767225600124], [1e12 + 1, 1e12 + 2], []):
        assert rounding_note([readings]) == "", readings
    assert rounding_note([]) == ""
    # Steps of 0.1 between readings above a million, as Excel keeps them.
    large = [float(f"{b - a:.15g}") for a, b in ((1234567.8, 1234567.9), (1234567.4, 1234567.5), (1000000.1, 1000000.2))]
    assert len(set(large)) > 1 and rounding_note([large]), large
    assert rounding_note([[0.1] * 6, [0.100000000000023] * 6]), "each group is constant, and the two differ by rounding only"
    before, after = [1000.1, 1000.2, 1000.3], [1000.0, 1000.1, 1000.2]
    difference = [a - b for a, b in zip(before, after)]
    assert rounding_note([difference], [*before, *after])


def test_the_statistics_screen_doubts_a_calculated_column(signed_in):
    at = signed_in("app.py", _shoir_requested_module="Statistical Hypothesis Testing", shoir_shell_section="RESEARCH")
    rows = "a,0.100000000000023\na,0.0999999999999091\na,0.100000000000136\nb,0.2\nb,0.200000000000045\nb,0.199999999999818\n"
    at.file_uploader(key="stats_upload").upload("runs.csv", ("Team,Score\n" + rows).encode(), "text/csv").run()
    at.selectbox(key="stats_test_type").set_value("One-Way ANOVA").run()
    at.button(key="stats_run").click().run()
    assert not at.exception and "differ only in their last digits" in words(at), words(at)
