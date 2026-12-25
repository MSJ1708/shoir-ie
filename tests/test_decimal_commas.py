"""1,5 is one and a half and 1,250 is twelve hundred and fifty. No import may turn one into the other without a word."""
from __future__ import annotations

import io

import pandas as pd
import pytest

from shoir_numbers import plain_numbers

NAN = None


@pytest.mark.parametrize("written,meant", [
    (["1,5", "2,5", "3"], [1.5, 2.5, 3]),
    (["2,25", "-1,5"], [2.25, -1.5]),
    (["1.234,5", "2.500", "3,1"], [1234.5, 2500, 3.1]),       # points group, the comma is the decimal sign
    (["0,125", "0,250"], [0.125, 0.25]),                      # no number starts with a group "0"
    (["1,500", "2,25"], [1.5, 2.25]),                         # 2,25 decides how 1,500 is meant
    (["1,250", "2", "1,000,000"], [1250, 2, 1000000]),
    (["1,250.5", "7"], [1250.5, 7]),
    (["12,50,000"], [1250000]),                               # Indian grouping
    (["1,5", "2.5"], [NAN, 2.5]),                             # two ways of writing in one column: not guessed
    (["1,5", "1,250,000"], [NAN, NAN]),
    (["1,2,3"], [NAN]),
])
def test_how_a_column_is_read(written, meant):
    read = pd.to_numeric(plain_numbers(pd.Series(written)), errors="coerce")
    assert [None if pd.isna(v) else float(v) for v in read] == meant


def test_a_number_that_was_never_text_keeps_its_value():
    assert pd.to_numeric(plain_numbers(pd.Series([1.234, "1,5"], dtype=object))).tolist() == [1.234, 1.5]


CSV = "Machine;Hours;Load\nA;1,5;12,500\nB;2,5;13,250\nC;3,5;14,125\nD;4,5;15,750\n"


def test_the_workbook_studio_reads_and_reports_them():
    from shoir_excel_studio import clean_dataframe, import_notes
    cleaned, audit = clean_dataframe(pd.read_csv(io.StringIO(CSV), sep=";", dtype=str))
    assert cleaned["Hours"].tolist() == [1.5, 2.5, 3.5, 4.5]
    assert cleaned["Load"].tolist() == [12.5, 13.25, 14.125, 15.75], "the other column shows which country's numbers these are"
    assert any("'1,5' is 1.5" in note for note in import_notes(audit))


def test_the_other_importers_read_them():
    from research_statistics import coerce_numeric_columns
    from shoir_160 import clean_dataset
    from shoir_upgrade import excel_value
    table = pd.read_csv(io.StringIO(CSV), sep=";", dtype=str)
    assert clean_dataset(table)[0]["Load"].tolist() == [12.5, 13.25, 14.125, 15.75]
    assert excel_value(table)["Hours"].tolist() == [1.5, 2.5, 3.5, 4.5]
    assert coerce_numeric_columns(table)["Hours"].tolist() == [1.5, 2.5, 3.5, 4.5]


def test_codes_and_mixed_percentages_are_not_changed():
    from shoir_160 import clean_dataset
    table = clean_dataset(pd.DataFrame({"Code": ["001", "002"], "Share": ["45%", "7"], "Cost": ["$ (100)", "$ 250"]}))[0]
    assert table["Code"].tolist() == ["001", "002"]
    assert table["Share"].tolist() == ["45%", "7"], "45% among plain numbers can be 45 or 0.45"
    assert table["Cost"].tolist() == [-100, 250]


def test_an_error_in_the_sheet_is_reported():
    from shoir_excel_studio import clean_dataframe, import_notes
    _, audit = clean_dataframe(pd.DataFrame({"Yield": ["1", "2", "#DIV/0!", "4"]}))
    assert any("1 standard Excel error" in note for note in import_notes(audit))
