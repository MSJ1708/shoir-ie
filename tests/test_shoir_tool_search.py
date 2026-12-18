"""Regression coverage for user-facing specialist tool discovery and launch."""
from pathlib import Path

from shoir_tool_registry import TOOL_TARGETS, find_tool

ROOT = Path(__file__).resolve().parents[1]


def test_factory_rescue_tools_are_searchable_by_their_human_names():
    expected = {
        "OEE and Loss Analysis": "T026",
        "Bottleneck and Constraint Analyzer": "T025",
        "Spare Parts and Criticality Planner": "T045",
        "Inventory Policy Optimizer": "T055",
        "Warehouse Slotting and Picking Optimizer": "T059",
        "Discrete-Event Simulation": "T071",
        "Discrete Event Simulation": "T071",
        "discrete events emulation": "T071",
        "Engineering Economics Calculator": "T081",
    }
    for query, tool_id in expected.items():
        matches = find_tool(query)
        assert any(item["tool_id"] == tool_id for item in matches), (
            f"{query!r} did not find its specialist tool by its friendly name."
        )


def test_primary_shell_exposes_workbench_and_name_based_tool_launch():
    shell_source = (ROOT / "shoir_application_shell.py").read_text(encoding="utf-8")
    assert "Search modules and tools" in shell_source
    assert "Search modules, engineering tools, datasets, runs, decisions" in shell_source
    assert "Engineering tool matches" in shell_source
    assert "Engineering Workbench" in shell_source
    assert "def _open_workbench_tool(" in shell_source
    assert 'st.switch_page("pages/Industrial_Engineering_Workbench.py")' in shell_source


def test_production_csv_upload_triggers_first_capacity_analysis():
    source = (ROOT / "shoir_capacity_recovery.py").read_text(encoding="utf-8")
    assert 'st.session_state["capacity_recovery_auto_analyze"] = True' in source
    assert 'st.session_state.pop("capacity_recovery_events_editor", None)' in source
    assert 'auto_analyze = bool(st.session_state.pop("capacity_recovery_auto_analyze", False))' in source
    assert "if run_clicked or auto_analyze:" in source



def test_all_100_tools_are_searchable_by_their_canonical_human_names():
    assert len(TOOL_TARGETS) == 100
    for tool in TOOL_TARGETS:
        matches = find_tool(tool["canonical_name"])
        assert any(match["tool_id"] == tool["tool_id"] for match in matches), (
            f"{tool['tool_id']} — {tool['canonical_name']} is not findable by its full name."
        )


def test_workbench_shows_all_100_tools_in_the_open_directory_by_default():
    from streamlit.testing.v1 import AppTest

    page = ROOT / "pages" / "Industrial_Engineering_Workbench.py"
    at = AppTest.from_file(page, default_timeout=90)
    at.session_state["current_user"] = "all-tools-directory-checker"
    at.session_state["authenticated"] = True
    at.session_state["user_tier"] = "Enterprise Plus Tier"
    at.run(timeout=90)
    assert not at.exception, "\\n".join(str(error.value) for error in at.exception)

    inspector = at.selectbox(key="shoir_100_tool_inspector")
    options = list(inspector.options)
    assert len(options) == 100, f"Expected 100 visible directory entries, got {len(options)}."
    assert any("Discrete-Event Simulation" in str(option) for option in options)
    assert any("Bottleneck and Constraint Analyzer" in str(option) for option in options)
    assert any("OEE and Loss Analysis" in str(option) for option in options)

    # People often omit punctuation or search by a spoken description.
    at.text_input(key="shoir_100_tool_query").set_value("Discrete Event Simulation")
    at.run(timeout=90)
    assert not at.exception, "\\n".join(str(error.value) for error in at.exception)
    filtered_options = list(at.selectbox(key="shoir_100_tool_inspector").options)
    assert len(filtered_options) == 1
    assert "Discrete-Event Simulation" in str(filtered_options[0])

    at.text_input(key="shoir_100_tool_query").set_value("discrete events emulation")
    at.run(timeout=90)
    assert not at.exception, "\\n".join(str(error.value) for error in at.exception)
    alias_options = list(at.selectbox(key="shoir_100_tool_inspector").options)
    assert len(alias_options) == 1
    assert "Discrete-Event Simulation" in str(alias_options[0])


