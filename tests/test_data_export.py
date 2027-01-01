"""The export of all of a customer's data: complete, checkable, and never another customer's or a secret."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import pytest

import workspace_persistence as store
from application_text import application_text
from shoir_data_export import _READY, build_export, check_export
from shoir_records import acting_for, connect_records, connect_shared
from test_sign_in_and_password import edge, open_app, sign_in  # noqa: F401  (edge is a fixture)
from workspace_snapshot import read_snapshot


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


def record(username: str, *rows: tuple[str, float]) -> None:
    with acting_for(username), connect_records() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS line_events (machine TEXT, minutes REAL)")
        conn.executemany("INSERT INTO line_events VALUES (?, ?)", rows)


def opened(content: bytes) -> tuple[zipfile.ZipFile, dict]:
    archive = zipfile.ZipFile(io.BytesIO(content))
    return archive, json.loads(archive.read("manifest.json"))


def session(username: str = "tenant-a", **values) -> dict:
    return {"current_user": username, "user_email": f"{username}@example.test", "authenticated": True, **values}


def test_everything_is_in_the_file_and_the_counts_agree(folder):
    record("tenant-a", ("Press 1", 12.5), ("Press 2", 3.0))
    downtime = pd.DataFrame({"Machine": ["Press 1", "Press 2", "Press 3"], "Minutes": [10.25, 20.5, 30.75]})
    state = session(downtime_table=downtime, target_oee=0.82, my_workbook={"Plan": pd.DataFrame({"Qty": [5, 7]}), "note": "x"})
    content, manifest = build_export("tenant-a", state)
    archive, stored = opened(content)

    assert stored == manifest and check_export(content) == [] and not manifest["left_out"]
    rows = {entry["path"]: entry["rows"] for entry in manifest["files"] if "rows" in entry}
    assert rows == {"tables/downtime_table.csv": 3, "tables/my_workbook_-_Plan.csv": 2, "records/line_events.csv": 2}
    assert archive.read("records/line_events.csv").decode().splitlines() == ["machine,minutes", "Press 1,12.5", "Press 2,3.0"]
    values, unread = read_snapshot(json.loads(archive.read("workspace.json")), store._excluded)
    assert not unread and values["target_oee"] == 0.82
    pd.testing.assert_frame_equal(values["downtime_table"], downtime)
    assert json.loads(archive.read("account.json"))["email"] == "tenant-a@example.test"


def test_another_customer_is_never_in_it(folder):
    record("tenant-a", ("Press 1", 12.5))
    record("tenant-b", ("Secret furnace", 99.0))
    content, _ = build_export("tenant-a", session())
    archive, _ = opened(content)
    assert not any(b"Secret furnace" in archive.read(name) for name in archive.namelist())
    with pytest.raises(ValueError):
        build_export("tenant-b", session("tenant-a"))
    for nobody in ("", "Guest Visitor"):
        with pytest.raises(ValueError):
            build_export(nobody, session(nobody))


def test_the_logs_and_approvals_in_the_account_file_come_out_and_rebuilt_counters_do_not(folder):
    """CUSTOMER_TRUST_AND_LIFECYCLE.md: every table of the account's own file is exported, a module's own log and approval
    tables among them. A counter that the app rebuilds from its own code (``NOT_KEPT``) is not customer data and stays out."""
    with acting_for("tenant-a"), connect_records() as conn:
        conn.execute("CREATE TABLE change_approvals (item TEXT, approver TEXT)")
        conn.execute("INSERT INTO change_approvals VALUES ('Die 7 change', 'Planner P')")
        conn.execute("CREATE TABLE run_log (event TEXT)")
        conn.execute("INSERT INTO run_log VALUES ('Line 3 stopped 06:12')")
        conn.execute("CREATE TABLE platform_usage_events (event TEXT)")
        conn.execute("INSERT INTO platform_usage_events VALUES ('rebuilt-counter-marker')")

    content, manifest = build_export("tenant-a", session())
    archive, _ = opened(content)

    from_records = {entry["path"] for entry in manifest["files"] if "rows" in entry and entry["path"].startswith("records/")}
    assert from_records == {"records/change_approvals.csv", "records/run_log.csv"}
    assert archive.read("records/change_approvals.csv").decode().splitlines() == ["item,approver", "Die 7 change,Planner P"]
    assert archive.read("records/run_log.csv").decode().splitlines() == ["event", "Line 3 stopped 06:12"]
    assert not any(b"rebuilt-counter-marker" in archive.read(name) for name in archive.namelist())
    assert check_export(content) == []


def shared_rows() -> None:
    """The server's shared file with rows about two accounts. Everything about the second one carries the word "stranger"."""
    shared = connect_shared()
    with shared:
        shared.executescript("""
            CREATE TABLE audit_trail (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, user TEXT, action TEXT);
            CREATE TABLE security_events (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, event_type TEXT, details TEXT, created_at TEXT);
            CREATE TABLE login_attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, success INTEGER, attempted_at TEXT);
            CREATE TABLE workspace_members (workspace TEXT, username TEXT, role TEXT, updated_at TEXT);
            CREATE TABLE affiliate_referrals (id INTEGER PRIMARY KEY AUTOINCREMENT, referrer TEXT, referred_user TEXT,
                discount_applied INTEGER, timestamp TEXT, referral_code TEXT, status TEXT);
            CREATE TABLE pending_payments (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, password TEXT, email TEXT, tier TEXT,
                payment_method TEXT, transaction_id TEXT, screenshot_path TEXT, status TEXT, timestamp TEXT, request_type TEXT);
            INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-05 08:00', 'Tenant-A', 'Calculated safety stock');
            INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-05 08:01', 'tenant-b', 'stranger action');
            INSERT INTO security_events (username, event_type, details, created_at) VALUES ('tenant-a', 'report_export', 'OEE|pdf', '2026-01-05');
            INSERT INTO security_events (username, event_type, details, created_at) VALUES ('tenant-b', 'report_export', 'stranger|pdf', '2026-01-05');
            -- The app files a sign-in attempt as "name|visitor". The last two names only start like the first account's.
            INSERT INTO login_attempts (username, success, attempted_at) VALUES ('TENANT-A|9f2c', 0, '2026-01-04 10:00');
            INSERT INTO login_attempts (username, success, attempted_at) VALUES ('tenant-b|9f2c', 1, '2026-01-04 11:00');
            INSERT INTO login_attempts (username, success, attempted_at) VALUES ('tenant-a2|9f2c', 1, '2026-01-04 12:00');
            INSERT INTO login_attempts (username, success, attempted_at) VALUES ('tenant-a|x|9f2c', 1, '2026-01-04 13:00');
            INSERT INTO workspace_members VALUES ('Plant North', 'tenant-a', 'Engineer', '2026-01-03');
            INSERT INTO workspace_members VALUES ('Plant North', 'stranger-colleague', 'Owner', '2026-01-03');
            INSERT INTO affiliate_referrals (referrer, referred_user, discount_applied, timestamp, referral_code, status)
                VALUES ('tenant-a', 'stranger-friend', 0, '2026-01-02', 'SHR-AAAA', 'Pending');
            INSERT INTO affiliate_referrals (referrer, referred_user, discount_applied, timestamp, referral_code, status)
                VALUES ('tenant-b', 'tenant-a', 0, '2026-01-02', 'SHR-stranger', 'Pending');
            INSERT INTO pending_payments (username, password, email, tier, payment_method, transaction_id, screenshot_path, status, timestamp, request_type)
                VALUES ('tenant-a', 'hash-secret', 'Tenant-A@example.test', 'Professional', 'STC Pay', 'TX-100', 'payment_proofs/own.pdf', 'Approved', '2026-01-01', 'New');
            INSERT INTO pending_payments (username, password, email, tier, payment_method, transaction_id, screenshot_path, status, timestamp, request_type)
                VALUES ('tenant-a', '', 'stranger@example.test', 'Starter', 'STC Pay', 'TX-stranger-1', '', 'Declined', '2025-12-01', 'New');
            INSERT INTO pending_payments (username, password, email, tier, payment_method, transaction_id, screenshot_path, status, timestamp, request_type)
                VALUES ('tenant-a', '', 'tenant-a@example.test', 'Starter', 'STC Pay', 'TX-turned-down', '', 'Declined', '2025-11-01', 'New');
            INSERT INTO pending_payments (username, password, email, tier, payment_method, transaction_id, screenshot_path, status, timestamp, request_type)
                VALUES ('tenant-b', '', 'tenant-a@example.test', 'Starter', 'STC Pay', 'TX-stranger-2', '', 'Approved', '2025-12-01', 'New');
        """)
    shared.close()


