"""Trust boundary for customer-supplied queries, DSNs, URLs and secret references.

One server process and one SQLite file serve every customer, so nothing a customer
types may reach that file, the server's own credentials, or an address inside the
hosting network. The rules are enforced here rather than in each screen:

* SQL runs in a private in-memory database that holds only the tables passed in.
* A server-side token is released only to a named owner, for its approved host.
* Outbound HTTPS, PostgreSQL, MQTT and OPC UA connections go to a validated public address, and
  the validated address is the one that is connected to (no second DNS lookup).
"""
from __future__ import annotations

import http.client
import json
import re
from contextvars import ContextVar
import socket
import sqlite3
import ssl
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.parse import parse_qsl, unquote, urlsplit

import pandas as pd

from shoir_rest_connector import (
    ConnectorFailure,
    _config_value,
    _parse_allowlisted_hosts,
    _PinnedHTTPSConnection,
    _resolve_pinned_ip,
)

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_CELL_BYTES = 1_000_000
MAX_RESULT_BYTES = 50_000_000
MAX_TIMEOUT_SECONDS = 60.0
_SECRET_REFERENCE = re.compile(r"(?:env:)?(SHOIR_CONNECTOR_[A-Z0-9_]+)_TOKEN")
_POSTGRES_TLS_MODES = {"require", "verify-ca", "verify-full"}


class ConnectorBlocked(ValueError):
    """The request crosses a trust boundary. The message is safe to show a customer."""


# --- Customer SQL -----------------------------------------------------------

# load_extension reads files. json_patch took 25 s for two objects of 40,000 keys, and SQLite cannot be interrupted inside it.
_REFUSED_FUNCTIONS = frozenset({"load_extension", "json_patch", "jsonb_patch"})
# The longest LIKE or GLOB pattern SQLite itself accepts.
MAX_PATTERN_CHARACTERS = 50_000
_deadline: ContextVar[float | None] = ContextVar("shoir_sql_deadline", default=None)
_READ_ONLY_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE}


def _authorize_read_only(action, arg1, arg2, _database, _trigger):
    if action in _READ_ONLY_ACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and str(arg2 or "").lower() not in _REFUSED_FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _check_time() -> None:
    """SQLite looks at the clock only between its own steps, so each function that can take long looks at it too."""
    limit = _deadline.get()
    if limit is not None and time.monotonic() > limit:
        raise ValueError("The query exceeded its time limit.")


def _as_text(value: Any) -> str:
    """The text that SQLite itself makes of a value."""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, float):
        number, mark, power = f"{value:.15g}".partition("e")
        return number + ("" if set(".ni") & set(number) else ".0") + mark + power
    return str(value)


def _instr(text: Any, part: Any) -> int | None:
    if text is None or part is None:
        return None
    _check_time()
    if isinstance(text, bytes) and isinstance(part, bytes):
        return text.find(part) + 1
    return _as_text(text).find(_as_text(part)) + 1


def _replace(text: Any, old: Any, new: Any) -> str | None:
    if text is None or old is None or new is None:
        return None
    text, old, new = _as_text(text), _as_text(old), _as_text(new)
    _check_time()
    if not old:
        return text
    if len(text) + text.count(old) * max(0, len(new) - len(old)) > MAX_CELL_BYTES:
        raise ValueError("The text is too long.")
    return text.replace(old, new)


def _trim(strip: Callable[[str, str], str]) -> Callable[[Any, Any], str | None]:
    def trim(text: Any, characters: Any) -> str | None:
        if text is None or characters is None:
            return None
        if len(_as_text(characters)) > 1000:
            raise ValueError("Too many characters to trim.")
        return strip(_as_text(text), _as_text(characters))
    return trim


_ANY_SIGN = "[\\x00-\\U0010ffff]"


