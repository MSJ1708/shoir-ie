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
    studio._excel_series_panel(result, lambda sheet, columns, confirmed: studio._excel_set_series(result, sheet, columns, confirmed))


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
    # Temp can be picked: decimals that come back may be codes ("3.1", "3.2"). The dates may not.
    assert name_columns(frame) == ["Line X", "Temp"] and not identify(frame).unsure


def _levels(names, level, seed=0):
    """One reading for each name in turn, at the level of that machine, with a scatter of 1."""
    return pd.DataFrame({"Rig": names, "Temp": np.array([level[n] for n in names]) + np.random.default_rng(seed).normal(0, 1, len(names))})


@pytest.mark.parametrize("few, many", [(20, 20), (12, 28), (8, 32), (4, 36)])
@pytest.mark.parametrize("a, b", [("A", "B"), (101, 102)])
def test_a_machine_with_few_of_the_rows_is_still_seen(few, many, a, b):
    assert list(identify(_levels([a] * many + [b] * few, {a: 20, b: 80})).unsure) == ["Temp"]


@pytest.mark.parametrize("machines", [3, 5, 10, 30])
@pytest.mark.parametrize("name", ["R{}", None])
def test_one_machine_that_differs_from_the_others_is_seen(machines, name):
    names = [name.format(i) if name else i for i in range(1, machines + 1)]
    assert list(identify(_levels(names * 8, {n: 80 if n == names[1] else 20 for n in names})).unsure) == ["Temp"]


@pytest.mark.parametrize("pair", [
    (2001, 2002), (True, False), (1.1, 1.2), ("May", "June"), ("Q1", "Q2"), ("12-01", "12-02"), ("1/1", "1/2"), ("2024-01", "2024-02"), ("01:01", "01:02"),
])
def test_names_that_look_like_years_months_dates_or_numbers_are_seen_and_offered(pair):
    from shoir_series_identity import name_columns
    frame = _levels(list(pair) * 20, {pair[0]: 20, pair[1]: 80})
    assert list(identify(frame).unsure) == ["Temp"] and "Rig" in name_columns(frame)


def test_the_column_is_found_behind_many_others():
    rng = np.random.default_rng(1)
    counts = pd.DataFrame({f"Count {i}": rng.integers(0, 30, 80) for i in range(40)})
    assert "Temp" in identify(pd.concat([counts, _two(n=80)], axis=1)).unsure


@pytest.mark.parametrize("machines", [60, 600])
def test_many_machines_are_compared_and_not_skipped(machines):
    names = [f"n{i}" for i in range(machines)] if machines == 600 else list(range(machines))
    assert list(identify(_levels(names * 8, {n: 20 + 60 * (i % 2) for i, n in enumerate(names)})).unsure) == ["Temp"]


def test_two_rigs_of_the_twenty_eighth_machine_are_seen():
    frame = pd.DataFrame({"Machine": np.repeat([f"M{i}" for i in range(30)], 10), "Rig": ["A", "B"] * 150, "Temp": np.random.default_rng(1).normal(0, 1, 300)})
    assert not identify(frame).unsure
    frame.loc[(frame["Machine"] == "M27") & (frame["Rig"] == "B"), "Temp"] += 60
    assert list(identify(frame).unsure) == ["Temp"]


def test_machines_with_the_same_level_and_another_spread_are_seen():
    rng = np.random.default_rng(4)
    frame = pd.DataFrame({"Rig": ["A", "B"] * 40, "Temp": 50 + rng.normal(0, 1, 80) * np.tile([1, 30], 40)})
    assert list(identify(frame).unsure) == ["Temp"]


def test_random_tables_are_seldom_asked_about():
    asked = 0
    for seed in range(60):
        rng = np.random.default_rng(seed)
        n = int(rng.choice([8, 12, 30, 100]))
        table = {f"text {i}": rng.choice(list("abcde"), n) for i in range(6)} | {f"number {i}": rng.normal(0, 1, n) for i in range(6)}
        asked += bool(identify(pd.DataFrame(table)).unsure)
    assert asked <= 3  # 5 in 100 is what the test allows; a detector that asks about chance would ask far more often.


