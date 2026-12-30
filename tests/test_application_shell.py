import json
import os
import sqlite3

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_excel_studio as studio
from shoir_application_shell import (
    PASTED_SPEC_UPDATES,
    PROVENANCE_STATES,
    _flatten_variance,
    data_readiness,
    ensure_shell_schema,
    infer_provenance,
    module_group,
    build_module_index,
)


def test_readiness_identifies_missing_and_duplicates():
    df = pd.DataFrame({"Asset ID": ["A1", "A1", "A2", "A3"], "Qty": [10, 10, None, 20]})
    result = data_readiness(df)
    assert result["rows"] == 4
    assert result["columns"] == 2
    assert result["duplicate_pct"] > 0
    assert result["missing_pct"] > 0
    assert 0 <= result["score"] <= 100


def test_module_groups_cover_core_engineering_families():
    assert module_group("Excel Data Cleaning & Import") == "Data"
    assert module_group("Fleet Routing") == "Supply Chain"
    assert module_group("Quality Control, Six Sigma & Reliability") == "Quality"
    assert module_group("Digital Twin & Discrete-Event Simulation") == "Maintenance"
    assert module_group("Statistical Hypothesis Testing") == "Research"
    assert module_group("Engineering Decision Center") == "Platform & Governance"


def test_module_index_is_searchable_metadata():
    index = build_module_index(["MILP Solvers", "Excel Data Cleaning & Import", "Experiment Engine"])
    assert list(index["Module"]) == ["MILP Solvers", "Excel Data Cleaning & Import", "Experiment Engine"]
    assert set(index["Group"]) == {"Optimization", "Data", "Research"}


def test_provenance_states_are_explicit():
    assert set(PROVENANCE_STATES) == {"LIVE", "IMPORTED", "SIMULATED", "DEMO"}
    assert "provenance_state_contract" in PASTED_SPEC_UPDATES
    assert "presentation_mode" in PASTED_SPEC_UPDATES


def test_variance_calculation_is_numeric_and_traceable():
    expected = {"Throughput": 100, "Cost": 120}
    actual = {"Throughput": 112, "Cost": 126}
    result = _flatten_variance(expected, actual)
    assert result.loc[result["Metric"] == "Throughput", "Variance"].iloc[0] == 12
    assert result.loc[result["Metric"] == "Cost", "Variance %"].iloc[0] == 5


def test_shell_schema_can_be_created(tmp_path):
    db = tmp_path / "shell.db"
    ensure_shell_schema(str(db))
    with sqlite3.connect(db) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert "shoir_shell_decision_outcomes" in tables


# --- where the shared table came from ----------------------------------------------


def _header():
    from shoir_application_shell import render_application_header

    render_application_header("synthetic-user", "Starter Tier", "IoT Digital Twin")


def _strip(at) -> str:
    assert not at.exception
    return next(item.value for item in at.markdown if 'class="shoir-shell-top"' in item.value)


def test_a_table_nobody_imported_is_not_called_imported_or_named_by_its_variable():
    at = AppTest.from_function(_header, default_timeout=60)
    at.session_state["industrial_workbook_current_df"] = pd.DataFrame({"Item": ["A"], "Quantity": [10]})  # Example rows of a module.
    strip = _strip(at.run())
    assert "Industrial Workbook sheet (source not recorded)" in strip and ">DEMO<" in strip
    assert "IMPORTED" not in strip and "industrial_workbook_current_df" not in strip


def test_a_screen_with_no_imported_file_says_its_starting_values_are_examples():
    from shoir_application_shell import EXAMPLE_VALUES_NOTE

    at = AppTest.from_function(_header, default_timeout=60).run()
    assert [item.value for item in at.caption].count(EXAMPLE_VALUES_NOTE) == 1
    assert [item.value for item in at.run().caption].count(EXAMPLE_VALUES_NOTE) == 1  # Still once on the next run.

    at = AppTest.from_function(_header, default_timeout=60)
    at.session_state["shoir_data_source"], at.session_state["shoir_data_status"] = "orders.csv", "IMPORTED"
    assert EXAMPLE_VALUES_NOTE not in [item.value for item in at.run().caption]


def test_an_import_in_the_industrial_workbook_is_recorded_with_its_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def screen():
        from shoir_application_shell import render_application_header
        from shoir_industrial_workbook import render_industrial_workbook

        render_industrial_workbook("Enterprise Plus Tier", "synthetic-user")
        render_application_header("synthetic-user", "Enterprise Plus Tier", "Industrial Workbook")

    at = AppTest.from_function(screen, default_timeout=120).run()
    at.file_uploader(key="industrial_workbook_upload_v2").upload("orders.csv", b"Item,Quantity\nX,3\nY,4\n", "text/csv").run()
    assert not at.exception
    assert at.session_state["shoir_data_source"].startswith("orders.csv") and at.session_state["shoir_data_status"] == "IMPORTED"
    assert list(at.session_state["universal_active_dataset"]["Quantity"]) == [3, 4]
    strip = _strip(at)
    assert "orders.csv" in strip and ">IMPORTED<" in strip


