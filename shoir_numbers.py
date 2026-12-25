"""Numbers written with commas.

``1,250`` is one thousand two hundred and fifty, ``1,5`` is one and a half. Deleting every comma turns 1,5 into 15. A comma
is read here as a thousands separator only where the digits are grouped that way, and as a decimal sign where they cannot
be. A column that holds both ways of writing is not guessed: its values with commas stay text.
"""
from __future__ import annotations

import pandas as pd

_SIGN = r"[-+]?\s*"
_GROUPED = _SIGN + r"(?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d?(?:,\d{2})+,\d{3})(?:\.\d+)?"  # 1,250,000.5 and 12,50,000
_CERTAINLY_GROUPED = _SIGN + r"[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}(?:\.\d+|(?<=,\d{3},\d{3})|(?<=,\d{2},\d{3}))"
_DECIMAL_COMMA = _SIGN + r"(?:\d+|[1-9]\d{0,2}(?:\.\d{3})+),\d+"  # 2,75 and 1.250,5
_DOT_GROUPED = _SIGN + r"[1-9]\d{0,2}(?:\.\d{3})+"
_DOT_DECIMAL = _SIGN + r"\d*\.\d+"


def _fits(text: pd.Series, pattern: str) -> pd.Series:
    return text.str.fullmatch(pattern).fillna(False).astype(bool)


def _style(text: pd.Series, table_has_decimal_commas: bool) -> str:
    """How the commas in a column are meant: "decimal", "thousands" or "unclear"."""
    grouped, decimal = _fits(text, _GROUPED), _fits(text, _DECIMAL_COMMA)
    points = _fits(text, _DOT_DECIMAL) & ~_fits(text, _DOT_GROUPED)
    against = bool(_fits(text, _CERTAINLY_GROUPED).any() or points.any())
    if (decimal & ~grouped).any():
        return "unclear" if against else "decimal"
    either_way = (grouped | _fits(text, _DOT_GROUPED)).any()
    return "decimal" if table_has_decimal_commas and either_way and not against else "thousands"


def plain_numbers(values: pd.Series, table_has_decimal_commas: bool = False) -> pd.Series:
    """The texts with numbers written as 1250.5, ready for ``pd.to_numeric``. What cannot be read for certain is left as it is.

    Pass ``table_has_decimal_commas`` when another column of the same file has them: 12,500 is then twelve and a half.
    """
    everything = values.astype("string").str.strip()
    text = everything.where(values.map(lambda v: isinstance(v, str)).astype(bool))  # A cell that is a number already has one meaning.
    commas = text.str.contains(",", regex=False).fillna(False).astype(bool)
    if not commas.any() and not table_has_decimal_commas:
        return everything
    style = _style(text, table_has_decimal_commas)
    if style == "decimal":
        fits = _fits(text, _DECIMAL_COMMA) | _fits(text, _DOT_GROUPED)
        return everything.mask(fits, text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    if style == "thousands":
        return everything.mask(_fits(text, _GROUPED), text.str.replace(",", "", regex=False))
    return everything


def has_decimal_commas(values: pd.Series) -> bool:
    """Whether a column consists of numbers and some are certainly written with a decimal comma."""
    text = values[values.map(lambda v: isinstance(v, str) and bool(v.strip())).astype(bool)].astype("string").str.replace(r"[$€£﷼%]", "", regex=True).str.strip()
    if text.empty or not (_fits(text, _DECIMAL_COMMA) & ~_fits(text, _GROUPED)).any() or _style(text, False) != "decimal":
        return False
    return float(pd.to_numeric(plain_numbers(text), errors="coerce").notna().mean()) >= 0.94


def plain_number(value: object) -> str:
    """One number as text, read like a column that holds only this value."""
    return str(plain_numbers(pd.Series([str(value)])).iloc[0])
