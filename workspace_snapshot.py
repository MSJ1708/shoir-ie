"""Turn a Streamlit session into storable JSON and back, without changing any value.

Two rules matter more than the rest:

* Sign-in state, secrets and approvals never enter a snapshot and are never
  taken from one. Older snapshots contain them, so both directions filter.
* Nothing is quietly altered. A value that cannot be stored exactly is left out
  and reported by name.

Frames keep the "split" JSON layout that earlier releases wrote, so an older
release can still open a newer snapshot after a rollback. That release keeps
only the ``value`` of a type it does not know, so ``value`` holds all that is
needed to read such an item again later.

A customer can write anything into their own stored workspace, and one server
serves everybody. Reading may therefore not use much more memory than the text.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import math
import re
from contextvars import ContextVar
from io import StringIO
from typing import Any, Iterable, MutableMapping

import numpy as np
import pandas as pd

from shoir_lineage import SHARED_TABLE_KEYS

VERSION_KEY = "__snapshot_version__"
# An earlier release saves this again as a plain 2, which tells its snapshots from ours.
SNAPSHOT_VERSION = {"__type__": "snapshot_version", "value": 2}
# Items that could not be opened are stored under this prefix, beside whatever now has their name.
KEPT_PREFIX = "kept:"
# Earlier versions of records that were changed in two places. They are never opened under their old name.
EARLIER_PREFIX = "earlier:"
# Pandas needs a few kilobytes for every column, even an empty one. This is the most that one workspace may have.
MAX_COLUMNS = 20_000

# Set only by sign-in. A saved copy is stale at best and forged at worst.
IDENTITY_KEYS = frozenset({
    "authenticated", "current_user", "user_role", "user_tier", "user_email", "role", "current_role",
    "admin", "is_admin", "is_workspace_admin", "mfa_verified", "auth_mfa_verified", "mfa_challenge_verified",
    "remote_session_token", "subscription_expires_at", "subscription_expired_notice",
    # Set at sign-in from the account's plan (the account has the Research Pack and no base plan) and read when a plan is
    # chosen for renewal. A stored copy would overwrite the value of the plan the account has now.
    "base_plan_missing",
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


# Dictionary entries left out of the value being packed, because their name looks like a credential.
_left_out: ContextVar[list[str] | None] = ContextVar("shoir_snapshot_left_out", default=None)
# Columns that may still be opened or stored in the workspace being read or built.
_columns_left: ContextVar[list[int] | None] = ContextVar("shoir_snapshot_columns_left", default=None)


class Unsupported(TypeError):
    """The value has no exact JSON form."""


def _count_columns(number: int) -> None:
    left = _columns_left.get()
    if left is not None:
        if number + 1 > left[0]:
            raise Unsupported(f"more than {MAX_COLUMNS:,} columns in one workspace")
        left[0] -= number + 1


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


def _is_empty(value: Any) -> bool:
    try:
        return len(value) == 0
    except TypeError:
        return False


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
            # Streamlit forgets the kind of a widget that the user cleared. That must not hide the buttons beside it.
            kind = str(getattr(details, "value_type", None) or "")
            owner = type(getattr(getattr(details, "deserializer", None), "__self__", None)).__name__
            if "trigger" in kind or kind in {"file_uploader_state_value", "chat_input_value"} or (not kind and owner == "FileUploaderSerde"):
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
        if value.dtype.kind == "U" and not _fits_text(value.dtype, value.ravel().tolist()):
            raise Unsupported("array of short texts in wide cells")
        if value.dtype.kind in "biufU":
            return {"__type__": "ndarray", "value": [pack(item) for item in value.ravel().tolist()],
                    "dtype": str(value.dtype), "shape": list(value.shape)}
        raise Unsupported(f"array of {value.dtype}")
    if isinstance(value, (bytes, bytearray)):
        return {"__type__": "bytes", "value": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, dict):
        kept = {key: item for key, item in value.items() if not is_secret(key, item)}
        omitted = _left_out.get()
        if omitted is not None:
            omitted += [str(key) for key, item in value.items() if key not in kept and not _is_empty(item)]
        if all(isinstance(key, str) for key in kept):
            return {"__type__": "dict", "value": {key: pack(item) for key, item in kept.items()}}
        return {"__type__": "mapping", "value": [[pack(key), pack(item)] for key, item in kept.items()]}
    for kind, name in ((list, "list"), (tuple, "tuple"), (set, "set"), (frozenset, "set")):
        if isinstance(value, kind):
            return {"__type__": name, "value": [pack(item) for item in value]}
    raise Unsupported(type(value).__name__)


def _fits_text(dtype: np.dtype, items: list[str]) -> bool:
    """NumPy reserves the full width for every cell, so one long text among many short ones needs far more memory.

    A type with no width ("U") takes the width of the longest text, which is what is charged here.
    """
    longest = max((len(str(item)) for item in items), default=0)
    width = max(dtype.itemsize, 4 * longest)
    return width * len(items) <= 64 * len(items) + 16 * sum(len(str(item)) for item in items)


def _data_type(text: str) -> str:
    """Refuse a stored type name that reserves memory by itself, such as text of a fixed width."""
    try:
        parsed = np.dtype(text)
    except TypeError:
        return text  # One of pandas' own types.
    # "str" is pandas' own text type. Any other numpy text or bytes type, with or without a width, reserves
    # the width of the longest cell for every cell.
    if parsed.kind in "SUV" and text != "str":
        raise ValueError(f"The stored type {text[:40]!r} is not supported.")
    return text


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
        _count_columns(1)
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
        items = [unpack(item) for item in payload]
        kind = np.dtype(value["dtype"])
        if kind.kind not in "biufU" or kind.kind == "U" and not _fits_text(kind, items):
            raise ValueError("The stored array type is not supported.")
        return np.array(items, dtype=kind).reshape(value["shape"])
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
    _count_columns(frame.shape[1])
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
    cells, dtype = [unpack(item) for item in values], _data_type(dtype)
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
        index = pd.RangeIndex(*details["range"], name=names[0])
        if len(index) != len(labels):
            raise Unsupported("a stored range index is not as long as the rows it labels")
        return index
    if details.get("multi"):
        _count_columns(len(names))  # Each level is held as an index of its own.
        # from_tuples pads short labels to the widest one, so a few short labels beside one wide one become a large index.
        if any(not isinstance(label, list) or len(label) != len(names) for label in labels):
            raise Unsupported("a stored index has labels with a different number of parts than its names")
        return pd.MultiIndex.from_tuples([tuple(unpack(part) for part in label) for label in labels], names=names)
    if details["dtype"] == "category":
        return pd.CategoricalIndex([unpack(label) for label in labels], name=names[0])
    return pd.Index(_column(labels, details["dtype"]), name=names[0])


def _unpack_frame(value: dict[str, Any]) -> pd.DataFrame:
    body = json.loads(value["value"])
    dtypes, categories = value["dtypes"], value.get("categories", {})
    _count_columns(max(len(dtypes), len(body["columns"])))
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
    body = json.loads(value["value"])
    columns, data = body["columns"], body["data"]
    # pandas writes every row as wide as the columns. A shorter row is padded when read, so a few bytes of empty
    # rows beside one wide row would become rows x columns cells in memory. Nothing from this release does that.
    if not isinstance(data, list) or any(not isinstance(row, list) or len(row) != len(columns) for row in data):
        raise Unsupported("a stored table has rows of a different width than its columns")
    # With no rows at all, the index alone would still be padded to index x columns cells.
    index = body.get("index") or []
    if columns and len(index) != len(data):
        raise Unsupported("a stored table has a different number of rows than index entries")
    # A nested index entry makes pandas repeat one stored row for every entry of the nested list.
    if any(isinstance(entry, (list, dict)) for entry in index):
        raise Unsupported("a stored table has a nested row index")
    _count_columns(len(columns))
    del body, columns, data
    frame = pd.read_json(StringIO(value["value"]), orient="split")
    saved = value.get("dtypes")
    if isinstance(saved, list) and len(saved) == len(frame.columns):
        for column, dtype in zip(frame.columns, saved):
            try:
                frame[column] = frame[column].astype(_data_type(dtype))
            except (TypeError, ValueError, OverflowError):
                import warnings

                warnings.warn(
                    f"Could not restore saved dtype {dtype!r} for workspace column {str(column)!r}; "
                    "the parsed dtype was retained.",
                    RuntimeWarning, stacklevel=2,
                )
    return frame


# --- whole session -----------------------------------------------------------

def _to_json(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:  # Half of a character pair, from a badly decoded file. JSON can hold it as an escape.
        return json.dumps(value, separators=(",", ":"), allow_nan=False)


# The app keeps the table that was imported last under five names (shoir_lineage.SHARED_TABLE_KEYS), and each name is stored on
# its own. When the workspace is over its limit, a copy goes before anything that is held only once, so that a customer's other
# table is not the one that is left out. Below this size a copy saves too little to be worth losing its name.
COPY_MIN_BYTES = 50_000
# A name that holds one sheet of another value, which the page of that value makes again at its next draw. It goes first
# only while the other value holds that sheet: the Industrial Workbook page keeps its sheets in one name and the sheet it shows in
# another, but an import writes its table under the second name and leaves the first as it was. So the test is the text itself:
# the sheet is a copy only when its stored text is inside the stored text of the workbook.
COPY_OF = {"industrial_workbook_current_df": "industrial_workbook"}


def _copies(parts: dict[str, str], sizes: dict[str, int]) -> set[str]:
    """Names whose value the workspace holds anyway: the same large text under another name, or a sheet that a kept value holds.

    Of the names that hold one text, the one that stays is the first in ``SHARED_TABLE_KEYS`` and then the first in the session. The
    readers of the shared dataset look at ``SHARED_TABLE_KEYS[0]`` only, and the session's own order depends on which page ran first.
    """
    rank = {name: place for place, name in enumerate(SHARED_TABLE_KEYS)}
    seen: set[str] = set()
    copies: set[str] = set()
    for key in sorted(parts, key=lambda name: rank.get(name, len(rank))):  # a stable sort: the session's order within the rest
        if sizes[key] < COPY_MIN_BYTES:
            continue
        digest = hashlib.sha256(parts[key].encode("utf-8")).hexdigest()
        if digest in seen:
            copies.add(key)
        seen.add(digest)
    copies.update(copy for copy, source in COPY_OF.items() if copy in parts and source in parts and parts[copy] in parts[source])
    return copies


def _holders(name: str, texts: dict[str, str]) -> set[str]:
    """Names, other than ``name``, whose stored text holds what ``name`` holds: the same text, or the workbook that holds a sheet."""
    text, source = texts[name], COPY_OF.get(name)
    return {other for other, held in texts.items() if other != name and (held == text or (other == source and text in held))}


def build_snapshot(
    session_state: MutableMapping[str, Any], excluded, max_bytes: int, ready: dict[str, Any] | None = None,
) -> tuple[str, list[str], list[str], list[str]]:
    """Return ``(json_text, too_large, unsupported, secret)``. ``ready`` holds items that are already in stored form.

    When the workspace is over ``max_bytes``, earlier versions of records, then copies of what is kept under another name, and
    then the largest items are left out until the rest fits, so one big table cannot stop everything else saving.
    """
    pressed = pressed_widget_keys(session_state)
    columns_left = [MAX_COLUMNS]
    parts: dict[str, str] = {}
    unsupported: list[str] = []
    secret: list[str] = []
    for key, value in list(session_state.items()):
        key = str(key)
        if excluded(key) or key in pressed or is_widget_event(value):
            continue
        if is_secret(key, value):
            if not _is_empty(value):
                secret.append(key)
            continue
        omitted: list[str] = []
        token, counter = _left_out.set(omitted), _columns_left.set(columns_left)
        try:
            parts[key] = _to_json(pack(value))
            secret += [f"{key} › {name}" for name in omitted]
        except (Unsupported, TypeError, ValueError, OverflowError, RecursionError):
            unsupported.append(key)
        finally:
            _left_out.reset(token)
            _columns_left.reset(counter)
    for key, stored in (ready or {}).items():
        parts[key] = _to_json(stored)

    sizes = {key: len(json.dumps(key)) + len(text.encode("utf-8")) + 2 for key, text in parts.items()}
    total = sum(sizes.values()) + 64
    too_large: list[str] = []
    dropped: dict[str, str] = {}
    copies = _copies(parts, sizes) if total > max_bytes else set()
    # Earlier versions go first, then a name that holds nothing that another name does not, then the largest item.
    for key in sorted(sizes, key=lambda name: (name.startswith(EARLIER_PREFIX), name in copies, sizes[name]), reverse=True):
        if total <= max_bytes:
            break
        total -= sizes[key]
        too_large.append(key)
        dropped[key] = parts.pop(key)
    # An earlier version or a copy is left out first, but only if that helped: put back what fits after the large item went.
    # A copy goes first because another name holds its table. When that name has gone too, the copy is the only place the table
    # is saved, so it comes back before the copies whose table is still saved, and before the earlier versions; the rest come
    # back smallest first. Which copy is the only one changes as items come back, so the order is worked out again each time.
    texts = {**parts, **dropped}
    # An earlier version of a record is never the only place a table is saved: two of them with the same text must not take the room of a sheet that is.
    holders = {name: _holders(name, texts) for name in copies if name in dropped and not name.startswith(EARLIER_PREFIX)}
    waiting = [name for name in too_large if name.startswith(EARLIER_PREFIX) or name in copies]
    while waiting:
        waiting.sort(key=lambda name: (name not in holders or not holders[name].isdisjoint(parts), sizes[name]))
        key = next((name for name in waiting if total + sizes[name] <= max_bytes), None)
        if key is None:
            break
        total += sizes[key]
        waiting.remove(key)
        too_large.remove(key)
        parts[key] = dropped.pop(key)
    body = [f"{_to_json(key)}:{text}" for key, text in {VERSION_KEY: _to_json(SNAPSHOT_VERSION), **parts}.items()]
    return "{" + ",".join(body) + "}", sorted(too_large), sorted(unsupported), sorted(set(secret))


def keep_aside(items: dict[str, Any], prefix: str = KEPT_PREFIX) -> dict[str, Any]:
    """Give stored items their own names, so that values with the old names do not replace them."""
    kept = {}
    for key, stored in items.items():
        text = _to_json(stored)
        kept[f"{prefix}{key}#{hashlib.sha256(text.encode('utf-8')).hexdigest()[:8]}"] = {"__type__": "kept", "value": text}
    return kept


def reopen_kept(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(payload, kept)``. A kept item goes back under its own name unless something else has that name now."""
    kept = {key: stored for key, stored in payload.items() if str(key).startswith((KEPT_PREFIX, EARLIER_PREFIX))}
    payload = {key: stored for key, stored in payload.items() if key not in kept}
    for key, stored in list(kept.items()):
        name = key.removeprefix(KEPT_PREFIX).rpartition("#")[0]
        if key.startswith(KEPT_PREFIX) and name and name not in payload:
            try:
                payload[name] = json.loads(stored["value"] if isinstance(stored, dict) else stored)
                del kept[key]
            except (KeyError, TypeError, ValueError):
                pass
    return payload, kept


