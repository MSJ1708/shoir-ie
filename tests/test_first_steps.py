"""New users see what is really done, can try sample data that is labelled as such, and can leave the steps out."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
from fake_edge import FakeEdge
from shoir_industrial_workbook import _starter_templates

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_service(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(durable_account_store, "_edge_call", FakeEdge())


def _page() -> AppTest:
    def page():
        from shoir_first_steps import render_first_steps
        render_first_steps(["Excel Data Cleaning & Import", "MILP Solvers"])
    return AppTest.from_function(page, default_timeout=60)


def _sign_in() -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    at.text_input(key="signin_username_input").input("synthetic-user")
    at.text_input(key="signin_password_input").input("synthetic")
    at.button(key="btn_sign_action").click().run()
    assert not at.exception
    return at


def test_a_new_user_sees_the_steps_and_can_leave_them_out_for_good():
    at = _sign_in()
    assert any("First steps:" in e.label for e in at.expander)
    at.button(key="first_steps_skip").click().run()
    assert not at.exception and not any("First steps:" in e.label for e in at.expander)
    next(b for b in at.button if "Logout" in b.label).click().run()
    assert not at.exception
    assert not any("First steps:" in e.label for e in _sign_in().expander), "skipped steps came back at the next sign-in"


def test_sample_data_is_labelled_and_is_not_a_step_done():
    at = _page().run()
    at.button(key="first_steps_sample").click().run()
    table = at.session_state["universal_active_dataset"]
    assert len(table) == 16 and at.session_state["shoir_data_status"] == "DEMO"
    assert any("invented" in w.value for w in at.warning)
    assert any("To do" in m.value and "Import your own table" in m.value for m in at.markdown)
    at.session_state["data_platform_latest_df"] = pd.DataFrame({"Line": ["mine"]})  # Uploaded in another tool meanwhile.
    at.button(key="first_steps_remove_sample").click().run()
    assert at.session_state["universal_active_dataset"].empty and not at.warning
    assert at.session_state["data_platform_latest_df"]["Line"].tolist() == ["mine"], "only the sample goes"


@pytest.mark.parametrize("place", ["universal_active_dataset", "excel_studio_visual_df", "data_platform_latest_df", "unified_data",
                                   "industrial_workbook_current_df"])
def test_sample_data_never_replaces_a_table_of_the_user(place):
    at = _page()
    at.session_state[place] = pd.DataFrame({"Hours": [1, 2]})
    at.run()
    assert at.button(key="first_steps_sample").disabled


def test_a_copy_of_the_sample_in_a_module_keeps_its_label():
    from shoir_first_steps import SAMPLE_SOURCE, SAMPLE_WARNING
    from shoir_module_parity import parity_keys

    def page():
        from shoir_first_steps import render_first_steps
        from shoir_module_parity import render_universal_module_parity
        render_first_steps([])
        render_universal_module_parity("Quality Engineering & Reliability", phase="prepare")

    at = AppTest.from_function(page, default_timeout=60).run()
    at.button(key="first_steps_sample").click().run()
    keys = parity_keys("Quality Engineering & Reliability")
    changed = at.session_state[keys["data"]].copy()
    changed.loc[0, "Stops"] = 99  # The user changes one cell. The copy then no longer follows the shared table.
    at.session_state[keys["data"]] = changed
    at.button(key="first_steps_remove_sample").click().run()
    assert len(at.session_state[keys["data"]]) == 16
    assert SAMPLE_SOURCE in at.session_state[keys["meta"]]["source"]
    assert SAMPLE_WARNING in [w.value for w in at.warning]


def test_demo_data_is_not_an_import_of_the_user():
    from shoir_first_steps import steps_done
    state = {"universal_active_dataset": pd.DataFrame({"Line": [1]}), "shoir_data_source": "Deterministic Venture Demo · seed 2026", "shoir_data_status": "DEMO"}
    assert not steps_done(state)["Import your own table"]
    assert steps_done({**state, "shoir_data_source": "mine.csv", "shoir_data_status": "IMPORTED"})["Import your own table"]


def test_a_step_done_once_stays_done_and_the_box_goes_when_all_are_done():
    at = _page()
    at.session_state["universal_active_dataset"], at.session_state["shoir_data_source"] = pd.DataFrame({"Hours": [1]}), "mine.csv"
    at.run()
    assert at.expander[0].label == "First steps: 1 of 2 done"
    at.session_state["universal_active_dataset"] = pd.DataFrame()
    at.run()
    assert at.expander[0].label == "First steps: 1 of 2 done"
    at.session_state["shoir_recent_modules"] = ["A", "B"]
    at.run()
    assert not at.expander


def test_the_menu_is_not_shown_as_a_dataset_of_the_user():
    """A new workspace showed "Dataset shoir_shell…, readiness 100%": the page's own menu, taken for data."""
    header = "".join(m.value for m in _sign_in().markdown if "shoir-shell-label" in m.value)
    assert "No active dataset" in header and 'value">100%' not in header and 'value">shoir_' not in header


