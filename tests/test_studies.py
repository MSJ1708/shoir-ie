"""Studies: open, copy, archive, bring back and delete, for the signed-in account only."""
from __future__ import annotations

import json
import sqlite3

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_studies as studies
from industrial_experience import _db, ensure_experience_db, save_project
from shoir_records import acting_for
from shoir_unified_product import ensure_unified_db, load_saved_scenarios, load_scenario_table, save_scenario_table
from test_customer_records import edge, sign_in  # noqa: F401

OWNER, OTHER = "study-owner", "other-account"


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def study_with_entries(name: str = "Line 2 balance") -> str:
    ensure_experience_db()
    ensure_unified_db()
    study = save_project(name, "Industrial Workbook", OWNER, {"objective": "shorter cycle"})
    with _db() as conn:
        conn.execute("INSERT INTO unified_scenario_values(study_id,scenario,metric,value,unit,created_at) VALUES(?,?,?,?,?,?)",
                     (study, "A", "cycle", 42.0, "s", "2026-01-01"))
        conn.execute("INSERT INTO unified_implementation_actions(action_id,study_id,action) VALUES(?,?,?)", ("ACT-1", study, "move bench"))
        conn.execute("INSERT INTO unified_dataset_runs(study_id,source_name) VALUES(?,?)", (study, "line2.csv"))
    return study


def rows_of(study: str) -> list:
    with _db() as conn:
        return [conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {key}=?", (study,)).fetchone()[0] for table, key in (
            ("experience_projects", "project_id"), ("experience_project_snapshots", "project_id"), ("unified_scenario_values", "study_id"),
            ("unified_implementation_actions", "study_id"), ("unified_dataset_runs", "study_id"))]


def test_a_copy_has_the_inputs_scenarios_and_actions_but_not_the_runs():
    with acting_for(OWNER):
        original = study_with_entries()
        copy = studies.duplicate_study(original, OWNER)
        assert copy != original
        assert rows_of(copy) == [1, 1, 1, 1, 0] and rows_of(original) == [1, 1, 1, 1, 1]
        with _db() as conn:
            name, payload = conn.execute("SELECT name,payload_json FROM experience_projects WHERE project_id=?", (copy,)).fetchone()
        assert name == "Line 2 balance (copy)" and json.loads(payload) == {"objective": "shorter cycle"}


def test_an_archived_study_leaves_the_list_and_can_be_brought_back():
    with acting_for(OWNER):
        study = study_with_entries()
        studies.set_archived(study, OWNER, True)
        assert studies.list_studies(OWNER) == [] and [item["id"] for item in studies.list_studies(OWNER, archived=True)] == [study]
        studies.set_archived(study, OWNER, False)
        assert [item["id"] for item in studies.list_studies(OWNER)] == [study]


def test_delete_removes_the_study_and_everything_that_belongs_to_it():
    with acting_for(OWNER):
        study, kept = study_with_entries(), save_project("Keep me", "Industrial Workbook", OWNER, {})
        studies.delete_study(study, OWNER)
        assert rows_of(study) == [0, 0, 0, 0, 0] and [item["id"] for item in studies.list_studies(OWNER)] == [kept]


def test_a_study_with_a_research_protocol_is_not_deleted():
    with acting_for(OWNER):
        ensure_experience_db()
        ensure_unified_db()
        study = save_project("Trial", "Experiment Lab", OWNER, {"research_protocol": {"title": "Trial"}})
        assert studies.list_studies(OWNER)[0]["protocol"]
        with pytest.raises(ValueError, match="research protocol"):
            studies.delete_study(study, OWNER)
        assert rows_of(study)[:2] == [1, 1]


def test_another_account_cannot_see_change_or_delete_a_study():
    with acting_for(OWNER):
        study = study_with_entries()
    for account in (OTHER, OWNER):  # in their own file, and naming the other account as owner inside the owner's file
        with acting_for(account):
            assert studies.list_studies(OTHER) == []
            for act in (studies.delete_study, studies.duplicate_study, lambda s, o: studies.set_archived(s, o, True)):
                with pytest.raises(PermissionError):
                    act(study, OTHER)
    with acting_for(OWNER):
        assert rows_of(study) == [1, 1, 1, 1, 1] and len(studies.list_studies(OWNER)) == 1


