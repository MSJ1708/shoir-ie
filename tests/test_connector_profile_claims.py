"""A saved connector profile says only what was checked: the address format. Nothing is contacted."""
import sqlite3

import shoir_160


def test_a_profile_does_not_claim_a_connection_or_measured_speed():
    profile = shoir_160.connector_profile("Plant ERP", "REST", "https://example.test/api", "someone")
    assert profile["latency_ms"] is None and profile["error_rate"] is None
    assert "not contacted" in profile["status"]
    assert "Validated" not in profile["status"]


def test_a_nonsense_endpoint_needs_review():
    profile = shoir_160.connector_profile("X", "REST", "nonsense", "someone")
    assert profile["status"] == "Needs Review"


def test_a_profile_without_measurements_can_be_saved_with_blank_numbers(tmp_path):
    db = str(tmp_path / "w.db")
    profile = shoir_160.connector_profile("Plant ERP", "REST", "https://example.test/api", "someone")
    import shoir_records
    original = shoir_160._db
    shoir_160._db = lambda path="enterprise_full_workspace.db": sqlite3.connect(db)
    try:
        cid = shoir_160.save_connector(profile, db)
        row = sqlite3.connect(db).execute("select latency_ms, error_rate from os160_connectors where connector_id=?", (cid,)).fetchone()
    finally:
        shoir_160._db = original
    assert row == (None, None)


def test_no_connector_claims_more_than_a_stand_in_was_used():
    import shoir_enterprise_layer as ent

    assert set(ent.CONNECTOR_EVIDENCE) == set(ent.CONNECTOR_PROTOCOLS)
    # No provider sandbox and no customer system was ever used, so C3 and C4 would be false.
    assert set(ent.CONNECTOR_EVIDENCE.values()) <= {"C0", "C1", "C2"}
    assert "real SAP system" in ent.connector_readiness("sap", "ODATA") and "C2" in ent.connector_readiness("sap", "ODATA")
    assert ent.connector_readiness("X", "carrier pigeon").endswith(ent.CONNECTOR_LEVELS["C0"][1:])
    for system in ("SAP", "SQL"):
        assert "connected" not in ent.connector_readiness(system, "SQL").lower()


def test_the_connector_screen_can_be_reached_in_the_connectivity_hub(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(tmp_path)

    def hub():
        import streamlit as st
        from industrial_platform import render_module

        st.session_state["current_user"] = "tenant-a"
        render_module("Industrial Connectivity Hub", st.session_state.get("tier", "Enterprise"), "tenant-a")

    at = AppTest.from_function(hub, default_timeout=60).run()
    assert not at.exception and "conn_wizard_test" in [button.key for button in at.button]
    assert any("C2" in item.value or "C1" in item.value for item in at.caption)
    at.session_state["tier"] = "Starter Tier"
    at.run()
    assert "conn_wizard_test" not in [button.key for button in at.button]
