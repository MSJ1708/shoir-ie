"""What a user types into a table stays, also the second and third change.

Streamlit gives a table a new identity when its contents change. A screen that stored the typed table and showed it again
therefore lost every second change. Here changes are sent to the real screens as a browser sends them: all changes made to
the table that is on the screen, under the identity of that table.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from streamlit.proto.WidgetStates_pb2 import WidgetState
from streamlit.testing.v1 import AppTest

import durable_account_store
from fake_edge import FakeEdge

ROOT = Path(__file__).resolve().parents[1]


class Browser:
    """The part of a browser that holds what was typed into each table on the screen."""

    def __init__(self, at: AppTest) -> None:
        self.at, self.typed = at, {}

    def _identity(self, key: str) -> str:
        found = set()

        def walk(block):
            for child in block.children.values():
                if hasattr(child, "children"):
                    walk(child)
                else:
                    name = str(getattr(getattr(child, "proto", None), "id", ""))
                    if f"-{key}" in name:
                        found.add(name)
        walk(self.at._tree)
        assert len(found) == 1, (key, found)
        return found.pop()

    def type(self, key: str, row: int, column: str, value) -> None:
        name = self._identity(key)
        changes = self.typed.setdefault(name, {"edited_rows": {}, "added_rows": [], "deleted_rows": []})
        changes["edited_rows"].setdefault(str(row), {})[column] = value
        states = self.at._tree.get_widget_states()
        for identity, typed in self.typed.items():
            states.widgets.append(WidgetState(id=identity, string_value=json.dumps(typed)))
        self.at._run(states)
        assert not self.at.exception


@pytest.fixture(autouse=True)
def _no_service(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(durable_account_store, "_edge_call", FakeEdge())


def _module(name: str) -> AppTest:
    from industrial_platform import PLATFORM_CATALOG
    from shoir_application_shell import _module_target_section
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    at.text_input(key="signin_username_input").input("synthetic-user")
    at.text_input(key="signin_password_input").input("synthetic")
    at.button(key="btn_sign_action").click().run()
    at.session_state["_shoir_requested_module"] = name
    at.session_state["shoir_shell_section"] = _module_target_section(name, {item["name"]: item for item in PLATFORM_CATALOG})
    at.run()
    assert not at.exception and at.session_state["selected_module"] == name
    return at


@pytest.mark.parametrize("module,key,stored,column,values", [
    ("Manufacturing Execution System", "mes_wo_editor_v2", "mes_wo_df", "Quantity", (701, 702, 703)),
    ("Industrial Data Model & Digital Thread", "thread_editor_v2", "thread_df", "owner", ("Ana", "Ben", "Cid")),
    ("Industrial Workbook", "industrial_workbook_editor_", "industrial_workbook_current_df", "Quantity", (701, 702, 703)),
    ("Slotting & Gantt", "native_slotting_data_editor", "slotting_data", "Pallets", (701, 702, 703)),
    ("Slotting & Gantt", "gantt_tasks_editor", "gantt_data", "Completion", (11, 12, 13)),
])
def test_three_changes_in_a_row_stay(module, key, stored, column, values):
    at = _module(module)
    browser = Browser(at)
    for row, value in zip((0, 1, 0), values):
        browser.type(key, row, column, value)
    assert pd.DataFrame(at.session_state[stored])[column].tolist()[:2] == [values[2], values[1]]


def test_the_helper_keeps_changes_until_another_table_comes():
    def page():
        import pandas as pd
        import streamlit as st
        from shoir_table_editor import keeping_editor
        table = st.session_state.setdefault("table", pd.DataFrame({"A": [1, 2, 3], "B": ["x", "y", "z"]}))
        st.session_state["table"] = pd.DataFrame(keeping_editor(table, key="grid").to_dict("records"))
        if st.button("Reset", key="reset"):
            st.session_state["table"] = pd.DataFrame({"A": [1, 2, 3], "B": ["x", "y", "z"]})
            st.rerun()

    at = AppTest.from_function(page, default_timeout=30).run()
    browser = Browser(at)
    for row, value in ((0, 10), (1, 20), (2, 30), (0, 11)):
        browser.type("grid", row, "A", value)
    assert at.session_state["table"]["A"].tolist() == [11, 20, 30]
    at.button(key="reset").click().run()
    at.run()
    assert at.session_state["table"]["A"].tolist() == [1, 2, 3], "a reset gives the first table without the changes"
    browser.type("grid", 1, "B", "new")
    assert at.session_state["table"].to_dict("list") == {"A": [1, 2, 3], "B": ["x", "new", "z"]}


def test_three_changes_in_the_data_panel_of_a_module_stay():
    from shoir_module_parity import module_token, parity_keys
    module = "Quality Engineering & Reliability"
    at = _module(module)
    at.file_uploader(key=f"module_parity_upload_{module_token(module)}").upload("t.csv", b"Hours,Unit\n5,a\n6,b\n7,c\n8,d\n9,e\n", "text/csv").run()
    browser = Browser(at)
    for row, value in ((0, 50), (1, 60), (0, 55)):
        browser.type(f"module_parity_editor_{module_token(module)}", row, "Hours", value)
    assert at.session_state[parity_keys(module)["data"]]["Hours"].tolist() == [55, 60, 7, 8, 9]
    at.button(key=f"module_parity_reset_{module_token(module)}").click().run()
    at.run()
    assert at.session_state[parity_keys(module)["data"]]["Hours"].tolist() == [5, 6, 7, 8, 9]


def test_a_change_typed_right_after_the_module_renewed_its_table_stays():
    """The module renews its result between the two parts of the panel, as every module does on the page."""
    def page():
        import pandas as pd
        import streamlit as st
        from shoir_module_parity import render_universal_module_parity
        module = "Quality Engineering & Reliability"
        render_universal_module_parity(module, phase="prepare")
        run = st.session_state["runs"] = st.session_state.get("runs", 0) + 1
        if st.session_state.get("renew") or run == 1:
            st.session_state["quality_df"] = pd.DataFrame({"Hours": [5.0 + run, 6.0, 7.0], "Unit": ["a", "b", "c"]})
        render_universal_module_parity(module, phase="results")

    from shoir_module_parity import module_token, parity_keys
    module = "Quality Engineering & Reliability"
    data, editor = parity_keys(module)["data"], f"module_parity_editor_{module_token(module)}"
    at = AppTest.from_function(page, default_timeout=60).run().run()
    at.session_state["renew"] = True
    at.run()  # The panel shows the table of the run before, the module now has another one.
    browser = Browser(at)
    for row, value in ((0, 999.0), (1, 888.0)):
        browser.type(editor, row, "Hours", value)
    assert at.session_state[data]["Hours"].tolist() == [999.0, 888.0, 7.0]


def test_the_results_part_shows_the_table_that_the_module_has_just_renewed():
    def page():
        import pandas as pd
        import streamlit as st
        from shoir_module_parity import render_universal_module_parity
        module = "Quality Engineering & Reliability"
        render_universal_module_parity(module, phase="prepare")
        st.session_state["quality_df"] = pd.DataFrame({"Hours": [st.session_state.get("hours", 5.0)] * 3})
        render_universal_module_parity(module, phase="results")

    at = AppTest.from_function(page, default_timeout=60).run().run()
    at.session_state["hours"] = 77.0
    at.run()
    shown = [frame.value for frame in at.dataframe if "Hours" in frame.value.columns]
    assert any(77.0 in frame["Hours"].tolist() for frame in shown)


def test_the_orders_of_the_workbench_keep_three_changes():
    at = AppTest.from_file(str(ROOT / "pages" / "Industrial_Engineering_Workbench.py"), default_timeout=120)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "synthetic-user"
    at.session_state["user_tier"], at.session_state["user_role"] = "Enterprise Plus Tier ($399)", "User"
    at.session_state["subscription_expires_at"] = "2099-01-01T00:00:00+00:00"
    at.run()
    menu = at.selectbox(key="workbench_module_selector")
    menu.select(next(option for option in menu.options if option.endswith("· Advanced Planning & Scheduling"))).run()
    browser = Browser(at)
    for row, value in ((0, 701), (1, 702), (0, 703)):
        browser.type("wb_orders_editor", row, "Qty", value)
    assert at.session_state["wb_orders"]["Qty"].tolist() == [703, 702, 150, 120]


def test_the_decision_center_opens_before_a_decision_is_saved():
    at = _module("Engineering Decision Center")
    assert not at.error, [e.value for e in at.error]
