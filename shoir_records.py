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
import itertools
import json
import math
import os
import re
import sqlite3
import threading
import time
import zlib
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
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
# What the app itself keeps in an account's file. No record table has a name that starts like this.
_INTERNAL = "_records_"
_STORED_TABLE, _SENT_TABLE = "_records_stored", "_records_sent"
_ASIDE_TABLE = "_records_aside"
_OWNER_COLUMNS = ("created_by", "username", "owner", "actor")
_VISITOR = "visitor:"  # Free access without an account: one file per browser session.
_VISITOR_FILE_SECONDS = 24 * 3600
# All tables of one account together. Saving and opening use the same limit, so nothing is stored that cannot be opened.
_MAX_UNPACKED_BYTES = 64_000_000
# How long a save may stay on its way after a newer one was confirmed.
_LATE_ARRIVAL_SECONDS = 3600
# Columns that say when a row was made. Two rows with one number but different times are two records.
_MADE_AT = ("created_at", "event_time", "observed_at", "ts", "tested_at")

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
        for table in _tables(conn) if table not in NOT_KEPT and table not in SHARED_TABLES and not table.startswith(_INTERNAL)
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
        return _pack_tables(conn, (_last_stored(conn) or {"stored": ()})["stored"])


def digests(tables: dict[str, Any]) -> dict[str, str]:
    return {name: _stored_text(item).partition(":")[0] for name, item in tables.items()}


# --- what the storage service holds --------------------------------------------
#
# The account's file remembers which version of the records was stored last: ``stored`` has the digest of every table in
# it, ``exported`` the digest of every table that was then in the file, also of those that did not fit. It also has a
# list of all versions that it sent. A save can arrive although its answer was lost, or arrive late.

def _last_stored(conn: sqlite3.Connection) -> dict[str, dict[str, str]] | None:
    if _STORED_TABLE not in _tables(conn):
        return None
    row = conn.execute(f"SELECT version FROM {_STORED_TABLE}").fetchone()
    return json.loads(row[0]) if row else None


def _version_name(stored: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(stored, sort_keys=True).encode("utf-8")).hexdigest()


def _was_sent(conn: sqlite3.Connection, stored: dict[str, str]) -> bool:
    return _SENT_TABLE in _tables(conn) and conn.execute(
        f"SELECT 1 FROM {_SENT_TABLE} WHERE name=?", (_version_name(stored),),
    ).fetchone() is not None


def _add_sent(conn: sqlite3.Connection, stored: dict[str, str]) -> None:
    conn.execute(f"CREATE TABLE IF NOT EXISTS {_SENT_TABLE}(name TEXT PRIMARY KEY, sent_at REAL NOT NULL)")
    conn.execute(f"INSERT OR REPLACE INTO {_SENT_TABLE} VALUES(?,?)", (_version_name(stored), time.time()))


def _set_last_stored(conn: sqlite3.Connection, exported: dict[str, str], stored: dict[str, str]) -> None:
    conn.execute(f"CREATE TABLE IF NOT EXISTS {_STORED_TABLE}(id INTEGER PRIMARY KEY CHECK(id=1), version TEXT NOT NULL)")
    conn.execute(f"INSERT OR REPLACE INTO {_STORED_TABLE} VALUES(1,?)", (json.dumps({"exported": exported, "stored": stored}),))
    _add_sent(conn, stored)
    conn.execute(f"DELETE FROM {_SENT_TABLE} WHERE sent_at < ?", (time.time() - _LATE_ARRIVAL_SECONDS,))


def stored_version(username: str) -> dict[str, dict[str, str]] | None:
    """The version stored last. None means that this file was never compared with the storage service."""
    path = records_path_for(username)
    if not os.path.exists(path):
        return None
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
        return _last_stored(conn)


def note_sent(username: str, stored: dict[str, str]) -> None:
    """Remember a version before it is sent: it may arrive although its answer is lost."""
    with contextlib.closing(sqlite3.connect(records_path_for(username), timeout=30)) as conn, conn:
        _add_sent(conn, stored)


def mark_stored(username: str, exported: dict[str, str], stored: dict[str, str]) -> None:
    """Remember a version that the storage service confirmed."""
    with contextlib.closing(sqlite3.connect(records_path_for(username), timeout=30)) as conn, conn:
        _set_last_stored(conn, exported, stored)


@dataclass
class Restored:
    """What happened to the stored tables that did not simply replace the local ones."""

    unread: dict[str, Any] = field(default_factory=dict)  # Stored tables that could not be opened.
    replaced: dict[str, Any] = field(default_factory=dict)  # The version that lost where one record had two.
    combined: list[str] = field(default_factory=list)  # Tables with rows from here and from the stored workspace.


