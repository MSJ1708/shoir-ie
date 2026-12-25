"""Checks that work on any table a user can load, including tables with nested values."""
from __future__ import annotations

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
