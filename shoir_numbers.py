"""Numbers written with commas.

``1,250`` is one thousand two hundred and fifty, ``1,5`` is one and a half. Deleting every comma turns 1,5 into 15.
A column is read by its own entries. The rest of the file can only make it doubtful: 12,500 beside a column with 1,5 can be
12500 or 12.5, so it stays text and the user is told. Nothing is ever read one way because another column was.
"""
from __future__ import annotations

from collections.abc import Collection
from numbers import Number

import numpy as np
import pandas as pd


def negligible(spread: float, values: object) -> bool:
    """A spread that is only rounding error for numbers of this size. A fixed limit would depend on the unit.

    A single value is exact to about 1e-16 of its size; sums and differences of a few values stay below 1e-14. A column that
    is itself the difference of larger numbers, such as 1000.4 - 1000.3, was seen at 2e-12. It shows more than 15 digits,
    which a reading that was written down never does: 1,000,000,000,001 beside 1,000,000,000,002 is a real spread.
    """
    numbers = np.asarray(values, dtype=float).ravel()
    size = float(np.max(np.abs(numbers), initial=0.0))
    if spread <= 1e-14 * size:
        return True
    return bool(spread <= 1e-11 * size) and any(short(value) != value for value in numbers)


def rounding_note(samples: Collection[object], size_of: object = None) -> str:
    """A warning when the values of a sample, or of all samples together, differ very little and show 15 digits or more, otherwise "".

    Excel keeps 15 digits, so a rounding error that it stored looks like a reading. Nobody writes a reading with 15 digits, but
    1,000,000.3 - 1,000,000.2 shows that many. Nothing tells the two apart for certain, so this warns and refuses nothing.
    """
    samples = [np.asarray(sample, dtype=float).ravel() for sample in samples]
    for sample in [*samples, np.concatenate(samples)] if samples else []:
        numbers = np.asarray(sample, dtype=float).ravel()
        spread = float(np.ptp(numbers)) if len(numbers) else 0.0
        if 0 < spread <= 1e-7 * float(np.max(np.abs(numbers if size_of is None else np.asarray(size_of, dtype=float)), initial=0.0)) and any(float(f"{value:.14g}") != value for value in numbers):
            return "The values, or their differences, vary very little for their size and show 15 digits or more. If the column was calculated from others, this can be rounding error and the result means nothing. Check the source, or round the column first."
    return ""


def short(value: float) -> float:
    """The number with 15 digits, as Excel keeps it. 0.1 + 0.2 becomes 0.3."""
    return float(f"{value:.15g}")


_SIGN = r"[-+]?\s*"
_GROUPED = _SIGN + r"(?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d?(?:,\d{2})+,\d{3})(?:\.\d+)?"  # 1,250,000.5 and 12,50,000
_EITHER_COMMA = _SIGN + r"[1-9]\d{0,2},\d{3}"  # 1,250
_EITHER_POINT = _SIGN + r"[1-9]\d{0,2}\.\d{3}"  # 1.250
_POINT_GROUPED = _SIGN + r"[1-9]\d{0,2}(?:\.\d{3})+"
_DECIMAL_COMMA = _SIGN + r"(?:\d+|[1-9]\d{0,2}(?:\.\d{3})+),\d+"  # 2,75 and 1.250,5
_DECIMAL_POINT = _SIGN + r"\d*\.\d+"
_WHOLE = _SIGN + r"\d+"

DECIMAL, THOUSANDS, UNCLEAR, PLAIN = "decimal", "thousands", "unclear", "plain"
_ASSUMED = "thousands, as nothing speaks against it"
_POINTS = "points that could group"
LEFT_AS_TEXT = "can be read in two ways in this file, so the column was left as text."
_MOSTLY = 0.85  # From this share of numbers on, a column counts as a column of numbers.


def _texts(values: pd.Series) -> pd.Series:
    """The entries that are text, without currency and percent signs. A cell that is a number already has one meaning."""
    text = values.where(values.map(lambda v: isinstance(v, str) and bool(v.strip())).astype(bool)).astype("string")
    return text.str.replace(r"[$€£﷼%]", "", regex=True).str.strip()


def _fits(text: pd.Series, pattern: str) -> pd.Series:
    return text.str.fullmatch(pattern).fillna(False).astype(bool)


def _own_style(text: pd.Series) -> tuple[str, bool]:
    """How the entries of one column are written, and whether they prove that the file uses decimal points."""
    grouped, comma = _fits(text, _GROUPED), _fits(text, _DECIMAL_COMMA)
    decimals = comma & ~grouped
    certain_groups = grouped & ~_fits(text, _EITHER_COMMA)
    points = _fits(text, _DECIMAL_POINT) & ~_fits(text, _EITHER_POINT)
    if decimals.any():
        return (UNCLEAR, False) if certain_groups.any() or points.any() else (DECIMAL, False)
    if grouped.any():
        certain = bool(certain_groups.any() or points.any())
        return (THOUSANDS if certain else _ASSUMED), certain
    if points.any():
        return PLAIN, True
    return (_POINTS if _fits(text, _EITHER_POINT).any() else PLAIN), False