def _crews():
    return _two(n=48).assign(Crew=np.random.default_rng(5).choice(["x", "y"], 48))


def test_a_choice_that_does_not_help_leaves_the_question_open_until_the_groups_are_confirmed():
    import shoir_excel_runtime as runtime
    result = runtime.process_fast(_book(Log=_crews()), "log.xlsx")
    runtime.set_series(result, "Log", ["Crew"])
    assert _issues(result, studio.SERIES_NOT_IDENTIFIED)
    runtime.set_series(result, "Log", ["Crew"], True)
    assert not _issues(result, studio.SERIES_NOT_IDENTIFIED)


def test_on_the_screen_an_unhelpful_choice_is_not_reported_as_settled():
    at = AppTest.from_function(_screen, default_timeout=60)
    at.session_state["excel_studio_result"] = studio.process_uploaded_workbook(_book(Log=_crews()), "log.xlsx")
    at.run()
    at.multiselect[0].set_value(["Crew"]).run()
    at.button[0].click().run()
    assert not at.exception and not at.success and any("Rig" in w.value for w in at.warning)
    at.checkbox[0].check().run()
    at.button[0].click().run()
    assert not at.exception and at.success[0].value == "This choice is in use."


@pytest.mark.parametrize("columns, words", [(["Rig"], "each Rig on its own"), ([], "one series (your choice)")])
def test_the_workbook_says_how_the_readings_were_compared(columns, words):
    import shoir_excel_runtime as runtime
    result = runtime.process_fast(_book(Log=_two()), "log.xlsx")
    runtime.set_series(result, "Log", columns)
    runtime.prepare_exports(result)
    cells = " ".join(str(v) for sheet in pd.read_excel(io.BytesIO(result["xlsx"]), sheet_name=None, header=None).values() for v in sheet.to_numpy().ravel())
    assert f"Outliers compared as: {words}" in cells


def test_a_result_saved_under_earlier_rules_is_checked_again():
    import shoir_excel_runtime as runtime
    result = runtime.process_fast(_book(Log=_two()), "log.xlsx")
    for key in ("series_split", "series_rules"):
        result.pop(key)
    result["review_register"] = [{"Severity": "Low", "Sheet": "Log", "Field": "Temp", "Issue": "Potential statistical outliers", "Evidence": "12 values"}]
    result["xlsx"] = result["bundle"] = b"old"
    at = AppTest.from_function(_live_page, default_timeout=60)
    at.session_state["excel_studio_safe_result"] = result
    at.run()
    after = at.session_state["excel_studio_safe_result"]
    assert not at.exception and any("checked again" in i.value for i in at.info)
    assert _issues(after, studio.SERIES_NOT_IDENTIFIED) and not _issues(after, "Potential statistical outliers") and after["xlsx"] is None
    at.run()
    assert not any("checked again" in i.value for i in at.info)


@pytest.mark.parametrize("raw, words", [(b"", "empty"), (b"\n\n", "no table"), (b'a,b\n1,"2\n3,4\n', "quotation mark")])
def test_a_text_file_that_cannot_be_read_is_explained_in_plain_words(raw, words):
    import shoir_excel_runtime as runtime
    with pytest.raises(ValueError, match=words) as caught:
        runtime.process_fast(raw, "log.csv")
    assert "tokeniz" not in str(caught.value) and "parse" not in str(caught.value)


def test_a_constant_column_of_whole_numbers_with_blanks_does_not_stop_the_studio():
    rows = studio._excel_profile_enrichment(pd.DataFrame({"Count": pd.array([5, 5, 5, None, 5], dtype="Int64")}), "Log")
    assert pd.isna(rows[0]["Skewness"]) and rows[0]["Mean"] == 5.0  # A constant has no skewness.


def test_one_of_ten_machines_four_sigma_away_is_seen():
    # The gap is too small to be called wide and the ten names together explain little: only the comparison of one machine with the rest sees it.
    names = [f"R{i}" for i in range(10)]
    assert list(identify(_levels(names * 25, {n: 24 if n == "R3" else 20 for n in names})).unsure) == ["Temp"]


