"""The tables that the app creates itself when it uses PostgreSQL directly. Runs only against a disposable database."""
from __future__ import annotations

import os
from disposable_postgres import checked_parts

import pytest

import durable_account_store as store

DATABASE_URL = os.environ.get("SHOIR_TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL or store.psycopg2 is None, reason="needs a disposable PostgreSQL in SHOIR_TEST_POSTGRES_URL",
)
TABLES = (
    "shoir_accounts", "shoir_subscription_requests", "shoir_referrals", "shoir_workspace_states",
    "shoir_research_studies", "shoir_research_runs",
)


@pytest.fixture
def database(monkeypatch):
    checked_parts(DATABASE_URL)
    admin = store.psycopg2.connect(DATABASE_URL, connect_timeout=5)
    admin.autocommit = True
    # A schema of its own, so that other database tests are not disturbed.
    with admin.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS direct_test CASCADE; CREATE SCHEMA direct_test")
        for role in ("anon", "authenticated"):
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,))
            if not cur.fetchone():
                cur.execute(f"CREATE ROLE {role} NOLOGIN")
            cur.execute(f"GRANT USAGE ON SCHEMA direct_test TO {role}")
            # What a Supabase project does for every new table.
            cur.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA direct_test GRANT ALL ON TABLES TO {role}")
    monkeypatch.setattr(store, "postgres_backend_configured", lambda: True)
    monkeypatch.setattr(store, "_pg_connect", lambda: store.psycopg2.connect(DATABASE_URL, options="-c search_path=direct_test"))
    yield admin
    with admin.cursor() as cur:
        cur.execute("DROP SCHEMA direct_test CASCADE")
    admin.close()


def _closed(database) -> dict[tuple[str, str], bool]:
    """For every table and public role: row security is on and the role has no right at all."""
    found = {}
    with database.cursor() as cur:
        for table in TABLES:
            cur.execute("SELECT relrowsecurity FROM pg_class WHERE oid = %s::regclass", (f"direct_test.{table}",))
            secured = cur.fetchone()[0]
            for role in ("anon", "authenticated"):
                rights = []
                for right in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    cur.execute("SELECT has_table_privilege(%s, %s, %s)", (role, f"direct_test.{table}", right))
                    rights.append(cur.fetchone()[0])
                assert secured == (not any(rights)), (table, role)  # Never half done.
                found[table, role] = secured
    return found


def test_public_api_roles_cannot_read_or_change_the_tables(database):
    store.ensure_remote_schema()
    store.ensure_remote_research_schema()
    assert all(_closed(database).values())


@pytest.mark.parametrize("switch", ["", "1"], ids=["not asked", "asked"])
def test_the_permissions_of_tables_that_were_there_change_only_when_asked(database, monkeypatch, switch):
    """They may belong to a live database. Starting a new release of the app must not change who may use them."""
    monkeypatch.delenv("SHOIR_LOCK_DIRECT_TABLES", raising=False)
    store.ensure_remote_schema()
    store.ensure_remote_research_schema()
    with database.cursor() as cur:  # As an earlier release left them.
        for table in TABLES:
            cur.execute(f"ALTER TABLE direct_test.{table} DISABLE ROW LEVEL SECURITY")
            cur.execute(f"GRANT ALL ON TABLE direct_test.{table} TO anon, authenticated")
    monkeypatch.setenv("SHOIR_LOCK_DIRECT_TABLES", switch)
    store.ensure_remote_schema()
    store.ensure_remote_research_schema()
    assert set(_closed(database).values()) == {bool(switch)}


def test_a_research_run_can_be_changed_only_by_its_owner(database):
    run = {"run_id": "RUN-1", "study_id": "ST-1", "research_id": "R-1", "experiment_code": "E1", "results_csv": "a"}
    store.upsert_remote_research_run({**run, "owner": "Tenant-A"})
    store.upsert_remote_research_run({**run, "owner": "tenant-a", "results_csv": "changed"})
    with pytest.raises(PermissionError):
        store.upsert_remote_research_run({**run, "owner": "tenant-b", "results_csv": "taken over"})
    assert [row["results_csv"] for row in store.remote_research_runs("tenant-a")] == ["changed"]
    assert store.remote_research_runs("tenant-b") == []


def test_a_workspace_is_stored_and_read_back(database, monkeypatch):
    monkeypatch.setattr(store, "edge_backend_configured", lambda: False)
    monkeypatch.setattr(store, "durable_backend_configured", lambda: True)
    assert store.load_remote_workspace("tenant-a") is None
    assert store.save_remote_workspace("Tenant-A", '{"note": 1}') and store.save_remote_workspace("tenant-a", '{"note": 2}')
    assert store.load_remote_workspace("TENANT-A") == '{"note": 2}' and store.load_remote_workspace("tenant-b") is None


