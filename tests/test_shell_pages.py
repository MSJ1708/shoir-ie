"""Pages opened from the shell stay open while someone works in them, and close when they go elsewhere."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
from fake_edge import FakeEdge
from shoir_application_shell import _module_target_section

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def at(monkeypatch, tmp_path) -> AppTest:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(durable_account_store, "_edge_call", FakeEdge())
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    app.text_input(key="signin_username_input").input("tenant-a")
    app.text_input(key="signin_password_input").input("synthetic")
    app.button(key="btn_sign_action").click().run()
    assert not app.exception
    return app


def open_page(at: AppTest) -> str | None:
    page = at.session_state["shoir_shell_open_page"] if "shoir_shell_open_page" in at.session_state else None
    return page and page["surface"]


def titles(at: AppTest) -> list[str]:
    return [item.value for kind in (at.title, at.header, at.subheader) for item in kind] + [
        item.value for item in at.markdown if item.value.startswith("#")
    ]


@pytest.mark.parametrize("button, surface", [
    ("shoir_shell_present", "presentation"), ("shoir_shell_runs", "runs"), ("shoir_shell_copilot", "copilot"),
    ("shoir_shell_os", "os"), ("shoir_shell_excellence", "excellence"), ("shoir_shell_edit_account", "edit_account"),
    ("shoir_shell_referral", "referral"), ("shoir_shell_feedback_page", "feedback"),
])
def test_a_page_stays_open_on_the_next_click(at, button, surface):
    at.button(key=button).click().run()
    first = titles(at)
    at.run()
    assert not at.exception and open_page(at) == surface
    assert titles(at) == first


def test_the_profile_is_saved(at, tmp_path):
    at.button(key="shoir_shell_edit_account").click().run()
    next(box for box in at.text_area if box.label == "About Me").input("Works on line 4")
    next(b for b in at.button if b.label == "Save Profile Updates").click().run()
    assert "Profile successfully updated!" in [item.value for item in at.success]
    with sqlite3.connect(tmp_path / "enterprise_full_workspace.db") as conn:
        assert conn.execute("SELECT about_me FROM enterprise_users WHERE username='tenant-a'").fetchone() == ("Works on line 4",)


def test_no_module_is_shown_below_the_account_page(at):
    at.button(key="shoir_shell_edit_account").click().run()
    assert titles(at)[:1] == ["👤 Profile Setup & Edit Account"] and "Password" in titles(at)
    print(titles(at), [b.label for b in at.button if not (b.key or "").startswith("shoir_shell")])
    assert not [title for title in titles(at) if "MILP" in title or "Enterprise Operations" in title]


def test_feedback_is_never_reported_as_sent(at):
    at.button(key="shoir_shell_feedback_page").click().run()
    at.text_area(key="shoir_shell_feedback").input("The Gantt chart & export are slow").run()
    link = next(item for item in at.get("link_button"))
    assert link.proto.url.startswith("mailto:") and "Gantt%20chart%20%26%20export" in link.proto.url
    assert not any("sent" in item.value or "recorded" in item.value for item in at.success)


def test_a_new_study_is_created(at):
    at.button(key="shoir_shell_new_study").click().run()
    at.text_input(key="shoir_new_study_title").input("Line 4 balance")
    at.button(key="shoir_create_study").click().run()
    assert not at.exception and any("created" in item.value for item in at.success)
    assert at.session_state["shoir_project_name"] == "Line 4 balance"


def test_a_page_closes_when_the_user_goes_elsewhere(at):
    at.button(key="shoir_shell_runs").click().run()
    at.button(key="shoir_shell_close_page").click().run()
    assert open_page(at) is None and not at.exception

    at.button(key="shoir_shell_runs").click().run()
    at.session_state["_shoir_requested_module"] = "Fleet Routing"
    at.session_state["shoir_shell_section"] = _module_target_section("Fleet Routing")
    at.run()
    assert open_page(at) is None and at.session_state["selected_module"] == "Fleet Routing"

    at.button(key="shoir_shell_runs").click().run()
    selector = next(box for box in at.selectbox if box.label == "Select module")
    selector.select(next(name for name in selector.options if "Fleet Routing" not in name).split(" · ")[-1]).run()
    assert open_page(at) is None and at.session_state["selected_module"] != "Fleet Routing"


def test_the_open_page_is_not_part_of_the_saved_workspace():
    from workspace_persistence import _excluded

    assert _excluded("shoir_shell_open_page")
    assert all(_excluded(f"change_password_{part}") for part in ("current", "new", "repeat"))
