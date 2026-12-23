"""Rules of the save and restore functions that do not need a page."""
from __future__ import annotations

import json

import numpy as np
import pytest
import streamlit as st

import durable_account_store as store
import workspace_persistence as wp
from workspace_snapshot import reopen_kept
from fake_edge import FakeEdge


@pytest.fixture
def edge(monkeypatch):
    fake = FakeEdge()
    monkeypatch.setattr(store, "_edge_call", fake)
    st.session_state.clear()
    st.session_state["remote_session_token"] = fake("login", {"username": "tenant-a"})["token"]
    yield fake
    st.session_state.clear()


def test_a_save_whose_answer_was_lost_is_not_reported_as_someone_elses_change(edge):
    assert store.save_remote_workspace("tenant-a", '{"n":1}')
    edge.lose_answer.add("workspace_save")
    with pytest.raises(RuntimeError, match="timed out"):
        store.save_remote_workspace("tenant-a", '{"n":2}')
    edge.lose_answer.clear()
    assert store.save_remote_workspace("tenant-a", '{"n":3}')
    assert edge.state("tenant-a") == {"n": 3}


def test_a_real_conflict_still_stands_after_a_lost_answer(edge):
    assert store.save_remote_workspace("tenant-a", '{"n":1}')
    edge.fail.add("workspace_save")
    with pytest.raises(RuntimeError, match="timed out"):
        store.save_remote_workspace("tenant-a", '{"n":2}')
    edge.fail.clear()
    edge.stored["tenant-a"] = ('{"n":"other device"}', "2027-01-01T00:00:00+00:00")
    for _ in range(2):
        with pytest.raises(store.WorkspaceConflict):
            store.save_remote_workspace("tenant-a", '{"n":3}')
    assert edge.state("tenant-a") == {"n": "other device"}


def test_the_edge_function_in_use_today_still_works(edge):
    """It does not return a revision after a save, and ignores the one it is sent."""
    edge.supports_revisions = False
    for number in range(3):
        assert store.save_remote_workspace("tenant-a", json.dumps({"n": number}))
    assert edge.state("tenant-a") == {"n": 2}


@pytest.mark.parametrize("answer", [{}, {"ok": False}, {"error": "SUBSCRIPTION_EXPIRED"}, {"ok": True, "error": "x"}, None])
def test_only_a_clear_yes_counts_as_saved_or_loaded(edge, monkeypatch, answer):
    monkeypatch.setattr(store, "_edge_call", lambda action, payload=None: answer)
    with pytest.raises(RuntimeError):
        store.save_remote_workspace("tenant-a", "{}")
    with pytest.raises(RuntimeError):
        store.load_remote_workspace("tenant-a")


def local(tmp_path):
    return str(tmp_path / "workspace.db")


def test_a_change_late_in_a_long_value_is_saved(tmp_path):
    state = {"text": "x" * 5000 + "old", "grid": np.zeros((60, 60)), "nested": {"log": "y" * 5000 + "old"}}
    assert wp.save_user_workspace("tenant-a", state, local(tmp_path))
    state["text"] = "x" * 5000 + "new"
    state["grid"][30, 30] = 7
    state["nested"]["log"] = "y" * 5000 + "new"
    for key in ("text", "grid", "nested"):
        assert wp.save_user_workspace("tenant-a", state, local(tmp_path))
    restored: dict = {}
    assert wp.restore_user_workspace("tenant-a", restored, local(tmp_path)).status == "loaded"
    assert restored["text"].endswith("new") and restored["nested"]["log"].endswith("new")
    assert restored["grid"][30, 30] == 7


@pytest.mark.parametrize("key, first, second", [
    ("text", "x" * 5000 + "old", "x" * 5000 + "new"),
    ("grid", np.zeros((60, 60)), np.pad([[7.0]], ((30, 29), (30, 29)))),
    ("nested", {"log": "y" * 5000 + "old"}, {"log": "y" * 5000 + "new"}),
    ("nested array", {"grid": np.zeros((60, 60))}, {"grid": np.pad([[7.0]], ((30, 29), (30, 29)))}),
])
def test_each_late_change_alters_the_signature(key, first, second):
    assert wp._workspace_change_signature({key: first}) != wp._workspace_change_signature({key: second})


def test_an_item_too_large_to_save_is_named_and_the_rest_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(wp, "MAX_SNAPSHOT_BYTES", 2000)
    state = {"big table": "x" * 5000, "note": "kept", "chart": object()}
    assert wp.save_user_workspace("tenant-a", state, local(tmp_path))
    status = state[wp.SAVE_STATUS]
    assert status["left_out"] == ["big table", "chart"] and "big table" in status["message"]
    restored: dict = {}
    wp.restore_user_workspace("tenant-a", restored, local(tmp_path))
    assert restored["note"] == "kept" and "big table" not in restored


def test_items_this_release_cannot_read_survive_the_next_save(tmp_path):
    import sqlite3

    path = local(tmp_path)
    future = {"__type__": "from-a-later-release", "value": [1, 2]}
    wp.ensure_workspace_state_db(path)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO workspace_states VALUES (?,?,?)",
                     ("tenant-a", json.dumps({"new kind": future, "note": "kept"}), "2026-01-01"))
    state: dict = {}
    result = wp.restore_user_workspace("tenant-a", state, path)
    assert result.unread == ("new kind",) and state["note"] == "kept"
    state["note"] = "edited"
    assert wp.save_user_workspace("tenant-a", state, path)
    with sqlite3.connect(path) as conn:
        saved = json.loads(conn.execute("SELECT state_json FROM workspace_states").fetchone()[0])
    assert saved["note"] == "edited"
    # It is stored under a reserved name, so that a new value called "new kind" cannot replace it.
    reopened, still_kept = reopen_kept(saved)
    assert reopened["new kind"] == future and not still_kept
    assert wp.restore_user_workspace("tenant-a", {}, path).unread == ("new kind",)


def test_nothing_stored_is_not_a_failure(tmp_path):
    assert wp.restore_user_workspace("tenant-a", {}, local(tmp_path)).status == "empty"
