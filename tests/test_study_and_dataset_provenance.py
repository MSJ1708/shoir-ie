"""A study keeps its own title, a sample stays a sample, and a dataset changes only when the user changes it."""
from __future__ import annotations

import io
import json

import numpy as np
import openpyxl
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_records as records
import shoir_studies as studies
import shoir_unified_product as unified
from industrial_experience import _db, ensure_experience_db, save_project
from shoir_first_steps import SAMPLE_SOURCE, sample_table
from shoir_industrial_workbook import (STARTER_WORKBOOK_SOURCE, _serialize_workbook, _starter_templates, built_in_rows,
                                       starter_rows)
from shoir_lineage import activate_dataset
from shoir_records import acting_for
from shoir_unified_product import _starter_for_module
from test_customer_records import edge, open_module, sign_in  # noqa: F401  (edge is a fixture)

USER = "study-owner"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MINE = pd.DataFrame({"Item": ["X"], "Quantity": [30]})
MINE_CSV = MINE.to_csv(index=False).encode()


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def studies_of(user):
    with acting_for(user), _db() as conn:
        return conn.execute("SELECT project_id,name,payload_json FROM experience_projects ORDER BY rowid").fetchall()


def runs_of(user):
    with acting_for(user), _db() as conn:
        return conn.execute("SELECT study_id,source_name,rows FROM unified_dataset_runs ORDER BY id").fetchall()


def workspace(at):
    at.session_state["force_unified_workspace"] = True
    at.run()
    assert not at.exception
    return at


def home(at):
    at.session_state["shoir_shell_surface"] = "home"
    at.run()
    assert not at.exception
    return at


def exported(at):
    keys = ("unified_data", "unified_source", "unified_is_sample", "shoir_data_status")
    return unified.own_inputs({key: at.session_state[key] for key in keys if key in at.session_state})[0]


@pytest.mark.parametrize("another_study_open", [False, True])
def test_saving_a_study_made_on_the_new_study_page_keeps_its_title(edge, another_study_open):
    at = sign_in("tenant-a")
    if another_study_open:
        workspace(at).text_input(key="ui_study_title").set_value("Study A").run()
        at.text_area(key="ui_study_objective").set_value("Objective A").run()
        at.button(key="ui_save_study").click().run()
    at.session_state["shoir_new_study_requested"] = True
    at.run()
    at.text_input(key="shoir_new_study_title").set_value("Line 4 study").run()
    at.text_area(key="shoir_new_study_objective").set_value("Cut the changeover").run()
    at.button(key="shoir_create_study").click().run()
    new_id = studies_of("tenant-a")[-1][0]

    workspace(at)
    assert at.text_input(key="ui_study_title").value == "Line 4 study"
    assert at.text_area(key="ui_study_objective").value == "Cut the changeover"
    at.button(key="ui_save_study").click().run()

    rows = {row[0]: (row[1], json.loads(row[2]).get("objective")) for row in studies_of("tenant-a")}
    assert rows[new_id] == ("Line 4 study", "Cut the changeover")
    assert len(rows) == (2 if another_study_open else 1)


def test_the_button_changes_as_soon_as_the_study_exists(edge):
    at = workspace(sign_in("tenant-a"))
    at.button(key="ui_save_study").click().run()
    assert at.button(key="ui_save_study").label == "💾 Save changes to this study"
    assert at.button(key="ui_save_study_new").label == "Save as a new study"
    assert any("Study saved:" in str(item.value) for item in at.success)


def test_saving_an_open_study_keeps_its_research_protocol(edge):
    with acting_for(USER):
        ensure_experience_db()
        study = save_project("Trial", "m", USER, {"objective": "o", "research_protocol": {"title": "t"}})
        assert unified.update_study(study, USER, "Trial 2", "o2") is True
    payload = json.loads(studies_of(USER)[0][2])
    assert payload["research_protocol"] == {"title": "t"} and payload["objective"] == "o2"


def test_removing_the_sample_keeps_the_starter_marked_as_sample(edge):
    at = sign_in("tenant-a")
    with acting_for("tenant-a"):
        ensure_experience_db()
        save_project("S", "Industrial Workbook", "tenant-a", {"objective": "x"})
    at.button(key="first_steps_sample").click().run()
    at.session_state["shoir_new_study_requested"] = True
    at.run()
    at.button(key="shoir_studies_open").click().run()
    at.button(key="ui_load_starter").click().run()
    home(at).button(key="first_steps_remove_sample").click().run()
    workspace(at)

    assert at.session_state["unified_source"] == unified.STARTER_SOURCE
    assert exported(at).empty
    assert runs_of("tenant-a") == []


def test_a_workspace_from_the_earlier_release_names_the_imported_file_not_the_starter():
    state = {"unified_data": MINE, "universal_active_dataset": MINE.copy(), "unified_source": unified.STARTER_SOURCE,
             "shoir_data_status": "IMPORTED", "shoir_data_source": "orders.csv"}
    unified.adopt_saved_provenance(state)
    assert state["unified_source"] == "orders.csv"
    assert unified.own_inputs(state)[0].equals(MINE)