def account_files(archive: zipfile.ZipFile) -> dict[str, list[list[str]]]:
    return {name: list(csv.reader(io.StringIO(archive.read(name).decode()))) for name in archive.namelist() if name.startswith("account/")}


def test_what_the_shared_file_holds_about_the_account_comes_out_and_nothing_about_another(folder):
    shared_rows()
    content, manifest = build_export("tenant-a", session())
    archive, _ = opened(content)

    assert account_files(archive) == {
        "account/activity_log.csv": [["timestamp", "action"], ["2026-01-05 08:00", "Calculated safety stock"]],
        "account/security_log.csv": [["created_at", "event_type", "details"], ["2026-01-05", "report_export", "OEE|pdf"]],
        "account/sign-in_attempts.csv": [["attempted_at", "success"], ["2026-01-04 10:00", "0"]],
        "account/team_roles.csv": [["workspace", "role", "updated_at"], ["Plant North", "Engineer", "2026-01-03"]],
        "account/referrals_with_your_code.csv": [["timestamp", "referral_code", "status"], ["2026-01-02", "SHR-AAAA", "Pending"]],
        "account/subscription_requests.csv": [
            ["timestamp", "request_type", "tier", "payment_method", "transaction_id", "status"],
            ["2026-01-01", "New", "Professional", "STC Pay", "TX-100", "Approved"],
        ],
    }
    everything = b"".join(archive.read(name) for name in archive.namelist())
    for word in (b"stranger", b"tenant-b", b"hash-secret", b"payment_proofs", b"TX-turned-down"):
        assert word not in everything, word
    assert not manifest["left_out"] and check_export(content) == []


