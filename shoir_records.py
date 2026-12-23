"""Where each customer's records live, and how they outlive a restart.

One server process serves every customer. Each account therefore has its own
SQLite file, so a query that forgets an owner filter can still reach only the
records of the person who is signed in. ``connect_records`` picks the file.

``SHARED_DB`` holds only what the application itself administers: accounts,
sign-in attempts, payments, workspace membership and the security log.

The files are temporary, like everything on the app server. ``export_records``
and ``import_records`` let ``workspace_persistence`` store their contents with
the user's workspace.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import threading
import time
import zlib
from contextvars import ContextVar
from typing import Any, Callable, Iterable, Iterator

SHARED_DB = "enterprise_full_workspace.db"
RECORDS_DIR = "customer_records"
SNAPSHOT_PREFIX = "records:"

# Activity counters and lists that the app rebuilds from its own code.
NOT_KEPT = frozenset({
    "experience_observability", "os160_ai_tools", "os160_capability_evidence", "os160_features", "os160_health",
    "platform_usage_events", "unified_module_state",
})
# Administered in SHARED_DB. Never copied to or from a customer's file.
SHARED_TABLES = frozenset({
    "affiliate_referrals", "audit_trail", "enterprise_users", "license_codes", "login_attempts", "pending_payments",
    "saved_projects", "security_events", "system_settings", "users", "workspace_members", "workspace_states",
})
_SYNC_TABLE = "_records_sync"
_OWNER_COLUMNS = ("created_by", "username", "owner", "actor")
_VISITOR = "visitor:"  # Free access without an account: one file per browser session.
_VISITOR_FILE_SECONDS = 24 * 3600
# All tables of one account together. Saving and opening use the same limit, so nothing is stored that cannot be opened.
_MAX_UNPACKED_BYTES = 64_000_000
_MAX_SENT = 20

_creating = threading.Lock()
_account_locks: dict[str, threading.RLock] = {}
_acting_for: ContextVar[str | None] = ContextVar("shoir_records_account", default=None)


@contextlib.contextmanager
def acting_for(username: str) -> Iterator[None]:
    """Use this account's records in code that has no page, such as a background job."""
    token = _acting_for.set(_account_name(username))
    try:
        yield
    finally:
        _acting_for.reset(token)


def account_lock(username: str) -> threading.RLock:
    """Held while an account's records are saved or replaced, so that two of its browser tabs take turns."""
    with _creating:
        return _account_locks.setdefault(_account_name(username), threading.RLock())


def keep_account(function: Callable[..., Any]) -> Callable[..., Any]:
    """Bind a background job to the account whose page starts it."""
    account = _current_account()
    if account is None:
        return function

    def run(*args: Any, **kwargs: Any) -> Any:
        with acting_for(account):
            return function(*args, **kwargs)

    return run


def _account_name(username: Any) -> str:
    name = str(username or "").strip().lower()
    if not name:
        raise ValueError("An account name is required to open customer records.")
    return name


def _current_account() -> str | None:
    acting = _acting_for.get()
    if acting:
        return acting
    from streamlit import runtime
    from streamlit.runtime.scriptrunner_utils.script_run_context import get_script_run_ctx

    context = get_script_run_ctx(suppress_warning=True)
    if context is None:
        if runtime.exists():
            raise PermissionError("Customer records were requested by a task that names no account.")
        return None  # A script or a unit test, not the running app.
    import streamlit as st

    user = str(st.session_state.get("current_user") or "").strip().lower()
    if st.session_state.get("authenticated") is True and user and user != "guest visitor":
        return user
    return f"{_VISITOR}{context.session_id}"


def records_path_for(username: str) -> str:
    account = _account_name(username)
    name = hashlib.sha256(account.encode("utf-8")).hexdigest()[:40]
    return os.path.join(RECORDS_DIR, f"{'visitor-' if account.startswith(_VISITOR) else ''}{name}.db")


