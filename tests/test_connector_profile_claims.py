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
