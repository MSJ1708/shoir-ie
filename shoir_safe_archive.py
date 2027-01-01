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
from openpyxl.utils.cell import range_boundaries
from openpyxl.worksheet.worksheet import Worksheet

MAX_DIRECTORY_BYTES = 5_000_000  # About 50,000 names.
MAX_UNPACKED_BYTES = 250 * 1024 * 1024
MAX_ROWS = 1_048_576  # In a sheet of Excel.
MAX_WALKED = 20_000_000  # Places in the rows of a workbook up to the last cell of each, with or without a value.
MAX_REPEATED_TEXT = 50_000_000  # Characters of long texts beyond their first use.
MAX_FORMULA_TEXT = 10_000_000  # Characters of long formulas, each time one is written out.
MAX_LINK_SEARCHES = 2_000_000  # openpyxl looks through all merged ranges for each link.
MAX_RANGE_CELLS = 200_000  # Cells in merged ranges, links and comments: openpyxl makes an object for each.
_LONG, _LONG_FORMULA = 250, 1000
_CHUNK = 65_536
_REPEATED = "This workbook repeats very long texts or formulas in many cells. Shorten them, or import the sheet as CSV."
_RANGES = "This workbook has very many merged cells or links, or they cover a very large area, so its layout was not checked."
_FAR_APART = ("Nearly all of this very large table would be empty. If there are cells far away from the table, delete them, or copy the table "
              "into a new file. If the table itself is mostly empty, import it as a list with one row for each value.")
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
    # Exports often have many columns that are hardly used. Only a table that is nearly all empty is refused, or a huge one that is mostly so.
    return (places > 2_000_000 and values * 20 < places) or (places > 40_000_000 and values * 4 < places)


def _checked_rows(parse: Any) -> Any:
    def rows(self: Any) -> Iterator[Any]:
        """The rows of a sheet as openpyxl reads them. At the end, before pandas fills the rectangle, look at its size."""
        source = self.source
        sheets, name = getattr(source, "sheets", {}), getattr(source, "part_name", "")
        others = [size for other, size in sheets.items() if other != name]
        before = sum(size[2] for size in others)
        last_row = last_column = values = walked = place = repeated = 0
        seen: set[str] = set()
        for number, row in parse(self):
            walked += max(1, number - place) + (row[-1]["column"] if row else 0)
            place = number
            if number > MAX_ROWS or before + walked > MAX_WALKED:
                raise UnsafeTable(_FAR_APART)
            filled = [cell["column"] for cell in row if cell["value"] is not None]
            if filled:
                last_row, last_column, values = max(last_row, number), max(last_column, *filled), values + len(filled)
            for cell in row:
                text = cell["value"]
                if isinstance(text, str) and len(text) > _LONG:
                    repeated += len(text) if text in seen else 0
                    seen.add(text)
            if repeated > MAX_REPEATED_TEXT:
                raise UnsafeTable(_REPEATED)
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


def _checked_formula(parse_formula: Any) -> Any:
    def formula(self: Any, element: Any) -> Any:
        """A shared formula is written out again for each of its cells, so a long one in many cells takes minutes."""
        part = element.find(_openpyxl_sheet.FORMULA_TAG)
        lengths = self.__dict__.setdefault("_long_formulas", {})
        length = len(part.text or "") or lengths.get(part.get("si"), 0)
        if length > _LONG_FORMULA:
            lengths[part.get("si")] = length
            self._formula_text = getattr(self, "_formula_text", 0) + length
            if self._formula_text > MAX_FORMULA_TEXT:
                raise UnsafeTable(_REPEATED)
        return parse_formula(self, element)

    return formula


def _checked_sheets(read_worksheets: Any) -> Any:
    def sheets(self: Any) -> Any:
        targets = [relation.target for _, relation in self.parser.find_sheets()]
        if len(targets) != len(set(targets)):
            raise UnsafeTable("Several sheets of this workbook are the same part of the file. Save it again in Excel and import that copy.")
        self.wb._range_cells_left = MAX_RANGE_CELLS
        try:
            return read_worksheets(self)
        finally:
            del self.wb._range_cells_left

    return sheets


def _with_reason(read: Any) -> Any:
    def read_file(self: Any) -> Any:
        try:
            return read(self)
        except ValueError as exc:  # openpyxl puts its own general text around the reason.
            reason: BaseException | None = exc
            while reason and not isinstance(reason, UnsafeTable):
                reason = reason.__cause__ or reason.__context__
            if reason:
                raise reason from None
            raise

    return read_file