def records_path(path: str = SHARED_DB) -> str:
    """Return the file to use for ``path``.

    The shared name stands for "the signed-in customer's records". Any other
    path, such as one chosen by a test, is used as given.
    """
    if str(path) != SHARED_DB:
        return str(path)
    account = _current_account()
    if account is None:
        return SHARED_DB
    target = records_path_for(account)
    if not os.path.exists(target):
        with _creating:
            if not os.path.exists(target):
                os.makedirs(RECORDS_DIR, mode=0o700, exist_ok=True)
                _remove_old_visitor_files()
                _adopt_owned_rows(account, target + ".new")
                sqlite3.connect(target + ".new").close()
                os.replace(target + ".new", target)
    return target


def _remove_old_visitor_files() -> None:
    for entry in list(os.scandir(RECORDS_DIR)):
        with contextlib.suppress(OSError):
            if entry.name.startswith("visitor-") and entry.stat().st_mtime < time.time() - _VISITOR_FILE_SECONDS:
                os.remove(entry.path)


def connect_records(path: str = SHARED_DB, **options: Any) -> sqlite3.Connection:
    """Open the signed-in customer's record file."""
    return sqlite3.connect(records_path(path), **options)


def connect_shared(path: str = SHARED_DB, **options: Any) -> sqlite3.Connection:
    """Open the application's own file. Only for data in ``SHARED_TABLES``."""
    return sqlite3.connect(path, **options)


# --- reading and writing whole tables ----------------------------------------

def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )]


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({_quote(table)})")]


# Every cell is stored as text, a number or null. Text that starts with this mark holds something else.
_MARK = "\u0001"
_CELL = r'(?:"[^"\\]*+(?:\\.[^"\\]*+)*+"|-?\d[\d.eE+-]*+|null)'


def _pack_cell(value: Any) -> Any:
    if isinstance(value, bytes):
        return f"{_MARK}b{base64.b64encode(value).decode('ascii')}"
    if isinstance(value, float) and not math.isfinite(value):
        return f"{_MARK}f{value!r}"
    if isinstance(value, str) and value.startswith(_MARK):
        return f"{_MARK}t{value}"
    return value


def _unpack_cell(value: Any) -> Any:
    if not isinstance(value, str) or not value.startswith(_MARK):
        return value
    kind, text = value[1:2], value[2:]
    if kind == "b":
        return base64.b64decode(text, validate=True)
    if kind == "f":
        return float(text)
    if kind == "t":
        return text
    raise ValueError("A stored record has an unexpected type.")


def _pack_table(columns: list[str], rows: Iterable[tuple], limit: int = _MAX_UNPACKED_BYTES) -> dict[str, Any] | None:
    """Return the table in stored form, or None if it is larger than ``limit`` bytes."""
    lines, size = [], 0
    for row in rows:
        lines.append(json.dumps([_pack_cell(cell) for cell in row], ensure_ascii=False).encode("utf-8"))
        size += len(lines[-1]) + 1
        if size > limit:
            return None
    # Sorted, so that the same rows always give the same text and digest.
    raw = b"\n".join([json.dumps(columns).encode("utf-8"), *sorted(lines)])
    # The digest is part of the value: an earlier release that opens and saves the workspace keeps only the value.
    value = f"{hashlib.sha256(raw).hexdigest()}:{base64.b64encode(zlib.compress(raw, 6)).decode('ascii')}"
    return {"__type__": "records", "value": value}


def _stored_text(item: Any) -> str:
    text = item.get("value") if isinstance(item, dict) else item
    return text if isinstance(text, str) else ""


def _unpack(item: Any, limit: int = _MAX_UNPACKED_BYTES) -> bytes:
    expected, _, text = _stored_text(item).partition(":")
    unpacker = zlib.decompressobj()
    raw = unpacker.decompress(base64.b64decode(text, validate=True), max(1, limit))
    if not unpacker.eof or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("The stored records are damaged or too large.")
    return raw