def test_live_tool_search_reports_index_health_in_both_navigation_surfaces():
    shell_source = (ROOT / "shoir_application_shell.py").read_text(encoding="utf-8")
    workbench_source = (ROOT / "pages" / "Industrial_Engineering_Workbench.py").read_text(encoding="utf-8")

    assert "sidebar_registry_size = len(TOOL_TARGETS)" in shell_source
    assert "Search diagnostic:" in shell_source
    assert "No specialist tool matched that wording" in shell_source
    assert "specialist tools indexed" in shell_source
    assert "plan-authorized app modules" in shell_source
    assert "No legacy module matched this search" in shell_source
    assert "Specialist tool index:" in workbench_source


def test_primary_workbench_navigation_opens_the_complete_specialist_directory():
    shell_source = (ROOT / "shoir_application_shell.py").read_text(encoding="utf-8")
    app_source = (ROOT / "app.py").read_text(encoding="utf-8")

    assert 'SHELL_VERSION = "3.3"' in shell_source
    assert 'elif surface == "workbench":' in shell_source
    workbench_block = shell_source.split('elif surface == "workbench":', 1)[1].split('elif surface == "guided_workbench":', 1)[0]
    assert 'st.switch_page("pages/Industrial_Engineering_Workbench.py")' in workbench_block
    assert 'st.session_state["shoir_expand_target_directory"] = True' in workbench_block
    assert 'st.session_state["workbench_module_search"] = _workbench_query' in workbench_block
    workbench_page = (ROOT / "pages" / "Industrial_Engineering_Workbench.py").read_text(encoding="utf-8")
    assert "SHOIR-IE shell v3.3" in workbench_page
    assert "Home / Command Center" in workbench_page
    assert 'st.switch_page("app.py")' in workbench_page
    assert 'shoir_shell_allowed_modules' in shell_source
    assert "_shell_module_hits" in workbench_page
    assert "Plan-authorized app modules:" in workbench_page
    assert "All plan-authorized app modules (" in workbench_page
    assert "Open selected app module" in workbench_page
    assert 'st.session_state["_shoir_requested_module"] = _module_name' in workbench_page
    assert 'elif surface == "guided_workbench":' in shell_source
    assert 'st.session_state["shoir_shell_surface"] = "guided_workbench"' in app_source


def test_global_search_does_not_hide_registry_failures_as_zero_matches():
    shell_source = (ROOT / "shoir_application_shell.py").read_text(encoding="utf-8")

    assert "tool_search_error = type(exc).__name__" in shell_source
    assert "Engineering-tool search is unavailable" in shell_source
    assert "Search diagnostic:" in shell_source
    assert "No matching modules, specialist tools, datasets, runs or decisions were found." in shell_source


def test_app_module_search_matches_multiword_terms_and_catalog_metadata():
    from shoir_application_shell import _module_search_matches

    metadata = {
        "Supplier Operations Workspace": {
            "category": "Supply Chain",
            "when": "Monitor supplier performance and logistics risk",
            "example": "Use a supplier scorecard and inventory visibility report",
            "aliases": ["supplier scorecard", "vendor performance"],
        }
    }
    name = "Supplier Operations Workspace"
    assert _module_search_matches("supplier scorecard", name, metadata)
    assert _module_search_matches("inventory visibility", name, metadata)
    assert _module_search_matches("supply chain supplier", name, metadata)
    assert _module_search_matches("logistics risk", name, metadata)
    assert not _module_search_matches("unrelated chemistry lab", name, metadata)


def test_tool_only_module_launcher_search_routes_to_specialist_workbench():
    from shoir_application_shell import _resolve_empty_module_search_surface

    hits = [{"tool_id": "T025", "canonical_name": "Bottleneck and Constraint Analyzer"}]
    assert _resolve_empty_module_search_surface(
        choices=[],
        explicit_module_request=False,
        current_surface=None,
        query="Bottleneck and Constraint Analyzer",
        specialist_tool_hits=hits,
    ) == "workbench"
    assert _resolve_empty_module_search_surface(
        choices=[],
        explicit_module_request=False,
        current_surface=None,
        query="unknown phrase",
        specialist_tool_hits=[],
    ) == "search_empty"
    assert _resolve_empty_module_search_surface(
        choices=["Supplier Operations Workspace"],
        explicit_module_request=False,
        current_surface=None,
        query="Bottleneck",
        specialist_tool_hits=hits,
    ) is None
