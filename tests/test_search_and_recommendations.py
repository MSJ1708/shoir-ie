"""Searches typed the way engineers type them, and the module or tool that must come first."""
from __future__ import annotations

import ast
import csv
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
from fake_edge import NEVER, FakeEdge
from industrial_platform import PLATFORM_CATALOG
from shoir_application_shell import _module_choices
from shoir_copilot_orchestrator import build_workflow_plan, recommend_module
from shoir_live_visuals import discover_visual_tables
from shoir_tier_capabilities import MODULE_REQUIREMENTS
from shoir_tool_registry import TOOL_BY_ID, TOOL_TARGETS, find_tool
from shoir_upgrade import copilot_module_recommendation

ROOT = Path(__file__).resolve().parents[1]
MODULES = list(MODULE_REQUIREMENTS)
METADATA = {row["name"]: row for row in PLATFORM_CATALOG}

TOOL_SEARCHES = {
    "T021": "time study; stopwatch study; standard time",
    "T022": "work sampling",
    "T023": "takt; takt time",
    "T024": "line balancing; balance the assembly line; SALBP",
    "T025": "bottleneck; bottlenecks; bottelneck; bottle neck; constraint; theory of constraints",
    "T026": "OEE; O.E.E.; oee calculator; machine downtime; machines keep stopping; six big losses",
    "T027": "VSM; SMED; changeover; how do I reduce setup time on my press",
    "T028": "pareto; 5 whys; root cause; fishbone",
    "T029": "5S; 5-S audit",
    "T030": "kaizen; A3",
    "T031": "SPC; control charts; x-bar chart",
    "T032": "Cpk; Ppk; process capability; process capabilty",
    "T033": "gage R&R; gauge r and r; guage R&R; MSA; measurement system",
    "T034": "AQL; acceptance sampling",
    "T035": "DOE; Taguchi",
    "T036": "ANOVA; regression",
    "T037": "t-test",
    "T038": "FMEA; RPN",
    "T039": "CAPA; 8D",
    "T040": "COPQ; we have too many defects on line 3; scrap",
    "T041": "Weibull",
    "T042": "MTBF; MTTR",
    "T043": "preventive maintenance; preventative maintenance; maintainance schedule; TPM",
    "T044": "RCM",
    "T045": "spare parts; critical spares",
    "T046": "NIOSH; RULA; REBA; lifting; ergonomic; back pain",
    "T050": "TRIR",
    "T051": "forecast; forcasting; demand forcast",
    "T052": "S&OP",
    "T053": "job shop scheduling; schedulling; gantt chart",
    "T054": "MRP; bill of materials; BOM",
    "T055": "EOQ; ROP; reorder point; re-order point; safety stock; safetystock; newsvendor; inventry policy; "
            "optimise inventory; too much stock; running out of stock",
    "T056": "ABC analysis; slow moving stock",
    "T058": "late suppliers; suppliers deliver late; vendor rating; OTIF",
    "T059": "slotting; warehouse picking; pickers walk too far",
    "T061": "MILP; linear programming",
    "T063": "assignment problem; hungarian",
    "T064": "VRP; TSP; travelling salesman; traveling salesman",
    "T065": "facility layout; plant layout; SLP",
    "T066": "cutting stock; bin packing",
    "T069": "facility location",
    "T070": "M/M/1; queueing; queuing; waiting times",
    "T071": "DES; discrete event simulation; simulaton; T071; t071",
    "T072": "Monte Carlo; montecarlo",
    "T076": "process mining",
    "T077": "energy bill",
    "T078": "carbon footprint; CO2; LCA",
    "T081": "NPV; IRR; payback; should we buy a new machine",
    "T083": "ROI",
    "T085": "sample size",
}
MODULE_SEARCHES = {
    "Core IE Tools": "OEE; EOQ",
    "Production Bottleneck & Capacity Recovery Study": "bottleneck; bottelneck; machine downtime",
    "Lean Manufacturing & Shop Floor Operations": "line balancing; takt time; VSM; kanban; 5S",
    "Quality Control, Six Sigma & Reliability": "Cpk; SPC; FMEA; MTBF; capabilty",
    "Quality Engineering & Reliability": "gauge R&R; DOE",
    "Human Factors & Ergonomics (NIOSH)": "NIOSH; RULA; lifting; time study",
    "Inventory Playback": "too much stock; reorder point; stockouts",
    "MEIO Matrix": "MEIO; safety stock",
    "Supplier Risk Matrix": "late suppliers; OTIF; vendor rating",
    "Fleet Routing": "VRP; TSP",
    "Engineering Economics & Finance": "NPV; IRR; depreciation",
    "Production Planning & Control (PPC)": "MRP; MPS",
    "Industrial Sustainability & LCA": "LCA",
    "Digital Twin & Discrete-Event Simulation": "discrete event simulation; queueing",
    "Advanced ML Demand Forecasting": "forecast; forcasting",
    "MILP Solvers": "MILP; linear programing",
    "Predictive Maintenance Hub": "maintenance; machine keeps breaking",
    "Facility Layout & Warehousing": "SLP; plant layout",
    "Statistical Hypothesis Testing": "t-test",
}
NO_MATCH = ["payroll", "chemistry lab", "purple elephant", "casting", "???", "$%&*(", "مرحبا بالعالم", "機械", "\U0001f600"]
MARKUP = "<img src=x onerror=alert(1)> **OEE** [open](javascript:alert(1)) `$x$`"
ODD = [None, "", "   ", "the", "a", "(", "[", "\\", ".*", "%", "' OR 1=1 --", "\x00", 42, "oee " * 5000, "x" * 20000, MARKUP, *NO_MATCH]