def test_a_real_but_small_difference_between_crews_is_not_asked_about():
    # Half a standard deviation in 2,000 rows is certain, but the readings overlap: judging them together hides nothing.
    assert not identify(_levels(["day", "night"] * 1000, {"day": 20.0, "night": 20.5})).unsure


def test_codes_above_2100_are_not_years_even_under_a_heading_that_speaks_of_time():
    frame = _levels([5001, 5002] * 20, {5001: 20, 5002: 80}).rename(columns={"Rig": "Period press"})
    assert list(identify(frame).unsure) == ["Temp"]


def test_the_workbook_keeps_both_lines_when_a_sheet_has_review_items():
    import shoir_excel_runtime as runtime
    result = runtime.process_fast(_book(Log=_two()), "log.xlsx")
    runtime.prepare_exports(result)
    sheets = pd.read_excel(io.BytesIO(result["xlsx"]), sheet_name=None, header=None)
    lines = [str(sheet.iloc[3, 0]) for sheet in sheets.values() if len(sheet) > 3]
    line = next(text for text in lines if text.startswith("Outliers compared as"))
    assert "Not checked in 1 column(s)" in line and "Review flags: 1" in line


@pytest.mark.parametrize("cell", [["x", 1], {"a": 1}])
def test_lists_and_records_in_cells_do_not_stop_the_check(cell):
    from shoir_series_identity import fenced_outliers
    frame = _two()
    frame["Extra"] = [cell if i % 2 else None for i in range(len(frame))]
    assert list(identify(frame).unsure) == ["Temp"] and list(fenced_outliers(frame)[1]) == ["Temp"]


@pytest.mark.parametrize("pair", [("01-02-03", "01-02-04"), ("10-20-300", "10-20-400"), ("1.2.30", "1.2.40"), ("99-99-9999", "99-98-9999")])
def test_places_in_a_store_are_not_taken_for_dates(pair):
    from shoir_series_identity import name_columns
    frame = _levels(list(pair) * 20, {pair[0]: 20, pair[1]: 80}).rename(columns={"Rig": "Slot"})
    assert list(identify(frame).unsure) == ["Temp"] and "Slot" in name_columns(frame)


@pytest.mark.parametrize("gap, many, few", [(6, 30, 4), (6, 36, 3)])
def test_a_clear_gap_is_seen_in_a_wide_table(gap, many, few):
    rng = np.random.default_rng(4)
    counts = pd.DataFrame({f"Count {i}": rng.integers(0, 9, many + few) for i in range(45)})
    frame = pd.concat([counts, _levels(["A"] * many + ["B"] * few, {"A": 20, "B": 20 + gap}, seed=4)], axis=1)
    assert "Temp" in identify(frame).unsure


def test_a_machine_that_overlaps_the_others_a_little_is_seen():
    # B is two standard deviations higher: about 92 of 100 pairs are in order (Cliff's delta near 0.85), and a tenth of the rows are B's.
    assert list(identify(_levels(["A"] * 360 + ["B"] * 40, {"A": 20, "B": 22}, seed=1)).unsure) == ["Temp"]


def _with_faults():
    values = 60 + np.random.default_rng(2).normal(0, 1, 120)
    values[[10, 50, 90]] = [95.0, 97.0, 99.0]
    return pd.DataFrame({"Temp": values})


@pytest.mark.parametrize("mark, usual", [(True, False), ("Fail", "Pass"), (1, 0), ("bearing hot", None)])
def test_a_mark_on_the_faults_does_not_switch_off_the_check_for_them(mark, usual):
    from shoir_series_identity import fenced_outliers
    frame = _with_faults()
    frame["Alarm"] = [mark if v > 90 else usual for v in frame["Temp"]]
    split = identify(frame)
    assert not split.unsure and "Alarm" in split.flags["Temp"][0]
    # The three faults are outliers by a direct calculation too, whatever else random noise puts outside the fence.
    q1, q3 = np.percentile(frame["Temp"], [25, 75])
    direct = int(((frame["Temp"] < q1 - 1.5 * (q3 - q1)) | (frame["Temp"] > q3 + 1.5 * (q3 - q1))).sum())
    assert direct >= 3 and fenced_outliers(frame)[0]["Temp"] == direct


