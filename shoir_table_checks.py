"""Checks that work on any table a user can load, including tables with nested values."""
from __future__ import annotations

import numpy as np
import pandas as pd


def duplicated_rows(frame: pd.DataFrame) -> pd.Series:
    """Mark rows that repeat an earlier row.

    ``DataFrame.duplicated`` raises ``TypeError`` when a cell holds a list or a
    dict, as in records loaded from JSON. Those columns are compared as text.
    """
    # Looked at first, because pandas can take minutes to find out for itself.
    listed = [position for position, dtype in enumerate(frame.dtypes)
              if dtype == object and any(kind.__hash__ is None or issubclass(kind, tuple) for kind in set(map(type, frame.iloc[:, position])))]
    comparable = _as_text(frame, listed) if listed else frame
    try:
        return comparable.duplicated()
    except TypeError:  # Another kind of value that holds a list.
        return _as_text(frame, [position for position, dtype in enumerate(frame.dtypes) if dtype == object]).duplicated()


def _as_text(frame: pd.DataFrame, positions: list[int]) -> pd.DataFrame:
    comparable = frame.copy(deep=False)
    for position in positions:
        comparable.isetitem(position, frame.iloc[:, position].map(repr))
    return comparable


def different_values(values: pd.Series, dropna: bool = True) -> int:
    """How many different values a column holds, also when its cells hold lists or records (compared as text)."""
    try:
        return int(values.nunique(dropna=dropna))
    except TypeError:
        return int(values.map(repr, na_action="ignore").nunique(dropna=dropna))


def table_quality(frame: pd.DataFrame) -> dict[str, float | int]:
    """How complete a table is. Every readiness figure in the app comes from here, so two screens cannot disagree.

    ``score`` is the share of cells that are filled times the share of rows that do not repeat an earlier one, as a
    percentage. It says nothing about whether the values are right.
    """
    rows, columns = frame.shape
    missing = int(frame.isna().to_numpy().sum())
    repeated = int(duplicated_rows(frame).sum()) if rows and columns else 0
    filled = 1 - missing / (rows * columns) if rows and columns else 0.0
    return {
        "rows": rows, "columns": columns, "missing_cells": missing, "duplicate_rows": repeated,
        "duplicate_columns": int(frame.columns.duplicated().sum()),
        "missing_pct": (1 - filled) * 100, "duplicate_pct": repeated / rows * 100 if rows else 0.0,
        "score": 100 * filled * (1 - repeated / rows) if rows else 0.0,
    }


def refuse_large_pivot(frame: pd.DataFrame, fields: list[str], values: int) -> None:
    """A pivot has a cell for each combination of the values in its fields. A small table can ask for more than the memory holds."""
    cells = max(1, values)
    for name in dict.fromkeys(fields):
        if list(frame.columns).count(name) > 1:
            raise ValueError(f"Two columns are named {name}. Rename one of them first.")
        cells *= max(1, different_values(frame[name], dropna=False))
    if cells > 2_000_000:
        raise ValueError(f"This pivot would have {cells:,} cells. Choose fields with fewer different values, or filter the table first.")


def key_columns(*frames: pd.DataFrame) -> list[str]:
    """The columns that name each row of every table: filled everywhere and never the same twice."""
    shared = [name for name in frames[0].columns if all(list(frame.columns).count(name) == 1 for frame in frames)]
    shared = [name for name in shared if not any(isinstance(value, _MANY) for frame in frames for value in frame[name])]

    def names_each_row(column: pd.Series) -> bool:
        values = [_plain_value(value) for value in column]
        return bool(values) and None not in values and len(set(values)) == len(values)

    return [name for name in shared if all(names_each_row(frame[name]) for frame in frames)]


_MANY = (list, dict, set, tuple, np.ndarray)


def _plain_value(value: object) -> object:
    """The same value written in two ways, such as 5 and 5.0 or 0.3 and 0.1+0.2, becomes one. A number and a text stay apart."""
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, _MANY):
        return repr(value)
    if isinstance(value, str):
        return value if value.strip() else None
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, bool):
        return repr(value)
    if isinstance(value, float):
        return int(value) if value.is_integer() else float(f"{value:.15g}")
    return value


def compare_by_key(before: pd.DataFrame, after: pd.DataFrame, key: str) -> dict[str, object]:
    """What changed between two reads of the same records: keys that are new, keys that are gone, and changed values.

    Columns that only one read has are named and not compared.
    """
    if key not in key_columns(before, after):
        raise ValueError(f"{key} does not name each row: it has blanks or repeats.")
    old, new = ({_plain_value(value): place for place, value in enumerate(frame[key])} for frame in (before, after))
    both = [value for value in new if value in old]
    left, right = before.iloc[[old[value] for value in both]], after.iloc[[new[value] for value in both]]
    changes, changed = [], set()
    shared = [name for name in after.columns if name != key and list(before.columns).count(name) == list(after.columns).count(name) == 1]
    for name in shared:
        for value, was, now in zip(both, left[name], right[name]):
            if _plain_value(was) != _plain_value(now):
                changed.add(value)
                changes.append({"Record": value, "Column": str(name), "Before": "" if _plain_value(was) is None else str(was), "Now": "" if _plain_value(now) is None else str(now)})
    return {
        "new": [value for value in new if value not in old], "gone": [value for value in old if value not in new],
        "changed": len(changed), "same": len(both) - len(changed),
        "changes": pd.DataFrame(changes, columns=["Record", "Column", "Before", "Now"]),
        "columns_not_compared": sorted({*map(str, before.columns), *map(str, after.columns)} - {str(key), *map(str, shared)}),
    }