def panel() -> AppTest:
    def screen():
        import streamlit as st

        st.session_state.setdefault("authenticated", True)
        st.session_state.setdefault("current_user", "study-owner")
        from shoir_studies import render_studies

        render_studies("study-owner", lambda module: st.session_state.update(opened=module))

    return AppTest.from_function(screen, default_timeout=60).run()


def test_the_panel_deletes_only_after_the_box_is_ticked():
    with acting_for(OWNER):
        study = study_with_entries()
    at = panel()
    assert not at.exception and at.button(key="shoir_studies_delete").disabled
    at.checkbox(key=f"shoir_studies_sure_{study}").check().run()
    at.button(key="shoir_studies_delete").click().run()
    assert not at.exception and [item.value for item in at.success] == ["Deleted “Line 2 balance”."]
    with acting_for(OWNER):
        assert studies.list_studies(OWNER) == []


def test_the_panel_opens_the_study_in_its_module():
    with acting_for(OWNER):
        study = study_with_entries()
    at = panel()
    at.session_state["unified_scenarios"] = "the table of another study"
    at.session_state["unified_decision_id"] = "DEC-OTHER"
    at.button(key="shoir_studies_open").click().run()
    assert at.session_state["opened"] == "Industrial Workbook" and at.session_state["unified_study_id"] == study
    assert at.session_state["unified_title"] == "Line 2 balance" and at.session_state["unified_objective"] == "shorter cycle"
    assert at.session_state["unified_scenarios"].to_dict("records") == [{"Scenario": "A", "cycle": 42.0}]
    assert "unified_decision_id" not in at.session_state


def test_opening_a_study_without_saved_scenarios_keeps_no_other_table():
    with acting_for(OWNER):
        ensure_experience_db()
        ensure_unified_db()
        save_project("Empty", "Industrial Workbook", OWNER, {})
    at = panel()
    at.session_state["unified_scenarios"] = "the table of another study"
    at.session_state["unified_objective"] = "another objective"
    at.button(key="shoir_studies_open").click().run()
    assert not at.exception and "unified_scenarios" not in at.session_state and "unified_objective" not in at.session_state


def test_a_saved_table_comes_back_in_the_order_it_was_saved():
    table = pd.DataFrame([{"Scenario": "Today", "Risk": 3.0, "Cost": 10.0}, {"Scenario": "Option 1", "Risk": 2.0, "Cost": 8.0}])
    with acting_for(OWNER):
        study = save_project("Order", "Industrial Workbook", OWNER, {})
        save_scenario_table(study, table)
        loaded = load_scenario_table(study)
        copied = load_scenario_table(studies.duplicate_study(study, OWNER))
    for found in (loaded, copied):
        assert list(found.columns) == ["Scenario", "Risk", "Cost"] and found.to_dict("records") == table.to_dict("records")


def test_a_copy_that_fails_half_way_leaves_nothing_behind():
    with acting_for(OWNER):
        study = study_with_entries()
        with _db() as conn:  # the second table of the copy refuses the row
            conn.execute("CREATE TRIGGER stop_actions BEFORE INSERT ON unified_implementation_actions BEGIN SELECT RAISE(ABORT, 'stopped'); END")
        with pytest.raises(sqlite3.IntegrityError, match="stopped"):
            studies.duplicate_study(study, OWNER)
        assert [item["id"] for item in studies.list_studies(OWNER)] == [study]
        with _db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM unified_scenario_values").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM experience_project_snapshots").fetchone()[0] == 1


def test_in_the_application_an_opened_study_shows_its_saved_scenarios(edge):  # noqa: F811
    at = sign_in("tenant-a")
    with acting_for("tenant-a"):
        ensure_experience_db()
        ensure_unified_db()
        study = save_project("Cell 4 rebalance", "Scenario Versioning & Comparison", "tenant-a", {"objective": "less walking"})
        save_scenario_table(study, pd.DataFrame([{"Scenario": "Today", "Cost": 61.0}, {"Scenario": "New cell", "Cost": 47.0}]))
    at.session_state["shoir_new_study_requested"] = True
    at.run()
    at.button(key="shoir_studies_open").click().run()
    assert not at.exception
    assert "Scenario Laboratory" in " ".join(str(item.value) for item in at.markdown)
    assert at.text_input(key="ui_study_title").value == "Cell 4 rebalance"
    assert at.text_area(key="ui_study_objective").value == "less walking"
    assert at.session_state["unified_scenarios"].to_dict("records") == [{"Scenario": "Today", "Cost": 61.0}, {"Scenario": "New cell", "Cost": 47.0}]