@pytest.mark.parametrize("status", ["DEMO", "SIMULATED"])
def test_a_workspace_from_the_earlier_release_keeps_a_loaded_sample_out_of_the_export(status):
    state = {"unified_data": sample_table(), "universal_active_dataset": sample_table(), "unified_source": "mine.csv",
             "shoir_data_status": status, "shoir_data_source": SAMPLE_SOURCE}
    unified.adopt_saved_provenance(state)
    assert unified.own_inputs(state)[0].empty


def test_a_file_loaded_in_the_workspace_after_a_shared_table_keeps_its_own_name():
    state = {"unified_data": MINE, "universal_active_dataset": sample_table(), "unified_source": "mine.csv",
             "shoir_data_status": "DEMO", "shoir_data_source": SAMPLE_SOURCE}
    unified.adopt_saved_provenance(state)
    assert state["unified_source"] == "mine.csv"
    assert unified.own_inputs(state)[0].equals(MINE)


def test_opening_the_workspace_applies_the_earlier_release_rule(edge):
    at = sign_in("tenant-a")
    for key, value in (("unified_data", sample_table()), ("universal_active_dataset", sample_table()),
                       ("unified_source", "mine.csv"), ("shoir_data_status", "DEMO"),
                       ("shoir_data_source", SAMPLE_SOURCE)):
        at.session_state[key] = value
    workspace(at)
    assert at.session_state["unified_source"] == SAMPLE_SOURCE
    assert exported(at).empty


def test_home_does_not_put_an_earlier_upload_back(edge):
    at = sign_in("tenant-a")
    at.file_uploader(key="shoir_data_hub_upload").upload("book.csv", b"Item,Quantity\nA,1\nB,2\nC,3\n", "text/csv").run()
    workspace(at).file_uploader(key="ui_data_upload").upload("mine.csv", MINE_CSV, "text/csv").run()
    home(at)
    assert at.session_state["shoir_data_source"] == "mine.csv"
    assert at.session_state["universal_active_dataset"].shape == (1, 2)


def test_home_does_not_publish_the_built_in_workbook(edge):
    at = open_module(sign_in("tenant-a"), "Industrial Workbook")
    home(at)
    assert "universal_active_dataset" not in at.session_state
    assert exported(at).empty


def test_the_built_in_workbook_is_sample_data_when_the_user_chooses_it(edge):
    at = home(open_module(sign_in("tenant-a"), "Industrial Workbook"))
    at.button(key="shoir_data_hub_use_sheet").click().run()
    assert at.session_state["shoir_data_status"] == "DEMO"
    workspace(at)
    assert exported(at).empty


def test_the_user_can_put_another_workbook_sheet_into_the_tools(edge):
    book = io.BytesIO()
    with pd.ExcelWriter(book) as writer:
        pd.DataFrame({"Item": ["a"], "Q": [1]}).to_excel(writer, sheet_name="First", index=False)
        pd.DataFrame({"Item": ["b", "c"], "Q": [2, 3]}).to_excel(writer, sheet_name="Second", index=False)
    at = sign_in("tenant-a")
    at.file_uploader(key="shoir_data_hub_upload").upload("book.xlsx", book.getvalue(), XLSX).run()
    assert at.session_state["shoir_data_source"] == "book.xlsx · First"
    at.selectbox(key="shoir_data_hub_sheet").set_value("Second").run()
    assert at.session_state["shoir_data_source"] == "book.xlsx · Second"
    assert len(at.session_state["universal_active_dataset"]) == 2
    assert at.session_state["shoir_data_status"] == "IMPORTED"


def test_an_empty_first_sheet_does_not_wipe_the_shared_dataset():
    book = io.BytesIO()
    with pd.ExcelWriter(book) as writer:
        pd.DataFrame().to_excel(writer, sheet_name="Cover", index=False)
        MINE.to_excel(writer, sheet_name="Data", index=False)

    def screen():
        from industrial_platform import render_module
        from shoir_records import acting_for

        with acting_for("study-owner"):
            render_module("Industrial Data Platform", "Enterprise Plus Tier", "study-owner")

    at = AppTest.from_function(screen, default_timeout=120)
    activate_dataset(at.session_state, pd.DataFrame({"old": [1, 2]}), source="earlier.csv")
    at.run()
    at.file_uploader(key="data_platform_upload").upload("book.xlsx", book.getvalue(), XLSX).run()
    assert not at.exception
    assert at.session_state["shoir_data_source"] == "book.xlsx · Data"
    for key in ("universal_active_dataset", "data_platform_latest_df"):
        assert at.session_state[key].to_dict("records") == MINE.to_dict("records"), key


