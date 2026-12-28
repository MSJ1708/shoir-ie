"""R2-37 follow-up: a package or a chart file made for a button is never saved with the workspace.

The saved workspace has a size limit (``workspace_persistence.MAX_SNAPSHOT_BYTES``) and drops the largest item first. A chart
page now carries plotly.js, so a package or chart file kept in the session is over a megabyte and can push a customer's own
table out of what is saved. These tests save a customer table that fits on its own, add what the product keeps after a button
is used, save, sign in again and look for the table.
"""
from __future__ import annotations

import io
import json
import sqlite3
import threading
import zipfile

import numpy as np
import pandas as pd
import pytest

import workspace_persistence as wp

OWNER = "synthetic-owner-a"
TABLE = "customer_orders_df"


def customer_table(rows: int = 21_000, measures: int = 40) -> pd.DataFrame:
    """About 7.3 MB once saved: it fits under the limit by itself, and not together with a 1.9 MB package."""
    rng = np.random.default_rng(20261228)
    data = {"order_id": np.arange(rows), "line": rng.choice(list("ABCDEFGH"), rows)}
    for i in range(measures):
        data[f"measure_{i:02d}"] = np.round(rng.uniform(0, 1000, rows), 3)
    return pd.DataFrame(data)


@pytest.fixture(scope="module")
def table() -> pd.DataFrame:
    return customer_table()


@pytest.fixture
def db(tmp_path) -> str:
    return str(tmp_path / "workspace_states.db")


def save_and_sign_in_again(db: str, session: dict) -> tuple[dict, dict, int]:
    """Save as the app does, then restore into an empty session. Returns the restored values, the save status and the stored size."""
    assert wp.save_user_workspace(OWNER, session, db) is True
    with sqlite3.connect(db) as conn:
        stored = conn.execute("SELECT length(state_json) FROM workspace_states WHERE username = ?", (OWNER,)).fetchone()[0]
    restored: dict = {}
    wp.restore_user_workspace(OWNER, restored, db)
    return restored, session.get(wp.SAVE_STATUS, {}), stored


def finished_run() -> dict:
    from shoir_copilot_orchestrator import run_orchestration

    frame = pd.DataFrame({"line": list("ABCABC"), "units": [10, 12, 9, 11, 14, 8], "scrap": [1, 2, 1, 0, 3, 1]})
    return run_orchestration("Compare the lines", "Planning", frame, context={})


def test_the_customer_table_fits_by_itself_and_does_not_fit_with_a_package_the_size_the_old_page_kept(db, table):
    """The control. Without it the tests below could pass for a table that is never at risk."""
    alone, status, stored = save_and_sign_in_again(db, {TABLE: table})
    assert TABLE in alone and status["state"] == "saved" and not status["left_out"]
    assert stored < wp.MAX_SNAPSHOT_BYTES < stored + 1_900_000

    from shoir_copilot_orchestrator import build_export_bundle

    run = finished_run()
    package = build_export_bundle(
        run["prompt"], run["module"], run["run_id"], run["inspection"], run["method"], run["result"], run["explanation"], run["figure"]
    )
    assert len(package) > 1_000_000  # plotly.js is inside the chart page
    # The same package under a name that the workspace does keep pushes the table out: this is what the page used to do.
    kept, status, _ = save_and_sign_in_again(db, {TABLE: table, "prepared_package_for_the_control": package})
    assert TABLE not in kept
    assert TABLE in " ".join(status["left_out"])


def test_a_finished_copilot_run_leaves_the_customers_table_in_the_saved_workspace(db, table):
    from shoir_copilot_orchestrator import remember_run

    session: dict = {TABLE: table}
    remember_run(session, finished_run())
    restored, status, _ = save_and_sign_in_again(db, session)
    # The run itself holds plotly figures, which the snapshot cannot pack, so it is named as left out. The table is not.
    assert status["state"] == "saved" and not [name for name in status["left_out"] if TABLE in name]
    assert TABLE in restored and restored[TABLE].shape == table.shape
    assert restored[TABLE]["measure_07"].sum() == pytest.approx(table["measure_07"].sum())
    assert "copilot_orchestrator_export" not in restored
    assert not [key for key, value in restored.items() if isinstance(value, (bytes, bytearray)) and len(value) > 100_000]


@pytest.fixture(scope="module")
def large_source_table() -> pd.DataFrame:
    """The customer's table when it is also what the Copilot is asked about: 42,000 rows, an id, a date, a line and 16 measures."""
    rng = np.random.default_rng(20261228)
    rows = 42_000
    data = {
        "id": np.arange(rows),
        "date": pd.date_range("2025-01-01", periods=rows, freq="min").astype(str),
        "line": rng.choice(list("ABCDEFGH"), rows),
    }
    for i in range(16):
        data[f"m{i:02d}"] = np.round(rng.uniform(0, 1000, rows), 3)
    return pd.DataFrame(data)


