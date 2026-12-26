"""A formula cannot keep the app busy or fill its memory. One process serves every customer."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from shoir_industrial_workbook import _arithmetic, _evaluate_row_expression, evaluate_workbook_formulas
from test_search_patterns import seconds


def last(formulas, table=None):
    table = pd.DataFrame({"A": [0.0] * 60, "B": ["a"] * 60}).astype(object) if table is None else table
    result = {}
    assert seconds(lambda: result.update(audit=evaluate_workbook_formulas({"S": table}, {"S": formulas})[1])) < 1
    row = result["audit"].iloc[-1]
    return row["Status"], row["Detail"]


@pytest.mark.parametrize("formula", ["9^99999999", "99^(9^9)", "99999999999^9999999"])
def test_a_huge_power_is_an_error_and_not_a_long_wait(formula):
    assert last({"A1": "=" + formula})[0] == "Error"

    def row():
        with pytest.raises((ValueError, OverflowError)):
            _evaluate_row_expression(formula, {})

    assert seconds(row) < 1


def test_cells_that_double_each_other():
    chain = {f"A{i}": f"=A{i - 1}+A{i - 1}" for i in range(2, 50)}
    assert last({"A1": "=1", **chain}) == ("Calculated", str(2 ** 48))
    assert "longer than a cell" in last({"A1": "=B1", **chain})[1]
    assert "too large" in last({"A1": "=3", **{f"A{i}": f"=A{i - 1}*A{i - 1}" for i in range(2, 50)}})[1]


def test_a_circle_is_told_also_inside_iferror():
    circle = {"A50": "=IFERROR(A1,0)", **{f"A{i}": f"=IFERROR(A{i + 1},0)+IFERROR(A{i + 1},0)" for i in range(1, 50)}}
    assert "Circular" in last(circle)[1]
    assert last({"A2": "=1/0", "A1": "=IFERROR(A2,7)"}) == ("Calculated", "7")


def test_a_range_far_outside_the_sheet():
    assert last({"A1": "=SUM(B1:XFD99999999)"})[0] == "Calculated"
    assert last({"A1": "=SUM(A2:A999999999)"}) == ("Calculated", "0.0")


def test_ordinary_results_stay_and_stored_numbers_do_not_turn_over():
    import ast

    for formula, result in {"2^3": "8", "2^0.5": str(2 ** 0.5), "7*6": "42", "7%4": "3", "2^-1": "0.5", "-2^2": "4"}.items():
        assert last({"A1": "=" + formula}) == ("Calculated", result)
    assert _arithmetic(ast.Mult(), np.int64(2 ** 62), np.int64(4)) == 2 ** 64
    assert "no real result" in last({"A1": "=(-8)^0.5"})[1] and "needs numbers" in last({"A1": "=B1*999999999"})[1]


def test_a_long_chain_gives_the_same_result_in_every_order():
    table = pd.DataFrame({"A": [1.0] * 1_000, "B": [1.0] * 1_000}).astype(object)
    chain = {f"A{i}": f"=A{i - 1}+B{i}" for i in range(2, 1_001)}
    result = {}

    def both():
        result["down"] = evaluate_workbook_formulas({"S": table}, {"S": chain})
        result["up"] = evaluate_workbook_formulas({"S": table}, {"S": dict(reversed(chain.items()))})

    assert seconds(both) < 1.8
    for frames, audit in result.values():
        assert set(audit["Status"]) == {"Calculated"}
        assert frames["S"]["A"].tolist() == [float(i) for i in range(1, 1_001)]
    fallback = {"B1": "=IFERROR(A1000,0)", **dict(reversed(chain.items()))}
    assert evaluate_workbook_formulas({"S": table}, {"S": fallback})[0]["S"]["B"].iloc[0] == 1_000.0


def test_long_iferror_chains_and_circles_end():
    table = pd.DataFrame({"A": [1.0] * 400}).astype(object)
    ladder = {f"A{i}": f"=IFERROR(A{i + 1},A{i + 1})" for i in range(1, 400)}
    assert last(ladder, table) == ("Calculated", "1.0")
    assert last({**ladder, "A400": "=IFERROR(A1,0)"}, table)[0] == "Error"


def test_a_cell_holds_one_value_and_not_tables_in_tables():
    nested = {"A1": "=(1,1)", **{f"A{i}": f"=(A{i - 1},A{i - 1})" for i in range(2, 40)}}
    assert "does not fit in one cell" in last(nested)[1]
    assert last({"A1": "=B1:B3"}) == ("Calculated", "['a', 'a', 'a']")
    assert last({"A1": "=FORECAST_DEMAND(B1:B3,2)"}, pd.DataFrame({"A": [0.0] * 3, "B": [1.0, 2.0, 3.0]}).astype(object))[0] == "Calculated"


def test_a_formula_with_very_many_references():
    many = "=" + "+".join(["B1"] * 5_000)
    assert last({"A1": many})[0] == "Error"  # Nested too deeply for Python, and told as an error at once.
    assert last({"A1": "=SUM(" + ",".join(["A2"] * 2_000) + ")"}) == ("Calculated", "0.0")
    assert "longer than 8,192" in last({"A1": "=SUM(" + ",".join(["A2"] * 20_000) + ")"})[1]


def test_a_pivot_that_would_fill_the_memory_is_refused():
    from shoir_adoption_engine import industrial_pivot
    from shoir_universal_engine import pivot_table

    table = pd.DataFrame({"a": range(3_000), "b": range(3_000), "v": 1.0})
    with pytest.raises(ValueError, match="9,000,000 cells"):
        industrial_pivot(table, "a", "b", "v")
    with pytest.raises(ValueError, match="9,000,000 cells"):
        pivot_table(table, ["a", "b"], ["v"])
    assert len(industrial_pivot(table.head(20), "a", "b", "v")) == 20


def test_a_branch_that_is_not_used_makes_no_circle_in_any_order():
    """On paper A1 needs A200 and A200 needs A1. The condition decides that it does not."""
    table = pd.DataFrame({"A": [0.0] * 200, "B": [1.0] * 200}).astype(object)
    chain = [("A1", "=IF(B1>0,0,A200)"), *((f"A{k}", f"=A{k - 1}+1") for k in range(2, 201))]
    for order in (chain, chain[::-1], chain[90:] + chain[:90]):
        frames, audit = evaluate_workbook_formulas({"S": table}, {"S": dict(order)})
        assert set(audit["Status"]) == {"Calculated"}
        assert frames["S"]["A"].tolist() == list(range(200))


def test_many_wide_ranges_take_little_time_and_memory():
    import tracemalloc

    table = pd.DataFrame({"A": [1.0] * 1_000, "B": [1.0] * 1_000, "C": [0.0] * 1_000}).astype(object)
    sums = {"C1": "=SUM(B1:B1000)", **{f"B{k}": f"=SUM(B$1:B{k - 1})/1000" for k in range(2, 1_001)}}
    assert seconds(lambda: evaluate_workbook_formulas({"S": table}, {"S": sums})) < 1.8
    tracemalloc.start()
    evaluate_workbook_formulas({"S": table}, {"S": sums})
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 30_000_000


def test_a_formula_reads_the_result_of_a_cell_in_a_range_on_another_sheet():
    sheets = {"S": pd.DataFrame({"A": [0.0, 5.0]}).astype(object), "Data": pd.DataFrame({"A": [1.0, 2.0, None], "B": [0.0, 0.0, 0.0]}).astype(object)}
    formulas = {"S": {"A1": "=SUM(Data!A1:B3)+COUNT(Data!A1:A3)"}, "Data": {"B1": "=S!A2*10"}}
    assert evaluate_workbook_formulas(sheets, formulas)[0]["S"]["A"].iloc[0] == 55.0


@pytest.mark.parametrize("total", ["=SUM(A1:A3000)/SUM(B1:B3000)", "=(SUM(A1:A3000)-SUM(A1:A3000)/2)/SUM(B1:B3000)", "=SUM(A1:A3000)/SUM(" + ",".join(f"B{k}" for k in range(1, 1_001)) + ")"])
def test_a_waiting_formula_keeps_what_it_has(total):
    """Every cell of B is unknown when the total asks for it. The other parts of the total are not calculated 3,000 times."""
    table = pd.DataFrame({"A": [2.0] * 3_000, "B": [0.0] * 3_000, "C": [0.0] * 3_000}).astype(object)
    formulas = {**{f"B{k}": f"=A{k}*2" for k in range(1, 3_001)}, "C1": total}
    assert seconds(lambda: evaluate_workbook_formulas({"S": table}, {"S": formulas})) < 1.5