def test_two_versions_of_one_scenario_table_are_not_mixed(edge, monkeypatch):
    def save(table, stamp):
        monkeypatch.setattr(unified, "_now", lambda: stamp)
        unified.save_scenario_table("PRJ-X", table)

    older = pd.DataFrame([{"Scenario": "S", "Cost": 1.0, "Note": "stored"}, {"Scenario": "T", "Cost": 2.0, "Note": "stored"}])
    newer = pd.DataFrame([{"Scenario": "S", "Cost": 9.0, "Note": "local"}, {"Scenario": "U", "Cost": 7.0, "Note": "local"}])
    with acting_for("a"):
        records.create_record_tables()
        save(older, "2026-12-01T00:00:00+00:00")
    stored, _ = records.export_records("a")
    with acting_for("b"):
        records.create_record_tables()
        save(newer, "2026-12-02T00:00:00+00:00")
    records.import_records("b", stored)
    with acting_for("b"):
        pd.testing.assert_frame_equal(unified.load_scenario_table("PRJ-X"), newer)


def test_numbers_saved_later_by_an_earlier_release_replace_the_table(edge):
    """An earlier release writes numbers only, each with its own time. All of them belong to its one save."""
    with acting_for(USER):
        ensure_experience_db()
        study = save_project("x", "m", USER, {})
        unified.save_scenario_table(study, pd.DataFrame([{"Scenario": "old", "Cost": 1.0, "Note": "n"}]))
        with _db() as conn:
            for scenario, value, stamp in (("P", 5.0, "2999-01-01T00:00:00+00:00"), ("Q", 6.0, "2999-01-01T00:00:01+00:00")):
                conn.execute(
                    "INSERT INTO unified_scenario_values(study_id,scenario,metric,value,unit,created_at) VALUES(?,?,?,?,?,?)",
                    (study, scenario, "Cost", value, "", stamp))
        assert unified.load_scenario_table(study).to_dict("records") == [
            {"Scenario": "P", "Cost": 5.0}, {"Scenario": "Q", "Cost": 6.0}]


def test_the_saved_scenario_table_travels_with_the_workspace(edge):
    table = pd.DataFrame([{"Scenario": "a", "Cost": 1.0, "Note": "kept"}])
    with acting_for("a"):
        records.create_record_tables()
        ensure_experience_db()
        study = save_project("x", "m", "a", {})
        unified.save_scenario_table(study, table)
    stored, _ = records.export_records("a")
    with acting_for("b"):
        records.create_record_tables()
    records.import_records("b", stored)
    with acting_for("b"):
        pd.testing.assert_frame_equal(unified.load_scenario_table(study), table)


def test_a_copy_of_a_study_has_its_scenario_table(edge):
    table = pd.DataFrame([{"Scenario": "a", "Cost": 1.0, "Note": "kept"}])
    with acting_for(USER):
        ensure_experience_db()
        study = save_project("x", "m", USER, {})
        unified.save_scenario_table(study, table)
        copy = studies.duplicate_study(study, USER)
        pd.testing.assert_frame_equal(unified.load_scenario_table(copy), table)


@pytest.mark.parametrize("table", [
    pd.DataFrame({"Scenario": ["a", "b"], "N": pd.Series([np.int64(5), "x"], dtype=object)}),
    pd.DataFrame({"Scenario": ["a"], 3: [1]}),
], ids=["numpy number among text", "column named by a number"])
def test_odd_scenario_tables_come_back_as_typed(edge, table):
    with acting_for(USER):
        ensure_experience_db()
        study = save_project("x", "m", USER, {})
        unified.save_scenario_table(study, table)
        pd.testing.assert_frame_equal(unified.load_scenario_table(study), table)


def test_open_study_after_creating_one_opens_the_new_one(edge):
    at = sign_in("tenant-a")

    def create(title):
        at.session_state["shoir_new_study_requested"] = True
        at.run()
        at.text_input(key="shoir_new_study_title").set_value(title).run()
        at.button(key="shoir_create_study").click().run()

    create("Study A")
    at.button(key="shoir_studies_open").click().run()  # The list now has Study A selected.
    create("Study B")
    new_id = studies_of("tenant-a")[-1][0]
    assert at.selectbox(key="shoir_studies_pick").value == new_id
    at.button(key="shoir_studies_open").click().run()
    assert at.session_state["unified_study_id"] == new_id and at.session_state["unified_title"] == "Study B"


def test_the_module_list_is_sent_to_the_browser_again_after_a_change_of_section(edge):
    """The browser kept the module of the section before and sent it back, which left the page and lost the upload.

    A value set by the application is marked, so that the browser takes it (``set_value`` in the widget message).
    """
    at = sign_in("tenant-a")
    at.radio(key="shoir_shell_section_radio").set_value("DATA").run()
    at.radio(key="shoir_shell_section_radio").set_value("HOME").run()
    picker = at.selectbox(key="shoir_shell_module_selector_HOME")
    assert picker.proto.set_value is True
    at.run()
    assert at.file_uploader(key="shoir_data_hub_upload").label.startswith("📤")