# --- what "Save Scenario Set" keeps ---------------------------------------------------


@pytest.mark.parametrize("table", [
    pd.DataFrame([{"Scenario": "Today", "Cost": 61.0, "Note": "as measured"},
                  {"Scenario": "Opt", "Cost": 8.0, "Note": "one operator"},
                  {"Scenario": "Opt", "Cost": 7.0, "Note": "two operators"}]),
    pd.DataFrame([{"Scenario": "Today", "Layout": "U cell"}, {"Scenario": "Option", "Layout": "Line"}]),
    pd.DataFrame({"Scenario": ["Today", "Option"], "Cost": [float("nan"), float("nan")]}),
], ids=["text column and a repeated name", "text only", "no number typed yet"])
def test_every_cell_of_a_saved_scenario_table_comes_back(table):
    with acting_for(OWNER):
        ensure_experience_db()
        study = save_project("Whole table", "Industrial Workbook", OWNER, {})
        save_scenario_table(study, pd.DataFrame([{"Scenario": "Earlier", "Cost": 1.0}]))
        save_scenario_table(study, table)
        pd.testing.assert_frame_equal(load_scenario_table(study), table)
        pd.testing.assert_frame_equal(studies.study_inputs(study, OWNER)["scenarios"], table)
        copy = studies.duplicate_study(study, OWNER)
        pd.testing.assert_frame_equal(load_scenario_table(copy), table)
        studies.delete_study(study, OWNER)
        assert load_saved_scenarios(study) is None


def test_numbers_saved_later_by_an_earlier_release_are_not_hidden_by_the_stored_table():
    with acting_for(OWNER):
        ensure_experience_db()
        study = save_project("Rolled back", "Industrial Workbook", OWNER, {})
        save_scenario_table(study, pd.DataFrame([{"Scenario": "Old", "Cost": 1.0}]))
        with _db() as conn:  # an earlier release replaces the number rows and knows no other table
            conn.execute("DELETE FROM unified_scenario_values WHERE study_id=?", (study,))
            conn.execute("INSERT INTO unified_scenario_values(study_id,scenario,metric,value,unit,created_at) VALUES(?,?,?,?,?,?)",
                         (study, "Newer", "Cost", 2.0, "", "2999-01-01T00:00:00+00:00"))
        assert load_scenario_table(study).to_dict("records") == [{"Scenario": "Newer", "Cost": 2.0}]


def test_a_copy_of_a_study_with_a_protocol_can_be_deleted_and_the_original_cannot():
    with acting_for(OWNER):
        ensure_experience_db()
        study = save_project("Trial", "Experiment Lab", OWNER, {"objective": "test", "research_protocol": {"title": "Trial"}})
        copy = studies.duplicate_study(study, OWNER)
        studies.delete_study(copy, OWNER)
        assert [item["id"] for item in studies.list_studies(OWNER)] == [study]
        with pytest.raises(ValueError, match="research protocol"):
            studies.delete_study(study, OWNER)


def test_opening_a_study_leaves_no_dataset_of_another_study():
    with acting_for(OWNER):
        study = study_with_entries()
    at = panel()
    for key, value in {"unified_data": pd.DataFrame({"a": [1]}), "unified_source": "for_another_study.csv",
                       "unified_is_sample": False, "unified_readiness_score": 80.0, "unified_scenario_count": 3}.items():
        at.session_state[key] = value
    at.button(key="shoir_studies_open").click().run()
    assert at.session_state["unified_study_id"] == study
    assert not [key for key in ("unified_data", "unified_source", "unified_is_sample", "unified_readiness_score",
                                "unified_scenario_count") if key in at.session_state]