def test_activating_a_cleaned_table_records_the_file_it_came_from():
    def screen():
        import shoir_excel_studio as studio

        studio.render_excel_data_cleaning_studio("Enterprise Plus Tier", "synthetic-user")

    at = AppTest.from_function(screen, default_timeout=120)
    at.session_state["excel_studio_result"] = studio.process_uploaded_workbook(b"Item,Quantity\nX,3\nY,4\n", "stock.csv")
    at.session_state["shoir_data_source"] = "an earlier file.xlsx"  # What the last table came from must not stay.
    at.run()
    next(button for button in at.button if str(button.key).startswith("excel_studio_activate_final_")).click().run()
    assert not at.exception
    assert at.session_state["shoir_data_source"].startswith("Excel Data Cleaning & Import: stock.csv")
    assert at.session_state["shoir_data_status"] == "IMPORTED" and list(at.session_state["universal_active_dataset"]["Quantity"]) == [3, 4]


def test_a_file_ingested_in_the_data_platform_is_recorded_as_the_shared_dataset(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def screen():
        from shoir_records import acting_for
        from industrial_platform import render_module

        with acting_for("synthetic-user"):
            render_module("Industrial Data Platform", "Enterprise Plus Tier", "synthetic-user")

    at = AppTest.from_function(screen, default_timeout=120).run()
    at.file_uploader(key="data_platform_upload").upload("orders.csv", b"Item,Quantity\nX,3\nY,4\n", "text/csv").run()
    assert not at.exception
    assert at.session_state["shoir_data_source"] == "orders.csv" and at.session_state["shoir_data_status"] == "IMPORTED"
    assert list(at.session_state["universal_active_dataset"]["Quantity"]) == [3, 4]

def test_the_header_claims_no_more_than_it_knows_about_imports():
    from shoir_application_shell import EXAMPLE_VALUES_NOTE

    assert not EXAMPLE_VALUES_NOTE.startswith("No file has been imported")
    at = AppTest.from_function(_header, default_timeout=60)
    at.session_state["industrial_workbook_current_df"] = pd.DataFrame({"Item": ["A"]})
    strip = _strip(at.run())
    assert "Industrial Workbook sheet (source not recorded)" in strip and "(not imported)" not in strip


@pytest.mark.parametrize("screen, key", [("workspace", "ui_data_upload"), ("platform", "data_platform_upload")])
def test_the_header_names_an_upload_on_the_run_that_follows_it(tmp_path, monkeypatch, screen, key):
    """The header is drawn before the tool below it, so the file must be recorded before the page is drawn."""
    monkeypatch.chdir(tmp_path)

    def workspace():
        from shoir_application_shell import render_application_header
        from shoir_records import acting_for
        from shoir_unified_product import render_unified_workspace

        with acting_for("synthetic-user"):
            render_application_header("synthetic-user", "Enterprise Plus Tier", "Industrial Data Platform")
            render_unified_workspace("Industrial Data Platform", "Enterprise Plus Tier", "synthetic-user")

    def platform():
        from industrial_platform import render_module
        from shoir_application_shell import render_application_header
        from shoir_records import acting_for

        with acting_for("synthetic-user"):
            render_application_header("synthetic-user", "Enterprise Plus Tier", "Industrial Data Platform")
            render_module("Industrial Data Platform", "Enterprise Plus Tier", "synthetic-user")

    at = AppTest.from_function({"workspace": workspace, "platform": platform}[screen], default_timeout=120).run()
    at.file_uploader(key=key).upload("orders.csv", b"Item,Quantity\nX,3\nY,4\n", "text/csv").run()
    strip = _strip(at)
    assert "orders.csv" in strip and ">IMPORTED<" in strip


@pytest.mark.parametrize("name, content", [
    ("orders.csv", b"\x89PNG\r\n\x1a\n\x00\x00"), ("orders.xlsx", b"Item,Quantity\nX,3\n"),
])
def test_a_file_that_fails_the_upload_check_is_not_recorded(name, content):
    from shoir_lineage import take_upload

    class Upload:
        def __init__(self):
            self.name, self.file_id = name, "one"

        def getvalue(self):
            return content

        def getbuffer(self):
            return memoryview(content)

    state = {"widget": Upload()}
    take_upload(state, "widget", "study_workspace")
    assert list(state) == ["widget"]


def test_a_typed_scenario_table_is_not_called_simulated():
    at = AppTest.from_function(_header, default_timeout=60)
    at.session_state["unified_scenarios"] = pd.DataFrame([{"Scenario": "Today", "Cost": 5.0}])  # Typed, not computed.
    strip = _strip(at.run())
    assert ">DEMO<" in strip and "SIMULATED" not in strip
