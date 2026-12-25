"""Every import and run says truthfully where its data came from and which release produced it."""
from __future__ import annotations

import io
import json
import threading
import zipfile

import openpyxl
import pandas as pd
import pytest

import shoir_160
import shoir_excel_runtime as runtime
import shoir_excel_studio as studio
import shoir_lineage as lineage

JANUARY, JUNE = pd.DataFrame({"Qty": [1, 2]}), pd.DataFrame({"Qty": [3, 4]})


def workbook(rows, sheet="Costs"):
    book, stream = openpyxl.Workbook(), io.BytesIO()
    book.active.title = sheet
    for row in rows:
        book.active.append(row)
    book.save(stream)
    return stream.getvalue()


# --------------------------------------------------------------------------- Shared dataset

def test_a_new_dataset_replaces_everything_recorded_about_the_old_one():
    state = {}
    lineage.activate_dataset(state, JANUARY, source="january.xlsx", sheet="Data", file_hash="a" * 64)
    before = lineage.data_context(state)
    assert (before["data_source"], before["source_file_sha256"]) == ("january.xlsx · Data", "a" * 64)
    lineage.activate_dataset(state, JUNE, source="typed table")       # No file, so no file hash.
    after = lineage.data_context(state)
    assert after["source_file_sha256"] == lineage.NOT_RECORDED         # The old hash used to stay.
    assert after["table_sha256"] == lineage.table_fingerprint(JUNE) != before["table_sha256"]
    assert all(state[key].equals(JUNE) for key in lineage.SHARED_TABLE_KEYS)


def test_changing_one_cell_changes_the_table_fingerprint():
    assert lineage.table_fingerprint(JANUARY) == lineage.table_fingerprint(JANUARY.copy())
    assert lineage.table_fingerprint(JANUARY) != lineage.table_fingerprint(JANUARY.replace(2, 5))


def test_the_release_is_the_checked_out_commit_unless_it_is_named(monkeypatch):
    lineage.release.cache_clear()
    monkeypatch.setenv("SHOIR_RELEASE", "2026.12-pilot")
    assert lineage.release() == "2026.12-pilot"
    lineage.release.cache_clear()
    monkeypatch.delenv("SHOIR_RELEASE")
    assert lineage.release() == lineage.NOT_RECORDED or len(lineage.release()) == 12
    lineage.release.cache_clear()


# --------------------------------------------------------------------------- Runs

def test_a_run_keeps_the_result_and_the_data_it_used(tmp_path, monkeypatch):
    state = {}
    monkeypatch.setattr(shoir_160.st, "session_state", state)
    db = str(tmp_path / "runs.db")
    lineage.activate_dataset(state, JANUARY, source="january.xlsx", file_hash="a" * 64)
    done = shoir_160.run_engineering_job("M", "study", {}, "ana", db_path=db, work=lambda: {"total": 3})
    lineage.activate_dataset(state, JUNE, source="june.xlsx", file_hash="b" * 64)
    failed = shoir_160.run_engineering_job("M", "study", {}, "ana", db_path=db, work=lambda: 1 / 0)
    noted = shoir_160.run_engineering_job("M", "note", {}, "ana", db_path=db)
    with shoir_160._db(db) as conn:
        rows = {r[0]: r[1:] for r in conn.execute("SELECT run_id,status,payload_json,duration_ms FROM os160_runs")}
    first = json.loads(rows[done][1])
    assert rows[done][0] == "Completed" and first["result"] == {"total": 3}
    assert first["data_context"]["data_source"] == "january.xlsx"
    assert rows[failed][0] == "Failed" and "result" not in json.loads(rows[failed][1])
    assert rows[noted][0] == "Recorded" and rows[noted][2] is None  # Nothing ran, so there is no duration.


