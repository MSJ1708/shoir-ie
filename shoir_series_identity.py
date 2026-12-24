"""Which rows of a table belong to one machine, product or unit: the user's decision, what is still unsure, and a preview.

A table is split by the columns the user chose. Without a choice, by the columns whose headings name a machine, product or
unit. No list of headings can be complete, so every other column that could hold names is then tested on the readings: when
its values hold them apart (another level, or another spread), the readings are not one series, and nobody has said what the
column is. Such readings are reported as unsure, and are not judged until the user decides.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
import pandas as pd

from shoir_enterprise_ops import detected_series_columns, is_series_column, series_label
from shoir_forecasting import series_key
from shoir_series_choice import series_candidates, series_names

MIN_READINGS = 8  # Fewer readings than this are not checked for outliers, so there is nothing to be unsure about.
TEXT_EFFECT = 0.5  # Share of the differences between readings (in ranks) that the names explain.
CODE_EFFECT = 0.7  # Whole numbers may be counts that go with the reading, so they need an almost complete separation.
MAX_CODES = 50
SAMPLE_ROWS = 5_000  # Rows looked at in a large table.
MAX_CANDIDATES = 20
MAX_GROUPS = 20  # Series of the present split that are looked into for a further split.
_CALENDAR = frozenset(
    "january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct "
    "nov dec monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat sun q1 q2 q3 q4 "
    "winter spring summer autumn fall".split()
)


@dataclass(frozen=True)
class SheetSeries:
    """How a table is split into series. ``unsure`` names, for a reading, the columns that hold it apart and that nobody decided about."""

    columns: tuple[Any, ...] = ()
    decided: bool = False
    label: pd.Series | None = None
    unsure: dict[Any, list[str]] = field(default_factory=dict)
    dropped: tuple[Any, ...] = ()  # Chosen columns that the table no longer has.

    def summary(self) -> dict[str, Any]:
        """The split without the names of the rows, to keep beside a result."""
        return {"columns": list(self.columns), "decided": self.decided, "unsure": dict(self.unsure), "dropped": list(self.dropped), "text": self.describe()}

    def describe(self) -> str:
        names = ", ".join(map(str, self.columns))
        if self.decided:
            return f"each {names} on its own (your choice)" if names else "one series (your choice)"
        return f"each {names} on its own (found by its heading)" if names else "one series (no column names a machine, product or unit)"


def _effect(ranks: np.ndarray, codes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Kruskal-Wallis epsilon squared and chi-square statistic of each column of ranks, for one grouping without gaps."""
    n = len(codes)
    sizes = np.bincount(codes).astype(float)
    k = len(sizes)
    if k < 2 or n - k < 4:
        return np.zeros(ranks.shape[1]), np.zeros(ranks.shape[1])
    sums = np.zeros((k, ranks.shape[1]))
    np.add.at(sums, codes, ranks)
    grand = ranks.mean(axis=0)
    between = (sizes[:, None] * (sums / sizes[:, None] - grand) ** 2).sum(axis=0)
    total = ((ranks - grand) ** 2).sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        h = np.where(total > 0, (n - 1) * between / total, 0.0)
    return np.maximum(0.0, (h - k + 1) / (n - k)), h


def _holds_apart(readings: pd.DataFrame, names: pd.Series, limit: float) -> list[Any]:
    """The readings whose level or spread goes with the names."""
    from scipy.stats import chi2

    found = []
    for column in readings.columns:
        values = readings[column].to_numpy(dtype=float)
        keep = np.isfinite(values)
        if keep.sum() < MIN_READINGS:
            continue
        codes, _ = pd.factorize(names.to_numpy()[keep])
        if codes.max() < 1:
            continue
        value = pd.Series(values[keep])
        away = (value - value.groupby(codes).transform("median")).abs()
        ranks = np.column_stack([value.rank().to_numpy(), away.rank().to_numpy()])
        effect, h = _effect(ranks, codes)
        if ((effect >= limit) & (h > chi2.ppf(0.95, codes.max()))).any():
            found.append(column)
    return found


def holds_dates(values: pd.Series) -> bool:
    """Whether a column of text holds dates or times: they place a reading in time and never name a machine."""
    if pd.api.types.is_numeric_dtype(values):
        return False
    text = pd.Series(values.dropna().astype(str).unique()[:200], dtype=object).str.strip()
    # Digits with a separator, as in 2026-01-31, 31/01/2026 or 08:30: a code such as "A-12" or "May" is not a date.
    shaped = text.str.match(r"\d{1,4}[-/.:]\d{1,2}([-/.:T ]|$)")
    return len(text) > 0 and shaped.mean() >= 0.9 and pd.to_datetime(text[shaped], errors="coerce", format="mixed", utc=True).notna().mean() >= 0.9


def name_columns(df: pd.DataFrame, exclude: Sequence[Any] = ()) -> list[Any]:
    """The columns that are offered as names of a machine, product or unit."""
    return [c for c in series_candidates(df, exclude) if not holds_dates(df[c])]


