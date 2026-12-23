"""One customer's records are out of reach of every other, and outlive the server's disk.

The screen tests drive the real ``app.py`` and pages. No storage service is contacted.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
import shoir_records as records
from fake_edge import FakeEdge

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = "Scenario Versioning & Comparison"


@pytest.fixture
def edge(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    fake = FakeEdge()
    monkeypatch.setattr(durable_account_store, "_edge_call", fake)
    return fake


def sign_in(user: str) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    at.text_input(key="signin_username_input").input(user)
    at.text_input(key="signin_password_input").input("synthetic")
    at.button(key="btn_sign_action").click().run()
    assert not at.exception
    return at


def open_module(at: AppTest, module: str) -> AppTest:
    from shoir_application_shell import _module_target_section

    at.session_state["_shoir_requested_module"] = module
    at.session_state["shoir_shell_section"] = _module_target_section(module)
    at.run()
    assert not at.exception
    return at


def press(at: AppTest, label: str) -> AppTest:
    next(button for button in at.button if label in button.label).click().run()
    assert not at.exception
    return at


def page(name: str, user: str | None, tier: str = "Enterprise Plus Tier ($399)") -> AppTest:
    at = AppTest.from_file(str(ROOT / "pages" / name), default_timeout=90)
    if user:
        at.session_state["authenticated"] = True
        at.session_state["current_user"] = user
        at.session_state["user_tier"] = tier
    return at.run()


def shown(at: AppTest) -> str:
    return " ".join(frame.value.to_csv() for frame in at.dataframe) + " ".join(str(item.value) for item in at.info)


def add_records(user: str, title: str) -> None:
    from industrial_platform import save_decision_card, save_scenario, scenario_table

    with records.acting_for(user):
        records.create_record_tables()
        save_scenario(title, "Baseline", {"budget": 1}, {"cost": 2}, user)
        save_decision_card({
            "title": title, "module": "test", "metrics": {}, "assumptions": [], "uncertainty": {},
            "created_at": "2026-01-01", "status": "Draft",
        }, user)
        assert list(scenario_table()["name"]) == [title]


def wipe_disk() -> None:
    shutil.rmtree(records.RECORDS_DIR)
    for file in Path(".").glob("enterprise_full_workspace.db*"):
        file.unlink()


# --- isolation -----------------------------------------------------------------

def test_a_customer_sees_only_their_own_scenarios_on_the_real_screens(edge):
    first = open_module(sign_in("tenant-a"), SCENARIOS)
    press(first, "Save Scenario Versions")
    assert ",tenant-a," in shown(first)
    second = open_module(sign_in("tenant-b"), SCENARIOS)
    assert "tenant-a" not in shown(second)


def test_the_command_center_shows_only_the_signed_in_customer(edge):
    add_records("tenant-a", "Plan of tenant A")
    assert "Plan of tenant A" in shown(page("Industrial_Platform_Command_Center.py", "tenant-a"))
    other = page("Industrial_Platform_Command_Center.py", "tenant-b")
    assert not other.exception
    assert "Plan of tenant A" not in shown(other)


def test_the_same_name_or_number_can_be_used_by_two_customers(edge):
    for user, quantity in (("tenant-a", 1), ("tenant-b", 2)):
        with records.acting_for(user):
            records.create_record_tables()
            with records.connect_records() as conn:
                conn.execute("INSERT INTO mes_work_orders(work_order, quantity) VALUES('WO-1', ?)", (quantity,))
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        assert conn.execute("SELECT quantity FROM mes_work_orders").fetchall() == [(1.0,)]


def test_a_user_name_cannot_choose_a_path():
    for name in ("../../etc/passwd", "a/b", "tenant-a\x00", "TENANT-A "):
        path = Path(records.records_path_for(name))
        assert path.parent == Path(records.RECORDS_DIR) and re.fullmatch(r"[0-9a-f]{40}\.db", path.name)
    assert records.records_path_for("Tenant-A") == records.records_path_for("tenant-a")
    with pytest.raises(ValueError):
        records.records_path_for(" ")


def test_a_background_job_writes_to_the_account_that_started_it(edge):
    def script():
        import time

        import streamlit as st

        from shoir_enterprise_layer import list_jobs, submit_background_job
        from shoir_records import connect_records

        def work(context):
            with connect_records() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS job_output(note TEXT)")
                conn.execute("INSERT INTO job_output VALUES('done')")
            return {"ok": True}

        user = st.session_state["current_user"]
        submit_background_job(user, "test", "test", {}, work)
        for _ in range(100):
            status = str(list_jobs(user)["status"].iloc[0])
            if status in {"Completed", "Failed"}:
                break
            time.sleep(0.05)
        st.info(status)

    at = AppTest.from_function(script, default_timeout=30)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "tenant-a"
    at.run()
    assert [item.value for item in at.info] == ["Completed"]
    with sqlite3.connect(records.records_path_for("tenant-a")) as conn:
        assert conn.execute("SELECT note FROM job_output").fetchall() == [("done",)]


def test_a_task_that_names_no_account_is_refused_while_the_app_runs(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("streamlit.runtime.exists", lambda: True)
    with pytest.raises(PermissionError):
        records.connect_records()


def test_no_customer_module_opens_the_shared_file_directly():
    allowed = {
        "app.py", "durable_account_store.py", "shoir_connector_guard.py", "shoir_records.py",
        "shoir_workspace_rbac.py", "workspace_persistence.py",
    }
    found = [
        file.name for file in [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")]
        if "sqlite3.connect(" in file.read_text(encoding="utf-8") and file.name not in allowed
    ]
    assert found == []


# --- pages opened by their own address -------------------------------------------

PAGES = ["Industrial_Engineering_Workbench.py", "Industrial_Platform_Command_Center.py", "Research_Quality_Center.py"]


@pytest.mark.parametrize("name", PAGES)
def test_a_page_shows_nothing_without_sign_in(edge, name, tmp_path):
    at = page(name, None)
    assert not at.exception
    assert [item.value for item in at.info] == ["Sign in to open this page."]
    assert not at.dataframe and not at.tabs and not at.metric
    assert not list(tmp_path.glob("**/*.db")), "no file is created for a visitor"


@pytest.mark.parametrize("name", PAGES)
def test_a_page_closes_when_the_subscription_has_ended(edge, name):
    at = AppTest.from_file(str(ROOT / "pages" / name), default_timeout=90)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "tenant-a"
    at.session_state["subscription_expires_at"] = "2020-01-01T00:00:00+00:00"
    at.run()
    assert "has ended" in at.info[0].value and not at.metric


def test_the_research_page_needs_the_research_pack(edge):
    assert "Research Pack" in page("Research_Quality_Center.py", "tenant-a", "Enterprise Tier ($199)").info[0].value
    allowed = page("Research_Quality_Center.py", "tenant-a", "Research Pack ($30 add-on)")
    assert not allowed.exception and allowed.tabs


# --- durability --------------------------------------------------------------------

def test_records_survive_a_wiped_disk(edge):
    at = sign_in("tenant-a")
    add_records("tenant-a", "Plan of tenant A")
    at.run()
    assert not at.exception
    assert "records:platform_scenarios" in edge.state("tenant-a")
    wipe_disk()
    sign_in("tenant-a")
    assert "Plan of tenant A" in shown(page("Industrial_Platform_Command_Center.py", "tenant-a"))
    sign_in("tenant-b")
    assert "Plan of tenant A" not in shown(page("Industrial_Platform_Command_Center.py", "tenant-b"))


def test_a_deleted_record_stays_deleted_after_a_restart(edge):
    at = sign_in("tenant-a")
    add_records("tenant-a", "Old plan")
    at.run()
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        conn.execute("DELETE FROM platform_scenarios")
    at.run()
    assert "records:platform_scenarios" not in edge.state("tenant-a")
    wipe_disk()
    sign_in("tenant-a")
    with sqlite3.connect(records.records_path_for("tenant-a")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM platform_scenarios").fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM platform_decisions").fetchone() == (1,)


@pytest.mark.parametrize("module", ["MILP Solvers", "Industrial Control Center", "Industrial Workbook"])
def test_viewing_a_page_again_saves_nothing(edge, module):
    at = open_module(sign_in("tenant-a"), module)
    at.run()
    before = sum(action == "workspace_save" for action, _ in edge.calls)
    at.run()
    assert sum(action == "workspace_save" for action, _ in edge.calls) == before


def test_records_a_release_cannot_read_are_kept(edge):
    at = sign_in("tenant-a")
    add_records("tenant-a", "Plan")
    at.run()
    stored, revision = edge.stored["tenant-a"]
    body = json.loads(stored)
    future = {"__type__": "records", "rows": 1, "sha256": "x", "value": "eA=="}
    body["records:table_of_a_newer_release"] = future
    edge.stored["tenant-a"] = (json.dumps(body), revision)
    wipe_disk()
    at = sign_in("tenant-a")
    at.session_state["my_note"] = "later work"
    at.run()
    after = edge.state("tenant-a")
    assert after["my_note"] == "later work"
    assert after["records:table_of_a_newer_release"] == future
    assert after["records:platform_scenarios"]["rows"] == 1


# --- the stored form -----------------------------------------------------------------

@pytest.fixture
def table(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        conn.execute("CREATE TABLE facility_departments(id TEXT PRIMARY KEY, value, note TEXT)")
    monkeypatch.setattr(records, "create_record_tables", lambda: _create("facility_departments"))
    return "facility_departments"


def _create(name):
    with records.connect_records() as conn:
        conn.execute(f"CREATE TABLE IF NOT EXISTS {name}(id TEXT PRIMARY KEY, value, note TEXT)")


def rows(user="tenant-a"):
    with sqlite3.connect(records.records_path_for(user)) as conn:
        return conn.execute("SELECT * FROM facility_departments ORDER BY id").fetchall()


def insert(*values):
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        conn.executemany("INSERT OR REPLACE INTO facility_departments VALUES(?,?,?)", values)


def test_every_kind_of_cell_comes_back_unchanged(table):
    cells = [("a", 1, "x\ny"), ("b", 0.1 + 0.2, None), ("c", b"\x00\xff", "نص"), ("d", float("inf"), ""), ("e", 2**62, "'\"")]
    insert(*cells)
    stored = records.export_records("tenant-a")
    shutil.rmtree(records.RECORDS_DIR)
    assert records.import_records("tenant-a", stored) == {}
    assert rows() == cells
    assert records.digest(records.export_records("tenant-a")) == records.digest(stored)


def test_work_not_yet_stored_is_kept_when_older_records_are_loaded(table):
    insert(("a", 1, "stored"))
    stored = records.export_records("tenant-a")
    records.mark_stored("tenant-a", records.digest(stored), records.digest(stored))
    insert(("a", 2, "newer"))
    assert records.import_records("tenant-a", stored) == {}
    assert rows() == [("a", 2, "newer")]


def test_a_newer_stored_version_replaces_a_file_with_nothing_unsaved(table):
    insert(("a", 1, "old"), ("b", 1, "deleted elsewhere"))
    old = records.digest(records.export_records("tenant-a"))
    records.mark_stored("tenant-a", old, old)
    newer = {table: records._pack_table(["id", "value", "note"], [("a", 2, "new")])}
    assert records.import_records("tenant-a", newer) == {}
    assert rows() == [("a", 2, "new")]


@pytest.mark.parametrize("damage", [
    {"value": "not base64"}, {"sha256": "0" * 64}, {"value": None},
])
def test_damaged_records_are_reported_and_change_nothing(table, damage):
    insert(("a", 1, "x"))
    item = {**records.export_records("tenant-a")[table], **damage}
    shutil.rmtree(records.RECORDS_DIR)
    assert records.import_records("tenant-a", {table: item, "other": "text"}) == {table: item, "other": "text"}
    assert rows() == []


def test_a_stored_table_name_cannot_carry_sql(table):
    item = records._pack_table(["id"], [("a",)])
    names = ['facility_departments"; DROP TABLE facility_departments; --', "users", "sqlite_master", "_records_sync"]
    stored = {name: item for name in names}
    assert set(records.import_records("tenant-a", stored)) == set(names)
    assert rows() == []


def test_stored_records_cannot_exhaust_memory(table, monkeypatch):
    monkeypatch.setattr(records, "_MAX_UNPACKED_BYTES", 1000)
    item = records._pack_table(["id", "value", "note"], [("a", 1, "x" * 5000)])
    assert set(records.import_records("tenant-a", {table: item})) == {table}


# --- tables ---------------------------------------------------------------------------

def test_every_customer_table_is_created_for_a_restore(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with records.acting_for("tenant-a"):
        records.create_record_tables()
    with sqlite3.connect(records.records_path_for("tenant-a")) as conn:
        created = set(records._tables(conn))
    managed = {"durable_account_store.py"}  # Its tables are in PostgreSQL.
    named = {
        name for file in [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")] if file.name not in managed
        for name in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)\b(?!\.)", file.read_text(encoding="utf-8"))
    }
    assert named - created - records.SHARED_TABLES == set()
    assert created & records.SHARED_TABLES == set()


def test_rows_from_earlier_releases_go_only_to_the_owner_they_name(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with sqlite3.connect(records.SHARED_DB) as conn:
        conn.executescript("""
            CREATE TABLE os160_projects(project_id TEXT PRIMARY KEY, name TEXT, owner TEXT);
            CREATE TABLE os160_project_snapshots(id INTEGER PRIMARY KEY, project_id TEXT, version INTEGER);
            CREATE TABLE control_tower_actions(action_id TEXT PRIMARY KEY, owner TEXT, created_by TEXT);
            CREATE TABLE mes_work_orders(work_order TEXT PRIMARY KEY, product TEXT);
            CREATE TABLE users(username TEXT, password TEXT);
            INSERT INTO os160_projects VALUES('P1','A plan','Tenant-A'),('P2','B plan','tenant-b');
            INSERT INTO os160_project_snapshots VALUES(1,'P1',1),(2,'P2',1);
            INSERT INTO control_tower_actions VALUES('X','tenant-a','tenant-b');
            INSERT INTO mes_work_orders VALUES('WO-1','names nobody');
            INSERT INTO users VALUES('tenant-a','hash');
        """)
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        assert records._tables(conn) == ["os160_project_snapshots", "os160_projects"]
        assert conn.execute("SELECT project_id FROM os160_projects").fetchall() == [("P1",)]
        assert conn.execute("SELECT project_id FROM os160_project_snapshots").fetchall() == [("P1",)]
    with sqlite3.connect(records.SHARED_DB) as conn:
        assert conn.execute("SELECT COUNT(*) FROM os160_projects").fetchone() == (2,), "the old file is not changed"