def _one_of(marks: str, inverted: bool) -> str:
    """A GLOB set such as ``a-z_`` as a regular expression. A range that runs backwards contains nothing."""
    ranges, position, before = "", 0, ""
    while position < len(marks):
        mark, position = marks[position], position + 1
        if mark == "-" and before and position < len(marks):
            last, position = marks[position], position + 1
            ranges += f"{re.escape(before)}-{re.escape(last)}" if before <= last else ""
            before = ""
        else:
            ranges += re.escape(mark)
            # A set that starts with "]" contains it, but it does not begin a range.
            before = "" if mark == "]" else mark
    if not ranges:
        return _ANY_SIGN if inverted else _ANY_SIGN.replace("[", "[^", 1)
    return f"[{'^' * inverted}{ranges}]"


def _pieces(pattern: str, many: str, one: str, escape: str = "", sets: bool = False) -> list[list[str]] | None:
    """Cut a LIKE or GLOB pattern at its "any text" signs. Every entry of a piece stands for exactly one sign of text."""
    pieces: list[list[str]] = [[]]
    position = 0
    while position < len(pattern):
        sign, position = pattern[position], position + 1
        if escape and sign == escape:
            if position == len(pattern):
                return None  # Matches nothing, as in SQLite.
            pieces[-1].append(re.escape(pattern[position]))
            position += 1
        elif sign == many:
            pieces.append([])
        elif sign == one:
            pieces[-1].append(_ANY_SIGN)
        elif sets and sign == "[":
            start = position + pattern.startswith("^", position)
            end = pattern.find("]", start + 1)
            if end < 0:
                return None
            pieces[-1].append(_one_of(pattern[start:end], start > position))
            position = end + 1
        else:
            pieces[-1].append(re.escape(sign))
    return pieces


def _matches(pieces: list[list[str]] | None, text: str) -> bool:
    """The first place that fits is always good enough, so the work never grows faster than text times pattern."""
    if pieces is None:
        return False
    _check_time()
    if sum(map(len, pieces)) > MAX_PATTERN_CHARACTERS:
        raise ValueError("The pattern is too long.")
    if sum(map(len, pieces)) * len(text) > 100_000_000:
        raise ValueError("The pattern is too long for this text.")
    patterns = [re.compile("".join(piece)) for piece in pieces]
    end = len(text) - len(pieces[-1])
    if len(pieces) == 1:
        return end == 0 and patterns[0].match(text) is not None
    position = 0
    for number, pattern in enumerate(patterns[:-1]):
        found = pattern.search(text, position) if number else pattern.match(text)
        if found is None:
            return False
        position = found.end()
    return end >= position and patterns[-1].match(text, end) is not None


_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _like(pattern: Any, text: Any, escape: Any = "") -> bool | None:
    if pattern is None or text is None or escape is None:
        return None
    pattern, text, escape = (_as_text(value).translate(_LOWER) for value in (pattern, text, escape))
    return _matches(_pieces(pattern, "%", "_", escape), text)


def _glob(pattern: Any, text: Any) -> bool | None:
    if pattern is None or text is None:
        return None
    return _matches(_pieces(_as_text(pattern), "*", "?", sets=True), _as_text(text))


def _use_bounded_functions(conn: sqlite3.Connection) -> None:
    """Replace the functions that can take many seconds for one cell. SQLite checks the time limit only between calls."""
    conn.create_function("instr", 2, _instr, deterministic=True)
    conn.create_function("replace", 3, _replace, deterministic=True)
    for name, strip in (("trim", str.strip), ("ltrim", str.lstrip), ("rtrim", str.rstrip)):
        conn.create_function(name, 2, _trim(strip), deterministic=True)
    conn.create_function("like", 2, _like, deterministic=True)
    conn.create_function("like", 3, _like, deterministic=True)
    conn.create_function("glob", 2, _glob, deterministic=True)


