"""Persistent per-user Shoir-IE workspace state.

The Streamlit session is ephemeral. This module snapshots the user's
workspace state into SQLite so a later login restores the same dashboard
inputs, tables, selections, research state, and Copilot conversation.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import sqlite3
import base64
from io import StringIO
from typing import Any, MutableMapping

import numpy as np
import pandas as pd

from durable_account_store import durable_backend_configured, save_remote_workspace, load_remote_workspace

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
    # Authentication/session material must never enter durable workspace JSON.
    # A later login creates a fresh server token; hydrating an old/revoked token
    # here would overwrite it and make every subsequent workspace call return 401.
    "remote_session_token",
    "renewal_session_token",
    "access_token",
    "refresh_token",
    "session_token",
    "api_secret",
    "password",
    "password_hash",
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
    "token_",
    "secret_",
    "password_",
    "reg_",
    "payment_",
    # Renewal proof/reference controls are transient Streamlit widget state.
    "active_renewal_",
    # Copilot dynamic catalogue/search controls are recreated by Streamlit.
    "copilot_chat_",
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
    # Normalize names before exact/prefix comparisons so differently-cased
    # credential keys cannot bypass the top-level snapshot filter.
    lowered = str(key).casefold()
    exact_exclusions = {item.casefold() for item in _EXACT_EXCLUDE | _ACTION_KEYS}
    return (
        lowered in exact_exclusions
        or _excluded_nested(lowered)
        or any(lowered.startswith(prefix.casefold()) for prefix in _PREFIX_EXCLUDE)
        or lowered.startswith(("download_", "upload_"))
        or lowered.endswith(("_button", "_btn", "_submit"))
    )


def _excluded_nested(key: str) -> bool:
    """Remove credential-like nested keys without dropping workspace metadata."""
    lowered = str(key).casefold()
    exact_credentials = {
        "remote_session_token", "renewal_session_token", "access_token",
        "refresh_token", "session_token", "id_token", "api_secret",
        "client_secret", "password", "password_hash", "secret",
        "service_role_key", "supabase_service_role_key",
        "authorization", "cookie", "private_key", "private_key_pem",
    }
    return (
        lowered in exact_credentials
        or lowered.startswith((
            "token_", "secret_", "password_", "credential_",
            "authorization_", "cookie_", "private_key_",
        ))
        or lowered.endswith((
            "_token", "_secret", "_password", "_credential",
            "_client_secret", "_service_role_key",
        ))
    )

def _pack(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, bytes):
        return {"__type__": "bytes", "value": base64.b64encode(value).decode("ascii")}
    if isinstance(value, float):
        return None if np.isnan(value) else value
    if isinstance(value, np.generic):
        return _pack(value.item())
    if isinstance(value, pd.DataFrame):
        return {
            "__type__": "dataframe",
            "value": value.to_json(orient="split", date_format="iso", double_precision=15),
            # Preserve column dtypes because JSON can infer integral-valued floats as integers.
            "dtypes": [str(dtype) for dtype in value.dtypes],
        }
    if isinstance(value, pd.Series):
        return {
            "__type__": "series",
            "value": value.to_json(date_format="iso"),
        }
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return {"__type__": "datetime", "value": value.isoformat()}
    if isinstance(value, dict):
        return {
            "__type__": "dict",
            "value": {
                str(k): _pack(v)
                for k, v in value.items()
                if not _excluded_nested(str(k))
            },
        }
    if isinstance(value, list):
        return {"__type__": "list", "value": [_pack(v) for v in value]}
    if isinstance(value, tuple):
        return {"__type__": "tuple", "value": [_pack(v) for v in value]}
    if isinstance(value, set):
        return {"__type__": "set", "value": [_pack(v) for v in value]}
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError, OverflowError):
        return None

def _unpack(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    if "__type__" not in value:
        # Also sanitize legacy/raw dictionaries that were not wrapped by _pack.
        return {
            key: _unpack(item)
            for key, item in value.items()
            if not _excluded_nested(str(key))
        }
    kind = value["__type__"]
    payload = value.get("value")
    if kind == "bytes":
        return base64.b64decode(payload)
    if kind == "dataframe":
        frame = pd.read_json(StringIO(payload), orient="split")
        saved_dtypes = value.get("dtypes")
        if isinstance(saved_dtypes, list) and len(saved_dtypes) == len(frame.columns):
            for column, dtype in zip(frame.columns, saved_dtypes):
                try:
                    frame[column] = frame[column].astype(dtype)
                except (TypeError, ValueError, OverflowError) as exc:
                    # Keep workspace loading recoverable for types not supported by
                    # a future/pandas-specific dtype. Make the loss visible in logs.
                    import warnings
                    warnings.warn(
                        f"Could not restore saved dtype {dtype!r} for workspace column {str(column)!r}; "
                        "the parsed dtype was retained.",
                        RuntimeWarning,
                        stacklevel=2,
                    )
        return frame
    if kind == "series":
        return pd.read_json(StringIO(payload), typ="series")
    if kind == "datetime":
        try:
            return _dt.datetime.fromisoformat(payload)
        except ValueError:
            return payload
    if kind == "dict":
        # Older snapshots may already contain credentials. Filter on hydration too.
        return {
            key: _unpack(item)
            for key, item in payload.items()
            if not _excluded_nested(str(key))
        }
    if kind == "list":
        return [_unpack(v) for v in payload]
    if kind == "tuple":
        return tuple(_unpack(v) for v in payload)
    if kind == "set":
        return set(_unpack(v) for v in payload)
    return payload

def ensure_workspace_state_db(db_path: str = "enterprise_full_workspace.db") -> None:
    with sqlite3.connect(db_path, timeout=15) as conn:
        conn.execute(_STATE_TABLE_SQL)
        conn.commit()

def _snapshot(session_state: MutableMapping[str, Any]) -> dict[str, Any]:
    result = {}
    for key, value in session_state.items():
        key = str(key)
        if _excluded(key):
            continue
        packed = _pack(value)
        try:
            json.dumps(packed)
            result[key] = packed
        except (TypeError, ValueError, OverflowError):
            continue
    return result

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
                    if not _excluded_nested(str(k))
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
        if _excluded(key) or key.startswith("_shoir_persist_"):
            continue
        if isinstance(value, pd.DataFrame):
            parts.append(f"DF|{key}|{id(value)}|{_dataframe_content_signature(value)}")
        elif isinstance(value, pd.Series):
            parts.append(f"SER|{key}|{id(value)}|{_series_content_signature(value)}")
        elif isinstance(value, (dict, list, tuple, set)):
            parts.append(f"C|{key}|{type(value).__name__}|{_nested_value_signature(value)}")
        else:
            try:
                parts.append(f"V|{key}|{type(value).__name__}|{repr(value)[:1000]}")
            except Exception:
                parts.append(f"V|{key}|{type(value).__name__}")
    return hashlib.sha1("\n".join(sorted(parts)).encode("utf-8", errors="replace")).hexdigest()

def save_user_workspace(
    username: str,
    session_state: MutableMapping[str, Any],
    db_path: str = "enterprise_full_workspace.db",
) -> bool:
    if not username or username == "Guest Visitor":
        return False
    try:
        # Most Streamlit interactions rerun the script without changing the
        # durable workspace. Avoid serializing large Excel-backed DataFrames on
        # those no-op reruns (chart filters, tab switches, UI interactions).
        change_signature = _workspace_change_signature(session_state)
        prior_signature = session_state.get("_shoir_persist_change_signature")
        if prior_signature == change_signature:
            return True
        payload = json.dumps(_snapshot(session_state), ensure_ascii=False, separators=(",", ":"))
        # A custom db_path is used by local/regression tests and intentionally
        # bypasses the remote backend. The deployed application uses the default
        # enterprise_full_workspace.db path and therefore uses Supabase.
        remote_mode = durable_backend_configured() and db_path == "enterprise_full_workspace.db"
        if remote_mode:
            # In durable mode, never silently persist to shared/ephemeral SQLite.
            # A failed cloud write must stay a failed cloud write.
            ok = bool(save_remote_workspace(username, payload))
            if ok:
                session_state["_shoir_persist_change_signature"] = change_signature
                _persist_domain_manifest(username, session_state, db_path)
            return ok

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
        _persist_domain_manifest(username, session_state, db_path)
        return True
    except Exception:
        # Workspace persistence should never crash the engineering application.
        return False

def load_user_workspace(
    username: str,
    session_state: MutableMapping[str, Any],
    db_path: str = "enterprise_full_workspace.db",
) -> bool:
    if not username or username == "Guest Visitor":
        return False
    try:
        remote_mode = durable_backend_configured() and db_path == "enterprise_full_workspace.db"
        if remote_mode:
            # A configured managed backend is authoritative. Do not fall back
            # to SQLite when the remote record is missing or temporarily empty;
            # doing so can resurrect stale cross-user/local state after a restart.
            remote_payload = load_remote_workspace(username)
            if not remote_payload:
                return False
            payload = json.loads(remote_payload)
        else:
            ensure_workspace_state_db(db_path)
            with sqlite3.connect(db_path, timeout=15) as conn:
                row = conn.execute(
                    "SELECT state_json FROM workspace_states WHERE username = ?",
                    (username.strip().lower(),),
                ).fetchone()
            if not row or not row[0]:
                return False
            payload = json.loads(row[0])
        for key, value in payload.items():
            if _excluded(str(key)):
                continue
            # Load persisted workspace values before module widgets are rendered.
            # This intentionally replaces initial defaults on first login.
            session_state[key] = _unpack(value)
        return True
    except Exception:
        return False
