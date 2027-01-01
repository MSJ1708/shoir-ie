"""Tables on screen: the first rows of a long table, and tables that are safe to download and copy.

Streamlit lets a person download a table from the toolbar over it and copy its cells. Both take what the table holds, and a
spreadsheet runs a text cell that starts with "=", "+", "-" or "@". Text that came from data (an imported file, a name that
someone registered with) must not reach a person's spreadsheet as a formula, so every table the app shows is made safe first.
``install_safe_tables`` does that once for ``st.dataframe``, ``st.table``, ``st.data_editor`` and Streamlit's own charts, so
a screen cannot forget it. A table that a person edits is shown with the same safe text, and the app gets back the original of
every cell that the person did not change, also of a marked cell that they copied somewhere else in the table. What they type
is theirs and is kept, except that in a table in which the app marked text, an edited text loses the apostrophes that the app
would add. A marked text pasted from another table is not known to this one, so there it keeps them.
"""
from __future__ import annotations

import functools
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any

import pandas as pd
import streamlit as st

from shoir_safe_export import _holds_text, _inert, _needs_care, _unmark, inert_table

# The methods of Streamlit that show a table, or a chart with a table view. A chart names its columns in ``x`` and ``y``, so
# its headings stay as they are; the cells and the row labels, which a chart shows on its axis, are made safe.
_EDITOR = "data_editor"
_GUARDED = {"dataframe": True, "table": True, _EDITOR: True,
            "line_chart": False, "bar_chart": False, "area_chart": False, "scatter_chart": False}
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
    """Make the tables that ``st.dataframe``, ``st.write``, ``st.data_editor`` and Streamlit's own charts show safe to
    download and copy.

    It is the method of the delta generator that changes, so ``st.dataframe(...)``, ``column.dataframe(...)`` and
    ``st.write(frame)`` are all covered, and so is a table that a later change adds. It holds no state: one process serves
    every customer. Calling it again changes nothing.
    """
    from streamlit.delta_generator import DeltaGenerator

    for name, column_labels in _GUARDED.items():
        method = getattr(DeltaGenerator, name)
        if not getattr(method, _MARK, False):
            method = _guard_editor(method) if name == _EDITOR else _guard(method, column_labels)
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


def _series(values: list[Any], index: pd.Index, dtype: Any) -> pd.Series:
    try:
        return pd.Series(values, index=index, dtype=dtype)
    except (TypeError, ValueError):
        return pd.Series(values, index=index, dtype=object)


def _original(label: Any, value: Any, before: Mapping[tuple[Any, str], deque], column: Mapping[str, str], back: Mapping[str, str]) -> Any:
    """What the app gets for one cell of a text column. ``before`` is what the cells of the column held, by row label and
    shown text, in row order. ``column`` is the same by shown text alone, for a row whose label the person changed. ``back``
    is every text that the app marked anywhere in the table."""
    if not isinstance(value, str):
        return value
    if before.get((label, value)):  # Unchanged. Rows that share a label take their texts in order.
        return before[label, value].popleft()
    if value in back:  # A marked text that the person copied, pasted or dragged to another place.
        return back[value]
    if value in column:  # Unchanged, in a row whose label the person changed.
        return column[value]
    return _unmark(value)  # The person changed the text: it stays theirs, and only the marks that the app adds go.


