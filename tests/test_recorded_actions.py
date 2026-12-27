"""A button does what its label says, and a message about saving matches what happened."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import shoir_records as records

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


def signed_in(at: AppTest) -> AppTest:
    at.session_state["authenticated"] = True
    at.session_state["subscription_expires_at"] = "2099-01-01T00:00:00+00:00"
    at.session_state["current_user"] = "tenant-a"
    at.session_state["user_tier"] = "Enterprise Plus Tier ($399)"
    return at.run()


def query(sql: str) -> list[tuple]:
    with sqlite3.connect(records.records_path_for("tenant-a")) as conn:
        return conn.execute(sql).fetchall()


def test_a_decision_can_be_approved_and_the_verdict_is_shown():
    at = AppTest.from_file(str(ROOT / "pages" / "Industrial_Engineering_Workbench.py"), default_timeout=60)
    at.session_state["last_decision_id"] = "DEC-1"
    signed_in(at)
    at.selectbox(key="workbench_module_selector").select("Governance · Engineering Decision Center").run()
    assert not at.exception
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        conn.execute("INSERT INTO platform_decisions(decision_id, title, status) VALUES('DEC-1', 'Packing line', 'Proposed')")
    at.button(key="wb_decision_needs_revision").click().run()
    assert not at.exception
    assert query("SELECT status FROM platform_decisions") == [("Needs Revision",)]
    assert query("SELECT decision_id, actor, action FROM decision_approvals") == [("DEC-1", "tenant-a", "Needs Revision")]
    assert any("DEC-1 is now Needs Revision" in item.value for item in at.success)


def test_a_study_snapshot_is_saved_and_a_logged_run_is_not_called_completed():
    def script():
        import pandas as pd

        from shoir_commercial import render_module_enrichment

        render_module_enrichment("MEIO Matrix", "Enterprise Plus", "tenant-a", pd.DataFrame({"SKU": ["A", "B"], "Demand": [1, 2]}))

    at = signed_in(AppTest.from_function(script, default_timeout=60))
    for prefix in ("ce_save_", "ce_auto_", "ce_job_"):
        next(button for button in at.button if str(button.key).startswith(prefix)).click().run()
        assert not at.exception
    assert len(query("SELECT * FROM experience_project_snapshots")) >= 1
    assert query("SELECT status, progress, owner FROM experience_jobs") == [("Logged", 0.0, "tenant-a")]


def test_the_mapped_figure_counts_the_columns_that_were_mapped():
    """Four columns: Demand, Quantity and Date are named by the contract, Zzz is not. No required field is missing.

    Counting the columns minus the missing required fields would say 4 of 4; the three mapped columns are 3 of 4.
    """
    def script():
        import pandas as pd

        from shoir_commercial import render_module_enrichment

        render_module_enrichment("MEIO Matrix", "Enterprise Plus", "tenant-a", pd.DataFrame({"Demand": [1], "Quantity": [2], "Date": ["2026-01-01"], "Zzz": [0]}))

    at = signed_in(AppTest.from_function(script, default_timeout=60))
    assert not at.exception
    assert {metric.label: metric.value for metric in at.metric}["Mapped"] == "3 of 4 columns"


@pytest.mark.parametrize("outcome, shown", [(True, "success"), (False, "warning"), (RuntimeError("down"), "warning")])
def test_excel_studio_does_not_claim_a_save_that_failed(outcome, shown):
    def script(outcome):
        import workspace_persistence
        from shoir_excel_studio import _excel_persist_result, _excel_report_save

        def save(*_):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        workspace_persistence.save_user_workspace = save
        _excel_report_save(_excel_persist_result("tenant-a", {"signature": "s", "cleaned_sheets": {}}), "Mappings approved.")

    import workspace_persistence

    original = workspace_persistence.save_user_workspace
    try:
        at = AppTest.from_function(script, args=(outcome,), default_timeout=60).run()
    finally:
        workspace_persistence.save_user_workspace = original
    assert not at.exception
    assert [item.value[:18] for item in getattr(at, shown)] == ["Mappings approved."]


@pytest.mark.parametrize("address", [
    "postgresql://reader:hunter2@db.example.test/plant", "host=db user=reader password=hunter2 dbname=plant",
    "Server=db;User Id=reader;Pwd=hunter2;", "Server=db;PASSWORD='hunter2 and more';", "https://api.example.test/v1?token=hunter2",
    "Server=db;Pwd={hunter2;x};",
])
def test_a_password_in_a_connector_address_is_never_stored(address):
    from shoir_160 import connector_profile, save_connector

    save_connector(connector_profile("Plant", "SQL", address, "tenant-a"))
    from shoir_enterprise_layer import record_connector_health

    record_connector_health("tenant-a", "Plant", "SQL", "SQL", address, "Configured")
    stored = b"".join(file.read_bytes() for file in Path(".").rglob("*.db*"))
    assert b"Plant" in stored and b"hunter2" not in stored


def test_the_collaboration_screen_stores_an_address_without_its_password():
    def script():
        from shoir_enterprise_integration import render_enterprise_integration

        render_enterprise_integration("Enterprise Plus Tier ($399)", "tenant-a")

    at = signed_in(AppTest.from_function(script, default_timeout=60))
    next(field for field in at.text_input if field.label == "Endpoint / DSN").input("host=db user=reader password=hunter2")
    next(button for button in at.button if "Register connector" in button.label).click().run()
    assert not at.exception
    assert query("SELECT endpoint FROM workspace_connectors") == [("host=db user=reader password=*** (shortened)",)]