def test_a_file_uploaded_in_the_operating_system_becomes_the_shared_dataset():
    def screen():
        from shoir_160 import render_160_command_center
        from shoir_records import acting_for

        with acting_for("study-owner"):
            render_160_command_center("study-owner", "Enterprise Plus Tier")

    at = AppTest.from_function(screen, default_timeout=120)
    at.run()
    assert "universal_active_dataset" not in at.session_state  # The illustrative example is not the user's table.
    at.file_uploader(key="os160_uploader").upload("mine.csv", MINE_CSV, "text/csv").run()
    assert not at.exception
    assert at.session_state["shoir_data_source"] == "mine.csv"
    assert at.session_state["shoir_data_status"] == "IMPORTED"
    assert at.session_state["universal_active_dataset"].to_dict("records") == MINE.to_dict("records")


# --- a workspace of the earlier release, read before the Study Center ------------

def earlier_sample():
    """That release named the workspace source on its own, here an older file. The shared record names the sample."""
    return {"unified_data": sample_table(), "universal_active_dataset": sample_table(), "unified_source": "mine.csv",
            "shoir_data_status": "DEMO", "shoir_data_source": SAMPLE_SOURCE}


def earlier_built_in(table):
    """What that release recorded when Home was opened after the Industrial Workbook: its own rows, as imported."""
    return {"unified_data": table, "universal_active_dataset": table.copy(),
            "unified_source": "Industrial Workbook · Sheet1", "shoir_data_status": "IMPORTED",
            "shoir_data_source": "Industrial Workbook · Sheet1", "shoir_active_workbook_sheet": "Sheet1"}


def test_the_export_applies_the_earlier_release_rule_without_changing_the_session():
    state = earlier_sample()
    assert unified.own_inputs(state)[0].empty
    assert state["unified_source"] == "mine.csv" and "unified_is_sample" not in state


def test_the_dock_export_leaves_out_an_earlier_release_sample(edge):
    def screen():
        from shoir_records import acting_for
        from shoir_unified_product import render_global_product_dock

        with acting_for("study-owner"):
            render_global_product_dock("Industrial Workbook", "Enterprise Plus Tier", "study-owner")

    at = AppTest.from_function(screen, default_timeout=120)
    for key, value in earlier_sample().items():
        at.session_state[key] = value
    at.session_state["export_inline"] = True  # What "Export Evidence Pack" of the command list asks for.
    at.run()
    assert not at.exception
    assert any("no dataset of your own is loaded" in str(item.value) for item in at.info)


@pytest.mark.parametrize("table", [starter_rows(), _starter_templates()["OEE Starter"]["data"]],
                         ids=["starter rows", "template"])
def test_built_in_rows_that_the_earlier_release_called_imported_are_sample_data(table):
    state = earlier_built_in(table)
    assert unified.own_inputs(state)[0].empty
    unified.adopt_saved_provenance(state)
    assert state["shoir_data_status"] == "DEMO" and state["unified_is_sample"] is True
    for key in ("shoir_data_source", "unified_source"):
        assert state[key].startswith("Industrial Workbook "), key
        assert "Sheet1" not in state[key], key
    once = {key: value for key, value in state.items() if isinstance(value, (str, bool))}
    unified.adopt_saved_provenance(state)
    assert {key: state[key] for key in once} == once


def test_built_in_rows_in_the_shared_table_only_are_sample_data_on_the_first_page(edge):
    at = sign_in("tenant-a")
    at.session_state["universal_active_dataset"] = starter_rows()
    at.session_state["shoir_data_status"] = "IMPORTED"
    at.session_state["shoir_data_source"] = "orders.csv · Sheet1"
    at.session_state["shoir_data_hash"] = "ab" * 32
    at.run()
    assert not at.exception
    assert at.session_state["shoir_data_status"] == "DEMO"
    assert at.session_state["shoir_data_source"] == STARTER_WORKBOOK_SOURCE
    assert at.session_state["shoir_data_hash"] == ""


# --- a file is named only for the rows that came from it -------------------------

ORDERS = b"Order,Qty\nO-1,5\nO-2,7\n"


def upload_on_home(at, name, content, kind="text/csv"):
    at.file_uploader(key="shoir_data_hub_upload").upload(name, content, kind).run()
    assert not at.exception
    return at


def test_a_template_put_in_the_workbook_after_an_upload_is_not_the_uploaded_file(edge):
    at = upload_on_home(sign_in("tenant-a"), "orders.csv", ORDERS)
    open_module(at, "Industrial Workbook")
    at.button(key="iw_template_use").click().run()
    home(at).button(key="shoir_data_hub_use_sheet").click().run()
    assert at.session_state["shoir_data_source"].startswith("Industrial Workbook template: ")
    assert at.session_state["shoir_data_status"] == "DEMO"
    assert at.session_state["shoir_data_hash"] == ""
    workspace(at)
    assert exported(at).empty