def cases(table: dict[str, str]) -> list[tuple[str, str]]:
    return [(query.strip(), expected) for expected, queries in table.items() for query in queries.split(";")]


def search_modules(query: str, modules: list[str] = MODULES, section: str = "HOME") -> list[str]:
    return _module_choices(modules, section, query, METADATA)


@pytest.mark.parametrize("query, tool_id", cases(TOOL_SEARCHES))
def test_the_right_tool_comes_first(query, tool_id):
    assert [tool["tool_id"] for tool in find_tool(query)][:1] == [tool_id]


@pytest.mark.parametrize("query, module", cases(MODULE_SEARCHES))
def test_the_right_module_comes_first(query, module):
    # The open section must not hide a better match in another one.
    assert search_modules(query)[:1] == [module] == search_modules(query, section="RESEARCH")[:1]


@pytest.mark.parametrize("british, american", [
    ("optimisation", "optimization"), ("labour", "labor"), ("gauge", "gage"), ("modelling", "modeling"),
    ("centre of gravity", "center of gravity"), ("analyse", "analyze"), ("queueing", "queuing"), ("programme", "program"),
])
def test_british_and_american_spelling_give_the_same_results(british, american):
    assert find_tool(british) == find_tool(american) and search_modules(british) == search_modules(american)


def test_results_are_ranked():
    for tool in TOOL_TARGETS:
        assert find_tool(tool["canonical_name"])[0] is tool and find_tool(tool["tool_id"])[0] is tool
    for module in MODULES:
        assert search_modules(module)[0] == module
    ids = [tool["tool_id"] for tool in find_tool("safety stock")]
    assert ids[0] == "T055" and "T045" in ids  # exact alias, then a tool that only mentions it
    assert find_tool("Maintenance Back")[0]["tool_id"] == "T049"  # start of the name


@pytest.mark.parametrize("query", ODD, ids=lambda value: repr(value)[:20])
def test_no_search_raises(query):
    find_tool(query)
    search_modules(query)
    copilot_module_recommendation(query)
    recommend_module(query, MODULES)


@pytest.mark.parametrize("query", NO_MATCH)
def test_nothing_is_recommended_when_nothing_matches(query):
    assert find_tool(query) == () and search_modules(query) == []
    assert recommend_module(query, MODULES)[0] is None
    assert recommend_module(query, MODULES, "Fleet Routing")[0] == "Fleet Routing"
    assert "**" not in copilot_module_recommendation(query) and "No module matches" in copilot_module_recommendation(query)