def test_a_table_made_after_the_sample_is_the_users_own():
    """The same headings, weeks and machine as the sample, with the user's numbers."""
    from shoir_first_steps import is_sample, sample_table, steps_done
    own = sample_table().assign(Stops=3)
    assert is_sample(sample_table()) and not is_sample(own)
    assert steps_done({"universal_active_dataset": own, "shoir_data_source": "mine.csv", "shoir_data_status": "IMPORTED"})["Import your own table"]
    at = _page().run()
    at.button(key="first_steps_sample").click().run()
    at.session_state["data_platform_latest_df"] = own
    at.button(key="first_steps_remove_sample").click().run()
    pd.testing.assert_frame_equal(at.session_state["data_platform_latest_df"], own)
    assert any("Industrial Data Platform" in i.value and "was kept" in i.value for i in at.info)
    assert any("Industrial Data Platform" in c.value for c in at.caption), "the reason why the sample is not offered"


def test_a_changed_sample_goes_from_every_shared_table():
    at = _page().run()
    at.button(key="first_steps_sample").click().run()
    changed = at.session_state["universal_active_dataset"].assign(Machine="Lathe")
    at.session_state["universal_active_dataset"] = at.session_state["unified_data"] = changed
    at.button(key="first_steps_remove_sample").click().run()
    assert at.session_state["universal_active_dataset"].empty and at.session_state["unified_data"].empty


def test_a_blank_studio_keeps_the_label_of_the_sample():
    from shoir_first_steps import SAMPLE_WARNING

    from industrial_experience import _safe_key

    key = "sx_blank_data_" + _safe_key("Any tool")

    def page():
        from industrial_experience import render_blank_module_studio
        import streamlit as st

        from shoir_first_steps import render_first_steps
        render_first_steps([])
        if st.session_state.get("shoir_data_source") or st.session_state.get("opened"):
            st.session_state["opened"] = True
            render_blank_module_studio("Any tool", "Enterprise Plus Tier", "tester")

    at = AppTest.from_function(page, default_timeout=60).run()
    at.button(key="first_steps_sample").click().run()
    at.session_state[key] = at.session_state[key].assign(Machine="Lathe")
    at.button(key="first_steps_remove_sample").click().run()
    assert SAMPLE_WARNING in [w.value for w in at.warning]


def test_a_blank_studio_says_that_template_rows_are_sample_data():
    from shoir_first_steps import SAMPLE_WARNING

    def page():
        from industrial_experience import render_blank_module_studio
        render_blank_module_studio("Any tool", "Enterprise Plus Tier", "tester")

    at = AppTest.from_function(page, default_timeout=60)
    rows = _starter_templates()["OEE Starter"]["data"]
    at.session_state["universal_active_dataset"] = rows
    at.session_state["shoir_data_status"] = "DEMO"
    at.session_state["shoir_data_source"] = "Industrial Workbook template: OEE Starter"
    at.run()
    assert SAMPLE_WARNING in [w.value for w in at.warning]


def test_a_blank_studio_says_that_its_own_example_rows_are_sample_data():
    from shoir_first_steps import SAMPLE_WARNING

    def page():
        from industrial_experience import render_blank_module_studio
        render_blank_module_studio("Any tool", "Enterprise Plus Tier", "tester")

    at = AppTest.from_function(page, default_timeout=60).run()
    assert SAMPLE_WARNING in [w.value for w in at.warning]


def test_a_blank_studio_marks_example_rows_that_an_earlier_release_saved_without_a_source():
    from shoir_first_steps import SAMPLE_WARNING

    def page():
        import streamlit as st
        from industrial_experience import _safe_key, _starter_data, render_blank_module_studio
        st.session_state.setdefault("sx_blank_data_" + _safe_key("Any tool"), _starter_data("Any tool"))
        render_blank_module_studio("Any tool", "Enterprise Plus Tier", "tester")

    at = AppTest.from_function(page, default_timeout=60).run()
    assert SAMPLE_WARNING in [w.value for w in at.warning]


def test_the_sample_is_not_copied_into_a_tools_own_tables():
    from shoir_first_steps import SAMPLE_SOURCE, sample_table
    from shoir_module_parity import _store_copy, parity_keys

    module = "Industrial Sustainability & LCA"

    def page():
        from shoir_module_parity import render_universal_module_parity
        render_universal_module_parity("Industrial Sustainability & LCA", phase="results")

    from industrial_platform import MODULE_TABLE_KEYS
    target = MODULE_TABLE_KEYS[module][0]
    own = pd.DataFrame({"Demand": [1.0, 2.0]})
    for source, table, blocked in ((f"Shared Data Hub · {SAMPLE_SOURCE}", own, True), ("mine.csv", sample_table(), True), ("Shared Data Hub", _starter_templates()["OEE Starter"]["data"], True), ("mine.csv", own, False)):
        at = AppTest.from_function(page, default_timeout=60)
        state = {}
        import streamlit as st
        st.session_state.clear()
        _store_copy(parity_keys(module), table, source)
        state = dict(st.session_state.items())
        st.session_state.clear()
        for key, value in state.items():
            at.session_state[key] = value
        at.session_state[target] = pd.DataFrame({"Demand": [5.0]})
        at.run()
        assert not at.exception
        assert next(b for b in at.button if "native inputs" in b.label).disabled is blocked