def test_a_name_matches_its_own_rows_when_the_case_is_not_english_or_a_space_is_around_it(folder):
    # SQLite's LOWER changes only A to Z, so "\u00c9mile" did not match its own rows.
    shared = connect_shared()
    with shared:
        shared.executescript("""
            CREATE TABLE audit_trail (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, user TEXT, action TEXT);
            INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-05', '\u00c9mile', 'Changed password');
            INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-06', ' \u00e9MILE ', 'Updated User Profile');
            INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-07', 'emile', 'stranger action');
        """)
    shared.close()

    content, manifest = build_export("\u00e9mile", session("\u00e9mile"))
    archive, _ = opened(content)

    assert account_files(archive) == {"account/activity_log.csv": [
        ["timestamp", "action"], ["2026-01-05", "Changed password"], ["2026-01-06", "Updated User Profile"]]}


def test_the_administrators_export_leaves_the_shared_entries_out_and_says_so(folder):
    shared_rows()
    shared = connect_shared()
    with shared:
        shared.execute("INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-06', 'sho', 'Approved renewal for tenant-b')")
    shared.close()

    content, manifest = build_export("sho", session("sho"))
    archive, _ = opened(content)

    assert account_files(archive) == {}
    assert not any(b"tenant-b" in archive.read(name) for name in archive.namelist())
    assert [(entry["kind"], entry["item"]) for entry in manifest["left_out"]] == [("account", "Activity, sign-in, team, referral and request entries")]


def test_an_export_does_not_make_a_shared_file(folder):
    content, manifest = build_export("tenant-a", session())
    assert account_files(opened(content)[0]) == {} and not manifest["left_out"]
    assert not Path("enterprise_full_workspace.db").exists()


def test_secrets_stay_out_and_are_named(folder):
    state = session(remote_session_token="tok-1234", erp_api_key="key-5678", signin_password_input="pw-9012",
                    connector={"password": "pw-3456", "host": "erp.example.test"})
    content, manifest = build_export("tenant-a", state)
    archive, _ = opened(content)
    text = b"".join(archive.read(name) for name in archive.namelist())
    assert not [value for value in (b"tok-1234", b"key-5678", b"pw-9012", b"pw-3456") if value in text]
    assert b"erp.example.test" in text
    assert "erp_api_key" in [entry["item"] for entry in manifest["left_out"]]


