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
import json
import math
import os
import sqlite3
import threading
import time
import zlib
from contextvars import ContextVar
from typing import Any, Callable, Iterator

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
# In order of trust: "owner" can be a name that somebody typed.
_OWNER_COLUMNS = ("created_by", "username", "owner", "actor")
_VISITOR = "visitor:"  # Free access without an account: one file per browser session.
_VISITOR_FILE_SECONDS = 24 * 3600
_MAX_UNPACKED_BYTES = 200_000_000

_creating = threading.Lock()
_acting_for: ContextVar[str | None] = ContextVar("shoir_records_account", default=None)


@contextlib.contextmanager
def acting_for(username: str) -> Iterator[None]:
    """Use this account's records in code that has no page, such as a background job."""
    token = _acting_for.set(_account_name(username))
    try:
        yield
    finally:
        _acting_for.reset(token)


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


def _pack_cell(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"b64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, float) and not math.isfinite(value):
        return {"f": repr(value)}
    return value


def _unpack_cell(value: Any) -> Any:
    if isinstance(value, dict):
        return base64.b64decode(value["b64"]) if "b64" in value else float(value["f"])
    if value is None or isinstance(value, (str, int, float)):
        return value
    raise ValueError("A stored record has an unexpected type.")


def _pack_table(columns: list[str], rows: list[tuple]) -> dict[str, Any]:
    # Sorted, so that the same rows always give the same text and digest.
    lines = sorted(json.dumps([_pack_cell(cell) for cell in row], ensure_ascii=False) for row in rows)
    body = json.dumps(columns) + "\n" + "\n".join(lines)
    raw = body.encode("utf-8")
    return {
        "__type__": "records",
        "rows": len(rows),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "value": base64.b64encode(zlib.compress(raw, 6)).decode("ascii"),
    }


def _unpack_table(stored: Any) -> tuple[list[str], list[list[Any]]]:
    unpacker = zlib.decompressobj()
    raw = unpacker.decompress(base64.b64decode(stored["value"], validate=True), _MAX_UNPACKED_BYTES)
    if unpacker.unconsumed_tail or hashlib.sha256(raw).hexdigest() != stored["sha256"]:
        raise ValueError("The stored records are damaged.")
    header, *lines = raw.decode("utf-8").split("\n")
    columns = json.loads(header)
    rows = [[_unpack_cell(cell) for cell in json.loads(line)] for line in lines if line]
    if any(len(row) != len(columns) for row in rows):
        raise ValueError("The stored records are damaged.")
    return columns, rows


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


def export_records(username: str) -> dict[str, dict[str, Any]]:
    """Return every table that has rows, ready to store with the workspace."""
    path = records_path_for(username)
    if not os.path.exists(path):
        return {}
    exported = {}
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
        conn.execute("BEGIN")  # One consistent view of all tables.
        for table in _tables(conn):
            if table in NOT_KEPT or table in SHARED_TABLES or table == _SYNC_TABLE:
                continue
            columns = _columns(conn, table)
            rows = conn.execute(f"SELECT {', '.join(map(_quote, columns))} FROM {_quote(table)}").fetchall()
            if rows:
                exported[table] = _pack_table(columns, rows)
    return exported


def digest(tables: dict[str, Any]) -> str:
    content = {name: item.get("sha256") if isinstance(item, dict) else None for name, item in tables.items()}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode("utf-8")).hexdigest()


def mark_stored(username: str, exported: str, stored: str) -> None:
    """Remember which records the storage service holds.

    ``exported`` is the digest of all tables, ``stored`` of those that fitted.
    """
    path = records_path_for(username)
    if not os.path.exists(path):
        return
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn, conn:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {_SYNC_TABLE}(id INTEGER PRIMARY KEY CHECK(id=1), exported TEXT, stored TEXT)"
        )
        conn.execute(f"INSERT OR REPLACE INTO {_SYNC_TABLE} VALUES(1,?,?)", (exported, stored))


def last_stored(username: str) -> tuple[str, str]:
    """The two digests given to ``mark_stored``. A file without records counts as stored."""
    path = records_path_for(username)
    if os.path.exists(path):
        with contextlib.closing(sqlite3.connect(path, timeout=30)) as conn:
            if _SYNC_TABLE in _tables(conn):
                row = conn.execute(f"SELECT exported, stored FROM {_SYNC_TABLE}").fetchone()
                if row:
                    return row[0], row[1]
    return digest({}), digest({})


def import_records(username: str, stored: dict[str, Any]) -> dict[str, Any]:
    """Put stored records back into the account's file. Return those that could not be read.

    If this server already holds the stored version, its file is as new or newer
    and is left alone. Otherwise the stored version replaces a file that has
    nothing unsaved. In a file that has, stored rows replace rows with the same
    key and other rows stay.
    """
    exported, held = last_stored(username)
    if held == digest(stored):
        return {}
    unsaved = digest(export_records(username)) != exported
    with acting_for(username):
        create_record_tables()
    unread: dict[str, Any] = {}
    with contextlib.closing(sqlite3.connect(records_path_for(username), timeout=30)) as conn:
        known = set(_tables(conn)) - SHARED_TABLES - {_SYNC_TABLE}
        if not unsaved:
            with conn:
                for table in known - NOT_KEPT:
                    conn.execute(f"DELETE FROM {_quote(table)}")
        for table, item in stored.items():
            try:
                if table not in known:
                    raise ValueError("This release has no such table.")
                columns, rows = _unpack_table(item)
                if not columns or not set(columns) <= set(_columns(conn, table)):
                    raise ValueError("This release lacks a stored column.")
                with conn:
                    conn.executemany(
                        f"INSERT OR REPLACE INTO {_quote(table)} ({', '.join(map(_quote, columns))}) "
                        f"VALUES ({', '.join('?' * len(columns))})",
                        rows,
                    )
            except Exception:
                unread[table] = item
    mark_stored(username, digest(stored), digest(stored))
    return unread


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

def _adopt_owned_rows(account: str, target: str) -> None:
    """Copy the account's own rows from the shared file of earlier releases.

    Only rows that name this account as owner are copied, with the rows that
    refer to them by ID. Rows that name nobody stay where they are: there is no
    way to tell whose they are. The shared file is not changed.
    """
    if account.startswith(_VISITOR) or not os.path.exists(SHARED_DB):
        return
    with contextlib.closing(sqlite3.connect(f"file:{SHARED_DB}?mode=ro", uri=True, timeout=30)) as old:
        tables = [name for name in _tables(old) if name not in SHARED_TABLES and name not in NOT_KEPT]
        found: dict[str, tuple[list[str], list[tuple]]] = {}
        ids: dict[str, set] = {}
        children = []
        for table in tables:
            columns = _columns(old, table)
            owner = next((name for name in _OWNER_COLUMNS if name in columns), None)
            if owner is None:
                children.append((table, columns))
                continue
            rows = old.execute(f"SELECT * FROM {_quote(table)} WHERE LOWER({_quote(owner)})=?", (account,)).fetchall()
            if rows:
                found[table] = (columns, rows)
                key = old.execute(f"SELECT name FROM pragma_table_info({_quote(table)}) WHERE pk=1").fetchone()
                if key and key[0].endswith("_id"):
                    position = columns.index(key[0])
                    ids.setdefault(key[0], set()).update(row[position] for row in rows)
        for table, columns in children:
            link = next((name for name in columns if name in ids), None)
            if link is None:
                continue
            position = columns.index(link)
            rows = [row for row in old.execute(f"SELECT * FROM {_quote(table)}") if row[position] in ids[link]]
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