@pytest.mark.parametrize("query", [q for q, _ in cases(MODULE_SEARCHES) + cases(TOOL_SEARCHES)] + [
    "which method for a KPI formula", "compare two scenarios", "process mining", "model drift", "DMAIC", "platform health",
    "oracle erp", "scenario version", "discrete event", "remaining useful life", "board report", "clean my excel file",
])
def test_every_recommended_module_exists_and_states_its_plan(query):
    answer = copilot_module_recommendation(query)
    named = re.findall(r"Recommended module: \*\*(.+?)\*\*", answer)
    if named:
        # This is how app.py reads the plan.
        plan = answer.split("Required tier:", 1)[1].strip().rstrip(".")
        assert MODULE_REQUIREMENTS[named[0]] == plan
    else:
        assert "Required tier:" not in answer
    assert recommend_module(query, MODULES)[0] in {None, *MODULES}


@pytest.mark.parametrize("prompt, module", [
    ("Calculate OEE for my machines", "Core IE Tools"),
    ("find the bottleneck", "Production Bottleneck & Capacity Recovery Study"),
    ("line balancing", "Lean Manufacturing & Shop Floor Operations"),
    ("our suppliers are always late", "Supplier Risk Matrix"),
    ("estimate remaining useful life", "Predictive Maintenance Digital Twin"),
    ("forecast SKU demand using weather and promotions", "Advanced ML Demand Forecasting"),
])
def test_both_recommenders_agree(prompt, module):
    assert recommend_module(prompt, MODULES)[0] == module
    assert f"**{module}**" in copilot_module_recommendation(prompt)


def test_a_better_module_in_a_higher_plan_is_named_with_its_plan():
    starter = [name for name, plan in MODULE_REQUIREMENTS.items() if plan == "Starter"]
    module, reason = recommend_module("late suppliers", starter)
    assert module is None and "Supplier Risk Matrix" in reason and "Mid-Tier Pro" in reason


def test_a_request_without_a_module_still_runs():
    import pandas as pd

    assert discover_visual_tables(None) == []
    assert build_workflow_plan("hello", None, pd.DataFrame({"x": [1, 2]}))["module"] == "AI Copilot"


# ------------------------------------------------------------------------------------------------ on screen

def shell_search(tier: str, query: str) -> AppTest:
    def page(tier, query, modules):
        import streamlit as st
        from industrial_platform import PLATFORM_CATALOG
        from shoir_application_shell import render_global_search

        st.session_state.setdefault("shoir_shell_global_search", query)
        render_global_search(modules, {row["name"]: row for row in PLATFORM_CATALOG}, tier=tier)

    from shoir_tier_capabilities import tier_allows

    modules = [name for name, plan in MODULE_REQUIREMENTS.items() if tier_allows(tier, plan)]
    return AppTest.from_function(page, args=(tier, query, modules), default_timeout=30).run()


def shown(at: AppTest) -> str:
    return "\n".join([str(item.value) for kind in (at.markdown, at.caption, at.info, at.warning, at.error) for item in kind]
                     + [button.label for button in at.button])


@pytest.fixture
def private_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(durable_account_store, "_edge_call", FakeEdge())


def test_results_that_need_another_plan_are_shown_with_that_plan(private_folder):
    text = shown(shell_search("Starter", "OEE"))
    assert "Open · Core IE Tools" in text
    assert "OEE and Loss Analysis · Requires Mid-Tier Pro" in text
    assert "Lean Manufacturing & Shop Floor Operations · Requires Mid-Tier Pro" in text
    # The tool is listed for Professional, but the only screen that runs it needs Enterprise.
    assert "Verified Reporting and Export Studio · Requires Enterprise" in shown(shell_search("Professional", "pdf report"))


def test_a_tool_without_a_screen_cannot_be_opened(private_folder):
    text = shown(shell_search("Enterprise Plus", "VRP"))
    assert "Vehicle Routing Optimizer · Not built yet" in text and "Open · Vehicle Routing Optimizer" not in text
    assert "No screen calculates vehicle routes" in text and "Open · Fleet Routing" in text


def test_markup_in_a_search_is_not_rendered(private_folder):
    text = shown(shell_search("Enterprise Plus", MARKUP)) + copilot_module_recommendation(MARKUP) + recommend_module(MARKUP, MODULES)[1]
    assert not [part for part in ("<img", "onerror", "javascript", "alert(") if part in text]


