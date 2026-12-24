"""The Excel studio never judges readings of different machines together, and asks when it cannot tell them apart."""
import io

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_excel_studio as studio
from shoir_series_identity import choice_notes, identify, preview


def _two(heading="Rig", names=("A", "B"), n=24):
    """Two machines taking turns, near 20 and near 80. Pooled, no reading lies outside the fence, so a fault stays hidden."""
    rng = np.random.default_rng(7)
    i = np.arange(n)
    return pd.DataFrame({heading: [names[k % 2] for k in i], "Temp": np.where(i % 2 == 0, 20.0, 80.0) + rng.normal(0, 1, n)})


def _book(**sheets):
    out = io.BytesIO()
    with pd.ExcelWriter(out) as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)
    return out.getvalue()


def _issues(result, name):
    return [r for r in result["review_register"] if r["Issue"] == name]


@pytest.mark.parametrize("heading, names", [("Rig", ("A", "B")), ("Col 7", ("north", "south")), ("Col 9", (101, 102)), ("Build", ("v1", "v2")), ("Rig", ("A", None))])
def test_an_unknown_column_that_holds_the_readings_apart_is_asked_about(heading, names):
    split = identify(_two(heading, names))
    assert not split.columns and list(split.unsure) == ["Temp"]
    assert heading in split.unsure["Temp"][0]


def test_the_choice_is_what_makes_the_hidden_fault_visible():
    frame = _two()
    frame.loc[4, "Temp"] = 50.0  # Machine A runs near 20: 50 is a fault that lies between the two machines.
    result = studio.process_uploaded_workbook(_book(Log=frame), "log.xlsx")
    assert len(_issues(result, studio.SERIES_NOT_IDENTIFIED)) == 1
    assert not _issues(result, "Potential statistical outliers")
    assert next(r for r in result["field_intelligence"] if r["Field"] == "Temp")["Potential outliers"] is None
    studio._excel_set_series(result, "Log", ["Rig"])
    assert not _issues(result, studio.SERIES_NOT_IDENTIFIED)
    assert _issues(result, "Potential statistical outliers")[0]["Evidence"].startswith("1 value")
    assert result["profiles"]["Log"]["Potential outliers"] == 1
    studio._excel_set_series(result, "Log", [])
    assert not _issues(result, studio.SERIES_NOT_IDENTIFIED) and result["profiles"]["Log"]["Potential outliers"] == 0


def test_the_exported_workbook_says_what_was_not_checked():
    result = studio.process_uploaded_workbook(_book(Log=_two()), "log.xlsx")
    sheets = pd.read_excel(io.BytesIO(result["xlsx"]), sheet_name=None, header=None)
    assert any(studio.SERIES_NOT_IDENTIFIED in sheet.astype(str).to_numpy() for sheet in sheets.values())


def test_a_choice_belongs_to_its_sheet_and_ends_when_the_column_goes():
    result = studio.process_uploaded_workbook(_book(One=_two(), Two=_two()), "log.xlsx")
    studio._excel_set_series(result, "One", ["Rig"])
    assert [r["Sheet"] for r in _issues(result, studio.SERIES_NOT_IDENTIFIED)] == ["Two"]
    result["cleaned_sheets"]["One"] = result["cleaned_sheets"]["One"].rename(columns={"Rig": "Line X"})
    studio._excel_refresh_governance(result)
    assert _issues(result, "Series choice no longer fits")
    assert {r["Sheet"] for r in _issues(result, studio.SERIES_NOT_IDENTIFIED)} == {"One", "Two"}


def test_an_unlisted_column_within_a_named_machine_is_asked_about():
    frame = pd.concat([_two().assign(Machine="M1"), _two().assign(Machine="M2")], ignore_index=True)
    split = identify(frame)
    assert split.columns == ("Machine",) and list(split.unsure) == ["Temp"]


@pytest.mark.parametrize("frame", [
    pd.DataFrame({"Rig": ["A", "B"] * 12, "Temp": np.random.default_rng(1).normal(20, 1, 24)}),
    pd.DataFrame({"Month": ["Jan", "Feb", "Mar"] * 8, "Temp": [1.0, 50.0, 99.0] * 8}),
    pd.DataFrame({"Year": np.repeat([2023, 2024, 2025], 8), "Temp": np.arange(24.0)}),
    pd.DataFrame({"Note": [f"entry {i}" for i in range(24)], "Temp": np.arange(24.0)}),
    pd.DataFrame({"Temp": np.arange(24.0)}),
    pd.DataFrame({"Rig": ["A"], "Temp": [1.0]}),
    pd.DataFrame(),
])
def test_no_question_without_a_reason(frame):
    assert not identify(frame).unsure