def query_isolated_tables(
    tables: Mapping[str, pd.DataFrame], sql: str, *, limit: int = 1000, timeout: float = 5.0,
) -> pd.DataFrame:
    """Run one read-only query over ``tables`` and nothing else."""
    statement = str(sql or "").strip()
    if not statement:
        raise ConnectorBlocked("Enter a SELECT query.")
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("PRAGMA temp_store=FILE")  # Large sorts use the disk, not the memory shared with other customers.
        for name, frame in tables.items():
            prepared = frame.copy()
            prepared.columns = [str(column) for column in prepared.columns]
            for column in prepared.columns[prepared.dtypes == object]:
                prepared[column] = prepared[column].map(
                    lambda value: value if value is None or isinstance(value, (str, int, float)) else str(value))
            prepared.to_sql(str(name), conn, index=False)
        conn.commit()
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_CELL_BYTES)
        conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, max([200, *(frame.shape[1] + 20 for frame in tables.values())]))
        conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        _use_bounded_functions(conn)
        conn.set_authorizer(_authorize_read_only)
        deadline = time.monotonic() + float(timeout)
        _deadline.set(deadline)
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1_000)
        try:
            cursor = conn.execute(statement)
            if cursor.description is None:
                raise ConnectorBlocked("Only a single SELECT query is allowed.")
            rows, size = [], 0
            for row in cursor:
                size += sum(len(cell) if isinstance(cell, (str, bytes)) else 8 for cell in row)
                if size > MAX_RESULT_BYTES:
                    raise ConnectorBlocked("The result is larger than 50 MB. Select fewer rows or columns.")
                rows.append(row)
                if len(rows) >= max(1, int(limit)):
                    break
        except (sqlite3.Error, sqlite3.Warning) as exc:
            if "interrupted" in str(exc) or time.monotonic() > deadline:
                raise ConnectorBlocked("The query exceeded its time limit. Narrow it and try again.") from exc
            raise ConnectorBlocked(f"The query could not run: {exc}") from exc
        return pd.DataFrame(rows, columns=[item[0] for item in cursor.description])
    finally:
        conn.close()


# --- Server-side secrets ----------------------------------------------------

def secret_reference_name(reference: str) -> str:
    """The reference when it is one, otherwise nothing. People paste the token itself, and that must not be stored."""
    value = str(reference or "").strip()
    return value if _SECRET_REFERENCE.fullmatch(value) else ""


def resolve_connector_secret(reference: str, *, username: str, host: str, port: int) -> str:
    """Return a connector token only for its named owner and its approved host.

    An administrator configures ``SHOIR_CONNECTOR_<NAME>_TOKEN`` with a matching
    ``_ENDPOINT`` and ``_OWNERS`` (comma-separated usernames), and lists the host in
    ``SHOIR_CONNECTOR_ALLOWED_HOSTS``. Anything missing or different fails closed.
    """
    value = str(reference or "").strip()
    if not value:
        return ""
    refused = ConnectorBlocked(
        "This secret reference is not available to your account for this endpoint. An administrator "
        "must register the connector token, its endpoint and its owners before it can be used.")
    match = _SECRET_REFERENCE.fullmatch(value)
    if not match:
        raise refused
    prefix = match.group(1)
    owners = {item.strip().casefold() for item in _config_value(prefix + "_OWNERS").split(",") if item.strip()}
    if not str(username or "").strip() or str(username).strip().casefold() not in owners:
        raise refused
    try:
        approved = urlsplit(_config_value(prefix + "_ENDPOINT"))
        approved_target = ((approved.hostname or "").lower(), approved.port or 443)
        target = (str(host or "").rstrip(".").lower(), int(port))
        allowlist = _parse_allowlisted_hosts(_config_value("SHOIR_CONNECTOR_ALLOWED_HOSTS"))
    except (ValueError, ConnectorFailure) as exc:
        raise refused from exc
    if not target[0] or target != approved_target or target not in allowlist:
        raise refused
    token = _config_value(prefix + "_TOKEN")
    if not token:
        raise refused
    return token


# --- Outbound connections ---------------------------------------------------

