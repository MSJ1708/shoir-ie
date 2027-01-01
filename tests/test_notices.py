"""What the app says after an action must still be on the screen after the rerun, and only once."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store as store
import shoir_enterprise_integration as integration
import shoir_records
from fake_edge import FakeEdge

ROOT = Path(__file__).resolve().parents[1]
OWNER = "tenant-a"


def said(at, kind):
    return " | ".join(item.value for item in getattr(at, kind))


# --- the main app ---------------------------------------------------------------------


def test_the_app_confirms_a_registration_and_a_sign_in(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(store, "_edge_call", FakeEdge())
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    at.text_input(key="reg_name").input("new-tenant")
    at.text_input(key="reg_email").input("new-tenant@example.test")
    at.text_input(key="reg_pass").input("synthetic-pass-1")
    at.checkbox(key="reg_chk").check().run()
    at.button(key="btn_confirm_pay").click().run()
    at.file_uploader(key="payment_screenshot_upload").upload("receipt.png", b"\x89PNG\r\n\x1a\nmade-up", "image/png")
    at.checkbox(key="reg_confirm_delivery").check().run()
    at.button(key="btn_send_request").click().run()
    assert not at.exception and "Request received" in said(at, "success")
    assert "only on this server" not in said(at, "warning"), "the account service is connected, so nothing is kept only here"
    at.text_input(key="signin_username_input").input(OWNER)
    at.text_input(key="signin_password_input").input("synthetic-1")
    at.button(key="btn_sign_action").click().run()
    assert not at.exception and f"Welcome back, {OWNER}!" in said(at, "success") and "Request received" not in said(at, "success")
    at.run()
    assert "Welcome back" not in said(at, "success")


def test_what_was_said_to_one_account_is_not_shown_after_signing_out(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(store, "_edge_call", FakeEdge())
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    at.text_input(key="signin_username_input").input(OWNER)
    at.text_input(key="signin_password_input").input("synthetic-1")
    at.button(key="btn_sign_action").click().run()
    assert not at.exception and at.session_state["current_user"] == OWNER
    at.session_state["_shoir_notices"] = [("warning", "Private to tenant-a: a save was not confirmed.")]
    at.session_state["_workspace_sign_out_requested"] = True
    at.run()
    assert not at.exception and not at.session_state["current_user"], "signed out"
    assert "Private to tenant-a" not in said(at, "warning") and "_shoir_notices" not in at.session_state
    at.run()
    assert "Private to tenant-a" not in said(at, "warning")


def _register_without_the_account_service(monkeypatch, tmp_path, opt_in):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(store, "_edge_call", FakeEdge())
    monkeypatch.setattr(store, "edge_backend_configured", lambda: False)
    monkeypatch.setattr(store, "postgres_backend_configured", lambda: False)
    if opt_in:
        monkeypatch.setenv("SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE", "1")
    else:
        monkeypatch.delenv("SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE", raising=False)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    at.text_input(key="reg_name").input("local-tenant")
    at.text_input(key="reg_email").input("local-tenant@example.test")
    at.text_input(key="reg_pass").input("synthetic-pass-1")
    at.checkbox(key="reg_chk").check().run()
    at.button(key="btn_confirm_pay").click().run()
    at.file_uploader(key="payment_screenshot_upload").upload("receipt.png", b"\x89PNG\r\n\x1a\nmade-up", "image/png")
    at.checkbox(key="reg_confirm_delivery").check().run()
    at.button(key="btn_send_request").click().run()
    return at


def _requests_on_this_server(tmp_path):
    import sqlite3

    with sqlite3.connect(tmp_path / "enterprise_full_workspace.db") as conn:
        return conn.execute("SELECT username FROM pending_payments").fetchall()


def test_a_registration_without_the_account_service_is_refused_and_nothing_is_stored(monkeypatch, tmp_path):
    at = _register_without_the_account_service(monkeypatch, tmp_path, opt_in=False)
    assert not at.exception
    assert "Request received" not in said(at, "success")
    assert "account service is not connected" in said(at, "warning") and "nothing was stored" in said(at, "warning")
    assert _requests_on_this_server(tmp_path) == []
    assert not (tmp_path / "payment_proofs").exists(), "the receipt was not written either"


def test_a_registration_without_the_account_service_is_allowed_for_local_development_and_says_where_it_is_kept(monkeypatch, tmp_path):
    at = _register_without_the_account_service(monkeypatch, tmp_path, opt_in=True)
    assert not at.exception and "Request received" in said(at, "success")
    assert "only on this server" in said(at, "warning") and "lost" in said(at, "warning")
    assert _requests_on_this_server(tmp_path) == [("local-tenant",)]
    at.run()
    assert "only on this server" not in said(at, "warning"), "shown once"


# --- the integration screen -----------------------------------------------------------


def screen():
    import shoir_notices
    from shoir_enterprise_integration import render_enterprise_integration

    shoir_notices.show()
    render_enterprise_integration("Enterprise Plus Tier ($399)", "tenant-a")


@pytest.fixture
def opened(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    kept = {"answer": True}
    monkeypatch.setattr(integration, "_persist_owner_workspace", lambda owner: kept["answer"])
    at = AppTest.from_function(screen, default_timeout=60)
    for name, value in {"authenticated": True, "current_user": OWNER, "user_tier": "Enterprise Plus Tier ($399)", "subscription_expires_at": "2099-01-01T00:00:00+00:00"}.items():
        at.session_state[name] = value
    return at.run(), kept


def press(at, label):
    next(button for button in at.button if label in button.label).click().run()
    assert not at.exception


def write(at, label, text, last=False):
    fields = [field for field in at.text_input if field.label == label]
    fields[-1 if last else 0].input(text)


def register(at, name, connector_id=None):
    write(at, "System name", name)
    if connector_id:
        write(at, "Connector ID", connector_id)
    press(at, "Register connector")


def listed(at):
    frames = [table.value for table in at.dataframe if "Endpoint / DSN" in table.value.columns and "ID" in table.value.columns]
    return dict(zip(frames[0]["ID"], frames[0]["System"])) if frames else {}


def test_a_save_that_was_not_confirmed_is_said_after_every_step(opened):
    at, kept = opened
    kept["answer"] = False
    register(at, "Line server")
    assert "Connector CON-001 registered" in said(at, "success") and "did not confirm the save" in said(at, "warning")
    at.run()
    assert "did not confirm the save" not in said(at, "warning"), "shown once"
    write(at, "System name", "Line server 2", last=True)
    press(at, "Save connector changes")
    assert "Connector updated" in said(at, "success") and "did not confirm the save" in said(at, "warning")
    assert listed(at) == {"CON-001": "Line server 2"}
    press(at, "Validate configuration")
    assert "did not confirm the save" in said(at, "warning")
    press(at, "Remove connector")
    assert "Connector removed" in said(at, "success") and "did not confirm the save" in said(at, "warning")
    assert "No connectors are registered." in said(at, "info")
    kept["answer"] = True
    register(at, "Line server")
    assert "Connector CON-001 registered" in said(at, "success") and "did not confirm" not in said(at, "warning")


def test_a_new_connector_never_replaces_another_one(opened):
    at, _ = opened
    register(at, "First")
    register(at, "Second")
    assert listed(at) == {"CON-001": "First", "CON-002": "Second"}
    at.selectbox(key=next(box.key for box in at.selectbox if "CON-001" in map(str, box.options))).select("CON-001").run()
    press(at, "Remove connector")
    register(at, "Third")  # The suggested ID was CON-002, which is taken.
    assert listed(at) == {"CON-001": "Third", "CON-002": "Second"}
    register(at, "Fourth", "con-002")
    assert "already a connector con-002" in said(at, "warning") and listed(at) == {"CON-001": "Third", "CON-002": "Second"}


def _records():
    """The customer's own file, opened as the screen opens it."""
    import sqlite3

    return sqlite3.connect(shoir_records.records_path_for(OWNER))


