"""Text that a customer imported stays text in every Excel and CSV file, and never becomes a formula.

Each file is opened again with openpyxl or the csv module, and the cells are checked. No service is contacted.
"""
from __future__ import annotations

import ast
import csv
import io
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from openpyxl import Workbook, load_workbook
from streamlit.testing.v1 import AppTest

from shoir_safe_export import excel_writer, safe_csv

ROOT = Path(__file__).resolve().parents[1]
LINK = '=HYPERLINK("http://example.test","Open")'
COMMAND = "=cmd|' /C calc'!A0"
URL = "https://example.test/part"
DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
NUMBER = re.compile(r"[+-]?\d+(\.\d+)?")


def imported() -> pd.DataFrame:
    """A table as a customer could import it. The last heading is a formula too."""
    return pd.DataFrame({"Part": [LINK, COMMAND, URL, "Plain"], "Qty": [-5, 2, 3, 4], "=1+1": ["@SUM(A1)", "-5", "+1+1", "ok"]})


def formulas(payload: bytes) -> dict[str, str]:
    return {f"{ws.title}!{cell.coordinate}": cell.value
            for ws in load_workbook(io.BytesIO(payload)) for row in ws.iter_rows() for cell in row if cell.data_type == "f"}


def assert_text(payload: bytes, *expected: str) -> None:
    """No formula and no web link in the file, and each expected value is there as a text cell."""
    assert formulas(payload) == {}
    text = set()
    for ws in load_workbook(io.BytesIO(payload)):
        for row in ws.iter_rows():
            for cell in row:
                assert not (cell.hyperlink and cell.hyperlink.target), f"{ws.title}!{cell.coordinate} is a link"
                if cell.data_type == "s":
                    text.add(cell.value)
    assert set(expected) <= text


def rows(payload: bytes | str) -> list[list[str]]:
    text = payload.decode("utf-8-sig") if isinstance(payload, bytes) else payload
    return list(csv.reader(io.StringIO(text, newline="")))


def assert_inert_csv(payload: bytes | str, *expected: str) -> None:
    fields = [field for row in rows(payload) for field in row]
    assert [f for f in fields if f.startswith(DANGEROUS) and not NUMBER.fullmatch(f)] == []
    assert set(expected) <= set(fields)


@pytest.fixture(autouse=True)
def downloads(monkeypatch, tmp_path):
    """The files behind the download buttons of the last page run, by file name."""
    import streamlit.elements.widgets.button as button

    files: dict[str, bytes] = {}
    original = button.marshall_file

    def keep(coordinates, data, proto, mimetype, file_name=None, **options):
        files[file_name] = data.encode("utf-8") if isinstance(data, str) else data
        return original(coordinates, data, proto, mimetype, file_name, **options)

    monkeypatch.setattr(button, "marshall_file", keep)
    monkeypatch.chdir(tmp_path)
    return files


@pytest.fixture
def app(monkeypatch, downloads):
    """Open a module in the real app with the account service replaced."""
    import durable_account_store
    from shoir_application_shell import _module_target_section

    def fake_edge(action, payload=None):
        return {"ok": True, "state_json": None, "updated_at": None} if action == "workspace_load" else {"ok": True}

    monkeypatch.setattr(durable_account_store, "_edge_call", fake_edge)

    # The menu section has to list the module, or the second run falls back to another page.
    def open_module(name: str, tier: str = "Enterprise Plus Tier", section: str | None = None, **state) -> AppTest:
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        # A real sign-in always carries the end date that the account service gave (owner decision D-05): a session
        # without one is refused, so a session built by hand has to carry one too.
        for key, value in {"authenticated": True, "current_user": "synthetic-user", "user_tier": tier, "user_role": "User",
                           "remote_session_token": "synthetic-token", "subscription_expires_at": "2099-01-01T00:00:00+00:00",
                           "_shoir_requested_module": name,
                           "shoir_shell_section": section or _module_target_section(name), **state}.items():
            at.session_state[key] = value
        at.run()
        assert not at.exception and at.session_state["selected_module"] == name
        return at

    return open_module


# --------------------------------------------------------------------------- the two helpers

