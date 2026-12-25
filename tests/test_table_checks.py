"""Tables with nested values must not crash the data checks shown beside every module."""
from __future__ import annotations

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from shoir_table_checks import duplicated_rows

NESTED = pd.DataFrame({"id": [1, 1, 2], "payload": [{"t": [1, 2]}, {"t": [1, 2]}, {"t": [1, 2]}]})


def test_repeated_rows_are_found_with_and_without_nested_values():
    assert duplicated_rows(NESTED).tolist() == [False, True, False]
    plain = pd.DataFrame({"a": [1, 1, None, None], "b": ["x", "x", "y", "y"]})
    assert duplicated_rows(plain).tolist() == plain.duplicated().tolist() == [False, True, False, True]
    same_name = pd.DataFrame([[1, [2]], [1, [2]]], columns=["a", "a"])
    assert duplicated_rows(same_name).tolist() == [False, True]
    assert NESTED["payload"].map(type).eq(dict).all(), "the user's table is not changed"


@pytest.mark.parametrize("module, function, key", [
    ("shoir_universal_engine", "data_readiness", "duplicate_rows"),
])
def test_readiness_panel_accepts_nested_values(module, function, key):
    result = getattr(__import__(module), function)(NESTED)
    assert result[key] == 1 and result["rows"] == 3


@pytest.mark.parametrize("frame", [
    None,
    NESTED,
    pd.DataFrame({"a": [None, None, 1.0]}),
], ids=["no data", "repeated rows", "missing values"])
def test_inspector_shows_its_warnings(frame):
    """It used to stop with a NameError exactly when there was something to warn about."""
    def page():
        import streamlit as st

        from shoir_application_shell import render_inspector

        render_inspector("MILP Solvers", "tenant-a", "Starter Tier")
        st.write("reached the end")

    at = AppTest.from_function(page)
    if frame is not None:
        at.session_state["active_table"] = frame
    at.run()
    assert not at.exception
    assert at.warning and at.markdown[-1].value == "reached the end"


def test_every_readiness_figure_is_the_same_for_the_same_table():
    """Three screens gave 81.9, 62.5 and 62.5 for this table, with weights that nothing explained."""
    table = pd.DataFrame({"Asset": ["A1", "A1", "A2", "A3"], "Qty": [10, 10, None, 20]})
    # 7 of 8 cells are filled and 3 of 4 rows do not repeat: 7/8 x 3/4 = 65.625%.
    scores = {
        (module, name): getattr(__import__(module), name)(table)["score"]
        for module, name in (("shoir_application_shell", "data_readiness"), ("shoir_universal_engine", "data_readiness"), ("shoir_performance", "quick_readiness"))
    }
    assert all(abs(score - 65.625) <= 0.05 for score in scores.values()), scores
    for empty in (pd.DataFrame(), pd.DataFrame(columns=["a"]), pd.DataFrame(index=[0, 1])):
        assert {round(getattr(__import__(module), name)(empty)["score"], 1) for module, name in scores} == {0.0}


def test_a_large_table_with_a_repeated_column_name_is_not_ready():
    table = pd.DataFrame([[i, i] for i in range(10)], columns=["a", "a"])
    from shoir_performance import quick_readiness
    from shoir_universal_engine import data_readiness

    assert quick_readiness(table)["ready"] is False and data_readiness(table)["ready"] is False


def test_repeated_rows_count_the_same_in_a_large_table():
    from shoir_performance import quick_readiness
    from shoir_universal_engine import data_readiness

    table = pd.DataFrame({"x": [number // 2 for number in range(60_000)]})
    assert quick_readiness(table)["score"] == data_readiness(table)["score"] == 50.0 and quick_readiness(table)["ready"] is False


def test_a_large_table_with_lists_is_checked_quickly():
    import time

    for value in (lambda number: [number], lambda number: (number, [number])):
        table = pd.DataFrame({"x": [value(number) for number in [*range(40_000), 7]], "y": 1})
        begun = time.perf_counter()
        assert int(duplicated_rows(table).sum()) == 1 and time.perf_counter() - begun < 5
    assert duplicated_rows(pd.DataFrame({"x": [(1, [2]), (1, [2])]})).tolist() == [False, True]
