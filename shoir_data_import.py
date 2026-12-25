"""Bring tables and settings back from the customer's own export (``shoir_data_export.py``).

The customer picks what comes back, and can undo it. The file is not trusted: only names that the app would save for this
customer are taken, never who is signed in, the plan, a secret or a pressed button. Records, logs, histories and approvals
are not brought back, because a file that anyone can edit must not become evidence. They stay in the file as CSV.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Any, MutableMapping

import pandas as pd
import streamlit as st

import workspace_persistence as store
from shoir_data_export import FORMAT, MAX_BYTES, check_export
from shoir_operations import record_failure
from shoir_records import SNAPSHOT_PREFIX
from workspace_snapshot import EARLIER_PREFIX, KEPT_PREFIX, is_secret, read_snapshot

MAX_WORKSPACE_BYTES, MAX_MANIFEST_BYTES, MAX_FILES = 64_000_000, 5_000_000, 5_000
_BEFORE = "_workspace_before_bring_back"  # The prefix keeps these out of the saved workspace.
_OPENED = "_workspace_opened_export"
_CHOSEN, _UPLOAD = "shoir_shell_bring_back_choice", "shoir_shell_bring_back_file"


# What someone could rely on as proof that a thing was done, checked or approved, and what belongs to the account.
_PROOF = re.compile(r"approv|audit|ledger|history|evidence|sign_?off|provenance|receipt|manifest|certif|verified|(?:^|_)log(?:s|ged)?(?:_|$)|^user_|workspace_users")
_PROOF_INSIDE = re.compile(r"approv|ledger|sign_?off|certif|verified")


def _is_proof(key: str) -> bool:
    return bool(_PROOF.search(key.lower()))


def _not_taken(key: str) -> bool:
    return store._excluded(key) or _is_proof(key) or key.startswith((SNAPSHOT_PREFIX, KEPT_PREFIX, EARLIER_PREFIX))


def _holds_proof(value: Any, depth: int = 0) -> bool:
    """True for a result that has a filled approval or ledger inside."""
    if isinstance(value, dict):
        return depth > 12 or any((_PROOF_INSIDE.search(str(key).lower()) and _filled(item)) or _holds_proof(item, depth + 1) for key, item in value.items())
    return isinstance(value, (list, tuple)) and (depth > 12 or any(_holds_proof(item, depth + 1) for item in value))


def _filled(value: Any) -> bool:
    if isinstance(value, (pd.DataFrame, pd.Series)):
        return not value.empty
    return value is not None and value is not False and value not in ("", 0) and not (isinstance(value, (list, tuple, dict, set)) and not value)


def open_export(content: bytes) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Return ``(values, manifest, not_available)``. Raises ``ValueError`` with a reason for the customer."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            parts = archive.infolist()
            sizes = {part.filename: part.file_size for part in parts}
            # A small file can claim to unpack to far more than the server has.
            if len(parts) > MAX_FILES or sum(part.file_size for part in parts) > 2 * MAX_BYTES:
                raise ValueError("This file unpacks to more than the app accepts.")
            if len(sizes) != len(parts) or not {"manifest.json", "workspace.json"} <= set(sizes):
                raise ValueError("This is not a data file from Shoir-IE.")
            if sizes["manifest.json"] > MAX_MANIFEST_BYTES or sizes["workspace.json"] > MAX_WORKSPACE_BYTES:
                raise ValueError("The workspace in this file is larger than the app accepts. Import the tables you need from their CSV files.")
            manifest = json.loads(archive.read("manifest.json"))
            if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
                raise ValueError("This is not a data file from Shoir-IE, or it comes from another version.")
            if check_export(content):
                raise ValueError("This file is damaged or was changed after it was made, so nothing is taken from it.")
            payload = json.loads(archive.read("workspace.json"))
            if not isinstance(payload, dict):
                raise ValueError("The workspace in this file cannot be read.")
    except ValueError as exc:
        if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
            raise ValueError("The workspace in this file cannot be read.") from exc
        raise
    except Exception as exc:
        raise ValueError("This file cannot be opened. Choose the .zip file that you downloaded under Your data.") from exc
    values, unread = read_snapshot(payload, _not_taken)
    with_proof = {name for name, value in values.items() if _holds_proof(value)}
    values = {name: value for name, value in values.items() if name not in with_proof}
    tables = {str(entry.get("item", "")).partition(" - ")[0] for entry in manifest["files"] if str(entry.get("path", "")).startswith("tables/")}
    return values, manifest, sorted(name for name in {*unread, *with_proof, *(tables - set(values))} if name and not _is_proof(name))


def _kind(value: Any) -> str:
    if isinstance(value, pd.DataFrame):
        return f"Table, {len(value):,} rows"
    if isinstance(value, dict) and any(isinstance(item, pd.DataFrame) for item in value.values()):
        return f"Workbook, {sum(isinstance(item, pd.DataFrame) for item in value.values())} sheets"
    return "Setting or result"


def bring_back(session_state: MutableMapping[str, Any], values: dict[str, Any], chosen: list[str]) -> None:
    """Put the chosen values on the screen, and keep what they replace for ``undo``."""
    names = [name for name in chosen if name in values and not _not_taken(name) and not is_secret(name, values[name]) and not _holds_proof(values[name])]
    session_state[_BEFORE] = (session_state.get("current_user"), {name: (name in session_state, session_state.get(name)) for name in names})
    for name in names:
        value = values[name]
        session_state[name] = value.copy(deep=True) if isinstance(value, pd.DataFrame) else value


def undo(session_state: MutableMapping[str, Any]) -> None:
    owner, before = session_state.pop(_BEFORE, (None, {}))
    if owner != session_state.get("current_user"):
        return
    for name, (was_there, value) in before.items():
        if was_there:
            session_state[name] = value
        else:
            session_state.pop(name, None)


def _take_chosen() -> None:
    # Runs before the page is drawn again: a value that a control on the page uses can only be set then.
    owner, _, values, _, _ = st.session_state.get(_OPENED) or (None, None, {}, {}, [])
    if owner and owner == st.session_state.get("current_user"):
        bring_back(st.session_state, values, list(st.session_state.get(_CHOSEN) or []))


def render_data_import() -> None:
    """The part of Edit Account where a customer brings data back from their own export."""
    username = str(st.session_state.get("current_user") or "")
    if not username or username == "Guest Visitor":
        return
    with st.expander("Bring data back from a downloaded file"):
        st.write("Choose a .zip file that you downloaded here before. You pick what comes back, and nothing changes until you do. "
                 "Records, logs, histories and approvals are not brought back; they stay in the file as CSV.")
        upload = st.file_uploader("Your data file (.zip)", type=["zip"], key=_UPLOAD)
        if upload is None:
            st.session_state.pop(_OPENED, None)
        else:
            opened = st.session_state.get(_OPENED)
            if not opened or opened[:2] != (username, upload.file_id):
                st.session_state.pop(_OPENED, None)
                try:
                    opened = (username, upload.file_id, *open_export(upload.getvalue()))
                except ValueError as exc:
                    st.error(str(exc))
                    opened = None
                except Exception as exc:
                    st.error(f"This file cannot be read. Nothing was changed. Reference for support: {record_failure('data_import.open', exc)}")
                    opened = None
                if opened:
                    st.session_state[_OPENED] = opened
            if opened:
                _render_choice(username, *opened[2:])
        owner, before = st.session_state.get(_BEFORE) or (None, {})
        if before and owner == username:
            st.success(f"Brought back: {len(before)}. They are on your screen now and become part of your next save. "
                       "What they replaced is kept until you sign out.")
            st.button("Undo", key="shoir_shell_bring_back_undo", on_click=undo, args=(st.session_state,))


def _render_choice(username: str, values: dict[str, Any], manifest: dict[str, Any], missing: list[str]) -> None:
    maker = str((manifest.get("account") or {}).get("username") or "")
    st.caption(f"Made {str(manifest.get('created_at', ''))[:16].replace('T', ' ')} UTC.")
    if maker and maker.lower() != username.lower():
        st.warning("This file was made by another account. Bring back only what you are allowed to use.")
    if missing:
        st.warning("Not possible for: " + ", ".join(missing[:20]) + (" and more" if len(missing) > 20 else "")
                   + ". Import their CSV files from the .zip instead.")
    if not values:
        st.info("There is nothing in this file that can be brought back.")
        return
    st.dataframe(pd.DataFrame([{"Name": name, "What it is": _kind(value), "Replaces what you have now": "Yes" if name in st.session_state else "No"}
                               for name, value in sorted(values.items())]), hide_index=True)
    st.multiselect("What to bring back", sorted(values), key=_CHOSEN)
    st.button("Bring back what I picked", key="shoir_shell_bring_back_do", on_click=_take_chosen,
              disabled=not st.session_state.get(_CHOSEN))