def test_csv_text_gets_an_apostrophe_and_numbers_do_not_change():
    table = pd.DataFrame({
        "text": [LINK, "+1+1", "-A1", "@SUM(A1)", "\tx", "\rx", "-5", "+3.2", "-1e-3", "-5\n", "a=b", "", None],
        "number": [-1.5, 2.25, np.nan] + [-3.0] * 10,
    })
    written = rows(safe_csv(table, index=False))
    assert [row[0] for row in written] == [
        "text", "'" + LINK, "'+1+1", "'-A1", "'@SUM(A1)", "'\tx", "'\rx", "-5", "+3.2", "-1e-3", "'-5\n", "a=b", "", ""]
    assert [row[1] for row in written[1:5]] == ["-1.5", "2.25", "", "-3.0"]
    assert table.loc[0, "text"] == LINK, "the caller's table must not change"


def test_csv_covers_headings_index_labels_categories_and_repeated_columns():
    table = pd.DataFrame([["=a", -1, "x"]], columns=["=h", "same", "same"], index=pd.Index(["=i"], name="@n"))
    assert rows(safe_csv(table)) == [["'@n", "'=h", "same", "same"], ["'=i", "'=a", "-1", "x"]]
    levels = pd.DataFrame([[1]], index=pd.MultiIndex.from_tuples([("=i", -2)], names=["-n", "m"]), columns=["v"])
    assert rows(safe_csv(levels)) == [["'-n", "m", "v"], ["'=i", "-2", "1"]]
    assert rows(safe_csv(pd.DataFrame({"c": pd.Categorical(["=a", "b"])}), index=False)) == [["c"], ["'=a"], ["b"]]


def test_csv_of_harmless_data_is_the_same_file_as_before():
    table = pd.DataFrame({"mixed": [1, None, 2.5, True], "day": pd.date_range("2026-01-01", periods=4),
                          "small": np.array([0.1] * 4, dtype="float32"), "whole": pd.array([1, None, 3, -4], dtype="Int64")})
    for options in ({}, {"index": False}, {"index": False, "date_format": "%d/%m/%Y"}):
        assert safe_csv(table, **options) == table.to_csv(**options)


def test_excel_writer_keeps_text_and_still_writes_a_formula_on_request():
    out = io.BytesIO()
    with excel_writer(out) as writer:
        imported().to_excel(writer, sheet_name="Data")
        writer.sheets["Data"].write_formula("G1", "=SUM(C2:C5)")
    assert formulas(out.getvalue()) == {"Data!G1": "=SUM(C2:C5)"}


def writers_in(source: str) -> list[int]:
    return [node.lineno for node in ast.walk(ast.parse(source))
            if "ExcelWriter" in {getattr(node, "attr", None), getattr(node, "id", None)}
            or (isinstance(node, ast.alias) and node.name == "ExcelWriter")]


def test_only_the_safe_module_opens_an_excel_writer():
    assert writers_in("with pd.ExcelWriter(out) as w: pass") and writers_in("from pandas import ExcelWriter")
    files = [*ROOT.glob("*.py"), *(ROOT / "pages").glob("*.py"), *(ROOT / "scripts").glob("*.py")]
    found = {path.name: lines for path in files if (lines := writers_in(path.read_text(encoding="utf-8")))}
    assert list(found) == ["shoir_safe_export.py"], f"Use shoir_safe_export.excel_writer instead: {found}"


# --------------------------------------------------------------------------- engines and shared screens

def export_bar_page():
    import streamlit as st
    from industrial_platform import render_export_bar

    render_export_bar("Quality", [("=Parts!A1", st.session_state["table"])], [], "Starter", "synthetic-user")


def test_main_export_bar(downloads):
    at = AppTest.from_function(export_bar_page, default_timeout=60)
    at.session_state["table"] = imported()
    at.run()
    assert not at.exception
    assert_text(downloads["shoir_ie_quality.xlsx"], LINK, COMMAND, URL, "@SUM(A1)", "=1+1")


def test_chart_titles_from_data_are_not_cell_references():
    from shoir_upgrade import build_excel_report

    payload = build_excel_report("T", [("Data", pd.DataFrame({"[http://example.test/x.xlsx]S!A1": ["a", "b"], "Qty": [1, 2]}))])
    chart = zipfile.ZipFile(io.BytesIO(payload)).read("xl/charts/chart1.xml").decode()
    assert "[http://example.test/x.xlsx]S! A1</a:t>" in chart
    assert all("example.test" not in reference for reference in re.findall(r"<c:f>(.*?)</c:f>", chart))


