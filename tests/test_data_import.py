"""Bringing data back from an export: only from the account's own unchanged file, only what is picked, and never identity or records."""
from __future__ import annotations

import hashlib
import io
import json
import zipfile

import pandas as pd
import pytest

import shoir_data_import as back
from shoir_data_export import SEAL_KEY, build_export, seal
from workspace_persistence import keep_stored_seals
from shoir_records import acting_for, connect_records
from test_sign_in_and_password import edge, open_app, sign_in  # noqa: F401  (edge is a fixture)

GOOD = pd.DataFrame({"Machine": ["P1", "P2"], "Minutes": [1.5, None], "Day": pd.to_datetime(["2026-01-05", "2026-01-06"])})


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


KEY = "ab" * 32
MINE = {"current_user": "tenant-a", SEAL_KEY: KEY}


def exported(username: str = "tenant-a", key: str = KEY, **values) -> bytes:
    return build_export(username, {"current_user": username, "authenticated": True, SEAL_KEY: key, **values})[0]


def edited(content: bytes, change, honest: bool = True, key: str = "") -> bytes:
    """The export after someone edited workspace.json, with a manifest that fits it again. Only the app knows the ``key`` for the seal."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    payload = json.loads(files["workspace.json"])
    change(payload)
    files["workspace.json"] = json.dumps(payload).encode()
    if honest:
        manifest = json.loads(files["manifest.json"])
        next(item for item in manifest["files"] if item["path"] == "workspace.json").update(
            bytes=len(files["workspace.json"]), sha256=hashlib.sha256(files["workspace.json"]).hexdigest())
        files["manifest.json"] = json.dumps(manifest).encode()
        if key:
            files["seal.txt"] = seal(key, files["manifest.json"]).encode()
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return target.getvalue()


def test_only_what_is_picked_comes_back_and_undo_restores_the_rest(folder):
    values, _, missing = back.open_export(exported(downtime=GOOD, book={"Plan": GOOD}, target=0.8), MINE)
    assert missing == [] and set(values) == {"downtime", "book", "target"}
    wrong = pd.DataFrame({"x": [0]})
    state = {"current_user": "tenant-a", "downtime": wrong, "target": 0.1}
    back.bring_back(state, values, ["downtime", "book", "not in the file"])
    pd.testing.assert_frame_equal(state["downtime"], GOOD)
    pd.testing.assert_frame_equal(state["book"]["Plan"], GOOD)
    assert state["target"] == 0.1
    back.undo(state)
    assert state["downtime"] is wrong and "book" not in state and state["target"] == 0.1


def test_even_a_sealed_file_cannot_change_who_is_signed_in_or_the_records(folder):
    with acting_for("tenant-a"), connect_records() as conn:
        conn.execute("CREATE TABLE approvals (who TEXT)")
        conn.execute("INSERT INTO approvals VALUES ('made up')")
    bad = {"current_user": "tenant-b", "user_role": "Admin", "user_tier": "Enterprise Plus Tier ($399)", "authenticated": True, "remote_session_token": "x",
           "_workspace_loaded_for_user": "tenant-b", "payment_ok": True, "budget_approved": True, "api_key": "x", "user_affiliate": "SOMEONE",
           "enterprise_decision_approval_history_df": ["x"], "ledger_history": [{"SHA-256": "x"}], "shoir_universal_action_log": ["x"], "aegis_global_log": ["x"],
           "plan_result": {"rows": 1, "steps": [{"contract_approval_log": ["x"]}]}, "shoir_shell_allowed_modules": ["x"],
           "records:approvals": {}, "kept:records:approvals#1": {}, "earlier:records:approvals#1": {}}
    harmless = {"study": {"contract_approval_log": [], "rows": 3}, "catalog": ["x"], "logistics_table": ["x"]}
    values, _, missing = back.open_export(edited(exported(target=0.8), lambda payload: payload.update({**bad, **harmless}), key=KEY), MINE)
    assert set(values) == {"target", *harmless} and missing == ["plan_result"]
    state = {"current_user": "tenant-a", "user_role": "User"}
    back.bring_back(state, {**bad, "target": 0.8}, [*bad, "target"])
    assert state["current_user"] == "tenant-a" and state["user_role"] == "User" and set(state) == {"current_user", "user_role", "target", back._BEFORE}


def test_undo_goes_back_to_what_was_there_before_the_first_step():
    state = {"current_user": "tenant-a", "table": "mine", "target": 1}
    for names in (["table"], ["target", "new"], ["table"]):
        back.bring_back(state, {"table": "from file", "target": 2, "new": 3}, names)
    back.undo(state)
    assert state == {"current_user": "tenant-a", "table": "mine", "target": 1}


def test_undo_never_gives_one_account_the_values_of_another(folder):
    state = {"current_user": "tenant-a", "target": 1}
    back.bring_back(state, {"target": 2}, ["target"])
    state.update(current_user="tenant-b", target=3)
    back.undo(state)
    assert state == {"current_user": "tenant-b", "target": 3}


def _zip(**files: bytes) -> bytes:
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name.replace("_json", ".json"), data)
    return target.getvalue()


@pytest.mark.parametrize("content", [
    b"", b"not a zip", _zip(a=b"x"), _zip(manifest_json=b"{", workspace_json=b"{}"), _zip(manifest_json=b"[]", workspace_json=b"{}"),
    _zip(manifest_json=b'{"format": "other", "files": []}', workspace_json=b"{}"), _zip(manifest_json=b'{"format": "shoir-ie-export-1"}', workspace_json=b"{}"),
    _zip(manifest_json=b'{"format": "shoir-ie-export-1", "files": [{}]}', workspace_json=b"\xff"),
])
def test_another_file_is_refused_with_a_reason(content):
    with pytest.raises(ValueError, match="[Tt]his file|not a data file"):
        back.open_export(content, MINE)


def test_only_an_unchanged_file_of_the_same_account_is_taken(folder):
    content = exported(target=0.8)
    assert back.open_export(content, MINE)[0] == {"target": 0.8}
    forged = {"connector_last_test": {"status": "Healthy", "message": "made up"}, "conn_df": 3}
    for file, state in (
        (edited(content, lambda payload: payload.update(forged)), MINE), (edited(content, lambda payload: payload.update(forged), key="cd" * 32), MINE),
        (edited(content, lambda payload: payload.update(target=0.9), honest=False), MINE), (exported("tenant-b", "cd" * 32, target=0.8), MINE),
        (content, {"current_user": "tenant-a"}), (content, {**MINE, SEAL_KEY: ""}), (edited(content, dict, key=""), {**MINE, SEAL_KEY: None}),
    ):
        with pytest.raises(ValueError, match="was changed, was made"):
            back.open_export(file, state)


def test_the_seal_value_is_kept_with_the_workspace_and_never_in_the_file(folder):
    from workspace_persistence import load_user_workspace, save_user_workspace

    state = {"current_user": "tenant-a", "target": 0.8}
    first = build_export("tenant-a", state)[0]
    key = state[SEAL_KEY]
    second = build_export("tenant-a", state)[0]
    assert state[SEAL_KEY] == key and len(key) == 64
    for content in (first, second):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            assert not any(key.encode() in archive.read(name) or SEAL_KEY.encode() in archive.read(name) for name in archive.namelist())
    assert save_user_workspace("tenant-a", state, "w.db")
    later = {"current_user": "tenant-a"}
    assert load_user_workspace("tenant-a", later, "w.db") and back.open_export(first, later)[0] == {"target": 0.8}


def test_a_file_that_names_one_large_part_many_times_is_not_unpacked(folder, monkeypatch):
    manifest = {"format": "shoir-ie-export-1", "files": [{"path": "big", "bytes": 1, "sha256": "x"}] * 50_000}
    content = _zip(manifest_json=json.dumps(manifest).encode(), workspace_json=b"{}", big=b"0" * 1000)
    monkeypatch.setattr(back, "check_export", lambda *_: pytest.fail("the file was unpacked"))
    with pytest.raises(ValueError, match="was changed, was made"):
        back.open_export(content, MINE)


def test_a_table_that_is_only_in_a_csv_file_is_named(folder):
    big = pd.DataFrame({"x": ["y" * 1000] * 400})
    content, manifest = build_export("tenant-a", {**MINE, "big": big, "target": 1}, max_bytes=1_500_000)
    assert any(item["item"] == "big" for item in manifest["left_out"])
    values, _, missing = back.open_export(content, MINE)
    assert "big" not in values and missing == ["big"]


def test_a_customer_brings_a_table_back_in_the_app(edge, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    import streamlit as st

    content = exported(downtime=GOOD, target=0.8)
    real = st.file_uploader
    monkeypatch.setattr(st, "file_uploader", lambda *args, **options: SimpleNamespace(file_id="1", getvalue=lambda: content)
                        if options.get("key") == back._UPLOAD else real(*args, **options))
    at = sign_in(open_app())
    at.session_state[SEAL_KEY] = KEY
    at.session_state["downtime"] = pd.DataFrame({"x": [0]})
    at.button(key="shoir_shell_edit_account").click().run()
    assert not at.exception, [item.value for item in at.exception]
    at.multiselect(key=back._CHOSEN).select("downtime").run()
    at.button(key="shoir_shell_bring_back_do").click().run()
    assert not at.exception, [item.value for item in at.exception]
    pd.testing.assert_frame_equal(at.session_state["downtime"], GOOD)
    assert "target" not in at.session_state
    at.button(key="shoir_shell_bring_back_undo").click().run()
    assert not at.exception and list(at.session_state["downtime"].columns) == ["x"]


def test_a_network_name_is_shown_as_text(edge):  # noqa: F811
    from industrial_platform import PLATFORM_CATALOG
    from shoir_application_shell import _module_target_section

    module = "Geospatial Network Designer"
    at = sign_in(open_app())
    at.session_state["geo_network_name"] = "<a href='https://other.example'>Sign in again</a>"
    at.session_state["_shoir_requested_module"] = module
    at.session_state["shoir_shell_section"] = _module_target_section(module, {item["name"]: item for item in PLATFORM_CATALOG})
    at.run().run()
    page = " ".join(item.value for item in at.markdown)
    assert "Sign in again" in page and "<a href='https://other.example'>" not in page


def test_a_later_change_does_not_change_the_opened_file():
    values, state = {"plan": {"x": [1]}}, {"current_user": "tenant-a"}
    back.bring_back(state, values, ["plan"])
    state["plan"]["x"].append(99)
    back.undo(state)
    back.bring_back(state, values, ["plan"])
    assert state["plan"] == {"x": [1]}


def test_files_of_both_tabs_open_after_one_replaces_the_other(folder, monkeypatch):
    import workspace_persistence as store

    monkeypatch.setattr(store, "load_remote_workspace", lambda _: json.dumps({SEAL_KEY: KEY}))
    old_tab, second = {"current_user": "tenant-a"}, {"current_user": "tenant-a", SEAL_KEY: "cd" * 32}
    for state in (old_tab, second):
        keep_stored_seals("tenant-a", state)
        assert back.open_export(exported(target=1), state)[0] == {"target": 1}
    assert back.open_export(exported(key="cd" * 32, target=2), second)[0] == {"target": 2}


def test_replacing_the_newer_version_keeps_its_data_file_usable(edge):  # noqa: F811
    older, newer = sign_in(open_app()), sign_in(open_app())
    newer.session_state["target"] = 1
    newer.button(key="shoir_shell_edit_account").click().run()
    newer.button(key="shoir_shell_prepare_data_export").click().run()
    newer.run()
    content, key = newer.session_state["_workspace_export_ready"][1], newer.session_state[SEAL_KEY]
    older.session_state["target"] = 2
    older.run()
    edge.fail.add("workspace_load")
    next(item for item in older.button if item.label == "Save this screen; keep stored records in use").click().run()
    assert not older.exception and any("nothing was replaced" in item.value for item in older.error)
    edge.fail.clear()
    next(item for item in older.button if item.label == "Save this screen; keep stored records in use").click().run()
    assert not older.exception and older.session_state[SEAL_KEY] == key
    later = sign_in(open_app())
    assert later.session_state["target"] == 2 and back.open_export(content, {SEAL_KEY: later.session_state[SEAL_KEY]})[0]["target"] == 1