@pytest.mark.parametrize("heading, values", [("Month", range(1, 13)), ("Hour", range(24)), ("Week number", range(1, 13)), ("Week", [f"2026-W{i:02d}" for i in range(1, 13)]), ("Month", ["Apr 2025", "May 2025", "Jun 2025"])])
def test_parts_of_the_calendar_are_not_asked_about(heading, values):
    values = list(values)
    frame = _levels(values * 12, {v: 10.0 * i for i, v in enumerate(values)}).rename(columns={"Rig": heading})
    assert not identify(frame).unsure


def test_a_result_with_a_sheet_that_is_missing_is_still_checked_again():
    import shoir_excel_runtime as runtime
    result = runtime.process_fast(_book(Log=_two()), "log.xlsx")
    result["cleaned_sheets"]["Lost"] = None
    del result["series_rules"]
    assert runtime.check_by_current_rules(result) and _issues(result, studio.SERIES_NOT_IDENTIFIED)


def test_one_name_that_looks_like_a_date_does_not_hide_the_column():
    frame = _levels(["2026-01-31", "Pump A"] * 20, {"2026-01-31": 20, "Pump A": 80})
    assert list(identify(frame).unsure) == ["Temp"]


def test_a_count_that_goes_with_the_reading_is_not_asked_about():
    # The energy of a run rises with the pieces made (correlation about 0.7), as it does on one machine.
    rng = np.random.default_rng(8)
    pieces = rng.integers(1, 9, 300)
    assert not identify(pd.DataFrame({"Pieces": pieces, "Energy": pieces + rng.normal(0, 2.3, 300)})).unsure


@pytest.mark.parametrize("heading, dates", [("Inspection date", ["01/01/26", "02/02/26", "03/03/26"]), ("Production month", ["2024-01", "2024-02", "2024-03"])])
def test_short_dates_under_a_heading_that_says_so_are_not_asked_about(heading, dates):
    frame = _levels(dates * 20, {d: 20.0 * i for i, d in enumerate(dates)}).rename(columns={"Rig": heading})
    assert not identify(frame).unsure
    assert identify(frame.rename(columns={heading: "Slot"})).unsure  # Elsewhere such text can be a code.


def test_a_result_checked_by_the_rules_of_the_last_release_is_checked_again():
    import shoir_excel_runtime as runtime
    result = runtime.process_fast(_book(Log=_two()), "log.xlsx")
    result["series_rules"] = 2
    assert runtime.check_by_current_rules(result) and not runtime.check_by_current_rules(result)


@pytest.mark.parametrize("heading, few, usual", [("Result", "Fail", "Pass"), ("Alarm", "Yes", "No"), ("Remark", "Line B", None)])
def test_a_mark_on_more_than_a_tenth_of_the_rows_is_asked_about(heading, few, usual):
    frame = _levels(["A", "A", "A", "B"] * 10, {"A": 20, "B": 80}).rename(columns={"Rig": heading})
    frame[heading] = [few if n == "B" else usual for n in frame[heading]]
    assert list(identify(frame).unsure) == ["Temp"]


@pytest.mark.parametrize("heading, rows, usual_ones, asked", [
    ("Remark", 5, 0, False),  # Five hot readings with a remark: found as outliers, and the remark is named.
    ("Remark", 10, 0, True),  # Enough readings to be a machine of its own.
    ("Remark", 7, 1, True),  # One of the remarked readings would pass as normal.
    ("Rig", 5, 0, True),  # The heading does not speak of remarks.
])
def test_text_in_an_otherwise_blank_column_is_a_remark_only_when_nothing_can_be_hidden(heading, rows, usual_ones, asked):
    temp = 60 + np.random.default_rng(5).normal(0, 1, 120)
    marked = np.arange(rows) * 11 + 3
    temp[marked[usual_ones:]] += 20
    frame = pd.DataFrame({heading: [None] * 120, "Temp": temp}).astype({heading: object})
    frame.loc[marked, heading] = "Line B"
    split = identify(frame)
    assert (list(split.unsure), list(split.flags)) == ((["Temp"], []) if asked else ([], ["Temp"]))