def test_other_rows_under_the_same_sheet_name_name_no_file(edge):
    """A saved workbook, an earlier version, undo or an edit replaces the rows and leaves the sheet name."""
    at = upload_on_home(sign_in("tenant-a"), "orders.csv", ORDERS)
    sheet = next(iter(at.session_state["industrial_workbook"]))
    at.session_state["industrial_workbook"] = {sheet: pd.DataFrame({"Order": ["Z-9"], "Qty": [99]})}
    at.run()
    at.button(key="shoir_data_hub_use_sheet").click().run()
    assert at.session_state["shoir_data_source"] == f"Industrial Workbook · {sheet}"
    assert at.session_state["shoir_data_hash"] == ""
    assert at.session_state["shoir_data_status"] == "IMPORTED"


def test_a_sheet_that_still_holds_the_rows_of_the_file_keeps_its_name_and_hash(edge):
    at = upload_on_home(sign_in("tenant-a"), "orders.csv", ORDERS)
    source, digest = at.session_state["shoir_data_source"], at.session_state["shoir_data_hash"]
    assert source.startswith("orders.csv") and digest
    home(open_module(at, "Industrial Workbook"))  # The workbook draws its editor; the rows stay as they were.
    workspace(at).file_uploader(key="ui_data_upload").upload("mine.csv", MINE_CSV, "text/csv").run()
    home(at).button(key="shoir_data_hub_use_sheet").click().run()
    assert (at.session_state["shoir_data_source"], at.session_state["shoir_data_hash"]) == (source, digest)


# --- title and objective, empty files, a second study ----------------------------

def test_a_typed_title_that_is_not_saved_stays_after_the_next_sign_in(edge):
    at = workspace(sign_in("tenant-a"))
    at.button(key="ui_save_study").click().run()
    at.text_input(key="ui_study_title").set_value("Typed, not saved").run()
    at.text_area(key="ui_study_objective").set_value("Typed objective").run()

    again = workspace(sign_in("tenant-a"))
    assert again.text_input(key="ui_study_title").value == "Typed, not saved"
    assert again.text_area(key="ui_study_objective").value == "Typed objective"


def empty_workbook():
    book = io.BytesIO()
    with pd.ExcelWriter(book) as writer:
        pd.DataFrame().to_excel(writer, sheet_name="Cover", index=False)
    return book.getvalue()


@pytest.mark.parametrize("name,content,kind", [
    ("headings.csv", b"Item,Quantity\n", "text/csv"), ("empty.xlsx", empty_workbook(), XLSX)],
    ids=["headings only", "empty workbook"])
@pytest.mark.parametrize("earlier", [False, True], ids=["nothing loaded", "a dataset loaded"])
def test_a_file_without_data_rows_is_not_reported_as_loaded(edge, name, content, kind, earlier):
    at = workspace(sign_in("tenant-a"))
    if earlier:
        at.file_uploader(key="ui_data_upload").upload("mine.csv", MINE_CSV, "text/csv").run()
    at.file_uploader(key="ui_data_upload").upload(name, content, kind).run()
    assert not at.exception
    assert not any("Dataset loaded" in str(item.value) for item in at.success)
    said = [str(item.value) for item in at.warning if "no data rows" in str(item.value)]
    assert len(said) == 1 and ("earlier dataset is unchanged" in said[0]) is earlier
    if earlier:
        assert at.session_state["unified_source"] == "mine.csv"
        assert at.session_state["unified_data"].to_dict("records") == MINE.to_dict("records")


TYPED = pd.DataFrame([{"Scenario": "Now", "Cost": 7.0}, {"Scenario": "Later", "Cost": 5.0}])
OF_THE_OTHER_STUDY = ("unified_data", "unified_source", "unified_is_sample", "unified_readiness_score",
                      "unified_decision_id", "unified_decision_status", "ui_decision_title")


def new_study(at, title):
    at.session_state["shoir_new_study_requested"] = True
    at.run()
    at.text_input(key="shoir_new_study_title").set_value(title).run()
    at.button(key="shoir_create_study").click().run()
    assert not at.exception
    return at


@pytest.mark.parametrize("figures", ["saved", "typed and not saved", "sample"])
def test_a_new_study_takes_nothing_of_the_study_that_was_open(edge, figures):
    at = workspace(sign_in("tenant-a"))
    at.button(key="ui_save_study").click().run()
    at.button(key="ui_load_starter").click().run()
    at.button(key="ui_create_decision").click().run()
    if figures != "sample":
        at.session_state["unified_scenarios"] = TYPED.copy()
        at.run()
    if figures == "saved":
        at.button(key="ui_save_scenarios").click().run()
    assert all(key in at.session_state for key in OF_THE_OTHER_STUDY[:6])

    new_study(at, "Study B")
    assert [key for key in OF_THE_OTHER_STUDY if key in at.session_state] == []
    if figures == "typed and not saved":
        assert at.session_state["unified_scenarios"].to_dict("records") == TYPED.to_dict("records")
    else:
        assert "unified_scenarios" not in at.session_state


