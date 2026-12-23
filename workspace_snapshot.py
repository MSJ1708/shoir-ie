"""Turn a Streamlit session into storable JSON and back, without changing any value.

Two rules matter more than the rest:

* Sign-in state, secrets and approvals never enter a snapshot and are never
  taken from one. Older snapshots contain them, so both directions filter.
* Nothing is quietly altered. A value that cannot be stored exactly is left out
  and reported by name.

Frames keep the "split" JSON layout that earlier releases wrote, so an older
release can still open a newer snapshot after a rollback.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import math
import re
from io import StringIO
from typing import Any, Iterable, MutableMapping

import numpy as np
import pandas as pd

VERSION_KEY = "__snapshot_version__"
SNAPSHOT_VERSION = 2

# Set only by sign-in. A saved copy is stale at best and forged at worst.
IDENTITY_KEYS = frozenset({
    "authenticated", "current_user", "user_role", "user_tier", "user_email", "role", "current_role",
    "admin", "is_admin", "is_workspace_admin", "mfa_verified", "auth_mfa_verified", "mfa_challenge_verified",
    "remote_session_token", "subscription_expires_at", "subscription_expired_notice",
})
_IDENTITY_PREFIXES = ("renewal_", "expired_renewal_", "signin_", "reg_", "payment_", "signup_", "trial_")
_APPROVAL_SUFFIXES = ("_approved", "_approval")
_SECRET_NAME = re.compile(
    r"(?:^|_)(?:tokens?|secrets?|passwords?|passwd|pwd|passphrase|api_?keys?|credentials?|bearer|otp|"
    r"cookies?|private_key|access_key|client_secret)(?:_|$)"
)

# Bookkeeping flags that are safe to restore from a snapshot written before
# buttons were told apart from tick boxes.
_LEGACY_TRUE_FLAGS = frozenset({"onboarded", "sample_data_loaded"})


class Unsupported(TypeError):
    """The value has no exact JSON form."""


def is_identity_key(key: str) -> bool:
    return (
        key.startswith("_")
        or key in IDENTITY_KEYS
        or key.startswith(_IDENTITY_PREFIXES)
        or key.endswith(_APPROVAL_SUFFIXES)
    )


def is_secret(name: Any, value: Any) -> bool:
    """True when a named value looks like a credential. A count of tokens does not."""
    if value is None or isinstance(value, (bool, int, float, pd.DataFrame)):
        return False
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(name)).lower()
    return bool(_SECRET_NAME.search(re.sub(r"[^a-z0-9]+", "_", text)))


def is_widget_event(value: Any) -> bool:
    """True for pending table edits, chart selections and uploaded files.

    Pending edits are already part of the table the module stores. Restoring
    them as well would add the same rows a second time.
    """
    if isinstance(value, dict) or hasattr(value, "keys"):
        keys = set(value.keys())
        return keys == {"edited_rows", "added_rows", "deleted_rows"} or keys == {"selection"}
    return type(value).__name__ in {"UploadedFile", "DeletedFile", "UploadedFileRec"}


def pressed_widget_keys(session_state: Any) -> set[str]:
    """Keys that belong to buttons and other one-shot widgets in the running app.

    A saved press would run the button's action again after the next sign-in.
    Streamlit has no public way to ask what kind of widget owns a key. If its
    internals change, a contract test fails and this returns an empty set.
    """
    try:
        from streamlit.runtime.scriptrunner_utils.script_run_context import get_script_run_ctx

        context = get_script_run_ctx(suppress_warning=True)
        if context is None:
            return set()
        state = context.session_state._state
        metadata = state._new_widget_state.widget_metadata
        pressed = set()
        for widget_id, key in dict(state._key_id_mapper.id_key_mapping).items():
            details = metadata.get(widget_id)
            if details is not None and (
                "trigger" in details.value_type
                or details.value_type in {"file_uploader_state_value", "chat_input_value"}
            ):
                pressed.add(str(key))
        return pressed
    except Exception:
        return set()


# --- values ------------------------------------------------------------------

def pack(value: Any) -> Any:
    """Return an exact JSON form of ``value`` or raise ``Unsupported``."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, np.generic) and not isinstance(value, (np.datetime64, np.timedelta64)):
        return pack(value.item())
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else {"__type__": "float", "value": repr(value)}
    if value is pd.NaT or value is pd.NA:
        return {"__type__": "missing", "value": "NaT" if value is pd.NaT else "NA"}
    if isinstance(value, pd.DataFrame):
        return _pack_frame(value)
    if isinstance(value, pd.Series):
        frame = value.to_frame(name="value")
        return {"__type__": "series", "value": frame["value"].to_json(date_format="iso"),
                "frame": _pack_frame(frame), "name": pack(value.name)}
    if isinstance(value, pd.Timestamp):
        return {"__type__": "timestamp", "value": value.isoformat()}
    if isinstance(value, dt.datetime):
        return {"__type__": "datetime", "value": value.isoformat()}
    if isinstance(value, dt.date):
        return {"__type__": "date", "value": value.isoformat()}
    if isinstance(value, dt.time):
        return {"__type__": "time", "value": value.isoformat()}
    if isinstance(value, dt.timedelta):
        return {"__type__": "timedelta", "value": pd.Timedelta(value).value}
    if isinstance(value, np.ndarray):
        if value.dtype.kind in "biufU":
            return {"__type__": "ndarray", "value": [pack(item) for item in value.ravel().tolist()],
                    "dtype": str(value.dtype), "shape": list(value.shape)}
        raise Unsupported(f"array of {value.dtype}")
    if isinstance(value, (bytes, bytearray)):
        return {"__type__": "bytes", "value": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, dict):
        kept = {key: item for key, item in value.items() if not is_secret(key, item)}
        if all(isinstance(key, str) for key in kept):
            return {"__type__": "dict", "value": {key: pack(item) for key, item in kept.items()}}
        return {"__type__": "mapping", "value": [[pack(key), pack(item)] for key, item in kept.items()]}
    for kind, name in ((list, "list"), (tuple, "tuple"), (set, "set"), (frozenset, "set")):
        if isinstance(value, kind):
            return {"__type__": name, "value": [pack(item) for item in value]}
    raise Unsupported(type(value).__name__)