def test_a_copilot_run_on_a_large_table_leaves_that_table_in_the_saved_workspace(db, large_source_table):
    """The graph of a run on a large table has one point for each row (over a megabyte as JSON). It is made again by a new run, and
    the saved run cannot be opened again (it holds plotly figures), so it must not take room that the customer's table needs."""
    from shoir_copilot_orchestrator import remember_run, run_orchestration

    alone, status, stored = save_and_sign_in_again(db, {TABLE: large_source_table})
    assert TABLE in alone and status["state"] == "saved" and not status["left_out"]  # the control: it fits by itself

    run = run_orchestration("Compare the lines", "Planning", large_source_table, context={})
    session: dict = {TABLE: large_source_table}
    remember_run(session, run)
    graph = session["copilot_orchestrator_figure_json"]
    assert stored + len(graph) > wp.MAX_SNAPSHOT_BYTES > stored  # the graph is what tips it over

    # The same graph under a name that the workspace does keep pushes the table out: this is what the page did.
    kept, status, _ = save_and_sign_in_again(db, {TABLE: large_source_table, "kept_graph_for_the_control": graph})
    assert TABLE not in kept and TABLE in " ".join(status["left_out"])

    restored, status, _ = save_and_sign_in_again(db, session)
    assert TABLE in restored and restored[TABLE].shape == large_source_table.shape
    assert not [name for name in status["left_out"] if TABLE in name]
    assert "copilot_orchestrator_figure_json" not in restored


def test_a_reproducibility_pack_made_for_a_large_result_is_not_saved_with_the_workspace(db, table):
    """Tool T087 keeps its ZIP in the session. With a large result table in it, the pack is over a megabyte."""
    from shoir_target_engines import build_reproducibility_pack

    rng = np.random.default_rng(20261228)
    result = {"status": "OK", "detail_table": pd.DataFrame({name: rng.uniform(0, 1000, 42_000) for name in "abcd"})}
    pack = build_reproducibility_pack(
        "T021", "Time Study and Standard Time", result, inputs={"cycles": 10}, metadata={}, include_input_snapshot=True, include_result_tables=True
    )["bundle_bytes"]
    assert len(pack) > 1_000_000

    # The same bytes under a name that the workspace does keep push the table out: the control.
    kept, status, _ = save_and_sign_in_again(db, {TABLE: table, "kept_pack_for_the_control": pack})
    assert TABLE not in kept and TABLE in " ".join(status["left_out"])

    restored, status, _ = save_and_sign_in_again(db, {TABLE: table, "shoir_tool_bundle_bytes_T087": pack})
    assert TABLE in restored and restored[TABLE].shape == table.shape
    assert not [name for name in status["left_out"] if TABLE in name]
    assert "shoir_tool_bundle_bytes_T087" not in restored


def test_a_package_that_an_older_version_saved_is_dropped_and_not_saved_again(db, table):
    from shoir_copilot_orchestrator import export_package_for_run, remember_run

    session: dict = {}
    remember_run(session, finished_run())
    package = export_package_for_run(session["copilot_orchestrator_run"], session["copilot_orchestrator_figure_json"])
    # A workspace saved before this change carries the package. Opening it puts the key back into the session.
    older = {TABLE: table, "copilot_orchestrator_export": package}
    restored, status, _ = save_and_sign_in_again(db, older)
    assert TABLE in restored and not [name for name in status["left_out"] if TABLE in name]
    assert "copilot_orchestrator_export" not in restored


def test_remembering_a_run_keeps_no_package_and_no_graph_of_the_run_before():
    from shoir_copilot_orchestrator import remember_run

    first = finished_run()
    session = {"copilot_orchestrator_export": b"left by an older version"}
    remember_run(session, first)
    assert "copilot_orchestrator_export" not in session
    assert session["copilot_orchestrator_run"]["run_id"] == first["run_id"]
    assert "figure" not in session["copilot_orchestrator_run"]
    assert json.loads(session["copilot_orchestrator_figure_json"])["data"]

    second = {**finished_run(), "figure": None}
    remember_run(session, second)
    assert session["copilot_orchestrator_run"]["run_id"] == second["run_id"]
    assert "copilot_orchestrator_figure_json" not in session  # it would be taken for the graph of this run


