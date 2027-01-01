"""One file with everything the app holds of a customer's work, so that they can keep it or take it elsewhere.

The tables are CSV files that any program opens. ``workspace.json`` holds the exact values, in the form in which the app
stores them. ``manifest.json`` lists every file with its size, rows and SHA-256, and names what is not in the export.
Read ``check_export`` to see how the file proves that it is complete.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import zipfile
from typing import Any, MutableMapping

import pandas as pd
import streamlit as st

import workspace_persistence as store
from shoir_safe_archive import SafeZipFile
from shoir_lineage import release
from shoir_records import SHARED_DB, SNAPSHOT_PREFIX, connect_shared, export_records, read_table
from shoir_safe_export import safe_csv
from workspace_persistence import SEAL_KEY, seal_values
from workspace_snapshot import build_snapshot, is_secret, is_widget_event

FORMAT = "shoir-ie-export-1"
MAX_BYTES = 150_000_000
_READY = "_workspace_export_ready"  # The prefix keeps it out of the saved workspace.
_ACCOUNT_FIELDS = {"username": "current_user", "email": "user_email", "plan": "user_tier", "role": "user_role",
                   "subscription_ends": "subscription_expires_at"}
NEVER_INCLUDED = (
    "Your password. It is stored only as a hash and cannot be read back.",
    "Sign-in sessions, and the tokens and secrets that the app itself uses.",
    "The state of buttons and form fields that the app does not save.",
    "The original files you uploaded. The app keeps the tables it read from them, not the files.",
    "Payment receipt files, and what the account service keeps or this server held before it last restarted. Ask the administrator for these.",
    "The names of other accounts, such as the members of your team or the people who used your referral code.",
)
_README = """Your Shoir-IE data
==================

tables/          Your tables, one CSV file each.
records/         What you recorded in the modules, one CSV file per kind of record.
account/         What this server has noted about your account since it last restarted: activity, sign-in attempts
                 with your username (also those that other people made), team roles, referrals and subscription requests.
earlier_versions/  Other versions of records that were changed in two places.
workspace.json   The exact stored values, including settings and results.
account.json     Your account details as this session knows them.
manifest.json    Every file with its size, rows and SHA-256, and what is not in this export.
seal.txt         Is there if your saved workspace was open. It lets the app see that nobody changed the file. You can bring data back only from an unchanged file, and
                 only into the account that made it. For a changed file, import the CSV files instead.

In the CSV files, text that a spreadsheet would run as a formula starts with an apostrophe. workspace.json has the
unchanged text, and also tables that are inside other values. All times are UTC.

