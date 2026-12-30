"""Reference values recomputed from the data in exact arithmetic (REQ-012, V7-103, V7-200, FU-5, FU-10).

The Longley, AIAG and NIOSH numbers in the other tests were typed from documents that are not in the repository. Here each one is
worked out again from the data, with ``fractions.Fraction`` (no rounding, no numpy, no SciPy and none of the product's code), and
compared with the typed value and with the product. A typing error in the data or in the typed answer cannot survive both.

What this does not show: that the data are the published data (the NIST and AIAG documents were not available, only the
agreement of two separately typed sets of numbers), and the NIOSH frequency table, which is a lookup and has nothing to
recompute: it is still typed and not compared with the NIOSH document. For Longley there is one more check: the data and the
certified values are also compared with the copy that statsmodels publishes, which is closer to NIST but is not NIST.
"""
from __future__ import annotations

import math
from decimal import Decimal, localcontext
from fractions import Fraction

import pytest

import shoir_app_calculations as calc
from test_app_calculations import LONGLEY_X, LONGLEY_Y
from test_engineering_calculation_corrections import AIAG, aiag_study


def exact(value) -> Fraction:
    """A number as the decimal it was typed as (0.29 is 29/100, not the nearest float)."""
    return Fraction(str(value))


def square_root(value: Fraction) -> float:
    with localcontext() as context:
        context.prec = 60
        return float((Decimal(value.numerator) / Decimal(value.denominator)).sqrt())


def inverse(matrix: list[list[Fraction]]) -> list[list[Fraction]]:
    """Gauss-Jordan on [A | I], row swaps only to find a pivot; every step is exact."""
    n = len(matrix)
    work = [row[:] + [Fraction(int(i == j)) for j in range(n)] for i, row in enumerate(matrix)]
    for column in range(n):
        pivot = next(r for r in range(column, n) if work[r][column] != 0)
        work[column], work[pivot] = work[pivot], work[column]
        scale = work[column][column]
        work[column] = [v / scale for v in work[column]]
        for r in range(n):
            if r != column and work[r][column] != 0:
                factor = work[r][column]
                work[r] = [v - factor * w for v, w in zip(work[r], work[column])]
    return [row[n:] for row in work]


def exact_ols(columns: list[list[Fraction]], y: list[Fraction]) -> dict:
    n = len(y)
    design = [[Fraction(1)] * n] + columns
    p = len(design)
    xtx = [[sum(a * b for a, b in zip(design[i], design[j])) for j in range(p)] for i in range(p)]
    xty = [sum(a * b for a, b in zip(design[i], y)) for i in range(p)]
    inv = inverse(xtx)
    beta = [sum(inv[i][j] * xty[j] for j in range(p)) for i in range(p)]
    fitted = [sum(beta[j] * design[j][r] for j in range(p)) for r in range(n)]
    sse = sum((a - b) ** 2 for a, b in zip(y, fitted))
    mean = sum(y) / n
    sst = sum((a - mean) ** 2 for a in y)
    df = n - p
    s2 = sse / df
    return {
        "beta": [float(b) for b in beta],
        "se": [square_root(s2 * inv[i][i]) for i in range(p)],
        "residual_sd": square_root(s2),
        "r_squared": float(1 - sse / sst),
        "f": float(((sst - sse) / (p - 1)) / s2),
    }


# ---------------------------------------------------------------------------------------------------- Longley

# Copied from tests/test_app_calculations.py::test_regression_reproduces_the_nist_longley_values (typed there from the NIST page).
TYPED_LONGLEY = {
    "beta": [-3482258.63459582, 15.0618722713733, -0.0358191792925910, -2.02022980381683, -1.03322686717359, -0.0511041056535807, 1829.15146461355],
    "se": [890420.383607373, 84.9149257747669, 0.0334910077722432, 0.488399681651699, 0.214274163161675, 0.226073200069370, 455.478499142212],
    "residual_sd": 304.854073561965,
    "r_squared": 0.995479004577296,
    "f": 330.285339234588,
}


@pytest.fixture(scope="module")
def longley():
    columns = [[exact(v) for v in LONGLEY_X[name]] for name in LONGLEY_X.columns]
    return exact_ols(columns, [exact(v) for v in LONGLEY_Y])


def test_the_typed_longley_values_are_the_exact_solution_of_the_typed_data(longley):
    assert longley["beta"] == pytest.approx(TYPED_LONGLEY["beta"], rel=1e-12)
    assert longley["se"] == pytest.approx(TYPED_LONGLEY["se"], rel=1e-12)
    assert longley["residual_sd"] == pytest.approx(TYPED_LONGLEY["residual_sd"], rel=1e-12)
    assert longley["r_squared"] == pytest.approx(TYPED_LONGLEY["r_squared"], rel=1e-12)
    assert longley["f"] == pytest.approx(TYPED_LONGLEY["f"], rel=1e-12)


