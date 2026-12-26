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
