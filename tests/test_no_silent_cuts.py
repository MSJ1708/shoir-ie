"""A part of a table must not pass for the whole table, on the screen or in a check."""
from __future__ import annotations

import io
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_enterprise_ops as ops
import shoir_excel_studio as studio

ROOT = Path(__file__).resolve().parents[1]


def test_a_secret_after_row_5000_is_found():
    values = ["plain"] * 6000
    values[5999] = "password=made-up-value"
    found = studio._excel_security_scan({"Sheet1": pd.DataFrame({"Note": values})})
    assert [(row["Field"], row["Indicator"]) for row in found] == [("Note", "Connection string")]


def test_personal_values_are_counted_and_not_estimated():
    values = [f"user{number}@example.test" for number in range(4000)] + ["none"] * 6000
    found = studio._privacy_scan({"Sheet1": pd.DataFrame({"Contact": values})})
    assert [row["Estimated matches"] for row in found] == [4000]


def test_drift_uses_every_row():
    rng = np.random.default_rng(1)
    old, new = pd.DataFrame({"x": rng.normal(100, 30, 9000)}), pd.DataFrame({"x": rng.normal(110, 30, 9000)})
    row = ops.infer_data_intelligence(new, old).set_index("Column").loc["x"]
    assert row["Drift % vs prior"] == pytest.approx(100 * (new["x"].mean() / old["x"].mean() - 1))


def test_no_drift_in_percent_when_the_earlier_mean_is_zero():
    old, new = pd.DataFrame({"x": [-1.0, 1.0] * 10}), pd.DataFrame({"x": [1.0, 2.0] * 10})
    assert pd.isna(ops.infer_data_intelligence(new, old).set_index("Column").loc["x", "Drift % vs prior"])


@pytest.mark.parametrize("rows, noted", [(100, False), (101, True)])
def test_a_document_that_is_read_in_part_says_so_in_its_text(rows, noted):
    book = io.BytesIO()
    pd.DataFrame({"n": range(rows)}).to_excel(book, index=False)
    text = ops._extract_upload_text(SimpleNamespace(name="book.xlsx", getvalue=book.getvalue))
    assert ("Only the first 100 of 101 rows" in text) is noted


def _tables():
    import pandas as pd
    from shoir_table_view import show_first

    show_first(pd.DataFrame({"n": range(1200)}), 1000, hide_index=True)
    show_first(pd.DataFrame({"n": range(1000)}), 1000, hide_index=True)


def test_a_shortened_table_on_the_screen_says_so():
    at = AppTest.from_function(_tables).run()
    assert not at.exception
    assert [len(item.value) for item in at.dataframe] == [1000, 1000]
    assert [item.value for item in at.caption] == ["Showing the first 1,000 of 1,200 rows."]


