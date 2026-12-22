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
