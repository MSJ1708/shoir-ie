"""Five worked examples in the real app: bring in a table, calculate, and find it again after signing out and in.

The expected values are worked by hand or by SciPy, not by the app. No storage service is contacted, and the files of the
server are deleted between the two sign-ins, as on a redeploy.
"""
from __future__ import annotations

import io
import math
import shutil
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
from fake_edge import FakeEdge

ROOT = Path(__file__).resolve().parents[1]
USER = "synthetic-user"


@pytest.fixture(autouse=True)
def edge(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    fake = FakeEdge()
    monkeypatch.setattr(durable_account_store, "_edge_call", fake)
    return fake


def _sign_in(module: str) -> AppTest:
    from shoir_application_shell import _module_target_section
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    at.text_input(key="signin_username_input").input(USER)
    at.text_input(key="signin_password_input").input("synthetic")
    at.button(key="btn_sign_action").click().run()
    metadata = {}
    from industrial_platform import PLATFORM_CATALOG
    metadata.update({item["name"]: item for item in PLATFORM_CATALOG})
    at.session_state["_shoir_requested_module"] = module
    at.session_state["shoir_shell_section"] = _module_target_section(module, metadata)
    at.run()
    assert not at.exception and at.session_state["selected_module"] == module
    return at


def _again(at: AppTest, module: str) -> AppTest:
    next(b for b in at.button if "Logout" in b.label).click().run()
    assert not at.exception
    for left in ("customer_records", "enterprise_full_workspace.db"):
        path = Path(left)
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    return _sign_in(module)


def _csv(table: pd.DataFrame) -> bytes:
    return table.to_csv(index=False).encode()


def _import_and_apply(at: AppTest, module: str, table: pd.DataFrame) -> AppTest:
    """Import in the data panel of the module, then hand the table to the module."""
    from shoir_module_parity import module_token
    token = module_token(module)
    at.file_uploader(key=f"module_parity_upload_{token}").upload("table.csv", _csv(table), "text/csv").run()
    at.button(key=f"module_parity_apply_native_{token}").click().run()
    at.run()
    assert not at.exception
    return at


def _figures(at: AppTest) -> dict[str, str]:
    return {m.label: m.value for m in at.metric}


QUALITY = "Quality Engineering & Reliability"


def test_manufacturing_from_a_list_of_failure_modes_to_their_ranking():
    modes = pd.DataFrame({"Failure Mode": ["Seal leak", "Wrong torque", "Burr"], "Severity": [9, 7, 4], "Occurrence": [2, 6, 5], "Detection": [3, 4, 2]})
    at = _import_and_apply(_sign_in(QUALITY), QUALITY, modes)
    at.button(key="fmea_run").click().run()
    expected = {"Seal leak": 54, "Wrong torque": 168, "Burr": 40}  # 9x2x3, 7x6x4, 4x5x2
    result = at.session_state["fmea_result"]
    assert dict(zip(result["Failure Mode"], result["RPN"])) == expected
    at = _again(at, QUALITY)
    assert at.session_state["fmea_df"]["Failure Mode"].tolist() == modes["Failure Mode"].tolist()
    at.button(key="fmea_run").click().run()
    assert dict(zip(at.session_state["fmea_result"]["Failure Mode"], at.session_state["fmea_result"]["RPN"])) == expected


def test_reliability_from_running_and_failed_units_to_a_life():
    from scipy.stats import CensoredData, weibull_min
    failed, running = [150.0, 230.0, 310.0, 420.0, 500.0, 610.0], [700.0, 700.0]
    units = pd.DataFrame({"Hours": failed + running, "Failed": [True] * 6 + [False] * 2})
    at = _import_and_apply(_sign_in(QUALITY), QUALITY, units)
    at.button(key="weibull_run").click().run()
    shape, _, scale = weibull_min.fit(CensoredData(uncensored=failed, right=running), floc=0)
    for _ in range(2):
        result = at.session_state["weibull_result"]
        assert result["Shape (Beta)"] == pytest.approx(shape, rel=0.01) and result["Scale (Eta)"] == pytest.approx(scale, rel=0.01)
        assert result["B10 Life"] == pytest.approx(scale * (-math.log(0.9)) ** (1 / shape), rel=0.02)
        at = _again(at, QUALITY)
        assert at.session_state["weibull_df"]["Hours"].tolist() == failed + running
        at.button(key="weibull_run").click().run()


def _typed(monkeypatch, columns: set[str], table: pd.DataFrame):
    """AppTest cannot type into a table, so the editor that shows these columns gives back what the user would type."""
    import streamlit as st
    editor = st.data_editor

    def typed(data=None, *args, **kwargs):
        shown = editor(data, *args, **kwargs)
        return table.copy() if columns <= set(getattr(shown, "columns", ())) and not str(kwargs.get("key")).startswith("module_parity") else shown
    monkeypatch.setattr(st, "data_editor", typed)
    return lambda: monkeypatch.setattr(st, "data_editor", editor)


def test_inventory_from_echelons_to_safety_stock(monkeypatch):
    module = "MEIO Matrix"
    echelons = pd.DataFrame({"Supply Chain Echelon": ["Plant", "Store"], "Nodes Count": [1, 4], "Echelon Lead Time (wks)": [4.0, 1.0], "Weekly Demand SD / Node": [50.0, 10.0]})
    stop = _typed(monkeypatch, {"Supply Chain Echelon"}, echelons)
    at = _sign_in(module)
    at.button(key="run_meio_opt_btn").click().run()
    # 1.645 (95%) x 50 x 2 = 164.5 in the plant; 1.645 x 10 x 1 x 4 stores = 65.8. Together 230.3.
    assert _figures(at)["Safety Stock, all nodes"] == "230 units" and _figures(at)["Total Nodes"] == "5"
    at.run()
    stop()
    at = _again(at, module)
    at.button(key="run_meio_opt_btn").click().run()
    assert _figures(at)["Safety Stock, all nodes"] == "230 units"


def test_procurement_from_offers_to_a_ranking(monkeypatch):
    module = "Supplier Risk Matrix"
    # Best in everything, worst in everything, and exactly between the two.
    offers = pd.DataFrame({"Supplier": ["Worst", "Between", "Best"], "Unit Cost ($)": [30.0, 20.0, 10.0], "Lead Time (Days)": [30.0, 20.0, 10.0],
                           "Carbon Score (kg CO2)": [9.0, 6.0, 3.0], "Geopolitical Risk (1-10)": [9.0, 5.0, 1.0]})
    stop = _typed(monkeypatch, {"Supplier", "Unit Cost ($)"}, offers)
    at = _sign_in(module)
    at.run()
    stop()
    for _ in range(2):
        shown = _figures(at)
        assert shown["🏆 Highest Score"] == "Best" and shown["🏢 Suppliers Compared"] == "3"
        assert shown["📊 Average Composite Score"] == "50.0" and shown["💲 Lowest Unit Cost"] == "$10.00"  # (0 + 50 + 100) / 3
        at = _again(at, module)


def test_warehouse_from_a_workbook_of_flows_to_the_daily_movement():
    module = "Facility Layout & Warehousing"
    departments = pd.DataFrame({"ID": ["R", "S", "P"], "Name": ["Receiving", "Storage", "Packing"], "X": [0, 30, 60], "Y": [0, 0, 0], "Area": [200, 500, 100]})
    flows = pd.DataFrame({"From_ID": ["R", "S", "R"], "To_ID": ["S", "P", "P"], "Loads_Day": [40, 25, 5], "Distance_M": [30, 30, 90], "Relationship": ["A", "E", "O"]})
    book = io.BytesIO()
    with pd.ExcelWriter(book) as writer:
        departments.to_excel(writer, sheet_name="Departments", index=False)
        flows.to_excel(writer, sheet_name="From_To_Flows", index=False)
    at = _sign_in(module)
    at.file_uploader(key="fl_import").upload("site.xlsx", book.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet").run()
    assert not at.exception
    for _ in range(2):
        shown = _figures(at)
        # Three departments of 200 + 500 + 100 m2, and 40 + 25 + 5 loads a day.
        assert shown["Total area"] == "800 m²" and shown["Daily movement"] == "70"
        kept = at.session_state["facility_flows_df"]
        assert (kept["loads_day"] * kept["distance_m"]).sum() == 40 * 30 + 25 * 30 + 5 * 90  # 2,400 load-metres a day
        at = _again(at, module)
