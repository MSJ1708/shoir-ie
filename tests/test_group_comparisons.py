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
