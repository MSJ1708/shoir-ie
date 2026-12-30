"""The study workspace says which figures are sample figures, and keeps them out of the downloads."""
from __future__ import annotations

import io
import json
import zipfile

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_unified_product as unified
from shoir_records import acting_for

USER = "study-owner"
# The sample figures of the three scenarios, typed out from the screen.
SAMPLE = [
    {"Scenario": "Baseline", "Cost": 100.0, "Service": 95.0, "Carbon": 100.0, "Risk": 10.0, "Capacity": 90.0},
    {"Scenario": "Scenario A", "Cost": 94.0, "Service": 97.0, "Carbon": 92.0, "Risk": 9.0, "Capacity": 94.0},
    {"Scenario": "Scenario B", "Cost": 88.0, "Service": 96.0, "Carbon": 86.0, "Risk": 12.0, "Capacity": 98.0},
]


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def workspace(**state) -> AppTest:
    def screen():
        from shoir_records import acting_for
        from shoir_unified_product import render_unified_workspace

        with acting_for("study-owner"):
            render_unified_workspace("Scenario Versioning & Comparison", "Enterprise Plus Tier", "study-owner")

    at = AppTest.from_function(screen, default_timeout=90)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception
    return at


def captions(at: AppTest) -> list:
    return [str(item.value) for item in at.caption]


def runs() -> list:
    with acting_for(USER), unified._db() as conn:
        return conn.execute("SELECT study_id,source_name,rows FROM unified_dataset_runs ORDER BY id").fetchall()


def test_without_a_dataset_no_check_is_reported():
    at = workspace(unified_study_id="PRJ-1")
    assert [item.label for item in at.metric if item.label in ("Data checks passed", "Rows")] == []
    assert any(str(item.value).startswith("No dataset is loaded.") for item in at.info)
    assert "unified_readiness_score" not in at.session_state and runs() == []


def test_the_starter_dataset_is_named_as_sample_and_is_no_run_of_the_study():
    at = workspace(unified_study_id="PRJ-1")
    at.button(key="ui_load_starter").click().run()
    assert not at.exception and "Starter dataset: sample figures, not your data." in captions(at) and runs() == []


def test_drawing_the_page_again_adds_no_second_run_of_the_same_data():
    data = pd.DataFrame({"Station": ["S1", "S2"], "Seconds": [41.0, 38.0]})
    at = workspace(unified_study_id="PRJ-1", unified_data=data, unified_source="line.csv")
    at.run()
    assert runs() == [("PRJ-1", "line.csv", 2)]
    at.session_state["unified_data"] = pd.concat([data, data.iloc[:1]], ignore_index=True)
    at.run()
    assert runs() == [("PRJ-1", "line.csv", 2), ("PRJ-1", "line.csv", 3)]


def test_sample_figures_are_labelled_until_they_are_replaced():
    shown = captions(workspace())
    assert "Sample figures, shown so you can see the layout. Type your own over them before you use a result." in shown
    assert "Sample figures, not your data." in shown  # the showcase
    assert "Sample figures. Type your own measured values over them." in shown  # before and after
    own = captions(workspace(unified_scenarios=pd.DataFrame([{"Scenario": "Today", "Cost": 5.0}])))
    assert not any(text.startswith("Sample figures, ") for text in own)


def test_the_downloads_hold_only_what_the_user_brought():
    nothing = unified.own_inputs({})
    assert nothing[0].empty and nothing[1].empty and len(nothing[2]) == 2
    starter = unified.own_inputs({"unified_data": pd.DataFrame({"a": [1]}), "unified_source": "Shoir-IE starter dataset",
                                  "unified_scenarios": pd.DataFrame(SAMPLE)})
    assert starter[0].empty and starter[1].empty and len(starter[2]) == 2
    data, table = pd.DataFrame({"a": [7]}), pd.DataFrame([{"Scenario": "Today", "Cost": 5.0}])
    own = unified.own_inputs({"unified_data": data, "unified_source": "mine.csv", "unified_scenarios": table})
    assert own[0] is data and own[1] is table and own[2] == []
    pack = unified.evidence_bundle({}, nothing[0], nothing[1], pd.DataFrame(), unified.assess_data_readiness(nothing[0]), USER)
    with zipfile.ZipFile(io.BytesIO(pack)) as archive:
        assert b"Scenario" not in archive.read("scenario_comparison.csv") and b"Demand" not in archive.read("input_data.csv")


def test_the_export_screen_says_what_is_left_out():
    at = workspace()
    notes = [str(item.value) for item in at.info if str(item.value).startswith("Left out")]
    assert notes == ["Left out of the downloads: no dataset of your own is loaded; the scenario table holds no figures of your own."]


# --- whose data the workspace holds ---------------------------------------------------

