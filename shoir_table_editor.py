"""An editable table whose result is kept as the table to show next time.

Streamlit identifies a table by its contents. A screen that stores what the user typed and shows the stored table on the
next run therefore gets a new, untouched table every time, and the change typed next is lost. ``keeping_editor`` goes on
showing the table that typing started from, with all changes, until something else puts another table in its place.

Use it where the result is stored as the next input. Where the result is stored only on a button, use ``st.data_editor``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd
import streamlit as st


def same_values(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    """Whether two tables show the same values. Row labels and number types may differ: tables are also stored as records."""
    if a is b:
        return True
    if a.shape != b.shape or list(map(str, a.columns)) != list(map(str, b.columns)):
        return False
    a, b = (t.reset_index(drop=True).set_axis(range(t.shape[1]), axis=1) for t in (a, b))
    if a.equals(b):
        return True
    try:
        return bool(((a.isna() & b.isna()) | (a.astype(object) == b.astype(object)).fillna(False)).to_numpy().all())
    except (TypeError, ValueError):
        return False


def _memo(key: str) -> dict[str, Any]:
    memo = st.session_state.get(f"_{key}_typing")
    return memo if isinstance(memo, dict) else {}


def has_typed_changes(key: str) -> bool:
    """Whether the table with this key holds changes that the user typed."""
    typed = st.session_state.get(_memo(key).get("widget", key))
    return isinstance(typed, Mapping) and any(typed.get(part) for part in ("edited_rows", "added_rows", "deleted_rows"))


def keeping_editor(table: pd.DataFrame, *, key: str, **options: Any) -> pd.DataFrame:
    """Show ``table`` for editing and return it with the user's changes. Store the result as the next ``table``."""
    memo = _memo(key)
    if memo and memo["widget"] in st.session_state and same_values(table, memo["shown"]):
        base, widget, number = memo["base"], memo["widget"], memo["number"]
    else:
        # Another table: a new name, or changes typed into the old one would be applied to a table with equal contents.
        number = memo["number"] + 1 if memo else 0
        base, widget = table.copy(deep=True), f"{key}__{number}" if number else key
    shown = st.data_editor(base, key=widget, **options)
    st.session_state[f"_{key}_typing"] = {"base": base, "shown": shown.copy(deep=True), "widget": widget, "number": number}
    return shown
