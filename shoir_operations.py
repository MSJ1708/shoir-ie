"""What goes wrong on this server and how long the account service takes, without anything about a customer.

Each failure is one JSON line in the server log with a reference that the customer also sees, so that a support question
can be matched with its line. The line holds the place, the kind of error and the lines of code. It never holds the error
text, a user name, a file name or a value, because an error text can quote the customer's data.

The figures for the administrator are counted in the memory of this one process. They start at zero after every restart
and are not an availability measurement.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import secrets
import threading
import time
import traceback
from collections import Counter, deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from shoir_lineage import release

_log = logging.getLogger("shoir.operations")
_FOLDER = Path(__file__).resolve().parent
_MAX_KINDS, _KEPT_TIMES, _LOG_EVERY_SECONDS = 500, 500, 60.0
_OTHER = ("other", "more kinds than are counted", "")


class _Figures:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.started = dt.datetime.now(dt.timezone.utc)
        self.failures: Counter = Counter()
        self.last_seen: dict[tuple[str, str, str], dt.datetime] = {}
        self.logged: dict[tuple[str, str, str], tuple[float, str]] = {}
        self.calls: dict[str, Counter] = {}
        self.seconds: dict[str, deque] = {}


_figures = _Figures()


def _where(exc: BaseException) -> list[str]:
    """The lines of this app that the error went through, newest last. Code only: no values."""
    lines = []
    for frame in traceback.extract_tb(exc.__traceback__):
        path = Path(frame.filename)
        if path.is_relative_to(_FOLDER) and "site-packages" not in path.parts:
            lines.append(f"{path.relative_to(_FOLDER).as_posix()}:{frame.lineno}")
    return lines[-8:]


def record_failure(place: str, exc: BaseException) -> str:
    """Count a failure and log it. Returns the reference. ``place`` is a fixed text in the code, never a customer's text."""
    reference = secrets.token_hex(4)
    try:
        where, now = _where(exc), time.monotonic()
        kind = (str(place)[:80], type(exc).__name__, where[-1] if where else "")
        with _figures.lock:
            said = kind
            if kind not in _figures.failures and len(_figures.failures) >= _MAX_KINDS:
                kind = _OTHER
            _figures.failures[kind] += 1
            _figures.last_seen[kind] = dt.datetime.now(dt.timezone.utc)
            count = _figures.failures[kind]
            # A screen that fails on every click must not fill the log.
            logged_at, logged_as = _figures.logged.get(kind, (0.0, ""))
            if logged_as and now - logged_at < (_LOG_EVERY_SECONDS if kind != _OTHER else 1.0):  # "Other" holds different failures.
                return logged_as  # The reference must be one that can be found in the log.
            _figures.logged[kind] = (now, reference)
        _log.error("%s", json.dumps({
            "logger": "shoir.operations", "event": "failure", "reference": reference, "time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "release": release(), "place": said[0], "error": said[1], "code": where, "count_since_start": count,
        }))
    except Exception:  # Recording a failure must never cause another one.
        pass
    return reference


def failure_text(place: str, exc: BaseException) -> str:
    """For the customer's own screen: the error and the reference to give to support."""
    return f"{type(exc).__name__}: {exc}\nReference for support: {record_failure(place, exc)}"


@contextmanager
def timed_call(name: str) -> Iterator[dict[str, str]]:
    """Count one call to a service and how long it took. Set ``outcome`` to "refused" when the service said no."""
    result, begun = {"outcome": "ok"}, time.perf_counter()
    try:
        yield result
    except BaseException:
        if result["outcome"] == "ok":
            result["outcome"] = "failed"
        raise
    finally:
        with _figures.lock:
            if name in _figures.calls or len(_figures.calls) < _MAX_KINDS:
                _figures.calls.setdefault(name, Counter())[result["outcome"]] += 1
                _figures.seconds.setdefault(name, deque(maxlen=_KEPT_TIMES)).append(time.perf_counter() - begun)


def summary() -> dict[str, Any]:
    """The figures since this process started."""
    with _figures.lock:
        failures = [{"Place": place, "Error": error, "Code": code, "Times": count, "Last (UTC)": _figures.last_seen[(place, error, code)].strftime("%Y-%m-%d %H:%M")}
                    for (place, error, code), count in _figures.failures.most_common()]
        calls = [(name, dict(count), list(_figures.seconds[name])) for name, count in sorted(_figures.calls.items())]
    rows = []
    for name, count, seconds in calls:
        times = pd.Series(seconds)
        rows.append({"Call": name, "Answered": count.get("ok", 0), "Refused": count.get("refused", 0), "Failed": count.get("failed", 0),
                     "Median s": round(float(times.median()), 2), "95% within s": round(float(times.quantile(0.95)), 2)})
    return {"started": _figures.started, "release": release(),
            "failures": pd.DataFrame(failures, columns=["Place", "Error", "Code", "Times", "Last (UTC)"]),
            "calls": pd.DataFrame(rows, columns=["Call", "Answered", "Refused", "Failed", "Median s", "95% within s"])}


def render_operations_panel() -> None:
    """For the Admin Panel, after its access check."""
    import streamlit as st

    from shoir_table_view import show_first

    figures = summary()
    from durable_account_store import account_service_source

    service = account_service_source()
    if service["uses_built_in_default"]:
        st.warning("This copy of the app has no account-service setting, so it uses the address built into the code: the live service. "
                   "A copy that is not the live app signs in and saves against live accounts. Set the environment and the service "
                   "address in the app's settings (see DURABLE_ACCOUNTS_SETUP.md).")
    else:
        st.caption(f"Account service: {service['environment']} environment, address from {service['source']}.")
    with st.expander("Server health since the last restart"):
        st.caption(f"This server process started {figures['started']:%Y-%m-%d %H:%M} UTC, release {figures['release']}. The figures are lost at a restart "
                   "and do not show time when the app was down. They hold no customer data.")
        st.markdown("**Calls to the account service**")
        if figures["calls"].empty:
            st.write("No call yet.")
        else:
            show_first(figures["calls"], 100, hide_index=True)
            st.caption("Refused: the service said no, for example to a wrong password. Failed: no answer or an error of the service. "
                       f"Times are of the last {_KEPT_TIMES} calls of each kind.")
        st.markdown("**Failures in the app**")
        if figures["failures"].empty:
            st.write("No recorded failure.")
        else:
            show_first(figures["failures"], 100, hide_index=True)
            st.caption('Search the server log for the reference that a customer gives you, or for "shoir.operations".')