def _mark_for_editing(frame: pd.DataFrame) -> tuple[pd.DataFrame, Callable[[pd.DataFrame], pd.DataFrame], dict[Any, Any]]:
    """``(shown, restore, renamed_columns)`` for a table that a person edits. ``shown`` is ``frame`` when nothing runs.

    A column keeps its type, so that a choice column stays one and a number column stays editable.
    """
    shown = frame
    texts: dict[int, list[Any]] = {}  # Column position: what each of its cells shows.
    back: dict[str, str] = {}  # Every marked text: what was shown, and what it was.
    choices: dict[int, dict[str, str]] = {}
    index_back: dict[str, str] = {}
    labels = frame.index
    if not isinstance(frame.index, pd.MultiIndex) and _holds_text(frame.index.dtype) and _needs_care(frame.index):
        made_labels = [_inert(label) for label in frame.index]
        if len(set(made_labels)) == len(set(frame.index)):
            index_back = {new: old for old, new in zip(frame.index, made_labels) if new != old}
            labels = pd.Index(made_labels, name=frame.index.name)
    for position, dtype in enumerate(frame.dtypes):
        column = frame.iloc[:, position]
        if isinstance(dtype, pd.CategoricalDtype):
            marked = {category: _inert(category) for category in dtype.categories}
            if all(new == old for old, new in marked.items()) or len(set(marked.values())) != len(marked):
                continue
            made = column.cat.rename_categories(marked)
            choices[position] = {new: old for old, new in marked.items()}
            back.update({new: old for old, new in marked.items() if isinstance(old, str) and new != old})
        elif _holds_text(dtype):
            values = [_inert(value) for value in column] if _needs_care(column) else None
            texts[position] = list(column) if values is None else values
            if values is None:
                continue
            made = _series(values, frame.index, dtype)
            back.update({new: old for old, new in zip(column, values) if isinstance(old, str) and new != old})
        else:
            continue
        if shown is frame:
            shown = frame.copy(deep=False)
        shown.isetitem(position, made)

    columns = [_inert(label) for label in frame.columns]
    renamed = {old: new for old, new in zip(frame.columns, columns) if isinstance(old, str) and new != old}
    if renamed and len(set(columns)) != len(columns):
        renamed = {}
    if shown is frame and (renamed or index_back):
        shown = frame.copy(deep=False)
    if renamed:
        shown.columns = columns
    if index_back:
        shown.index = labels
    back.update(index_back)  # A row label or a heading copied into a cell.
    back.update({new: old for old, new in renamed.items()})

    def restore(result: pd.DataFrame) -> pd.DataFrame:
        out = result.copy()
        for position, was_shown in texts.items():
            before: dict[tuple[Any, str], deque] = {}
            by_text: dict[str, str] = {}
            for label, new, old in zip(labels, was_shown, frame.iloc[:, position]):
                if isinstance(new, str):
                    before.setdefault((label, new), deque()).append(old)
                    by_text[new] = old
            column = out.iloc[:, position]
            values = [_original(label, value, before, by_text, back) for label, value in zip(out.index, column)]
            if any(isinstance(old, str) and new != old for new, old in zip(values, column)):
                out.isetitem(position, _series(values, out.index, frame.dtypes.iloc[position]))
        for position, category_back in choices.items():
            column = out.iloc[:, position]
            if isinstance(column.dtype, pd.CategoricalDtype):
                out.isetitem(position, column.cat.rename_categories(lambda category, was=category_back: was.get(category, category)))
            else:
                out.isetitem(position, column.map(lambda value, was=category_back: was.get(value, value)))
        if renamed and len(out.columns) == len(frame.columns):
            out.columns = frame.columns
        if index_back:
            out.index = pd.Index([index_back.get(label, label) for label in out.index], name=out.index.name)
        return out

    return shown, restore, renamed


def _renamed_options(options: dict[str, Any], renamed: Mapping[Any, Any]) -> dict[str, Any]:
    """The options of an editor that name columns, with the marked names."""
    if not renamed:
        return options
    options = dict(options)
    if isinstance(options.get("column_config"), Mapping):
        options["column_config"] = {renamed.get(key, key): value for key, value in options["column_config"].items()}
    for name in ("column_order", "disabled"):
        if isinstance(options.get(name), (list, tuple, set)):
            options[name] = [renamed.get(key, key) for key in options[name]]
    return options


def _guard_editor(original: Any) -> Any:
    @functools.wraps(original)
    def guarded(self: Any, data: Any = None, *args: Any, **options: Any) -> Any:
        frame, data_format = data, None
        if data is not None and not isinstance(data, pd.DataFrame):
            try:
                from streamlit import dataframe_util

                if type(data).__name__ == "Styler":
                    frame = data.data
                else:
                    frame = dataframe_util.convert_anything_to_pandas_df(data)
                    data_format = dataframe_util.determine_data_format(data)
            except Exception:  # Something that Streamlit cannot turn into a table either: it refuses it as before.
                return original(self, data, *args, **options)
        if not isinstance(frame, pd.DataFrame):
            return original(self, data, *args, **options)
        shown, restore, renamed = _mark_for_editing(frame)
        if shown is frame:
            return original(self, data, *args, **options)
        result = restore(original(self, shown, *args, **_renamed_options(options, renamed)))
        if data_format is None:
            return result
        return dataframe_util.convert_pandas_df_to_data_format(result, data_format)

    setattr(guarded, _MARK, True)
    return guarded


def show_first(frame: pd.DataFrame, limit: int, **options: Any) -> None:
    """``st.dataframe`` for at most ``limit`` rows, with a line below it when the table has more."""
    st.dataframe(frame.head(limit), **options)
    if len(frame) > limit:
        st.caption(f"Showing the first {limit:,} of {len(frame):,} rows.")
