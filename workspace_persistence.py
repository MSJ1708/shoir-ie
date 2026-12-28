"""Save and restore each user's workspace.

The Streamlit session is temporary. This module stores it as one snapshot per
user, in the managed backend, or in SQLite for local development.

Three outcomes of a restore are kept apart: loaded, empty (nothing saved yet)
and failed. After a failure nothing is saved for the rest of the session,
because the screen shows defaults and saving them would replace the user's work.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, MutableMapping

import numpy as np
import pandas as pd

from durable_account_store import (
    WorkspaceConflict,
    durable_backend_configured,
    load_remote_workspace,
    peek_remote_workspace,
    save_remote_workspace,
)
from shoir_records import (
    SNAPSHOT_PREFIX,
    Restored,
    account_lock,
    aside_items,
    clear_aside,
    digests,
    export_records,
    file_version,
    import_records,
    mark_stored,
    note_sent,
    read_table,
    read_table_preview,
    stored_version,
)
from workspace_snapshot import (
    EARLIER_PREFIX,
    KEPT_PREFIX,
    build_snapshot,
    earlier_item,
    earlier_names,
    is_identity_key,
    is_widget_event,
    keep_aside,
    pressed_widget_keys,
    read_snapshot,
    reopen_kept,
)

# The edge function refuses more than 8 MiB. Stay below it so that an oversized
# table is left out and named here, not rejected together with everything else.
MAX_SNAPSHOT_BYTES = 7_900_000
LOADED_FOR = "_workspace_loaded_for_user"
RESTORE_FAILED = "_workspace_restore_failed"
SAVE_STATUS = "_workspace_save_status"
_SET_ASIDE = "_workspace_set_aside_tables"
UNREAD_ITEMS = "_workspace_unread_items"
_RECORDS = "_workspace_records"
# Random values of this account, saved with its workspace and never shown or exported. The app signs each data file with the
# first one, so that it can tell its own unchanged file from one that somebody edited (shoir_data_import.py).
SEAL_KEY = "own_file_seal"
_MAX_SEALS = 20


@dataclass(frozen=True)
class RestoreResult:
    status: str  # "loaded", "empty" or "failed"
    unread: tuple[str, ...] = field(default=())
    combined: tuple[str, ...] = field(default=())  # Record tables changed both here and in the stored workspace.
    replaced: tuple[str, ...] = field(default=())  # Those in which one record had two versions.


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
    # The read of a source before the current one, with its address. It is only for the comparison in this session.
    "_connector_sample_before",
    "_connector_sample_latest",
    # The Copilot package of earlier versions. It holds plotly.js (over a megabyte), is made again on a click, and a
    # saved copy could push a customer's table out of the workspace (the largest item is dropped first).
    "copilot_orchestrator_export",
    # The graph of the last Copilot run, as JSON. On a large table it has a point for every row (over a megabyte). A new run makes
    # it again, and the run it belongs to cannot be saved (it holds plotly figures), so a restored copy is never used.
    "copilot_orchestrator_figure_json",
    # The workbook and the evidence package that the Excel page made on a click (over a megabyte together). The page makes them
    # again on a click and says so when they are not there. The cleaned tables of the import stay saved, in another key.
    "excel_studio_safe_files",
}

_PREFIX_EXCLUDE = (
    "signin_",
    "reg_",
    "payment_",
    "change_password_",
    # Renewal form widgets are Streamlit-owned state, not durable workspace data.
    "active_renewal_",
    # Chat discovery selectors/text inputs are transient widget state.
    "copilot_chat_module_",
    "copilot_chat_tool_",
    "uploaded_",
    "_workspace_",
    # An address typed here can hold a password, and people paste tokens. The tested connection is kept in the records.
    "conn_wizard_",
    "conn_token",
    # Stored beside the session values; see shoir_records.
    SNAPSHOT_PREFIX,
    # Recomputed from the module's data.
    "module_parity_result_cache_",
    # Chart files and chart data made by a button of the live visualization studio. They are made again on a click, and a
    # chart page with plotly.js is several megabytes.
    "liveviz_html_bytes_",
    "liveviz_csv_bytes_",
    # The JSON of the last chart that the live visual studio drew, one key for each module (117 KB for a table of 50,500 rows).
    # The studio sets it again each time it draws a chart, and the module page reads it a few lines later in the same run, so a
    # saved copy is not needed. Where the studio draws nothing in a run (it raised), a saved copy would be read as the chart of
    # that run, and it belongs to an earlier table; the page handles a missing key. The keys of the modules that a customer
    # opened add up and could push their table out.
    "liveviz_last_figure_json_",
    # The ZIP that a workbench tool made for its download button (tool T087). It is made again by running the tool, and with a
    # large result table it is over a megabyte. The page says so when the result is there and the file is not.
    "shoir_tool_bundle_bytes_",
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
    "FormSubmitter:",
    "first_steps_",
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
    # What is ticked for removal in the Digital Thread. The removed entries themselves are kept in global_thread_removed.
    "global_thread_remove_",
    "global_thread_back_",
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

def _dataframe_content_signature(frame: pd.DataFrame) -> str:
    """Hash DataFrame values and schema so in-place cell edits cannot be skipped.

    pandas' vectorized hashing is materially faster than serializing a frame to
    JSON. Object columns containing unhashable cells (lists/dicts) use a JSON
    fallback.
    """
    metadata = {
        "shape": tuple(frame.shape),
        "columns": [repr(column) for column in frame.columns],  # The heading 1 is not the heading "1".
        "dtypes": [str(dtype) for dtype in frame.dtypes],
        "kinds": [pd.api.types.infer_dtype(frame.iloc[:, i], skipna=False) for i, dtype in enumerate(frame.dtypes) if dtype == object],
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
                    [repr(k), normalize(v, depth + 1)]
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
    pressed = pressed_widget_keys(session_state)
    for key, value in session_state.items():
        key = str(key)
        if _excluded(key) or key in pressed or is_widget_event(value):  # None of these is saved, so none of them is a change.
            continue
        if isinstance(value, pd.DataFrame):
            parts.append(f"DF|{key}|{_dataframe_content_signature(value)}")
        elif isinstance(value, pd.Series):
            parts.append(f"SER|{key}|{_series_content_signature(value)}")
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

def _names(keys: list[str]) -> str:
    names = [
        f"the earlier version of {key.removeprefix(EARLIER_PREFIX + SNAPSHOT_PREFIX).rpartition('#')[0]}"
        if key.startswith(EARLIER_PREFIX) else key.removeprefix(SNAPSHOT_PREFIX) for key in keys
    ]
    return ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")


def _record_status(session_state: MutableMapping[str, Any], state: str, message: str = "", left_out: Any = ()) -> None:
    previous = session_state.get(SAVE_STATUS) or {}
    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    session_state[SAVE_STATUS] = {
        "state": state,
        "message": message,
        "left_out": list(left_out),
        "last_saved_at": now if state == "saved" else previous.get("last_saved_at"),
    }


def _current_records(username: str, session_state: MutableMapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The account's records and the names of tables that are too large. Read again only when its file has changed."""
    version = file_version(username)
    cached = session_state.get(_RECORDS)
    if cached and cached[0] == version:
        return cached[1]
    records = export_records(username)
    session_state[_RECORDS] = (version, records)
    return records


