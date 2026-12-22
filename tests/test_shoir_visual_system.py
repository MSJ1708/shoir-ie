import pytest
from unittest.mock import patch

import streamlit as st

from shoir_visual_system import apply_shoir_design_system, render_workspace_status


def test_design_system_is_injected_once(monkeypatch):
    st.session_state.clear()
    calls = []

    def fake_markdown(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr(st, "markdown", fake_markdown)
    apply_shoir_design_system()
    apply_shoir_design_system()

    assert len(calls) == 1
    assert st.session_state["_shoir_design_system_applied"] is True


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
