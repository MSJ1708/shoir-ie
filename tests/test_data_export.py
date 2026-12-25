"""The export of all of a customer's data: complete, checkable, and never another customer's or a secret."""
from __future__ import annotations

import csv
import io
import json
import zipfile

import pandas as pd
import pytest

import workspace_persistence as store
from shoir_data_export import _READY, build_export, check_export
from shoir_records import acting_for, connect_records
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
