"""Tables on screen: the first rows of a long table, and tables that are safe to download and copy.

Streamlit lets a person download a table from the toolbar over it and copy its cells. Both take what the table holds, and a
spreadsheet runs a text cell that starts with "=", "+", "-" or "@". Text that came from data (an imported file, a name that
someone registered with) must not reach a person's spreadsheet as a formula, so every table the app shows is made safe first.
``install_safe_tables`` does that once for ``st.dataframe``, ``st.table`` and Streamlit's own charts, so a screen cannot
forget it. A table that a person edits (``st.data_editor``) is not changed: what they type is theirs, and an apostrophe would
become part of it.
"""
from __future__ import annotations

import functools
from typing import Any

import pandas as pd
import streamlit as st

from shoir_safe_export import inert_table

# The methods of Streamlit that show a table, or a chart with a table view. A chart names its columns in ``x`` and ``y``, so
# its headings stay as they are; the cells and the row labels, which a chart shows on its axis, are made safe.
_GUARDED = {"dataframe": True, "table": True, "line_chart": False, "bar_chart": False, "area_chart": False, "scatter_chart": False}
_MARK = "_shoir_inert_tables"


def inert_data(data: Any, *, column_labels: bool = True) -> Any:
    """``data`` as Streamlit shows it, with the text that a spreadsheet would run made inert.

    What needs no change comes back as it is. A styled table that holds such text is shown without its style, because a
    style belongs to the table that it was made from.
    """
    if data is None:
        return data
    if type(data).__name__ == "Styler" and isinstance(getattr(data, "data", None), pd.DataFrame):
        safe = inert_table(data.data, column_labels=column_labels)
        return data if safe is data.data else safe
    if isinstance(data, pd.DataFrame):
        return inert_table(data, column_labels=column_labels)
    try:
        from streamlit import dataframe_util

        frame = dataframe_util.convert_anything_to_pandas_df(data)
    except Exception:  # Something that Streamlit cannot turn into a table either: it shows or refuses it as before.
        return data
    safe = inert_table(frame, column_labels=column_labels)
    return data if safe is frame else safe


def install_safe_tables() -> None:
    """Make the tables that ``st.dataframe``, ``st.write`` and Streamlit's own charts show safe to download and copy.

    It is the method of the delta generator that changes, so ``st.dataframe(...)``, ``column.dataframe(...)`` and
    ``st.write(frame)`` are all covered, and so is a table that a later change adds. It holds no state: one process serves
    every customer. Calling it again changes nothing.
    """
    from streamlit.delta_generator import DeltaGenerator

    for name, column_labels in _GUARDED.items():
        method = getattr(DeltaGenerator, name)
        if not getattr(method, _MARK, False):
            method = _guard(method, column_labels)
            setattr(DeltaGenerator, name, method)
        # ``st.dataframe`` is Streamlit's own bound method, made when Streamlit loads, so it has to be checked on its own
        # every time: something may have put the original back (the tests do, after each test). A function that a test
        # put in place is not Streamlit's bound method, and is left alone.
        shown = getattr(st, name, None)
        if getattr(shown, "__self__", None) is st._main and getattr(shown, "__func__", None) is not method:
            setattr(st, name, getattr(st._main, name))


def guarded_methods() -> list[str]:
    """The Streamlit methods that make their tables safe now. All of ``_GUARDED`` once ``install_safe_tables`` has run."""
    from streamlit.delta_generator import DeltaGenerator

    return [name for name in _GUARDED if getattr(getattr(DeltaGenerator, name, None), _MARK, False)]


def _guard(original: Any, column_labels: bool) -> Any:
    @functools.wraps(original)
    def guarded(self: Any, data: Any = None, *args: Any, **options: Any) -> Any:
        return original(self, inert_data(data, column_labels=column_labels), *args, **options)

    setattr(guarded, _MARK, True)
    return guarded


def show_first(frame: pd.DataFrame, limit: int, **options: Any) -> None:
    """``st.dataframe`` for at most ``limit`` rows, with a line below it when the table has more."""
    st.dataframe(frame.head(limit), **options)
    if len(frame) > limit:
        st.caption(f"Showing the first {limit:,} of {len(frame):,} rows.")
