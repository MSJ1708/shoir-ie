"""1,5 is one and a half and 1,250 is twelve hundred and fifty. No import may turn one into the other without a word."""
from __future__ import annotations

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


# (columns of one file, how each is to be read; text means left as it was)
FILES = [
    # 1.250 beside 1,5: the column with 20.5 shows that points are decimal signs here.
    ({"Hours": ["1,5", "2,5", "3,5"], "Weight": ["1.250", "2.500", "3.125"], "Temp": ["20.5", "21.25", "19.75"]},
     {"Hours": [1.5, 2.5, 3.5], "Weight": [1.25, 2.5, 3.125], "Temp": [20.5, 21.25, 19.75]}),
    # Nothing shows what the point means: 1250 or 1.25.
    ({"Hours": ["1,5", "2,5", "3,5"], "Weight": ["1.250", "2.500", "3.125"]},
     {"Hours": [1.5, 2.5, 3.5], "Weight": ["1.250", "2.500", "3.125"]}),
    # 12,500 can be 12500 or 12.5 here. It is not guessed.
    ({"Hours": ["1,5", "2,5", "3,5"], "Load": ["12,500", "13,250", "14,125"]},
     {"Hours": [1.5, 2.5, 3.5], "Load": ["12,500", "13,250", "14,125"]}),
    # 1,250,000 can only be grouped, whatever the other column holds.
    ({"Score": ["1,5", "2,5", "3,5"], "Revenue": ["1,250,000", "13,250", "9,800"]},
     {"Score": [1.5, 2.5, 3.5], "Revenue": [1250000, 13250, 9800]}),
    ({"Cost": ["1,250.50", "2,000", "3,100"], "Bins": ["12,500", "13,250", "14,125"]},
     {"Cost": [1250.5, 2000, 3100], "Bins": [12500, 13250, 14125]}),
    # In W the comma says that 1.250 is 1250, in T the point is a decimal sign. W is not guessed.
    ({"W": ["1.250", "2,5", "3.125", "4,5"], "T": ["20.5", "21.5", "22.5", "23.5"]},
     {"W": ["1.250", "2,5", "3.125", "4,5"], "T": [20.5, 21.5, 22.5, 23.5]}),
    # One odd entry in a column of decimal points: the column stays as it was, nothing is blanked.
    ({"Rate": ["2.5"] * 19 + ["1,5"]}, {"Rate": ["2.5"] * 19 + ["1,5"]}),
]


def _studio(table):
    from shoir_excel_studio import clean_dataframe
    return clean_dataframe(table)[0]


def _operating_system(table):
    from shoir_160 import clean_dataset
    return clean_dataset(table)[0]


def _copilot(table):
    from shoir_upgrade import clean_dataframe
    return clean_dataframe(table)[0]


def _research(table):
    from research_statistics import coerce_numeric_columns
    return coerce_numeric_columns(table)


@pytest.mark.parametrize("read", [_studio, _operating_system, _copilot, _research])
@pytest.mark.parametrize("columns,meant", FILES)
def test_every_importer_reads_a_file_in_the_same_way(read, columns, meant):
    result = read(pd.DataFrame(columns))
    assert {name: result[name].tolist() for name in meant} == meant


def test_the_user_is_told_how_commas_were_read():
    from shoir_excel_studio import clean_dataframe, import_notes
    def notes(columns):
        return " ".join(import_notes(clean_dataframe(pd.DataFrame(columns))[1]))
    unclear = notes(FILES[2][0])
    assert "'1,5' is 1.5" in unclear and "Load: '12,500' can be read in two ways" in unclear
    assert "'1.250' can be read in two ways" in notes(FILES[1][0])
    assert "'1,250' in Units is 1250" in notes({"Units": ["1,250", "2,500", "3,125"]})
    assert notes({"Cost": ["1,250.50", "2,000.00", "3,100.75"]}) == ""  # It has one meaning only.


@pytest.mark.parametrize("amounts", [["SAR 1,250", "SAR 2,500", "SAR 3,125"], ["(1,250)", "(2,500)", "3,125"], [10, 20, "1,250"]])
def test_doubtful_amounts_with_a_currency_a_bracket_or_among_numbers_stay_text(amounts):
    from shoir_160 import clean_dataset
    table, audit = clean_dataset(pd.DataFrame({"Hours": ["1,5", "2,5", "3,5"], "Amount": pd.Series(amounts, dtype=object)}))
    assert table["Hours"].tolist() == [1.5, 2.5, 3.5]
    assert [str(v) for v in table["Amount"]] == [str(v) for v in amounts]
    assert any("Amount" in step["rule"] and "two ways" in step["rule"] for step in audit if "rule" in step)


def test_nothing_is_said_about_a_reading_that_did_not_happen():
    from research_statistics import coerce_numeric_columns
    from shoir_upgrade import clean_dataframe
    table = pd.DataFrame({"Price": ["$1,5", "$2,5", "$3,5"]})
    assert clean_dataframe(table)[0]["Price"].tolist() == ["$1,5", "$2,5", "$3,5"]
    assert not any(step["function"] == "COMMAS" for step in clean_dataframe(table)[1])
    assert coerce_numeric_columns(table).attrs["comma_notes"] == []


def test_research_data_names_what_it_leaves_blank():
    from research_statistics import coerce_numeric_columns
    result = coerce_numeric_columns(pd.DataFrame({"Hours": ["1"] * 9 + ["about 7"]}))
    assert pd.isna(result["Hours"].iloc[9])
    assert any("'about 7'" in note for note in result.attrs["comma_notes"])


