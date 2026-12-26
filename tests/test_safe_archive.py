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
from shoir_excel_studio import process_uploaded_workbook
from shoir_safe_archive import SafeZipFile, UnsafeArchive, UnsafeTable, check_text_table
from shoir_tool_file_intake import load_uploaded_table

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


def with_chart_sheet() -> bytes:
    from openpyxl.chart import BarChart, Reference

    book = openpyxl.Workbook()
    for number in range(3):
        book.active.append([number])
    chart = BarChart()
    chart.add_data(Reference(book.active, min_col=1, min_row=1, max_row=3))
    book.create_chartsheet().add_chart(chart)
    target = io.BytesIO()
    book.save(target)
    return target.getvalue()


@pytest.mark.parametrize("part", ["xl/chartsheets/sheet1.xml", "xl/worksheets/sheet1.xml", "xl/workbook.xml", "xl/styles.xml"])
@pytest.mark.parametrize("read", [lambda raw: pd.read_excel(io.BytesIO(raw)), lambda raw: openpyxl.load_workbook(io.BytesIO(raw))])
def test_no_part_of_a_workbook_can_lie(part, read):
    raw = lying(with_chart_sheet(), part, zipfile.ZIP_DEFLATED)
    assert peak(lambda: read(raw)) < 20_000_000
    with SafeZipFile(io.BytesIO(raw)) as archive:
        assert peak(lambda: archive.open(part).read()) < 5_000_000 and peak(lambda: archive.open(part).read(LARGE)) < 5_000_000


def sheet(rows: str, dimension: str = "A1", after: str = "") -> bytes:
    """A workbook with this XML as its only sheet."""
    target = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(workbook())) as source, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for name in source.namelist():
            out.writestr(name, source.read(name) if name != "xl/worksheets/sheet1.xml" else
                         f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="{dimension}"/>'
                         f"<sheetData>{rows}</sheetData>{after}</worksheet>")
    return target.getvalue()


READERS = [lambda raw: pd.read_excel(io.BytesIO(raw)), lambda raw: process_uploaded_workbook(raw, "a.xlsx", make_files=False),
           lambda raw: load_uploaded_table("a.xlsx", raw)]


@pytest.mark.parametrize("read", READERS)
@pytest.mark.parametrize("rows", [
    '<row r="1"><c r="A1"><v>1</v></c><c r="GJF1"><v>1</v></c></row><row r="10000"><c r="A10000"><v>1</v></c></row>',
    '<row r="1"><c r="XFD1"><v>1</v></c></row><row r="1048576"><c r="A1048576"><v>1</v></c></row>',
    '<row r="99999999999"><c r="A99999999999"/></row>',
])
def test_cells_far_apart_are_refused_with_advice(rows, read):
    def refused() -> None:
        with pytest.raises(ValueError, match="very large table would be empty"):
            read(sheet(rows))

    raised: list[BaseException] = []

    def action() -> None:
        try:
            refused()
        except BaseException as exc:
            raised.append(exc)

    assert peak(action) < 150_000_000 and not raised


def test_several_sheets_count_together():
    from shoir_safe_archive import _checked_rows

    class Source:
        sheets = {"other": (1_500_000, 10, 100)}
        part_name = "this"

    class Parser:
        source = Source()

    rows = [(1, [{"column": 1000, "value": 1}]), (1000, [{"column": 1, "value": 1}])]
    with pytest.raises(UnsafeTable):
        list(_checked_rows(lambda _: iter(rows))(Parser()))
    Source.sheets = {"this": (9_000_000, 0, 0)}  # The same sheet read again does not count twice.
    assert len(list(_checked_rows(lambda _: iter(rows))(Parser()))) == 2