def _open_payload(username: str, stored: str | None) -> tuple[dict[str, Any], dict[str, Any], Restored]:
    """Bring the stored records into the account's file. Return the payload, the kept items and the outcome."""
    payload = json.loads(stored) if stored else {}
    if not isinstance(payload, dict):
        raise ValueError("The saved workspace is not a JSON object.")
    payload, kept = reopen_kept(payload)
    def name_aside(result: Restored) -> dict[str, Any]:
        return {
            **keep_aside({SNAPSHOT_PREFIX + table: item for table, item in result.unread.items()}),
            **keep_aside({SNAPSHOT_PREFIX + table: item for table, item in result.replaced.items()}, EARLIER_PREFIX),
        }

    outcome = import_records(username, {
        key[len(SNAPSHOT_PREFIX):]: item for key, item in payload.items() if key.startswith(SNAPSHOT_PREFIX)
    }, name_aside)
    kept.update(name_aside(outcome))
    # Items set aside at an earlier sign-in whose save was never confirmed: they exist only in this account's file.
    kept.update(aside_items(username))
    return payload, kept, outcome


def earlier_version_names(session_state: MutableMapping[str, Any]) -> dict[str, str]:
    """Return ``{key: table}`` for records of which another version is in use. Nothing is opened."""
    return earlier_names(session_state.get(UNREAD_ITEMS) or {}, SNAPSHOT_PREFIX)


