"""Cleaning an imported table loses no observation without saying so."""
from __future__ import annotations

import io

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_excel_runtime as runtime
import shoir_excel_studio as studio
import shoir_facility_layout as facility
from shoir_160 import clean_dataset
from shoir_upgrade import apply_excel_function, clean_dataframe as clean_in_panel

LIVES = pd.DataFrame({"Hours": [150.0, 230.0, 700.0, 700.0], "Failed": [True, True, False, False]})


def _csv(table: pd.DataFrame) -> bytes:
    return table.to_csv(index=False).encode()


def _forty(last: str, value=str, column="Reading") -> pd.DataFrame:
    return pd.DataFrame({"Unit": [f"U{i}" for i in range(40)], column: [value(i + 1) for i in range(39)] + [last]})


def test_two_units_stopped_at_the_same_hour_stay_two_units():
    full = studio.process_uploaded_workbook(_csv(LIVES), "lives.csv")
    fast = runtime.process_fast(_csv(LIVES), "lives.csv")
    for result in (full, fast):
        assert next(iter(result["cleaned_sheets"].values()))["Hours"].tolist() == [150, 230, 700, 700]
        notes = studio.import_notes(next(iter(result["audits"].values())))
        assert len(notes) == 1 and notes[0].startswith("1 row(s) repeat")
        assert any(item["Issue"] == "Duplicate rows detected" for item in result["review_register"])
    assert len(clean_in_panel(LIVES)[0]) == 4 and len(clean_dataset(LIVES)[0]) == 4


def test_repeated_rows_go_when_the_user_asks():
    assert len(clean_dataset(LIVES, remove_repeats=True)[0]) == 3
    assert len(apply_excel_function(LIVES, "REMOVE DUPLICATES")[0]) == 3


@pytest.mark.parametrize("table,last", [
    (_forty("12 h"), "12 h"),
    (_forty("see note", lambda i: f"{i}%"), "see note"),
    (_forty("end of June", lambda i: f"2026-01-{1 + i % 28:02d}", "Date"), "end of June"),
])
def test_a_value_that_could_not_be_read_is_named(table, last):
    for result in (studio.process_uploaded_workbook(_csv(table), "r.csv"), runtime.process_fast(_csv(table), "r.csv")):
        assert pd.isna(next(iter(result["cleaned_sheets"].values())).iloc[39, 1])
        notes = studio.import_notes(next(iter(result["audits"].values())))
        assert notes == [f"{table.columns[1]}: 1 value(s) could not be read like the rest of the column and are now blank: '{last}' in data row 40."]


def test_cells_that_were_empty_or_marked_missing_are_not_called_unreadable():
    for last in ("", "N/A"):
        result = studio.process_uploaded_workbook(_csv(_forty(last)), "r.csv")
        assert studio.import_notes(next(iter(result["audits"].values()))) == []


def test_amounts_in_brackets_are_negative_and_not_lost():
    cleaned, _ = clean_dataset(pd.DataFrame({"Cost": ["$1,200", "(100)", "$(2,500.50)", ""]}))
    assert cleaned["Cost"].tolist()[:3] == [1200, -100, -2500.5] and pd.isna(cleaned["Cost"][3])


def test_the_operating_system_cleaning_names_what_it_could_not_read():
    cleaned, audit = clean_dataset(pd.DataFrame({"Cost": [str(i) for i in range(1, 60)] + ["to follow"]}))
    assert pd.isna(cleaned["Cost"].iloc[59])
    assert [step["rule"] for step in audit if step["action"] == "Values left blank in Cost"] == ["could not be read as numbers: 'to follow' in data row 60"]


def test_a_facility_file_with_an_unreadable_distance_is_refused():
    flows = pd.DataFrame({"From_ID": [f"A{i}" for i in range(40)], "To_ID": ["B"] * 40, "Loads_Day": range(1, 41), "Distance_M": [str(i + 1) for i in range(39)] + ["30 m"]})
    upload = type("Upload", (), {"name": "flows.csv", "getvalue": lambda self: _csv(flows)})()
    with pytest.raises(ValueError, match="'30 m' in data row 40"):
        facility._file_to_frames(upload)


def test_a_table_cleaned_by_an_earlier_version_says_that_rows_were_removed():
    old = [{"Action": "Remove duplicate rows", "Details": "Removed 2 exact duplicate row(s)."}]
    assert studio.import_notes(old)[0].startswith("Removed 2 exact duplicate row(s).") and "import the file again" in studio.import_notes(old)[0]


def _panel():
    import streamlit as st
    from shoir_module_parity import render_universal_module_parity
    st.session_state.setdefault("current_user", "synthetic-user")
    render_universal_module_parity("Inventory Simulation", phase="prepare")


def test_the_data_panel_shows_the_notice_and_removes_repeats_only_on_request():
    from shoir_module_parity import module_token, parity_keys
    token, data = module_token("Inventory Simulation"), parity_keys("Inventory Simulation")["data"]
    table = pd.concat([_forty("12 h"), _forty("12 h").head(1)], ignore_index=True)
    at = AppTest.from_function(_panel, default_timeout=60).run()
    at.file_uploader(key=f"module_parity_upload_{token}").upload("r.csv", _csv(table), "text/csv").run()
    assert not at.exception and len(at.session_state[data]) == 41
    shown = " ".join(w.value for w in at.warning)
    assert "'12 h' in data row 40" in shown and "1 row(s) repeat" in shown
    at.button(key=f"module_parity_clean_{token}").click().run()
    assert len(at.session_state[data]) == 41
    at.button(key=f"module_parity_clean_repeats_{token}").click().run()
    assert not at.exception and len(at.session_state[data]) == 40
    at.run()
    assert len(at.session_state[data]) == 40