from shoir_first_steps import SAMPLE_SOURCE, sample_table  # noqa: E402
from shoir_lineage import activate_dataset  # noqa: E402


def studies_of(owner: str = USER) -> list:
    with acting_for(owner), unified._db() as conn:
        return conn.execute("SELECT project_id,name,payload_json FROM experience_projects WHERE owner=? ORDER BY rowid", (owner,)).fetchall()


def shared(table: pd.DataFrame, source: str, status: str = "IMPORTED", before: dict | None = None) -> dict:
    """The session after another tool has made ``table`` the shared dataset."""
    state = dict(before or {})
    activate_dataset(state, table, source=source, status=status)
    return state


def test_a_file_imported_in_another_tool_after_the_starter_is_the_users_data():
    orders = pd.DataFrame({"Item": ["X"], "Quantity": [3]})
    state = shared(orders, "orders.csv", before={"unified_source": "Shoir-IE starter dataset", "unified_study_id": "PRJ-1"})
    data, _, left_out = unified.own_inputs(state)
    assert data.equals(orders) and "no dataset of your own is loaded" not in left_out
    at = workspace(**state)
    assert not any("sample figures, not your data" in text for text in captions(at) if text.startswith("Starter"))
    assert runs() == [("PRJ-1", "orders.csv", 1)]


def test_the_apps_own_sample_is_not_exported_or_recorded_as_the_users_data():
    state = shared(sample_table(), SAMPLE_SOURCE, "DEMO", before={"unified_study_id": "PRJ-1"})
    data, _, left_out = unified.own_inputs(state)
    assert data.empty and "no dataset of your own is loaded" in left_out
    at = workspace(**state)
    assert runs() == [] and "Sample data: the figures are not yours." in captions(at)


def test_a_sample_saved_before_this_release_is_still_left_out():
    data, _, left_out = unified.own_inputs({"unified_data": sample_table(), "shoir_data_status": "DEMO"})
    assert data.empty and "no dataset of your own is loaded" in left_out


def test_after_the_sample_is_removed_no_dataset_is_reported():
    at = workspace(**shared(pd.DataFrame(), "", ""))
    assert [item.label for item in at.metric if item.label in ("Data checks passed", "Rows")] == []
    assert any(str(item.value).startswith("No dataset is loaded.") for item in at.info)


def test_an_upload_in_the_workspace_is_recorded_as_an_import_of_that_file():
    at = workspace(unified_study_id="PRJ-1", **{"shoir_data_status": "DEMO", "unified_is_sample": True})
    at.file_uploader(key="ui_data_upload").upload("mine.csv", b"Item,Quantity\nX,3\n", "text/csv").run()
    assert not at.exception
    assert at.session_state["shoir_data_source"] == "mine.csv" and at.session_state["shoir_data_status"] == "IMPORTED"
    held = {key: at.session_state[key] for key in ("unified_data", "unified_source", "unified_is_sample", "unified_scenarios")}
    assert unified.own_inputs(held)[2] == ["the scenario table holds no figures of your own"]
    assert runs() == [("PRJ-1", "mine.csv", 1)]
    # Another tool then makes another file the shared one. The held upload must not take it back.
    activate_dataset(at.session_state, pd.DataFrame({"Item": ["Y", "Z"]}), source="later.csv")
    at.run()
    assert at.session_state["shoir_data_source"] == "later.csv" and runs()[-1] == ("PRJ-1", "later.csv", 2)


def test_saving_an_open_study_again_changes_it_and_a_new_one_is_a_separate_choice():
    at = workspace()
    at.text_input(key="ui_study_title").set_value("First title").run()
    at.button(key="ui_save_study").click().run()
    first = at.session_state["unified_study_id"]
    at.text_input(key="ui_study_title").set_value("Better title").run()
    at.text_area(key="ui_study_objective").set_value("Shorter cycle").run()
    at.button(key="ui_save_study").click().run()
    assert not at.exception and at.session_state["unified_study_id"] == first
    assert [(row[0], row[1], json.loads(row[2])["objective"]) for row in studies_of()] == [(first, "Better title", "Shorter cycle")]
    at.button(key="ui_save_study_new").click().run()
    assert not at.exception and at.session_state["unified_study_id"] != first
    assert [row[1] for row in studies_of()] == ["Better title", "Better title"]


def test_the_scenario_table_saved_on_the_screen_keeps_its_text_column():
    table = pd.DataFrame([{"Scenario": "Today", "Cost": 5.0, "Note": "measured"}])
    at = workspace(unified_scenarios=table)
    at.button(key="ui_save_study").click().run()
    at.button(key="ui_save_scenarios").click().run()
    with acting_for(USER):
        saved = unified.load_scenario_table(at.session_state["unified_study_id"])
    pd.testing.assert_frame_equal(saved, table)