def test_columns_with_the_same_name_are_read():
    from research_statistics import coerce_numeric_columns
    from shoir_upgrade import clean_dataframe
    table = pd.DataFrame([["1,5", "7"], ["2,5", "8"]], columns=["Hours", "Hours"])
    assert clean_dataframe(table)[0]["Hours (2)"].tolist() == [7, 8]
    assert coerce_numeric_columns(table).iloc[:, 0].tolist() == [1.5, 2.5]


def test_the_other_importers_tell_it_too():
    from research_statistics import read_research_upload
    from shoir_160 import clean_dataset
    from shoir_upgrade import clean_dataframe
    table = pd.DataFrame(FILES[2][0])
    assert any("two ways" in step["rule"] for step in clean_dataset(table)[1])
    assert any("two ways" in step["details"] for step in clean_dataframe(table)[1])
    upload = "Group;Hours\nA;1\n".replace(";", ",").encode() + b'B,"2,5"\nC,"3,5"\n'
    assert any("'2,5' is 2.5" in note for note in read_research_upload(upload, "t.csv")[0].attrs["comma_notes"])


def test_rows_for_a_tool_are_read_by_column_and_refused_when_unclear():
    from shoir_tool_file_intake import map_uploaded_table
    target = {"format": "csv_numbers"}
    assert map_uploaded_table(pd.DataFrame({"T": ["1,500", "2,25", "3,125"]}), target, {"value": "T"}) == "1.5, 2.25, 3.125"
    assert map_uploaded_table(pd.DataFrame({"T": ["1,500", "2,000,000"]}), target, {"value": "T"}) == "1500, 2000000"
    with pytest.raises(ValueError, match="Row 1: '12,500' in 'Load' can be read in two ways"):
        map_uploaded_table(pd.DataFrame(FILES[2][0]), target, {"value": "Load"})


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


@pytest.mark.parametrize("first, rest, number", [("about 1,5", "2,5", 2.5), ("1,250 pcs", "1,250", 1250), ("1,250-", "1,250", 1250), ("\u22121,5", "2,5", 2.5)])
def test_an_entry_that_is_no_number_never_stops_an_import(first, rest, number):
    """The note took the first entry with a comma as its example and failed on it, and the whole file with it."""
    from research_statistics import coerce_numeric_columns
    from shoir_160 import clean_dataset
    from shoir_excel_studio import process_uploaded_workbook
    from shoir_upgrade import auto_clean_dataframe
    entries = [first] + [rest] * 59
    file = ("Machine;Hours\n" + "".join(f"M;{entry}\n" for entry in entries)).encode()
    studio = next(iter(process_uploaded_workbook(file, "t.csv")["cleaned_sheets"].values())).iloc[:, 1]
    table = pd.DataFrame({"Hours": entries})
    # This one converts only columns that are numbers throughout, so nothing is changed.
    assert auto_clean_dataframe(table)[0]["Hours"].tolist() == entries
    for read in (studio, clean_dataset(table)[0]["Hours"], coerce_numeric_columns(table)["Hours"]):
        assert read.iloc[1:].tolist() == [number] * 59
        assert pd.isna(read.iloc[0]), "blank, never guessed"


@pytest.mark.parametrize("first, rest, meant, number", [
    ("- 1,5", "2,5", -1.5, 2.5), ("-$ 1,5", "2,5", -1.5, 2.5), ("$ - 1,5", "2,5", -1.5, 2.5), ("+ 1,5", "2,5", 1.5, 2.5),
    ("-$ 1,250", "1,250", -1250, 1250), ("- 1.250", "2,5", -1250, 2.5),
])
def test_a_space_after_the_sign_is_part_of_the_number(first, rest, meant, number):
    from research_statistics import coerce_numeric_columns
    from shoir_160 import clean_dataset
    from shoir_excel_studio import process_uploaded_workbook
    entries = [first] + [rest] * 59
    file = ("Machine;Hours\n" + "".join(f"M;{entry}\n" for entry in entries)).encode()
    studio = next(iter(process_uploaded_workbook(file, "t.csv")["cleaned_sheets"].values())).iloc[:, 1]
    table = pd.DataFrame({"Hours": entries})
    reads = [studio, clean_dataset(table)[0]["Hours"]]
    if "$" not in first:  # Research data keeps currency signs as text, so that entry is blank there.
        reads.append(coerce_numeric_columns(table)["Hours"])
    for read in reads:
        assert read.tolist() == [meant] + [number] * 59


def test_a_number_cell_does_not_say_how_the_texts_beside_it_are_written():
    """12.5 is a number cell of the sheet. Only the text "12.5" would show that this file writes decimal points."""
    from shoir_160 import clean_dataset
    amounts = [12.5, 300, "1,250"]
    table, audit = clean_dataset(pd.DataFrame({"Hours": ["1,5", "2,5", "3,5"], "Amount": pd.Series(amounts, dtype=object)}))
    assert [str(v) for v in table["Amount"]] == ["12.5", "300", "1,250"]
    assert any("Amount" in step.get("rule", "") and "two ways" in step["rule"] for step in audit)


@pytest.mark.parametrize("entries", [["- 001", "- 002", "- 003"], ["- 1", "- 2", "- 3"], ["+ 966501234567", "+ 966501234568", "+ 966501234569"]])
def test_codes_lists_and_phone_numbers_with_a_sign_and_a_space_stay_text(entries):
    from research_statistics import coerce_numeric_columns
    from shoir_160 import clean_dataset
    from shoir_excel_studio import process_uploaded_workbook
    file = ("Machine;Ref\n" + "".join(f"M;{entry}\n" for entry in entries)).encode()
    studio = next(iter(process_uploaded_workbook(file, "t.csv")["cleaned_sheets"].values()))["Ref"]
    table = pd.DataFrame({"Ref": entries})
    for read in (studio, clean_dataset(table)[0]["Ref"], coerce_numeric_columns(table)["Ref"]):
        assert read.tolist() == entries
