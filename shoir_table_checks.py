"""Checks that work on any table a user can load, including tables with nested values."""
from __future__ import annotations

import pandas as pd


def duplicated_rows(frame: pd.DataFrame) -> pd.Series:
    """Mark rows that repeat an earlier row.

    ``DataFrame.duplicated`` raises ``TypeError`` when a cell holds a list or a
    dict, as in records loaded from JSON. Those columns are compared as text.
    """
    try:
        return frame.duplicated()
    except TypeError:
        comparable = frame.copy(deep=False)
        for position, dtype in enumerate(frame.dtypes):
            if dtype == object:
                comparable.isetitem(position, frame.iloc[:, position].map(repr))
        return comparable.duplicated()


def different_values(values: pd.Series, dropna: bool = True) -> int:
    """How many different values a column holds, also when its cells hold lists or records (compared as text)."""
    try:
        return int(values.nunique(dropna=dropna))
    except TypeError:
        return int(values.map(repr, na_action="ignore").nunique(dropna=dropna))
