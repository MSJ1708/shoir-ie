"""Open a zip, Excel or CSV file that somebody uploaded without letting a small file use up the server.

``zipfile`` limits what it returns to the size in the file's own directory, but ``ZipFile.read`` first unpacks all of an
entry. A file of 3 kB that states a wrong size could so use gigabytes, and one process serves every customer.
Two cells far apart do the same: pandas fills the whole rectangle between them, also from a CSV file with one long row.
Importing this module makes pandas and openpyxl refuse such files wherever the app reads them.
"""
from __future__ import annotations

import csv
import functools
import io
import zipfile
from typing import Any, Iterator

import openpyxl.reader.excel as _openpyxl_reader
import openpyxl.worksheet._reader as _openpyxl_sheet
import pandas as pd
import pandas.io.excel._base as _pandas_excel

MAX_DIRECTORY_BYTES = 5_000_000  # About 50,000 names.
MAX_UNPACKED_BYTES = 250 * 1024 * 1024
MAX_ROWS = 1_048_576  # In a sheet of Excel.
MAX_WALKED = 50_000_000  # Places in the rows of a workbook up to the last cell of each, with or without a value.
_CHUNK = 65_536
_FAR_APART = ("This file has cells far away from the table, so nearly all of the table would be empty. Delete the cells outside the table, "
              "or copy the table into a new file, and import that.")
_KINDS = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}  # Excel uses only these. The others cannot be unpacked in small steps.


class UnsafeArchive(zipfile.BadZipFile):
    """The file states or needs more than the app accepts. The text can be shown to the customer."""


class UnsafeTable(ValueError):
    """The table would use far more memory than its content needs. The text can be shown to the customer."""


class _Part(io.RawIOBase):
    """One entry of an archive, unpacked in small steps, also when a library asks for all of it at once."""

    def __init__(self, source: Any) -> None:
        self._source = source

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        data = self._source.read(min(len(buffer), _CHUNK))
        buffer[:len(data)] = data
        return len(data)

    def readall(self) -> bytes:
        return b"".join(iter(lambda: self._source.read(_CHUNK), b""))

    def seekable(self) -> bool:
        return self._source.seekable()

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._source.seek(offset, whence)

    def tell(self) -> int:
        return self._source.tell()

    def close(self) -> None:
        self._source.close()
        super().close()


class _BufferedPart(io.BufferedReader):
    sheets: dict[str, tuple[int, int, int]]  # For each sheet read so far: places in its rectangle, values, places walked.
    part_name: str

    def read(self, size: int | None = -1) -> bytes:
        if size is None or size <= _CHUNK:
            return super().read(-1 if size is None else size)
        found = []  # The base class would first reserve all of ``size``.
        while size > 0 and (data := super().read(min(size, _CHUNK))):
            found.append(data)
            size -= len(data)
        return b"".join(found)


class SafeZipFile(zipfile.ZipFile):
    """A ``ZipFile`` that refuses too large files and never unpacks more of an entry than it states."""

    def __init__(self, file: Any, mode: str = "r", *args: Any, **options: Any) -> None:
        if mode != "r":
            super().__init__(file, mode, *args, **options)
            return
        if hasattr(file, "seek"):
            _check_directory(file)
        else:
            with open(file, "rb") as handle:
                _check_directory(handle)
        super().__init__(file, mode, *args, **options)
        try:
            if any(part.compress_type not in _KINDS for part in self.infolist()):
                raise UnsafeArchive("This file is packed in a way that the app does not read. Save it again in Excel, or as CSV.")
            if sum(part.file_size for part in self.infolist()) > MAX_UNPACKED_BYTES:
                raise UnsafeArchive("This file unpacks to more than the app accepts. Split it, or import only the sheets you need.")
        except UnsafeArchive:
            self.close()
            raise
        self._sheets: dict[str, tuple[int, int, int]] = {}

    def open(self, name: Any, mode: str = "r", *args: Any, **options: Any) -> Any:  # ``read`` uses this too.
        part = super().open(name, mode, *args, **options)
        if mode != "r":
            return part
        buffered = _BufferedPart(_Part(part), _CHUNK)
        buffered.sheets, buffered.part_name = self.__dict__.setdefault("_sheets", {}), str(getattr(name, "filename", name))
        return buffered


def _nearly_empty(places: int, values: int) -> bool:
    return (places > 2_000_000 and values * 20 < places) or (places > 15_000_000 and values * 2 < places)