def _write_aside(conn: sqlite3.Connection, items: dict[str, Any]) -> None:
    conn.execute(f"CREATE TABLE IF NOT EXISTS {_ASIDE_TABLE}(name TEXT PRIMARY KEY, item TEXT NOT NULL)")
    for name, item in items.items():
        conn.execute(f"INSERT OR REPLACE INTO {_ASIDE_TABLE} VALUES(?,?)", (name, json.dumps(item)))


def aside_items(username: str) -> dict[str, Any]:
    """Versions that lost, and stored tables that could not be opened, which no confirmed save holds yet."""
    path = records_path_for(username)
    if not os.path.exists(path):
        return {}
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
        if _ASIDE_TABLE not in _tables(conn):
            return {}
        found = {}
        for name, item in conn.execute(f"SELECT name, item FROM {_ASIDE_TABLE}"):
            try:
                found[name] = json.loads(item)
            except ValueError:
                continue
        return found


def clear_aside(username: str, keep: Iterable[str] = ()) -> None:
    """Forget every set-aside item except ``keep``. Call it only after the storage service confirmed a save of them.

    Items the customer removed are gone from the session, so they are cleared here too.
    """
    path = records_path_for(username)
    keep = set(keep)
    if not os.path.exists(path):
        return
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn, conn:
        if _ASIDE_TABLE in _tables(conn):
            names = [row[0] for row in conn.execute(f"SELECT name FROM {_ASIDE_TABLE}")]
            conn.executemany(f"DELETE FROM {_ASIDE_TABLE} WHERE name=?", [(name,) for name in names if name not in keep])


def import_records(
    username: str, stored: dict[str, Any], name_aside: Callable[[Restored], dict[str, Any]] | None = None,
) -> Restored:
    """Bring stored records into the account's file. The caller keeps ``unread`` and ``replaced``.

    * If this server sent the stored version, its file is as new or newer and stays as it is.
    * A local table is replaced only when the storage service confirmed exactly those rows.
    * Otherwise the rows of both are combined.
    * A table that cannot be read, or that the stored workspace does not mention, changes nothing.
    * ``name_aside`` turns ``unread`` and ``replaced`` into named items. They are written to the account's file in the
      same transaction, so that a failed first save cannot lose them. ``drop_aside`` removes them once saved.
    """
    with account_lock(username), acting_for(username):
        path = records_path()
        with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
            untouched = _last_stored(conn) is None and not any(
                conn.execute(f"SELECT 1 FROM {_quote(table)} LIMIT 1").fetchone() for table in _tables(conn)
            )
        create_record_tables()
        with contextlib.closing(sqlite3.connect(path, timeout=30, isolation_level=None)) as conn:
            conn.execute("BEGIN IMMEDIATE")  # Nothing is written by another tab until everything below is done.
            try:
                result = _merge(conn, stored, untouched)
                if name_aside is not None and (result.unread or result.replaced):
                    _write_aside(conn, name_aside(result))
                conn.execute("COMMIT")
                return result
            except BaseException:
                conn.execute("ROLLBACK")
                raise


def _merge(conn: sqlite3.Connection, stored: dict[str, Any], untouched: bool) -> Restored:
    incoming, result = digests(stored), Restored()
    if _was_sent(conn, incoming):
        _set_last_stored(conn, incoming, incoming)
        return result
    last = (_last_stored(conn) or {"stored": {}})["stored"]
    here, too_large = _pack_tables(conn, last)
    local = digests(here)
    exported: dict[str, str] = {}
    taken: list[str] = []
    remaining = _MAX_UNPACKED_BYTES
    known = {table for table in _tables(conn) if not table.startswith(_INTERNAL)} - SHARED_TABLES - NOT_KEPT
    for table, item in stored.items():
        if incoming[table] and incoming[table] == last.get(table):
            exported[table] = incoming[table]  # Not changed elsewhere.
            continue
        unsaved = not untouched and (table in too_large or table in local and local[table] != last.get(table))
        conn.execute("SAVEPOINT one_table")
        try:
            if table not in known:
                raise ValueError("This release has no such table.")
            raw = _unpack(item, remaining)
            columns, rows = _read_rows(raw)
            if not set(columns) <= set(_columns(conn, table)):
                raise ValueError("This release lacks a stored column.")
            if unsaved:
                complete = _combine(conn, table, columns, rows, keep_local=table in too_large)
            else:
                conn.execute(f"DELETE FROM {_quote(table)}")
                conn.executemany(_insert(table, columns), rows)
            remaining -= len(raw)
        except Exception:
            conn.execute("ROLLBACK TO one_table")
            result.unread[table] = item
        else:
            if unsaved:
                exported[table] = incoming[table]
                result.combined.append(table)
                if not complete:
                    result.replaced[table] = item if table in too_large else here[table]
            else:
                taken.append(table)
        conn.execute("RELEASE one_table")
    after = digests(_pack_tables(conn, stored)[0])
    exported.update({table: after[table] for table in taken if table in after})
    _set_last_stored(conn, exported, incoming)
    return result