def _added_in_another_window(connector_id):
    """What a second browser window of the same account leaves in the table, after this window last drew the form."""
    with _records() as conn:
        owner, workspace = conn.execute("SELECT owner, workspace FROM workspace_connectors LIMIT 1").fetchone()
        conn.execute(
            "INSERT INTO workspace_connectors(owner,workspace,connector_id,name,system_type,endpoint,status,last_validated,notes,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (owner, workspace, connector_id, "Other window", "SQL", "", "Draft", None, "", "2030-01-01T00:00:00+00:00"),
        )
        conn.commit()


def test_a_connector_added_in_another_window_is_never_replaced(opened):
    at, _ = opened
    register(at, "First")
    _added_in_another_window("CON-002")  # This window still suggests CON-002.
    register(at, "Second")
    with _records() as conn:
        rows = dict(conn.execute("SELECT connector_id, name FROM workspace_connectors ORDER BY connector_id"))
    assert rows == {"CON-001": "First", "CON-002": "Other window", "CON-003": "Second"}
    assert "Connector CON-003 registered" in said(at, "success") and "CON-002 was already taken" in said(at, "success")
    # Window B deleted CON-003 and added CON-002 while this window still lists CON-003: it is not given to the new one.
    with _records() as conn:
        conn.execute("DELETE FROM workspace_connectors WHERE connector_id='CON-003'")
        conn.commit()
    _added_in_another_window("CON-004")
    register(at, "Fifth")
    assert "CON-003" in listed(at) and listed(at)["CON-003"] == "Second", "the connector this window lists is kept"
    _added_in_another_window("CON-009")
    register(at, "Typed by hand", "con-009")
    with _records() as conn:
        rows = dict(conn.execute("SELECT connector_id, name FROM workspace_connectors WHERE connector_id LIKE '%009'"))
    assert rows == {"CON-009": "Other window"}
    assert "already a connector" in said(at, "warning")