def _checked_rows(parse: Any) -> Any:
    def rows(self: Any) -> Iterator[Any]:
        """The rows of a sheet as openpyxl reads them. At the end, before pandas fills the rectangle, look at its size."""
        source = self.source
        sheets, name = getattr(source, "sheets", {}), getattr(source, "part_name", "")
        others = [size for other, size in sheets.items() if other != name]
        before = sum(size[2] for size in others)
        last_row = last_column = values = walked = place = 0
        for number, row in parse(self):
            walked += max(1, number - place) + (row[-1]["column"] if row else 0)
            place = number
            if number > MAX_ROWS or before + walked > MAX_WALKED:
                raise UnsafeTable(_FAR_APART)
            filled = [cell["column"] for cell in row if cell["value"] is not None]
            if filled:
                last_row, last_column, values = max(last_row, number), max(last_column, *filled), values + len(filled)
            yield number, row
        sheets[name] = (last_row * last_column, values, walked)
        if _nearly_empty(sum(size[0] for size in others) + last_row * last_column, sum(size[1] for size in others) + values):
            raise UnsafeTable(_FAR_APART)

    rows.checked = True  # type: ignore[attr-defined]
    return rows


def _believed_dimensions(parse_dimensions: Any) -> Any:
    def dimensions(self: Any) -> Any:
        """The size that a sheet states, or None if it is so large that a wrong one would do harm. openpyxl then counts."""
        found = parse_dimensions(self)
        return None if found and (found[2] or 0) * (found[3] or 0) > 2_000_000 else found

    dimensions.checked = True  # type: ignore[attr-defined]
    return dimensions


def all_rows(sheet: Any) -> list[tuple[Any, ...]]:
    """Every row of a sheet opened with ``read_only``. The size that the file states can be too small, and rows would be missing."""
    sheet.reset_dimensions()
    return list(sheet.values)


def check_text_table(content: bytes | str, delimiter: str = ",") -> None:
    """Refuse a CSV text of which one row is far longer than the others. Raises ``UnsafeTable``."""
    line_end, mark = ("\n", delimiter) if isinstance(content, str) else (b"\n", delimiter.encode())
    lines = content.count(line_end) + 1  # type: ignore[arg-type]
    if len(delimiter) != 1 or lines * (content.count(mark) + 1) <= 2_000_000:  # type: ignore[arg-type]
        return
    source: Any = io.StringIO(content) if isinstance(content, str) else io.BytesIO(content)
    if lines * (max(line.count(mark) for line in source) + 1) <= 2_000_000:
        return
    text = io.StringIO(content) if isinstance(content, str) else io.TextIOWrapper(io.BytesIO(content), "latin-1", newline="")
    rows = longest = values = 0
    try:
        for row in csv.reader(text, delimiter=delimiter):
            rows, longest, values = rows + 1, max(longest, len(row)), values + sum(1 for cell in row if cell)
    except csv.Error:
        return  # Not a table for pandas either: a text of more than 131,072 characters in one cell.
    if _nearly_empty(rows * longest, values):
        raise UnsafeTable(_FAR_APART)


def _check_directory(file: Any) -> None:
    """Look at the size of the list of names before ``zipfile`` reads all of it."""
    place = file.tell()
    try:
        end = zipfile._EndRecData(file)  # The same function finds the list for ZipFile, so both see the same one.
    except OSError:
        end = None
    file.seek(place)
    if end and end[5] > MAX_DIRECTORY_BYTES:  # 5: the size of the list in bytes.
        raise UnsafeArchive("This file holds more parts than the app accepts.")


def _install() -> None:
    _openpyxl_reader.ZipFile = SafeZipFile
    if not getattr(_openpyxl_sheet.WorkSheetParser.parse, "checked", False):
        _openpyxl_sheet.WorkSheetParser.parse = _checked_rows(_openpyxl_sheet.WorkSheetParser.parse)
        _openpyxl_sheet.WorkSheetParser.parse_dimensions = _believed_dimensions(_openpyxl_sheet.WorkSheetParser.parse_dimensions)
    if not getattr(pd.read_csv, "checked", False):
        read_csv = pd.read_csv

        @functools.wraps(read_csv)
        def read_csv_checked(source: Any, *args: Any, **options: Any) -> Any:
            if hasattr(source, "read") and hasattr(source, "seek"):
                place = source.tell()
                delimiter = options.get("sep") or options.get("delimiter") or (args[0] if args else ",")
                check_text_table(source.read(), delimiter if isinstance(delimiter, str) else ",")
                source.seek(place)
            return read_csv(source, *args, **options)

        read_csv_checked.checked = True  # type: ignore[attr-defined]
        pd.read_csv = read_csv_checked
    if getattr(_pandas_excel.inspect_excel_format, "checked", False):
        return
    inspect = _pandas_excel.inspect_excel_format

    def inspect_checked(content_or_path: Any, *args: Any, **options: Any) -> Any:
        source = io.BytesIO(content_or_path) if isinstance(content_or_path, bytes) else content_or_path
        if hasattr(source, "seek"):
            place = source.tell()
            source.seek(0)
            packed = source.read(4) == b"PK\x03\x04"
            source.seek(0)
            if packed:
                SafeZipFile(source).close()
            source.seek(place)
        return inspect(content_or_path, *args, **options)

    inspect_checked.checked = True  # type: ignore[attr-defined]
    _pandas_excel.inspect_excel_format = inspect_checked


_install()