def test_the_product_regression_agrees_with_the_exact_solution_of_longley(longley):
    fit = calc.ordinary_least_squares(LONGLEY_X, LONGLEY_Y)
    table = fit["coefficients"]
    assert table["Coefficient"].tolist() == pytest.approx(longley["beta"], rel=1e-8)
    assert table["Std Error"].tolist() == pytest.approx(longley["se"], rel=1e-8)
    assert fit["residual_sd"] == pytest.approx(longley["residual_sd"], rel=1e-9)
    assert fit["r_squared"] == pytest.approx(longley["r_squared"], rel=1e-11)
    assert fit["f_statistic"] == pytest.approx(longley["f"], rel=1e-8)


# A second copy of the same data and certified values, typed by other people: statsmodels 0.15.0 (BSD-3-Clause), the file
# statsmodels/datasets/longley/longley.csv (its data.py says "This is public domain.") and class Longley in
# statsmodels/regression/tests/results/results_regression.py, which says its values were obtained from NIST. Read out of the
# published wheel on 2026-12-30. It is a second-hand copy, not the NIST page.
# Columns: total employed, deflator, GNP, unemployed, armed forces, population, year.
SECOND_COPY_ROWS = """
60323,83,234289,2356,1590,107608,1947     61122,88.5,259426,2325,1456,108632,1948   60171,88.2,258054,3682,1616,109773,1949
61187,89.5,284599,3351,1650,110929,1950   63221,96.2,328975,2099,3099,112075,1951   63639,98.1,346999,1932,3594,113270,1952
64989,99,365385,1870,3547,115094,1953     63761,100,363112,3578,3350,116219,1954    66019,101.2,397469,2904,3048,117388,1955
67857,104.6,419180,2822,2857,118734,1956  68169,108.4,442769,2936,2798,120445,1957  66513,110.8,444546,4681,2637,121950,1958
68655,112.6,482704,3813,2552,123366,1959  69564,114.2,502601,3931,2514,125368,1960  69331,115.7,518173,4806,2572,127852,1961
70551,116.9,554894,4007,2827,130081,1962
"""
# In the order of that file the constant comes last.
SECOND_COPY_BETA = (15.0618722713733, -0.358191792925910e-01, -2.02022980381683, -1.03322686717359, -0.511041056535807e-01,
                    1829.15146461355, -3482258.63459582)
SECOND_COPY_SE = (84.9149257747669, 0.334910077722432e-01, 0.488399681651699, 0.214274163161675, 0.226073200069370,
                  455.478499142212, 890420.383607373)


def test_the_typed_longley_data_and_certified_values_match_a_second_copy():
    rows = [[float(v) for v in line.split(",")] for line in SECOND_COPY_ROWS.split()]
    assert [row[0] for row in rows] == LONGLEY_Y
    assert [row[1:] for row in rows] == LONGLEY_X.astype(float).to_numpy().tolist()
    assert TYPED_LONGLEY["beta"] == [SECOND_COPY_BETA[-1], *SECOND_COPY_BETA[:-1]]
    assert TYPED_LONGLEY["se"] == [SECOND_COPY_SE[-1], *SECOND_COPY_SE[:-1]]
    assert (TYPED_LONGLEY["r_squared"], TYPED_LONGLEY["f"]) == (0.995479004577296, 330.285339234588)
    assert math.sqrt(92936.0061673238) == pytest.approx(TYPED_LONGLEY["residual_sd"], rel=1e-12)  # its residual variance


def test_one_typing_error_in_the_data_would_be_seen(longley):
    """The control: a single digit changed in the data moves the exact answer far outside the typed one."""
    columns = [[exact(v) for v in LONGLEY_X[name]] for name in LONGLEY_X.columns]
    columns[1][0] += 1  # gnp of 1947: 234289 -> 234290
    moved = exact_ols(columns, [exact(v) for v in LONGLEY_Y])["beta"]
    assert moved != pytest.approx(TYPED_LONGLEY["beta"], rel=1e-9)


# ---------------------------------------------------------------------------------------------------- AIAG gage study

OPERATORS, PARTS, TRIALS = 3, 10, 3
# The published ANOVA table, as typed in tests/test_engineering_calculation_corrections.py: Part, Operator, Part x Operator, Error.
TYPED_AIAG_SS = [88.3619, 3.1673, 0.3590, 2.7589]
TYPED_AIAG_DF = [9, 2, 18, 60]