def _count_range(book: Any, reference: str) -> None:
    left = getattr(book, "_range_cells_left", None)  # Only while a file is being read.
    if left is None or ":" not in reference:
        return
    first_column, first_row, last_column, last_row = range_boundaries(reference)
    book._range_cells_left = left - ((last_column or 16_384) - (first_column or 1) + 1) * ((last_row or MAX_ROWS) - (first_row or 1) + 1)
    if book._range_cells_left < 0:
        raise UnsafeTable(_RANGES)


def _checked_merges(bind_merged_cells: Any) -> Any:
    def merges(self: Any) -> None:
        merges = self.parser.merged_cells.mergeCell if self.parser.merged_cells else ()
        for merged in merges:
            _count_range(self.ws.parent, merged.ref)
        links = self.parser.hyperlinks.hyperlink if self.parser.hyperlinks else ()
        if len(links) * len(merges) > MAX_LINK_SEARCHES:
            raise UnsafeTable(_RANGES)
        bind_merged_cells(self)

    return merges


def _checked_item(getitem: Any) -> Any:
    def item(self: Any, key: Any) -> Any:
        if isinstance(key, str):
            _count_range(self.parent, key)
        return getitem(self, key)

    return item


def all_rows(sheet: Any) -> list[tuple[Any, ...]]:
    """Every row of a sheet opened with ``read_only``, each up to its last value.

    The size that the file states can be too small, and rows would be missing, or too large, and all of it would be kept.
    """
    sheet.reset_dimensions()
    found = []
    for row in sheet.values:
        end = len(row)
        while end and row[end - 1] is None:
            end -= 1
        found.append(row[:end])
    return found


def check_text_table(content: bytes | str, delimiter: str = ",") -> None:
    """Refuse a CSV text of which one row is far longer than the others. Raises ``UnsafeTable``."""
    if len(delimiter) != 1:
        return
    as_text = isinstance(content, str)

    def count(mark: str) -> int:
        return content.count(mark if as_text else mark.encode())  # type: ignore[arg-type]

    marks, feeds, returns = count(delimiter), count("\n"), count("\r")
    lines = max(feeds, returns) + 1  # Some programs end a line with a return only.
    if lines * (marks + 1) <= 2_000_000:
        return
    if not count('"') and returns in (0, feeds):  # Without quotation marks each line is a row, and the bytes can be counted.
        source: Any = io.StringIO(content) if as_text else io.BytesIO(content)  # type: ignore[arg-type]
        mark: Any = delimiter if as_text else delimiter.encode()
        places = lines * (max(line.count(mark) for line in source) + 1)
        values = marks + 1 - 2 * count(delimiter * 2) - lines  # At least so many cells are filled.
        if places <= 2_000_000 or not _nearly_empty(places, values):
            return
    text = io.StringIO(content, newline="") if as_text else io.TextIOWrapper(io.BytesIO(content), "latin-1", newline="")  # type: ignore[arg-type]
    rows = longest = values = 0
    try:
        for row in csv.reader(text, delimiter=delimiter):
            rows, longest, values = rows + 1, max(longest, len(row)), values + sum(1 for cell in row if cell)
    except csv.Error as exc:
        raise UnsafeTable("This text file cannot be read as a table. Check its quotation marks, save it as UTF-8, or import it as .xlsx.") from exc
    if _nearly_empty(rows * longest, values):
        raise UnsafeTable(_FAR_APART)


def _install() -> None:
    _openpyxl_reader.ZipFile = SafeZipFile
    if not getattr(_openpyxl_sheet.WorkSheetParser.parse, "checked", False):
        _openpyxl_sheet.WorkSheetParser.parse = _checked_rows(_openpyxl_sheet.WorkSheetParser.parse)
        _openpyxl_sheet.WorkSheetParser.parse_formula = _checked_formula(_openpyxl_sheet.WorkSheetParser.parse_formula)
        _openpyxl_sheet.WorksheetReader.bind_merged_cells = _checked_merges(_openpyxl_sheet.WorksheetReader.bind_merged_cells)
        _openpyxl_reader.ExcelReader.read_worksheets = _checked_sheets(_openpyxl_reader.ExcelReader.read_worksheets)
        _openpyxl_reader.ExcelReader.read = _with_reason(_openpyxl_reader.ExcelReader.read)
        Worksheet.__getitem__ = _checked_item(Worksheet.__getitem__)
        csv.field_size_limit(250_000_000)  # A long text in one cell is no error. The upload limit holds.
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