def unpack(value: Any) -> Any:
    """Undo ``pack``. Also reads every form written by earlier releases."""
    if not isinstance(value, dict) or "__type__" not in value:
        return value
    kind, payload = value["__type__"], value.get("value")
    if kind == "dataframe":
        return _unpack_frame(value) if value.get("exact") else _unpack_legacy_frame(value)
    if kind == "series":
        if "frame" in value:
            series = _unpack_frame(value["frame"])["value"]
            series.name = unpack(value.get("name"))
            return series
        return pd.read_json(StringIO(payload), typ="series")
    if kind == "float":
        return float(payload)
    if kind == "missing":
        return pd.NaT if payload == "NaT" else pd.NA
    if kind == "timestamp":
        return pd.Timestamp(payload)
    if kind == "datetime":
        try:
            return dt.datetime.fromisoformat(payload)
        except ValueError:
            return payload
    if kind == "date":
        return dt.date.fromisoformat(payload)
    if kind == "time":
        return dt.time.fromisoformat(payload)
    if kind == "timedelta":
        return pd.Timedelta(payload).to_pytimedelta()
    if kind == "ndarray":
        return np.array([unpack(item) for item in payload], dtype=value["dtype"]).reshape(value["shape"])
    if kind == "bytes":
        return base64.b64decode(payload)
    if kind == "dict":
        return {key: unpack(item) for key, item in payload.items()}
    if kind == "mapping":
        return {unpack(key): unpack(item) for key, item in payload}
    if kind == "list":
        return [unpack(item) for item in payload]
    if kind == "tuple":
        return tuple(unpack(item) for item in payload)
    if kind == "set":
        return {unpack(item) for item in payload}
    raise Unsupported(f"unknown stored type {kind!r}")