def test_machines_that_take_turns_are_seen_in_a_table_too_large_to_read_whole():
    assert list(identify(_two(n=12_000)).unsure) == ["Temp"]


def test_the_preview_counts_rows_and_readings_and_the_notes_name_the_problems():
    frame = pd.DataFrame({
        "Rig": ["Pump A"] * 9 + ["pump a "] * 3 + ["B"] * 5 + [None] * 2,
        "When": pd.to_datetime(["2026-01-01"] * 2 + [f"2026-01-{d:02d}" for d in range(2, 19)]),
        "Temp": [float(i) for i in range(16)] + [np.nan] * 3,
    })
    groups = preview(frame, ["Rig"]).set_index("Series")
    assert list(groups["Rows"]) == [12, 5, 2] and list(groups["Temp: readings"]) == [12, 4, 0]
    notes = " ".join(choice_notes(frame, ["Rig"]))
    assert "2 row(s) have no Rig" in notes and "read as one Rig" in notes
    assert "2 of 3 series have fewer than 8 readings" in notes and "1 row(s) repeat a series at the same When" in notes


def _screen():
    import streamlit as st
    import shoir_excel_studio as studio
    result = st.session_state["excel_studio_result"]
    studio._excel_series_panel(result, lambda sheet, columns: studio._excel_set_series(result, sheet, columns))


def test_on_the_screen_the_groups_are_shown_before_the_choice_is_applied():
    at = AppTest.from_function(_screen, default_timeout=60)
    at.session_state["excel_studio_result"] = studio.process_uploaded_workbook(_book(Log=_two()), "log.xlsx")
    at.run()
    assert not at.exception and any("not checked" in w.value for w in at.warning)
    at.multiselect[0].set_value(["Rig"]).run()
    assert not at.exception and list(at.dataframe[0].value["Rows"]) == [12, 12]
    assert at.session_state["excel_studio_result"].get("series_choice") is None  # Looking is not deciding.
    at.button[0].click().run()
    assert not at.exception and not at.warning and at.success[0].value == "This choice is in use."
    assert at.session_state["excel_studio_result"]["series_choice"] == {"Log": ["Rig"]}


def _live_page():
    import streamlit as st
    import shoir_excel_runtime as runtime
    st.file_uploader = lambda *a, **k: None  # The file was imported on an earlier run.
    runtime.render_excel_intelligence_safe("Enterprise Plus", "someone")


def test_the_screen_that_the_app_opens_asks_and_uses_the_answer():
    import shoir_excel_runtime as runtime
    frame = _two()
    frame.loc[4, "Temp"] = 50.0
    result = runtime.process_fast(_book(Log=frame), "log.xlsx")
    runtime.prepare_exports(result)
    at = AppTest.from_function(_live_page, default_timeout=60)
    at.session_state["excel_studio_safe_result"] = result
    at.run()
    assert not at.exception and any("not checked" in w.value for w in at.warning)
    next(m for m in at.multiselect if m.label.startswith("Columns that name")).set_value(["Rig"]).run()
    next(b for b in at.button if b.label == "Compare each Rig on its own").click().run()
    after = at.session_state["excel_studio_safe_result"]
    assert not at.exception and not _issues(after, studio.SERIES_NOT_IDENTIFIED)
    assert _issues(after, "Potential statistical outliers")[0]["Evidence"].startswith("1 value")
    assert after["xlsx"] is None and after["bundle"] is None  # The download was made before the choice.


def test_a_damaged_workbook_is_explained_on_the_live_path():
    from shoir_excel_runtime import process_fast
    with pytest.raises(ValueError, match="damaged.*save a copy as .xlsx"):
        process_fast(b"not a workbook", "log.xlsx")


def test_dates_written_as_text_place_readings_in_time_and_name_nothing():
    days = np.repeat([f"2026-01-{d:02d}" for d in range(1, 9)], 4)
    frame = pd.DataFrame({"Taken": days, "Line X": ["A-12", "A-13"] * 16, "Temp": np.repeat(np.arange(8) * 10.0 + 0.5, 4)})
    from shoir_series_identity import name_columns
    assert name_columns(frame) == ["Line X"] and not identify(frame).unsure