def item(at, subject, nth=0):
    """The option of the work-item list for a subject; the list says the subject and when it was made."""
    options = [text for text in at.selectbox(key="ei_collab_update_select").options if text.startswith(subject + " · ")]
    return options[nth]


def choose(at, subject, nth=0):
    box = at.selectbox(key="ei_collab_update_select")
    box.select(item(at, subject, nth)).run()
    assert not at.exception


def test_work_items_without_an_id_are_finished_one_at_a_time(opened):
    at, _ = opened
    for subject in ("Imported A", "Imported B"):
        write(at, "Subject", subject)
        press(at, "Add work item")
    key = next(k for k in list(at.session_state) if str(k).startswith("ei_registry_v1_activity_"))
    rows = at.session_state[key]
    for row in rows:
        row["id"] = None  # Older records: no ID was kept.
    at.session_state[key] = rows
    at.run()
    select = lambda: at.selectbox(key="ei_collab_update_select")  # noqa: E731
    assert [text.split(" · ")[0] for text in select().options] == ["Imported B", "Imported A"]
    choose(at, "Imported A")  # The second row, not the one that is picked first.
    next(box for box in at.selectbox if box.label == "Status").select("Done").run()
    press(at, "Update status")
    assert "Work item updated" in said(at, "success")
    assert [text.split(" · ")[0] for text in select().options] == ["Imported B"], "only the picked item is finished"
    assert sorted((row["subject"], row["status"]) for row in at.session_state[key]) == [("Imported A", "Done"), ("Imported B", "Open")]


def test_older_rows_with_odd_ids_still_list_and_finish_each_item(opened):
    at, _ = opened
    write(at, "Subject", "Seed")
    press(at, "Add work item")
    key = next(k for k in list(at.session_state) if str(k).startswith("ei_registry_v1_activity_"))
    base = at.session_state[key][0]
    odd = [None, float("nan"), float("inf"), "not a number", "12", 1.5, 7.0, 2**70]
    at.session_state[key] = [{**base, "id": value, "subject": f"Row {number}", "created_at": None if number == 0 else "2026-01-01T00:00:00+00:00"} for number, value in enumerate(odd)]
    at.run()
    assert not at.exception
    labels = [text.split(" · ")[0] for text in at.selectbox(key="ei_collab_update_select").options]
    assert labels == [f"Row {number}" for number in range(len(odd))]
    choose(at, "Row 3")
    next(box for box in at.selectbox if box.label == "Status").select("Done").run()
    press(at, "Update status")
    rows = {row["subject"]: row["status"] for row in at.session_state[key]}
    assert [name for name, status in rows.items() if status == "Done"] == ["Row 3"]


def test_items_with_no_id_and_the_same_subject_and_time_are_told_apart(opened):
    at, _ = opened
    write(at, "Subject", "Seed")
    press(at, "Add work item")
    key = next(k for k in list(at.session_state) if str(k).startswith("ei_registry_v1_activity_"))
    base = at.session_state[key][0]
    same = {**base, "id": None, "created_at": "2026-01-01T00:00:00+00:00"}
    # Two items that look the same, and a third whose subject looks like what a count would add to the first.
    at.session_state[key] = [{**same, "subject": "foo", "details": "newer"}, {**same, "subject": "foo", "details": "older"}, {**same, "subject": "foo#1", "details": "other"}]
    at.run()
    assert not at.exception
    options = at.selectbox(key="ei_collab_update_select").options
    assert len(options) == 3 and len(set(options)) == 3
    choose(at, "foo", 1)  # The second of the two that look the same: the older one.
    next(box for box in at.selectbox if box.label == "Status").select("Done").run()
    press(at, "Update status")
    assert {row["details"]: row["status"] for row in at.session_state[key]} == {"newer": "Open", "older": "Done", "other": "Open"}