def test_data_loaded_while_no_study_was_open_stays_with_the_new_study(edge):
    at = workspace(sign_in("tenant-a"))
    at.file_uploader(key="ui_data_upload").upload("mine.csv", MINE_CSV, "text/csv").run()
    new_study(at, "First study")
    assert at.session_state["unified_source"] == "mine.csv"
    assert at.session_state["unified_data"].to_dict("records") == MINE.to_dict("records")


def test_a_record_file_without_row_numbers_still_opens_its_scenario_table(edge):
    """Commits 0c8badb4 to 2cd1d005 made this table with the study as its key and no id column."""
    table = pd.DataFrame([{"Scenario": "a", "Cost": 1.0, "Note": "kept"}])
    with acting_for(USER):
        ensure_experience_db()
        with _db() as conn:
            conn.execute("DROP TABLE IF EXISTS unified_scenario_tables")
            conn.execute("CREATE TABLE unified_scenario_tables(study_id TEXT PRIMARY KEY,table_json TEXT,created_at TEXT)")
        study = save_project("x", "m", USER, {})
        unified.save_scenario_table(study, table)
        pd.testing.assert_frame_equal(unified.load_scenario_table(study), table)


# --- removing built-in rows, recent modules --------------------------------------

def test_built_in_rows_chosen_on_home_can_be_removed_as_sample_data(edge):
    at = home(open_module(sign_in("tenant-a"), "Industrial Workbook"))
    at.button(key="shoir_data_hub_use_sheet").click().run()
    assert any("sample data" in str(item.value) for item in at.warning)
    at.button(key="first_steps_remove_sample").click().run()
    assert not at.exception
    for key in ("universal_active_dataset", "unified_data"):
        assert at.session_state[key].empty, key
    assert at.session_state["shoir_data_source"] == ""


def pick_module(at, section, name):
    picker = at.selectbox(key=f"shoir_shell_module_selector_{section}")
    picker.set_value(name).run()
    assert at.session_state["selected_module"] == name


def pick_recent(at, section, name):
    at.selectbox(key=f"shoir_shell_recent_{section}").set_value(name).run()
    assert not at.exception


def test_picking_a_recent_module_opens_it(edge):
    at = sign_in("tenant-a")
    first, second = "Core IE Tools", "Industrial Workbook"
    pick_module(at, "HOME", first)
    pick_module(at, "HOME", second)
    for name in (first, second, first):
        pick_recent(at, "HOME", name)
        assert at.session_state["selected_module"] == name
        at.run()
        assert at.session_state["selected_module"] == name
        assert at.selectbox(key="shoir_shell_module_selector_HOME").value == name


def test_picking_a_recent_module_of_another_section_goes_to_its_section(edge):
    at = sign_in("tenant-a")
    pick_module(at, "HOME", "Core IE Tools")
    at.radio(key="shoir_shell_section_radio").set_value("DATA").run()
    pick_recent(at, "DATA", "Core IE Tools")
    at.run()
    assert at.session_state["selected_module"] == "Core IE Tools"
    assert at.session_state["shoir_shell_section"] not in ("DATA", "WORKBENCH")


def test_the_workbook_opened_from_home_stays_open_at_the_next_click(edge):
    """The Workbench section shows its tool directory on every run that asks for no module (V11-123)."""
    at = sign_in("tenant-a")
    at.button(key="shoir_home_open_workbook").click().run()
    at.button(key="iw_validate_recalculate").click().run()
    assert not at.exception
    assert at.session_state["selected_module"] == "Industrial Workbook"
    assert at.session_state["shoir_shell_section"] == "HOME"
    assert at.button(key="iw_validate_recalculate")


def test_a_module_that_only_the_workbench_section_would_take_opens_in_home(edge):
    at = open_module(sign_in("tenant-a"), "Core IE Tools")
    at.run()
    assert not at.exception
    assert at.session_state["selected_module"] == "Core IE Tools"
    assert at.session_state["shoir_shell_section"] == "HOME"


# --- review of dec02cc1: rows the application supplied, and what moves between studies -----------------

@pytest.mark.parametrize("table", [_starter_for_module(name) for name in
                                   ("Quality Control", "Maintenance", "Carbon", "Warehouse", "Core IE Tools")] + [sample_table()],
                         ids=["quality", "maintenance", "carbon", "warehouse", "other", "first steps sample"])
def test_supplied_rows_saved_as_the_users_own_are_read_back_as_sample_data(table):
    """An earlier commit could leave these rows with no source and the flag off."""
    state = {"unified_data": table, "unified_source": "", "unified_is_sample": False}
    assert unified.own_inputs(state)[0].empty


def template(name="Inventory Reorder"):
    return _starter_templates()[name]["data"].copy()