Your own tables are included as they are. If you typed or loaded a password into one of them, it is in this file.
Keep the file in a safe place.
"""


_SECRET_TEXT = re.compile(
    r"://[^/\s:@\"]{0,100}:[^/\s@\"*]{1,200}@|(?<!http)(?<!https)://[^\s:@\"]{0,100}:[^\s@\"*]{1,200}@|\bBearer (?=[\w.~+/-]*[0-9=])[\w.~+/=-]{8}|\bBearer eyJ|\bBasic (?=[\w+/]*(?:[a-z][A-Z][\w+/]*[a-z][A-Z]|=))[\w+/=]{8}|\bsk-(?=(?:[^\W\d]|-){0,60}\d(?:[^\W\d]|-){0,60}\d)[\w-]{16}"
    r"|(?i:password|passwd|pwd|account_?key|api[_-]?key|secret|token)(?:\\?[\"'])?\s?[=:]\s?(?:\\?[\"'])?(?!(?:none|null|true|false)\b)[^\s\"'\\&*,;}]{4}")
_TOO_LARGE = "Larger than the export limit. Download it from its own module."


def _text_length(frame: pd.DataFrame) -> int:
    """The characters in the text columns. Their memory size counts only a pointer for each cell."""
    return sum(int(frame.iloc[:, place].astype(str).str.len().sum()) for place, dtype in enumerate(frame.dtypes) if dtype.kind == "O")


# What the server's shared file holds about one account. Only the named columns are read: never a password, the path of a
# receipt, or the name of another account. Two names are one account when they differ only in case or in space around
# them, which is what registration compares. A request counts only with the account's own email. A new-account request
# that was turned down does not count: that username can be taken again, by someone who never signed in as it before.
# There is no way to remove an account, so no other rows of an earlier holder of a name exist.
_ADMINISTRATOR = "sho"
_ADMINISTRATOR_ENTRIES = "Activity, sign-in, team, referral and request entries"
_ACCOUNT_ENTRIES = (
    ("activity_log", "audit_trail", ("timestamp", "action"), 'folded("user") = :name'),
    ("security_log", "security_events", ("created_at", "event_type", "details"), "folded(username) = :name"),
    ("sign-in_attempts", "login_attempts", ("attempted_at", "success"), "folded(sign_in_name(username)) = :name"),
    ("team_roles", "workspace_members", ("workspace", "role", "updated_at"), "folded(username) = :name"),
    ("referrals_with_your_code", "affiliate_referrals", ("timestamp", "referral_code", "status"), "folded(referrer) = :name"),
    ("subscription_requests", "pending_payments",
     ("timestamp", "request_type", "tier", "payment_method", "transaction_id", "status", "terms_accepted", "terms_version",
      "privacy_policy_version", "refund_policy_version", "cookie_policy_version", "accepted_at", "referral_code"),
     "folded(username) = :name AND :mail <> '' AND folded(email) = :mail"
     " AND NOT (status = 'Declined' AND COALESCE(request_type, 'New') = 'New')"),
)


def _folded(text: Any) -> str:
    """The form in which two names or addresses are the same. Both sides of every match go through it."""
    return str(text or "").strip().lower()


def _sign_in_name(key: Any) -> str:
    """The account of a sign-in attempt. The app files an attempt as "name|visitor"."""
    return str(key or "").rsplit("|", 1)[0]


def _account_entries(username: str, email: str) -> list[tuple[str, pd.DataFrame | None]]:
    """``(name, rows)`` for each kind of entry that the shared file holds about the account. None when it cannot be read."""
    if not os.path.exists(SHARED_DB):
        return []
    found: list[tuple[str, pd.DataFrame | None]] = []
    who = {"name": _folded(username), "mail": _folded(email)}
    with contextlib.closing(connect_shared(timeout=30)) as conn:
        conn.create_function("folded", 1, _folded, deterministic=True)
        conn.create_function("sign_in_name", 1, _sign_in_name, deterministic=True)
        for name, table, wanted, where in _ACCOUNT_ENTRIES:
            try:
                there = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                if not there:
                    continue  # This server never wrote such an entry.
                columns = [column for column in wanted if column in there]
                # The table, column and condition texts are the constants above; the account is always a parameter.
                rows = conn.execute(f"SELECT {', '.join(columns)} FROM {table} WHERE {where} ORDER BY rowid", who).fetchall()
            except Exception:
                found.append((name, None))
                continue
            if rows:
                found.append((name, pd.DataFrame(rows, columns=columns, dtype=object)))
    return found


def _csv_bytes(frame: pd.DataFrame, limit: int) -> bytes:
    """The table as CSV. Raises ``MemoryError`` as soon as it is longer than ``limit``, not after all of it was written."""
    index = not isinstance(frame.index, pd.RangeIndex)
    # How pandas writes a date depends on all dates in the column, so a table with dates is written in one piece.
    dated = any(dtype.kind in "mM" or isinstance(dtype, (pd.DatetimeTZDtype, pd.CategoricalDtype)) for dtype in [*frame.dtypes, frame.index.dtype])
    step, parts, size = len(frame) if dated else 20_000, [], 0
    for first in range(0, max(1, len(frame)), max(1, step)):
        parts.append(safe_csv(frame.iloc[first:first + max(1, step)], index=index, header=first == 0).encode("utf-8", errors="replace"))
        size += len(parts[-1])
        if size > limit:
            raise MemoryError
    return b"".join(parts)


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


def _not_saved_tables(session_state: MutableMapping[str, Any]) -> list[str]:
    """Tables under a name that the app keeps for itself, such as "payment_...". They can hold another person's data."""
    return [str(key) for key, value in session_state.items()
            if _table_bytes(value) is not None and store._excluded(str(key)) and not str(key).startswith("_")]