def open_earlier_version(
    session_state: MutableMapping[str, Any], key: str, limit: int | None = None,
) -> tuple[str, pd.DataFrame, int]:
    """Open one earlier version. Return its table, its first ``limit`` rows (all if None) and its number of rows.

    Raises ``ValueError`` if the version is not there or is damaged, whatever the cause.
    """
    names = earlier_version_names(session_state)
    if key not in names:
        raise ValueError("This earlier version is no longer there.")
    try:
        item = earlier_item(session_state.get(UNREAD_ITEMS) or {}, key)
        if limit is None:
            columns, rows = read_table(item)
            total = len(rows)
        else:
            columns, rows, total = read_table_preview(item, limit)
        if len(set(columns)) != len(columns):
            raise ValueError("duplicate column names")
        return names[key], pd.DataFrame(rows, columns=columns), total
    except Exception as exc:
        raise ValueError("This earlier version is damaged and cannot be opened. It can still be removed.") from exc


def earlier_versions(session_state: MutableMapping[str, Any]) -> dict[str, tuple[str, pd.DataFrame]]:
    """Return ``{key: (table, rows)}`` for every earlier version that can be opened. Opens all of them."""
    found = {}
    for key in earlier_version_names(session_state):
        try:
            table, rows, _ = open_earlier_version(session_state, key)
        except ValueError:
            continue
        found[key] = (table, rows)
    return found


def remove_earlier_version(session_state: MutableMapping[str, Any], key: str) -> None:
    """Forget one earlier version. The next save removes it from the stored workspace."""
    session_state[UNREAD_ITEMS] = {
        name: item for name, item in (session_state.get(UNREAD_ITEMS) or {}).items() if name != key
    }
    session_state.pop("_shoir_persist_change_signature", None)


def seal_values(value: Any) -> list[str]:
    """The account's seal values. There are several after two tabs each made a data file before either had saved."""
    return [part for part in value.split(" ") if re.fullmatch(r"[0-9a-f]{64}", part)] if isinstance(value, str) else []


def keep_stored_seals(username: str, session_state: MutableMapping[str, Any]) -> None:
    """Before the stored workspace is replaced: take its seal values over, so that earlier data files still open."""
    stored = json.loads(load_remote_workspace(username) or "{}")
    values = dict.fromkeys([*seal_values(session_state.get(SEAL_KEY)), *seal_values(stored.get(SEAL_KEY))])
    if values:
        session_state[SEAL_KEY] = " ".join(list(values)[:_MAX_SEALS])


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
    # Two tabs of one account take turns, so that neither stores the records half replaced.
    with account_lock(username) if remote_mode else contextlib.nullcontext():
        return _save(username, session_state, db_path, remote_mode)