def test_a_wrong_stated_size_is_not_walked():
    raw = sheet("".join(f'<row r="{n}"><c r="A{n}"><v>{n}</v></c></row>' for n in range(1, 2001)), "A1:XFD1048576")
    assert peak(lambda: process_uploaded_workbook(raw, "a.xlsx", make_files=False)) < 60_000_000
    assert len(process_uploaded_workbook(raw, "a.xlsx", make_files=False)["raw_sheets"]["Sheet1"]) == 2000


def test_a_stated_size_that_is_too_small_loses_no_rows():
    raw = sheet("".join(f'<row r="{n}"><c r="A{n}"><v>{n}</v></c><c r="B{n}"><v>{n}</v></c></row>' for n in range(1, 11)), "A1:A2")
    assert process_uploaded_workbook(raw, "a.xlsx", make_files=False)["raw_sheets"]["Sheet1"].shape == (10, 2)


def test_a_csv_with_one_very_long_row_is_refused_wherever_it_is_read():
    raw = (",".join(["x"] * 5000) + "\n" + "1\n" * 2000).encode()
    for read in (lambda: pd.read_csv(io.BytesIO(raw)), lambda: pd.read_csv(io.StringIO(raw.decode()), sep=","), lambda: load_uploaded_table("a.csv", raw),
                 lambda: process_uploaded_workbook(raw, "a.csv", make_files=False)):
        with pytest.raises(ValueError, match="very large table would be empty"):
            read()


def test_real_tables_are_not_refused():
    note = "a, " * 500
    check_text_table("id,text\n" + f'1,"{note}"\n' * 10_000)  # Commas inside a text are not columns.
    check_text_table(("1," * 20 + "\n") * 150_000)
    wide = pd.DataFrame({f"c{n}": range(1500) for n in range(40)})
    target = io.BytesIO()
    wide.to_excel(target, index=False)
    assert pd.read_excel(io.BytesIO(target.getvalue())).equals(wide)
    source = io.BytesIO(b"skip\na,b\n1,2\n")
    source.readline()
    assert pd.read_csv(source).shape == (1, 2)


def test_ranges_and_repeated_texts_of_a_small_workbook_are_cheap():
    cells = '<row r="1"><c r="A1"><v>1</v></c><c r="B1"><v>2</v></c></row><row r="2"><c r="A2"><v>3</v></c><c r="B2"><v>4</v></c></row>'
    for extra in ('<mergeCells count="1"><mergeCell ref="A1:Z400000"/></mergeCells>', '<hyperlinks><hyperlink ref="A1:Z400000" location="x"/></hyperlinks>'):
        raw = sheet(cells, after=extra)
        with pytest.raises(UnsafeTable, match="cover a very large area"):
            openpyxl.load_workbook(io.BytesIO(raw))
        assert peak(lambda: process_uploaded_workbook(raw, "a.xlsx", make_files=False)) < 60_000_000
        assert process_uploaded_workbook(raw, "a.xlsx", make_files=False)["raw_sheets"]["Sheet1"].shape == (2, 2)  # The table itself is fine.
    formula = '<row r="1"><c r="A1"><f t="shared" si="0" ref="A1:A999">' + "A1+" * 100_000 + "1</f></c></row>"
    raw = sheet(formula + "".join(f'<row r="{n}"><c r="A{n}"><f t="shared" si="0"/></c></row>' for n in range(2, 999)))
    with pytest.raises(UnsafeTable, match="repeats very long"):
        openpyxl.load_workbook(io.BytesIO(raw))


def test_one_long_text_in_many_cells_is_refused(monkeypatch):
    monkeypatch.setattr("shoir_safe_archive.MAX_REPEATED_TEXT", 50_000)
    target = io.BytesIO()
    pd.DataFrame({"Note": ["x" * 900] * 100}).to_excel(target, index=False)
    with pytest.raises(UnsafeTable, match="repeats very long"):
        pd.read_excel(io.BytesIO(target.getvalue()))
    target = io.BytesIO()
    pd.DataFrame({"Note": [f"{n:05d}" * 400 for n in range(40)]}).to_excel(target, index=False)
    assert len(pd.read_excel(io.BytesIO(target.getvalue()))) == 40  # Different texts are what the file really holds.


