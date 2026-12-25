"""Which rows of a table belong to one machine, product or unit: the user's decision, what is still unsure, and a preview.

A table is split by the columns the user chose. Without a choice, by the columns whose headings name a machine, product or
unit. No list of headings can be complete, so every other column that could hold names is then tested on the readings: when
its values hold them apart (another level, or another spread), the readings are not one series, and nobody has said what the
column is. Such readings are reported as unsure, and are not judged until the user decides.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
import pandas as pd

from shoir_enterprise_ops import detected_series_columns, is_series_column, series_label
from shoir_table_view import show_first
from shoir_forecasting import series_key, shown_name
from shoir_series_choice import series_candidates

MIN_READINGS = 8  # Fewer readings than this are not checked for outliers, so there is nothing to be unsure about.
# What is asked of a column before it is said to hold readings apart: the share of the differences (in ranks) that its names
# explain, or how far one name lies from the rest (1 is wholly). Whole numbers may be counts that go with the reading, so
# they need an almost complete separation.
TEXT_LIMITS = (0.5, 0.8)
CODE_LIMITS = (0.7, 0.95)
WIDE_GAP = 8.0  # Robust standard deviations between one name and the nearest other, when it has few readings.
SAMPLE_ROWS = 5_000  # Rows looked at in a large table.
_TIME_WORDS = frozenset("date time timestamp datetime day days weekday week month quarter season year yr hour clock period taken".split())
_YES_NO = frozenset("(blank) true false yes no y n 0 1".split())
_VERDICTS = _YES_NO | frozenset("pass passed fail failed ok nok not_ok good bad alarm normal fault none reject rejected accept accepted".split())
_FAULT_WORDS = frozenset("alarm alarms fault faults faulty failure failed fail pass passed defect defects defective reject rejected error errors anomaly warning trip tripped ok nok".split())
_CHECK_WORDS = frozenset("status flag flags result results outcome verdict check inspection test quality state".split())
_PLAIN_WORDS = _CHECK_WORDS | frozenset("is has was any of the in".split())  # Beside a fault word they name nothing.
_BESIDE_A_TIME = frozenset("of the start end order inspection production sample sampling test reading measurement measured recorded entry local utc".split())  # "Inspection date", but not "Date code" or "Day press".
_LOOKS_LIKE_A_TIME = re.compile(
    r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([T ].*)?|\d{4}[-/.]\d{1,2}|\d{1,2}[-/.]\d{4}|\d{1,2}:\d{2}(:\d{2})?( ?[ap]m)?|"
    r"(\d{1,2}[ -])?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ ,.-]+(\d{1,2},? )?\d{2,4}", re.IGNORECASE)
_REMARK_WORDS = _FAULT_WORDS | frozenset("remark remarks note notes comment comments observation observations".split())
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
    remaining: dict[Any, list[str]] = field(default_factory=dict)  # Held apart by another column, and the user said that the groups are right.
    dropped: tuple[Any, ...] = ()  # Chosen columns that the table no longer has.
    flags: dict[Any, list[str]] = field(default_factory=dict)  # Held apart by a mark on a few rows, such as an alarm.

    def summary(self) -> dict[str, Any]:
        """The split without the names of the rows, to keep beside a result."""
        return {"columns": list(self.columns), "decided": self.decided, "unsure": dict(self.unsure), "remaining": dict(self.remaining), "dropped": list(self.dropped), "flags": dict(self.flags), "text": self.describe()}

    def describe(self) -> str:
        names = ", ".join(map(str, self.columns))
        if self.decided:
            return f"each {names} on its own (your choice)" if names else "one series (your choice)"
        return f"each {names} on its own (found by its heading)" if names else "one series (no column names a machine, product or unit)"


def _held_apart(values: np.ndarray, block: np.ndarray, names: np.ndarray, limit: float, apart: float, tests: int) -> np.ndarray:
    """For each column of readings, whether the names hold it apart within its block (a series of the present split).

    Judged on ranks, for the level of the readings and for their distance from the median of the name:
    - the names explain at least ``limit`` of the differences (Kruskal-Wallis), in one block or in all together;
    - or one name lies almost wholly above or below the rest of its block (Cliff's delta of ``apart``), however few or many
      of the rows are its own.
    A table has many columns and series, and so many chances for a coincidence: the evidence asked for grows with ``tests``.
    A small table can never give that much, so there a gap that is wide against the scatter within the names is enough.
    """
    from scipy.stats import chi2, norm, t as student

    pair, _ = pd.factorize(pd.Series(block * (int(names.max()) + 1) + names))
    count, blocks = int(pair.max()) + 1, int(block.max()) + 1
    owner = np.zeros(count, dtype=int)
    owner[pair] = block
    level = pd.DataFrame(values)
    away = (level - level.groupby(pair).transform("median")).abs()
    # A name with one or two readings says nothing about scatter.
    away = away.where(level.groupby(pair).count().to_numpy()[pair] >= 3)
    held = np.zeros(values.shape[1], dtype=bool)

    def per_block(data: Any, by: np.ndarray) -> np.ndarray:
        return pd.DataFrame(data).groupby(by).sum().reindex(range(blocks), fill_value=0).to_numpy(dtype=float)

    with np.errstate(divide="ignore", invalid="ignore"):
        for data in (level, away):
            size = data.groupby(pair).count().to_numpy(dtype=float)
            whole, kinds = per_block(size, owner), per_block(size > 0, owner)
            usable = (whole >= MIN_READINGS) & (kinds >= 2)
            if not usable.any():
                continue
            chances = int(usable.any(axis=1).sum())
            ranks = data.groupby(block).rank()
            sums = ranks.groupby(pair).sum().to_numpy()
            mean = (whole + 1) / 2
            between = per_block(np.where(size > 0, size * (sums / size - mean[owner]) ** 2, 0.0), owner)
            total = per_block((ranks - mean[block]) ** 2, block)
            h = np.where(usable & (total > 0), (whole - 1) * between / total, 0.0)
            free = np.where(usable, kinds - 1, 0.0)
            effect = np.where(whole - kinds >= 4, np.maximum(0.0, (h - free) / np.maximum(whole - kinds, 1)), 0.0)
            held |= (usable & (effect >= limit) & (h > chi2.isf(0.05 / (chances * tests), np.maximum(free, 1)))).any(axis=0)
            if chances > 1:
                weight = np.where(usable, whole, 0.0)
                together = np.where(weight.sum(axis=0) > 0, (effect * weight).sum(axis=0) / weight.sum(axis=0), 0.0)
                held |= (together >= limit) & (h.sum(axis=0) > chi2.isf(0.05 / tests, np.maximum(free.sum(axis=0), 1)))
            # One name against the rest of its block: +1 when every reading of it is higher, -1 when every one is lower.
            rest = whole[owner] - size
            delta = np.where(usable[owner] & (size >= 3) & (rest >= 3), 2 * (sums / size - (size + 1) / 2) / rest - 1, 0.0)
            z = np.abs(delta) * np.sqrt(3 * size * rest / (whole[owner] + 1))
            held |= ((np.abs(delta) >= apart) & (z > norm.isf(0.025 / (count * tests)))).any(axis=0)
            if data is level:
                scatter_of = away.where(away > 0).groupby(block)  # The reading that is itself the median is 0 away.
                scatter = 1.4826 * scatter_of.median().where(scatter_of.count() >= 5).reindex(range(blocks)).to_numpy()
                centre = level.groupby(pair).median().to_numpy()
                for p, c in np.argwhere(np.abs(delta) >= 1 - 1e-9):
                    others = centre[(owner == owner[p]) & (np.arange(count) != p), c]
                    gap = np.nanmin(np.abs(others - centre[p, c])) / scatter[owner[p], c]
                    # Ranks cannot tell a gap of six standard deviations from chance when a wide table is searched. The size of the gap can.
                    t = gap / (1.2533 * np.sqrt(1 / size[p, c] + 1 / rest[p, c]))
                    sure = t > student.isf(0.025 / (count * tests), max(1.0, whole[owner[p], c] - kinds[owner[p], c]))
                    held[c] |= bool(scatter[owner[p], c] > 0 and (gap > WIDE_GAP or sure))
    return held


def held_apart(reading: np.ndarray, names: np.ndarray, limit: float, apart: float) -> bool:
    """Whether the names hold one column of readings apart. Rows without a reading are left out."""
    keep = np.isfinite(reading)
    if not keep.any():
        return False
    return bool(_held_apart(reading[keep].reshape(-1, 1), np.zeros(int(keep.sum()), dtype=int), pd.factorize(names[keep])[0], limit, apart, 10)[0])  # 1 in 200: a refused forecast needs more than the usual 1 in 20.


def _keys(values: pd.Series) -> pd.Series:
    """The names of a column as they are compared; each different value is read once."""
    try:
        codes, kinds = pd.factorize(values.astype(object), use_na_sentinel=False)
    except TypeError:
        return values.map(series_key)
    return pd.Series(np.array([series_key(v) for v in kinds], dtype=object)[codes], index=values.index, dtype=object)


def _words(column: Any) -> set[str]:
    return set(re.split(r"[^a-z]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(column)).lower()))


def _whole_dates(values: pd.Series) -> bool:
    """Whether a column of text holds real dates with a four-digit year, such as 2026-01-31 or 31/01/2026. "01-02-03" can be a place in a store."""
    if pd.api.types.is_numeric_dtype(values):
        return False
    text = pd.Series(values.dropna().astype(str).unique()[:200], dtype=object).str.strip()
    shaped = text.str.match(r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})([T ]|$)")
    if not len(text) or shaped.mean() < 0.9:
        return False
    days = text[shaped].str.split(r"[T ]", regex=True).str[0]
    return bool((pd.to_datetime(days, errors="coerce", format="mixed").notna() | pd.to_datetime(days, errors="coerce", format="mixed", dayfirst=True).notna()).mean() >= 0.9)


def name_columns(df: pd.DataFrame, exclude: Sequence[Any] = ()) -> list[Any]:
    """The columns that are offered as names of a machine, product or unit."""
    return [c for c in series_candidates(df, exclude) if not _whole_dates(df[c])]


def _only_the_calendar(column: Any, values: pd.Series, names: pd.Series, df: pd.DataFrame) -> bool:
    """Whether the values place a reading in time: by a heading that says nothing else ("Month", "Week number"), by the words
    of the calendar, or because they are the year of a date. Such a column is not asked about; the user can still choose it."""
    words = _words(column) - {""}
    if not str(column).isascii():
        words = set()  # Part of the heading is in letters that are not read here ("خط Date"), and it could name a machine.
    if words & _TIME_WORDS and words <= _TIME_WORDS | {"of", "the", "no", "number", "num", "start", "end"}:
        return True
    if words & {"date", "time", "timestamp", "day", "week", "month"} and words <= _TIME_WORDS | _BESIDE_A_TIME and not pd.api.types.is_numeric_dtype(values):
        text = values.dropna().astype(str).str.strip()
        # pandas also reads "M1", "T2" and "10-1" as dates.
        if len(text) and text.map(lambda t: bool(_LOOKS_LIKE_A_TIME.fullmatch(t))).mean() >= 0.9 and pd.to_datetime(text, errors="coerce", format="mixed", dayfirst=True).notna().mean() >= 0.9:
            return True
    if pd.api.types.is_numeric_dtype(values):
        dates = [df.iloc[:, i] for i in range(df.shape[1]) if pd.api.types.is_datetime64_any_dtype(df.iloc[:, i])]
        return any((d.dt.year == values).mean() >= 0.9 for d in dates)
    return {n for n in names.unique() if n != "(blank)"} <= _CALENDAR and (bool(words & _TIME_WORDS) or names.nunique() > 4)


def _is_a_mark(column: Any, names: np.ndarray, reading: pd.Series, block: np.ndarray, rows: float = 1.0) -> bool:
    """Whether a column marks a few rows (an alarm, a failed test, a remark) and surely does not name machines.

    At most a tenth of the rows are marked, and the column holds verdicts (pass/fail) or a yes/no under a heading that speaks of
    a fault or a check and of nothing else ("Alarm", "Test result", not "Reject lane"), or text under a heading that speaks of
    faults or remarks. Text could still name a machine ("Note: Line B"): it is
    a mark only for fewer rows than a machine needs to be checked, each of them an outlier among the others. Anything else,
    such as "Line B" or a yes under "Backup pump", is asked about: a second machine that is judged with the first makes its
    normal readings look like faults and its faults look normal. ``rows`` is the number of rows that each row stands for in a
    sample of a large table.
    """
    shares = pd.Series(names).value_counts(normalize=True)
    if len(shares) < 2 or shares.iloc[0] < 0.9:
        return False
    words, kinds = _words(column) - {""}, set(shares.index)
    # A heading without a word that is known here, or partly in other letters, may name a machine.
    speaks = str(column).isascii() and bool(words & (_FAULT_WORDS | _CHECK_WORDS))
    if speaks and kinds <= _VERDICTS and words <= _FAULT_WORDS | _PLAIN_WORDS and (words & _FAULT_WORDS or not kinds <= _YES_NO):
        return True
    marked = (names != shares.index[0]) & reading.notna().to_numpy()
    return bool(words & _REMARK_WORDS) and shares.index[0] == "(blank)" and 0 < marked.sum() * rows < MIN_READINGS and bool(_outside(reading, block)[marked].all())


def _could_name(df: pd.DataFrame, used: Sequence[Any]) -> list[tuple[Any, np.ndarray, tuple[float, float]]]:
    """Columns that nobody has decided about and that could name a series, with their names and the separation asked of them."""
    out = []
    for column in name_columns(df, list(used)):
        values = df[column]
        names = _keys(values)
        numeric = pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values)
        if numeric and names.nunique() * 3 > values.notna().sum():
            continue  # Numbers that seldom come back are readings.
        if _only_the_calendar(column, values, names, df):
            continue
        out.append((column, names.to_numpy(dtype=object), CODE_LIMITS if numeric else TEXT_LIMITS))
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
    flags: dict[Any, list[str]] | None = None,
) -> dict[Any, list[str]]:
    """Readings that a column nobody decided about holds apart, within the series of the present split.

    ``reading`` limits the question to one column of readings; ``skip`` leaves out columns that only order the rows.
    ``flags`` receives the readings that a mark on a few rows (an alarm, a failed test) holds apart: they are not unsure.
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
    block = np.zeros(len(part), dtype=int) if label is None else pd.factorize(label.iloc[rows].to_numpy())[0]
    out: dict[Any, list[str]] = {}
    values = readings.to_numpy(dtype=float)
    candidates = _could_name(part, [*used, *skip, *([reading] if reading is not None else [])])
    for column, names, (limit, distance) in candidates:
        codes, _ = pd.factorize(names)
        held = _held_apart(values, block, codes, limit, distance, 2 * len(candidates) * values.shape[1])
        apart = [c for c, h in zip(readings.columns, held) if h and c != column]
        if not apart:
            continue
        first = ~pd.Series(names).duplicated().to_numpy()
        spelled = dict(zip(names[first], part[column][first].map(shown_name)))
        medians = readings[apart].groupby(names).median()
        for held_reading in apart:
            shown = "; ".join(f"{spelled.get(k, k)}: about {v:,.4g}" for k, v in list(medians[held_reading].dropna().items())[:3])
            mark = _is_a_mark(column, names, readings[held_reading], block, len(df) / len(part))
            (out if not mark else flags if flags is not None else {}).setdefault(held_reading, []).append(f"{column} ({shown})")
    return out


def identify(df: pd.DataFrame, choice: Sequence[Any] | None = None, reading: Any = None, skip: Sequence[Any] = (), confirmed: bool = False) -> SheetSeries:
    """Split a table by the user's choice (an empty one says: one series) or, without one, by its headings, and say what is unsure.

    Readings that another column still holds apart within the chosen names stay unsure until the user has ``confirmed`` the groups.
    """
    dropped: tuple[Any, ...] = ()
    flags: dict[Any, list[str]] = {}
    if choice is not None:
        kept = [c for c in dict.fromkeys(choice) if c in df.columns]
        dropped = tuple(c for c in dict.fromkeys(choice) if c not in df.columns)
        if not dropped:
            label = series_label(df, exclude=[reading] if reading is not None else (), by=kept)
            still = unsure_readings(df, kept, label, reading, skip, flags)
            known = confirmed or not kept
            return SheetSeries(tuple(kept), True, label, unsure={} if known else still, remaining=still if known else {}, flags=flags)
        # A choice that no longer fits is not a decision about this table: ask again.
    exclude = [reading] if reading is not None else []
    columns = tuple(detected_series_columns(df, exclude))
    label = series_label(df, exclude=exclude)
    return SheetSeries(columns, False, label, unsure_readings(df, columns, label, reading, skip, flags), dropped=dropped, flags=flags)


def _outside(series: pd.Series, groups: np.ndarray | None = None) -> np.ndarray:
    """For each row, whether the reading lies far from the others of its own series (see ``outlier_count``)."""
    out = np.zeros(len(series), dtype=bool)
    key = np.zeros(len(series), dtype=int) if groups is None else groups
    frame = pd.DataFrame({"v": pd.to_numeric(series, errors="coerce").to_numpy(dtype=float), "g": key}).dropna(subset=["v"])
    grouped = frame.groupby("g", sort=False)["v"]
    frame = frame[((grouped.transform("size") >= MIN_READINGS) & (grouped.transform("nunique") >= 2)).to_numpy()]
    if frame.empty:
        return out
    grouped = frame.groupby("g", sort=False)["v"]
    q1, q3 = frame["g"].map(grouped.quantile(0.25)), frame["g"].map(grouped.quantile(0.75))
    median = frame["g"].map(grouped.median())
    mad = frame["g"].map((frame["v"] - median).abs().groupby(frame["g"], sort=False).median())
    spread = frame["g"].map(grouped.max() - grouped.min())
    iqr, v = q3 - q1, frame["v"]
    out[frame.index] = np.where(
        iqr > 0, (v < q1 - 1.5 * iqr) | (v > q3 + 1.5 * iqr),
        np.where(mad > 0, (0.6745 * (v - median) / mad).abs() > 3.5, np.where(spread > 0, v != median, False)),
    )
    return out


def outlier_count(series: pd.Series, groups: pd.Series | None = None) -> int:
    """Readings far from the others of their own series.

    ``groups`` names the series (machine, product, unit) of each row, by position. Without it the column is one series.
    The rows of different series are never compared: a series needs 8 readings and two different values. The fence is
    1.5 times the interquartile range; with no spread there, 3.5 robust standard deviations from the median; with no
    spread there either, any reading that differs from the median.
    """
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return 0
    return int(_outside(series, None if groups is None else pd.factorize(groups.astype(object))[0]).sum())


def _way_out(df: pd.DataFrame, reasons: Sequence[str]) -> str:
    """How to settle, in the table itself, what a column is: a heading that is known and that the table does not have yet."""
    taken = {re.sub(r"[\s_]+", "", str(c)).lower() for c in df.columns}
    free = [h for h in ("Machine", "Product", "Asset", "Equipment", "Device", "Machine ID", "Product ID") if h.replace(" ", "").lower() not in taken][:2]
    named = [c for c in df.columns if list(df.columns).count(c) == 1 and any(r.startswith(f"{c} (") for r in reasons)]
    decimals = [c for c in named if pd.api.types.is_float_dtype(df[c]) and (df[c].dropna() % 1 != 0).any()]
    write = " and write its codes as text, such as 'M 1.1'" if decimals else ""
    if not free:
        return "Leave that column out of the table if it does not name them"
    return f"If it does, give it the heading {' or '.join(map(repr, free))}{write}; if not, leave it out of the table"


def fenced_outliers(df: pd.DataFrame, split: SheetSeries | None = None) -> tuple[dict[str, int], dict[str, str]]:
    """Readings far from the others of their own series (``outlier_count``) for each numeric column, and what was not checked, with the reason.

    A column is not counted when another column holds its readings apart and nobody has said what that column is. A column
    can be in both: counted for the machines that have 8 readings, and named because others have fewer.
    """
    split = split if split is not None else identify(df)
    counts: dict[str, int] = {}
    unknown = {
        str(c): f"the readings differ by {'; '.join(why)}, and it is not known whether that column names machines or products. {_way_out(df, why)}"
        for c, why in split.unsure.items()
    }
    readings = _readings(df, split.columns)
    groups = None if split.label is None else pd.Series(pd.factorize(split.label)[0])
    for column in readings.columns:
        if column in split.unsure:
            continue
        values = readings[column]
        if values.count() < MIN_READINGS:
            continue  # A short table: nothing is claimed about its outliers.
        if groups is not None:
            sizes = values.groupby(groups.to_numpy()).count()
            few = int(((sizes > 0) & (sizes < MIN_READINGS)).sum())
            if few:
                unknown[str(column)] = f"{few:,} of {int((sizes > 0).sum()):,} machines or products have fewer than the {MIN_READINGS} readings that are needed"
            if not (sizes >= MIN_READINGS).any():
                continue
        counts[str(column)] = outlier_count(values, groups)
    return counts, unknown


def not_checked_text(unknown: dict[str, str]) -> str:
    """One sentence per reason, for the columns whose outliers were not checked."""
    reasons = dict.fromkeys(unknown.values())
    return " ".join(f"Outliers were not checked in {', '.join(c for c, r in unknown.items() if r == reason)}: {reason}." for reason in reasons)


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
        show_first(groups, 100, use_container_width=True, hide_index=True)
        if len(groups) > 100:
            st.caption(f"The first 100 of {len(groups):,} groups are shown.")
        for note in choice_notes(df, columns):
            st.caption(note)


def confirm_groups(df: pd.DataFrame, picked: Sequence[Any], key: str, reading: Any = None, skip: Sequence[Any] = ()) -> dict[Any, list[str]]:
    """Show the groups of a choice. Returns the readings that stay unsure: another column holds them apart, and the user has not confirmed."""
    import streamlit as st

    flags: dict[Any, list[str]] = {}
    unsure = unsure_readings(df, picked, series_label(df, exclude=[reading] if reading is not None else (), by=list(picked)), reading, skip, flags)
    for name, reasons in flags.items():
        st.caption(f"{name}: {'; '.join(reasons)} marks a few readings that differ from the rest. It was taken as a mark, not as the name of a machine. If it is one, choose it above.")
    for name, reasons in unsure.items():
        st.warning(f"{name}: the readings differ by {'; '.join(reasons)}. Nothing is judged until you add that column above or confirm the groups below.")
    show_groups(df, picked, expanded=bool(unsure))
    if not unsure:
        return {}
    # Another reading, another choice, or other names in the table ask again. New readings of the same machines do not.
    reasons = [r for why in unsure.values() for r in why]
    asked = [c for c in df.columns if list(df.columns).count(c) == 1 and (c in picked or any(r.startswith(f"{c} (") for r in reasons))]
    names = [f"{c}={'|'.join(sorted(map(str, _keys(df[c]).unique())))}" for c in asked]
    mark = hashlib.sha1("\x1f".join([*map(str, picked), "\x1e", *map(str, unsure), *names]).encode("utf-8", "replace")).hexdigest()[:16]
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
    unsure = confirm_groups(df, picked, f"{key}_{mark}", reading, skip)
    return SheetSeries(tuple(picked), not unsure, series_label(df, exclude=[reading] if reading is not None else (), by=picked), unsure)
