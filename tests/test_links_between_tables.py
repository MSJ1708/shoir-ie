"""Tables that name the same machines, products or orders are compared by the shared data dictionary."""
from __future__ import annotations

import pandas as pd
import pytest

from shoir_data_dictionary import NOTHING_SHARED, links_between

MACHINES = pd.DataFrame({"Machine": ["M1", "M2", "7"], "Hall": ["A", "A", "B"]})
ORDERS = pd.DataFrame({"Work Center": ["M1", "m2 ", None, "M9", "M9", 7], "Hours": range(6)}, dtype=object)


def rows(tables):
    links, left_out = links_between(tables)
    return {(row["Column"], row["Compared with"]): row for row in links.to_dict("records")}, left_out


def test_rows_that_name_an_unknown_machine_are_found():
    before = ORDERS.copy(deep=True)
    links, left_out = rows({"Machines": MACHINES, "Orders": ORDERS})
    row = links["Orders · Work Center", "Machines · Machine"]
    assert len(links) == 2 and left_out == []
    assert (row["About"], row["Rows"], row["Blank"], row["Rows not found there"], row["Values not found there"], row["Perhaps only written differently"]) == ("Machine", 6, 1, 3, 2, 1)
    assert "M9" in row["Examples"] and row["Note"] == ""
    assert links["Machines · Machine", "Orders · Work Center"]["Examples"] == "M2"
    pd.testing.assert_frame_equal(ORDERS, before)


def test_a_blank_on_the_machine_list_hides_nothing():
    links, _ = rows({"Machines": pd.DataFrame({"Machine": ["M1", "M2", None]}), "Orders": pd.DataFrame({"Machine": ["M1", "M9"]})})
    assert links["Orders · Machine", "Machines · Machine"]["Examples"] == "M9"


def test_the_number_is_taken_before_the_name():
    suppliers = pd.DataFrame({"Supplier Name": ["Acme", "Bolt"], "Supplier ID": ["S1", "S2"]})
    links, left_out = rows({"Suppliers": suppliers, "Purchases": pd.DataFrame({"Supplier ID": ["S1", "S9"]})})
    assert links["Purchases · Supplier ID", "Suppliers · Supplier ID"]["Examples"] == "S9" and left_out == []
    links, left_out = rows({"A": pd.DataFrame({"Machine": ["M1"], "Asset": ["X"]}), "B": MACHINES})
    assert not links and left_out == ["A: 2 columns could name the machine: Machine, Asset"]


def test_columns_that_hold_different_things_are_said_to():
    links, _ = rows({"Suppliers": pd.DataFrame({"Supplier": ["Acme"]}), "Purchases": pd.DataFrame({"Supplier ID": ["S1"]})})
    assert all(row["Note"] == NOTHING_SHARED for row in links.values()) and len(links) == 2
    links, left_out = rows({"A": MACHINES, "B": pd.DataFrame({"Machine Hours": [5, 6]}), "C": pd.DataFrame()})
    assert not links and left_out == ["B: no column seems to name the machine; not used: Machine Hours"]


@pytest.mark.parametrize("columns", [["Machine", "Machine Speed"], ["MachineID", "Order Line"], ["SKU", "SKU Name", "machineno"], ["Order Value", "Machine", "Machine Type"],
                                     ["Machine ID", "Machine Tag"], ["Machine ID", "Machine Serial Number"], ["Machine No", "Equipment Reference", "Machine Barcode"]])
def test_measures_beside_the_name_do_not_matter(columns):
    links, left_out = rows({"A": pd.DataFrame([["M1"] * len(columns)], columns=columns), "B": MACHINES})
    assert len(links) == 2 and left_out == []


def test_the_same_number_written_differently():
    links, _ = rows({"List": pd.DataFrame({"Order ID": ["007", "8.0", "x 1", "9"]}), "Use": pd.DataFrame({"Order ID": [7, 8, "X  1", "10"]}, dtype=object)})
    row = links["Use · Order ID", "List · Order ID"]
    assert (row["Values not found there"], row["Perhaps only written differently"], row["Note"]) == (4, 3, "")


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
    at.button(key="iw_compare_sheets").click().run()
    assert not at.exception
    assert any("Rows not found there" in table.value.columns and table.value["Examples"].tolist() == ["", "M9"] for table in at.dataframe)
