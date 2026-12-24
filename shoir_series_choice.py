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

from shoir_forecasting import series_key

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
    """Columns that could name a series: text or whole numbers, with at least two and not too many different values.

    A heading is returned as it is in the table, whatever its type, so that the choice can be applied to the column.
    """
    found = []
    headings = list(df.columns)
    for column in headings:
        if column in exclude or headings.count(column) != 1:
            continue
        values = df[column]
        if pd.api.types.is_bool_dtype(values) or pd.api.types.is_datetime64_any_dtype(values) or pd.api.types.is_timedelta64_dtype(values):
            continue
        if pd.api.types.is_numeric_dtype(values):
            numbers = values.dropna()
            if not len(numbers) or not np.isfinite(numbers).all() or not (numbers % 1 == 0).all():
                continue
        names = values.map(series_key).nunique()
        if 2 <= names <= MAX_NAMES:
            found.append(column)
    return found


def series_names(values: pd.Series) -> list[str]:
    """The names in a column as the user wrote them, one per series: "A" and "a " are one name; the first spelling is shown."""
    shown: dict[str, str] = {}
    for value in values:
        key = series_key(value)
        if key not in shown:
            number = int(value) if isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer() else value
            shown[key] = " ".join(str(number).split()) if pd.notna(value) and str(number).strip() else key
    return [shown[key] for key in sorted(shown)]


def _fingerprint(options: Sequence[Any]) -> str:
    """Part of a widget key: when the table's headings change, a choice made for the old ones is not carried over."""
    return hashlib.sha1("\x1f".join(map(str, options)).encode("utf-8", "replace")).hexdigest()[:8]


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
    """
    candidates = series_candidates(df, exclude)
    tag = key
    gone = _drop_unoffered(f"{tag}_column", [NONE_CHOSEN, *candidates], NONE_CHOSEN) + _drop_unoffered(f"{tag}_ignore", candidates, [])
    if gone:
        st.warning(f"Your earlier choice of {', '.join(map(str, gone))} is no longer available for this table, so it was removed. Choose again if you need it.")
    if not candidates:
        return ForecastSeries()
    active = st.session_state.get(f"{tag}_column", NONE_CHOSEN) != NONE_CHOSEN
    with st.expander("Several products, sites or machines in this table?", expanded=active or bool(gone)):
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
        others = [c for c in candidates if c != column]
        ignore = st.multiselect("Columns that only describe the rows (not separate series)", others, key=f"{tag}_ignore", format_func=str)
    return ForecastSeries(None if column == NONE_CHOSEN else column, value, tuple(ignore))


def choose_series_columns(df: pd.DataFrame, exclude: Sequence[Any], detected: Sequence[Any], key: str) -> list[Any]:
    """Controls for readings: the columns that name the machine, product or unit. The headings' guess is the starting choice.

    Every column the headings name is on offer, even one that is not a usual series column (a flag, or very many names),
    so that the starting choice is never smaller than the guess. A choice that disappears is reported, never turned into one series.
    The widget is kept by screen, not by the table's columns, so that adding a column does not cost the user their choice.
    """
    candidates = series_candidates(df, exclude)
    offered = candidates + [c for c in detected if c not in candidates and c not in exclude]
    gone = _drop_unoffered(f"{key}_by", offered, [])
    if gone:
        st.warning(f"Your earlier choice of {', '.join(map(str, gone))} is no longer available, so it was removed. Choose again; until then each reading is compared with the whole table.")
    if f"{key}_by" not in st.session_state:
        st.session_state[f"{key}_by"] = [c for c in detected if c in offered]  # The headings' guess, until the user changes it.
    return list(st.multiselect(
        "Columns that name the machine, product or unit of a reading", offered,
        key=f"{key}_by", format_func=str,
        help="A reading is compared only with the readings of the same machine, product or unit. Leave it empty if the whole table is one series.",
    ))