@pytest.mark.parametrize("heading, codes", [
    ("Day line", ["T1", "T2"]), ("Real time station", ["M1", "M2"]), ("Date code", ["10-1", "10-2"]), ("Date code", ["01-02-03", "01-02-04"]),
    ("Day shift", ["M1", "M2"]), ("Time group", ["1/2", "1/3"]), ("Day press", ["01-02-03", "01-02-04"]), ("Day furnace", ["1.2.1", "1.2.2"]),
    ("Month plant", ["2001-1", "2001-2"]), ("Date mold", ["10:01", "10:02"]), ("Order date ref", ["Mar 10", "Mar 20"]), ("\u062e\u0637 Day", ["01-02-03", "01-02-04"]),
])
def test_codes_that_a_library_reads_as_dates_are_asked_about(heading, codes):
    frame = _levels(codes * 60, {codes[0]: 20, codes[1]: 80}).rename(columns={"Rig": heading})
    assert list(identify(frame).unsure) == ["Temp"]


@pytest.mark.parametrize("heading, few, usual", [("Reject lane", "Yes", "No"), ("Trip unit", 1, 0), ("Fail-safe pump", "Yes", "No"), ("Lane", "Reject", "Good")])
def test_a_yes_under_a_heading_that_names_equipment_is_asked_about(heading, few, usual):
    second = np.arange(300) % 12 == 5
    frame = _levels(np.where(second, "B", "A"), {"A": 60, "B": 80}).rename(columns={"Rig": heading})
    frame[heading] = [few if s else usual for s in second]
    assert list(identify(frame).unsure) == ["Temp"]


def test_the_rows_with_a_remark_are_counted_in_the_whole_table_and_not_in_a_sample():
    second = np.arange(20_000) % 1_000 == 7  # 20 rows of the table, about 5 in the sample of 5,000 rows that is looked at.
    frame = _levels(np.where(second, "B", "A"), {"A": 60, "B": 80}).rename(columns={"Rig": "Remark"})
    frame["Remark"] = np.where(second, "Line B", None)
    split = identify(frame)
    assert list(split.unsure) == ["Temp"] and not split.flags


def test_a_machine_three_deviations_away_is_nearly_always_seen():
    # 30 and 6 readings, 30 other columns. A power test: 40 tables, and 36 are found; a rule that is ten times stricter finds 14.
    found = 0
    for seed in range(40):
        rng = np.random.default_rng(seed)
        frame = _levels(["A"] * 30 + ["B"] * 6, {"A": 20, "B": 23}, seed)
        found += "Temp" in identify(pd.concat([frame, pd.DataFrame(rng.normal(0, 1, (36, 30))).add_prefix("Other ")], axis=1)).unsure
    assert found >= 30


@pytest.mark.parametrize("heading", ["\u062e\u0637", "\u062e\u0637 \u0627\u0644\u0625\u0646\u062a\u0627\u062c", "\u7ebf", "#", "2", "\u062e\u0637 Test"])
def test_a_verdict_under_a_heading_that_is_not_understood_is_asked_about(heading):
    second = np.arange(300) % 12 == 5
    frame = _levels(np.where(second, "B", "A"), {"A": 60, "B": 80}).rename(columns={"Rig": heading})
    frame[heading] = np.where(second, "Reject", "Good")
    assert list(identify(frame).unsure) == ["Temp"]


def test_the_date_of_an_inspection_is_not_asked_about():
    days = pd.Series(pd.date_range("2026-01-01", periods=12).strftime("%d/%m/%Y"))
    frame = _levels([d for d in days for _ in range(10)], {d: 20 + 5 * i for i, d in enumerate(days)}).rename(columns={"Rig": "Inspection date"})
    assert not identify(frame).unsure