def test_text_cannot_run_as_a_formula_but_the_exact_text_is_kept(folder):
    state = session(notes_table=pd.DataFrame({"Note": ['=HYPERLINK("http://x")', "plain"]}))
    archive, _ = opened(build_export("tenant-a", state)[0])
    cells = [row[0] for row in csv.reader(io.StringIO(archive.read("tables/notes_table.csv").decode()))]
    assert cells == ["Note", "'=HYPERLINK(\"http://x\")", "plain"]
    values, _ = read_snapshot(json.loads(archive.read("workspace.json")), store._excluded)
    assert values["notes_table"]["Note"][0] == '=HYPERLINK("http://x")'


def test_a_table_over_the_limit_is_named_and_the_rest_is_there(folder):
    state = session(big_table=pd.DataFrame({"x": range(200_000)}), small_table=pd.DataFrame({"x": [1, 2]}))
    content, manifest = build_export("tenant-a", state, max_bytes=100_000)
    assert "tables/small_table.csv" in opened(content)[0].namelist() and check_export(content) == []
    assert "big_table" in {entry["item"] for entry in manifest["left_out"]}


def test_names_that_become_the_same_file_name_do_not_replace_each_other(folder):
    state = session(**{"Line A/1": pd.DataFrame({"x": [1]}), "line a 1": pd.DataFrame({"x": [2]}), "../../etc": pd.DataFrame({"x": [3]})})
    archive, _ = opened(build_export("tenant-a", state)[0])
    tables = [name for name in archive.namelist() if name.startswith("tables/")]
    assert sorted(archive.read(name) for name in tables) == [b"x\n1\n", b"x\n2\n", b"x\n3\n"]
    assert len({name.casefold() for name in tables}) == 3 and not any(".." in name for name in tables)


def test_the_check_finds_a_changed_a_missing_and_an_added_file(folder):
    content, _ = build_export("tenant-a", session(kpi_table=pd.DataFrame({"x": [1]})))
    source, target = zipfile.ZipFile(io.BytesIO(content)), io.BytesIO()
    with zipfile.ZipFile(target, "w") as changed:
        for name in source.namelist():
            if name != "account.json":
                changed.writestr(name, b"x\n2\n" if name == "tables/kpi_table.csv" else source.read(name))
        changed.writestr("extra.txt", "x")
    assert sorted(check_export(target.getvalue())) == ["Changed: tables/kpi_table.csv", "Missing: account.json", "Not in the manifest: extra.txt"]


def test_the_customer_can_make_the_file_on_the_account_page(edge):  # noqa: F811
    at = sign_in(open_app())
    at.session_state["downtime_table"] = pd.DataFrame({"Minutes": [1, 2]})
    at.button(key="shoir_shell_edit_account").click().run()
    ours = "shoir_shell_download_data_export"
    assert ours not in [button.key for button in at.get("download_button")]
    at.button(key="shoir_shell_prepare_data_export").click().run()
    assert not at.exception and ours in [button.key for button in at.get("download_button")]
    owner, content, manifest = at.session_state[_READY]
    assert owner == "tenant-a" and check_export(content) == []
    assert "tables/downtime_table.csv" in [entry["path"] for entry in manifest["files"]]
    assert _READY not in edge.state("tenant-a"), "the file itself is not saved with the workspace"


def test_what_is_not_in_the_file_is_named(folder):
    table = pd.DataFrame({"x": [1]})
    _, manifest = build_export("tenant-a", session(trial_runs=table, regression_dataset=table, **{store.RESTORE_FAILED: True}))
    items = [entry["item"] for entry in manifest["left_out"]]
    assert sorted(items) == ["Your saved workspace", "trial_runs"] and len(items) == len(set(items))
    assert "tables/regression_dataset.csv" in [entry["path"] for entry in manifest["files"]]


def test_the_regression_table_is_saved_with_the_workspace():
    # Every module, not only app.py: the old name must not come back wherever the code is moved to.
    assert "reg_dataset" not in application_text() and not store._excluded("regression_dataset")


def test_a_column_that_can_hold_passwords_is_pointed_out(folder):
    _, manifest = build_export("tenant-a", session(machines=pd.DataFrame({"Machine": ["M1"], "API key": ["made-up"]})))
    assert manifest["may_hold_secrets"] == ["machines: API key"]
    assert "the app itself uses" in " ".join(manifest["never_included"])


