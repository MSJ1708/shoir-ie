"""Save and restore each user's workspace.

The Streamlit session is temporary. This module stores it as one snapshot per
user, in the managed backend, or in SQLite for local development.

Three outcomes of a restore are kept apart: loaded, empty (nothing saved yet)
and failed. After a failure nothing is saved for the rest of the session,
because the screen shows defaults and saving them would replace the user's work.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any, MutableMapping

import numpy as np
import pandas as pd

from durable_account_store import (
    WorkspaceConflict,
    durable_backend_configured,
    load_remote_workspace,
    save_remote_workspace,
)
from workspace_snapshot import build_snapshot, is_identity_key, read_snapshot

# The edge function refuses more than 8 MiB. Stay below it so that an oversized
# table is left out and named here, not rejected together with everything else.
MAX_SNAPSHOT_BYTES = 7_900_000
LOADED_FOR = "_workspace_loaded_for_user"
RESTORE_FAILED = "_workspace_restore_failed"
SAVE_STATUS = "_workspace_save_status"
UNREAD_ITEMS = "_workspace_unread_items"


@dataclass(frozen=True)
class RestoreResult:
    status: str  # "loaded", "empty" or "failed"
    unread: tuple[str, ...] = field(default=())


_STATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS workspace_states (
    username TEXT PRIMARY KEY,
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

# Never persist authentication, passwords, payment uploads, or one-request
# UI plumbing. Workspace/module state is persisted normally.
_EXACT_EXCLUDE = {
    "authenticated",
    "current_user",
    "user_role",
    "user_tier",
    "user_email",
    "signin_username_input",
    "signin_password_input",
    "reg_name",
    "reg_email",
    "reg_pass",
    "reg_ticket",
    "reg_chk",
    "reg_confirm_delivery",
    "payment_screenshot_upload",
    "show_qr",
    "signup_otp_sent",
    "trial_otp_sent",
    "copilot_recommendation_prompt",
    "copilot_recommend",
}

_PREFIX_EXCLUDE = (
    "signin_",
    "reg_",
    "payment_",
    # Renewal form widgets are Streamlit-owned state, not durable workspace data.
    "active_renewal_",
    # Chat discovery selectors/text inputs are transient widget state.
    "copilot_chat_module_",
    "copilot_chat_tool_",
    "uploaded_",
    "_workspace_",
    # Home/data-hub controls are transient Streamlit widgets, not durable values.
    "shoir_home_",
    "shoir_data_hub_",
    # Streamlit action widgets are event controls, not durable workspace values.
    # The unified shell uses a consistent shoir_shell_* namespace for UI
    # controls and transient surface state; none of it belongs in persistence.
    "shoir_shell_",
    "shoir_global_module_",
    "upgrade_clean_",
    "upgrade_reset_",
    "upgrade_uploader_",
    # Never hydrate Streamlit button state; the global command Open button is transient.
    "global_command_open_",
    "sx_save_",
    "sx_open_",
    "sx_job_",
    "sx_decision_",
    "sx_copilot_",
    "sx_export_",
    "sx_dl_",
    # Universal Module Parity widget plumbing is intentionally transient;
    # the canonical parity data/results keys below are persisted instead.
    "module_profile_widget_",
    "module_parity_upload_",
    "module_parity_workbook_",
    "module_parity_editor_",
    "module_parity_sheet_",
    "module_parity_validate_",
    "module_parity_clean_",
    "module_parity_reset_",
    "module_parity_apply_native_",
    "module_parity_result_source_",
    "module_parity_xlsx_",
    "module_parity_csv_",
    "module_parity_zip_",
)

_ACTION_KEYS = {
    "btn_sign_action",
    "btn_confirm_pay",
    "btn_send_request",
    "sidebar_edit_acc",
    "run_milp_solver_btn_tab1",
    "generate_pdf_summary_btn",
    "run_meio_opt_btn",
    "btn_run_slotting_opt",
    "btn_render_gantt",
    "update_status_btn",
    "btn_add_truck",
    "btn_remove_truck",
    "btn_add_landmark",
    "btn_remove_landmark",
    "run_monte_carlo_btn",
    "payment_screenshot_upload",
    "shoir_create_study",
    "shoir_presentation_return",
    # Unified application-shell actions are ephemeral Streamlit button state.
    # Persisting any of these keys would hydrate a button before its widget is
    # instantiated on the next run, which Streamlit rejects.
    "shoir_shell_new_study",
    "shoir_shell_present",
    "shoir_shell_trust",
    "shoir_shell_runs",
    "shoir_shell_copilot",
    "shoir_shell_os",
    "shoir_shell_excellence",
    "shoir_shell_edit_account",
    "shoir_shell_logout",
}

def _excluded(key: str) -> bool:
    lowered = str(key).lower()
    return (
        is_identity_key(key)
        or key in _EXACT_EXCLUDE
        or key in _ACTION_KEYS
        or any(key.startswith(p) for p in _PREFIX_EXCLUDE)
        or lowered.startswith(("download_", "upload_"))
        or lowered.endswith(("_button", "_btn", "_submit"))
    )

def ensure_workspace_state_db(db_path: str = "enterprise_full_workspace.db") -> None:
    with sqlite3.connect(db_path, timeout=15) as conn:
        conn.execute(_STATE_TABLE_SQL)
        conn.commit()

def _persist_domain_manifest(username: str, session_state: MutableMapping[str, Any], db_path: str) -> None:
    """Persist a compact durable manifest of the user's engineering state."""
    try:
        from shoir_enterprise_layer import record_artifact, canonical_state_manifest
        workspace = str(
            session_state.get("shoir_workspace_name")
            or session_state.get("workspace")
            or session_state.get("active_workspace_name")
            or "default"
        )
        ids = {}
        for key in (
            "active_project_id", "project_id", "sx_project_id", "sx_research_study_id",
            "sx_research_id", "sx_research_protocol_hash", "decision_active_id",
            "copilot_orchestrator_run_id", "sx_copilot_run_id",
        ):
            value = session_state.get(key)
            if value:
                ids[key] = str(value)
        dataframe_keys = [
            str(k) for k, v in session_state.items()
            if isinstance(v, pd.DataFrame) and not str(k).startswith(("password","token","secret"))
        ]
        artifact_catalog = session_state.get("shoir_artifact_catalog", [])
        manifest = {
            "workspace": workspace,
            "owner": username,
            "identifiers": ids,
            "dataframe_keys": dataframe_keys[:200],
            "artifact_count": int(len(artifact_catalog)) if isinstance(artifact_catalog, list) else 0,
            "canonical": canonical_state_manifest(username, workspace),
            "persisted_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
            "backend": "managed" if (db_path == "enterprise_full_workspace.db" and durable_backend_configured()) else "local",
        }
        record_artifact(username, "workspace_manifest", f"{username}:{workspace}", manifest, workspace)
    except Exception:
        # Manifest persistence is supplementary; native workspace save must remain independent.
        pass


