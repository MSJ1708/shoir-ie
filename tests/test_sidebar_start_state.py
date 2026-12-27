"""V11-20: on a phone the menu opened over the page on every visit and hid the controls under it.

The fix is the page setting ``initial_sidebar_state="auto"``: Streamlit then opens the sidebar by itself on a wide
screen and leaves it closed on a narrow one. ``AppTest`` has no screen width, so what can be tested here is the setting
that the real ``app.py`` passes to Streamlit. What the browser then does with it was seen once, by hand, in Chromium on an
iPhone 13 profile; no real phone and no Safari were used (see the register row).
"""
from __future__ import annotations

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import durable_account_store as store
from fake_edge import FakeEdge

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def run_recording_page_config(monkeypatch, tmp_path):
    """Return a function that runs a script and returns every ``st.set_page_config`` option set that the script passed."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(store, "_edge_call", FakeEdge())
    asked: list[dict] = []
    real = st.set_page_config

    def record(*args, **options):
        asked.append(options)
        return real(*args, **options)

    monkeypatch.setattr(st, "set_page_config", record)

    def run(script: Path) -> list[dict]:
        outcome = AppTest.from_file(str(script), default_timeout=120).run()
        assert not outcome.exception, [e.value for e in outcome.exception]
        return asked

    return run


def test_the_app_leaves_the_sidebar_to_the_screen_width(run_recording_page_config):
    asked = run_recording_page_config(ROOT / "app.py")
    assert len(asked) == 1  # Streamlit allows one call; a second one would raise.
    assert asked[0]["initial_sidebar_state"] == "auto"


def test_the_recording_shows_a_sidebar_that_is_forced_open(run_recording_page_config, tmp_path):
    """Control: for a script that forces the menu open the recording must say so, or the test above could never fail."""
    script = tmp_path / "forced_open.py"
    script.write_text('import streamlit as st\nst.set_page_config(initial_sidebar_state="expanded")\n', encoding="utf-8")
    assert run_recording_page_config(script) == [{"initial_sidebar_state": "expanded"}]