def test_the_run_center_shows_the_data_of_the_run_and_not_the_data_open_now(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    def page():
        import pandas as pd
        import streamlit as st
        from shoir_160 import run_engineering_job
        from shoir_application_shell import render_run_center
        from shoir_lineage import activate_dataset

        activate_dataset(st.session_state, pd.DataFrame({"Qty": [1]}), source="january.xlsx", file_hash="a" * 64)
        run_engineering_job("Demand", "study", {}, "ana", work=lambda: {"total": 1})
        activate_dataset(st.session_state, pd.DataFrame({"Qty": [2]}), source="june.xlsx", file_hash="b" * 64)
        render_run_center("ana", "Enterprise")

    monkeypatch.chdir(tmp_path)
    center = AppTest.from_function(page, default_timeout=60)
    center.session_state["authenticated"], center.session_state["current_user"] = True, "ana"
    center.run()
    assert not center.exception, [e.value for e in center.exception]  # It used to stop with a KeyError.
    shown = json.loads(center.json[0].value)
    assert shown["data_at_run_time"]["data_source"] == "january.xlsx" and shown["payload"]["result"] == {"total": 1}
    assert "june" not in center.json[0].value


# --------------------------------------------------------------------------- Excel cleaning

def test_the_evidence_package_lists_every_cleaning_step():
    raw = workbook([["Item", "Cost"], ["A", "(5.00)"], ["B", "N/A"], ["C", "7"], ["C", "7"]])
    result = runtime.process_fast(raw, "costs.xlsx")
    runtime.prepare_exports(result)
    with zipfile.ZipFile(io.BytesIO(result["bundle"])) as bundle:
        steps = " ".join(step["Details"] for step in json.loads(bundle.read("cleaning_audit.json"))["Costs"])
        source = pd.read_csv(io.BytesIO(bundle.read("source_metadata.csv"))).iloc[0]
    for expected in ("Converted 1 parenthesized", "Converted 1 non-identifier token", "1 row(s) repeat an earlier row exactly"):
        assert expected in steps
    assert source["Merged ranges"] == "Not checked" and source["Imported"] == result["imported_at"]


def test_two_tables_on_one_sheet_are_counted():
    raw = workbook([["Item", "Cost"], ["A", 1], ["B", 2], [None, None], ["Item", "Cost"], ["C", 3]])
    assert runtime._source_metadata(runtime.process_fast(raw, "two.xlsx"))[0]["Detected table blocks"] == 2


def test_imports_at_the_same_moment_do_not_change_each_other(monkeypatch):
    """The reader used to be swapped in a shared variable, so the import that ended first broke the other."""
    entered = {name: threading.Event() for name in ("first.tsv", "second.tsv")}
    proceed = {name: threading.Event() for name in entered}
    real, outcome = studio._definitive_process_uploaded_workbook, {}

    def held(raw, name, **options):
        entered[name].set()
        assert proceed[name].wait(20)
        return real(raw, name, **options)

    monkeypatch.setattr(studio, "_definitive_process_uploaded_workbook", held)

    def load(name):
        try:
            outcome[name] = studio._excel_process(b"Item\tCost\nA\t1\nB\t2\n", name)["cleaned_sheets"]
        except Exception as exc:  # noqa: BLE001 - reported by the assertion below
            outcome[name] = exc

    threads = {name: threading.Thread(target=load, args=(name,)) for name in entered}
    for name, thread in threads.items():   # Both are under way before either reads its file.
        thread.start()
        assert entered[name].wait(20)
    for name, thread in threads.items():   # The first one ends completely before the second one reads.
        proceed[name].set()
        thread.join(20)
    assert all(isinstance(value, dict) for value in outcome.values()), outcome


def test_a_file_read_without_cleaning_says_so(monkeypatch):
    import shoir_module_parity as parity

    def broken(raw, name, **_):
        raise ValueError("no header found")

    monkeypatch.setattr(studio, "process_uploaded_workbook", broken)
    upload = type("Upload", (), {"name": "a.csv", "getvalue": lambda self: b"Item,Cost\nA,1\n"})()
    books, _, note, _ = parity._import_workbook(upload)
    assert books and "without the usual cleaning" in note and "no header found" in note


@pytest.mark.parametrize("name", ["a.csv", "a.xlsx"])
def test_only_empty_cells_are_blank_before_cleaning(name):
    raw = b"Item,Code\nA,NA\nB,\n" if name.endswith("csv") else workbook([["Item", "Code"], ["A", "NA"], ["B", None]])
    sheet = next(iter(studio._enhanced_read_raw_workbook(raw, name).values()))
    assert sheet.iloc[1, 1] == "NA" and pd.isna(sheet.iloc[2, 1])


def test_the_table_that_a_page_uses_does_not_depend_on_chance(monkeypatch):
    """Streamlit lists its values in a random order, and "the first table found" changed between two views of a page."""
    import types

    import shoir_application_shell as shell
    import shoir_enterprise_services as services
    import shoir_live_visuals as visuals

    tables = {f"solver_table_{number:02d}": pd.DataFrame({"a": [number]}) for number in range(20)}
    answers = []
    for names in (list(tables), list(reversed(tables))):
        fake = types.SimpleNamespace(session_state={name: tables[name] for name in names})
        for module in (shell, services, visuals):
            monkeypatch.setattr(module, "st", fake)
        answers.append((
            shell._first_dataframe()[1],
            [name for name, _ in services.current_module_frames("Solver")],
            [key for _, key, _ in visuals.discover_visual_tables("Solver")],
            [key for _, key, _ in visuals.discover_visual_tables("Zzzz")],
        ))
    assert answers[0] == answers[1] and answers[0][0] == "solver_table_00"