def test_long_texts_and_records_count_towards_the_limit(folder):
    long_text = pd.DataFrame({"note": ["x" * 20_000] * 100})
    with acting_for("tenant-a"), connect_records() as conn:
        conn.execute("CREATE TABLE big_notes(note TEXT)")
        conn.executemany("INSERT INTO big_notes VALUES(?)", [("y" * 20_000,)] * 100)
    content, manifest = build_export("tenant-a", session(notes_table=long_text), max_bytes=1_000_000)
    assert {"notes_table", "big_notes"} <= {entry["item"] for entry in manifest["left_out"]}
    assert sum(entry["bytes"] for entry in manifest["files"]) <= 1_010_000 and check_export(content) == []


def test_a_table_that_is_only_in_the_csv_file_is_named_once(folder):
    content, manifest = build_export("tenant-a", session(big_table=pd.DataFrame({"x": range(20_000)})), max_bytes=220_000)
    assert "tables/big_table.csv" in opened(content)[0].namelist()
    assert [entry for entry in manifest["left_out"]] == [{"item": "big_table", "kind": "tables", "reason": "Too large for workspace.json. Its tables are in the file as CSV, except those named here."}]


def test_the_page_never_offers_a_file_of_another_account():
    from streamlit.testing.v1 import AppTest

    def page():
        import streamlit as st
        import shoir_data_export as export

        st.session_state["current_user"] = "tenant-b"
        st.session_state[export._READY] = ("tenant-a", b"zip", {"files": [], "left_out": [], "may_hold_secrets": [], "never_included": [], "created_at": "2026-01-01T00:00"})
        export.render_data_export()

    at = AppTest.from_function(page).run()
    assert not at.exception and not at.get("download_button")


def test_a_table_written_in_parts_is_the_same_as_in_one_piece():
    from shoir_data_export import _csv_bytes
    from shoir_safe_export import safe_csv

    rows = 45_001
    table = pd.DataFrame({"a": [number / 3 for number in range(rows)], "b": ["=x", None, "y"] * (rows // 3) + ["z"], "c": [1.0, None, 3.0] * (rows // 3) + [4.0]})
    dated = table.assign(d=pd.to_datetime(["2026-01-01 00:00"] * (rows - 1) + ["2026-01-02 10:30"]))
    for frame in (table, table.iloc[::2], dated, table.iloc[:0], pd.DataFrame()):
        assert _csv_bytes(frame, 10**9) == safe_csv(frame, index=not isinstance(frame.index, pd.RangeIndex)).encode()
    with pytest.raises(MemoryError):
        _csv_bytes(table, 1000)


def test_a_record_and_a_table_of_one_name_are_told_apart(folder):
    with acting_for("tenant-a"), connect_records() as conn:
        conn.execute("CREATE TABLE orders(note TEXT)")
        conn.executemany("INSERT INTO orders VALUES(?)", [("y" * 20_000,)] * 100)
    _, manifest = build_export("tenant-a", session(orders=pd.DataFrame({"x": [1]})), max_bytes=1_000_000)
    assert [entry["path"] for entry in manifest["files"] if entry.get("item") == "orders"] == ["tables/orders.csv"]
    assert [entry["kind"] for entry in manifest["left_out"] if entry["item"] == "orders"] == ["records"]


def test_workbooks_series_and_lists_under_a_reserved_name_are_named(folder):
    table = pd.DataFrame({"x": [1]})
    _, manifest = build_export("tenant-a", session(trial_book={"Plan": table}, download_s=table["x"], uploaded_list=[table], uploaded_deep={"a": {"b": table}}))
    assert {"trial_book", "download_s", "uploaded_list", "uploaded_deep"} <= {entry["item"] for entry in manifest["left_out"]}


@pytest.mark.parametrize("value", ["postgresql://reader:made-up@db.example.com/x", {"Authorization": "Bearer made-up-token-01"}, "host=db password=made-up", "AccountKey=made-up", "Basic dXNlcjpwYXNz", "password=nonesuch", "Bearer eyJhbGci.abc", "postgresql://reader:made/up@db.example.com/x"])
def test_an_address_with_a_password_or_a_token_is_pointed_out(folder, value):
    assert any("workspace.json" in line for line in build_export("tenant-a", session(notes_of_mine=value))[1]["may_hold_secrets"])
    assert build_export("tenant-a", session(notes_of_mine="https://api.example.com:8443/users/@me Basic training course 2026, Basic information, Basic JavaScript, Basic PowerPoint, Bearer capacity, sk-learn-version-1, secret = none"))[1]["may_hold_secrets"] == []
