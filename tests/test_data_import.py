"""Bringing data back from an export: only the customer's own values, only what they pick, and never identity or records."""
from __future__ import annotations

import hashlib
import io
import json
import zipfile

import pandas as pd
import pytest

import shoir_data_import as back
from shoir_data_export import build_export
from shoir_records import acting_for, connect_records
from test_sign_in_and_password import edge, open_app, sign_in  # noqa: F401  (edge is a fixture)

GOOD = pd.DataFrame({"Machine": ["P1", "P2"], "Minutes": [1.5, None], "Day": pd.to_datetime(["2026-01-05", "2026-01-06"])})


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


def exported(username: str = "tenant-a", **values) -> bytes:
    return build_export(username, {"current_user": username, "authenticated": True, **values})[0]


def edited(content: bytes, change, honest: bool = True) -> bytes:
    """The export after someone edited workspace.json, with a manifest that fits it again."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    payload = json.loads(files["workspace.json"])
    change(payload)
    files["workspace.json"] = json.dumps(payload).encode()
    if honest:
        manifest = json.loads(files["manifest.json"])
        next(item for item in manifest["files"] if item["path"] == "workspace.json")["sha256"] = hashlib.sha256(files["workspace.json"]).hexdigest()
        files["manifest.json"] = json.dumps(manifest).encode()
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return target.getvalue()


def test_only_what_is_picked_comes_back_and_undo_restores_the_rest(folder):
    values, _, missing = back.open_export(exported(downtime=GOOD, book={"Plan": GOOD}, target=0.8))
    assert missing == [] and set(values) == {"downtime", "book", "target"}
    wrong = pd.DataFrame({"x": [0]})
    state = {"current_user": "tenant-a", "downtime": wrong, "target": 0.1}
    back.bring_back(state, values, ["downtime", "book", "not in the file"])
    pd.testing.assert_frame_equal(state["downtime"], GOOD)
    pd.testing.assert_frame_equal(state["book"]["Plan"], GOOD)
    assert state["target"] == 0.1
    back.undo(state)
    assert state["downtime"] is wrong and "book" not in state and state["target"] == 0.1


def test_an_edited_file_cannot_change_who_is_signed_in_or_the_records(folder):
    with acting_for("tenant-a"), connect_records() as conn:
        conn.execute("CREATE TABLE approvals (who TEXT)")
        conn.execute("INSERT INTO approvals VALUES ('made up')")
    bad = {"current_user": "tenant-b", "user_role": "Admin", "user_tier": "Enterprise Plus Tier ($399)", "authenticated": True, "remote_session_token": "x",
           "_workspace_loaded_for_user": "tenant-b", "payment_ok": True, "budget_approved": True, "api_key": "x", "user_affiliate": "SOMEONE",
           "enterprise_decision_approval_history_df": ["x"], "ledger_history": [{"SHA-256": "x"}], "shoir_universal_action_log": ["x"], "aegis_global_log": ["x"],
           "plan_result": {"rows": 1, "steps": [{"contract_approval_log": ["x"]}]}, "shoir_shell_allowed_modules": ["x"],
           "records:approvals": {}, "kept:records:approvals#1": {}, "earlier:records:approvals#1": {}}
    harmless = {"study": {"contract_approval_log": [], "rows": 3}, "catalog": ["x"], "logistics_table": ["x"]}
    values, _, missing = back.open_export(edited(exported(target=0.8), lambda payload: payload.update({**bad, **harmless})))
    assert set(values) == {"target", *harmless} and missing == ["plan_result"]
    state = {"current_user": "tenant-a", "user_role": "User"}
    back.bring_back(state, {**bad, "target": 0.8}, [*bad, "target"])
    assert state["current_user"] == "tenant-a" and state["user_role"] == "User" and set(state) == {"current_user", "user_role", "target", back._BEFORE}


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
        back.open_export(content)


def test_a_changed_or_far_too_large_file_is_refused(folder, monkeypatch):
    content = exported(target=0.8)
    with pytest.raises(ValueError, match="damaged or was changed"):
        back.open_export(edited(content, lambda payload: payload.update(target=0.9), honest=False))
    monkeypatch.setattr(back, "MAX_BYTES", 100)
    with pytest.raises(ValueError, match="unpacks to more"):
        back.open_export(content)


def test_a_table_that_is_only_in_a_csv_file_is_named(folder):
    big = pd.DataFrame({"x": ["y" * 1000] * 400})
    content, manifest = build_export("tenant-a", {"current_user": "tenant-a", "big": big, "target": 1}, max_bytes=1_500_000)
    assert any(item["item"] == "big" for item in manifest["left_out"])
    values, _, missing = back.open_export(content)
    assert "big" not in values and missing == ["big"]


def test_a_customer_brings_a_table_back_in_the_app(edge, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    import streamlit as st

    content = exported(downtime=GOOD, target=0.8)
    real = st.file_uploader
    monkeypatch.setattr(st, "file_uploader", lambda *args, **options: SimpleNamespace(file_id="1", getvalue=lambda: content)
                        if options.get("key") == back._UPLOAD else real(*args, **options))
    at = sign_in(open_app())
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
