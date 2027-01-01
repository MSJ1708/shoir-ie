"""One customer's records are out of reach of every other, and outlive the server's disk.

The screen tests drive the real ``app.py`` and pages. No storage service is contacted.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
import sqlite3
import threading
import time
import tracemalloc
import zlib
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
import shoir_records as records
from fake_edge import FakeEdge

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = "Scenario Versioning & Comparison"
NEVER = "2099-01-01T00:00:00+00:00"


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
        at.session_state["subscription_expires_at"] = NEVER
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


def test_the_owner_account_has_no_end_date_for_pages(edge):
    """The main app and the edge function already exempt it; the pages said the subscription had ended."""
    at = AppTest.from_file(str(ROOT / "pages" / PAGES[1]), default_timeout=90)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "sho"
    at.session_state["subscription_expires_at"] = "2020-01-01T00:00:00+00:00"
    at.run()
    assert not at.exception and not [item.value for item in at.info if "ended" in item.value]


@pytest.mark.parametrize("name", PAGES)
def test_a_page_closes_when_the_subscription_has_ended(edge, name):
    at = AppTest.from_file(str(ROOT / "pages" / name), default_timeout=90)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "tenant-a"
    at.session_state["subscription_expires_at"] = "2020-01-01T00:00:00+00:00"
    at.run()
    assert "has ended" in at.info[0].value and not at.metric


@pytest.mark.parametrize("ends", [None, "", "soon", "01/01/2020"])
def test_a_page_stays_closed_when_the_end_date_is_not_known(edge, ends):
    at = AppTest.from_file(str(ROOT / "pages" / PAGES[0]), default_timeout=90)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "tenant-a"
    at.session_state["subscription_expires_at"] = ends
    at.run()
    assert at.info and not at.metric and not at.tabs


def test_the_research_page_needs_the_research_pack(edge):
    assert "Research Pack" in page("Research_Quality_Center.py", "tenant-a", "Enterprise Tier ($199)").info[0].value
    allowed = page("Research_Quality_Center.py", "tenant-a", "Starter Tier ($29) + Research Pack ($30 add-on)")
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


def test_buttons_are_never_part_of_the_saved_workspace(edge):
    """An upload box without a kind once hid every button, and Streamlit refuses to open a page with a restored button."""
    open_module(sign_in("tenant-a"), "MILP Solvers")
    saved = edge.state("tenant-a")
    assert not [key for key in saved if key.startswith(("FormSubmitter:", "first_steps_", "explore_open_target_", "kt_export"))]
    edge.stored["tenant-a"] = (json.dumps({**saved, "first_steps_skip": False, "FormSubmitter:active_subscription_renewal_form-Request renewal review": False}),
                               edge.stored["tenant-a"][1])
    sign_in("tenant-a")  # Asserts that the page opens without an error.


def test_records_a_release_cannot_read_are_kept(edge):
    at = sign_in("tenant-a")
    add_records("tenant-a", "Plan")
    at.run()
    stored, revision = edge.stored["tenant-a"]
    body = json.loads(stored)
    future = {"__type__": "records-v9", "value": "eA=="}
    body["records:table_of_a_newer_release"] = future
    edge.stored["tenant-a"] = (json.dumps(body), revision)
    for note in ("later work", "and later"):
        wipe_disk()
        at = sign_in("tenant-a")
        assert any("table_of_a_newer_release" in item.value for item in at.warning)
        at.session_state["my_note"] = note
        at.run()
        after = edge.state("tenant-a")
        assert after["my_note"] == note and "records:platform_scenarios" in after
        kept = {key: item for key, item in after.items() if key.startswith("kept:")}
        assert [json.loads(item["value"]) for item in kept.values()] == [future], "kept once, whatever has its name now"


def test_an_unreadable_value_outlives_the_default_that_takes_its_name(edge):
    sign_in("tenant-a")
    stored, revision = edge.stored["tenant-a"]
    future = {"__type__": "dataframe-v9", "value": "work"}
    edge.stored["tenant-a"] = (json.dumps({**json.loads(stored), "dt_workstations": future}), revision)
    at = sign_in("tenant-a")
    at.session_state["dt_workstations"] = [{"Station": "typed again"}]
    at.run()
    after = edge.state("tenant-a")
    assert "typed again" in json.dumps(after["dt_workstations"])
    assert [json.loads(item["value"]) for key, item in after.items() if key.startswith("kept:dt_workstations#")] == [future]


def earlier_release(stored: str) -> str:
    """What the release of October 2026 writes back after it opened a workspace: only the value of a type it does not know."""
    known = {"dataframe", "series", "datetime", "dict", "list", "tuple", "set"}
    return json.dumps({
        key: item.get("value") if isinstance(item, dict) and item.get("__type__") not in known else item
        for key, item in json.loads(stored).items()
    })


def test_records_survive_a_return_to_the_earlier_release(edge):
    at = sign_in("tenant-a")
    add_records("tenant-a", "Plan of tenant A")
    at.run()
    stored, revision = edge.stored["tenant-a"]
    edge.stored["tenant-a"] = (
        earlier_release(json.dumps({**json.loads(stored), "btn_approve_order": True, "kept:x#1": {"__type__": "kept", "value": "[1]"}})),
        revision,
    )
    wipe_disk()
    at = sign_in("tenant-a")
    assert not [item.value for item in at.warning if "could not be opened" in item.value]
    assert "btn_approve_order" not in at.session_state and at.session_state["x"] == [1]
    assert "Plan of tenant A" in shown(page("Industrial_Platform_Command_Center.py", "tenant-a"))


def test_records_survive_a_disk_that_is_wiped_during_a_session(edge):
    at = sign_in("tenant-a")
    add_records("tenant-a", "Plan of tenant A")
    at.run()
    wipe_disk()
    at.session_state["my_note"] = "still working"
    at.run()
    assert not at.exception
    assert "records:platform_scenarios" in edge.state("tenant-a") and edge.state("tenant-a")["my_note"] == "still working"
    assert "Plan of tenant A" in shown(page("Industrial_Platform_Command_Center.py", "tenant-a"))


def test_an_edit_made_after_a_save_without_an_answer_is_not_undone(edge):
    at = sign_in("tenant-a")
    add_records("tenant-a", "First")
    edge.lose_answer.add("workspace_save")
    at.run()
    assert "records:platform_scenarios" in edge.state("tenant-a"), "the save arrived"
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        conn.execute("UPDATE platform_scenarios SET name='Edited later'")
    edge.lose_answer.clear()
    at = sign_in("tenant-a")
    assert "Edited later" in shown(page("Industrial_Platform_Command_Center.py", "tenant-a"))
    before = edge.state("tenant-a")["records:platform_scenarios"]
    at.run()
    assert edge.state("tenant-a")["records:platform_scenarios"] == before
    wipe_disk()
    sign_in("tenant-a")
    assert "Edited later" in shown(page("Industrial_Platform_Command_Center.py", "tenant-a"))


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


CLEAN = records.Restored()


def insert(*values):
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        conn.executemany("INSERT OR REPLACE INTO facility_departments VALUES(?,?,?)", values)


def exported(user="tenant-a"):
    return records.export_records(user)[0]


def store(tables=None):
    """What a confirmed save does. Returns the stored tables."""
    tables = exported() if tables is None else tables
    records.mark_stored("tenant-a", records.digests(tables), records.digests(tables))
    return tables


def bring_in(stored):
    return records.import_records("tenant-a", stored)


def test_every_kind_of_cell_comes_back_unchanged(table):
    cells = [("a", 1, "x\ny"), ("b", 0.1 + 0.2, None), ("c", b"\x00\xff", "نص"), ("d", float("inf"), ""), ("e", 2**62, "'\"\\"),
             ("f", "\x01b:not base64", "\x01"), ("g", -1.5e-300, "\u2028[1, 2]")]
    insert(*cells)
    stored = json.loads(json.dumps(exported()))
    shutil.rmtree(records.RECORDS_DIR)
    assert bring_in(stored) == CLEAN
    assert rows() == cells
    assert exported() == stored


def test_work_not_yet_stored_is_kept_when_older_records_are_loaded(table):
    insert(("a", 1, "stored"))
    stored = store()
    insert(("a", 2, "newer"))
    assert bring_in(stored) == CLEAN
    assert rows() == [("a", 2, "newer")]


def test_a_save_whose_answer_was_lost_does_not_undo_later_edits(table):
    insert(("a", 1, "x"), ("b", 1, "x"))
    store()
    insert(("a", 10, "sent"))
    sent = exported()
    records.note_sent("tenant-a", records.digests(sent))
    insert(("a", 999, "edited later"))
    with sqlite3.connect(records.records_path_for("tenant-a")) as conn:
        conn.execute("DELETE FROM facility_departments WHERE id='b'")
    for number in range(200):  # The customer goes on working while the service is down. None of these arrive.
        insert(("c", number, "x"))
        records.note_sent("tenant-a", records.digests(exported()))
    assert bring_in(sent) == CLEAN
    assert rows() == [("a", 999, "edited later"), ("c", 199, "x")]
    assert records.stored_version("tenant-a")["exported"] != records.digests(exported()), "the edit still has to be saved"


def test_a_newer_stored_version_replaces_a_file_with_nothing_unsaved(table):
    insert(("a", 1, "old"), ("b", 1, "deleted elsewhere"))
    store()
    newer = {table: records._pack_table(["id", "value", "note"], [("a", 2, "new")])}
    assert bring_in(newer) == CLEAN
    assert rows() == [("a", 2, "new")]
    assert records.stored_version("tenant-a")["exported"] == records.digests(exported()), "nothing has to be saved"


def test_rows_changed_in_two_places_are_reported_and_both_kept(table):
    insert(("a", 1, "both"), ("b", 1, "same"))
    store()
    insert(("a", 2, "changed here"), ("c", 1, "new here"))
    here = exported()
    elsewhere = {table: records._pack_table(["id", "value", "note"], [("a", 3, "changed there"), ("b", 1, "same")])}
    assert bring_in(elsewhere) == records.Restored(replaced=here, combined=[table])
    assert rows() == [("a", 3, "changed there"), ("b", 1, "same"), ("c", 1, "new here")]


def test_an_earlier_save_that_arrives_late_does_not_undo_a_confirmed_one(table):
    """The storage service in use today cannot refuse it."""
    insert(("a", 1, "late"))
    late = exported()
    records.note_sent("tenant-a", records.digests(late))
    insert(("a", 2, "confirmed"), ("b", 1, "confirmed"))
    store()
    assert bring_in(late) == CLEAN
    assert rows() == [("a", 2, "confirmed"), ("b", 1, "confirmed")]
    assert records.stored_version("tenant-a")["exported"] != records.digests(exported()), "it has to be saved again"


def test_the_list_of_sent_versions_does_not_grow_for_ever(table, monkeypatch):
    for number in range(5):
        insert(("a", number, "x"))
        store()
    monkeypatch.setattr(records.time, "time", lambda now=time.time(): now + 2 * 3600)
    insert(("a", 9, "x"))
    store()
    with sqlite3.connect(records.records_path_for("tenant-a")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM _records_sent").fetchone() == (1,)


@pytest.mark.parametrize("too_large_to_read", [False, True])
def test_rows_that_were_too_large_to_save_are_never_replaced(table, monkeypatch, too_large_to_read):
    older = {table: records._pack_table(["id", "value", "note"], [("a", 1, "older")])}
    insert(("a", 2, "x" * 5000), ("b", 1, "only here"))
    here = rows()
    records.mark_stored("tenant-a", records.digests(exported()), {})  # The save went through without this table.
    if too_large_to_read:
        monkeypatch.setattr(records, "_MAX_UNPACKED_BYTES", 1000)
    result = bring_in(older)
    assert result.combined == [table] and not result.unread
    if too_large_to_read:
        assert rows() == here and result.replaced == older
    else:
        assert rows() == [("a", 1, "older"), ("b", 1, "only here")] and ("a", 2, "x" * 5000) in kept_rows(result)


def kept_rows(result):
    return [tuple(row) for item in result.replaced.values() for row in records.read_table(item)[1]]


def events(*rows_to_add):
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        records.create_record_tables()
        conn.executemany("INSERT INTO mes_events(id,work_order,event_time) VALUES(?,?,?)", rows_to_add)
        return conn.execute("SELECT id, work_order, event_time FROM mes_events ORDER BY id").fetchall()


def test_different_events_with_the_same_number_both_stay(monkeypatch, tmp_path):
    """After a failed restore on an empty disk, the app starts to number its events from 1 again."""
    monkeypatch.chdir(tmp_path)
    events((1, "OLD-1", "08:00"), (2, "OLD-2", "08:05"), (3, "OLD-3", "08:10"))
    stored = exported()
    shutil.rmtree(records.RECORDS_DIR)
    events((1, "NEW-1", "09:00"), (2, "OLD-2", "08:05"))
    result = bring_in(stored)
    assert result == records.Restored(combined=["mes_events"])
    assert events() == [(1, "OLD-1", "08:00"), (2, "OLD-2", "08:05"), (3, "OLD-3", "08:10"), (4, "NEW-1", "09:00")]


def test_an_event_that_was_edited_in_two_places_is_one_record(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    events((1, "stored", "08:00"))
    stored = exported()
    shutil.rmtree(records.RECORDS_DIR)
    events((1, "edited here", "08:00"))
    result = bring_in(stored)
    assert events() == [(1, "stored", "08:00")]
    assert list(result.replaced) == ["mes_events"] and any("edited here" in row for row in kept_rows(result))


def test_a_table_that_was_left_out_of_the_stored_workspace_is_not_emptied(table):
    insert(("a", 1, "x"))
    store()
    assert bring_in({}) == CLEAN and rows() == [("a", 1, "x")]


def test_an_emptied_table_is_stored_as_empty(table):
    insert(("a", 1, "x"))
    first = store()
    with sqlite3.connect(records.records_path_for("tenant-a")) as conn:
        conn.execute("DELETE FROM facility_departments")
    emptied = exported()
    assert set(emptied) == {table}
    shutil.rmtree(records.RECORDS_DIR)
    assert bring_in(first) == CLEAN and rows() == [("a", 1, "x")]
    assert bring_in(emptied) == CLEAN and rows() == []


@pytest.mark.parametrize("local", [False, True], ids=["empty disk", "disk intact"])
@pytest.mark.parametrize("damage", [
    "not base64", None, "0" * 64 + ":", 7, {"__type__": "from-the-future"}, "another digest", "nested cells",
])
def test_damaged_records_are_reported_and_change_nothing(table, damage, local):
    insert(("a", 1, "x"))
    item = store()[table]
    if damage == "another digest":
        damage = "0" * 64 + item["value"][64:]
    if damage == "nested cells":
        raw = b'["id", "value", "note"]\n[["a"], 1, "x"]'
        damage = f"{hashlib.sha256(raw).hexdigest()}:{base64.b64encode(zlib.compress(raw)).decode()}"
    if not local:
        shutil.rmtree(records.RECORDS_DIR)
    stored = {table: {**item, "value": damage}, "other": "text"}
    assert bring_in(stored) == records.Restored(unread=stored)
    assert rows() == ([("a", 1, "x")] if local else [])


def test_a_stored_table_name_cannot_carry_sql(table):
    item = records._pack_table(["id"], [("a",)])
    names = ['facility_departments"; DROP TABLE facility_departments; --', "users", "sqlite_master", "_records_stored", "_records_sent"]
    assert set(bring_in({name: item for name in names}).unread) == set(names)
    assert rows() == []


def test_tables_over_the_limit_are_named_and_never_stored(table, monkeypatch):
    insert(("a", 1, "x" * 5000))
    item = exported()[table]
    monkeypatch.setattr(records, "_MAX_UNPACKED_BYTES", 1000)
    assert records.export_records("tenant-a") == ({}, [table])
    shutil.rmtree(records.RECORDS_DIR)
    assert bring_in({table: item}) == records.Restored(unread={table: item})


def test_a_forged_table_does_not_use_more_memory_than_its_text(table):
    raw = b'["id", "value", "note"]\n' + b"[" + b"[], " * 2_000_000 + b"[]]"
    forged = f"{hashlib.sha256(raw).hexdigest()}:{base64.b64encode(zlib.compress(raw)).decode()}"
    assert len(forged) < 40_000
    tracemalloc.start()
    assert bring_in({table: forged}).unread == {table: forged}
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 6 * len(raw)


def test_two_tabs_do_not_see_each_others_half_done_restore(table):
    """The second tab saves while the first one brings in the stored records."""
    insert(*((f"r{number}", number, "x") for number in range(300)))
    stored = store()
    shutil.rmtree(records.RECORDS_DIR)
    seen, problems, stop = set(), [], threading.Event()

    def second_tab():
        while not stop.is_set():
            try:
                with records.account_lock("tenant-a"):
                    if records.stored_version("tenant-a"):
                        seen.add(len(rows()))
            except Exception as exc:
                problems.append(exc)

    other = threading.Thread(target=second_tab)
    other.start()
    try:
        for _ in range(5):
            bring_in(stored)
            insert(("mine", 1, "new"))
            bring_in(stored)
            time.sleep(0.01)
            with records.account_lock("tenant-a"):
                shutil.rmtree(records.RECORDS_DIR)
    finally:
        stop.set()
        other.join()
    assert not problems and seen <= {300, 301} and 301 in seen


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
            INSERT INTO os160_projects VALUES('PRJ-0A1B2C3D4E5F','A plan','Tenant-A'),('PRJ-111122223333','B plan','tenant-b'),('LINE-1','A typed ID','tenant-a');
            INSERT INTO os160_project_snapshots VALUES(1,'PRJ-0A1B2C3D4E5F',1),(2,'PRJ-111122223333',1),(3,'LINE-1',1);
            INSERT INTO control_tower_actions VALUES('X','tenant-a','tenant-b');
            INSERT INTO mes_work_orders VALUES('WO-1','names nobody');
            CREATE TABLE commercial_studies(study_id TEXT PRIMARY KEY, owner TEXT);
            CREATE TABLE commercial_scenarios(scenario_id TEXT PRIMARY KEY, study_id TEXT);
            CREATE TABLE commercial_tasks(task_id TEXT PRIMARY KEY, study_id TEXT, owner TEXT);
            CREATE TABLE os_improvement_projects(project_id TEXT PRIMARY KEY, owner TEXT);
            CREATE TABLE os_scenarios(scenario_id TEXT PRIMARY KEY, created_by TEXT);
            INSERT INTO os_scenarios VALUES('SCN-AAAABBBBCCCC','tenant-a');
            INSERT INTO commercial_studies VALUES('ST-AAAAAAAAAA','tenant-a'),('ST-BBBBBBBBBB','tenant-b');
            INSERT INTO commercial_scenarios VALUES('CS-1','ST-AAAAAAAAAA'),('CS-2','ST-BBBBBBBBBB');
            INSERT INTO commercial_tasks VALUES('T-1','ST-AAAAAAAAAA','Omar'),('T-2','ST-BBBBBBBBBB','tenant-a');
            INSERT INTO os_improvement_projects VALUES('IMP-0123456789','tenant-a');
            INSERT INTO users VALUES('tenant-a','hash');
        """)
    with records.acting_for("tenant-a"), records.connect_records() as conn:
        assert records._tables(conn) == [
            "commercial_scenarios", "commercial_studies", "commercial_tasks", "os160_project_snapshots", "os160_projects", "os_scenarios",
        ]
        assert conn.execute("SELECT project_id FROM os160_projects ORDER BY 1").fetchall() == [("LINE-1",), ("PRJ-0A1B2C3D4E5F",)]
        assert conn.execute("SELECT project_id FROM os160_project_snapshots").fetchall() == [("PRJ-0A1B2C3D4E5F",)]
        assert conn.execute("SELECT scenario_id FROM commercial_scenarios").fetchall() == [("CS-1",)]
        # Somebody typed "tenant-a" as the owner of another customer's task and project.
        assert conn.execute("SELECT task_id FROM commercial_tasks").fetchall() == [("T-1",)]
    with sqlite3.connect(records.SHARED_DB) as conn:
        assert conn.execute("SELECT COUNT(*) FROM os160_projects").fetchone() == (3,), "the old file is not changed"