def test_the_package_is_made_from_the_kept_run_and_holds_that_runs_table_and_chart(tmp_path):
    import re

    from shoir_copilot_orchestrator import export_package_for_run, remember_run

    run = finished_run()
    session: dict = {}
    remember_run(session, run)
    made = export_package_for_run(session["copilot_orchestrator_run"], session["copilot_orchestrator_figure_json"])
    with zipfile.ZipFile(io.BytesIO(made)) as z:
        assert z.read("run_id.txt").decode() == run["run_id"]
        assert z.read("module.txt").decode() == "Planning"
        assert pd.read_csv(io.BytesIO(z.read("results.csv"))).shape == run["result"].shape
        page = z.read("chart.html").decode("utf-8")
        assert not re.findall(r'<script[^>]*\bsrc="(https?://[^"]+)"', page) and len(page) > 1_000_000
        assert json.loads(z.read("chart.json")) == json.loads(run["figure"].to_json())
        assert json.loads(z.read("evidence_manifest.json"))["run_id"] == run["run_id"]


def test_a_run_without_its_result_table_says_what_to_do_instead_of_making_an_empty_package():
    from shoir_copilot_orchestrator import export_package_for_run

    with pytest.raises(ValueError, match="Run the workflow again"):
        export_package_for_run({"run_id": "COP-X", "module": "Planning", "result": None}, None)


def test_the_package_can_be_made_by_a_thread_that_has_no_page_behind_it():
    """The button's file is made when the browser asks for it, outside the page run. It must not need the session."""
    from shoir_copilot_orchestrator import export_package_for_run, remember_run

    session: dict = {}
    remember_run(session, finished_run())
    run, figure = dict(session["copilot_orchestrator_run"]), session["copilot_orchestrator_figure_json"]
    out: dict = {}

    def make():
        try:
            out["bytes"] = export_package_for_run(run, figure)
        except Exception as exc:  # pragma: no cover - reported by the assertion below
            out["error"] = repr(exc)

    worker = threading.Thread(target=make)
    worker.start()
    worker.join(timeout=120)
    assert "error" not in out and zipfile.is_zipfile(io.BytesIO(out["bytes"]))


def _studio_page(rows: int = 50_500):
    """A table of 50,000 rows or more: the studio then asks for a click to prepare each file."""
    import numpy as np
    import pandas as pd
    import streamlit as st

    from shoir_live_visuals import render_live_visualization_studio

    if "plant_readings_df" not in st.session_state:
        rng = np.random.default_rng(3)
        st.session_state["plant_readings_df"] = pd.DataFrame(
            {"reading": rng.normal(10, 1, rows), "shift": rng.choice(["early", "late"], rows)}
        )
    render_live_visualization_studio("Plant readings", expanded=True)


def test_chart_files_prepared_for_a_big_table_are_not_saved_with_the_workspace(db, table):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_function(_studio_page, default_timeout=180).run()
    assert not app.exception
    for label in ("Prepare interactive chart (HTML)", "Prepare chart data (CSV)"):
        button = next(b for b in app.button if label in str(b.label))
        button.click()
        app.run()
        assert not app.exception
    prepared = {key: value for key, value in app.session_state.to_dict().items() if isinstance(value, (bytes, bytearray))}
    assert len(prepared) == 2  # the chart page and the chart data, each prepared by its own button
    assert max(len(value) for value in prepared.values()) > 1_000_000  # the chart page: plotly.js is inside it

    restored, status, _ = save_and_sign_in_again(db, {TABLE: table, **prepared})
    assert status["state"] == "saved" and not [name for name in status["left_out"] if TABLE in name]
    assert TABLE in restored and restored[TABLE].shape == table.shape
    assert not [key for key, value in restored.items() if isinstance(value, (bytes, bytearray))]


def test_the_last_chart_of_each_module_is_not_saved_with_the_workspace(db, table):
    """The live visual studio keeps the JSON of the chart it drew, one key for each module (117 KB for a table of 50,500 rows).
    It is drawn again at every page view and the module page reads it a few lines later in the same run, so a saved copy is
    never used. A customer who opened many modules has many of them, and together they push a table near the limit out."""
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_function(_studio_page, default_timeout=180).run()
    assert not app.exception
    drawn = {key: value for key, value in app.session_state.to_dict().items() if str(key).startswith("liveviz_last_figure_json_")}
    assert drawn and all(isinstance(value, str) and len(value) > 50_000 for value in drawn.values())
    chart = next(iter(drawn.values()))
    opened = 12  # modules opened by the customer, each with its own key

    # The same text under a name that the workspace keeps pushes the table out: the control.
    kept, status, _ = save_and_sign_in_again(db, {TABLE: table, **{f"kept_chart_{i}": chart for i in range(opened)}})
    assert TABLE not in kept and TABLE in " ".join(status["left_out"])

    restored, status, _ = save_and_sign_in_again(db, {TABLE: table, **{f"liveviz_last_figure_json_{i:012x}": chart for i in range(opened)}})
    assert TABLE in restored and restored[TABLE].shape == table.shape
    assert not [name for name in status["left_out"] if TABLE in name]
    assert not [key for key in restored if str(key).startswith("liveviz_last_figure_json_")]