def test_module_parity_workbook_and_bundle():
    import shoir_module_parity as parity

    table = imported()
    checks, summary = parity.validate_module_dataframe(table), parity.summarize_module_dataframe(table)
    xlsx = parity._build_export_xlsx("Quality", table, checks, summary, None)
    assert_text(xlsx, LINK, COMMAND, URL, "=1+1")
    bundle = zipfile.ZipFile(io.BytesIO(parity._build_export_zip("Quality", table, checks, summary, xlsx, None)))
    assert_inert_csv(bundle.read("quality_data.csv"), "'" + LINK, "'" + COMMAND, "'=1+1", "-5")


def test_excel_studio_from_upload_to_workbook_and_csv_files():
    import shoir_excel_studio as studio

    source = Workbook()
    sheet = source.active
    sheet.title = "Parts"
    # The repeated keys and the e-mail column make the studio copy customer text into its own review sheets.
    for row in ([LINK, "Qty", "Owner"], [COMMAND, 10, "=a"], ["=x ", 20, "=b"], ["=X", 30, "=c"], ["P-4", 40, "=d"]):
        sheet.append(row)
    for row in sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet["B6"] = "=SUM(B2:B5)"
    raw = io.BytesIO()
    source.save(raw)

    result = studio.process_uploaded_workbook(raw.getvalue(), "parts.xlsx")
    assert_text(result["xlsx"], COMMAND)
    contract = load_workbook(io.BytesIO(result["xlsx"]))["DATA CONTRACT"]
    assert any(str(c.value).startswith("=HYPERLINK") and c.data_type == "s" for row in contract.iter_rows() for c in row)
    assert_inert_csv(studio._excel_export_clean_csv(result), "'" + COMMAND)
    bundle = zipfile.ZipFile(io.BytesIO(result["bundle"]))
    names = [name for name in bundle.namelist() if name.endswith(".csv")]
    assert {"clean_csv/Parts.csv", "raw_csv/Parts.csv"} <= set(names)
    for name in names:
        assert_inert_csv(bundle.read(name))


def test_facility_layout_and_capacity_recovery_workbooks():
    from shoir_capacity_recovery import build_capacity_recovery_excel
    from shoir_facility_layout import _export_workbook

    departments = pd.DataFrame({"id": [LINK, "B"], "name": [COMMAND, "Paint"]})
    flows = pd.DataFrame({"from_id": [LINK], "to_id": ["B"], "loads_day": [-5]})
    closeness = pd.DataFrame({"From": [LINK], "To": ["B"], "Relationship": ["A"], "Reason": [URL]})
    layout = _export_workbook(departments, flows, closeness)
    assert_text(layout, LINK, COMMAND, URL)
    assert load_workbook(io.BytesIO(layout))["SLP_Matrix"]["A2"].value == LINK

    evidence = {key: LINK for key in ("formula_version", "source_name", "source_type", "input_sha256", "result_sha256",
                                      "result_classification", "scenario_classification", "created_at")}
    assert_text(build_capacity_recovery_excel(imported(), imported(), {**evidence, "assumptions": [COMMAND]}), LINK, COMMAND, URL)


# --------------------------------------------------------------------------- the Industrial Workbook

def test_workbook_formulas_stay_formulas_and_imported_text_stays_text():
    import shoir_industrial_workbook as workbook

    sheets = {"Order": pd.DataFrame({"Part": [LINK, COMMAND], "Qty": [10, 14], "Cost": [12.5, 9.5], "Total": [None, None]}),
              "Mix/1": pd.DataFrame({"N": [3.0], "Copy": [None], "Text": ["=B1*2"]})}
    registered = {"Order": {"D1": "=B1*C1", "D2": "=SUM(B1:B2)*Rate"}, "Mix/1": {"B1": "='Order'!B2+A1"}}
    sheets, _ = workbook.evaluate_workbook_formulas(sheets, registered, {"Rate": {"value": 2.0}})
    payload = workbook._serialize_workbook(sheets, registered, {"Order": {LINK: "Part"}}, {"Rate": {"value": 2.0, "unit": LINK}})

    # The export has a title, a row count and the headings above the data, so row 1 of the workbook is row 4.
    # The "/" is not allowed in an Excel sheet name.
    assert formulas(payload) == {"Order!D4": "=(B4*C4)", "Order!D5": "=(SUM(B4:B5)*'VARIABLES'!$B$2)", "Mix1!B4": "=('Order'!B5+A4)"}
    shown = load_workbook(io.BytesIO(payload), data_only=True)
    # 10 x 12.5 = 125; (10 + 14) x 2 = 48; 14 + 3 = 17.
    assert (shown["Order"]["D4"].value, shown["Order"]["D5"].value, shown["Mix1"]["B4"].value) == (125, 48, 17)
    assert shown["VARIABLES"]["B2"].value == 2
    text = load_workbook(io.BytesIO(payload))
    for sheet, cell, value in (("Order", "A4", LINK), ("Order", "A5", COMMAND), ("Mix1", "C4", "=B1*2"),
                               ("FORMULA REGISTER", "C2", "=B1*C1"), ("SEMANTIC MAP", "B2", LINK), ("VARIABLES", "C2", LINK)):
        assert (text[sheet][cell].data_type, text[sheet][cell].value) == ("s", value)
    assert text["FORMULA REGISTER"]["D2"].value == "Formula in D4"