def aiag_anova() -> dict:
    """Two-way crossed ANOVA by the textbook sums of squares: C = T^2/N, then totals of parts, operators and cells."""
    y = {(o, p, t): exact(v) for o, trials in AIAG.items() for t, row in enumerate(trials) for p, v in enumerate(row)}
    n = len(y)
    correction = sum(y.values()) ** 2 / n
    total = sum(v * v for v in y.values()) - correction
    part = sum(sum(y[(o, p, t)] for o in AIAG for t in range(TRIALS)) ** 2 for p in range(PARTS)) / (OPERATORS * TRIALS) - correction
    oper = sum(sum(y[(o, p, t)] for p in range(PARTS) for t in range(TRIALS)) ** 2 for o in AIAG) / (PARTS * TRIALS) - correction
    cells = sum(sum(y[(o, p, t)] for t in range(TRIALS)) ** 2 for o in AIAG for p in range(PARTS)) / TRIALS - correction
    return {"part": part, "operator": oper, "interaction": cells - part - oper, "error": total - cells, "n": n}


def test_the_typed_aiag_table_is_the_exact_anova_of_the_typed_data():
    ss = aiag_anova()
    assert ss["n"] == PARTS * OPERATORS * TRIALS == 90
    got = [ss["part"], ss["operator"], ss["interaction"], ss["error"]]
    assert [round(float(v), 4) for v in got] == TYPED_AIAG_SS
    assert [PARTS - 1, OPERATORS - 1, (PARTS - 1) * (OPERATORS - 1), PARTS * OPERATORS * (TRIALS - 1)] == TYPED_AIAG_DF


def exact_gage_results() -> dict:
    ss = aiag_anova()
    ms_part, ms_oper = ss["part"] / 9, ss["operator"] / 2
    ms_inter, ms_error = ss["interaction"] / 18, ss["error"] / 60
    repeatability = ms_error
    interaction = max(Fraction(0), (ms_inter - ms_error) / TRIALS)
    operator = max(Fraction(0), (ms_oper - ms_inter) / (PARTS * TRIALS))
    part = max(Fraction(0), (ms_part - ms_inter) / (OPERATORS * TRIALS))
    grr = repeatability + operator + interaction
    total = grr + part
    return {
        "%GRR": 100 * square_root(grr / total),
        "%Contribution": float(100 * grr / total),
        "%Part": 100 * square_root(part / total),
        "ndc": math.floor(1.41 * square_root(part / grr)),
        "interaction_floored": interaction == 0,
    }


def test_both_product_gage_functions_agree_with_the_exact_variance_components():
    from industrial_platform import gage_rr
    from industrial_platform_excellence import gage_rr_extended

    expected = exact_gage_results()
    assert expected["interaction_floored"] is True  # MS(part x operator) < MS(error) in this study, so the term is 0
    for function in (gage_rr, gage_rr_extended):
        result = function(aiag_study())
        assert result["%GRR"] == pytest.approx(expected["%GRR"], rel=1e-9)
        assert result["%Contribution"] == pytest.approx(expected["%Contribution"], rel=1e-9)
        assert result["ndc"] == expected["ndc"]
    assert round(expected["%GRR"], 2) == 28.75  # the figure that tests/test_engineering_calculation_corrections.py states


# ---------------------------------------------------------------------------------------------------- NIOSH lifting

NIOSH_VERTICAL_BOUNDARY_CM = Fraction("76.2")  # 30 inches


def niosh_case(**changes):
    from shoir_ergonomics import calculate_rnle_lifting_index

    inputs = dict(
        load_kg=10.0, horizontal_origin_cm=30.0, horizontal_destination_cm=30.0, vertical_origin_cm=50.0, vertical_destination_cm=100.0,
        asymmetry_origin_degrees=0.0, asymmetry_destination_degrees=0.0, frequency_lifts_per_minute=1.0, duration_hours=1.0,
        coupling_quality_origin="Good", coupling_quality_destination="Good", applicability_confirmed=True,
    )
    inputs.update(changes)
    return calculate_rnle_lifting_index(**inputs)


