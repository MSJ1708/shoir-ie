"""One file with everything the app holds of a customer's work, so that they can keep it or take it elsewhere.

The tables are CSV files that any program opens. ``workspace.json`` holds the exact values, in the form in which the app
stores them. ``manifest.json`` lists every file with its size, rows and SHA-256, and names what is not in the export.
Read ``check_export`` to see how the file proves that it is complete.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from typing import Any, MutableMapping

import pandas as pd
import streamlit as st

import workspace_persistence as store
from shoir_lineage import release
from shoir_records import SNAPSHOT_PREFIX, export_records, read_table
from shoir_safe_export import safe_csv
from workspace_snapshot import build_snapshot, is_secret

FORMAT = "shoir-ie-export-1"
MAX_BYTES = 150_000_000
_READY = "_workspace_export_ready"  # The prefix keeps it out of the saved workspace.
_ACCOUNT_FIELDS = {"username": "current_user", "email": "user_email", "plan": "user_tier", "role": "user_role",
                   "subscription_ends": "subscription_expires_at"}
NEVER_INCLUDED = (
    "Your password. It is stored only as a hash and cannot be read back.",
    "Sign-in sessions, tokens and connector secrets.",
    "The original files you uploaded. The app keeps the tables it read from them, not the files.",
    "Payment receipts and subscription requests. Ask the administrator for these.",
)
_README = """Your Shoir-IE data
==================

tables/          Your tables, one CSV file each.
records/         What you recorded in the modules, one CSV file per kind of record.
earlier_versions/  Other versions of records that were changed in two places.
workspace.json   The exact stored values, including settings and results.
account.json     Your account details as this session knows them.
manifest.json    Every file with its size, rows and SHA-256, and what is not in this export.

In the CSV files, text that a spreadsheet would run as a formula starts with an apostrophe. workspace.json has the
unchanged text. All times are UTC.
"""


def _file_name(folder: str, name: str, taken: set[str]) -> str:
    base = re.sub(r"[^\w.-]+", "_", str(name)).strip("._")[:80] or "table"
    path, number = f"{folder}/{base}.csv", 2
    while path.casefold() in taken:
        path, number = f"{folder}/{base}_{number}.csv", number + 1
    taken.add(path.casefold())
    return path


def _tables(session_state: MutableMapping[str, Any]) -> list[tuple[str, pd.DataFrame]]:
    """The customer's tables, also those inside a workbook."""
    found = []
    for key, value in session_state.items():
        key = str(key)
        if store._excluded(key) or is_secret(key, value):
            continue
        if isinstance(value, pd.DataFrame):
            found.append((key, value))
        elif isinstance(value, dict):
            found += [
                (f"{key} - {name}", frame) for name, frame in value.items()
                if isinstance(frame, pd.DataFrame) and not is_secret(name, frame)
            ]
    return found


