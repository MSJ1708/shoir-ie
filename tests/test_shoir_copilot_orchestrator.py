import builtins
import io
import zipfile

import pandas as pd
import pytest

from shoir_copilot_orchestrator import (
    WORKFLOW_STEPS,
    build_graph,
    build_workflow_plan,
    classify_request,
    compare_scenarios,
    inspect_data,
    recommend_module,
    run_analysis,
    stage_copilot_decision,
    resolve_chat_tool_route,
    resolve_chat_module_route,
)


def test_request_classification_routes_common_ie_goals():
    assert classify_request("forecast SKU demand")["intent"] == "forecast"
    assert classify_request("compare baseline to scenario B")["intent"] == "compare"
    assert classify_request("find correlations between drivers")["intent"] == "relationship"
    assert classify_request("analyze defect quality")["intent"] == "quality"
    assert classify_request("optimize routing")["intent"] == "optimization"


def test_module_router_uses_live_module_names():
    module, reason = recommend_module(
        "I need to forecast demand",
        ["Quality Engineering & Reliability", "Advanced ML Demand Forecasting"],
    )
    assert module == "Advanced ML Demand Forecasting"
    assert reason


def test_plan_is_reviewable_before_execution():
    df = pd.DataFrame({"Date": pd.date_range("2026-01-01", periods=8), "Demand": range(10, 18)})
    plan = build_workflow_plan("forecast demand", "Advanced ML Demand Forecasting", df)
    assert plan["requires_approval"] is True
    assert [x["step"] for x in plan["steps"]] == WORKFLOW_STEPS
    assert plan["method"]["method"] == "Demand forecast"


def test_scenario_comparison_handles_scenario_column():
    df = pd.DataFrame(
        {
            "Scenario": ["Baseline", "Baseline", "Scenario B", "Scenario B"],
            "Cost": [100, 120, 90, 95],
            "Service": [95, 96, 97, 98],
        }
    )
    result, meta = compare_scenarios(df)
    assert meta["mode"] == "grouped"
    assert set(result["Scenario"]) == {"Baseline", "Scenario B"}


def test_descriptive_analysis_and_graph_are_grounded_in_data():
    df = pd.DataFrame({"Line": ["A", "B", "C"], "Throughput": [10, 20, 30], "Cost": [5, 7, 9]})
    inspection = inspect_data(df)
    method = {"method": "Descriptive engineering profile"}
    result, meta = run_analysis(df, "descriptive", method)
    assert inspection["rows"] == 3
    assert meta["type"] == "descriptive"
    assert "Measure" in result.columns
    fig = build_graph(result, meta["type"])
    assert fig is not None
    assert fig.data


def test_export_bundle_contains_auditable_artifacts():
    from shoir_copilot_orchestrator import build_export_bundle

    df = pd.DataFrame({"Line": ["A", "B"], "Throughput": [10, 20]})
    inspection = inspect_data(df)
    method = {"method": "Descriptive engineering profile"}
    result, _ = run_analysis(df, "descriptive", method)
    fig = build_graph(result)
    bundle = build_export_bundle(
        "profile this dataset",
        "Engineering Validation Center",
        "COP-TEST123",
        inspection,
        method,
        result,
        "Evidence summary",
        fig,
    )
    with zipfile.ZipFile(io.BytesIO(bundle), "r") as zf:
        names = set(zf.namelist())
        assert "request.txt" in names
        assert "inspection.json" in names
        assert "method.json" in names
        assert "results.csv" in names
        assert "explanation.md" in names
        assert "copilot_analysis.xlsx" in names
        assert "manifest.json" in names


def test_optimization_can_use_existing_solver_hook():
    df = pd.DataFrame({"Signal": ["network"], "Cost": [10], "Capacity": [100]})
    calls = {}

    def fake_validate(customers, warehouses):
        return True, "Validated"

    def fake_solver(customers_tuple, warehouses_tuple, w_cost, w_carbon):
        calls["called"] = True
        return "Optimal", 1234.0, 56.0, [
            {"Customer": "C1", "Assigned Warehouse": "W1", "Haversine Cost ($)": 12.5}
        ]

    from shoir_copilot_orchestrator import run_orchestration

    run = run_orchestration(
        "optimize my network",
        "MILP Solvers",
        df,
        context={
            "customers": [{"Customer": "C1", "lat": 1.0, "lon": 1.0, "Demand": 10}],
            "warehouses": [{"name": "W1", "lat": 1.1, "lon": 1.1, "capacity": 100, "fixed_cost": 500}],
            "milp_solver": fake_solver,
            "validate_network_inputs": fake_validate,
        },
    )
    assert calls["called"] is True
    assert run["analysis_meta"]["type"] == "milp_optimization"
    assert run["analysis_meta"]["solver_status"] == "Optimal"
    assert float(run["analysis_meta"]["total_cost"]) == 1234.0
    assert not run["result"].empty