@pytest.mark.parametrize("formula, reason", [
    (LINK, "not allowed"),                                  # not a workbook function
    (COMMAND, "Unsupported"),                               # not a formula at all
    ("=OEE(0.9,0.9,0.9)", "Excel does not have"),           # Excel would show #NAME?
    ("=AVERAGE(A1:A3)", "empty or text"),                   # the workbook counts the empty cell as 0: 10 / 3, Excel 10 / 2
    ("=B1+1", "Circular"),
    ("=A0", "outside"),                                     # would point at the heading row
])
def test_a_formula_that_excel_would_not_repeat_is_exported_as_its_value(formula, reason):
    import shoir_industrial_workbook as workbook

    sheets, _ = workbook.evaluate_workbook_formulas({"S": pd.DataFrame({"A": [4.0, None, 6.0], "B": [1.0, 1.0, 1.0]})}, {"S": {"B1": formula}})
    payload = workbook._serialize_workbook(sheets, {"S": {"B1": formula}})
    assert formulas(payload) == {}
    book = load_workbook(io.BytesIO(payload))
    assert book["S"]["B4"].value == pytest.approx(float(sheets["S"].iloc[0, 1]))
    assert reason in book["FORMULA REGISTER"]["D2"].value


def test_round_is_exported_as_a_formula_now_that_the_workbook_rounds_a_half_away_from_zero_as_excel_does():
    """The workbook used to round 2.5 to 2, so the formula was exported as a value. Excel's ROUND gives 3, and so does the workbook."""
    import shoir_industrial_workbook as workbook

    registered = {"S": {"B1": "=ROUND(2.5,0)", "B2": "=ROUND(-2.5,0)"}}
    sheets, _ = workbook.evaluate_workbook_formulas({"S": pd.DataFrame({"A": [4.0, 6.0], "B": [1.0, 1.0]})}, registered)
    payload = workbook._serialize_workbook(sheets, registered)
    assert formulas(payload) == {"S!B4": "=ROUND(2.5,0)", "S!B5": "=ROUND((-2.5),0)"}  # the export brackets a sign
    assert (sheets["S"].iloc[0, 1], sheets["S"].iloc[1, 1]) == (3, -3)


def test_saved_workbook_returns_text_that_looks_like_a_formula():
    import shoir_industrial_workbook as workbook

    saved = workbook._deserialize_workbook(workbook._serialize_persistence_workbook({"S": imported()}))
    assert saved["S"]["Part"].tolist() == [LINK, COMMAND, URL, "Plain"]


def test_workbook_page_exports_the_applied_formula_and_the_imported_text(app, downloads):
    import shoir_industrial_workbook as workbook

    sheet = pd.DataFrame({"Part": [LINK, "B"], "Qty": [10, 14], "Cost": [12.5, 9.5], "Total": [0.0, 0.0]})
    at = app("Industrial Workbook", **{workbook.WORKBOOK_STATE_KEY: {"Sheet1": sheet}})
    at.text_input(key="industrial_workbook_formula_cell").input("D1")
    at.text_input(key="industrial_workbook_formula_value").input("=B1*C1")
    at.button(key="industrial_workbook_apply_formula").click().run()
    downloads.clear()
    at.run()  # The two buttons at the top are drawn before the formula is applied.
    assert not at.exception
    payload = downloads["shoir_ie_sheet1_workbook.xlsx"]
    assert formulas(payload) == {"Sheet1!D4": "=(B4*C4)"}
    assert load_workbook(io.BytesIO(payload), data_only=True)["Sheet1"]["D4"].value == 125
    assert load_workbook(io.BytesIO(payload))["Sheet1"]["A4"].value == LINK
    register = zipfile.ZipFile(io.BytesIO(downloads["shoir_ie_sheet1_evidence.zip"])).read("formula_register.csv")
    assert_inert_csv(register, "'=B1*C1")