def _could_name(df: pd.DataFrame, used: Sequence[Any]) -> list[tuple[Any, pd.Series, float]]:
    """Columns that nobody has decided about and that could name a series, with their names and the effect that is asked of them."""
    out = []
    for column in name_columns(df, list(used))[: MAX_CANDIDATES * 3]:
        values = df[column]
        names = values.map(series_key)
        count = names.nunique()
        if pd.api.types.is_numeric_dtype(values):
            present = values.dropna()
            if count > MAX_CODES or count * 3 > len(present) or present.between(1900, 2100).all():
                continue  # Too many or too seldom used for codes; or years.
            limit = CODE_EFFECT
        else:
            if {n for n in names.unique() if n} <= _CALENDAR:
                continue  # Months, weekdays, quarters and seasons describe the date.
            if count * 10 >= len(names) * 9:
                continue  # Nearly every row has its own text: nothing can be compared.
            limit = TEXT_EFFECT
        out.append((column, names, limit))
        if len(out) == MAX_CANDIDATES:
            break
    return out


def _readings(df: pd.DataFrame, skip: Sequence[Any]) -> pd.DataFrame:
    keep = {}
    for position, column in enumerate(df.columns):
        values = df.iloc[:, position]
        if column in skip or column in keep or not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
            continue
        if is_series_column(column, values):
            continue
        keep[column] = pd.to_numeric(values, errors="coerce").astype(float).replace([np.inf, -np.inf], np.nan)
    return pd.DataFrame(keep, index=df.index)


def unsure_readings(
    df: pd.DataFrame, used: Sequence[Any], label: pd.Series | None, reading: Any = None, skip: Sequence[Any] = (),
) -> dict[Any, list[str]]:
    """Readings that a column nobody decided about holds apart, within the series of the present split.

    ``reading`` limits the question to one column of readings; ``skip`` leaves out columns that only order the rows.
    """
    if len(df) < MIN_READINGS:
        return {}
    # A random sample, not every k-th row: in a table where two machines take turns, every second row is one machine.
    rows = np.sort(np.random.default_rng(0).choice(len(df), SAMPLE_ROWS, replace=False)) if len(df) > SAMPLE_ROWS else np.arange(len(df))
    part = df.iloc[rows].reset_index(drop=True)
    if reading is None:
        readings = _readings(part, used)
    else:
        values = pd.to_numeric(part.loc[:, ~part.columns.duplicated()][reading], errors="coerce").astype(float)
        readings = pd.DataFrame({reading: values.replace([np.inf, -np.inf], np.nan)})
    if readings.empty:
        return {}
    if label is None:
        blocks = [np.arange(len(part))]
    else:
        names = label.iloc[rows].reset_index(drop=True)
        blocks = [np.asarray(ix) for ix in names.groupby(names, sort=False).indices.values() if len(ix) >= MIN_READINGS][:MAX_GROUPS]
    out: dict[Any, list[str]] = {}
    for column, names, limit in _could_name(part, [*used, *skip, *([reading] if reading is not None else [])]):
        apart: list[Any] = []
        for block in blocks:
            measures = readings.iloc[block].drop(columns=[column], errors="ignore")
            apart += [c for c in _holds_apart(measures, names.iloc[block], limit) if c not in apart]
        for held in apart:
            medians = readings[held].groupby(names.to_numpy()).median().dropna()
            spelled = dict(zip([series_key(n) for n in series_names(part[column])], series_names(part[column])))
            shown = "; ".join(f"{spelled.get(k, k) or '(blank)'}: about {v:,.4g}" for k, v in list(medians.items())[:3])
            out.setdefault(held, []).append(f"{column} ({shown})")
    return out


def identify(df: pd.DataFrame, choice: Sequence[Any] | None = None, reading: Any = None, skip: Sequence[Any] = ()) -> SheetSeries:
    """Split a table by the user's choice (an empty one says: one series) or, without one, by its headings, and say what is unsure."""
    dropped: tuple[Any, ...] = ()
    if choice is not None:
        kept = [c for c in dict.fromkeys(choice) if c in df.columns]
        dropped = tuple(c for c in dict.fromkeys(choice) if c not in df.columns)
        if not dropped:
            return SheetSeries(tuple(kept), True, series_label(df, exclude=[reading] if reading is not None else (), by=kept))
        # A choice that no longer fits is not a decision about this table: ask again.
    exclude = [reading] if reading is not None else []
    columns = tuple(detected_series_columns(df, exclude))
    label = series_label(df, exclude=exclude)
    return SheetSeries(columns, False, label, unsure_readings(df, columns, label, reading, skip), dropped)


def preview(df: pd.DataFrame, columns: Sequence[Any], limit: int = 2000) -> pd.DataFrame:
    """The groups that a choice makes: name, rows, readings and usual value of the first readings, and the dates covered."""
    label = series_label(df, by=list(columns))
    names = label if label is not None else pd.Series("(whole sheet)", index=df.index)
    keys = names.to_numpy()
    out = pd.DataFrame({"Series": keys}).groupby("Series", sort=False).size().rename("Rows").to_frame()
    readings = _readings(df, columns)
    for column in list(readings.columns)[:3]:
        grouped = readings[column].groupby(keys, sort=False)
        out[f"{column}: readings"] = grouped.count()
        out[f"{column}: median"] = grouped.median()
    when = next((c for i, c in enumerate(df.columns) if pd.api.types.is_datetime64_any_dtype(df.iloc[:, i])), None)
    if when is not None and list(df.columns).count(when) == 1:
        grouped = df[when].groupby(keys, sort=False)
        out["From"], out["To"] = grouped.min(), grouped.max()
    return out.reset_index().head(limit)