def _read_rows(raw: bytes) -> tuple[list[str], Iterator[list[Any]]]:
    """Return the columns and the rows, one at a time.

    A customer can write anything into their own stored workspace, and one server serves everybody. The shape of each
    line is therefore checked before it is turned into objects, which take far more memory than text.
    """
    lines = io.BytesIO(raw)
    header = lines.readline()
    columns = json.loads(header) if len(header) < 200_000 else None
    if not isinstance(columns, list) or not columns or not all(isinstance(name, str) for name in columns):
        raise ValueError("The stored records are damaged.")
    shape = re.compile(rf"\[{_CELL}(?:, {_CELL}){{{len(columns) - 1}}}\]")

    def rows() -> Iterator[list[Any]]:
        for line in lines:
            text = line.decode("utf-8").rstrip("\n")
            if not shape.fullmatch(text):
                raise ValueError("The stored records are damaged.")
            yield [_unpack_cell(cell) for cell in json.loads(text)]

    return columns, rows()


def file_version(username: str) -> tuple:
    """Changes whenever the account's file may have changed. Cheap to call."""
    path, version = records_path_for(username), []
    for name in (path, path + "-wal"):
        try:
            details = os.stat(name)
            version.append((details.st_mtime_ns, details.st_size))
        except FileNotFoundError:
            version.append(None)
    return tuple(version)


def _pack_tables(conn: sqlite3.Connection, also_empty: Iterable[str] = ()) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Return the tables that have rows and the names of those that are too large.

    An emptied table in ``also_empty`` is included. A table that is missing from a stored workspace was left out, which
    says nothing about its rows.
    """
    counts = {
        table: conn.execute(f"SELECT COUNT(*) FROM {_quote(table)}").fetchone()[0]
        for table in _tables(conn) if table not in NOT_KEPT and table not in SHARED_TABLES and table != _SYNC_TABLE
    }
    packed, too_large, remaining = {}, [], _MAX_UNPACKED_BYTES
    for table in sorted(counts, key=lambda name: (counts[name], name)):
        if not counts[table] and table not in also_empty:
            continue
        columns = _columns(conn, table)
        item = _pack_table(
            columns, conn.execute(f"SELECT {', '.join(map(_quote, columns))} FROM {_quote(table)}"), remaining,
        )
        if item is None:
            too_large.append(table)
        else:
            packed[table] = item
            remaining -= len(_unpack(item))
    return packed, too_large


def export_records(username: str) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Return the account's tables, ready to store with the workspace, and the names of those that are too large."""
    path = records_path_for(username)
    if not os.path.exists(path):
        return {}, []
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
        conn.execute("BEGIN")  # One consistent view of all tables.
        versions = _versions(conn)
        return _pack_tables(conn, versions[0]["stored"] if versions else ())


def digests(tables: dict[str, Any]) -> dict[str, str]:
    return {name: _stored_text(item).partition(":")[0] for name, item in tables.items()}


# --- what the storage service holds --------------------------------------------
#
# The account's file remembers which version of the records was stored last, and which versions were sent since without
# an answer. Each version has two parts: ``exported``, the digest of every table then in the file, and ``stored``, the
# digests of those that fitted into the workspace.

def _versions(conn: sqlite3.Connection) -> list[dict[str, dict[str, str]]]:
    if _SYNC_TABLE not in _tables(conn):
        return []
    row = conn.execute(f"SELECT versions FROM {_SYNC_TABLE}").fetchone()
    return json.loads(row[0]) if row else []


def _write_versions(conn: sqlite3.Connection, versions: list[dict[str, dict[str, str]]]) -> None:
    conn.execute(f"CREATE TABLE IF NOT EXISTS {_SYNC_TABLE}(id INTEGER PRIMARY KEY CHECK(id=1), versions TEXT NOT NULL)")
    conn.execute(f"INSERT OR REPLACE INTO {_SYNC_TABLE} VALUES(1,?)", (json.dumps(versions),))


def stored_version(username: str) -> dict[str, dict[str, str]] | None:
    """The version stored last. None means that this file was never compared with the storage service."""
    path = records_path_for(username)
    if not os.path.exists(path):
        return None
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
        versions = _versions(conn)
    return versions[0] if versions else None


def note_sent(username: str, exported: dict[str, str], stored: dict[str, str]) -> None:
    """Remember a version before it is sent: it may arrive although its answer is lost."""
    with contextlib.closing(sqlite3.connect(records_path_for(username), timeout=30)) as conn, conn:
        versions = _versions(conn) or [{"exported": {}, "stored": {}}]
        _write_versions(conn, [versions[0], *versions[1:][1 - _MAX_SENT:], {"exported": exported, "stored": stored}])