def exact_endpoint(horizontal, vertical, travel, angle, coupling, frequency_multiplier) -> Fraction:
    """RWL = 23 kg x HM x VM x DM x AM x FM x CM from the published equations (metric form, 1994 revision)."""
    h, v, d, a = exact(horizontal), exact(vertical), exact(travel), exact(angle)
    hm = Fraction(1) if h <= 25 else Fraction(25) / h
    vm = 1 - Fraction(3, 1000) * abs(v - 75)
    dm = min(Fraction(1), Fraction("0.82") + Fraction("4.5") / max(Fraction(25), d))
    am = 1 - Fraction(32, 10000) * a
    cm = {"good": Fraction(1), "poor": Fraction("0.90"), "fair": Fraction("0.95") if v < NIOSH_VERTICAL_BOUNDARY_CM else Fraction(1)}[coupling]
    return 23 * hm * vm * dm * am * exact(frequency_multiplier) * cm


CASES = [
    dict(),
    dict(horizontal_origin_cm=20.0, horizontal_destination_cm=25.0, vertical_origin_cm=75.0, vertical_destination_cm=75.0),
    dict(horizontal_origin_cm=63.0, horizontal_destination_cm=40.0, vertical_origin_cm=0.0, vertical_destination_cm=175.0),
    dict(vertical_origin_cm=30.0, vertical_destination_cm=76.1, coupling_quality_origin="Fair", coupling_quality_destination="Fair"),
    dict(vertical_origin_cm=76.2, vertical_destination_cm=76.2, coupling_quality_origin="Fair", coupling_quality_destination="Poor"),
    dict(vertical_origin_cm=76.19, vertical_destination_cm=120.0, coupling_quality_origin="Fair", coupling_quality_destination="Fair"),
    dict(asymmetry_origin_degrees=90.0, asymmetry_destination_degrees=135.0, horizontal_origin_cm=45.5),
    dict(vertical_origin_cm=10.0, vertical_destination_cm=20.0, horizontal_destination_cm=62.9, asymmetry_destination_degrees=44.0),
    dict(horizontal_origin_cm=24.5, horizontal_destination_cm=24.99),  # under 25 cm the horizontal multiplier is 1, not 25/H
    dict(vertical_origin_cm=0.0, vertical_destination_cm=175.0, horizontal_origin_cm=25.0, horizontal_destination_cm=25.0, frequency_lifts_per_minute=0.2),
]


@pytest.mark.parametrize("changes", CASES)
def test_the_lifting_limit_is_the_product_of_the_published_multipliers(changes):
    result = niosh_case(**changes)
    inputs = dict(
        horizontal_origin_cm=30.0, horizontal_destination_cm=30.0, vertical_origin_cm=50.0, vertical_destination_cm=100.0,
        asymmetry_origin_degrees=0.0, asymmetry_destination_degrees=0.0,
        coupling_quality_origin="Good", coupling_quality_destination="Good",
    )
    inputs.update({k: v for k, v in changes.items() if k in inputs})
    travel = abs(Fraction(str(inputs["vertical_destination_cm"])) - Fraction(str(inputs["vertical_origin_cm"])))
    fm = result["frequency_multiplier"]
    assert 0 < fm <= 1
    expected = {}
    for endpoint in ("origin", "destination"):
        expected[endpoint] = exact_endpoint(
            inputs[f"horizontal_{endpoint}_cm"], inputs[f"vertical_{endpoint}_cm"], travel,
            inputs[f"asymmetry_{endpoint}_degrees"], inputs[f"coupling_quality_{endpoint}"].lower(), fm,
        )
        assert result["endpoint_results"][endpoint]["recommended_weight_limit_kg"] == pytest.approx(float(expected[endpoint]), rel=1e-12)
    limiting = min(expected, key=expected.get)
    assert result["limiting_endpoint"] == limiting
    assert result["recommended_weight_limit_kg"] == pytest.approx(float(expected[limiting]), rel=1e-12)
    assert result["lifting_index"] == pytest.approx(10.0 / float(expected[limiting]), rel=1e-12)


def test_the_load_changes_the_index_and_never_the_limit():
    low, high = niosh_case(load_kg=5.0), niosh_case(load_kg=20.0)
    assert low["recommended_weight_limit_kg"] == high["recommended_weight_limit_kg"]
    assert high["lifting_index"] == pytest.approx(4 * low["lifting_index"], rel=1e-12)


def test_the_limit_never_rises_when_the_hand_moves_out_or_the_twist_grows():
    limits = [niosh_case(horizontal_origin_cm=h, horizontal_destination_cm=h)["recommended_weight_limit_kg"] for h in range(25, 64, 2)]
    assert all(a > b for a, b in zip(limits, limits[1:]))
    twist = [niosh_case(asymmetry_origin_degrees=a, asymmetry_destination_degrees=a)["recommended_weight_limit_kg"] for a in range(0, 136, 15)]
    assert all(a > b for a, b in zip(twist, twist[1:]))