# --------------------------------------------------------------------------- the real app

@pytest.fixture
def named_release(monkeypatch):
    """The app is told its release, so a download's name can be compared with a name written out in the test."""
    import shoir_lineage

    monkeypatch.setenv("SHOIR_RELEASE", "test-2026.12")
    shoir_lineage.release.cache_clear()
    yield "test-2026.12"
    monkeypatch.undo()
    shoir_lineage.release.cache_clear()


def test_enterprise_integration_pack_and_csv(app, downloads, named_release):
    import shoir_enterprise_integration as integration

    at = app("Enterprise Integration & Collaboration", section="DECISIONS")
    for kind, row in (("connectors", {"connector_id": "C1", "name": LINK, "notes": URL}), ("assets", {"asset_id": "A1", "filename": COMMAND}),
                      ("activity", {"id": 1, "subject": LINK, "details": "-2+3"})):
        complete = {column: row.get(column, "Draft") for column in integration._REGISTRY_COLUMNS[kind]}
        integration._write_registry_frame(kind, "synthetic-user", "default", pd.DataFrame([complete]), at.session_state)
    downloads.clear()
    at.run()
    assert not at.exception
    assert_text(downloads["shoir_ie_enterprise_workspace.xlsx"], LINK, COMMAND, URL, "-2+3")
    # V11A-8.7: the CSV file names the release in its name, and its content is still the plain table.
    assert_inert_csv(downloads["enterprise_collaboration_release-test-2026.12.csv"], "'" + LINK, "'-2+3")
    assert "enterprise_collaboration.csv" not in downloads


def test_literature_table_csv_download(app, downloads, named_release):
    at = app("Literature & Citation Matrix", tier="Research Pack Tier", section="RESEARCH")
    for key, value in (("lit_new_authors", COMMAND), ("lit_new_year", "2019"), ("lit_new_title", LINK), ("lit_new_gap", "-5")):
        at.text_input(key=key).input(value)
    at.button(key="lit_add_paper_btn").click().run()
    downloads.clear()
    at.run()
    assert not at.exception
    assert_inert_csv(downloads["synthesis_matrix_export_release-test-2026.12.csv"], "'" + LINK, "-5")
    assert "synthesis_matrix_export.csv" not in downloads


def test_statistics_workbook_from_an_uploaded_file(app, downloads):
    at = app("Statistical Hypothesis Testing", tier="Research Pack Tier", section="RESEARCH")
    data = "Baseline,Trial,Note\n" + "".join(f'{10 + i % 3},{12 + i % 4},"=cmd|calc!A0"\n' for i in range(12))
    at.file_uploader(key="stats_upload").upload("runs.csv", data.encode(), "text/csv").run()
    at.button(key="stats_run").click().run()
    assert not at.exception
    assert_text(downloads["shoir_ie_statistical_analysis_results.xlsx"], "=cmd|calc!A0")


@pytest.mark.parametrize("value", ["\n=1+1", "＝1+1", "＋1", "－1", "＠SUM(A1)", "x;=1+1", "x;+cmd", "x\t=1+1", "=1+1;ok"])
def test_text_that_a_spreadsheet_would_run_is_neutralised_in_every_cell_it_can_start(value):
    text = safe_csv(pd.DataFrame({"a": [value]}), index=False)
    cells = [piece for row in list(csv.reader(io.StringIO(text)))[1:] for cell in row for piece in re.split(r"[;\t]", cell)]
    assert cells and not any(cell.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) for cell in cells), text


def test_a_number_after_a_semicolon_is_not_changed():
    assert safe_csv(pd.DataFrame({"a": ["x;-5", "-5", "plain; text"]}), index=False).splitlines()[1:] == ["x;-5", "-5", "plain; text"]