def _table_bytes(value: Any, depth: int = 0) -> int | None:
    """The size of a table, or of the tables inside a workbook or list. None when there is no table."""
    if isinstance(value, (pd.DataFrame, pd.Series)):
        frame = value.to_frame() if isinstance(value, pd.Series) else value
        return int(frame.memory_usage(index=True).sum()) + _text_length(frame)
    if depth > 4 or is_widget_event(value) or not isinstance(value, (dict, list, tuple)):
        return None
    sizes = [_table_bytes(item, depth + 1) for item in (value.values() if isinstance(value, dict) else value) if isinstance(item, (pd.DataFrame, pd.Series, dict, list, tuple))]
    found = [size for size in sizes if size is not None]
    return sum(found) if found else None


def build_export(username: str, session_state: MutableMapping[str, Any], max_bytes: int = MAX_BYTES) -> tuple[bytes, dict[str, Any]]:
    """Return ``(zip_bytes, manifest)`` for one account. Raises ``ValueError`` when no account is signed in."""
    if not username or username == "Guest Visitor" or username != session_state.get("current_user"):
        raise ValueError("Sign in to export your data.")
    left_out: dict[tuple[str, str], str] = {}  # By folder and name: a table and a record can have the same name.
    files: list[dict[str, Any]] = []
    look_at: list[str] = []
    taken: set[str] = set()
    target = io.BytesIO()
    if session_state.get(store.RESTORE_FAILED):
        left_out["", "Your saved workspace"] = "It could not be opened. This file holds only what was on the screen."
    for key in _not_saved_tables(session_state):
        left_out["tables", key] = "The app uses names like this for itself and does not save them. Download it from its own module."

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        def write(path: str, content: bytes, **details: Any) -> None:
            # Each file goes into the archive at once, so that the texts are not all in memory together.
            archive.writestr(path, content)
            files.append({"path": path, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), **details})

        def room() -> int:
            return max_bytes - sum(entry["bytes"] for entry in files)

        def add_table(folder: str, name: str, frame: pd.DataFrame) -> None:
            try:
                # A table that is too large as a file must not take the memory of every other customer. The length of the
                # texts counts, not only the columns.
                if frame.memory_usage(index=True).sum() > room() or _text_length(frame) > room():
                    raise MemoryError
                content = _csv_bytes(frame, room())
            except MemoryError:
                left_out[folder, name] = _TOO_LARGE
                return
            except Exception:
                left_out[folder, name] = "Could not be written as a CSV file. Look in workspace.json."
                return
            write(_file_name(folder, name, taken), content, item=name, rows=len(frame), columns=frame.shape[1])
            look_at.extend(f"{name}: {column}" for column in frame.columns if is_secret(column, "text"))

        records, records_too_large = export_records(username)
        stored = {SNAPSHOT_PREFIX + table: item for table, item in records.items()}
        kept = session_state.get(store.UNREAD_ITEMS) or {}
        # A table becomes about twice as long as text. One that cannot fit is not turned into text first and then dropped.
        long = [str(key) for key, value in session_state.items() if not store._excluded(str(key))
                and 2 * (_table_bytes(value) or 0) > max_bytes // 2]
        workspace, too_large, unsupported, secret = build_snapshot(
            session_state, lambda key: store._excluded(key) or key == SEAL_KEY or key in long, max_bytes // 2, {**stored, **kept})
        write("workspace.json", workspace.encode("utf-8"))
        if _SECRET_TEXT.search(workspace):
            look_at.append("workspace.json: a text that looks like an address with a password, or a token")
        del workspace

        for name, frame in _tables(session_state):
            add_table("tables", name, frame)
        for table, item in records.items():
            try:
                columns, rows = read_table(item, room())
            except ValueError:
                left_out["records", table] = "Larger than the export limit, or damaged."
            else:
                add_table("records", table, pd.DataFrame(rows, columns=columns, dtype=object))
        if username.strip().lower() == _ADMINISTRATOR:
            left_out["account", _ADMINISTRATOR_ENTRIES] = "The administrator's entries name other accounts. Read them in the Admin Panel."
        else:
            for name, frame in _account_entries(username, str(session_state.get("user_email") or "")):
                if frame is None:
                    left_out["account", name] = "Could not be read. Ask the administrator for it."
                else:
                    add_table("account", name, frame)
        for key in store.earlier_version_names(session_state):
            try:
                table, frame, _ = store.open_earlier_version(session_state, key)
            except ValueError:
                left_out["earlier_versions", key] = "An earlier version that is damaged."
            else:
                add_table("earlier_versions", table, frame)

        in_csv = {(entry["path"].partition("/")[0], entry["item"]) for entry in files if "item" in entry}
        for key in (*long, *too_large, *(SNAPSHOT_PREFIX + table for table in records_too_large)):
            place = ("records", str(key).removeprefix(SNAPSHOT_PREFIX)) if str(key).startswith(SNAPSHOT_PREFIX) else ("tables", str(key))
            as_csv = place in in_csv or any(folder == place[0] and str(name).startswith(f"{place[1]} - ") for folder, name in in_csv)
            left_out.setdefault(place, "Too large for workspace.json. Its tables are in the file as CSV, except those named here." if as_csv else _TOO_LARGE)
        for key in unsupported:
            left_out.setdefault(("values", key), "A kind of value that cannot be written to a file.")
        for key in secret:
            left_out.setdefault(("values", key), "Its name suggests a password or key.")

        account = {name: str(session_state.get(key) or "") for name, key in _ACCOUNT_FIELDS.items()}
        write("account.json", json.dumps(account, ensure_ascii=False, indent=2).encode("utf-8"))
        write("README.txt", _README.encode("utf-8"))
        manifest = {
            "format": FORMAT,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "app_release": release(),
            "files": files,
            "left_out": [{"item": name, "kind": folder.replace("_", " "), "reason": reason} for (folder, name), reason in left_out.items()],
            "may_hold_secrets": look_at,
            "never_included": list(NEVER_INCLUDED),
        }
        listing = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        archive.writestr("manifest.json", listing)
        if not session_state.get(store.RESTORE_FAILED):  # Then a new value could not be saved either.
            if not seal_values(session_state.get(SEAL_KEY)):
                session_state[SEAL_KEY] = secrets.token_hex(32)
            archive.writestr("seal.txt", seal(seal_values(session_state[SEAL_KEY])[0], listing))
    return target.getvalue(), manifest


def seal(key: str, listing: bytes) -> str:
    return hmac.new(bytes.fromhex(key), listing, hashlib.sha256).hexdigest()


def check_export(content: bytes) -> list[str]:
    """Compare every file in an export with its manifest. An empty list means that it is complete and unchanged."""
    problems = []
    with SafeZipFile(io.BytesIO(content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        names = archive.namelist()
        listed = {entry["path"] for entry in manifest["files"]}
        problems += [f"Not in the manifest: {name}" for name in names if name not in listed and name not in {"manifest.json", "seal.txt"}]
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
    if st.session_state.get(store.RESTORE_FAILED):
        st.warning("This file cannot be brought back here later, because your saved workspace is not open. You can import its CSV files.")
    elif (st.session_state.get(store.SAVE_STATUS) or {}).get("state") in {"failed", "conflict", "blocked"}:
        st.warning("Your work is not being saved at the moment. Solve that before you sign out, or this file cannot be brought back here later.")
    if manifest["left_out"]:
        st.warning("Not in the file:")
        st.dataframe(pd.DataFrame(manifest["left_out"]).rename(columns={"item": "Item", "kind": "Kind", "reason": "Why"}), hide_index=True)
    if manifest["may_hold_secrets"]:
        st.warning("These columns are in the file as you entered them, and their names suggest passwords or keys: "
                   + ", ".join(manifest["may_hold_secrets"][:20]) + ". Keep the file in a safe place.")
    with st.expander("What an export never holds"):
        st.markdown("\n".join(f"- {line}" for line in manifest["never_included"]))