def _insert(table: str, columns: list[str], how: str = "INSERT") -> str:
    return f"{how} INTO {_quote(table)} ({', '.join(map(_quote, columns))}) VALUES ({', '.join('?' * len(columns))})"


_CHANGED_IN_SOURCE = "source_changed_at"


def _instant(text: Any) -> datetime | None:
    try:
        found = datetime.fromisoformat(str(text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else None


def _combine(
    conn: sqlite3.Connection, table: str, columns: list[str], rows: Iterable[list[Any]], *, keep_local: bool,
) -> bool:
    """Add stored rows to a table that has unsaved ones. False means that one record had two versions and one is gone.

    Rows that the app numbers itself, such as events, can have the same number in two places without being the same
    record. The local one then gets a new number. ``keep_local`` decides which version of one record stays.
    """
    numbered = conn.execute(
        "SELECT name FROM pragma_table_info(?) WHERE pk>0 AND UPPER(type)='INTEGER' "
        "AND (SELECT COUNT(*) FROM pragma_table_info(?) WHERE pk>0)=1", (table, table),
    ).fetchone()
    number = columns.index(numbered[0]) if numbered and numbered[0] in columns else None
    # Rows that carry the time of change of their own system: the newer one stays, wherever it was stored last.
    changed = columns.index(_CHANGED_IN_SOURCE) if _CHANGED_IN_SOURCE in columns else None
    keys = [row[0] for row in conn.execute("SELECT name FROM pragma_table_info(?) WHERE pk>0", (table,))]
    made_at = next((columns.index(name) for name in _MADE_AT if name in columns), None)
    add, replace = _insert(table, columns, "INSERT OR IGNORE"), _insert(table, columns, "INSERT OR REPLACE")
    same = f"SELECT 1 FROM {_quote(table)} WHERE " + " AND ".join(f"{_quote(name)} IS ?" for name in columns)
    complete = True
    for row in rows:
        if conn.execute(add, row).rowcount or conn.execute(same, row).fetchone():
            continue
        if number is not None and made_at is not None:
            name = _quote(columns[number])
            other = conn.execute(f"SELECT {_quote(columns[made_at])} FROM {_quote(table)} WHERE {name}=?", (row[number],)).fetchone()
            if other and other[0] != row[made_at]:
                conn.execute(f"UPDATE {_quote(table)} SET {name}=(SELECT MAX({name})+1 FROM {_quote(table)}) WHERE {name}=?", (row[number],))
                if conn.execute(add, row).rowcount:
                    continue
        if changed is not None and keys and set(keys) <= set(columns):
            held = conn.execute(f"SELECT {_quote(_CHANGED_IN_SOURCE)} FROM {_quote(table)} WHERE " + " AND ".join(f"{_quote(name)} IS ?" for name in keys), [row[columns.index(name)] for name in keys]).fetchone()
            here, there = _instant(held[0] if held else None), _instant(row[changed])
            if here and there and here != there:
                if there > here:
                    conn.execute(replace, row)
                continue
        complete = False
        if not keep_local:
            conn.execute(replace, row)
    return complete


def read_table(item: Any, limit: int = _MAX_UNPACKED_BYTES) -> tuple[list[str], list[list[Any]]]:
    """Return the columns and rows of a table in stored form. Raises ``ValueError`` when it is larger than ``limit`` bytes."""
    columns, rows = _read_rows(_unpack(item, min(limit, _MAX_UNPACKED_BYTES)))
    return columns, list(rows)


def read_table_preview(item: Any, limit: int) -> tuple[list[str], list[list[Any]], int]:
    """Return the columns, the first ``limit`` rows and the number of rows, without turning every row into objects."""
    raw = _unpack(item)
    columns, rows = _read_rows(raw)
    return columns, list(itertools.islice(rows, max(0, limit))), max(0, raw.count(b"\n"))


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
    import shoir_record_exchange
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
    shoir_record_exchange.ensure_exchange_schema()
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
