"""The user's own choice of the column that names the products, sites or machines of a table.

Series are otherwise found by the words in a heading, and a heading that nobody foresaw is missed. These controls let the
user say which column names the series, and which one of them to forecast, so nothing is judged across them.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
import pandas as pd
import streamlit as st

from shoir_forecasting import series_key, shown_name
from shoir_table_view import show_first

MAX_NAMES = 500  # More distinct names than this is an identifier, not a list to choose from.
NONE_CHOSEN = "(none: the table is one series)"


@dataclass(frozen=True)
class ForecastSeries:
    """What the user chose for a forecast: the column, the one value of it to forecast, and columns that only describe rows."""

    column: str | None = None
    value: str | None = None
    ignore: tuple[str, ...] = ()

    def describe(self) -> str:
        return f"{self.column} = {self.value}" if self.column else ""


def series_candidates(df: pd.DataFrame, exclude: Sequence[Any] = ()) -> list[Any]:
    """Columns that could name a series: text, yes/no, whole numbers or a few decimals that come back, with at least two values.

    A heading is returned as it is in the table, whatever its type, so that the choice can be applied to the column.
    """
    found = []
    headings = list(df.columns)
    for column in headings:
        if column in exclude or headings.count(column) != 1:
            continue
        values = df[column]
        if pd.api.types.is_datetime64_any_dtype(values) or pd.api.types.is_timedelta64_dtype(values):
            continue
        numeric = pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values)
        if numeric:
            numbers = values.dropna().astype(float)
            if not len(numbers) or not np.isfinite(numbers).all():
                continue
            if not (numbers % 1 == 0).all() and (numbers.nunique() > 20 or numbers.nunique() * 4 > len(numbers)):
                continue  # Measured. A few decimals that come back ("3.1", "3.2") can be codes.
        try:
            kinds = pd.Series(values.astype(object).unique()).map(series_key).nunique()
        except TypeError:  # Lists or records in the cells, as some connectors send them.
            kinds = values.map(series_key).nunique()
        if kinds < 2 or numeric and kinds > MAX_NAMES:
            continue
        if kinds > MAX_NAMES and kinds * 10 >= len(values) * 9:
            continue  # A remark or a serial number on every row.
        found.append(column)
    return found


def series_names(values: pd.Series) -> list[str]:
    """The names in a column as the user wrote them, one per series: "A" and "a " are one name; the first spelling is shown."""
    shown: dict[str, str] = {}
    for value in values:
        shown.setdefault(series_key(value), shown_name(value))
    return [shown[key] for key in sorted(shown)]


def _fingerprint(options: Sequence[Any]) -> str:
    """Part of a widget key: when the table's headings change, a choice made for the old ones is not carried over."""
    return hashlib.sha1("\x1f".join(map(str, options)).encode("utf-8", "replace")).hexdigest()[:8]


def _content_mark(values: pd.Series) -> str:
    """A mark of what a column holds, row by row, so that a setting made for one table is not applied to another."""
    keys = values.map(series_key).astype(object)
    return hashlib.sha1(pd.util.hash_pandas_object(keys, index=False).to_numpy().tobytes()).hexdigest()


def _drop_unoffered(state_key: str, options: Sequence[Any], empty: Any) -> list[Any]:
    """Remove a remembered choice that is no longer on offer, and return what was removed so that the user is told.

    Without this a choice that disappears (the table changed, or its column became the measure) would quietly turn
    into "no choice", and a table of several machines would be treated as one.
    """
    remembered = st.session_state.get(state_key)
    if remembered is None or remembered == empty:
        return []
    chosen = remembered if isinstance(remembered, list) else [remembered]
    gone = [c for c in chosen if c not in options]
    if gone:
        st.session_state[state_key] = [c for c in chosen if c in options] if isinstance(remembered, list) else empty
    return gone