def public_address(host: str, port: int, resolver: Callable[..., Any] | None = None) -> str:
    """Resolve ``host`` and return one public address, refusing internal networks."""
    try:
        return _resolve_pinned_ip(host, port, (), resolver=resolver)
    except ConnectorFailure as exc:
        if exc.status == "DESTINATION_BLOCKED":
            raise ConnectorBlocked("The endpoint must resolve to a public internet address.") from exc
        raise ConnectorBlocked("The endpoint's hostname could not be resolved.") from exc


@dataclass(frozen=True)
class GuardedResponse:
    status: int
    content_type: str
    body: bytes
    link: str = ""  # The Link header, in which some sources name the next page.
    retry_after: str = ""

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


def _https_get(host: str, port: int, pinned_ip: str, target: str, headers: Mapping[str, str], timeout: float):
    """GET with one total time limit. The socket timeout alone restarts at every byte, so a server that sends one byte
    a second could hold a session thread for as long as it likes."""
    connection = _PinnedHTTPSConnection(host, port, pinned_ip, timeout)
    expired = threading.Event()

    def stop() -> None:
        expired.set()
        connection.close()  # Closing the socket ends a read that is blocked in another thread.

    watchdog = threading.Timer(timeout, stop)
    watchdog.daemon = True
    watchdog.start()
    try:
        connection.request("GET", target, headers=dict(headers))
        response = connection.getresponse()
        body = bytearray()
        while len(body) <= MAX_RESPONSE_BYTES:
            chunk = response.read(min(65_536, MAX_RESPONSE_BYTES + 1 - len(body)))
            if not chunk:
                break
            body += chunk
            if expired.is_set():
                break
        if expired.is_set():
            raise ConnectorBlocked("The endpoint did not finish answering within the time limit.")
        if len(body) > MAX_RESPONSE_BYTES:
            raise ConnectorBlocked("The response is larger than the 5 MiB limit.")
        return response.status, str(response.getheader("Content-Type") or ""), bytes(body), str(response.getheader("Link") or ""), str(response.getheader("Retry-After") or "")
    except (OSError, http.client.HTTPException, ValueError):
        if expired.is_set():
            raise ConnectorBlocked("The endpoint did not answer within the time limit.") from None
        raise
    finally:
        watchdog.cancel()
        connection.close()


def parse_https_url(url: str) -> tuple[str, int, str]:
    """Return host, port and request target for a plain HTTPS URL."""
    try:
        parts = urlsplit(str(url or "").strip())
        host, port = (parts.hostname or "").rstrip(".").lower(), parts.port or 443
    except ValueError as exc:
        raise ConnectorBlocked("The endpoint is not a valid URL.") from exc
    if parts.scheme.lower() != "https" or not host:
        raise ConnectorBlocked("The endpoint must be an https:// URL.")
    if parts.username or parts.password:
        raise ConnectorBlocked("Do not put credentials in the URL.")
    target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    if any(ord(character) <= 32 or ord(character) == 127 for character in target):
        raise ConnectorBlocked("The endpoint contains unsupported characters.")
    return host, port, target


def guarded_get(
    url: str, *, token: str = "", timeout: float = 8.0, resolver: Callable[..., Any] | None = None,
) -> GuardedResponse:
    """GET a public HTTPS URL without following redirects."""
    host, port, target = parse_https_url(url)
    if len(token) > 4096 or any(ord(character) < 32 or ord(character) == 127 for character in token):
        raise ConnectorBlocked("The token is too long or contains unsupported characters.")
    headers = {"Accept": "application/json", "User-Agent": "Shoir-IE-Connector/1.0", "Connection": "close"}
    if token:
        headers["Authorization"] = "Bearer " + token
    pinned_ip = public_address(host, port, resolver)
    seconds = min(MAX_TIMEOUT_SECONDS, max(1.0, float(timeout)))
    try:
        status, content_type, body, *headers_read = _https_get(host, port, pinned_ip, target, headers, seconds)
    except ssl.SSLError as exc:
        raise ConnectorBlocked("The endpoint's TLS certificate could not be verified.") from exc
    if 300 <= status < 400:
        raise ConnectorBlocked("The endpoint answered with a redirect, which is not followed. Use the final URL.")
    return GuardedResponse(status, content_type, body, *headers_read)


