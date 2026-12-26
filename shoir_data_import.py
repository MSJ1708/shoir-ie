"""Bring tables and settings back from the customer's own export (``shoir_data_export.py``).

The customer picks what comes back, and can undo it. A file is taken only if its seal shows that this account made it and that
nobody changed it: a list of forbidden names could never stop every made-up result. Who is signed in, the plan and secrets are
still never taken. Nor are records, logs, histories and approvals, because an old one could stand for something that has since
been withdrawn. They stay in the file as CSV.
"""
from __future__ import annotations

import copy
import hmac
import io
import json
import re
from typing import Any, MutableMapping

import pandas as pd
import streamlit as st

import workspace_persistence as store
from shoir_data_export import FORMAT, check_export, seal
from shoir_operations import record_failure
from shoir_records import SNAPSHOT_PREFIX
from shoir_safe_archive import SafeZipFile, UnsafeArchive
from workspace_persistence import SEAL_KEY, seal_values
from workspace_snapshot import EARLIER_PREFIX, KEPT_PREFIX, is_secret, read_snapshot

MAX_WORKSPACE_BYTES, MAX_MANIFEST_BYTES = 32_000_000, 5_000_000
_BEFORE = "_workspace_before_bring_back"  # The prefix keeps these out of the saved workspace.
_OPENED = "_workspace_opened_export"
_CHOSEN, _UPLOAD = "shoir_shell_bring_back_choice", "shoir_shell_bring_back_file"


# What someone could rely on as proof that a thing was done, checked or approved, and what belongs to the account.
_PROOF = re.compile(r"approv|audit|ledger|history|evidence|sign_?off|provenance|receipt|manifest|certif|verified|(?:^|_)log(?:s|ged)?(?:_|$)|^user_|workspace_users")
_PROOF_INSIDE = re.compile(r"approv|ledger|sign_?off|certif|verified")


def _is_proof(key: str) -> bool:
    return bool(_PROOF.search(key.lower()))


def _not_taken(key: str) -> bool:
    return key == SEAL_KEY or store._excluded(key) or _is_proof(key) or key.startswith((SNAPSHOT_PREFIX, KEPT_PREFIX, EARLIER_PREFIX))


def _holds_proof(value: Any, depth: int = 0) -> bool:
    """True for a result that has a filled approval or ledger inside."""
    if isinstance(value, dict):
        return depth > 12 or any((_PROOF_INSIDE.search(str(key).lower()) and _filled(item)) or _holds_proof(item, depth + 1) for key, item in value.items())
    return isinstance(value, (list, tuple)) and (depth > 12 or any(_holds_proof(item, depth + 1) for item in value))


def _filled(value: Any) -> bool:
    if isinstance(value, (pd.DataFrame, pd.Series)):
        return not value.empty
    return value is not None and value is not False and value not in ("", 0) and not (isinstance(value, (list, tuple, dict, set)) and not value)


def open_export(content: bytes, session_state: Any) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Return ``(values, manifest, not_available)``. Raises ``ValueError`` with a reason for the customer."""
    foreign = "This is not a data file from Shoir-IE."
    changed = ("Nothing is taken from this file. It was changed, was made by another account, or was made while your work could not be saved. "
               "Import the tables you need from their CSV files.")
    try:
        with SafeZipFile(io.BytesIO(content)) as archive:
            parts = archive.infolist()
            sizes = {part.filename: part.file_size for part in parts}
            if len(sizes) != len(parts) or not {"manifest.json", "workspace.json"} <= set(sizes) or sizes["manifest.json"] > MAX_MANIFEST_BYTES:
                raise ValueError(foreign)
            # The seal comes first: until it fits, nothing of the file is unpacked or trusted except its list of files.
            listing = archive.read("manifest.json")
            given = archive.read("seal.txt").decode("ascii", "replace") if 0 < sizes.get("seal.txt", 0) < 200 else ""
            if not any(hmac.compare_digest(seal(key, listing).encode(), given.encode()) for key in seal_values(session_state.get(SEAL_KEY))):
                raise ValueError(changed)
            manifest = json.loads(listing)
            if manifest.get("format") != FORMAT:
                raise ValueError("This file comes from another version of Shoir-IE. Import the tables you need from their CSV files.")
            if sizes != {"manifest.json": len(listing), "seal.txt": sizes["seal.txt"], **{entry["path"]: entry["bytes"] for entry in manifest["files"]}}:
                raise ValueError(changed)
            if sizes["workspace.json"] > MAX_WORKSPACE_BYTES:
                raise ValueError("The workspace in this file is larger than the app accepts. Import the tables you need from their CSV files.")
            if check_export(content):
                raise ValueError(changed)
            payload = json.loads(archive.read("workspace.json"))
    except UnsafeArchive as exc:
        raise ValueError(str(exc)) from exc
    except ValueError:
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
    owner, before = session_state.get(_BEFORE) or (None, {})
    # After several steps, Undo still goes back to what was there before the first one.
    kept = before if owner == session_state.get("current_user") else {}
    session_state[_BEFORE] = (session_state.get("current_user"), {**{name: (name in session_state, session_state.get(name)) for name in names}, **kept})
    for name in names:
        session_state[name] = copy.deepcopy(values[name])  # A later change on the screen must not change the opened file.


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
                    opened = (username, upload.file_id, *open_export(upload.getvalue(), st.session_state))
                except ValueError as exc:
                    st.error(str(exc))
                    opened = None
                except Exception as exc:
                    st.error(f"This file cannot be read. Nothing was changed. Reference for support: {record_failure('data_import.open', exc)}")
                    opened = None
                if opened:
                    st.session_state[_OPENED] = opened
            if opened:
                _render_choice(*opened[2:])
        owner, before = st.session_state.get(_BEFORE) or (None, {})
        if before and owner == username:
            st.success(f"Brought back: {len(before)}. They are on your screen now and become part of your next save, unless the app says "
                       "that they are too large for it. Undo puts back what was there before, for all of them, until you sign out. "
                       "Changes you made to them since then are lost.")
            st.button("Undo all", key="shoir_shell_bring_back_undo", on_click=undo, args=(st.session_state,))


def _render_choice(values: dict[str, Any], manifest: dict[str, Any], missing: list[str]) -> None:
    st.caption(f"Made {str(manifest.get('created_at', ''))[:16].replace('T', ' ')} UTC.")
    if missing:
        st.warning("These cannot be brought back from here. Import their CSV files from the .zip instead.")
        st.dataframe(pd.DataFrame({"Name": missing}), hide_index=True)
    if not values:
        st.info("There is nothing in this file that can be brought back.")
        return
    st.dataframe(pd.DataFrame([{"Name": name, "What it is": _kind(value), "Replaces what you have now": "Yes" if name in st.session_state else "No"}
                               for name, value in sorted(values.items())]), hide_index=True)
    st.multiselect("What to bring back", sorted(values), key=_CHOSEN)
    st.button("Bring back what I picked", key="shoir_shell_bring_back_do", on_click=_take_chosen,
              disabled=not st.session_state.get(_CHOSEN))