def test_an_unsaved_status_choice_does_not_move_to_a_new_item(opened):
    at, _ = opened
    write(at, "Subject", "Old item")
    press(at, "Add work item")
    next(box for box in at.selectbox if box.label == "Status").select("Done").run()  # Chosen, not yet saved.
    write(at, "Subject", "New item")
    press(at, "Add work item")
    choose(at, "New item")
    assert next(box for box in at.selectbox if box.label == "Status").value == "Open"
    choose(at, "Old item")
    assert next(box for box in at.selectbox if box.label == "Status").value == "Open", "a choice that was not saved is not kept"
    next(box for box in at.selectbox if box.label == "Status").select("Done").run()
    press(at, "Update status")
    assert sorted((row["subject"], row["status"]) for row in at.session_state[next(k for k in list(at.session_state) if str(k).startswith("ei_registry_v1_activity_"))]) == [("New item", "Open"), ("Old item", "Done")]


def test_two_work_items_with_the_same_subject_are_told_apart(opened):
    at, _ = opened
    for _ in range(2):
        write(at, "Subject", "Same subject")
        press(at, "Add work item")
    options = at.selectbox(key="ei_collab_update_select").options
    assert len(options) == 2 and len(set(options)) == 2
    choose(at, "Same subject", 1)
    next(box for box in at.selectbox if box.label == "Status").select("Blocked").run()
    press(at, "Update status")
    with _records() as conn:
        rows = [row[0] for row in conn.execute("SELECT status FROM workspace_collaboration ORDER BY id")]
    assert rows == ["Blocked", "Open"], "the older of the two, the second in the list"


def test_a_blocked_work_item_can_be_finished(opened):
    at, _ = opened
    press(at, "Add work item")
    assert "The work item was not added" in said(at, "warning")
    write(at, "Subject", "Check the capacity")
    press(at, "Add work item")

    def state():
        return next(box for box in at.selectbox if box.label == "Status")

    for status in ("Blocked", "Done"):
        state().select(status).run()
        press(at, "Update status")
        assert "Work item updated" in said(at, "success")
        if status == "Blocked":
            # Another item is updated in between; the first one still shows what it is.
            write(at, "Subject", "Second")
            press(at, "Add work item")
            choose(at, "Second")
            assert state().value == "Open"
            choose(at, "Check the capacity")
            assert state().value == "Blocked"
    assert [text.split(" · ")[0] for text in at.selectbox(key="ei_collab_update_select").options] == ["Second"]


def test_a_published_sheet_is_active_and_says_so(opened):
    at, kept = opened
    kept["answer"] = False
    at.file_uploader(key="ei_shared_upload").upload("plan.csv", b"line,units\nL1,10\nL2,20\n", "text/csv").run()
    press(at, "Publish sheet")
    assert "plan.csv" in said(at, "success") and "is now the shared active dataset" in said(at, "success")
    assert "The dataset is active in this session, but" in said(at, "warning")


# --- every other screen ---------------------------------------------------------------


def _called(node, names):
    call = node.value if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) else None
    return call is not None and getattr(call.func, "attr", getattr(call.func, "id", "")) in names


def _messages_that_reach_the_end(block):
    for at, step in enumerate(block):
        if isinstance(step, (ast.FunctionDef, ast.ClassDef)) or any(isinstance(later, (ast.Return, ast.Raise, ast.Continue, ast.Break)) or _called(later, {"stop", "_stop", "_shoir_module_stop"}) for later in block[at + 1:]):
            continue
        if _called(step, {"success", "warning", "info"}) and getattr(getattr(step.value.func, "value", None), "id", "") != "shoir_notices":
            yield step.lineno
        for part in ("body", "orelse", "finalbody"):
            yield from _messages_that_reach_the_end(getattr(step, part, []) if isinstance(getattr(step, part, []), list) else [])
        for handler in getattr(step, "handlers", []):
            yield from _messages_that_reach_the_end(handler.body)


def wiped(source):
    """Lines that show a message which the ``st.rerun()`` after it wipes at once."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        for part in ("body", "orelse", "finalbody"):
            block = getattr(node, part, [])
            for at, step in enumerate(block if isinstance(block, list) else []):
                if _called(step, {"rerun"}):
                    found.update(_messages_that_reach_the_end(block[:at]))
    return sorted(found)


def test_the_check_finds_a_wiped_message():
    assert wiped("if a:\n    if not b:\n        st.warning('x')\n    st.rerun()") == [3]
    assert wiped("if a:\n    if b:\n        st.warning('x')\n        st.stop()\n    st.rerun()\nst.info('y')") == []


@pytest.mark.parametrize("path", sorted([*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")]), ids=lambda path: path.name)
def test_no_screen_wipes_its_own_message(path):
    assert wiped(path.read_text(encoding="utf-8")) == []