def earlier_names(kept: dict[str, Any], prefix: str) -> dict[str, str]:
    """Return ``{key: table}`` for the earlier versions of records among the kept items. Nothing is opened."""
    return {
        key: key.removeprefix(EARLIER_PREFIX + prefix).rpartition("#")[0]
        for key in map(str, kept) if key.startswith(EARLIER_PREFIX + prefix)
    }


def earlier_item(kept: dict[str, Any], key: str) -> Any:
    """Return the stored table of one earlier version. Raises if it is not there or cannot be read."""
    stored = kept[key]
    return json.loads(stored["value"] if isinstance(stored, dict) else stored)


def earlier_records(kept: dict[str, Any], prefix: str) -> dict[str, tuple[str, Any]]:
    """Return ``{key: (table, stored table)}`` for the earlier versions of records among the kept items."""
    found = {}
    for key, stored in kept.items():
        if str(key).startswith(EARLIER_PREFIX + prefix):
            table = key.removeprefix(EARLIER_PREFIX + prefix).rpartition("#")[0]
            found[key] = (table, json.loads(stored["value"] if isinstance(stored, dict) else stored))
    return found


def read_snapshot(payload: dict[str, Any], excluded) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(values, unread)``; ``unread`` keeps the stored form of items that failed to open."""
    counter = _columns_left.set([MAX_COLUMNS])
    try:
        return _read_items(payload, excluded)
    finally:
        _columns_left.reset(counter)


def _read_items(payload: dict[str, Any], excluded) -> tuple[dict[str, Any], dict[str, Any]]:
    current = payload.get(VERSION_KEY) == SNAPSHOT_VERSION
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
            if not is_secret(key, stored):
                unread[key] = stored
            continue
        if is_secret(key, value) or is_widget_event(value):
            continue
        values[key] = value
    return values, unread