def test_a_tool_opened_from_the_menu_stays_open(private_folder):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    app.text_input(key="signin_username_input").input("tenant-a")
    app.text_input(key="signin_password_input").input("synthetic")
    app.button(key="btn_sign_action").click().run()
    app.text_input(key="shoir_shell_module_search").input("late jobs").run()
    app.button(key="shoir_sidebar_tool_T053").click().run()
    for _ in range(2):
        assert not app.exception and app.session_state["selected_module"] == "Advanced Planning & Scheduling"
        app.run()


def workbench(query: str = "") -> AppTest:
    page = AppTest.from_file(str(ROOT / "pages" / "Industrial_Engineering_Workbench.py"), default_timeout=90)
    page.session_state["current_user"] = "search-checker"
    page.session_state["authenticated"] = True
    page.session_state["subscription_expires_at"] = "2099-01-01T00:00:00+00:00"
    page.session_state["user_tier"] = "Enterprise Plus Tier"
    page.session_state["subscription_expires_at"] = NEVER
    page.session_state["shoir_shell_allowed_modules"] = MODULES
    page.session_state["shoir_shell_module_metadata"] = {**METADATA, "Core IE Tools": {"category": "Core Optimization"}}
    page.session_state["shoir_100_tool_query"] = query
    return page.run()


def test_the_workbench_lists_the_best_match_first_and_runs_t044(private_folder):
    page = workbench("safety stock")
    assert page.selectbox(key="shoir_100_tool_inspector").value.startswith("T055")
    page.text_input(key="shoir_100_tool_query").set_value("RCM").run()
    page.button(key="tool044_run").click().run()
    assert not page.exception and page.session_state["shoir_tool_result_T044"]


def test_the_workbench_opens_a_module_where_the_next_click_keeps_it(private_folder, monkeypatch):
    import streamlit

    monkeypatch.setattr(streamlit, "switch_page", lambda *args, **kwargs: streamlit.stop())
    page = workbench()
    page.text_input(key="workbench_module_search").set_value("EOQ").run()
    next(button for button in page.button if button.label == "Open module · Core IE Tools").click().run()
    assert page.session_state["_shoir_requested_module"] == "Core IE Tools"
    assert page.session_state["shoir_shell_section"] != "WORKBENCH"  # that section always returns to this page


# ------------------------------------------------------------------------------------------------ registry text

def test_the_registry_says_truthfully_where_each_tool_runs():
    page = ast.parse((ROOT / "pages" / "Industrial_Engineering_Workbench.py").read_text(encoding="utf-8"))
    sets = [
        {item.value for item in node.comparators[0].elts} for node in ast.walk(page)
        if isinstance(node, ast.Compare) and ast.unparse(node.left) == "selected_tool['tool_id']" and isinstance(node.comparators[0], ast.Set)
    ]
    forms = max(sets, key=len)
    for tool_id, tool in TOOL_BY_ID.items():
        text = tool["entitlement_enforcement_points"]
        assert "not yet wired" not in text, tool_id
        assert (tool_id in forms) == text.startswith("Runs from its form in the Workbench"), tool_id
        if tool_id not in forms and tool_id != "T003":  # T003 is the search itself
            runs = tool["existing_module_or_route"] in MODULE_REQUIREMENTS and text.startswith("Runs in the module")
            assert runs != (tool["implementation_status"] == "FOUNDATION_ONLY"), tool_id


def test_the_matrix_file_says_the_same_as_the_registry():
    with (ROOT / "docs" / "SHOIR_100_TOOL_IMPLEMENTATION_MATRIX.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        tool = TOOL_BY_ID[row["tool_id"]]
        assert None not in row, row["tool_id"]
        assert row["existing_module_or_route"] == tool["existing_module_or_route"]
        assert row["implementation_status"] == tool["implementation_status"]
        assert "not yet wired" not in " ".join(row.values())
        if tool["implementation_status"] == "FOUNDATION_ONLY":
            assert row["remaining_gap"] == tool["remaining_gap"]


def test_every_test_named_in_the_registry_exists():
    missing = [
        (tool["tool_id"], name) for tool in TOOL_TARGETS for path, name in re.findall(r"(tests/\w+\.py)::(\w+)", tool["unit_test"])
        if f"def {name}(" not in (ROOT / path).read_text(encoding="utf-8")
    ]
    assert not missing
