"""Research-grade data ingestion and statistics helpers for Shoir-IE.

The helpers in this module are deliberately framework-light so they can be unit-tested
independently of Streamlit. They normalize common spreadsheet export problems, expose
safe statistical input choices, and provide reproducible results for research workflows.
"""

from __future__ import annotations

from io import BytesIO
from typing import Iterable, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import stats
from shoir_numbers import UNCLEAR, comma_notes, comma_styles, negligible, plain_numbers, short


_HEADER_KEYWORDS = {
    "id", "experiment", "run", "group", "condition", "treatment", "control",
    "scenario", "sample", "outcome", "response", "target", "value", "score",
    "regret", "freshness", "completeness", "conflict", "uncertainty", "shock",
    "split", "date", "time", "cost", "quality", "throughput"
}


def _text(v) -> str:
    if pd.isna(v):
        return ""
    return str(v).strip()


def _header_score(row: Sequence[object]) -> float:
    vals = [_text(v) for v in row]
    nonempty = [v for v in vals if v]
    if len(nonempty) < 2:
        return -1.0
    meaningful = 0
    text_like = 0
    for value in nonempty:
        low = value.lower().replace("_", " ").replace("-", " ")
        tokens = set(low.split())
        if any(k in low for k in _HEADER_KEYWORDS) or tokens & _HEADER_KEYWORDS:
            meaningful += 1
        try:
            float(value.replace(",", ""))
        except Exception:
            text_like += 1
    uniqueness = len(set(nonempty)) / max(1, len(nonempty))
    return (
        len(nonempty) * 1.5
        + meaningful * 4.0
        + text_like * 0.5
        + uniqueness
    )


def detect_header_row(raw: pd.DataFrame, max_scan_rows: int = 60) -> int:
    """Detect the most likely header row in a raw, header=None dataframe.

    Designed to handle Excel exports with title/metadata rows above the actual
    tabular header. Ties prefer the earliest row.
    """
    if raw.empty:
        return 0
    scan = raw.head(max_scan_rows)
    scores = [(idx, _header_score(row)) for idx, row in enumerate(scan.itertuples(index=False, name=None))]
    best_idx, best_score = max(scores, key=lambda item: (item[1], -item[0]))
    if best_score < 0:
        return 0
    return best_idx


def normalize_column_names(columns: Iterable[object]) -> list[str]:
    """Return clean, unique, non-blank column names."""
    result: list[str] = []
    used: dict[str, int] = {}
    for i, col in enumerate(columns, start=1):
        name = _text(col)
        if not name or name.lower().startswith("unnamed"):
            name = f"Column {i}"
        name = " ".join(name.replace("\n", " ").split()).strip()
        count = used.get(name, 0)
        used[name] = count + 1
        if count:
            name = f"{name} ({count + 1})"
        result.append(name)
    return result


def coerce_numeric_columns(df: pd.DataFrame, threshold: float = 0.85) -> pd.DataFrame:
    """Convert mostly-numeric object columns to numeric while preserving labels."""
    out = df.copy()
    if not out.columns.is_unique:
        out.columns = normalize_column_names(out.columns)
    bare = out.map(lambda v: v.replace("%", "").strip() if isinstance(v, str) else v)
    styles, blanked = comma_styles(bare), []
    for position, col in enumerate(out.columns):
        if pd.api.types.is_numeric_dtype(out[col]):
            continue
        s = out[col]
        nonblank = s.notna() & s.astype(str).str.strip().ne("")
        if nonblank.sum() == 0:
            continue
        if styles[position] == UNCLEAR:
            continue
        converted = pd.to_numeric(plain_numbers(bare.iloc[:, position], styles[position]), errors="coerce")
        ratio = converted[nonblank].notna().mean()
        if ratio >= threshold:
            # Keep percentages as proportions when every non-null value looks like a %.
            original_text = s[nonblank].astype(str).str.strip()
            percent_like = original_text.str.endswith("%").mean() >= 0.8
            if percent_like:
                converted = converted / 100.0
            out[col] = converted
            lost = s[nonblank & converted.isna()]
            if len(lost):
                blanked.append(f"{col}: {len(lost)} entr{'y' if len(lost) == 1 else 'ies'} could not be read as numbers and were left blank: "
                               + ", ".join(f"'{str(v)[:40]}'" for v in lost.head(5)) + ".")
    out.attrs["comma_notes"] = comma_notes(bare, styles, out) + blanked
    return out