def choose_forecast_series(df: pd.DataFrame, exclude: Sequence[Any], key: str) -> ForecastSeries:
    """Controls for a forecast: which column names the series, which one to forecast, which columns only describe rows.

    The widgets are kept by screen, not by the table's columns, so that adding a column does not cost the user their choice.
    A choice that can no longer be offered is removed and said so, above the controls where it cannot be missed.
    A column that was set aside is checked again as soon as its values change: it may name products in the new table.
    """
    candidates = series_candidates(df, exclude)
    tag = key
    gone = _drop_unoffered(f"{tag}_column", [NONE_CHOSEN, *candidates], NONE_CHOSEN) + _drop_unoffered(f"{tag}_ignore", candidates, [])
    if gone:
        st.warning(f"Your earlier choice of {', '.join(map(str, gone))} is no longer available for this table, so it was removed. Choose again if you need it.")
    marks = st.session_state.get(f"{tag}_ignore_marks", {})
    set_aside = st.session_state.get(f"{tag}_ignore", [])
    changed = [c for c in set_aside if str(c) in marks and marks[str(c)] != _content_mark(df[c])]
    if changed:
        st.session_state[f"{tag}_ignore"] = [c for c in set_aside if c not in changed]
        st.warning(f"You set aside {', '.join(map(str, changed))}, but the values have changed since, so the setting was removed and the values are checked again. Choose again below if they still only describe the rows.")
    if not candidates:
        return ForecastSeries()
    active = st.session_state.get(f"{tag}_column", NONE_CHOSEN) != NONE_CHOSEN or bool(st.session_state.get(f"{tag}_ignore"))
    with st.expander("Several products, sites or machines in this table?", expanded=active or bool(gone or changed)):
        st.caption(
            "A forecast describes one series. If a column names the products, sites or machines, choose it and the one to forecast: "
            "the others are left out, never added in. Columns that only describe the rows can be set aside below."
        )
        column = st.selectbox("Column that names the series", [NONE_CHOSEN, *candidates], key=f"{tag}_column", format_func=str)
        value = None
        if column != NONE_CHOSEN:
            names = series_names(df[column])
            slot = f"{tag}_value_{_fingerprint([column])}"
            if _drop_unoffered(slot, names, None):
                st.warning(f"The value you chose is no longer in '{column}'. Choose which one to forecast.")
            value = st.selectbox(f"Forecast which {column}", names, index=None, placeholder="Choose one", key=slot)
            from shoir_series_identity import choice_notes, preview  # That module needs this one.

            st.caption(f"Groups in '{column}':")
            show_first(preview(df, [column]), 100, use_container_width=True, hide_index=True)
            for note in choice_notes(df, [column]):
                if "outliers" not in note:
                    st.caption(note)
        others = [c for c in candidates if c != column]
        ignore = st.multiselect("Columns that only describe the rows (not separate series)", others, key=f"{tag}_ignore", format_func=str)
    st.session_state[f"{tag}_ignore_marks"] = {str(c): _content_mark(df[c]) for c in ignore}
    return ForecastSeries(None if column == NONE_CHOSEN else column, value, tuple(ignore))


def choose_series_columns(df: pd.DataFrame, exclude: Sequence[Any], detected: Sequence[Any], key: str) -> list[Any]:
    """Controls for readings: the columns that name the machine, product or unit. The headings' guess is the starting choice.

    Every column the headings name is on offer, even one that is not a usual series column (a flag, or very many names),
    so that the starting choice is never smaller than the guess. The widget is kept by screen, not by the table's columns, so
    that adding a column does not cost the user their choice.

    Until the user changes the picker it follows the headings of each new table. After that the choice is theirs: the columns
    that still exist are kept, and when none is left the headings decide again. Either way the user is told.
    """
    candidates = series_candidates(df, exclude)
    offered = candidates + [c for c in detected if c not in candidates and c not in exclude]
    guess = [c for c in detected if c in offered]
    slot, memory_slot = f"{key}_by", f"{key}_memory"
    current = st.session_state.get(slot)
    # The guess and the value of the last run, and whether the value was the user's own.
    memory = st.session_state.get(memory_slot) or {"guess": [], "shown": [], "own": bool(current)}
    own = memory["own"]
    if current is not None and set(current) != set(memory["shown"]):
        own = set(current) != set(memory["guess"])  # The user has just changed the picker.
    if current is None or not own:
        chosen, own = guess, False
    else:
        chosen = [c for c in current if c in offered]
        gone = [c for c in current if c not in offered]
        rejected_gone = not current and bool(memory["guess"]) and not any(c in offered for c in memory["guess"])
        if rejected_gone or (gone and not chosen):
            chosen, own = guess, False
        if gone or (rejected_gone and guess):
            earlier = f"Your earlier choice of {', '.join(map(str, gone))} is no longer available, so it was removed." if gone else "This table has other columns, so your earlier choice of no column was not kept."
            now = f"Each reading is now compared with the readings of the same {', '.join(map(str, chosen))}." if chosen else "Each reading is now compared with the whole table."
            st.warning(f"{earlier} {now} Choose again if that is not right.")
    if current != chosen:
        st.session_state[slot] = chosen
    picked = list(st.multiselect(
        "Columns that name the machine, product or unit of a reading", offered,
        key=slot, format_func=str,
        help="A reading is compared only with the readings of the same machine, product or unit. Leave it empty if the whole table is one series.",
    ))
    # An empty choice keeps the guess that it turned down, so that a column added to the same table does not undo it.
    turned_down = own and not picked and any(c in offered for c in memory["guess"])
    st.session_state[memory_slot] = {"guess": memory["guess"] if turned_down and not guess else guess, "shown": picked, "own": own}
    if not picked and offered:
        st.caption("Nothing is chosen: the whole table is treated as one series. If a column names the machines, products or units, choose it above.")
    return picked
