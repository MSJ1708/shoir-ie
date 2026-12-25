"""New users see what is really done, can try sample data that is labelled as such, and can leave the steps out."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
from fake_edge import FakeEdge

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
    at.button(key="first_steps_remove_sample").click().run()
    assert at.session_state["universal_active_dataset"].empty and not at.warning


def test_sample_data_never_replaces_a_table_of_the_user():
    at = _page()
    own = pd.DataFrame({"Hours": [1, 2]})
    at.session_state["universal_active_dataset"], at.session_state["shoir_data_source"] = own, "mine.csv"
    at.run()
    assert at.button(key="first_steps_sample").disabled
    assert any("Done" in m.value and "Import your own table" in m.value for m in at.markdown)


def test_a_step_done_once_stays_done_and_the_box_goes_when_all_are_done():
    at = _page()
    at.session_state["universal_active_dataset"], at.session_state["shoir_data_source"] = pd.DataFrame({"Hours": [1]}), "mine.csv"
    at.session_state["shoir_recent_modules"] = ["A", "B"]
    at.run()
    assert at.expander[0].label == "First steps: 2 of 3 done"
    at.session_state["universal_active_dataset"] = pd.DataFrame()
    at.run()
    assert at.expander[0].label == "First steps: 2 of 3 done"
    at.session_state["_workspace_save_status"] = {"state": "saved", "last_saved_at": "2026-01-05T10:00:00+00:00"}
    at.run()
    assert not at.expander


def test_the_menu_is_not_shown_as_a_dataset_of_the_user():
    """A new workspace showed "Dataset shoir_shell…, readiness 100%": the page's own menu, taken for data."""
    header = "".join(m.value for m in _sign_in().markdown if "shoir-shell-label" in m.value)
    assert "No active dataset" in header and 'value">100%' not in header and 'value">shoir_' not in header