def test_no_screen_shortens_a_table_by_itself():
    found = [f"{path.name}:{number}" for path in [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")]
             for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if re.search(r"dataframe\(.*\.head\(\d+\)", line)]
    assert not found, "Use shoir_table_view.show_first"


def test_a_hundred_personal_values_are_reported_in_a_long_column():
    values = [f"user{number}@example.test" for number in range(5000)] + ["none"] * 60_000
    assert [row["Estimated matches"] for row in studio._privacy_scan({"S": pd.DataFrame({"Contact": values})})] == [5000]
    assert studio._privacy_scan({"S": pd.DataFrame({"Contact": values[:5] + ["none"] * 60_000})}) == []


def test_no_drift_in_percent_when_the_earlier_mean_is_only_rounding():
    old, new = pd.DataFrame({"x": [-0.1, 0.1 + 1e-17, -0.3, 0.1, 0.2] * 4}), pd.DataFrame({"x": [1.0, 2.0] * 10})
    old.iloc[0, 0] += 1e-16
    for earlier in (old, pd.DataFrame({"x": [-1.0, 1.0000001] * 10}), pd.DataFrame({"x": [-1.0, 1.01] * 10})):
        assert pd.isna(ops.infer_data_intelligence(new, earlier).set_index("Column").loc["x", "Drift % vs prior"])


def test_named_row_labels_are_in_the_report():
    import industrial_platform as platform

    frame = pd.DataFrame({"Machine": ["M1", "M2"], "Qty": [1, 2]}).groupby("Machine").sum()
    assert list(platform._report_parts("T", frame, 30)[0][1].columns) == ["Machine", "Qty"]


def test_dates_and_decimals_are_not_reported_as_phone_numbers():
    count = 50
    frame = pd.DataFrame({
        "when": pd.date_range("2026-01-01", periods=count), "day": ["2026-01-05"] * count, "qty": [0.12345678 + n for n in range(count)],
        "text qty": ["12345.6789"] * count, "Contact": ["+966 50 123 4567"] * count, "Tel": [966501234567.0] * (count - 1) + [None],
        "Mail": [" a@example.com "] * count,
    })
    found = {row["Field"]: (row["Indicator"], row["Estimated matches"]) for row in studio._privacy_scan({"S": frame})}
    assert found == {"Contact": ("Phone-like value", 50), "Tel": ("Phone-like value", 49), "Mail": ("Email address", 50)}


def test_an_import_opens_the_finished_workbook_once(monkeypatch):
    import openpyxl

    opened, real = [], openpyxl.load_workbook
    monkeypatch.setattr(openpyxl, "load_workbook", lambda *args, **options: opened.append(options) or real(*args, **options))
    out = studio.process_uploaded_workbook(b"Machine,Note,Qty\nM1,=1+1,2\nM2,,3\nMachine,Note,Qty\nM3,x,4\n", "a.csv")
    assert len([options for options in opened if not options.get("read_only")]) == 1
    book = real(io.BytesIO(out["xlsx"]))
    assert {"DATA CONTRACT", "PRIVACY SCAN", "EXECUTIVE SUMMARY"} <= set(book.sheetnames)
    clean = next(sheet for sheet in book.worksheets if sheet.title.startswith("CLEAN - "))
    assert "=1+1" in [cell.value for row in clean.iter_rows() for cell in row] and all(cell.data_type != "f" for row in clean.iter_rows() for cell in row)
    raw = next(sheet for sheet in book.worksheets if sheet.title.startswith("RAW - "))
    assert all(cell.data_type != "inlineStr" for row in raw.iter_rows() for cell in row)
    assert out["table_catalog"][0]["Repeated header rows removed"] == 1


def test_a_failed_finishing_step_does_not_undo_the_others():
    import openpyxl

    book, out = openpyxl.Workbook(), io.BytesIO()
    book.save(out)

    def broken(open_book):
        open_book.create_sheet("half done")
        raise RuntimeError("made up")

    finished = studio._finish_workbook(out.getvalue(), (lambda b: b.create_sheet("one") and None, broken, lambda b: b.create_sheet("two") and None))
    assert openpyxl.load_workbook(io.BytesIO(finished)).sheetnames == ["Sheet", "one", "two"]


def test_a_screen_that_needs_only_the_tables_does_not_wait_for_the_files(monkeypatch):
    raw = b"Machine,Note,Qty\nM1,=1+1,2\nM2,,3\n"
    full = studio.process_uploaded_workbook(raw, "a.csv")
    for name in ("build_ultimate_workbook", "build_ultimate_bundle", "_finish_workbook"):
        monkeypatch.setattr(studio, name, lambda *_, **__: pytest.fail("a file was written"))
    quick = studio.process_uploaded_workbook(raw, "a.csv", make_files=False)
    assert set(full) - set(quick) == {"xlsx", "bundle"}
    for sheet, frame in full["cleaned_sheets"].items():
        pd.testing.assert_frame_equal(quick["cleaned_sheets"][sheet], frame)
    assert quick["audits"] == full["audits"] and quick["privacy_scan"] == full["privacy_scan"]
    from shoir_enterprise_integration import _import_dataset

    upload = SimpleNamespace(name="a.csv", getvalue=lambda: raw)
    assert sum(len(frame) for frame in _import_dataset(upload)[0].values()) == 2


@pytest.mark.parametrize("raw", [b"M,E,Q\na,,1\nb,,2\n", b"Title\n\nM,Q\na,1\nb,(2)\n", b"A,B,A\n1,,x\n2,,y\n2,,y\n", b"M,Q\na,1\nM,Q\nb,2\n"])
def test_a_table_that_is_cleaned_already_gives_the_same_catalogue(raw):
    out = studio.process_uploaded_workbook(raw, "a.csv", make_files=False)
    catalog, tables = studio._excel_table_catalog(out["raw_sheets"])  # Without the cleaned sheets, each table is cleaned here.
    assert out["table_catalog"] == catalog and list(out["table_datasets"]) == list(tables)
    for name, frame in tables.items():
        pd.testing.assert_frame_equal(out["table_datasets"][name], frame)


def test_one_decimal_value_does_not_hide_the_numbers_of_people():
    for odd in (0.5, 12345.75, float("inf")):
        found = studio._privacy_scan({"S": pd.DataFrame({"Ref": [1012345678.0 + n for n in range(60)] + [odd]})})
        assert [row["Estimated matches"] for row in found] == [60], odd
    assert studio._privacy_scan({"S": pd.DataFrame({"Ref": ["1012345678.0"] * 5})})
    assert studio._privacy_scan({"S": pd.DataFrame({"Price": ["12345678.00"] * 5})}) == []
    csv = "Ref,Qty\n" + "".join(f"05{n:08d},1\n" for n in range(60)) + "0.5,1\n"
    assert [row["Field"] for row in studio.process_uploaded_workbook(csv.encode(), "a.csv", make_files=False)["privacy_scan"]] == ["Ref"]
