"""Tables that name the same machines, products or orders are compared by the shared data dictionary."""
from __future__ import annotations

import pandas as pd

from shoir_data_dictionary import links_between

MACHINES = pd.DataFrame({"Machine": ["M1", "M2", "7"], "Hall": ["A", "A", "B"]})
ORDERS = pd.DataFrame({"Work Center": ["M1", "m2 ", None, "M9", "M9", 7], "Hours": range(6)}, dtype=object)


def test_rows_that_name_an_unknown_machine_are_found():
    before = ORDERS.copy(deep=True)
    links, left_out = links_between({"Machines": MACHINES, "Orders": ORDERS})
    row = links.iloc[0].to_dict()
    assert len(links) == 1 and left_out == []
    assert (row["Field"], row["List"], row["Used in"]) == ("machine", "Machines · Machine", "Orders · Work Center")
    assert (row["Rows"], row["Blank"], row["Rows not in the list"], row["Values not in the list"], row["Only spelling differs"]) == (6, 1, 3, 2, 1)
    assert "M9" in row["Examples"]
    pd.testing.assert_frame_equal(ORDERS, before)


def test_nothing_is_guessed_without_a_list_or_with_two_columns():
    twice = pd.DataFrame({"Machine": ["M1", "M1"]})
    links, left_out = links_between({"A": twice, "B": twice})
    assert links.empty and "no table names each one exactly once" in left_out[0]
    links, left_out = links_between({"A": pd.DataFrame({"Machine": ["M1"], "Asset": ["X"]}), "B": MACHINES})
    assert links.empty and "2 columns look like machine" in left_out[0]
    assert links_between({"A": MACHINES, "B": pd.DataFrame(), "C": pd.DataFrame({"Hours": [1]})})[0].empty


def test_two_lists_are_compared_both_ways():
    links, _ = links_between({"A": pd.DataFrame({"SKU": [1, 2]}), "B": pd.DataFrame({"SKU": [2.0, 3.0]})})
    assert links["Rows not in the list"].tolist() == [1, 1] and links["Examples"].tolist() == ["3", "1"]


def _screen():
    import pandas as pd
    import streamlit as st

    import shoir_industrial_workbook as workbook

    st.session_state.setdefault(workbook.WORKBOOK_STATE_KEY, {"Machines": pd.DataFrame({"Machine": ["M1"]}), "Orders": pd.DataFrame({"Machine": ["M1", "M9"]})})
    st.session_state.setdefault(workbook.FORMULA_STATE_KEY, {})
    workbook.render_industrial_workbook("Enterprise", "alice")


def test_the_workbook_shows_the_links(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(tmp_path)

    at = AppTest.from_function(_screen, default_timeout=60)
    at.session_state["current_user"] = "alice"
    at.run()
    assert not at.exception, [item.value for item in at.exception]
    at.button(key="iw_check_links").click().run()
    assert not at.exception
    assert any("Rows not in the list" in table.value.columns and table.value["Examples"].tolist() == ["M9", ""] for table in at.dataframe)