def choice_notes(df: pd.DataFrame, columns: Sequence[Any]) -> list[str]:
    """What the user should know about the names of a choice: blanks, spellings read as one, few readings, repeated times."""
    notes = []
    for column in columns:
        if list(df.columns).count(column) != 1:
            continue
        values = df[column]
        text = values.astype(object).where(values.notna(), "").map(lambda v: str(v).strip())
        blank = int((text == "").sum())
        if blank:
            notes.append(f"{blank:,} row(s) have no {column}. They are kept as a series of their own, (blank), and mixed with no other.")
        spellings = pd.DataFrame({"key": values.map(series_key), "text": text}).query("text != ''").groupby("key")["text"].unique()
        several = spellings[spellings.map(len) > 1]
        for names in several.head(3):
            notes.append(f"{', '.join(map(repr, names[:4]))} are read as one {column}.")
        if len(several) > 3:
            notes.append(f"{len(several) - 3:,} more names of {column} have several spellings.")
    label = series_label(df, by=list(columns))
    if label is None:
        return notes
    readings = _readings(df, columns)
    if len(readings.columns):
        most = readings.groupby(label.to_numpy(), sort=False).count().max(axis=1)
        few = int((most < MIN_READINGS).sum())
        if few:
            notes.append(f"{few:,} of {len(most):,} series have fewer than {MIN_READINGS} readings: their outliers are not checked.")
    when = next((c for i, c in enumerate(df.columns) if pd.api.types.is_datetime64_any_dtype(df.iloc[:, i])), None)
    if when is not None and list(df.columns).count(when) == 1:
        twice = int(pd.DataFrame({"s": label.to_numpy(), "t": df[when].to_numpy()}).dropna().duplicated().sum())
        if twice:
            notes.append(f"{twice:,} row(s) repeat a series at the same {when}: two readings of one series at one time, or a further name is missing.")
    return notes


def show_groups(df: pd.DataFrame, columns: Sequence[Any], expanded: bool = False) -> None:
    """The groups that a choice makes, with their rows and readings, and what is wrong with the names."""
    import streamlit as st

    with st.expander("Groups that are compared", expanded=expanded):
        groups = preview(df, columns)
        st.dataframe(groups.head(100), use_container_width=True, hide_index=True)
        if len(groups) > 100:
            st.caption(f"The first 100 of {len(groups):,} groups are shown.")
        for note in choice_notes(df, columns):
            st.caption(note)


def confirm_groups(df: pd.DataFrame, picked: Sequence[Any], key: str, reading: Any = None, skip: Sequence[Any] = ()) -> dict[Any, list[str]]:
    """Show the groups of a choice. Returns the readings that stay unsure: another column holds them apart, and the user has not confirmed."""
    import streamlit as st

    unsure = unsure_readings(df, picked, series_label(df, exclude=[reading] if reading is not None else (), by=list(picked)), reading, skip)
    for name, reasons in unsure.items():
        st.warning(f"{name}: the readings differ by {'; '.join(reasons)}. Nothing is judged until you add that column above or confirm the groups below.")
    show_groups(df, picked, expanded=bool(unsure))
    if not unsure:
        return {}
    # Another choice, or another column that holds the readings apart, asks again.
    mark = hashlib.sha1("\x1f".join([*map(str, picked), "\x1e", *(r.split(" (")[0] for w in unsure.values() for r in w)]).encode("utf-8", "replace")).hexdigest()[:10]
    return {} if st.checkbox("These groups are right: compare the readings within them", key=f"{key}_sure_{mark}") else unsure


def choose_split(df: pd.DataFrame, key: str, reading: Any = None, skip: Sequence[Any] = ()) -> SheetSeries:
    """Ask on the screen which columns name the series, show the groups, and return the split. Unsure readings stay unsure until confirmed."""
    import streamlit as st

    found = identify(df, None, reading, skip)
    left_out = [*skip, *([reading] if reading is not None else [])]
    options = [c for c in dict.fromkeys([*found.columns, *name_columns(df, left_out)]) if c not in left_out]
    if not options:
        return found
    mark = hashlib.sha1("\x1f".join(map(str, options)).encode("utf-8", "replace")).hexdigest()[:10]  # Another table asks anew.
    picked = st.multiselect(
        "Columns that name the machine, product or unit", options, default=list(found.columns), key=f"{key}_by_{mark}", format_func=str,
        help="A reading is compared only with readings of the same machine, product or unit. Leave it empty if the whole table is one series.",
    )
    split = identify(df, picked, reading, skip)
    unsure = confirm_groups(df, picked, f"{key}_{mark}", reading, skip)
    return SheetSeries(tuple(picked), False, split.label, unsure) if unsure else split