@pytest.mark.parametrize("change", [
    lambda t: t.sort_values("DailyDemand"), lambda t: t.head(2), lambda t: t.assign(ReorderPoint=t.DailyDemand * t.LeadTimeDays),
    lambda t: pd.concat([t.head(1), pd.DataFrame([{"SKU": "MINE", "DailyDemand": 7, "LeadTimeDays": 2, "SafetyStock": 9}])])],
    ids=["sorted", "rows deleted", "column added", "one example row left"])
def test_a_changed_template_that_still_holds_example_rows_is_shared_as_sample_data(edge, change):
    at = home(sign_in("tenant-a"))
    at.session_state["industrial_workbook"] = {"Sheet1": change(template()).reset_index(drop=True)}
    at.run()
    assert any("example row" in str(item.value) for item in at.caption)
    at.button(key="shoir_data_hub_use_sheet").click().run()
    assert at.session_state["shoir_data_status"] == "DEMO"
    workspace(at)
    assert exported(at).empty


def test_rows_typed_over_every_example_row_are_the_users_own(edge):
    at = home(sign_in("tenant-a"))
    at.session_state["industrial_workbook"] = {"Sheet1": template().assign(SafetyStock=[1, 2, 3])}
    at.run()
    assert not any("example row" in str(item.value) for item in at.caption)
    at.button(key="shoir_data_hub_use_sheet").click().run()
    assert at.session_state["shoir_data_status"] == "IMPORTED"


def test_the_workbook_and_its_downloads_say_which_rows_are_examples(edge):
    at = open_module(sign_in("tenant-a"), "Industrial Workbook")
    assert any("example row" in str(item.value) for item in at.warning)
    book = openpyxl.load_workbook(io.BytesIO(_serialize_workbook({"Sheet1": starter_rows()})))
    assert "example row" in book["Sheet1"]["A2"].value
    own = openpyxl.load_workbook(io.BytesIO(_serialize_workbook({"Sheet1": MINE})))
    assert "example row" not in own["Sheet1"]["A2"].value


TYPED_DECISION = ("ui_chosen_scenario", "ui_decision_rationale")


def decided_study(at):
    at = workspace(at)
    at.button(key="ui_save_study").click().run()
    at.text_input(key="ui_chosen_scenario").set_value("Chosen in A").run()
    at.text_area(key="ui_decision_rationale").set_value("Because of A").run()
    at.button(key="ui_create_decision").click().run()
    return at


def test_saving_as_a_new_study_takes_no_decision_of_the_open_one(edge):
    at = decided_study(sign_in("tenant-a"))
    first = at.session_state["unified_study_id"]
    at.button(key="ui_save_study_new").click().run()
    assert at.session_state["unified_study_id"] != first
    assert "unified_decision_id" not in at.session_state


def test_a_new_study_has_no_chosen_scenario_or_reason_of_the_open_one(edge):
    at = new_study(decided_study(sign_in("tenant-a")), "Study B")
    workspace(at)
    assert [at.text_input(key="ui_chosen_scenario").value, at.text_area(key="ui_decision_rationale").value] == ["", ""]


def test_after_the_open_study_is_deleted_the_next_one_takes_nothing_of_it(edge):
    at = decided_study(sign_in("tenant-a"))
    at.button(key="ui_load_starter").click().run()
    first = at.session_state["unified_study_id"]
    at.session_state["shoir_new_study_requested"] = True
    at.run()
    at.checkbox(key=f"shoir_studies_sure_{first}").check().run()
    at.button(key="shoir_studies_delete").click().run()
    new_study(at, "Study B")
    assert [key for key in OF_THE_OTHER_STUDY + TYPED_DECISION if key in at.session_state] == []


@pytest.mark.parametrize("name", ["Core IE Tools", "Industrial Workbook"])
def test_the_section_menu_is_sent_to_the_browser_when_a_module_of_another_section_opens(edge, name):
    """A browser keeps showing, and sends back, its own choice unless the application sends a new value."""
    at = sign_in("tenant-a")
    at.radio(key="shoir_shell_section_radio").set_value("OPERATIONS").run()
    open_module(at, name)
    menu = at.radio(key="shoir_shell_section_radio")
    assert menu.proto.set_value is True
    assert menu.value == at.session_state["shoir_shell_section"] != "OPERATIONS"
    at.run()
    assert at.session_state["selected_module"] == name


# --- second look of the same review, at 19a327d8 --------------------------------------------------

def as_the_earlier_release_saved_it(table, **extra):
    """A shared table that the earlier release published from a workbook sheet, as imported data."""
    return {"universal_active_dataset": table, "unified_data": table, "shoir_data_status": "IMPORTED",
            "shoir_data_source": "Industrial Workbook · Sheet1", "shoir_data_hash": "", **extra}


@pytest.mark.parametrize("flag", [{}, {"unified_is_sample": False, "unified_source": "Industrial Workbook · Sheet1"}],
                         ids=["no flag", "flag off"])
@pytest.mark.parametrize("change", [
    lambda t: t.sort_values("DailyDemand"), lambda t: t.assign(Extra=1)], ids=["sorted", "column added"])