# --- frames ------------------------------------------------------------------

def _is_text(dtype: Any) -> bool:
    return isinstance(dtype, pd.StringDtype)


def _cells(series: pd.Series) -> list[Any]:
    dtype = series.dtype
    if isinstance(dtype, pd.CategoricalDtype):
        return [None if missing else pack(item) for item, missing in zip(series.tolist(), series.isna())]
    if dtype.kind in "mM":
        text = series.map(lambda item: None if pd.isna(item) else (
            item.isoformat() if dtype.kind == "M" else int(pd.Timedelta(item).value)), na_action=None)
        return [None if pd.isna(item) else item for item in text.astype(object).tolist()]
    if dtype.kind in "iub" and isinstance(dtype, np.dtype):
        return series.tolist()
    if dtype.kind == "f" and isinstance(dtype, np.dtype):
        # NaN is written as null, as before. Infinity needs its own marker.
        return [item if math.isfinite(item) else (None if math.isnan(item) else pack(item)) for item in series.tolist()]
    if dtype == object:
        return [pack(item) for item in series.tolist()]
    return [None if pd.isna(item) else pack(item) for item in series.tolist()]


def _describe(index: pd.Index) -> dict[str, Any]:
    details: dict[str, Any] = {"names": [pack(name) for name in index.names]}
    if isinstance(index, pd.RangeIndex):
        details["range"] = [index.start, index.stop, index.step]
    elif isinstance(index, pd.MultiIndex):
        details["multi"] = True
    else:
        details["dtype"] = str(index.dtype)
    return details


def _labels(index: pd.Index) -> list[Any]:
    if isinstance(index, pd.RangeIndex):
        return list(index)
    if isinstance(index, pd.MultiIndex):
        return [[pack(part) for part in label] for label in index]
    return _cells(index.to_series(index=range(len(index))))


def _pack_frame(frame: pd.DataFrame) -> dict[str, Any]:
    series = [frame.iloc[:, position] for position in range(frame.shape[1])]
    columns = [_cells(item) for item in series]
    body = {
        "columns": _labels(frame.columns),
        "index": _labels(frame.index),
        "data": [list(row) for row in zip(*columns)] if columns else [[] for _ in range(len(frame))],
    }
    packed = {
        "__type__": "dataframe",
        "value": json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        "dtypes": [str(item.dtype) for item in series],
        "exact": 1,
        "index": _describe(frame.index),
        "columns": _describe(frame.columns),
    }
    categories = {
        str(position): {"values": [pack(item) for item in column.dtype.categories], "ordered": bool(column.dtype.ordered)}
        for position, column in enumerate(series) if isinstance(column.dtype, pd.CategoricalDtype)
    }
    if categories:
        packed["categories"] = categories
    return packed


def _column(values: Iterable[Any], dtype: str, categories: dict[str, Any] | None = None) -> pd.Series:
    cells = [unpack(item) for item in values]
    if categories is not None:
        kind = pd.CategoricalDtype([unpack(item) for item in categories["values"]], ordered=categories["ordered"])
        return pd.Series(pd.Categorical(cells, dtype=kind))
    if dtype.startswith("datetime64"):
        series = pd.to_datetime(pd.Series(cells, dtype=object), format="ISO8601", utc="," in dtype)
        return series.dt.tz_convert(dtype[dtype.index(",") + 1:-1].strip()).astype(dtype) if "," in dtype else series.astype(dtype)
    if dtype.startswith("timedelta64"):
        return pd.Series(pd.to_timedelta(cells, unit="ns")).astype(dtype)
    if dtype == "object":
        return pd.Series(cells, dtype=object)
    return pd.Series(cells, dtype=dtype)


def _rebuild_index(labels: list[Any], details: dict[str, Any]) -> pd.Index:
    names = [unpack(name) for name in details["names"]]
    if "range" in details:
        return pd.RangeIndex(*details["range"], name=names[0])
    if details.get("multi"):
        return pd.MultiIndex.from_tuples([tuple(unpack(part) for part in label) for label in labels], names=names)
    if details["dtype"] == "category":
        return pd.CategoricalIndex([unpack(label) for label in labels], name=names[0])
    return pd.Index(_column(labels, details["dtype"]), name=names[0])


