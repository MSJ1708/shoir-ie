"""An uploaded zip or Excel file cannot use far more memory than it states, whichever library reads it."""
from __future__ import annotations

import io
import struct
import tracemalloc
import zipfile

import openpyxl
import pandas as pd
import pytest

import shoir_page_access  # noqa: F401  (switches the limits on, as in the app)
from shoir_data_import import open_export
from shoir_enterprise_layer import inspect_upload
from shoir_safe_archive import SafeZipFile, UnsafeArchive

LARGE = 80_000_000


def workbook(rows: int = 3) -> bytes:
    target = io.BytesIO()
    pd.DataFrame({"Machine": [f"P{n}" for n in range(rows)], "Minutes": range(rows)}).to_excel(target, index=False)
    return target.getvalue()


def lying(content: bytes, victim: str, kind: int) -> bytes:
    """The same archive with one entry that unpacks to 80 MB and states 100 bytes."""
    target = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(target, "w", kind) as out:
        for name in source.namelist():
            out.writestr(name, b" " * LARGE if name == victim else source.read(name))
    data = target.getvalue()
    stated, wrong = struct.pack("<L", LARGE), struct.pack("<L", 100)
    assert data.count(stated) == 2
    return data.replace(stated, wrong)


def peak(action) -> int:
    tracemalloc.start()
    try:
        action()
    except Exception:
        pass
    size = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return size


@pytest.mark.parametrize("kind", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
@pytest.mark.parametrize("read", [
    lambda raw: pd.read_excel(io.BytesIO(raw)), lambda raw: pd.ExcelFile(io.BytesIO(raw), engine="openpyxl"),
    lambda raw: openpyxl.load_workbook(io.BytesIO(raw)), lambda raw: openpyxl.load_workbook(io.BytesIO(raw), read_only=True),
])
def test_an_excel_file_that_lies_about_its_size_uses_little_memory(kind, read):
    raw = lying(workbook(), "[Content_Types].xml", kind)
    assert len(raw) < 200_000 and peak(lambda: read(raw)) < 20_000_000


@pytest.mark.parametrize("victim", ["manifest.json", "seal.txt", "workspace.json"])
@pytest.mark.parametrize("kind", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2])
def test_a_data_file_that_lies_about_its_size_uses_little_memory(victim, kind):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as archive:
        for name in ("manifest.json", "seal.txt", "workspace.json"):
            archive.writestr(name, "{}")
    raw = lying(target.getvalue(), victim, kind)
    assert peak(lambda: open_export(raw, {"own_file_seal": "ab" * 32})) < 20_000_000


def test_too_many_names_are_refused_before_they_are_read(monkeypatch):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as archive:
        for number in range(2000):
            archive.writestr(f"{number:0100d}", b"")
    monkeypatch.setattr("shoir_safe_archive.MAX_DIRECTORY_BYTES", 100_000)
    monkeypatch.setattr(zipfile.ZipFile, "_RealGetContents", lambda _: pytest.fail("the names were read"))
    for read in (SafeZipFile, pd.ExcelFile, openpyxl.load_workbook):
        with pytest.raises(UnsafeArchive, match="more parts"):
            read(io.BytesIO(target.getvalue()))


def test_a_file_that_states_too_much_is_refused(monkeypatch):
    monkeypatch.setattr("shoir_safe_archive.MAX_UNPACKED_BYTES", 1000)
    with pytest.raises(UnsafeArchive, match="unpacks to more"):
        pd.read_excel(io.BytesIO(workbook()))
    assert "unpacks to more" in " ".join(map(str, inspect_upload("a.xlsx", workbook()).values()))


def test_ordinary_workbooks_open_as_before(tmp_path):
    raw = workbook(50)
    (tmp_path / "a.xlsx").write_bytes(raw)
    for source in (io.BytesIO(raw), tmp_path / "a.xlsx"):
        assert pd.read_excel(source).shape == (50, 2)
    assert openpyxl.load_workbook(io.BytesIO(raw), keep_vba=True).active.max_row == 51
    assert SafeZipFile(io.BytesIO(raw)).testzip() is None