def test_sheets_that_are_the_same_part_are_refused():
    target = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(workbook())) as source, zipfile.ZipFile(target, "w") as out:
        for name in source.namelist():
            content = source.read(name)
            if name == "xl/workbook.xml":
                first = content[content.index(b"<sheet "):content.index(b"</sheets>")]
                content = content.replace(first, first + first.replace(b"Sheet1", b"Sheet2").replace(b'sheetId="1"', b'sheetId="2"'))
            out.writestr(name, content)
    with pytest.raises(UnsafeTable, match="same part"):
        pd.read_excel(io.BytesIO(target.getvalue()), sheet_name=None)


def test_empty_cells_far_to_the_right_are_not_kept():
    raw = sheet("".join(f'<row r="{n}"><c r="A{n}"><v>{n}</v></c><c r="ALL{n}"/></row>' for n in range(1, 301)))
    assert process_uploaded_workbook(raw, "a.xlsx", make_files=False)["raw_sheets"]["Sheet1"].shape == (300, 1)


@pytest.mark.parametrize("text", [
    ",".join(["x"] * 5000) + "\r" + "1\r" * 3000, ",".join(['"\n"'] * 5000) + "\n" + "1\n" * 3000,
    ",".join(["x"] * 5000) + '\n"' + "y" * 131_100 + '"\n' + "1\n" * 3000,
])
def test_other_line_ends_and_quotation_marks_do_not_hide_a_long_row(text):
    for read in (lambda: pd.read_csv(io.BytesIO(text.encode())), lambda: pd.read_csv(io.StringIO(text, newline="")),
                 lambda: process_uploaded_workbook(text.encode(), "a.csv", make_files=False)):
        with pytest.raises(UnsafeTable, match="very large table would be empty"):
            read()


@pytest.mark.parametrize("rows, columns, filled", [(110_000, 150, 60), (260_000, 60, 26), (20_000, 900, 400), (300_000, 52, 10)])
def test_exports_with_many_unused_columns_are_not_refused(rows, columns, filled):
    line = ",".join("7" if n < filled else "" for n in range(columns)) + "\n"
    check_text_table(",".join(f"c{n}" for n in range(columns)) + "\n" + line * rows)
    check_text_table(",".join(f'"c{n}"' for n in range(columns)) + "\n" + line * (rows // 10))


def test_many_links_among_many_merged_cells_are_not_searched(monkeypatch):
    monkeypatch.setattr("shoir_safe_archive.MAX_LINK_SEARCHES", 99)
    merges = "".join(f'<mergeCell ref="A{n}:B{n}"/>' for n in range(1, 11))
    links = "".join(f'<hyperlink ref="B{n}" location="x"/>' for n in range(1, 11))
    raw = sheet('<row r="1"><c r="A1"><v>1</v></c></row>', after=f"<mergeCells>{merges}</mergeCells><hyperlinks>{links}</hyperlinks>")
    with pytest.raises(UnsafeTable, match="very many merged cells or links"):
        openpyxl.load_workbook(io.BytesIO(raw))


def test_the_libraries_that_the_guard_reaches_into_keep_to_tested_versions():
    """A new pandas or openpyxl could stop calling the parts that the guard replaces, and nothing would show it."""
    from importlib.metadata import version
    from pathlib import Path

    from packaging.requirements import Requirement

    lines = (Path(__file__).parents[1] / "requirements.txt").read_text(encoding="utf-8").splitlines()
    wanted = {need.name: need.specifier for need in (Requirement(line) for line in lines if line.strip() and not line.startswith("#"))}
    for name in ("pandas", "openpyxl"):
        assert any(limit.operator in ("<", "==", "~=") for limit in wanted[name]) and version(name) in wanted[name]