def pinned_opcua_endpoint(endpoint: str, *, resolver: Callable[..., Any] | None = None) -> str:
    """Return the endpoint with its host name replaced by the validated address."""
    try:
        parts = urlsplit(str(endpoint or "").strip())
        host, port = parts.hostname or "", parts.port or 4840
    except ValueError as exc:
        raise ConnectorBlocked("The OPC UA endpoint is not a valid address.") from exc
    if parts.scheme.lower() != "opc.tcp" or not host:
        raise ConnectorBlocked("Use an endpoint such as opc.tcp://plc.example.com:4840.")
    address = public_address(host, port, resolver)
    return f"opc.tcp://{f'[{address}]' if ':' in address else address}:{port}{parts.path}"


def pinned_mqtt_client(host: str, port: int, *, timeout: float = 8.0, resolver: Callable[..., Any] | None = None):
    """Return an MQTT client that connects to the validated address. TLS still checks the certificate against ``host``."""
    import paho.mqtt.client as mqtt

    address = public_address(host, port, resolver)

    class PinnedClient(mqtt.Client):
        def _create_socket_connection(self) -> socket.socket:
            return socket.create_connection((address, port), timeout=min(MAX_TIMEOUT_SECONDS, max(1.0, float(timeout))))

    return PinnedClient(mqtt.CallbackAPIVersion.VERSION2)


CONNECTION_ERRORS = (OSError, http.client.HTTPException, socket.timeout)


def postgres_connect_arguments(
    dsn: str, *, timeout: float = 8.0, resolver: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Turn a customer DSN into explicit libpq arguments.

    The DSN is never passed to libpq as text: options such as ``host``, ``service``,
    ``passfile`` or ``sslkey`` could redirect the connection or read server files.
    """
    try:
        parts = urlsplit(str(dsn or "").strip())
        host, port = (parts.hostname or "").lower(), parts.port or 5432
    except ValueError as exc:
        raise ConnectorBlocked("The PostgreSQL DSN is not valid.") from exc
    if parts.scheme.lower() not in {"postgres", "postgresql"} or not host:
        raise ConnectorBlocked("Use a DSN such as postgresql://user:password@db.example.com:5432/database.")
    options = dict(parse_qsl(parts.query, keep_blank_values=True))
    # Without a choice, the server's certificate and name are checked. "require" encrypts but accepts any certificate,
    # so it is used only when the customer writes it into the DSN.
    tls_mode = options.pop("sslmode", "verify-full").lower()
    if options:
        raise ConnectorBlocked("The only DSN option supported is sslmode.")
    if tls_mode not in _POSTGRES_TLS_MODES:
        raise ConnectorBlocked("PostgreSQL connections must use TLS (sslmode=require or stricter).")
    return {
        "host": host, "hostaddr": public_address(host, port, resolver), "port": port,
        "user": unquote(parts.username or ""), "password": unquote(parts.password or ""),
        "dbname": unquote(parts.path.lstrip("/")) or "postgres", "sslmode": tls_mode,
        "connect_timeout": max(1, int(min(MAX_TIMEOUT_SECONDS, float(timeout)))),
        "application_name": "shoir-ie-connector",
    }


def connect_postgres_read_only(dsn: str, *, timeout: float = 8.0):
    """Open a read-only PostgreSQL session with a statement time limit."""
    import psycopg2

    conn = psycopg2.connect(**postgres_connect_arguments(dsn, timeout=timeout))
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cursor:
            cursor.execute("SET statement_timeout = %s", (int(min(MAX_TIMEOUT_SECONDS, float(timeout)) * 1000),))
        conn.commit()  # A session setting is undone if its transaction later rolls back.
    except Exception:
        conn.close()
        raise
    return conn
