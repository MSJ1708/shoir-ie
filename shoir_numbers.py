"""Numbers written with commas.

``1,250`` is one thousand two hundred and fifty, ``1,5`` is one and a half. Deleting every comma turns 1,5 into 15.
A column is read by its own entries. The rest of the file can only make it doubtful: 12,500 beside a column with 1,5 can be
12500 or 12.5, so it stays text and the user is told. Nothing is ever read one way because another column was.
"""
from __future__ import annotations

from collections.abc import Collection

import pandas as pd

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


def _is_numbers(text: pd.Series) -> bool:
    given = text.dropna()
    known = [_fits(given, p) for p in (_GROUPED, _DECIMAL_COMMA, _DECIMAL_POINT, _POINT_GROUPED, _WHOLE)]
    return bool(len(given)) and float(pd.concat(known, axis=1).any(axis=1).mean()) >= _MOSTLY


def comma_styles(table: pd.DataFrame, skip: Collection[int] = ()) -> list[str]:
    """How each column of a file is to be read, by position. Pass the positions of codes and names as ``skip``."""
    texts = {i: _texts(table.iloc[:, i]) for i in range(table.shape[1]) if i not in skip}
    own = {i: _own_style(text) for i, text in texts.items()}
    numbers = {i for i, text in texts.items() if own[i] != (PLAIN, False) and _is_numbers(text)}
    decimal_commas = any(own[i][0] == DECIMAL for i in numbers)
    decimal_points = any(own[i][1] for i in numbers)
    found = []
    for i in range(table.shape[1]):
        style = own.get(i, (PLAIN, False))[0]
        if decimal_commas and (style == _ASSUMED or (style == _POINTS and not decimal_points)):
            style = UNCLEAR
        found.append(PLAIN if style == _POINTS else style)
    return found


def plain_numbers(values: pd.Series, style: str | None = None) -> pd.Series:
    """The texts with numbers written as 1250.5, ready for ``pd.to_numeric``. An entry with two meanings becomes blank.

    ``style`` comes from ``comma_styles``. Without it, the column is read as if it were the whole file.
    """
    style = style or comma_styles(values.to_frame())[0]
    everything = values.astype("string").str.strip()
    text = everything.where(values.map(lambda v: isinstance(v, str)).astype(bool))
    if style == DECIMAL:
        fits = _fits(text, _DECIMAL_COMMA) | _fits(text, _POINT_GROUPED)
        return everything.mask(fits, text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    if style == UNCLEAR:
        return everything.mask(text.str.contains(",", regex=False).fillna(False).astype(bool) | _fits(text, _POINT_GROUPED))
    return everything.mask(_fits(text, _GROUPED), text.str.replace(",", "", regex=False))


def comma_notes(table: pd.DataFrame, styles: list[str]) -> list[str]:
    """What the user must know about how the numbers of a file were read."""
    notes, assumed = [], []
    for i, style in enumerate(styles):
        if style not in (DECIMAL, UNCLEAR, _ASSUMED):
            continue
        text = _texts(table.iloc[:, i])
        if not _is_numbers(text):
            continue
        marked = text[text.str.contains(",", regex=False).fillna(False).astype(bool)]
        example = str((marked if len(marked) else text[_fits(text, _POINT_GROUPED)]).iloc[0])[:40]
        name = str(table.columns[i])
        if style == UNCLEAR:
            notes.append(f"{name}: '{example}' can be read in two ways in this file, so the column was left as text. "
                         "Write its numbers without thousands separators and with a decimal point, and import the file again.")
        else:
            value = float(plain_numbers(pd.Series([example]), style).iloc[0])
            if style == DECIMAL:
                notes.append(f"{name}: the comma was read as a decimal sign: '{example}' is {value:.12g}.")
            else:
                assumed.append(f"'{example}' in {name} is {value:.12g}")
    if assumed:
        notes.append("Commas were read as thousands separators: " + ", ".join(assumed[:3]) + (f" and {len(assumed) - 3} more columns" if len(assumed) > 3 else "") + ".")
    return notes


def plain_number(value: object) -> str:
    """One number on its own as text. 1,250 alone can be two numbers, so it is not read."""
    if isinstance(value, str) and _fits(pd.Series([value.strip()], dtype="string"), _EITHER_COMMA).any():
        raise ValueError(f"{value.strip()!r} can be read in two ways. Write it without a comma.")
    return str(plain_numbers(pd.Series([value if isinstance(value, str) else str(value)])).iloc[0])