@pytest.mark.parametrize("changes", [
    dict(horizontal_origin_cm=63.0001), dict(horizontal_destination_cm=-0.1),
    dict(vertical_origin_cm=175.0001), dict(vertical_destination_cm=-1.0),
    dict(asymmetry_origin_degrees=135.0001), dict(asymmetry_destination_degrees=-1.0),
    dict(frequency_lifts_per_minute=15.0001), dict(frequency_lifts_per_minute=0.0),
    dict(duration_hours=8.0001), dict(duration_hours=0.0),
    dict(load_kg=0.0), dict(load_kg=float("nan")), dict(load_kg=float("inf")), dict(horizontal_origin_cm=float("nan")),
    dict(applicability_confirmed=False), dict(coupling_quality_origin="Excellent"),
])
def test_an_input_outside_the_published_limits_gives_a_message_and_no_number(changes):
    with pytest.raises(ValueError):
        niosh_case(**changes)


def test_the_coupling_multiplier_changes_at_30_inches_not_at_75_cm():
    below = niosh_case(vertical_origin_cm=76.19, vertical_destination_cm=76.19, coupling_quality_origin="Fair", coupling_quality_destination="Good")
    at = niosh_case(vertical_origin_cm=76.2, vertical_destination_cm=76.2, coupling_quality_origin="Fair", coupling_quality_destination="Good")
    assert below["endpoint_results"]["origin"]["coupling_multiplier"] == 0.95
    assert at["endpoint_results"]["origin"]["coupling_multiplier"] == 1.0


# The next three tests check which column and which rows of the frequency table the product reads. The cells themselves are
# the product's table (shoir_ergonomics._FREQUENCY_ROWS), not an independent copy: a qualified reviewer still has to compare
# that table with NIOSH 94-110 Table 5 (open item). Cells used: at 13 lifts a minute for up to 1 hour the table has 0.00 below
# 30 inches and 0.34 from 30 inches; at 11 lifts a minute for 1 to 2 hours it has 0.00 and 0.23.
@pytest.mark.parametrize("vertical_cm", [75.0, 75.5, 76.19])
@pytest.mark.parametrize("rate, hours", [(13.0, 1.0), (11.0, 1.5)])
def test_below_30_inches_the_frequency_column_for_low_lifts_is_read_and_a_zero_cell_gives_a_message(vertical_cm, rate, hours):
    with pytest.raises(ValueError, match="multiplier is zero"):
        niosh_case(frequency_lifts_per_minute=rate, duration_hours=hours, vertical_origin_cm=vertical_cm, vertical_destination_cm=vertical_cm)


@pytest.mark.parametrize("vertical_cm", [76.2, 76.21, 100.0])
@pytest.mark.parametrize("rate, hours, cell", [(13.0, 1.0, 0.34), (11.0, 1.5, 0.23)])
def test_from_30_inches_the_other_frequency_column_is_read(vertical_cm, rate, hours, cell):
    result = niosh_case(frequency_lifts_per_minute=rate, duration_hours=hours, vertical_origin_cm=vertical_cm, vertical_destination_cm=vertical_cm)
    assert result["frequency_multiplier"] == cell


@pytest.mark.parametrize("hours, cell", [(0.5, 0.52), (1.0, 0.52), (1.01, 0.30), (2.0, 0.30), (2.01, 0.15), (8.0, 0.15)])
def test_the_duration_column_changes_after_1_and_after_2_hours(hours, cell):
    """9 lifts a minute at 100 cm (30 inches or more): the table has 0.52, 0.30 and 0.15 for the three durations."""
    assert niosh_case(frequency_lifts_per_minute=9.0, duration_hours=hours, vertical_origin_cm=100.0, vertical_destination_cm=100.0)["frequency_multiplier"] == cell


@pytest.mark.parametrize(
    "rate, hours, expected",
    [
        (10.5, 1.0, 0.43),    # between 10 (0.45) and 11 (0.41): halfway, (0.45 + 0.41) / 2
        (2.5, 8.0, 0.60),     # between 2 (0.65) and 3 (0.55): halfway
        (1.25, 1.0, 0.9325),  # between 1 (0.94) and 2 (0.91): 0.94 + 0.25 x (0.91 - 0.94)
    ],
)
def test_between_two_table_rows_the_frequency_multiplier_is_read_along_a_straight_line(rate, hours, expected):
    result = niosh_case(frequency_lifts_per_minute=rate, duration_hours=hours, vertical_origin_cm=100.0, vertical_destination_cm=100.0)
    assert result["frequency_multiplier"] == pytest.approx(expected, abs=1e-12)