def mark_stored(username: str, exported: dict[str, str], stored: dict[str, str]) -> None:
    """Remember a version that the storage service confirmed."""
    with contextlib.closing(sqlite3.connect(records_path_for(username), timeout=30)) as conn, conn:
        _write_versions(conn, [{"exported": exported, "stored": stored}])


def import_records(username: str, stored: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Bring stored records into the account's file.

    Returns the stored tables that could not be read, and the earlier contents of local tables in which a stored row
    replaced a different unsaved one. The caller keeps both.

    * If this server sent the stored version, its file is as new or newer and stays as it is.
    * A table that has not changed here since the last save is replaced by the stored one.
    * In a table that has, stored rows replace rows with the same key and other rows stay.
    * A table that cannot be read, or that the stored workspace does not mention, changes nothing.
    """
    with account_lock(username), acting_for(username):
        path = records_path()
        with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
            untouched = not _versions(conn) and not any(
                conn.execute(f"SELECT 1 FROM {_quote(table)} LIMIT 1").fetchone() for table in _tables(conn)
            )
        create_record_tables()
        with contextlib.closing(sqlite3.connect(path, timeout=30, isolation_level=None)) as conn:
            conn.execute("BEGIN IMMEDIATE")  # Nothing is written by another tab until everything below is done.
            try:
                result = _merge(conn, stored, untouched)
                conn.execute("COMMIT")
                return result
            except BaseException:
                conn.execute("ROLLBACK")
                raise


def _merge(conn: sqlite3.Connection, stored: dict[str, Any], untouched: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    incoming, versions = digests(stored), _versions(conn)
    for version in reversed(versions):
        if version["stored"] == incoming:
            _write_versions(conn, [version])
            return {}, {}
    last = versions[0] if versions else {"exported": {}, "stored": {}}
    here, _ = _pack_tables(conn, last["exported"])
    exported = dict(last["exported"])
    taken: list[str] = []
    unread: dict[str, Any] = {}
    replaced: dict[str, Any] = {}
    remaining = _MAX_UNPACKED_BYTES
    known = set(_tables(conn)) - SHARED_TABLES - NOT_KEPT - {_SYNC_TABLE}
    for table, item in stored.items():
        if incoming[table] and incoming[table] == last["stored"].get(table):
            continue
        changed_here = not untouched and digests(here).get(table) != last["exported"].get(table)
        conn.execute("SAVEPOINT one_table")
        try:
            if table not in known:
                raise ValueError("This release has no such table.")
            raw = _unpack(item, remaining)
            columns, rows = _read_rows(raw)
            if not set(columns) <= set(_columns(conn, table)):
                raise ValueError("This release lacks a stored column.")
            if not changed_here:
                conn.execute(f"DELETE FROM {_quote(table)}")
            conn.executemany(
                f"INSERT OR REPLACE INTO {_quote(table)} ({', '.join(map(_quote, columns))}) "
                f"VALUES ({', '.join('?' * len(columns))})",
                rows,
            )
            remaining -= len(raw)
        except Exception:
            conn.execute("ROLLBACK TO one_table")
            unread[table] = item
        else:
            if changed_here:
                exported[table] = incoming[table]
                if table in here:
                    replaced[table] = here[table]
            else:
                taken.append(table)
        conn.execute("RELEASE one_table")
    after = _pack_tables(conn, stored)[0]
    exported.update({table: digest for table, digest in digests(after).items() if table in taken or table in unread})
    for table in list(replaced):
        if set(_unpack(replaced[table]).split(b"\n")) <= set(_unpack(after[table]).split(b"\n") if table in after else ()):
            del replaced[table]  # Every local row is still there.
    _write_versions(conn, [{"exported": exported, "stored": incoming}])
    return unread, replaced


def create_record_tables() -> None:
    """Create every customer table in the current account's file."""
    import industrial_excellence_hub
    import industrial_experience
    import industrial_operating_system
    import industrial_platform
    import industrial_platform_excellence
    import shoir_160
    import shoir_application_shell
    import shoir_commercial
    import shoir_enterprise_integration
    import shoir_enterprise_layer
    import shoir_enterprise_ops
    import shoir_facility_layout
    import shoir_industrial_workbook
    import shoir_resilience_suite
    import shoir_shadowshift
    import shoir_unified_product
    import shoir_value_evidence
    import shoir_venture_studio

    industrial_experience.ensure_experience_db()
    industrial_platform.init_platform_db()
    industrial_platform_excellence.ensure_excellence_db()
    industrial_excellence_hub._init_extra_tables()
    industrial_operating_system.ensure_os_db()
    shoir_160.init_160_platform()
    shoir_application_shell.ensure_shell_schema()
    shoir_commercial.ensure_commercial_db()
    shoir_enterprise_integration.ensure_enterprise_workspace_schema()
    shoir_enterprise_layer.ensure_enterprise_schema()
    shoir_enterprise_ops.ensure_control_tower_schema()
    shoir_facility_layout.ensure_facility_schema()
    shoir_industrial_workbook.ensure_workbook_db()
    shoir_resilience_suite.ensure_resilience_schema()
    shoir_shadowshift.ensure_shadowshift_schema()
    shoir_unified_product.ensure_unified_db()
    shoir_value_evidence.ensure_value_evidence_db()
    shoir_venture_studio.ensure_venture_db()


# --- records written before each account had its own file ---------------------

# In these tables the owner is a name that somebody typed, not the account that made the row.
_TYPED_OWNER = frozenset({"commercial_tasks", "os_improvement_projects", "unified_implementation_actions"})
# IDs that the app made up itself, with enough random digits to be different for every customer.
_LINKS = frozenset({
    "artifact_id", "dataset_id", "decision_id", "pilot_id", "project_id", "run_id", "scenario_id", "study_id", "workbook_id",
})
_RANDOM_ID = re.compile(r"[0-9a-fA-F]{8,}")


def _adopt_owned_rows(account: str, target: str) -> None:
    """Copy the account's own rows from the shared file of earlier releases.

    Only rows that name this account as owner are copied, with the rows that
    refer to them by ID. Rows that name nobody stay where they are: there is no
    way to tell whose they are. The shared file is not changed.
    """
    if account.startswith(_VISITOR) or not os.path.exists(SHARED_DB):
        return
    with contextlib.closing(sqlite3.connect(f"file:{SHARED_DB}?mode=ro", uri=True, timeout=30)) as old:
        found: dict[str, tuple[list[str], list[tuple]]] = {}
        ids: dict[str, set] = {}
        children = []
        for table in _tables(old):
            if table in SHARED_TABLES or table in NOT_KEPT:
                continue
            columns = _columns(old, table)
            owner = next((name for name in _OWNER_COLUMNS if name in columns), None)
            if owner is None or table in _TYPED_OWNER:
                children.append((table, columns))
                continue
            rows = old.execute(f"SELECT * FROM {_quote(table)} WHERE LOWER({_quote(owner)})=?", (account,)).fetchall()
            if rows:
                found[table] = (columns, rows)
                key = old.execute(f"SELECT name FROM pragma_table_info({_quote(table)}) WHERE pk=1").fetchone()
                if key and key[0] in _LINKS:
                    position = columns.index(key[0])
                    ids.setdefault(key[0], set()).update(
                        row[position] for row in rows if _RANDOM_ID.search(str(row[position]))
                    )
        for table, columns in children:
            links = [(columns.index(name), ids[name]) for name in columns if name in ids]
            rows = [row for row in old.execute(f"SELECT * FROM {_quote(table)}") if any(row[at] in own for at, own in links)]
            if rows:
                found[table] = (columns, rows)
        if not found:
            return
        definitions = dict(old.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"))
        with contextlib.closing(sqlite3.connect(target, timeout=30)) as new, new:
            for table, (columns, rows) in found.items():
                definition = definitions[table]
                if table == "industrial_relationships" and "from_entity" in columns:
                    # Two modules once shared this name for tables with different columns.
                    definition, table = definition.replace(table, "digital_thread_links", 1), "digital_thread_links"
                new.execute(definition)
                new.executemany(f"INSERT INTO {_quote(table)} VALUES ({', '.join('?' * len(columns))})", rows)