def _unpack_frame(value: dict[str, Any]) -> pd.DataFrame:
    body = json.loads(value["value"])
    dtypes, categories = value["dtypes"], value.get("categories", {})
    rows = body["data"]
    frame = pd.concat(
        [_column([row[position] for row in rows], dtype, categories.get(str(position)))
         for position, dtype in enumerate(dtypes)],
        axis=1,
    ) if dtypes else pd.DataFrame(index=range(len(body["index"])))
    frame.index = _rebuild_index(body["index"], value["index"])
    frame.columns = _rebuild_index(body["columns"], value["columns"])
    return frame


def _unpack_legacy_frame(value: dict[str, Any]) -> pd.DataFrame:
    frame = pd.read_json(StringIO(value["value"]), orient="split")
    saved = value.get("dtypes")
    if isinstance(saved, list) and len(saved) == len(frame.columns):
        for column, dtype in zip(frame.columns, saved):
            try:
                frame[column] = frame[column].astype(dtype)
            except (TypeError, ValueError, OverflowError):
                import warnings

                warnings.warn(
                    f"Could not restore saved dtype {dtype!r} for workspace column {str(column)!r}; "
                    "the parsed dtype was retained.",
                    RuntimeWarning, stacklevel=2,
                )
    return frame


# --- whole session -----------------------------------------------------------

def build_snapshot(
    session_state: MutableMapping[str, Any], excluded, max_bytes: int, ready: dict[str, Any] | None = None,
) -> tuple[str, list[str], list[str]]:
    """Return ``(json_text, too_large, unsupported)``. ``ready`` holds items that are already in stored form.

    When the workspace is over ``max_bytes``, the largest items are left out
    until the rest fits, so one big table cannot stop everything else saving.
    """
    pressed = pressed_widget_keys(session_state)
    parts: dict[str, str] = {}
    unsupported: list[str] = []
    for key, value in list(session_state.items()):
        key = str(key)
        if excluded(key) or key in pressed or is_secret(key, value) or is_widget_event(value):
            continue
        try:
            parts[key] = json.dumps(pack(value), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (Unsupported, TypeError, ValueError, OverflowError, RecursionError):
            unsupported.append(key)
    for key, stored in (ready or {}).items():
        parts[key] = json.dumps(stored, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    sizes = {key: len(json.dumps(key)) + len(text.encode("utf-8")) + 2 for key, text in parts.items()}
    total = sum(sizes.values()) + 64
    too_large: list[str] = []
    for key in sorted(sizes, key=sizes.__getitem__, reverse=True):
        if total <= max_bytes:
            break
        total -= sizes[key]
        too_large.append(key)
        del parts[key]
    body = [f"{json.dumps(VERSION_KEY)}:{SNAPSHOT_VERSION}"]
    body += [f"{json.dumps(key, ensure_ascii=False)}:{text}" for key, text in parts.items()]
    return "{" + ",".join(body) + "}", sorted(too_large), sorted(unsupported)


def read_snapshot(payload: dict[str, Any], excluded) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(values, unread)``; ``unread`` keeps the stored form of items that failed to open."""
    current = isinstance(payload.get(VERSION_KEY), int) and payload[VERSION_KEY] >= 2
    values: dict[str, Any] = {}
    unread: dict[str, Any] = {}
    for key, stored in payload.items():
        key = str(key)
        if key == VERSION_KEY or excluded(key):
            continue
        if stored is True and not current and key not in _LEGACY_TRUE_FLAGS:
            # Earlier releases saved pressed buttons. A press cannot be told from
            # a ticked box, and running an action unasked is the worse mistake.
            continue
        try:
            value = unpack(stored)
        except Exception:
            unread[key] = stored
            continue
        if is_secret(key, value) or is_widget_event(value):
            continue
        values[key] = value
    return values, unread
