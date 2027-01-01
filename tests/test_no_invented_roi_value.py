"""V11-06: the app must not store an ROI figure that nobody entered.

Until commit f82d9d2c, ``app.py`` set ``st.session_state["shoir_roi_estimate"]`` on every run to 12 % of shipments times
cost per shipment, from the sidebar defaults. No reader showed it, but an economics module could have, and the 12 % was
invented (CLAUDE.md: no invented results). This opens a module in the real app, signed in as a synthetic user, and looks
at what the session holds.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
KEY = "shoir_roi_estimate"


def _app_scope(monkeypatch, tmp_path):
    """Open a module in the real app with the account service replaced; restore everything afterwards.

    ``open_module`` puts its own fake in place of ``durable_account_store._edge_call`` and never puts the original back, and it
    changes the working directory. Setting the attribute to itself first makes ``monkeypatch`` restore it. Without that line the
    fake stayed for every later test in the same process: five cases of ``tests/test_operations.py`` failed in a full run on
    four workers, and passed on their own.
    """
    import durable_account_store

    monkeypatch.syspath_prepend(str(ROOT / ".claude" / "skills" / "shoir-app-check" / "scripts"))
    monkeypatch.setattr(durable_account_store, "_edge_call", durable_account_store._edge_call)
    monkeypatch.chdir(tmp_path)
    try:
        yield lambda name: __import__("open_module").open_module(name)
    finally:
        sys.modules.pop("open_module", None)


@pytest.fixture
def open_app(monkeypatch, tmp_path):
    yield from _app_scope(monkeypatch, tmp_path)


def test_opening_a_module_leaves_the_account_service_as_it_was(tmp_path):
    """A fixture that says it restores everything has to. The scope is driven by hand so that what is left after it can be seen."""
    import durable_account_store

    original = durable_account_store._edge_call
    with pytest.MonkeyPatch.context() as patch:
        scope = _app_scope(patch, tmp_path)
        open_it = next(scope)
        at = open_it("Quality Engineering & Reliability")
        assert not at.exception, [e.value for e in at.exception]
        assert durable_account_store._edge_call is not original, "control: opening a module does put a fake in its place"
        scope.close()
    assert durable_account_store._edge_call is original


def test_no_roi_estimate_is_stored_when_a_module_opens(open_app):
    at = open_app("Quality Engineering & Reliability")
    assert not at.exception, [e.value for e in at.exception]
    assert KEY not in at.session_state


def test_the_check_sees_a_value_that_is_stored(open_app):
    """Control: a value put in the session by a module would be found, or the test above could never fail."""
    at = open_app("Quality Engineering & Reliability")
    at.session_state[KEY] = 36000.0
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert KEY in at.session_state