def clean_research_dataframe(raw: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Detect header, remove empty content, normalize names, and coerce numeric data."""
    if raw is None or raw.empty:
        return pd.DataFrame(), 0

    # Preserve row positions while detecting the header so the UI can report the
    # real source-sheet row number. Empty rows are removed only after the header
    # has been identified.
    raw = raw.dropna(axis=1, how="all")
    if raw.empty:
        return pd.DataFrame(), 0

    header_row = detect_header_row(raw)
    header = normalize_column_names(raw.iloc[header_row].tolist())
    data = raw.iloc[header_row + 1 :].copy()
    data.columns = header
    data = data.dropna(axis=0, how="all").dropna(axis=1, how="all")

    # Drop columns whose cleaned names are placeholders and whose contents are empty.
    keep_cols = []
    for col in data.columns:
        series = data[col]
        if series.notna().any():
            keep_cols.append(col)
    data = data[keep_cols]
    data.columns = normalize_column_names(data.columns)
    data = coerce_numeric_columns(data)

    # Remove accidental completely empty rows introduced by mixed-type imports.
    data = data.dropna(axis=0, how="all").reset_index(drop=True)
    return data, header_row


def read_research_upload(file_bytes: bytes, filename: str, sheet_name: Optional[str] = None) -> tuple[pd.DataFrame, int, list[str]]:
    """Read CSV/XLSX bytes, automatically detect headers, and return clean data."""
    lower = filename.lower()
    if lower.endswith(".csv"):
        raw = pd.read_csv(BytesIO(file_bytes), header=None)
        clean, header_row = clean_research_dataframe(raw)
        return clean, header_row, ["CSV"]

    if lower.endswith(".xlsx"):
        xls = pd.ExcelFile(BytesIO(file_bytes), engine="openpyxl")
        sheets = xls.sheet_names
        selected = sheet_name or sheets[0]
        raw = pd.read_excel(xls, sheet_name=selected, header=None)
        clean, header_row = clean_research_dataframe(raw)
        return clean, header_row, sheets

    raise ValueError("Unsupported file type. Please upload CSV or XLSX.")


def groupable_columns(df: pd.DataFrame, max_unique: int = 30) -> list[str]:
    """Return categorical or low-cardinality numeric columns suitable for grouping."""
    cols: list[str] = []
    for col in df.columns:
        s = df[col].dropna()
        if s.empty:
            continue
        nunique = s.nunique(dropna=True)
        unique_ratio = nunique / max(1, len(s))
        name = str(col)
        identifier_like = bool(
            pd.Series([name]).str.contains(
                r"(?:^|[ _-])(?:id|identifier|index|key)(?:[ _-]|$)",
                case=False,
                regex=True,
            ).iloc[0]
        )
        # High-cardinality identifier fields (Scenario ID, Subject ID, etc.) are
        # not meaningful experimental grouping variables even when the dataset
        # is small enough to have <= max_unique distinct values.
        if identifier_like and unique_ratio > 0.80:
            continue
        if (
            pd.api.types.is_object_dtype(df[col])
            or pd.api.types.is_string_dtype(df[col])
            or isinstance(df[col].dtype, pd.CategoricalDtype)
        ):
            if 2 <= nunique <= max_unique:
                cols.append(col)
        elif pd.api.types.is_numeric_dtype(df[col]):
            if 2 <= nunique <= max_unique:
                cols.append(col)
    return cols


def groups_from_column(df: pd.DataFrame, group_col: str) -> pd.Series:
    """Create a stable categorical representation of a group column. Different numbers never get the same name."""
    s = df[group_col]
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        return s.map(lambda x: np.nan if pd.isna(x) else str(int(x)) if float(x).is_integer() else repr(float(x)))
    return s.astype("string").str.strip().replace("", pd.NA)


def split_groups(df: pd.DataFrame, group_col: str, value_col: str) -> tuple[dict[str, np.ndarray], list[str]]:
    """The numbers of every group with two or more of them, and the names of the groups that have fewer."""
    names, values = groups_from_column(df, group_col), pd.to_numeric(df[value_col], errors="coerce")
    values = values.where(np.isfinite(values.astype(float)))
    usable, left_out = {}, []
    for name in sorted(names.dropna().unique().tolist(), key=str):
        numbers = values[(names == name).fillna(False)].dropna().to_numpy(dtype=float)
        if len(numbers) >= 2:
            usable[str(name)] = numbers
        else:
            left_out.append(f"{name} ({len(numbers)} value{'' if len(numbers) == 1 else 's'})")
    if len(usable) < 2:
        raise ValueError("At least two groups with two or more numbers are needed." + (f" Too few numbers: {', '.join(left_out[:10])}." if left_out else ""))
    return usable, left_out


def finite_numbers(values: pd.Series) -> np.ndarray:
    """The usable numbers of a column. Blanks, words and infinity are left out."""
    numbers = pd.to_numeric(values, errors="coerce").to_numpy(dtype=float)
    return numbers[np.isfinite(numbers)]


def rows_not_used(df: pd.DataFrame, number_cols: Sequence[str], name_cols: Sequence[str] = ()) -> int:
    """How many rows hold something in the chosen columns and still lack a usable number or a group name."""
    chosen = df[list(dict.fromkeys([*number_cols, *name_cols]))]
    filled = chosen.notna() & chosen.astype("string").apply(lambda column: column.str.strip()).ne("").fillna(False)
    usable = pd.Series(True, index=df.index)
    for col in number_cols:
        usable &= np.isfinite(pd.to_numeric(df[col], errors="coerce").astype(float))
    for col in name_cols:
        usable &= filled[col]
    return int((filled.any(axis=1) & ~usable).sum())


def _t_test(differences: np.ndarray, sizes: Sequence[float], alternative: str) -> dict[str, float]:
    spread = float(np.std(differences, ddof=1))
    if negligible(spread, sizes):
        raise ValueError("no spread")
    found = stats.ttest_1samp(differences, 0.0, alternative=alternative)
    return {"statistic": float(found.statistic), "p_value": float(found.pvalue), "df": len(differences) - 1, "effect": float(differences.mean() / spread)}


def one_sample_t_test(values: Sequence[float], mean: float, alternative: str = "two-sided") -> dict[str, float]:
    """Student's t-test of the mean against a fixed value. The effect is Cohen's d."""
    x = np.asarray(values, dtype=float)
    if len(x) < 2:
        raise ValueError("At least two valid observations are required.")
    try:
        return _t_test(x - float(mean), [*x, float(mean)], alternative)
    except ValueError as exc:
        raise ValueError("All values are the same, or differ only by rounding, so the test cannot be calculated.") from exc


def paired_t_test(first: Sequence[float], second: Sequence[float], alternative: str = "two-sided") -> dict[str, float]:
    """Student's t-test of the differences first minus second. The effect is Cohen's d of the differences."""
    x, y = np.asarray(first, dtype=float), np.asarray(second, dtype=float)
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("At least two matched observations are required.")
    try:
        return _t_test(x - y, [*x, *y], alternative)
    except ValueError as exc:
        if negligible(abs(float((x - y).mean())), [*x, *y]):
            raise ValueError("The paired differences are all exactly zero. The t-statistic is not estimable because the paired-difference variance is zero.") from exc
        raise ValueError("The paired differences have zero variance, so the t-statistic is not estimable.") from exc


def rank_test(groups: Sequence[Sequence[float]], alternative: str = "two-sided", *, kruskal: bool = False) -> dict[str, float]:
    """Mann-Whitney U for two groups, or Kruskal-Wallis H for two and more."""
    arrays = [np.asarray(group, dtype=float) for group in groups]
    everything = np.concatenate(arrays)
    if negligible(float(np.ptp(everything)), everything):
        raise ValueError("All values are the same, or differ only by rounding, so the test cannot be calculated.")
    # 0.1 + 0.2 and 0.3 are the same measurement. Compared to the last digit, one of them would get the higher rank.
    arrays = [np.array([short(value) for value in values]) for values in arrays]
    found = stats.kruskal(*arrays) if kruskal else stats.mannwhitneyu(*arrays, alternative=alternative)
    return {"statistic": float(found.statistic), "p_value": float(found.pvalue)}


def levene_test(groups: Sequence[Sequence[float]]) -> dict[str, float]:
    """Levene's test with the median (Brown-Forsythe): do the groups spread equally?"""
    arrays = [np.asarray(group, dtype=float) for group in groups]
    distances = [np.abs(values - np.median(values)) for values in arrays]
    within = np.concatenate([values - values.mean() for values in distances])
    if negligible(float(np.sqrt((within ** 2).mean())), np.concatenate(arrays)):
        raise ValueError(
            "In every group all values lie equally far from the median, so the test cannot be calculated. "
            "With two values in a group this is always so. Use groups with three or more different values."
        )
    found = stats.levene(*arrays, center="median")
    return {"statistic": float(found.statistic), "p_value": float(found.pvalue), "df": len(arrays) - 1}


def chi_square_independence(df: pd.DataFrame, first: str, second: str) -> dict[str, float]:
    """Chi-square test on the counts of two columns. Names that differ only in outer blanks are one name."""
    table = pd.crosstab(groups_from_column(df, first), groups_from_column(df, second))
    if min(table.shape) < 2:
        raise ValueError("Each of the two columns needs at least two different names in the rows that are filled in both.")
    found = stats.chi2_contingency(table)
    return {
        "statistic": float(found[0]), "p_value": float(found[1]), "df": int(found[2]), "n": int(table.to_numpy().sum()),
        "low_expected": int((found[3] < 5).sum()), "cells": int(table.size),
    }


def paired_from_long(
    df: pd.DataFrame,
    outcome_col: str,
    pair_col: str,
    condition_col: str,
    condition_1: str,
    condition_2: str,
) -> pd.DataFrame:
    """Pivot long-format paired data into matched numeric columns.

    ``attrs["without_partner"]`` holds how many usable rows have no row of the other condition with the same ID.
    """
    work = df[[pair_col, condition_col, outcome_col]].copy()
    work[outcome_col] = pd.to_numeric(work[outcome_col], errors="coerce")
    work = work.dropna(subset=[pair_col, condition_col, outcome_col])
    work = work[np.isfinite(work[outcome_col].astype(float))]
    work[condition_col] = groups_from_column(work, condition_col)
    work = work[work[condition_col].isin([condition_1, condition_2]) & groups_from_column(work, pair_col).notna()]
    if not pd.api.types.is_numeric_dtype(work[pair_col]):
        work[pair_col] = groups_from_column(work, pair_col).astype(object)
    nothing = pd.DataFrame(columns=[condition_1, condition_2])
    nothing.attrs["without_partner"] = len(work)
    if work.empty:
        return nothing

    # Repeated measurements within a pair/condition are reduced to their mean.
    pivot = work.pivot_table(
        index=pair_col,
        columns=condition_col,
        values=outcome_col,
        aggfunc="mean",
    )
    if condition_1 not in pivot.columns or condition_2 not in pivot.columns:
        return nothing
    pivot = pivot[[condition_1, condition_2]].dropna()
    pivot.attrs["without_partner"] = int((~work[pair_col].isin(pivot.index)).sum())
    return pivot


def eta_squared(groups: Sequence[np.ndarray]) -> float:
    """One-way ANOVA eta-squared."""
    arrays = [np.asarray(g, dtype=float) for g in groups if len(g) > 0]
    if len(arrays) < 2:
        return float("nan")
    grand = np.concatenate(arrays).mean()
    ss_between = sum(len(g) * (g.mean() - grand) ** 2 for g in arrays)
    ss_total = sum(((g - grand) ** 2).sum() for g in arrays)
    return float(ss_between / ss_total) if ss_total > 0 else 0.0


def cohens_d(x: Sequence[float], y: Sequence[float]) -> float:
    """Cohen's d using the pooled standard deviation."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    nx, ny = len(x), len(y)
    if nx < 2 or ny < 2:
        return float("nan")
    vx, vy = np.var(x, ddof=1), np.var(y, ddof=1)
    pooled = np.sqrt(((nx - 1) * vx + (ny - 1) * vy) / (nx + ny - 2))
    return float((x.mean() - y.mean()) / pooled) if pooled > 0 else 0.0


def tukey_hsd_table(groups: dict[str, Sequence[float]]) -> pd.DataFrame:
    """Return pairwise Tukey HSD results when supported by installed SciPy."""
    names = list(groups.keys())
    arrays = [np.asarray(groups[n], dtype=float) for n in names]
    if len(arrays) < 2:
        return pd.DataFrame()

    # scipy.stats.tukey_hsd is available in modern SciPy releases.
    if not hasattr(stats, "tukey_hsd"):
        return pd.DataFrame({
            "Comparison": [],
            "Adjusted p-value": [],
            "Note": ["SciPy Tukey HSD is unavailable in this environment."]
        })

    result = stats.tukey_hsd(*arrays)
    ci = result.confidence_interval(confidence_level=0.95)
    rows = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            rows.append({
                "Group 1": names[i],
                "Group 2": names[j],
                "Mean Difference": float(arrays[i].mean() - arrays[j].mean()),
                "Tukey Statistic": float(result.statistic[i, j]),
                "Adjusted p-value": float(result.pvalue[i, j]),
                "95% CI Lower": float(ci.low[i, j]),
                "95% CI Upper": float(ci.high[i, j]),
            })
    return pd.DataFrame(rows)


def holm_adjust(p_values: Sequence[float]) -> np.ndarray:
    """Holm step-down adjusted p-values."""
    p = np.asarray(p_values, dtype=float)
    n = len(p)
    if n == 0:
        return np.array([])
    order = np.argsort(p)
    adj = np.empty(n, dtype=float)
    running = 0.0
    for rank, idx in enumerate(order):
        value = min(1.0, (n - rank) * p[idx])
        running = max(running, value)
        adj[idx] = running
    return adj