def _save(username: str, session_state: MutableMapping[str, Any], db_path: str, remote_mode: bool) -> bool:
    try:
        # Most Streamlit interactions rerun the script without changing the
        # durable workspace. Avoid serializing large Excel-backed DataFrames on
        # those no-op reruns (chart filters, tab switches, UI interactions).
        change_signature = _workspace_change_signature(session_state)
        records, records_too_large = {}, []
        if remote_mode:
            if stored_version(username) is None:
                # The account's file disappeared after sign-in. Saving now would remove the stored records.
                _, kept, outcome = _open_payload(username, peek_remote_workspace(username))
                session_state[UNREAD_ITEMS] = {**(session_state.get(UNREAD_ITEMS) or {}), **kept}
                # Kept until a save is confirmed, so that a failed or conflicting first save does not lose the notice.
                session_state[_SET_ASIDE] = sorted({*(session_state.get(_SET_ASIDE) or ()), *outcome.replaced})
            records, records_too_large = _current_records(username, session_state)
        exported = digests(records)
        records_stored = not remote_mode or exported == stored_version(username)["exported"]
        if records_stored and session_state.get("_shoir_persist_change_signature") == change_signature:
            return True
        payload, too_large, unsupported, secret = build_snapshot(
            session_state, _excluded, MAX_SNAPSHOT_BYTES,
            {**{SNAPSHOT_PREFIX + table: item for table, item in records.items()}, **(session_state.get(UNREAD_ITEMS) or {})},
        )
        if remote_mode:
            # In durable mode, never silently persist to shared/ephemeral SQLite.
            # A failed cloud write must stay a failed cloud write.
            sent = {table: name for table, name in exported.items() if SNAPSHOT_PREFIX + table not in too_large}
            note_sent(username, sent)
            if not save_remote_workspace(username, payload):
                raise RuntimeError("The storage service did not confirm the save.")
            mark_stored(username, exported, sent)
            # What the storage service now holds no longer needs the copy in the account's file.
            clear_aside(username, keep=too_large)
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
        too_large += [SNAPSHOT_PREFIX + table for table in records_too_large]
        set_aside = session_state.pop(_SET_ASIDE, None) or []
        message = " ".join(text for text in (
            f"Your records of {', '.join(set_aside)} were different from the saved ones. One version is in use and the "
            "other is under Earlier versions of records in Edit Account." if set_aside else "",
            f"Too large to save: {_names(too_large)}. Export these before you leave." if too_large else "",
            f"Not saved because the name suggests a password or key: {_names(secret)}." if secret else "",
            f"Not saved because the app cannot store this kind of value: {_names(unsupported)}." if unsupported else "",
        ) if text)
        _record_status(session_state, "saved", message, [*too_large, *secret, *unsupported])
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
            if remote_mode:
                _open_payload(username, None)
            return RestoreResult("empty")
        outcome = Restored()
        if remote_mode:
            payload, kept, outcome = _open_payload(username, stored)
        else:
            payload, kept = reopen_kept(json.loads(stored))
        values, unread = read_snapshot(payload, _excluded)
        kept.update(keep_aside(unread))
    except Exception:
        return RestoreResult("failed")
    for key, value in values.items():
        # Load persisted workspace values before module widgets are rendered.
        # This intentionally replaces initial defaults on first login.
        session_state[key] = value
    if kept:
        session_state[UNREAD_ITEMS] = kept
    # Items that an earlier sign-in set aside and no confirmed save holds yet are still waiting; say so again.
    waiting_unread = {key.removeprefix(KEPT_PREFIX + SNAPSHOT_PREFIX).rpartition("#")[0] for key in kept
                      if str(key).startswith(KEPT_PREFIX + SNAPSHOT_PREFIX)}
    waiting_replaced = set(earlier_names(kept, SNAPSHOT_PREFIX).values())
    return RestoreResult(
        "loaded", tuple(sorted({*unread, *outcome.unread, *waiting_unread})), tuple(sorted(outcome.combined)),
        tuple(sorted({*outcome.replaced, *waiting_replaced})),
    )


def load_user_workspace(
    username: str,
    session_state: MutableMapping[str, Any],
    db_path: str = "enterprise_full_workspace.db",
) -> bool:
    """True when a saved workspace was restored. Use ``restore_user_workspace`` to tell why not."""
    return restore_user_workspace(username, session_state, db_path).status == "loaded"
