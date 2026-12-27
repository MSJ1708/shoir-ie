"""Spreadsheet files in which text that came from data stays text.

Excel runs a cell that starts with "=" as a formula, and does the same with a CSV field that
starts with "=", "+", "-" or "@". A customer's imported cell must not turn into one, so every
Excel file and every CSV file that a person opens is written through this module.
"""
from __future__ import annotations

import os
import re
from typing import Any

import pandas as pd

import shoir_lineage

_NOT_FILE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")
_PLAIN_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def excel_writer(target: Any, **options: Any) -> pd.ExcelWriter:
    """A pandas Excel writer that makes no formula and no link out of text.

    ``worksheet.write_formula`` and ``worksheet.write_url`` still work: they are for formulas and
    links that the code itself decides on.
    """
    return pd.ExcelWriter(
        target,
        engine="xlsxwriter",
        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}},
        **options,
    )


def chart_text(text: Any) -> str:
    """A chart or axis title. xlsxwriter reads a title such as "Sheet1!A1" as a cell reference."""
    return str(text).replace("!", "! ")


def release_file_name(name: str) -> str:
    """``name.csv`` becomes ``name_release-<release>.csv``, so a file says which release of the app wrote it.

    The release goes in the name and not in the file: a line or a column added to the data would stop
    the file from being read back as the table that was exported. The release is the one that
    ``shoir_lineage.release()`` reports; when it is not known the name says ``Not-recorded``.
    A name that already carries the release is returned as it is.
    """
    release = _NOT_FILE_NAME.sub("-", shoir_lineage.release()).strip("-.")[:40].strip("-.") or "Not-recorded"
    stem, extension = os.path.splitext(name)
    tag = f"_release-{release}"
    return name if stem.endswith(tag) else f"{stem}{tag}{extension}"


def safe_csv(frame: pd.DataFrame, **options: Any) -> str:
    """``frame.to_csv(**options)`` with a leading apostrophe on text that a spreadsheet would run.

    Text that is a plain number, such as "-5", is left alone, and so are numeric columns.
    Do not use it for a hash or for data that the app reads back: it changes the text.
    """
    out = frame.copy(deep=False)
    for position, dtype in enumerate(frame.dtypes):
        if _holds_text(dtype):
            column = frame.iloc[:, position]
            out.isetitem(position, pd.Series([_inert(v) for v in column], index=frame.index, dtype=object))
    out.columns = _inert_labels(frame.columns)
    out.index = _inert_labels(frame.index)
    return out.to_csv(**options)


def _holds_text(dtype: Any) -> bool:
    return dtype == object or isinstance(dtype, (pd.StringDtype, pd.CategoricalDtype))


def _runs(text: str) -> bool:
    return text.startswith(_FORMULA_STARTS) and not _PLAIN_NUMBER.fullmatch(text)


def _inert(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    # A reader that splits on ";" or a tab starts a new cell after it, so every part after the first is checked too.
    parts = re.split(r"([;\t])", value)
    parts[2::2] = ["'" + part if _runs(part) else part for part in parts[2::2]]
    text = "".join(parts)
    return "'" + text if _runs(value) else text


def _inert_labels(labels: pd.Index) -> pd.Index:
    names = [_inert(name) for name in labels.names]
    if isinstance(labels, pd.MultiIndex):
        levels = [[_inert(v) for v in labels.get_level_values(i)] for i in range(labels.nlevels)]
        return pd.MultiIndex.from_arrays(levels, names=names)
    if _holds_text(labels.dtype):
        return pd.Index([_inert(v) for v in labels], dtype=object, name=names[0])
    return labels.rename(names[0])
