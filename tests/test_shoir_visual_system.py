import pytest
from unittest.mock import patch

import streamlit as st

from shoir_visual_system import apply_shoir_design_system, render_workspace_status


def test_design_system_is_sent_again_in_every_run(monkeypatch):
    st.session_state.clear()
    calls = []

    def fake_markdown(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr(st, "markdown", fake_markdown)
    apply_shoir_design_system()
    apply_shoir_design_system()

    assert len(calls) == 2  # Two runs of one session. Streamlit removes what a run does not send again.


def test_the_page_keeps_its_layout_after_the_first_interaction(monkeypatch):
    """What moves is built anew by the browser: open panels close, as the import panel did when a file was chosen."""
    from pathlib import Path

    import durable_account_store
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(durable_account_store, "_edge_call", lambda action, payload=None: {"ok": True, "state_json": None, "updated_at": None})
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=120)
    name = "ShadowShift — Micro-Loss & Recovery Intelligence"
    # A real sign-in carries the end date that the account service gave (owner decision D-05); a session without one is refused.
    for key, value in {"authenticated": True, "current_user": "synthetic-user", "user_tier": "Enterprise Plus Tier", "user_role": "User",
                       "remote_session_token": "synthetic-token", "subscription_expires_at": "2099-01-01T00:00:00+00:00",
                       "_shoir_requested_module": name, "shoir_shell_section": "OPERATIONS"}.items():
        at.session_state[key] = value

    def panels():
        assert not at.exception and at.session_state["selected_module"] == name
        return {child.label: position for position, child in at.main.children.items() if type(child).__name__ == "Expander"}, [
            type(child).__name__ for child in at.main.children.values()][:12]

    at.run()
    first = panels()
    at.run()
    assert panels() == first and first[0]


def test_workspace_status_escapes_user(monkeypatch):
    st.session_state.clear()
    calls = []

    def fake_markdown(*args, **kwargs):
        calls.append(args[0])

    monkeypatch.setattr(st, "markdown", fake_markdown)
    render_workspace_status(
        user="<script>alert(1)</script>",
        tier="Professional Tier",
        durable=True,
    )

    assert "<script>" not in calls[0]
    assert "Cloud workspace" in calls[0]
    # Nothing has been confirmed yet, so the ribbon must not claim that it has.
    assert "Nothing saved yet" in calls[0]


@pytest.mark.parametrize("status, expected, problem", [
    ({"state": "saved", "last_saved_at": "2026-01-02T09:41:00+00:00", "left_out": []}, "Saved 09:41 UTC", False),
    ({"state": "saved", "last_saved_at": "2026-01-02T09:41:00+00:00", "left_out": ["t"]}, "Partly saved 09:41 UTC", True),
    ({"state": "failed", "last_saved_at": "2026-01-02T09:41:00+00:00"}, "Not saved since 09:41 UTC", True),
    ({"state": "conflict", "last_saved_at": None}, "Not saved", True),
    ({"state": "blocked", "last_saved_at": None}, "Saving is off", True),
])
def test_ribbon_reports_the_real_save_outcome(monkeypatch, status, expected, problem):
    calls = []
    monkeypatch.setattr(st, "markdown", lambda *args, **kwargs: calls.append(args[0]))
    render_workspace_status(user="tenant-a", tier="Starter Tier", durable=True, save_status=status)
    assert f">{expected}<" in calls[0]
    assert ('class="system-value warn"' in calls[0]) is problem


def test_a_function_that_a_test_page_replaced_comes_back(put_back):
    original = st.file_uploader
    with put_back():
        st.file_uploader = lambda *a, **k: None
    assert st.file_uploader is original