def test_a_changed_template_saved_by_the_earlier_release_is_not_the_users_own(change, flag):
    state = as_the_earlier_release_saved_it(change(template()).reset_index(drop=True), **flag)
    assert unified.own_inputs(state)[0].empty


def test_the_users_own_workbook_rows_saved_by_the_earlier_release_stay_theirs():
    table = pd.DataFrame({"SKU": ["MINE"], "DailyDemand": [7], "LeadTimeDays": [2], "SafetyStock": [9]})
    assert unified.own_inputs(as_the_earlier_release_saved_it(table))[0].to_dict("records") == table.to_dict("records")


def test_a_renamed_column_does_not_hide_example_rows():
    assert built_in_rows(starter_rows().rename(columns={"Unit Cost": "UnitCost", "Total Cost": "total_cost"})) == 4


def test_the_warning_is_about_the_sheet_that_is_shown(edge):
    at = open_module(sign_in("tenant-a"), "Industrial Workbook")
    sheets = dict(at.session_state["industrial_workbook"])
    at.session_state["industrial_workbook"] = {**sheets, "Mine": MINE.copy()}
    at.run()
    at.selectbox(key="industrial_workbook_sheet").set_value("Mine").run()
    shown = at.selectbox(key="industrial_workbook_active_sheet").value
    warned = any("example row" in str(item.value) for item in at.warning)
    assert warned is (shown != "Mine")


def test_saving_as_a_new_study_takes_no_decision_text_of_the_open_one(edge):
    at = decided_study(sign_in("tenant-a"))
    at.button(key="ui_save_study_new").click().run()
    assert [at.text_input(key="ui_chosen_scenario").value, at.text_area(key="ui_decision_rationale").value] == ["", ""]


def test_a_deletion_that_fails_leaves_the_screen_as_it_was(edge, monkeypatch):
    at = decided_study(sign_in("tenant-a"))
    at.button(key="ui_load_starter").click().run()
    first = at.session_state["unified_study_id"]
    at.session_state["shoir_new_study_requested"] = True
    at.run()

    def fails(*args):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(studies, "delete_study", fails)
    at.checkbox(key=f"shoir_studies_sure_{first}").check().run()
    at.button(key="shoir_studies_delete").click().run()
    assert any("Nothing was changed" in str(item.value) for item in at.error)
    assert "unified_data" in at.session_state and at.session_state["unified_study_id"] == first


ONE_EXAMPLE_ROW = b"SKU,DailyDemand,LeadTimeDays,SafetyStock\nSKU-001,120,5,150\nMINE,7,2,9\n"


def test_template_rows_that_the_earlier_release_put_under_a_file_name_are_sample_data():
    state = as_the_earlier_release_saved_it(template().sort_values("DailyDemand").reset_index(drop=True),
                                            shoir_data_source="orders.csv · Sheet1", unified_source="orders.csv · Sheet1",
                                            unified_is_sample=False)
    assert unified.own_inputs(state)[0].empty


@pytest.mark.parametrize("file_hash", ["a" * 64, ""], ids=["with a file hash", "without one"])
def test_an_earlier_record_with_example_rows_keeps_the_name_of_its_file(file_hash):
    state = as_the_earlier_release_saved_it(template().sort_values("DailyDemand").reset_index(drop=True),
                                            shoir_data_source="orders.csv · Sheet1", shoir_data_hash=file_hash)
    unified.adopt_saved_provenance(state)
    assert state["shoir_data_status"] == "DEMO"
    assert "orders.csv" in state["shoir_data_source"] and "example rows" in state["shoir_data_source"]
    assert state["unified_source"] == state["shoir_data_source"]


def test_a_mark_left_behind_by_a_rollback_does_not_cover_a_later_record():
    state: dict = {}
    activate_dataset(state, pd.DataFrame({"SKU": ["MINE"]}), source="mine.csv", file_hash="b" * 64)
    # An earlier release, run again after a rollback, keeps the mark it does not know and records another table.
    state.update(as_the_earlier_release_saved_it(template().sort_values("DailyDemand").reset_index(drop=True),
                                                 shoir_data_version="import 2027-01-01 10:00:00 UTC"))
    assert unified.own_inputs(state)[0].empty


def test_a_file_of_the_user_that_holds_an_example_row_stays_theirs_after_a_study_is_opened(edge):
    at = workspace(sign_in("tenant-a"))
    at.button(key="ui_save_study").click().run()
    upload_on_home(home(at), "orders.csv", ONE_EXAMPLE_ROW)
    recorded = [at.session_state[key] for key in ("shoir_data_source", "shoir_data_hash", "shoir_data_status")]
    assert recorded[2] == "IMPORTED" and recorded[1]
    at.session_state["shoir_new_study_requested"] = True
    at.run()
    at.button(key="shoir_studies_open").click().run()
    for screen in (at, sign_in("tenant-a")):
        screen.run()
        assert [screen.session_state[key] for key in ("shoir_data_source", "shoir_data_hash", "shoir_data_status")] == recorded