def build_export(username: str, session_state: MutableMapping[str, Any], max_bytes: int = MAX_BYTES) -> tuple[bytes, dict[str, Any]]:
    """Return ``(zip_bytes, manifest)`` for one account. Raises ``ValueError`` when no account is signed in."""
    if not username or username == "Guest Visitor" or username != session_state.get("current_user"):
        raise ValueError("Sign in to export your data.")
    records, records_too_large = export_records(username)
    stored = {SNAPSHOT_PREFIX + table: item for table, item in records.items()}
    kept = session_state.get(store.UNREAD_ITEMS) or {}
    workspace, too_large, unsupported, secret = build_snapshot(session_state, store._excluded, max_bytes, {**stored, **kept})

    left_out = [{"item": key, "reason": reason} for reason, keys in (
        ("Larger than the export limit. Download it from its own module.", [*too_large, *records_too_large]),
        ("A kind of value that cannot be written to a file.", unsupported),
        ("Its name suggests a password or key.", secret),
    ) for key in keys]
    files: list[tuple[str, bytes, dict[str, Any]]] = []
    taken: set[str] = set()
    used = len(workspace.encode("utf-8"))

    def add_table(folder: str, name: str, frame: pd.DataFrame) -> None:
        nonlocal used
        try:
            # A table that is too large as a file must not take the memory of every other customer.
            if frame.memory_usage(index=True).sum() > max_bytes - used:
                raise MemoryError
            plain = isinstance(frame.index, pd.RangeIndex)
            content = safe_csv(frame, index=not plain).encode("utf-8", errors="replace")
        except MemoryError:
            left_out.append({"item": name, "reason": "Larger than the export limit. Download it from its own module."})
            return
        except Exception:
            left_out.append({"item": name, "reason": "Could not be written as a CSV file. It is in workspace.json."})
            return
        used += len(content)
        path = _file_name(folder, name, taken)
        files.append((path, content, {"item": name, "rows": len(frame), "columns": frame.shape[1]}))

    for name, frame in _tables(session_state):
        add_table("tables", name, frame)
    for table, item in records.items():
        columns, rows = read_table(item)
        add_table("records", table, pd.DataFrame(rows, columns=columns, dtype=object))
    for key in store.earlier_version_names(session_state):
        try:
            table, frame, _ = store.open_earlier_version(session_state, key)
        except ValueError:
            left_out.append({"item": key, "reason": "An earlier version that is damaged."})
        else:
            add_table("earlier_versions", table, frame)

    account = {name: str(session_state.get(key) or "") for name, key in _ACCOUNT_FIELDS.items()}
    files += [
        ("workspace.json", workspace.encode("utf-8"), {}),
        ("account.json", json.dumps(account, ensure_ascii=False, indent=2).encode("utf-8"), {}),
        ("README.txt", _README.encode("utf-8"), {}),
    ]
    manifest = {
        "format": FORMAT,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "app_release": release(),
        "files": [
            {"path": path, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), **details}
            for path, content, details in files
        ],
        "left_out": left_out,
        "never_included": list(NEVER_INCLUDED),
    }
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content, _ in files:
            archive.writestr(path, content)
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return target.getvalue(), manifest


def check_export(content: bytes) -> list[str]:
    """Compare every file in an export with its manifest. An empty list means that it is complete and unchanged."""
    problems = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        names = archive.namelist()
        listed = {entry["path"] for entry in manifest["files"]}
        problems += [f"Not in the manifest: {name}" for name in names if name not in listed and name != "manifest.json"]
        for entry in manifest["files"]:
            if entry["path"] not in names:
                problems.append(f"Missing: {entry['path']}")
            elif hashlib.sha256(archive.read(entry["path"])).hexdigest() != entry["sha256"]:
                problems.append(f"Changed: {entry['path']}")
    return problems


def render_data_export() -> None:
    """The part of Edit Account where a customer takes their data with them."""
    username = str(st.session_state.get("current_user") or "")
    st.subheader("Your data")
    st.write("Download your tables, records, settings and results in one .zip file. Each table is a CSV file, so you can open it without this app.")
    if st.session_state.get(store.RESTORE_FAILED):
        st.warning("Your saved workspace could not be opened, so the file would hold only what is on this screen.")
    if st.button("Prepare my data", key="shoir_shell_prepare_data_export"):
        st.session_state.pop(_READY, None)
        try:
            content, manifest = build_export(username, st.session_state)
        except Exception:
            st.error("The file could not be made. Nothing was changed. Try again, or download your tables from their modules.")
        else:
            st.session_state[_READY] = (username, content, manifest)
    owner, content, manifest = st.session_state.get(_READY) or ("", b"", {})
    if not content or owner != username:
        return
    tables = [entry for entry in manifest["files"] if "rows" in entry]
    st.write(f"Ready: {len(tables)} table{'' if len(tables) == 1 else 's'}, {len(content) / 1_000_000:,.1f} MB, "
             f"as of {manifest['created_at'][:16].replace('T', ' ')} UTC. Later changes are not in it.")
    st.download_button("Download my data (.zip)", content, "shoir-ie-data.zip", "application/zip",
                       key="shoir_shell_download_data_export")
    if manifest["left_out"]:
        st.warning("Not in the file:")
        st.dataframe(pd.DataFrame(manifest["left_out"]).rename(columns={"item": "Item", "reason": "Why"}), hide_index=True)
    with st.expander("What an export never holds"):
        st.markdown("\n".join(f"- {line}" for line in manifest["never_included"]))
