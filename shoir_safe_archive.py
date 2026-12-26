"""Open a zip or Excel file that somebody uploaded without trusting the sizes it states.

``zipfile`` limits what it returns to the size in the file's own directory, but ``ZipFile.read`` first unpacks all of an
entry. A file of 3 kB that states a wrong size could so use gigabytes, and one process serves every customer.
Importing this module also makes pandas and openpyxl read Excel files in this way.
"""
from __future__ import annotations

import io
import zipfile
from typing import Any

import openpyxl.reader.excel as _openpyxl_reader
import pandas.io.excel._base as _pandas_excel

MAX_DIRECTORY_BYTES = 5_000_000  # About 50,000 names.
MAX_UNPACKED_BYTES = 250 * 1024 * 1024
_CHUNK = 65_536
_KINDS = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}  # Excel uses only these. The others cannot be unpacked in small steps.


class UnsafeArchive(zipfile.BadZipFile):
    """The file states or needs more than the app accepts. The text can be shown to the customer."""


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

    def read(self, name: Any, pwd: bytes | None = None) -> bytes:
        with self.open(name, "r", pwd) as part:
            return b"".join(iter(lambda: part.read(_CHUNK), b""))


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
