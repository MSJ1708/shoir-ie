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


def test_the_logs_and_approvals_of_the_account_come_out_and_the_shared_account_file_does_not(folder):
    """CUSTOMER_TRUST_AND_LIFECYCLE.md: every table of the account's own file is exported, a module's own log and approval
    tables among them. The shared file holds the activity log, receipts and requests of every account: the customer gets
    those from the administrator (DATA_REQUESTS_PROCEDURE.md), so nothing of it is read into the export. A counter that
    the app rebuilds from its own code (``NOT_KEPT``) is not customer data and stays out."""
    with acting_for("tenant-a"), connect_records() as conn:
        conn.execute("CREATE TABLE change_approvals (item TEXT, approver TEXT)")
        conn.execute("INSERT INTO change_approvals VALUES ('Die 7 change', 'Planner P')")
        conn.execute("CREATE TABLE run_log (event TEXT)")
        conn.execute("INSERT INTO run_log VALUES ('Line 3 stopped 06:12')")
        conn.execute("CREATE TABLE platform_usage_events (event TEXT)")
        conn.execute("INSERT INTO platform_usage_events VALUES ('rebuilt-counter-marker')")
    shared = connect_shared()
    with shared:
        shared.execute("CREATE TABLE audit_trail (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, user TEXT, action TEXT)")
        shared.execute("INSERT INTO audit_trail (timestamp, user, action) VALUES ('2026-01-05 08:00:00', 'tenant-a', 'shared-log-marker')")
    shared.close()

    content, manifest = build_export("tenant-a", session())
    archive, _ = opened(content)

    from_records = {entry["path"] for entry in manifest["files"] if "rows" in entry and entry["path"].startswith("records/")}
    assert from_records == {"records/change_approvals.csv", "records/run_log.csv"}
    assert archive.read("records/change_approvals.csv").decode().splitlines() == ["item,approver", "Die 7 change,Planner P"]
    assert archive.read("records/run_log.csv").decode().splitlines() == ["event", "Line 3 stopped 06:12"]
    for marker in (b"shared-log-marker", b"rebuilt-counter-marker"):
        assert not any(marker in archive.read(name) for name in archive.namelist()), marker
    assert check_export(content) == []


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