def _is_numbers(values: pd.Series, text: pd.Series) -> bool:
    """Whether nearly all entries are numbers, as text or as numbers of the sheet."""
    given = values.notna() & ~values.map(lambda v: isinstance(v, str) and not v.strip()).astype(bool)
    known = pd.concat([_fits(text, p) for p in (_GROUPED, _DECIMAL_COMMA, _DECIMAL_POINT, _POINT_GROUPED, _WHOLE)], axis=1).any(axis=1)
    native = values.map(lambda v: isinstance(v, Number) and not isinstance(v, bool)).astype(bool)
    return bool(given.any()) and float((known | native)[given].mean()) >= _MOSTLY


def comma_styles(table: pd.DataFrame, skip: Collection[int] = ()) -> list[str]:
    """How each column of a file is to be read, by position. Pass the positions of codes and names as ``skip``.

    Give the entries as they will be converted: "SAR 1,250" is no number yet and would not be seen.
    """
    columns = {i: table.iloc[:, i].reset_index(drop=True) for i in range(table.shape[1]) if i not in skip}
    texts = {i: _texts(values) for i, values in columns.items()}
    own = {i: _own_style(text) for i, text in texts.items()}
    numbers = {i for i, text in texts.items() if own[i] != (PLAIN, False) and _is_numbers(columns[i], text)}
    decimal_commas = any(own[i][0] == DECIMAL for i in numbers)
    decimal_points = any(own[i][1] for i in numbers)
    found = []
    for i in range(table.shape[1]):
        style = own.get(i, (PLAIN, False))[0]
        if decimal_commas and (style == _ASSUMED or (style == _POINTS and not decimal_points)):
            style = UNCLEAR
        elif style == DECIMAL and decimal_points and _fits(texts[i], _EITHER_POINT).any():
            style = UNCLEAR  # 1.250 beside 2,5 groups thousands, but another column shows that points are decimal signs.
        found.append(PLAIN if style == _POINTS else style)
    return found


def plain_numbers(values: pd.Series, style: str | None = None) -> pd.Series:
    """The texts with numbers written as 1250.5, ready for ``pd.to_numeric``. An entry with two meanings becomes blank.

    ``style`` comes from ``comma_styles``. Without it, the column is read as if it were the whole file.
    """
    style = style or comma_styles(values.to_frame())[0]
    everything = values.astype("string").str.strip().str.replace(r"^([-+])\s+(?=[\d.,]*[.,]\d)", r"\1", regex=True)  # - 1,5 is -1.5. - 001 can be a code, - 1 a list.
    text = everything.where(values.map(lambda v: isinstance(v, str)).astype(bool))
    if style == DECIMAL:
        fits = _fits(text, _DECIMAL_COMMA) | _fits(text, _POINT_GROUPED)
        return everything.mask(fits, text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    if style == UNCLEAR:
        return everything.mask(text.str.contains(",", regex=False).fillna(False).astype(bool) | _fits(text, _POINT_GROUPED))
    return everything.mask(_fits(text, _GROUPED), text.str.replace(",", "", regex=False))


def comma_notes(table: pd.DataFrame, styles: list[str], result: pd.DataFrame | None = None) -> list[str]:
    """What the user must know about how the numbers of a file were read.

    With ``result``, the table after conversion, nothing is said about a column that did not become numbers.
    """
    notes, assumed = [], []
    for i, style in enumerate(styles):
        values = table.iloc[:, i].reset_index(drop=True)
        text = _texts(values)
        if style not in (DECIMAL, UNCLEAR, _ASSUMED) or not _is_numbers(values, text):
            continue
        if style != UNCLEAR and result is not None and not pd.api.types.is_numeric_dtype(result.iloc[:, i]):
            continue
        name = str(table.columns[i])
        marked = text[_fits(text, _GROUPED) | _fits(text, _DECIMAL_COMMA)]  # Never an entry such as "about 1,5" as the example.
        grouped = text[_fits(text, _POINT_GROUPED)]
        if style != UNCLEAR:  # The example shows a number that was read, so an entry that cannot be read is no example.
            marked, grouped = (some[pd.to_numeric(plain_numbers(some, style), errors="coerce").notna()] for some in (marked, grouped))
            if not len(marked):
                continue
        if style == UNCLEAR:
            example = str((marked if len(marked) else grouped).iloc[0])[:40]
            notes.append(f"{name}: '{example}' {LEFT_AS_TEXT} "
                         "Write its numbers without thousands separators and with a decimal point, and import the file again.")
            continue
        examples = [str(v)[:40] for v in [*marked.head(1), *(grouped.head(1) if style == DECIMAL else [])]]
        read = " and ".join(f"'{v}' is {float(plain_numbers(pd.Series([v]), style).iloc[0]):.12g}" for v in examples)
        if style == DECIMAL:
            notes.append(f"{name}: the comma was read as a decimal sign: {read}.")
        else:
            assumed.append(read.replace(" is ", f" in {name} is ", 1))
    if assumed:
        notes.append("Commas were read as thousands separators: " + ", ".join(assumed[:3]) + (f" and in {len(assumed) - 3} more columns" if len(assumed) > 3 else "") + ".")
    return notes


def plain_number(value: object) -> str:
    """One number on its own as text. 1,250 or 1.250 alone can be two numbers, so it is not read."""
    if isinstance(value, str) and _fits(pd.Series([value.strip()], dtype="string"), f"{_EITHER_COMMA}|{_EITHER_POINT}").any():
        raise ValueError(f"{value.strip()!r} can be read in two ways. Write the number without a separator for thousands and with a decimal point.")
    return str(plain_numbers(pd.Series([value if isinstance(value, str) else str(value)])).iloc[0])