def test_the_same_artifact_is_kept_once_and_only_its_workspace_can_change_it(database, monkeypatch):
    import shoir_enterprise_layer as layer

    monkeypatch.setattr(layer, "_remote", lambda: True)
    monkeypatch.setattr(layer, "_pg_connect", store._pg_connect)
    monkeypatch.setattr(layer, "ensure_enterprise_schema", lambda: None)
    with database.cursor() as cur:
        cur.execute("SELECT to_regnamespace('shoir_internal')")
        assert cur.fetchone() == (None,), "another test left its tables"
        cur.execute("""CREATE SCHEMA shoir_internal; CREATE TABLE shoir_internal.artifacts (artifact_id text PRIMARY KEY, workspace_id text NOT NULL,
            artifact_type text, name text, payload_json text, content_hash text, owner text, created_at timestamptz, updated_at timestamptz)""")
    stamps = iter(f"2026-01-01T00:00:0{second}+00:00" for second in range(9))
    monkeypatch.setattr(layer, "now_iso", lambda: next(stamps))

    def kept():
        with database.cursor() as cur:
            cur.execute("SELECT payload_json, owner, extract(second FROM updated_at)::int FROM shoir_internal.artifacts")
            return cur.fetchall()
    try:
        layer.record_artifact("tenant-a", "sample", "x", {"n": 1}, artifact_id="ART-1")
        layer.record_artifact("tenant-a", "sample", "x", {"n": 1}, artifact_id="ART-1")
        assert kept() == [('{"n":1}', "tenant-a", 0)]
        layer.record_artifact("tenant-a", "sample", "x", {"n": 1}, artifact_id="ART-1", read_again=True)
        assert kept() == [('{"n":1}', "tenant-a", 2)]
        layer.record_artifact("tenant-b", "sample", "x", {"n": 2}, artifact_id="ART-1", read_again=True)
        assert kept() == [('{"n":1}', "tenant-a", 2)]
    finally:
        with database.cursor() as cur:
            cur.execute("DROP SCHEMA shoir_internal CASCADE")


def test_the_digital_thread_keeps_removals_and_corrections_in_postgresql(database, monkeypatch, tmp_path):
    """The same cycle as in the tests with the local file, on the SQL that is used when the app talks to PostgreSQL."""
    import pandas as pd
    import streamlit as st

    import shoir_digital_thread as thread
    import shoir_enterprise_layer as layer

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(layer, "_remote", lambda: True)
    monkeypatch.setattr(layer, "_pg_connect", store._pg_connect)
    with database.cursor() as cur:
        cur.execute("SELECT to_regnamespace('shoir_internal')")
        assert cur.fetchone() == (None,), "another test left its tables"

    def table(*rows):
        monkeypatch.setattr(thread, "_safe_workspace_frames", lambda: [("Orders", pd.DataFrame(rows, columns=["Machine", "Product"]))])

    def new_session(owner="tenant-a"):
        st.session_state.clear()
        st.session_state["current_user"] = owner
        thread.ensure_thread_state(owner)
        return thread._restore_thread_from_canonical_store(owner)

    def links():
        known = {node["node_id"]: node for node in st.session_state["global_thread_nodes"]}
        pairs = [(known[edge["source_id"]], known[edge["target_id"]]) for edge in st.session_state["global_thread_edges"]]
        return {(a["name"], b["name"]) for a, b in pairs if (a["node_type"], b["node_type"]) == ("Asset", "Product")}

    try:
        new_session()
        table(("M1", "P1"), ("M2", "P2"))
        thread.sync_workspace_to_thread("tenant-a")
        assert st.session_state["_thread_store_away"] is False and links() == {("M1", "P1"), ("M2", "P2")}
        assert thread.remove_from_thread("tenant-a", nodes=[("Asset", "M2", "Orders")])
        assert new_session() and links() == {("M1", "P1")}
        thread.sync_workspace_to_thread("tenant-a")
        assert links() == {("M1", "P1")}, "a sync brings nothing back that was removed"
        assert layer.canonical_entities_frame("tenant-a", status="Removed", include_removed=True)["name"].tolist() == ["M2"]
        assert thread.put_back("tenant-a", nodes=[("Asset", "M2", "Orders")])
        table(("M3", "P1"), ("M2", "P2"))
        thread.sync_workspace_to_thread("tenant-a")
        assert new_session() and links() == {("M3", "P1"), ("M2", "P2")}
        assert not new_session("tenant-b") and links() == set()
    finally:
        st.session_state.clear()
        with database.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS shoir_internal CASCADE")