def test_plan_can_expose_linked_knowledge_context_count():
    df = pd.DataFrame({"Date": pd.date_range("2026-01-01", periods=8), "Demand": range(10, 18)})
    plan = build_workflow_plan("forecast demand using the SOP context", "Advanced ML Demand Forecasting", df, knowledge_documents=3)
    assert "3 linked knowledge document(s)" in plan["steps"][5]["detail"]


def test_export_bundle_carries_linked_knowledge():
    from shoir_copilot_orchestrator import build_export_bundle

    df = pd.DataFrame({"Line": ["A", "B"], "Throughput": [10, 20]})
    inspection = inspect_data(df)
    method = {"method": "Descriptive engineering profile"}
    result, _ = run_analysis(df, "descriptive", method)
    fig = build_graph(result)
    bundle = build_export_bundle(
        "use linked SOP context",
        "Engineering Validation Center",
        "COP-KNOWLEDGE",
        inspection,
        method,
        result,
        "Evidence summary",
        fig,
        "SOP: verify data units before analysis.",
    )
    with zipfile.ZipFile(io.BytesIO(bundle), "r") as zf:
        assert "knowledge_context.txt" in zf.namelist()
        assert b"verify data units" in zf.read("knowledge_context.txt")


def test_stage_copilot_decision_fails_closed_if_enterprise_gate_import_fails(monkeypatch):
    real_import = builtins.__import__

    def blocked_import(name, *args, **kwargs):
        if name == "shoir_enterprise_layer":
            raise ImportError("gate unavailable for test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_import)
    with pytest.raises(RuntimeError, match="authorization and audit service"):
        stage_copilot_decision({"result": pd.DataFrame()}, actor="test-actor")


def test_stage_copilot_decision_propagates_explicit_gate_denial(monkeypatch):
    import shoir_enterprise_layer

    def deny(*args, **kwargs):
        raise PermissionError("test authorization denial")

    monkeypatch.setattr(shoir_enterprise_layer, "enforce_action_gate", deny)
    with pytest.raises(PermissionError, match="test authorization denial"):
        stage_copilot_decision({"result": pd.DataFrame()}, actor="test-actor")


def test_stage_copilot_decision_surfaces_canonical_audit_failure(monkeypatch):
    import industrial_experience
    import shoir_enterprise_layer as enterprise_layer

    monkeypatch.setattr(enterprise_layer, "enforce_action_gate", lambda *a, **kw: None)
    monkeypatch.setattr(industrial_experience, "create_decision", lambda *a, **kw: "DECISION-TEST")
    monkeypatch.setattr(industrial_experience, "save_decision_spec", lambda *a, **kw: None)
    monkeypatch.setattr(industrial_experience, "register_lineage", lambda *a, **kw: None)
    monkeypatch.setattr(enterprise_layer, "upsert_canonical_entity", lambda *a, **kw: "ENTITY-TEST")

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit store unavailable")

    monkeypatch.setattr(enterprise_layer, "record_canonical_event", fail_audit)
    with pytest.raises(RuntimeError, match="Decision DECISION-TEST was created.*canonical audit/linkage completion failed"):
        stage_copilot_decision({"result": pd.DataFrame()}, actor="test-actor", workspace="test-workspace")



from shoir_tool_registry import TOOL_TARGETS


@pytest.mark.parametrize("tool", TOOL_TARGETS, ids=lambda tool: tool["tool_id"])
def test_chat_can_discover_every_canonical_tool_by_stable_id(tool):
    route = resolve_chat_tool_route(
        f'Open {tool["tool_id"]}',
        tool["target_minimum_tier"],
        [],
    )
    assert route is not None
    assert route["tool_id"] == tool["tool_id"]
    assert route["target_required_tier"] == tool["target_minimum_tier"]
    assert isinstance(route["execution_wired"], bool)


@pytest.mark.parametrize("tool", TOOL_TARGETS, ids=lambda tool: tool["tool_id"])
def test_chat_can_discover_every_canonical_tool_by_full_name(tool):
    route = resolve_chat_tool_route(
        f'Please open {tool["canonical_name"]}',
        tool["target_minimum_tier"],
        [],
    )
    assert route is not None
    assert route["tool_id"] == tool["tool_id"]


def test_chat_routes_research_poster_studio_for_research_pack_and_locks_other_tiers():
    allowed = ["Research Poster Studio", "Research AI"]
    route = resolve_chat_module_route("Please open the research poster studio", "Research Pack", allowed)
    assert route is not None
    assert route["module_name"] == "Research Poster Studio"
    assert route["status"] == "available"
    locked = resolve_chat_module_route("open poster studio", "Enterprise", [])
    assert locked is not None
    assert locked["module_name"] == "Research Poster Studio"
    assert locked["status"] == "locked"
    assert locked["required_tier"] == "Research Pack"


def test_chat_discovers_supply_chain_and_simulation_companion_at_their_packages():
    supply = resolve_chat_module_route(
        "open supply chain workbench",
        "Mid-Tier Pro",
        ["Supply Chain & Logistics Workbench"],
    )
    simulation = resolve_chat_module_route(
        "open simulation experiment companion",
        "Enterprise",
        ["Simulation Experiment Companion"],
    )
    assert supply and supply["status"] == "available"
    assert supply["module_name"] == "Supply Chain & Logistics Workbench"
    assert simulation and simulation["status"] == "available"
    assert simulation["module_name"] == "Simulation Experiment Companion"


def test_chat_research_quality_alias_resolves_to_guarded_quality_center_page():
    route = resolve_chat_module_route(
        "open research quality center",
        "Research Pack",
        ["Research AI", "Research Quality Center"],
    )
    assert route is not None
    assert route["module_name"] == "Research Quality Center"
    assert route["status"] == "available"
    assert route["status"] == "available"


def test_chat_respects_native_module_requirement_when_target_tier_is_lower():
    route = resolve_chat_tool_route("Open T004", "Starter", [])
    assert route is not None
    assert route["tool_id"] == "T004"
    assert route["target_required_tier"] == "Starter"
    assert route["module_required_tier"] == "Enterprise"
    assert route["status"] == "locked"


def test_chat_does_not_route_generic_or_ambiguous_requests_to_a_random_target():
    assert resolve_chat_tool_route("hello can you help me", "Enterprise", []) is None
    assert resolve_chat_module_route("please help with my work", "Enterprise", []) is None


def test_chat_surface_exposes_expanded_searchable_module_and_full_target_catalog():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert 'Browse all modules and engineering tools in your package", expanded=True' in source
    assert "for _tool in TOOL_TARGETS:" in source
    assert "MODULE_REQUIREMENTS" in source
    assert "copilot_chat_include_locked" in source
    assert 'value=True,\n                        key="copilot_chat_include_locked"' in source
    assert "not wired to a direct T-code execution action" in source
    assert 'st.switch_page("pages/Research_Quality_Center.py")' in source
    assert '"Catalogue only"' in source




def test_chat_does_not_guess_on_single_generic_module_or_tool_word():
    assert resolve_chat_module_route("simulation", "Enterprise", ["Simulation Experiment Companion"]) is None
    assert resolve_chat_tool_route("inventory", "Mid-Tier Pro", []) is None
    assert resolve_chat_tool_route("bottleneck", "Mid-Tier Pro", [])["tool_id"] == "T025"
    assert resolve_chat_module_route("poster", "Research Pack", ["Research Poster Studio"])["module_name"] == "Research Poster Studio"



def test_chat_t071_and_t090_open_their_guarded_existing_module_routes():
    simulation = resolve_chat_tool_route(
        "open T071",
        "Enterprise",
        ["Simulation Experiment Companion"],
    )
    research = resolve_chat_tool_route(
        "open T090",
        "Research Pack",
        ["Research Poster Studio", "Research AI", "Research Quality Center"],
    )
    assert simulation is not None
    assert simulation["route_kind"] == "module"
    assert simulation["module_name"] == "Simulation Experiment Companion"
    assert simulation["status"] == "available"
    assert research is not None
    assert research["route_kind"] == "module"
    assert research["module_name"] == "Research Quality Center"
    assert research["status"] == "available"