def _dataframe_content_signature(frame: pd.DataFrame) -> str:
    """Hash DataFrame values and schema so in-place cell edits cannot be skipped.

    pandas' vectorized hashing is materially faster than serializing a frame to
    JSON. Object columns containing unhashable cells (lists/dicts) use a JSON
    fallback. The caller still includes object identity to retain the existing
    copy-vs-same-object behavior of the persistence change detector.
    """
    metadata = {
        "shape": tuple(frame.shape),
        "columns": [str(column) for column in frame.columns],
        "dtypes": [str(dtype) for dtype in frame.dtypes],
        "index_names": [str(name) if name is not None else None for name in frame.index.names],
        "index_type": type(frame.index).__name__,
    }
    try:
        value_bytes = pd.util.hash_pandas_object(frame, index=True, categorize=True).to_numpy().tobytes()
    except Exception:
        value_bytes = frame.to_json(
            orient="split",
            date_format="iso",
            double_precision=15,
            default_handler=str,
        ).encode("utf-8", errors="replace")
    digest = hashlib.sha256()
    digest.update(json.dumps(metadata, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    digest.update(b"\0")
    digest.update(value_bytes)
    return digest.hexdigest()


def _nested_value_signature(value: Any) -> str:
    """Hash mutable state collections without truncating long repr() output.

    DataFrames nested inside a dict/list are represented by their schema/value
    digest, not serialized again as full JSON. This keeps registry, Copilot and
    multi-step workspace records safe while avoiding false no-op saves after a
    mutation beyond the first 1,000 characters.
    """
    def normalize(item: Any, depth: int = 0) -> Any:
        if depth > 30:
            return {"__type__": "depth-limit", "class": type(item).__name__}
        if isinstance(item, pd.DataFrame):
            return {"__type__": "dataframe", "digest": _dataframe_content_signature(item)}
        if isinstance(item, pd.Series):
            return {"__type__": "series", "digest": _series_content_signature(item)}
        if isinstance(item, dict):
            return {
                "__type__": "dict",
                "items": [
                    [str(k), normalize(v, depth + 1)]
                    for k, v in sorted(item.items(), key=lambda pair: str(pair[0]))
                ],
            }
        if isinstance(item, (list, tuple)):
            return {
                "__type__": type(item).__name__,
                "items": [normalize(v, depth + 1) for v in item],
            }
        if isinstance(item, set):
            normalized = [normalize(v, depth + 1) for v in item]
            normalized.sort(key=lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False, default=str))
            return {"__type__": "set", "items": normalized}
        if item is None or isinstance(item, (str, int, float, bool)):
            return item
        if isinstance(item, (pd.Timestamp, _dt.datetime, _dt.date)):
            return {"__type__": type(item).__name__, "value": item.isoformat()}
        if isinstance(item, np.ndarray):
            # str() of a large array leaves out the middle.
            data = item.tolist() if item.dtype.hasobject else hashlib.sha256(np.ascontiguousarray(item).tobytes()).hexdigest()
            return {"__type__": "ndarray", "dtype": str(item.dtype), "shape": list(item.shape), "data": data}
        return {"__type__": type(item).__name__, "value": str(item)}

    canonical = json.dumps(normalize(value), sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8", errors="replace")).hexdigest()


def _series_content_signature(series: pd.Series) -> str:
    try:
        raw = pd.util.hash_pandas_object(series, index=True, categorize=True).to_numpy().tobytes()
    except Exception:
        raw = series.to_json(date_format="iso", default_handler=str).encode("utf-8", errors="replace")
    metadata = {
        "name": str(series.name),
        "dtype": str(series.dtype),
        "length": len(series),
    }
    digest = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode("utf-8"))
    digest.update(b"\0")
    digest.update(raw)
    return digest.hexdigest()


def _workspace_change_signature(session_state: MutableMapping[str, Any]) -> str:
    """Stable content signature that detects in-place mutation of mutable state."""
    parts: list[str] = []
    for key, value in session_state.items():
        key = str(key)
        if _excluded(key):
            continue
        if isinstance(value, pd.DataFrame):
            parts.append(f"DF|{key}|{id(value)}|{_dataframe_content_signature(value)}")
        elif isinstance(value, pd.Series):
            parts.append(f"SER|{key}|{id(value)}|{_series_content_signature(value)}")
        elif isinstance(value, (dict, list, tuple, set, np.ndarray)):
            parts.append(f"C|{key}|{type(value).__name__}|{_nested_value_signature(value)}")
        else:
            try:
                text = repr(value)
                if len(text) > 1000:
                    text = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
                parts.append(f"V|{key}|{type(value).__name__}|{text}")
            except Exception:
                parts.append(f"V|{key}|{type(value).__name__}")
    return hashlib.sha1("\n".join(sorted(parts)).encode("utf-8", errors="replace")).hexdigest()

def _record_status(session_state: MutableMapping[str, Any], state: str, message: str = "", left_out: Any = ()) -> None:
    previous = session_state.get(SAVE_STATUS) or {}
    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    session_state[SAVE_STATUS] = {
        "state": state,
        "message": message,
        "left_out": list(left_out),
        "last_saved_at": now if state == "saved" else previous.get("last_saved_at"),
    }


def _failure_message(exc: Exception) -> str:
    text = str(exc)
    if "Unauthorized session" in text or "session" in text.lower() and "expired" in text.lower():
        return "Your sign-in is no longer valid. Sign in again in another tab, then copy across anything you need from here."
    if "SUBSCRIPTION_EXPIRED" in text:
        return "Your subscription has expired, so changes are no longer saved."
    if "size limit" in text:
        return "The workspace is too large to save."
    return "The storage service did not confirm the save. The app tries again on your next action."


def save_user_workspace(
    username: str,
    session_state: MutableMapping[str, Any],
    db_path: str = "enterprise_full_workspace.db",
) -> bool:
    """Save the workspace. True means the storage service confirmed it, or nothing had changed.

    The reason for a False result is in ``session_state[SAVE_STATUS]``.
    """
    if not username or username == "Guest Visitor":
        return False
    if session_state.get(RESTORE_FAILED):
        _record_status(session_state, "blocked", "Your saved workspace could not be opened, so nothing is saved over it.")
        return False
    # A custom db_path is used by local/regression tests and intentionally
    # bypasses the remote backend. The deployed application uses the default
    # enterprise_full_workspace.db path and therefore uses Supabase.
    remote_mode = durable_backend_configured() and db_path == "enterprise_full_workspace.db"
    if remote_mode and session_state.get("authenticated") and session_state.get(LOADED_FOR) != username:
        # The session still holds defaults, or another account's work.
        return False
    try:
        # Most Streamlit interactions rerun the script without changing the
        # durable workspace. Avoid serializing large Excel-backed DataFrames on
        # those no-op reruns (chart filters, tab switches, UI interactions).
        change_signature = _workspace_change_signature(session_state)
        if session_state.get("_shoir_persist_change_signature") == change_signature:
            return True
        payload, too_large, unsupported = build_snapshot(session_state, _excluded, MAX_SNAPSHOT_BYTES)
        unread = {
            key: stored for key, stored in (session_state.get(UNREAD_ITEMS) or {}).items() if key not in session_state
        }
        if unread:
            # Keep what this release could not read, so that saving does not delete it.
            payload = json.dumps({**json.loads(payload), **unread}, ensure_ascii=False, separators=(",", ":"))
        if remote_mode:
            # In durable mode, never silently persist to shared/ephemeral SQLite.
            # A failed cloud write must stay a failed cloud write.
            if not save_remote_workspace(username, payload):
                raise RuntimeError("The storage service did not confirm the save.")
        else:
            # Local development fallback only. A deployed Streamlit instance should
            # configure a managed database because local files are ephemeral.
            ensure_workspace_state_db(db_path)
            now = _dt.datetime.now(_dt.timezone.utc).isoformat()
            with sqlite3.connect(db_path, timeout=15) as conn:
                conn.execute(
                    """
                    INSERT INTO workspace_states (username, state_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(username) DO UPDATE SET
                        state_json = excluded.state_json,
                        updated_at = excluded.updated_at
                    """,
                    (username.strip().lower(), payload, now),
                )
                conn.commit()
        session_state["_shoir_persist_change_signature"] = change_signature
        _record_status(
            session_state, "saved",
            "Too large to save: " + ", ".join(too_large) + ". Export these before you leave." if too_large else "",
            [*too_large, *unsupported],
        )
        _persist_domain_manifest(username, session_state, db_path)
        return True
    except WorkspaceConflict:
        _record_status(
            session_state, "conflict",
            "This workspace was changed in another tab or device after you opened it here.",
        )
        return False
    except Exception as exc:
        # Workspace persistence should never crash the engineering application.
        _record_status(session_state, "failed", _failure_message(exc))
        return False


def restore_user_workspace(
    username: str,
    session_state: MutableMapping[str, Any],
    db_path: str = "enterprise_full_workspace.db",
) -> RestoreResult:
    """Load the saved workspace into the session before any widget is drawn."""
    if not username or username == "Guest Visitor":
        return RestoreResult("empty")
    try:
        remote_mode = durable_backend_configured() and db_path == "enterprise_full_workspace.db"
        if remote_mode:
            # A configured managed backend is authoritative. Do not fall back
            # to SQLite when the remote record is missing or temporarily empty;
            # doing so can resurrect stale cross-user/local state after a restart.
            stored = load_remote_workspace(username)
        else:
            ensure_workspace_state_db(db_path)
            with sqlite3.connect(db_path, timeout=15) as conn:
                row = conn.execute(
                    "SELECT state_json FROM workspace_states WHERE username = ?",
                    (username.strip().lower(),),
                ).fetchone()
            stored = row[0] if row else None
        if not stored:
            return RestoreResult("empty")
        payload = json.loads(stored)
        if not isinstance(payload, dict):
            raise ValueError("The saved workspace is not a JSON object.")
        values, unread = read_snapshot(payload, _excluded)
    except Exception:
        return RestoreResult("failed")
    for key, value in values.items():
        # Load persisted workspace values before module widgets are rendered.
        # This intentionally replaces initial defaults on first login.
        session_state[key] = value
    if unread:
        session_state[UNREAD_ITEMS] = unread
    return RestoreResult("loaded", tuple(sorted(unread)))


def load_user_workspace(
    username: str,
    session_state: MutableMapping[str, Any],
    db_path: str = "enterprise_full_workspace.db",
) -> bool:
    """True when a saved workspace was restored. Use ``restore_user_workspace`` to tell why not."""
    return restore_user_workspace(username, session_state, db_path).status == "loaded"
