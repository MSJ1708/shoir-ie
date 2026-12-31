"""Unified Shoir-IE application shell and cross-cutting engineering surfaces.

This layer consolidates the existing Industrial Home, 160 Operating System,
Excellence Hub, Global Product Dock and module navigation into one calm shell.
It deliberately reuses existing specialist modules instead of replacing them.
"""

from __future__ import annotations

from shoir_plain_errors import plain_reason
from shoir_table_view import show_first
import hashlib
import html
import json
import math
import sqlite3
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

import pandas as pd
import plotly.express as px
import streamlit as st
import shoir_notices
from shoir_page_access import page_links
from shoir_safe_export import release_file_name, safe_csv
from shoir_table_checks import table_quality
from shoir_unified_product import adopt_saved_provenance
from shoir_industrial_workbook import (built_in_rows, built_in_source, example_rows_note, remember_workbook_file,
                                       workbook_file_of)
from shoir_lineage import NOT_RECORDED, activate_dataset
from shoir_records import connect_records
from shoir_search import find_modules, method_note
from shoir_tier_capabilities import MODULE_REQUIREMENTS

SHELL_VERSION = "3.3"

NAV_GROUPS = {
    "HOME": "⌂ Home",
    "WORKBENCH": "▦ Workbench",
    "DATA": "◫ Data",
    "ANALYZE": "◈ Analyze",
    "SIMULATE": "◌ Simulate",
    "OPTIMIZE": "◇ Optimize",
    "OPERATIONS": "⚙ Operations",
    "DECISIONS": "✓ Decisions",
    "RESEARCH": "🧪 Research",
    "KNOWLEDGE": "📚 Knowledge",
    "ADMIN": "⚙ Admin",
}

# Catalog categories are translated into stable shell groups. This prevents newly added
# modules from falling into an unclassified bucket just because their display name uses
# new wording (e.g. urban mobility, industrial symbiosis, local capability or AKDT).
MODULE_CATEGORY_GROUPS = {
    "ai": "AI & Automation",
    "ai & automation": "AI & Automation",
    "ai & forecasting": "AI & Automation",
    "advanced computation infrastructure": "Research",
    "benchmarking": "Platform & Governance",
    "circular manufacturing": "Sustainability",
    "collaboration": "Platform & Governance",
    "connectivity": "Operations",
    "control": "Operations",
    "core optimization": "Optimization",
    "core platform": "Platform & Governance",
    "data platform": "Data",
    "decisions": "Platform & Governance",
    "digital twin": "Maintenance",
    "economics": "Economics",
    "experimentation": "Research",
    "facilities": "Facilities",
    "finance": "Economics",
    "global operations": "Supply Chain",
    "governance": "Platform & Governance",
    "human factors": "Workforce",
    "humanitarian logistics": "Supply Chain",
    "industrial digital twin": "Maintenance",
    "industrial model": "Data",
    "innovation & commercialization": "Platform & Governance",
    "inventory": "Supply Chain",
    "local manufacturing capability": "Production",
    "logistics": "Supply Chain",
    "maintenance": "Maintenance",
    "manufacturing": "Production",
    "network design": "Supply Chain",
    "operations": "Operations",
    "operations intelligence": "Operations",
    "optimization": "Optimization",
    "paper-to-simulation pipeline": "Research",
    "peer review & stress-testing": "Research",
    "platform": "Platform & Governance",
    "planning": "Production",
    "production": "Production",
    "project & traceability": "Platform & Governance",
    "quality": "Quality",
    "reporting": "Platform & Governance",
    "research & experimentation": "Research",
    "research ai": "Research",
    "research authoring": "Research",
    "risk": "Supply Chain",
    "risk & simulation": "Simulation",
    "scenario management": "Simulation",
    "security": "Platform & Governance",
    "simulation": "Simulation",
    "supply chain resilience": "Supply Chain",
    "sustainability": "Sustainability",
    "trust & security": "Platform & Governance",
    "urban systems": "Operations",
    "workforce": "Workforce",
}
MODULE_GROUP_OVERRIDES = {
    # Specific workspaces whose product purpose is more informative than the
    # original marketing category assigned to them.
    "AI Copilot": "AI & Automation",
    "Engineering Validation Center": "Data",
    "Excel Data Cleaning & Import": "Data",
    "Industrial Workbook": "Data",
    "MILP Solvers": "Optimization",
    "Research AI": "Research",
    "Venture Studio": "Platform & Governance",
}

MODULE_GROUP_RULES = (
    ("Data", ("excel", "data", "workbook", "dataset", "data model", "inventory playback", "validation center")),
    ("Production", ("production", "manufacturing", "shop floor", "line balancing", "planning", "scheduling", "capacity", "factory")),
    ("Quality", ("quality", "six sigma", "reliability", "spc", "defect", "fmea")),
    ("Supply Chain", ("supply", "supplier", "inventory", "warehouse", "logistics", "fleet", "routing", "meio", "local capability")),
    ("Maintenance", ("maintenance", "predictive", "digital twin", "asset health")),
    ("Facilities", ("facility", "layout", "slotting", "agv", "geospatial", "3d factory")),
    ("Workforce", ("workforce", "human factors", "ergonomics")),
    ("Economics", ("economics", "finance", "capital investment", "roi", "cost", "currency")),
    ("Sustainability", ("carbon", "sustainability", "green ie", "lca", "energy", "waste", "circular", "symbiosis", "net-zero")),
    ("Research", ("research", "experiment", "hypothesis", "regression", "paper", "latex", "literature", "falsification", "isomorphism", "zero-knowledge", "quantum-classical", "peer-review", "formal-proof", "theory-to-code", "adversarial", "shock injector", "surrogate swarm")),
    ("Simulation", ("simulation", "simulator", "monte carlo", "scenario", "sensitivity analysis", "robust optimization", "chaos injector")),
    ("Optimization", ("optimiz", "milp", "solver", "sensitivity analysis", "robust & resilient")),
    ("AI & Automation", ("copilot", "agentic", "automation", "ai", "webhook", "fastapi", "forecast")),
    ("Operations", ("control center", "control tower", "execution", "mes", "connectivity", "iot", "telemetry", "operating system", "shadowshift", "urban mobility", "infrastructure", "emergency response", "humanitarian")),
    ("Platform & Governance", ("admin", "security", "governance", "persistence", "rbac", "benchmark", "digital thread", "decision", "venture", "subscription", "cryptographic", "ledger", "report center", "localization")),
)

PROVENANCE_STATES = ("LIVE", "IMPORTED", "SIMULATED", "DEMO")

PASTED_SPEC_UPDATES = {
    "one_application_shell": "Unified application shell over existing engines",
    "module_launcher": "Searchable grouped module launcher with recents",
    "universal_workflow": "Data → Validate → Model → Run → Visualize → Compare → Explain → Decide → Export → Verify",
    "reduced_tabs": "Grouped platform surfaces and progressive disclosure",
    "digital_thread_everywhere": "Persistent lineage/trace context",
    "universal_inspector": "Cross-module provenance/assumption/run inspector",
    "provenance_state_contract": "LIVE / IMPORTED / SIMULATED / DEMO distinction",
    "run_center": "First-class durable run center",
    "decision_outcomes": "Decision → Implementation → Actual KPI → Variance → Learning loop",
    "copilot_navigation": "Global Copilot/search orchestration entry point",
    "evidence_drawer": "Explain-this-number provenance surface",
    "admin_separation": "Administration separated from engineering workspace",
    "performance_path": "Application-shell boundary for future service extraction",
    "dataset_catalog": "Central dataset catalog over existing dataset registries",
    "research_reproducibility": "Experiment reproduction metadata and evidence links",
    "trust_center": "Global trust/readiness view",
    "presentation_mode": "Clutter-free presentation surface",
    "restrained_visuals": "Calm control-room / engineering-IDE visual language",
    "domain_engines": "Specialist modules remain engines behind shared contracts",
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS shoir_shell_decision_outcomes (
    outcome_id TEXT PRIMARY KEY,
    decision_id TEXT NOT NULL,
    actual_metrics_json TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    owner TEXT,
    status TEXT NOT NULL,
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_shoir_shell_outcomes_decision
    ON shoir_shell_decision_outcomes(decision_id, observed_at DESC);
"""


def _db(path: str = "enterprise_full_workspace.db") -> sqlite3.Connection:
    return connect_records(path, timeout=30)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_shell_schema(db_path: str = "enterprise_full_workspace.db") -> None:
    try:
        with _db(db_path) as conn:
            for statement in SCHEMA_SQL.strip().split(";\n"):
                if statement.strip():
                    conn.execute(statement)
            conn.commit()
    except Exception:
        pass


def _safe_df(value: Any) -> pd.DataFrame:
    if isinstance(value, pd.DataFrame):
        return value
    if isinstance(value, Mapping):
        for candidate in ("data", "df", "table", "dataframe", "result"):
            nested = value.get(candidate)
            if isinstance(nested, pd.DataFrame):
                return nested
        try:
            return pd.DataFrame(value)
        except Exception:
            return pd.DataFrame()
    if isinstance(value, (list, tuple)):
        try:
            return pd.DataFrame(value)
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()


def _first_dataframe() -> tuple[pd.DataFrame, str]:
    preferred = (
        "universal_active_dataset",
        "excel_studio_visual_df",
        "industrial_workbook_current_df",
        "data_platform_latest_df",
        "unified_data",
        "os160_cleaned_df",
        "copilot_workbook",
    )
    for key in preferred:
        value = st.session_state.get(key)
        if isinstance(value, pd.DataFrame) and not value.empty:
            return value, key

    for key, value in sorted(st.session_state.items(), key=lambda item: str(item[0])):  # Streamlit's own order is random.
        if str(key).startswith(("_", "shoir_")):  # The page's own lists, such as the menu, are no data of the user.
            continue
        if isinstance(value, pd.DataFrame) and not value.empty:
            return value, str(key)
        if isinstance(value, Mapping):
            frame = _safe_df(value)
            if not frame.empty:
                return frame, str(key)
    return pd.DataFrame(), ""


# Said under the identity strip, so that a figure from a tool's starting rows is not read as the user's own.
EXAMPLE_VALUES_NOTE = (
    "No file is recorded as the shared dataset. The values a tool starts with are examples built into it, "
    "and so are the results calculated from them until you enter or import your own."
)


_TABLE_NAMES = {
    "universal_active_dataset": "Shared table", "excel_studio_visual_df": "Excel Data Cleaning table",
    "industrial_workbook_current_df": "Industrial Workbook sheet", "data_platform_latest_df": "Industrial Data Platform table",
    "unified_data": "Shared workbook data", "os160_cleaned_df": "Cleaned table", "copilot_workbook": "Copilot workbook",
}


def dataset_label(source_key: str = "") -> str:
    """Where the shared table came from, as recorded, or a plain name for a table that nobody imported."""
    recorded = st.session_state.get("shoir_data_source")
    if recorded:
        return str(recorded)
    if source_key:
        return f"{_TABLE_NAMES.get(source_key, 'A table of this module')} (source not recorded)"
    return "No active dataset"


def infer_provenance(default: str = "DEMO") -> str:
    explicit = str(st.session_state.get("shoir_data_status", "")).upper().strip()
    if explicit in PROVENANCE_STATES:
        return explicit

    key = str(st.session_state.get("shoir_data_source_key", "")).lower()
    if key in {"live", "iot", "telemetry", "connector"}:
        return "LIVE"
    if key in {"imported", "upload", "workbook"}:
        return "IMPORTED"
    if key in {"simulated", "scenario", "simulation"}:
        return "SIMULATED"

    _, discovered_key = _first_dataframe()
    if discovered_key == "unified_scenarios":  # The study's own table of typed figures: a name, not a simulation.
        discovered_key = ""
    joined = f"{key} {discovered_key}".lower()
    if any(token in joined for token in ("scenario", "simulation", "forecast", "monte", "experiment")):
        return "SIMULATED"
    return default


def set_provenance(status: str, source: str = "", version: str = "") -> None:
    state = str(status).upper()
    if state not in PROVENANCE_STATES:
        raise ValueError(f"Unsupported provenance status: {status}")
    st.session_state["shoir_data_status"] = state
    if source:
        st.session_state["shoir_data_source"] = source
    if version:
        st.session_state["shoir_data_version"] = version


def data_readiness(df: pd.DataFrame) -> dict[str, Any]:
    if df is None or df.empty:
        return {
            "score": 0.0, "rows": 0, "columns": 0,
            "missing_pct": 100.0, "duplicate_pct": 0.0,
            "warnings": ["No active engineering dataset is available."],
        }
    quality = table_quality(df)
    missing_pct, duplicate_pct = quality["missing_pct"], quality["duplicate_pct"]
    warnings: list[str] = []
    if missing_pct > 10:
        warnings.append(f"Missingness is {missing_pct:.1f}%.")
    if duplicate_pct > 5:
        warnings.append(f"Duplicate rows are {duplicate_pct:.1f}%.")
    return {
        "score": quality["score"], "rows": quality["rows"], "columns": quality["columns"],
        "missing_pct": missing_pct, "duplicate_pct": duplicate_pct,
        "warnings": warnings,
    }


def module_group(
    module: str,
    module_metadata: Mapping[str, Any] | None = None,
) -> str:
    """Return the canonical shell group, using catalog metadata before name heuristics."""
    name = str(module or "").strip()
    if name in MODULE_GROUP_OVERRIDES:
        return MODULE_GROUP_OVERRIDES[name]

    metadata = (module_metadata or {}).get(name, {})
    if isinstance(metadata, Mapping):
        category = str(metadata.get("category") or "").strip().casefold()
    else:
        category = str(metadata or "").strip().casefold()
    if category in MODULE_CATEGORY_GROUPS:
        return MODULE_CATEGORY_GROUPS[category]

    value = name.casefold()
    for group, needles in MODULE_GROUP_RULES:
        if any(needle in value for needle in needles):
            return group
    return "Industrial Engineering"


def build_module_index(
    allowed_modules: Sequence[str],
    module_metadata: Mapping[str, Any] | None = None,
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Module": str(module),
                "Group": module_group(str(module), module_metadata),
                "Purpose": "Specialist engineering engine",
                "Status": "Available",
            }
            for module in allowed_modules
        ]
    )


def _recent_modules(allowed_modules: Sequence[str]) -> list[str]:
    recent = [str(x) for x in st.session_state.get("shoir_recent_modules", [])]
    allowed = {str(x) for x in allowed_modules}
    return [x for x in recent if x in allowed][:6]


def remember_module(module: str) -> None:
    module = str(module)
    recent = [module] + [str(x) for x in st.session_state.get("shoir_recent_modules", []) if str(x) != module]
    st.session_state["shoir_recent_modules"] = recent[:8]


def _open_recent(
    recent_key: str, section: str, allowed_modules: Sequence[str], module_metadata: Mapping[str, Any]
) -> None:
    """``on_change`` of the recent list: open the module that was picked, in this section if the section lists it.

    Never in the Workbench section: its next run shows the tool directory in place of the module.
    """
    name = str(st.session_state.get(recent_key) or "")
    st.session_state[recent_key] = "—"  # So that the same module can be picked again.
    if name not in allowed_modules:
        return
    st.session_state["_shoir_requested_module"] = name
    st.session_state["selected_module"] = name
    st.session_state["_shoir_clear_module_search_before_render"] = True
    if section == "WORKBENCH" or name not in _module_choices(allowed_modules, section, "", module_metadata):
        target = _module_target_section(name, module_metadata)
        st.session_state["shoir_shell_section"] = "HOME" if target == "WORKBENCH" else target


def _preferred_module(choices: Sequence[str], current_module: str | None = None, recent_choice: str | None = None) -> str | None:
    """Choose only from the currently filtered choices; never invent a fallback."""
    if current_module and current_module in choices:
        return str(current_module)
    if recent_choice and recent_choice in choices:
        return str(recent_choice)
    return str(choices[0]) if choices else None


def _module_target_section(module: str, module_metadata: Mapping[str, Any] | None = None) -> str:
    """Route a global-search result to a section that actually contains it."""
    group = module_group(module, module_metadata)
    if group == "Data":
        return "DATA"
    if group == "Research":
        return "RESEARCH"
    if group == "Simulation":
        return "SIMULATE"
    if group == "Optimization":
        return "OPTIMIZE"
    if group in {"Economics", "Sustainability"}:
        return "ANALYZE"
    if group == "Platform & Governance":
        return "DECISIONS"
    if group == "AI & Automation":
        return "KNOWLEDGE"
    if group in {"Operations", "Maintenance", "Facilities", "Production", "Supply Chain", "Workforce", "Quality"}:
        return "OPERATIONS"
    return "WORKBENCH"

def _global_module_button_key(module_name: str) -> str:
    """Return a stable, module-specific key for a global-search result button."""
    digest = hashlib.sha256(str(module_name).strip().encode("utf-8")).hexdigest()[:16]
    return f"shoir_global_module_{digest}"


def _global_tool_button_key(tool_id: str) -> str:
    """Return a stable, tool-specific key for a global engineering-tool result."""
    digest = hashlib.sha256(str(tool_id).strip().upper().encode("utf-8")).hexdigest()[:16]
    return f"shoir_global_tool_{digest}"


def _open_workbench_tool(tool: Mapping[str, Any], tier: str) -> bool:
    """Open a tool on the screen that runs it, a module or the Workbench, after checking the plan."""
    from shoir_tool_registry import tier_opens_tool, tool_app_module, tool_required_plan

    tool_id = str(tool.get("tool_id") or "").strip().upper()
    name = str(tool.get("canonical_name") or "").strip()
    if not tool_id or not name:
        st.error("This engineering-tool result is missing its registry identity.")
        return False
    if not tier_opens_tool(tier, tool_id):
        st.warning(
            f"{name} requires the {tool_required_plan(tool_id)} package. "
            "The tool is visible for discovery but cannot be launched on this account."
        )
        return False
    module = tool_app_module(tool_id)
    if module:
        open_module(module, st.session_state.get("shoir_shell_module_metadata"))
        return True

    # Set every widget value before changing pages. The Workbench reads this
    # exact friendly-name selection and opens the directory automatically.
    st.session_state["shoir_100_tool_query"] = name
    st.session_state["shoir_100_tool_workbench"] = "All workbenches"
    st.session_state["shoir_100_tool_status"] = "All statuses"
    st.session_state["shoir_100_tool_inspector"] = f"{tool_id} · {name}"
    st.session_state["shoir_expand_target_directory"] = True
    st.switch_page("pages/Industrial_Engineering_Workbench.py")
    return True


def open_module(name: str, module_metadata: Mapping[str, Any] | None = None) -> None:
    """Open a module of the application in the section that lists it, then run the page again."""
    st.session_state["_shoir_requested_module"] = name
    # Keep both the transient route request and the durable shell selection
    # aligned so a stale widget cannot restore an old module.
    st.session_state["selected_module"] = name
    st.session_state["shoir_shell_section"] = _module_target_section(name, module_metadata)
    # Clear keyed widget state on the following run, before it is
    # instantiated; changing it after rendering causes Streamlit errors.
    st.session_state["_shoir_clear_global_search_before_render"] = True
    st.session_state["_shoir_clear_module_search_before_render"] = True
    st.rerun()


def _render_tool_results(tools: Sequence[Mapping[str, Any]], tier: str, key_of: Callable[[str], str]) -> None:
    """List tools: a button if the plan includes the tool, or else the plan it needs."""
    from shoir_tool_registry import tier_opens_tool, tool_required_plan

    for tool in tools:
        tool_id = str(tool.get("tool_id") or "")
        name = str(tool.get("canonical_name") or tool_id)
        if tool.get("implementation_status") == "FOUNDATION_ONLY":
            st.caption(f"{name} · Not built yet")
        elif not tier_opens_tool(tier, tool_id):
            st.caption(f"🔒 {name} · Requires {tool_required_plan(tool_id)}")
        elif st.button(f"Open · {name}", key=key_of(tool_id), width="stretch"):
            _open_workbench_tool(tool, tier)


def _render_locked_modules(
    query: str, allowed_modules: Sequence[str], module_metadata: Mapping[str, Any] | None = None, limit: int = 3
) -> int:
    """List the best matching modules that need another plan, and return how many are shown."""
    allowed = {str(name) for name in allowed_modules}
    locked = [name for name in find_modules(query, MODULE_REQUIREMENTS, module_metadata) if name not in allowed][:limit]
    for name in locked:
        st.caption(f"🔒 {name} · Requires {MODULE_REQUIREMENTS[name]}")
    return len(locked)


def _ensure_requested_module_choice(
    choices: Sequence[str],
    requested_module: str,
    allowed_modules: Sequence[str],
) -> list[str]:
    """Keep an authorized explicit deep-link selectable despite section-filter drift."""
    result = [str(choice) for choice in choices]
    requested = str(requested_module or "").strip()
    if requested and requested in {str(item).strip() for item in allowed_modules} and requested not in result:
        result.insert(0, requested)
    return result

def _resolve_requested_module_selection(
    selected_label: str | None,
    requested_module: str,
    allowed_modules: Sequence[str],
) -> str | None:
    """Treat an authorized global-search request as authoritative over stale widget state."""
    requested = str(requested_module or "").strip()
    allowed = {str(item).strip() for item in allowed_modules}
    if requested and requested in allowed:
        return requested
    return str(selected_label) if selected_label is not None else None


# Account pages that app.py shows itself, and their value of "selected_nav".
ACCOUNT_PAGES = {"edit_account": "Edit Account", "referral": "Become an affiliate", "feedback": "Feedback"}

# These are not pages to work in: two only say that a list is empty, and the others leave the page at once.
_PASSING_SURFACES = {"navigation_empty", "search_empty", "workbench", "logout"}


def close_shell_page() -> None:
    """Leave the open page, so that the next run shows the selected module."""
    st.session_state.pop("shoir_shell_surface", None)
    st.session_state.pop("shoir_shell_open_page", None)


def _keep_page_open(surface: str | None, place: list[str], explicit_module_request: bool) -> str | None:
    """Keep a page open while someone works in it, until they go somewhere else in the menus.

    Every click runs the application again. Without this, the first click inside a page, such as "Save" on the account
    page, closed the page before the click was handled.
    """
    if explicit_module_request or surface in _PASSING_SURFACES:
        st.session_state.pop("shoir_shell_open_page", None)
    elif surface:
        st.session_state["shoir_shell_open_page"] = {"surface": surface, "place": place}
    else:
        page = st.session_state.get("shoir_shell_open_page")
        if page and page["place"] == place:
            return page["surface"]
        st.session_state.pop("shoir_shell_open_page", None)
    return surface


def _resolve_empty_module_search_surface(
    choices: Sequence[str],
    explicit_module_request: bool,
    current_surface: str | None,
    query: str,
    specialist_tool_hits: Sequence[Mapping[str, Any]],
) -> str | None:
    """Route tool-only searches to Workbench instead of a false empty-module screen."""
    if choices or explicit_module_request or current_surface is not None:
        return current_surface
    if str(query or "").strip() and specialist_tool_hits:
        return "workbench"
    return "search_empty" if str(query or "").strip() else "navigation_empty"


def render_global_search(
    allowed_modules: Sequence[str],
    module_metadata: Mapping[str, Any] | None = None,
    tier: str = "Starter",
) -> None:
    """Search modules and durable engineering objects from the same shell."""
    # Apply pending widget resets before constructing their Streamlit widgets.
    if st.session_state.pop("_shoir_clear_global_search_before_render", False):
        st.session_state["shoir_shell_global_search"] = ""
    query = st.text_input(
        "⌘ Search Shoir-IE",
        placeholder="Search modules, engineering tools, datasets, runs, decisions…",
        key="shoir_shell_global_search",
    )
    if not query.strip():
        return
    term = query.strip().lower()
    module_hits = find_modules(query, allowed_modules, module_metadata)
    tool_search_error = None
    try:
        from shoir_tool_registry import find_tool
        tool_hits = list(find_tool(query))
    except Exception as exc:
        tool_hits = []
        tool_search_error = type(exc).__name__
    dataset_hits = _query_df(
        """SELECT dataset_id,name,source,owner,updated_at
           FROM os160_datasets ORDER BY updated_at DESC LIMIT 500"""
    )
    run_hits = _query_df(
        """SELECT run_id,module,job_type,status,created_at
           FROM os160_runs ORDER BY created_at DESC LIMIT 500"""
    )
    decision_hits = _query_df(
        """SELECT decision_id,title,module,status,updated_at
           FROM os160_decisions ORDER BY updated_at DESC LIMIT 500"""
    )
    if not dataset_hits.empty:
        dataset_hits = dataset_hits[dataset_hits.astype(str).apply(
            lambda col: col.str.lower().str.contains(term, regex=False)
        ).any(axis=1)]
    if not run_hits.empty:
        run_hits = run_hits[run_hits.astype(str).apply(
            lambda col: col.str.lower().str.contains(term, regex=False)
        ).any(axis=1)]
    if not decision_hits.empty:
        decision_hits = decision_hits[decision_hits.astype(str).apply(
            lambda col: col.str.lower().str.contains(term, regex=False)
        ).any(axis=1)]

    with st.expander("⌘ Search results", expanded=True):
        note = method_note(query)
        if note:
            st.info(note)
        if module_hits:
            st.markdown("**Modules**")
            for name in module_hits[:12]:
                if st.button(f"Open · {name}", key=_global_module_button_key(name), width="stretch"):
                    open_module(name, module_metadata)
        locked_modules = _render_locked_modules(query, allowed_modules, module_metadata)
        if tool_search_error:
            st.error("Engineering-tool search is unavailable because the tool registry failed to load.")
            st.caption(f"Search diagnostic: {tool_search_error}")
        elif tool_hits:
            st.markdown(f"**Engineering tools — {len(tool_hits)} matches**")
            _render_tool_results(tool_hits[:12], tier, _global_tool_button_key)
        if not dataset_hits.empty:
            st.markdown("**Datasets**")
            show_first(dataset_hits, 20, width="stretch", hide_index=True)
        if not run_hits.empty:
            st.markdown("**Runs**")
            show_first(run_hits, 20, width="stretch", hide_index=True)
        if not decision_hits.empty:
            st.markdown("**Decisions**")
            show_first(decision_hits, 20, width="stretch", hide_index=True)
        if not module_hits and not locked_modules and not tool_hits and not tool_search_error and dataset_hits.empty and run_hits.empty and decision_hits.empty:
            st.info("No matching modules, specialist tools, datasets, runs or decisions were found.")


def _module_choices(
    allowed_modules: Sequence[str],
    section: str,
    search: str,
    module_metadata: Mapping[str, Any] | None = None,
) -> list[str]:
    modules = [str(x) for x in allowed_modules]
    if str(search or "").strip():
        # A search looks across every module of the plan, best match first, whatever section is open.
        return find_modules(search, modules, module_metadata)

    def in_section(name: str) -> bool:
        group = module_group(name, module_metadata)
        low = name.lower()
        if section in {"HOME", "WORKBENCH"}:
            return True
        if section == "DATA":
            return group == "Data"
        if section == "ANALYZE":
            return group in {
                "Production", "Quality", "Supply Chain", "Economics",
                "Sustainability", "Data", "Workforce", "Facilities",
                "Optimization", "Operations", "Maintenance", "Simulation",
            }
        if section == "SIMULATE":
            return group == "Simulation" or any(
                k in low for k in ("simulation", "digital twin", "monte carlo", "scenario", "agv", "forecast", "simulator", "shock injector")
            )
        if section == "OPTIMIZE":
            return group in {"Optimization", "Supply Chain", "Production", "Facilities", "Economics", "Workforce"} or any(
                k in low for k in ("optimiz", "milp", "routing", "planning", "scheduling", "inventory", "meio", "fleet", "robust", "sensitivity")
            )
        if section == "OPERATIONS":
            return group in {"Operations", "Maintenance", "Facilities", "Production", "Supply Chain", "Workforce", "Quality"}
        if section == "DECISIONS":
            return group in {"Platform & Governance", "Economics", "Sustainability", "Optimization"} or any(
                k in low for k in ("decision", "economics", "scenario", "benchmark", "roi", "venture", "report")
            )
        if section == "RESEARCH":
            return group == "Research" or "research" in low
        if section == "KNOWLEDGE":
            return group in {"Research", "AI & Automation", "Platform & Governance"} or any(
                k in low for k in ("copilot", "knowledge", "benchmark", "standards", "literature")
            )
        if section == "ADMIN":
            return any(k in low for k in ("admin", "security", "governance", "subscription", "persistence", "connectivity", "rbac", "audit"))
        return True

    # Never silently show every module under an unrelated section.
    return [x for x in modules if in_section(x)]


def _badge(label: str, tone: str = "neutral") -> str:
    tones = {
        "good": ("#ecfdf5", "#047857", "#a7f3d0"),
        "info": ("#eff6ff", "#1d4ed8", "#bfdbfe"),
        "warn": ("#fffbeb", "#b45309", "#fde68a"),
        "bad": ("#fef2f2", "#b91c1c", "#fecaca"),
        "neutral": ("#f8fafc", "#475569", "#cbd5e1"),
    }
    bg, fg, border = tones.get(tone, tones["neutral"])
    return (
        f"<span style='display:inline-block;padding:5px 9px;border-radius:999px;"
        f"background:{bg};color:{fg};border:1px solid {border};font-size:11px;"
        f"font-weight:800;letter-spacing:.04em'>{label}</span>"
    )


def provenance_badge(status: str) -> str:
    state = str(status).upper()
    tone = {"LIVE": "good", "IMPORTED": "info", "SIMULATED": "warn", "DEMO": "neutral"}.get(state, "neutral")
    return _badge(state, tone)


def render_shell_css() -> None:
    st.markdown(
        """
<style>
.shoir-shell-top {display:grid;grid-template-columns:minmax(270px,1.7fr) repeat(5,minmax(95px,.55fr));gap:8px;margin:0 0 14px;padding:8px;border:1px solid #dbe4ef;border-radius:17px;background:rgba(255,255,255,.82);backdrop-filter:blur(12px);box-shadow:0 8px 25px rgba(15,23,42,.045);}
.shoir-shell-cell {min-width:0;min-height:52px;padding:8px 10px;border-radius:11px;background:#f8fafc;}
.shoir-shell-label {font-size:9px;font-weight:900;letter-spacing:.09em;text-transform:uppercase;color:#475569;}
.shoir-shell-value {margin-top:3px;font-size:12px;font-weight:850;color:#0f172a;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.shoir-shell-workflow {display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:4px 0 16px;}
.shoir-shell-step {padding:6px 9px;border-radius:999px;border:1px solid #dbe4ef;background:#fff;color:#64748b;font-size:10px;font-weight:850;}
.shoir-shell-step.active {color:#0f766e;border-color:#99f6e4;background:#f0fdfa;}
.shoir-shell-step.done {color:#1d4ed8;border-color:#bfdbfe;background:#eff6ff;}
.shoir-shell-divider {color:#cbd5e1;font-weight:900;}
.shoir-shell-section {margin-top:8px;margin-bottom:7px;color:#0f172a;font-size:18px;font-weight:900;letter-spacing:-.02em;}
.shoir-shell-card {border:1px solid #dbe4ef;border-radius:16px;padding:13px 15px;background:#fff;box-shadow:0 7px 24px rgba(15,23,42,.04);}
.shoir-shell-muted {color:#475569;font-size:12px;line-height:1.5;}
.shoir-presentation [data-testid="stSidebar"] {display:none !important;}
.shoir-home-hero {padding:28px 30px;border-radius:22px;background:linear-gradient(135deg,#071524,#173b77 55%,#0f766e);color:#fff;box-shadow:0 18px 48px rgba(15,23,42,.14);margin:0 0 16px;}
.shoir-home-eyebrow {font-size:11px;font-weight:900;letter-spacing:.14em;color:#7dd3fc;text-transform:uppercase;}
.shoir-home-title {font-size:34px;font-weight:950;letter-spacing:-.035em;line-height:1.05;margin-top:6px;}
.shoir-home-copy {font-size:14px;color:#dbeafe;line-height:1.55;margin-top:8px;max-width:900px;}
.shoir-home-step {height:100%;padding:17px;border:1px solid #dbe4ef;border-radius:16px;background:#fff;box-shadow:0 8px 24px rgba(15,23,42,.035);}
.shoir-home-step-num {display:inline-flex;width:28px;height:28px;align-items:center;justify-content:center;border-radius:999px;background:#eff6ff;color:#1d4ed8;font-weight:900;font-size:12px;}
.shoir-home-step-title {margin-top:8px;font-size:15px;font-weight:900;color:#0f172a;}
.shoir-home-step-copy {margin-top:4px;font-size:12px;color:#64748b;line-height:1.45;}
.shoir-home-section {margin-top:18px;margin-bottom:9px;font-size:20px;font-weight:900;color:#0f172a;letter-spacing:-.02em;}
.shoir-presentation .block-container {max-width:1450px !important;padding-top:1.2rem !important;}
@media(max-width:1050px){.shoir-shell-top{grid-template-columns:minmax(0,1.7fr) repeat(3,minmax(0,1fr));}}
@media(max-width:700px){.shoir-shell-top{grid-template-columns:repeat(2,minmax(0,1fr));}.shoir-shell-value{white-space:normal;overflow-wrap:anywhere;}}
</style>
""",
        unsafe_allow_html=True,
    )


def render_application_header(username: str, tier: str, module: str) -> None:
    # This identity label must render before optional readiness/provenance work.
    # The release browser uses it to confirm the actual active route, and a
    # diagnostic calculation must never prevent that label or module UI from rendering.
    module_safe = html.escape(str(module))
    st.markdown(
        f'<div class="shoir-shell-muted" data-testid="shoir-active-module">Active module: {module_safe}</div>',
        unsafe_allow_html=True,
    )

    try:
        df, source_key = _first_dataframe()
        ready = data_readiness(df)
        provenance = infer_provenance()
    except Exception:
        # Keep navigation/modules usable when the optional workspace summary
        # encounters a legacy or partially restored dataset in session state.
        source_key = ""
        ready = {"score": 0.0}
        provenance = "DEMO"
        st.caption("Workspace readiness details are temporarily unavailable; the active module remains available.")

    project = (
        st.session_state.get("shoir_project_name")
        or st.session_state.get("active_workspace_name")
        or st.session_state.get("workspace")
        or "No active project"
    )
    dataset = dataset_label(source_key)
    run_id = (
        st.session_state.get("shoir_latest_run_id")
        or st.session_state.get("last_run_id")
        or "No active run"
    )
    project_safe = html.escape(str(project))
    dataset_safe = html.escape(str(dataset))
    username_safe = html.escape(str(username))
    run_safe = html.escape(str(run_id))
    tier_safe = html.escape(str(tier))
    st.markdown(
        f"""
<div class="shoir-shell-top">
  <div class="shoir-shell-cell"><div class="shoir-shell-label">Shoir-IE Workspace</div><div class="shoir-shell-value">{project_safe} · {username_safe}</div></div>
  <div class="shoir-shell-cell"><div class="shoir-shell-label">Dataset</div><div class="shoir-shell-value">{dataset_safe}</div></div>
  <div class="shoir-shell-cell"><div class="shoir-shell-label">Readiness</div><div class="shoir-shell-value">{ready['score']:.0f}%</div></div>
  <div class="shoir-shell-cell"><div class="shoir-shell-label">State</div><div class="shoir-shell-value">{provenance}</div></div>
  <div class="shoir-shell-cell"><div class="shoir-shell-label">Run</div><div class="shoir-shell-value">{run_safe}</div></div>
  <div class="shoir-shell-cell"><div class="shoir-shell-label">Tier</div><div class="shoir-shell-value">{tier_safe}</div></div>
</div>
""",
        unsafe_allow_html=True,
    )
    if provenance == "DEMO" and not st.session_state.get("shoir_data_source"):
        st.caption(EXAMPLE_VALUES_NOTE)


def render_module_workflow(module: str, provenance: str | None = None) -> None:
    state = provenance or infer_provenance()
    steps = ["DATA", "VALIDATE", "MODEL", "RUN", "VISUALIZE", "COMPARE", "EXPLAIN", "DECIDE", "EXPORT", "VERIFY"]
    active_index = 3 if st.session_state.get("last_run_id") or st.session_state.get("shoir_latest_run_id") else 1
    if st.session_state.get("unified_readiness_score", 0):
        active_index = max(active_index, 2)
    chips = []
    for idx, step in enumerate(steps):
        tone = "active" if idx == active_index else ("done" if idx < active_index else "")
        chips.append(f"<span class='shoir-shell-step {tone}'>{idx+1:02d} {step}</span>")
        if idx < len(steps) - 1:
            chips.append("<span class='shoir-shell-divider'>›</span>")
    st.markdown(
        f"""
<div class="shoir-shell-section">{module}</div>
<div class="shoir-shell-muted">Shared engineering workflow · {provenance_badge(state)}</div>
<div class="shoir-shell-workflow">{''.join(chips)}</div>
""",
        unsafe_allow_html=True,
    )


def _trust_metrics(username: str, tier: str) -> dict[str, Any]:
    df, _ = _first_dataframe()
    ready = data_readiness(df)
    durable = bool(st.session_state.get("remote_session_token") and st.session_state.get("authenticated"))
    result = {
        "data_readiness": ready["score"],
        "provenance": infer_provenance(),
        "durable_session": durable,
        "assumptions": len(st.session_state.get("shoir_assumptions", [])) if isinstance(st.session_state.get("shoir_assumptions", []), list) else 0,
        "tier": tier,
        "user": username,
        "warnings": ready["warnings"],
    }
    try:
        from shoir_160 import health_snapshot, feature_matrix_stats
        h = health_snapshot()
        s = feature_matrix_stats()
        result["platform_health"] = float(h.get("score", 0.0))
        result["implemented_capabilities"] = int(s.get("implemented", 0))
        result["capabilities"] = int(s.get("total", 160))
    except Exception:
        result["platform_health"] = 0.0
        result["implemented_capabilities"] = 0
        result["capabilities"] = 160
    return result


def render_inspector(module: str, username: str, tier: str) -> None:
    metrics = _trust_metrics(username, tier)
    df, source_key = _first_dataframe()

    def body() -> None:
        st.markdown("### Inspector")
        st.markdown(f"**Module:** {module}")
        st.markdown(f"**Data state:** {provenance_badge(metrics['provenance'])}", unsafe_allow_html=True)
        st.markdown(f"**Dataset source:** `{dataset_label(source_key)}`")
        st.markdown(f"**Readiness:** `{metrics['data_readiness']:.1f}%`")
        st.markdown(f"**Rows × columns:** `{len(df):,} × {len(df.columns):,}`")
        st.markdown(f"**Assumptions:** `{metrics['assumptions']}`")
        st.markdown(f"**Set-up checks passed:** `{metrics['platform_health']:.0f}%` (tables exist and four built-in functions work; engineering results are not tested)")
        st.markdown(f"**Run ID:** `{st.session_state.get('shoir_latest_run_id') or st.session_state.get('last_run_id') or 'not assigned'}`")
        st.markdown(f"**Version:** `{st.session_state.get('shoir_data_version', 'session/latest')}`")
        if metrics["warnings"]:
            st.markdown("**Warnings**")
            for warning in metrics["warnings"]:
                st.warning(warning)

            snapshot = pd.DataFrame([
                {"Signal":"Data readiness","Value":f"{metrics['data_readiness']:.1f}%","Evidence":"Share of filled cells x share of rows that do not repeat. It does not check the values."},
                {"Signal":"Provenance","Value":metrics["provenance"],"Evidence":"Explicit workspace data-state contract"},
                {"Signal":"Set-up checks passed","Value":f"{metrics['platform_health']:.1f}%","Evidence":"Tables exist and four built-in functions return the expected value"},
                {"Signal":"Capabilities marked Implemented","Value":f"{metrics['implemented_capabilities']}/{metrics['capabilities']}","Evidence":"Product team's own description, not a test result"},
                {"Signal":"Assumptions","Value":str(metrics['assumptions']),"Evidence":"Workspace assumption records"},
            ])
            st.download_button(
                "📥 Export evidence snapshot",
                data=safe_csv(snapshot, index=False).encode("utf-8"),
                file_name=release_file_name("shoir_ie_knowledge_trust_snapshot.csv"),
                mime="text/csv",
                width="stretch",
                key="kt_export_snapshot",
            )
        with st.expander("Provenance details", expanded=False):
            st.json({
                "state": metrics["provenance"],
                "source": dataset_label(source_key),
                "version": st.session_state.get("shoir_data_version"),
                "hash": st.session_state.get("shoir_data_hash"),
            })

    popover = getattr(st, "popover", None)
    if callable(popover):
        with popover("🔎 Inspector"):
            body()
    else:
        with st.expander("🔎 Inspector", expanded=False):
            body()



def _activate_shared_dataset(df: pd.DataFrame, *, filename: str, sheet: str, signature: str = "") -> None:
    """Publish one imported/cleaned table as the shared Shoir-IE active dataset."""
    activate_dataset(st.session_state, df, source=filename, sheet=sheet, file_hash=signature)


def _use_hub_sheet() -> None:
    """Make the sheet chosen on the data hub the shared dataset. The built-in rows of the workbook are recorded as sample data."""
    state = st.session_state
    sheets = state.get("industrial_workbook") or {}
    choice = str(state.get("shoir_data_hub_sheet") or "")
    table = next((frame for name, frame in sheets.items() if str(name) == choice), None)
    if table is None:
        return
    name, file_hash = workbook_file_of(state, choice, table)
    built_in = built_in_source(table)
    if not built_in and not file_hash and built_in_rows(table):  # A sheet as the user's own file gave it stays theirs.
        built_in = "Industrial Workbook sheet with example rows"
    if built_in:
        activate_dataset(state, table, source=built_in, sheet=choice, status="DEMO", source_key="sample")
        return
    _activate_shared_dataset(table, filename=name, sheet=choice, signature=file_hash)


def _process_home_upload(uploaded: Any) -> tuple[dict[str, pd.DataFrame], str]:
    """Use the safe/lazy ingestion path for the shared Data Hub.

    Home only needs clean DataFrames. It should not build the full XLSX + ZIP
    evidence package during the upload event because doing so can exhaust
    memory on large workbooks and take down the Streamlit process.
    """
    from shoir_excel_runtime import process_upload_for_data_hub

    raw = uploaded.getvalue()
    sheets, signature = process_upload_for_data_hub(raw, str(uploaded.name))
    cleaned = {
        str(name): frame.copy(deep=True)
        for name, frame in sheets.items()
        if isinstance(frame, pd.DataFrame) and not frame.empty
    }
    if not cleaned:
        raise ValueError("The uploaded file contained no usable data tables after inspection.")
    return cleaned, str(signature or "")


def render_data_hub(username: str, tier: str) -> None:
    """Central data handoff used by Home and Data; downstream modules share the active table."""
    st.markdown("### Load your industrial data")
    st.caption(
        "Upload once. Shoir-IE cleans the file, keeps the multi-sheet workbook available, "
        "and publishes the active sheet to analysis, simulation, optimization and decision tools."
    )
    upload = st.file_uploader(
        "📤 Upload Excel / CSV / TSV / TXT",
        type=["xlsx", "xlsm", "xls", "csv", "tsv", "txt"],
        key="shoir_data_hub_upload",
        help="The uploaded file is processed through the existing Excel Intelligence cleaning and governance pipeline.",
    )
    if upload is not None:
        import hashlib
        signature = hashlib.sha256(upload.getvalue()).hexdigest()
        if signature != st.session_state.get("_shoir_data_hub_signature"):
            try:
                with st.spinner("Inspecting, cleaning and connecting your data…"):
                    sheets, processed_signature = _process_home_upload(upload)
            except Exception as exc:
                # A bad/unsupported/large workbook must never terminate the
                # entire Streamlit process. Keep the workspace usable.
                st.error(
                    f"The file was not imported. {exc}"
                )
                st.caption(
                    "Your workspace is still running. Try saving a legacy workbook as "
                    ".xlsx or upload a smaller logical workbook when the source is very large."
                )
                return

            st.session_state["industrial_workbook"] = sheets
            st.session_state["industrial_workbook_formulas"] = {name: {} for name in sheets}
            st.session_state["industrial_workbook_variables"] = {}
            st.session_state["industrial_workbook_id"] = None
            st.session_state["_shoir_data_hub_signature"] = signature
            remember_workbook_file(st.session_state, str(upload.name), processed_signature or signature, sheets)
            first_sheet = next(iter(sheets))
            _activate_shared_dataset(
                sheets[first_sheet],
                filename=str(upload.name),
                sheet=first_sheet,
                signature=processed_signature or signature,
            )
            st.session_state["industrial_workbook_current_df"] = sheets[first_sheet].copy(deep=True)
            st.session_state["industrial_workbook_last_upload_signature"] = signature
            st.session_state.pop("_shoir_data_hub_error_signature", None)
            shoir_notices.success(
                f"Connected {len(sheets):,} cleaned sheet(s) from **{upload.name}**. "
                "The active dataset is now available to downstream engineering tools."
            )
            st.rerun()

    sheets = st.session_state.get("industrial_workbook", {})
    if isinstance(sheets, Mapping) and sheets:
        names = [str(name) for name in sheets]
        active = str(st.session_state.get("shoir_active_workbook_sheet") or names[0])
        if active not in names:
            active = names[0]
        choice = st.selectbox(
            "Active sheet",
            names,
            index=names.index(active),
            key="shoir_data_hub_sheet",
            on_change=_use_hub_sheet,
        )
        if (note := example_rows_note(sheets[choice])) and not workbook_file_of(st.session_state, choice, sheets[choice])[1]:
            st.caption(f"{note} The tools treat this sheet as sample data. Delete those rows to use it as your own.")
        # Drawing this page never replaces the shared dataset: the user may have loaded another one since.
        shared = st.session_state.get("universal_active_dataset")
        if not (isinstance(shared, pd.DataFrame) and shared.equals(sheets[choice])):
            st.caption("The tools do not use this sheet at the moment.")
            st.button("Use this sheet in the tools", key="shoir_data_hub_use_sheet", on_click=_use_hub_sheet)
        active_df = st.session_state.get("universal_active_dataset", pd.DataFrame())
        if isinstance(active_df, pd.DataFrame) and not active_df.empty:
            ready = data_readiness(active_df)
            a,b,c,d = st.columns(4)
            a.metric("Rows", f"{len(active_df):,}")
            b.metric("Columns", f"{len(active_df.columns):,}")
            c.metric("Readiness", f"{ready['score']:.0f}%")
            d.metric("State", infer_provenance())
            show_first(active_df, 12, width="stretch", hide_index=True)
            if ready["warnings"]:
                st.caption(" · ".join(ready["warnings"][:2]))
    else:
        st.info("No shared dataset yet. Upload an industrial workbook above or open Industrial Workbook to start from a built-in engineering template.")


def render_industrial_home(username: str, tier: str, allowed_modules: Sequence[str] = ()) -> None:
    """Calm first-run landing page with an explicit engineering workflow guide."""
    username_safe = html.escape(str(username or "Engineer"))
    st.markdown(
        f"""
<div class="shoir-home-hero">
  <div class="shoir-home-eyebrow">SHOIR-IE · INDUSTRIAL ENGINEERING DECISION PLATFORM</div>
  <div class="shoir-home-title">Welcome to Shoir-IE, {username_safe}.</div>
  <div class="shoir-home-copy">This is your engineering workspace. Bring in a workbook, choose the right tool, validate the evidence, visualize the result, and carry the decision through implementation and learning.</div>
</div>
""",
        unsafe_allow_html=True,
    )
    from shoir_first_steps import render_first_steps
    render_first_steps(allowed_modules)

    steps = [
        ("01", "Load data", "Upload Excel/CSV and let Shoir-IE clean, structure and connect the active table."),
        ("02", "Choose a tool", "Use the sidebar sections to move between Workbench, Data, Analyze, Simulate and Optimize."),
        ("03", "Validate", "Review missing values, duplicates, units and assumptions before relying on a result."),
        ("04", "Analyze & visualize", "Run the specialist engineering engine and inspect the live result graph."),
        ("05", "Decide & learn", "Compare scenarios, export evidence, implement the action and record the actual KPI."),
    ]
    st.markdown("### Your 5-step Shoir-IE workflow")
    cols = st.columns(5)
    for col, (num, title, copy) in zip(cols, steps):
        with col:
            st.markdown(
                f"<div class='shoir-home-step'><span class='shoir-home-step-num'>{num}</span>"
                f"<div class='shoir-home-step-title'>{title}</div><div class='shoir-home-step-copy'>{copy}</div></div>",
                unsafe_allow_html=True,
            )

    st.markdown("<div class='shoir-home-section'>Start here</div>", unsafe_allow_html=True)
    actions = st.columns(3)
    with actions[0]:
        if st.button("📊 Open Industrial Workbook", type="primary", width="stretch", key="shoir_home_open_workbook"):
            st.session_state["_shoir_requested_module"] = "Industrial Workbook"
            st.session_state["shoir_shell_section"] = "WORKBENCH"
            st.rerun()
    with actions[1]:
        if st.button("🧹 Open Excel Intelligence", width="stretch", key="shoir_home_open_excel"):
            st.session_state["_shoir_requested_module"] = "Excel Data Cleaning & Import"
            st.session_state["shoir_shell_section"] = "DATA"
            st.rerun()
    with actions[2]:
        if st.button("⚙ Open Core IE Tools", width="stretch", key="shoir_home_open_core"):
            st.session_state["_shoir_requested_module"] = "Core IE Tools"
            st.session_state["shoir_shell_section"] = "ANALYZE"
            st.rerun()

    st.markdown("### Where each section takes you")
    guide = pd.DataFrame([
        {"Section": "Workbench", "Use it for": "Workbook, formulas, templates, query pipelines and fast engineering productivity."},
        {"Section": "Data", "Use it for": "Import, cleaning, data readiness, datasets, versions and governance."},
        {"Section": "Analyze", "Use it for": "Quality, production, supply chain, economics and other diagnostic studies."},
        {"Section": "Simulate", "Use it for": "Scenario, Monte Carlo, digital twin and uncertainty workflows."},
        {"Section": "Optimize", "Use it for": "MILP, routing, scheduling, inventory and planning decisions."},
        {"Section": "Operations", "Use it for": "Control tower, maintenance, facilities, connectivity and execution workflows."},
        {"Section": "Decisions", "Use it for": "Evidence-backed decision records, implementation tracking and actual outcomes."},
        {"Section": "Research / Knowledge", "Use it for": "Experiments, literature, standards, learning and reusable knowledge."},
    ])
    st.dataframe(guide, width="stretch", hide_index=True)

    has_data = isinstance(st.session_state.get("universal_active_dataset"), pd.DataFrame) and not st.session_state["universal_active_dataset"].empty
    st.markdown("### 1 · Load your data", unsafe_allow_html=True)
    render_data_hub(username, tier)
    if not has_data:
        st.caption("For a first walkthrough, upload any clean industrial table above; the next screen will show the same dataset inside the workbook and module workflows.")



def render_application_shell(
    *,
    username: str,
    tier: str,
    allowed_modules: Sequence[str],
    current_module: str | None = None,
    is_admin: bool = False,
    module_catalog: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[str, str | None]:
    ensure_shell_schema()
    render_shell_css()
    adopt_saved_provenance(st.session_state)  # Before the header reads where the data came from.

    # Defense in depth: the admin navigation and module cannot enter a non-admin session,
    # even if an older session contains stale allowed_modules state.
    safe_allowed_modules = tuple(
        str(x) for x in allowed_modules
        if is_admin or str(x).strip().casefold() not in {"admin panel", "admin"}
    )
    allowed_modules = safe_allowed_modules
    # Share the current, tier-filtered main-app module inventory with the
    # multipage Workbench. The main app rechecks authorization on every launch.
    st.session_state["shoir_shell_allowed_modules"] = list(allowed_modules)
    # This metadata is built by the application from its full Explorer catalog
    # (legacy and specialist platform modules), so the launcher and search share
    # one category assignment instead of independently guessing from names.
    module_metadata: dict[str, Any] = {}
    for item in module_catalog or ():
        if isinstance(item, Mapping):
            name = str(item.get("name") or "").strip()
            if name:
                module_metadata[name] = item
    # Make the exact tier-filtered catalog available to the multipage Workbench.
    # It is discovery metadata only; the main app repeats the authoritative
    # entitlement check whenever an app module is opened.
    st.session_state["shoir_shell_module_metadata"] = module_metadata
    nav_labels = [key for key in NAV_GROUPS.keys() if is_admin or key != "ADMIN"]
    current_section = str(st.session_state.get("shoir_shell_section", "HOME"))
    if not is_admin and current_section == "ADMIN":
        current_section = "HOME"
        st.session_state["shoir_shell_section"] = "HOME"
        st.session_state.pop("shoir_shell_section_radio", None)
    requested_module = str(st.session_state.get("_shoir_requested_module") or "").strip()
    explicit_module_request = bool(requested_module and requested_module in allowed_modules)
    # The Workbench section shows its tool directory on every run that asks for no module, so a module opened there
    # was left at its first click. Home lists every module and keeps it.
    if explicit_module_request and current_section == "WORKBENCH":
        current_section = st.session_state["shoir_shell_section"] = "HOME"
    # A deep link takes control of the navigation widget before it is drawn. A value set here is sent to the browser;
    # without it the browser keeps its own section and sends that back with the next click, which left the module.
    if st.session_state.get("_shoir_requested_module"):
        st.session_state["shoir_shell_section_radio"] = current_section if current_section in nav_labels else "HOME"
    try:
        current_index = nav_labels.index(current_section)
    except ValueError:
        current_index = 0

    previous_section = st.session_state.get("_shoir_shell_previous_section")
    section_changed = previous_section != current_section

    with st.sidebar:
        st.markdown("## SHOIR-IE")
        st.caption("Industrial Engineering Decision Platform")
        st.markdown(f"{_badge('SIGNED IN', 'good')} {_badge(str(tier), 'info')}", unsafe_allow_html=True)
        page_links()
        st.markdown("---")

        section = st.radio(
            "Primary navigation",
            nav_labels,
            # An index beside a value that is already held would raise a warning on the screen.
            **({} if "shoir_shell_section_radio" in st.session_state else {"index": current_index}),
            format_func=lambda x: NAV_GROUPS[x],
            key="shoir_shell_section_radio",
            label_visibility="collapsed",
        )
        if not is_admin and section == "ADMIN":
            section = "HOME"
        st.session_state["shoir_shell_section"] = section

        # Section changes are intentional navigation events. A module click
        # inside the active section should instead dispatch the selected module.
        if section != current_section:
            section_changed = True
        st.session_state["_shoir_shell_previous_section"] = section

        st.markdown("#### Module Launcher")
        if st.session_state.pop("_shoir_clear_module_search_before_render", False):
            # Otherwise the old search would replace the opened module on the next click.
            st.session_state["shoir_shell_module_search"] = ""
        search = st.text_input(
            "⌕ Search modules and tools",
            value="",
            placeholder="OEE, bottleneck, inventory policy, simulation…",
            key="shoir_shell_module_search",
            label_visibility="collapsed",
        )

        # Keep the specialist directory independent from the legacy module list.
        # Load and report the registry even before the user types a query. This
        # makes a missing registry visible on Home and every navigation section.
        sidebar_tool_hits = []
        sidebar_registry_size = None
        sidebar_tool_search_error = None
        try:
            from shoir_tool_registry import TOOL_TARGETS, find_tool
            sidebar_registry_size = len(TOOL_TARGETS)
        except Exception as exc:
            sidebar_tool_search_error = type(exc).__name__

        if sidebar_tool_search_error:
            st.warning("Specialist-tool registry could not load. This is an application issue, not a missing module.")
            st.caption(f"Search diagnostic: {sidebar_tool_search_error}")
            st.caption(f"{len(allowed_modules)} plan-authorized app modules · specialist-tool index unavailable")
        else:
            st.caption(
                f"{len(allowed_modules)} plan-authorized app modules · "
                f"{sidebar_registry_size} specialist tools indexed"
            )
            if search.strip():
                try:
                    sidebar_tool_hits = list(find_tool(search))
                except Exception as exc:
                    sidebar_tool_search_error = type(exc).__name__

                if sidebar_tool_search_error:
                    st.warning("Specialist-tool search failed. This is an application issue, not a missing module.")
                    st.caption(f"Search diagnostic: {sidebar_tool_search_error}")
                elif sidebar_tool_hits:
                    st.caption(
                        f"Engineering tool matches · {len(sidebar_tool_hits)} of "
                        f"{sidebar_registry_size} indexed"
                    )
                    _render_tool_results(sidebar_tool_hits[:5], tier, lambda tool_id: "shoir_sidebar_tool_" + tool_id)
                else:
                    st.caption(
                        f"No specialist tool matched that wording · "
                        f"{sidebar_registry_size} tools indexed"
                    )
                note = method_note(search)
                if note:
                    st.caption(note)
                _render_locked_modules(search, allowed_modules, module_metadata)

        recent = _recent_modules(allowed_modules)
        recent_choice = "—"
        if recent:
            st.caption("Recent")
            recent_key = f"shoir_shell_recent_{section}"
            if st.session_state.get(recent_key) not in ["—"] + recent:
                st.session_state.pop(recent_key, None)
            recent_choice = st.selectbox(
                "Recent modules",
                ["—"] + recent,
                key=recent_key,
                label_visibility="collapsed",
                on_change=_open_recent,
                args=(recent_key, section, allowed_modules, module_metadata),
            )

        choices = _module_choices(allowed_modules, section, search, module_metadata)
        if explicit_module_request:
            choices = _ensure_requested_module_choice(choices, requested_module, allowed_modules)
        default_module = _preferred_module(choices, current_module, recent_choice)

        labels = {str(module): f"{module_group(str(module), module_metadata)} · {str(module)}" for module in choices}
        selector_key = f"shoir_shell_module_selector_{section}"
        if st.session_state.get(selector_key) not in choices:
            st.session_state.pop(selector_key, None)
        # Selectboxes retain state across reruns; override that state before the
        # widget is created so an explicit navigation request cannot be ignored.
        if explicit_module_request and requested_module in choices:
            st.session_state[selector_key] = requested_module
        # After a change of section the browser can go on showing the choice of the section before, and it sends that
        # choice back with the next click. The page then changed under the user, and a file being uploaded was lost.
        # A value set here is sent to the browser, so the list and the application hold the same module.
        elif choices and (section_changed or selector_key not in st.session_state):
            st.session_state[selector_key] = default_module if default_module in choices else choices[0]
        if choices:
            selected_label = st.selectbox(
                "Select module",
                list(choices),
                format_func=lambda x: labels.get(str(x), str(x)),
                key=selector_key,
                label_visibility="collapsed",
            )
            selected_label = _resolve_requested_module_selection(
                selected_label, requested_module, allowed_modules
            )
            remember_module(selected_label)
        else:
            # An empty filtered list is a real empty state. Never open the first
            # unrelated module just because the current section has no matches.
            selected_label = None
            st.caption(f"No modules match this section or search for the {tier} plan. Clear the search or switch sections.")

        st.markdown("---")
        if st.button(
            "🧰 Open Engineering Workbench",
            width="stretch",
            key="shoir_shell_open_engineering_workbench",
        ):
            _workbench_query = str(search or "").strip()
            st.session_state["shoir_100_tool_query"] = _workbench_query
            st.session_state["workbench_module_search"] = _workbench_query
            st.session_state["shoir_100_tool_workbench"] = "All workbenches"
            st.session_state["shoir_100_tool_status"] = "All statuses"
            st.session_state["shoir_expand_target_directory"] = True
            st.switch_page("pages/Industrial_Engineering_Workbench.py")

        action_cols = st.columns(2)
        with action_cols[0]:
            if st.button("＋ New study", width="stretch", key="shoir_shell_new_study"):
                st.session_state["shoir_new_study_requested"] = True
        with action_cols[1]:
            if st.button("▣ Present", width="stretch", key="shoir_shell_present"):
                st.session_state["shoir_shell_surface"] = "presentation"

        quick = st.columns(3)
        with quick[0]:
            if st.button("✓ Trust", width="stretch", key="shoir_shell_trust"):
                st.session_state["shoir_shell_surface"] = "trust"
        with quick[1]:
            if st.button("▶ Runs", width="stretch", key="shoir_shell_runs"):
                st.session_state["shoir_shell_surface"] = "runs"
        with quick[2]:
            if st.button("⌘ Copilot", width="stretch", key="shoir_shell_copilot"):
                st.session_state["shoir_shell_surface"] = "copilot"

        platform = st.columns(2)
        with platform[0]:
            if st.button("⚡ Operating System", width="stretch", key="shoir_shell_os"):
                st.session_state["shoir_shell_surface"] = "os"
        with platform[1]:
            if st.button("✨ Excellence Hub", width="stretch", key="shoir_shell_excellence"):
                st.session_state["shoir_shell_surface"] = "excellence"

        st.markdown("---")
        with st.expander(f"👤 {username}", expanded=False):
            st.markdown(f"**Tier:** {tier}")
            st.markdown(f"**Role:** {st.session_state.get('user_role', 'Engineer')}")
            st.markdown(f"**Email:** {st.session_state.get('user_email', 'N/A')}")
            if st.button("Edit Account / Profile", width="stretch", key="shoir_shell_edit_account"):
                st.session_state["shoir_shell_surface"] = "edit_account"
            if st.button("Referral programme", width="stretch", key="shoir_shell_referral"):
                st.session_state["shoir_shell_surface"] = "referral"
            if st.button("Feedback and support", width="stretch", key="shoir_shell_feedback_page"):
                st.session_state["shoir_shell_surface"] = "feedback"

        if st.button("Lock / Logout Workspace", width="stretch", key="shoir_shell_logout"):
            st.session_state["shoir_shell_logout_requested"] = True

        st.markdown("---")
        st.caption(f"Shoir-IE shell v{SHELL_VERSION}")

    surface = st.session_state.pop("shoir_shell_surface", None)
    surface = _resolve_empty_module_search_surface(
        choices=choices,
        explicit_module_request=explicit_module_request,
        current_surface=surface,
        query=search,
        specialist_tool_hits=sidebar_tool_hits,
    )

    if surface == "admin" and not is_admin:
        surface = None

    # Explicit module requests (including Open Industrial Workbook) always win
    # over section landing surfaces. This fixes the former "button does nothing"
    # behavior for modules inside the Workbench section.
    if explicit_module_request:
        surface = None
    elif surface is None and section == "WORKBENCH":
        # Workbench is a destination, not a landing card. Keep routing to the
        # actual tool directory even after a rerun or browser refresh.
        surface = "workbench"
    elif surface is None and section_changed:
        if section == "HOME":
            surface = "home"
        elif section == "DATA":
            surface = "catalog"
        elif section == "DECISIONS":
            surface = "decisions"
        elif section == "KNOWLEDGE":
            surface = "trust"

    if st.session_state.pop("shoir_new_study_requested", False):
        surface = "new_study"
    if st.session_state.pop("shoir_shell_logout_requested", False):
        surface = "logout"
    surface = _keep_page_open(surface, [section, str(selected_label), search, recent_choice], explicit_module_request)
    st.session_state["selected_nav"] = ACCOUNT_PAGES.get(surface, "Dashboard")

    if surface in {"navigation_empty", "search_empty"} and not explicit_module_request:
        selected_module = ""
    else:
        selected_module = str(
            _resolve_requested_module_selection(
                selected_label or current_module or (list(allowed_modules)[0] if allowed_modules else "MILP Solvers"),
                requested_module,
                allowed_modules,
            )
            or ""
        )

    render_application_header(username, tier, selected_module)
    if "shoir_shell_open_page" in st.session_state and selected_module:
        st.button(f"← Go to {selected_module}", key="shoir_shell_close_page", on_click=close_shell_page)
    render_global_search(allowed_modules, module_metadata, tier=tier)
    return selected_module, surface


def _query_df(sql: str, params: Sequence[Any] = (), db_path: str = "enterprise_full_workspace.db") -> pd.DataFrame:
    try:
        with _db(db_path) as conn:
            return pd.read_sql_query(sql, conn, params=params)
    except Exception:
        return pd.DataFrame()


def render_data_catalog(username: str, tier: str) -> None:
    st.markdown("## Data Catalog")
    st.caption("One place for governed datasets, quality, ownership, versions and downstream use.")

    df = _query_df(
        """SELECT dataset_id,name,source,fingerprint,owner,created_at,updated_at
           FROM os160_datasets ORDER BY updated_at DESC LIMIT 500"""
    )
    excel_catalog = st.session_state.get("excel_studio_dataset_catalog", [])
    if isinstance(excel_catalog, list) and excel_catalog:
        excel_rows = []
        for item in excel_catalog[-100:]:
            if isinstance(item, Mapping):
                source = item.get("source", {}) if isinstance(item.get("source"), Mapping) else {}
                excel_rows.append({
                    "dataset_id": item.get("dataset_id") or item.get("key") or item.get("filename") or "excel-session",
                    "name": item.get("filename") or item.get("dataset_id") or "Excel Studio dataset",
                    "source": item.get("filename") or source.get("name") or "Excel Studio",
                    "fingerprint": source.get("sha256") or item.get("signature") or "",
                    "owner": username,
                    "created_at": item.get("saved_utc") or item.get("created_at") or "",
                    "updated_at": item.get("saved_utc") or item.get("updated_at") or "",
                })
        if excel_rows:
            session_df = pd.DataFrame(excel_rows)
            if df.empty:
                df = session_df
            else:
                df = pd.concat([df, session_df], ignore_index=True).drop_duplicates(subset=["dataset_id"], keep="first")
    active, source_key = _first_dataframe()
    if not df.empty:
        search = st.text_input("Search datasets", placeholder="production, maintenance, SKU…", key="shoir_catalog_search")
        if search.strip():
            term = search.strip().lower()
            mask = df.astype(str).apply(lambda col: col.str.lower().str.contains(term, regex=False)).any(axis=1)
            df = df[mask]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Registered datasets", f"{len(df):,}")
        c2.metric("Visible datasets", f"{len(df):,}")
        c3.metric("Current readiness", f"{data_readiness(active)['score']:.0f}%")
        c4.metric("Current state", infer_provenance())
        st.dataframe(df, width="stretch", hide_index=True)
    else:
        st.info("No durable dataset registrations are visible yet. The active session dataset is still available.")
        if not active.empty:
            ready = data_readiness(active)
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Rows", f"{len(active):,}")
            c2.metric("Columns", f"{len(active.columns):,}")
            c3.metric("Readiness", f"{ready['score']:.0f}%")
            c4.metric("State", infer_provenance())
            show_first(active, 250, width="stretch", hide_index=True)
    with st.expander("Dataset details", expanded=False):
        st.markdown(f"**Table:** `{dataset_label(source_key)}`")
        st.markdown(f"**Source:** `{st.session_state.get('shoir_data_source', 'not declared')}`")
        st.markdown(f"**Version:** `{st.session_state.get('shoir_data_version', 'session/latest')}`")
        st.markdown(f"**Source file SHA-256:** `{st.session_state.get('shoir_data_hash') or 'not recorded'}`")
        st.caption("The catalog is additive and reuses the existing dataset registry rather than creating a competing storage model.")


def render_run_center(username: str, tier: str) -> None:
    st.markdown("## Run Center")
    st.caption("Durable computation history, diagnostics and reproducibility context.")

    runs = _query_df(
        """SELECT run_id,module,job_type,status,progress,message,duration_ms,owner,created_at,updated_at,payload_json
           FROM os160_runs ORDER BY created_at DESC LIMIT 300"""
    )
    if runs.empty:
        st.info("No durable runs are registered yet.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Runs", f"{len(runs):,}")
    c2.metric("Complete", f"{int((runs['status'].astype(str).str.lower() == 'completed').sum()):,}")
    c3.metric("Active", f"{int(runs['status'].astype(str).str.lower().isin(['running','queued','paused']).sum()):,}")
    c4.metric("Median duration", f"{runs['duration_ms'].dropna().median():,.0f} ms" if runs["duration_ms"].notna().any() else "—")

    status_values = sorted(runs["status"].dropna().astype(str).unique())
    status_filter = st.multiselect("Status", status_values, default=status_values, key="shoir_run_status")
    shown = runs[runs["status"].astype(str).isin(status_filter)] if status_filter else runs.iloc[0:0]
    st.dataframe(shown.drop(columns="payload_json"), width="stretch", hide_index=True)

    selected = st.selectbox("Inspect run", shown["run_id"].tolist() if not shown.empty else runs["run_id"].tolist(), key="shoir_run_select")
    one = runs[runs["run_id"] == selected]
    if not one.empty:
        row = one.iloc[0]
        with st.expander("Run evidence & replay context", expanded=True):
            try:
                payload = json.loads(row["payload_json"]) if row["payload_json"] else {}
            except ValueError:
                payload = {"raw_payload": str(row["payload_json"])}
            # Only what was stored with the run. The data open now may be different.
            recorded = payload.pop("data_context", None) if isinstance(payload, dict) else None
            manifest = {
                "shell_version": SHELL_VERSION,
                "run_id": str(row["run_id"]),
                "module": str(row["module"]),
                "job_type": str(row["job_type"]),
                "status": str(row["status"]),
                "progress": float(row["progress"]) if pd.notna(row["progress"]) else None,
                "message": str(row["message"]) if pd.notna(row["message"]) else "",
                "duration_ms": float(row["duration_ms"]) if pd.notna(row["duration_ms"]) else None,
                "owner": str(row["owner"]),
                "created_at": str(row["created_at"]),
                "updated_at": str(row["updated_at"]),
                "data_at_run_time": recorded or NOT_RECORDED,
                "payload": payload,
            }
            if not recorded:
                st.caption("This run was saved before the app recorded the data in use, so its data source is not known.")
            st.json(manifest)
            st.download_button(
                "📦 Download reproducibility manifest",
                data=json.dumps(manifest, indent=2, default=str).encode("utf-8"),
                file_name=f"shoir_{row['run_id']}_reproducibility.json",
                mime="application/json",
                width="stretch",
                key=f"shoir_run_manifest_{row['run_id']}",
            )


def _parse_json_object(text_value: str) -> dict[str, Any]:
    parsed = json.loads(str(text_value or "{}"))
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object.")
    return parsed


def record_decision_outcome(decision_id: str, actual_metrics: Mapping[str, Any], owner: str, status: str = "Observed", notes: str = "") -> str:
    ensure_shell_schema()
    import hashlib
    fingerprint = hashlib.sha256(f"{decision_id}|{owner}|{_now()}".encode("utf-8")).hexdigest()[:10].upper()
    outcome_id = "OUT-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + fingerprint
    with _db() as conn:
        conn.execute(
            """INSERT INTO shoir_shell_decision_outcomes
               (outcome_id,decision_id,actual_metrics_json,observed_at,owner,status,notes)
               VALUES(?,?,?,?,?,?,?)""",
            (outcome_id, str(decision_id), json.dumps(dict(actual_metrics), sort_keys=True, default=str), _now(), owner, status, notes),
        )
        conn.commit()
    return outcome_id


def _decision_outcome_frame(decision_id: str) -> pd.DataFrame:
    return _query_df(
        """SELECT outcome_id,decision_id,actual_metrics_json,observed_at,owner,status,notes
           FROM shoir_shell_decision_outcomes
           WHERE decision_id=? ORDER BY observed_at DESC""",
        (decision_id,),
    )


def _flatten_variance(expected: Mapping[str, Any], actual: Mapping[str, Any]) -> pd.DataFrame:
    rows = []
    for key in sorted(set(expected).intersection(actual)):
        try:
            exp = float(expected[key])
            act = float(actual[key])
            rows.append({"Metric": key, "Expected": exp, "Actual": act, "Variance": act - exp, "Variance %": ((act - exp) / abs(exp) * 100.0) if exp != 0 else math.nan})
        except (TypeError, ValueError):
            rows.append({"Metric": key, "Expected": expected[key], "Actual": actual[key], "Variance": "n/a", "Variance %": "n/a"})
    return pd.DataFrame(rows)


def render_decision_center(username: str, tier: str) -> None:
    st.markdown("## Decision Center")
    st.caption("Analysis → Scenario → Decision → Implementation → Actual KPI → Variance → Learning.")

    decisions = _query_df(
        """SELECT decision_id,title,module,status,metrics_json,assumptions_json,uncertainty_json,owner,created_at,updated_at
           FROM os160_decisions ORDER BY updated_at DESC LIMIT 250"""
    )
    if decisions.empty:
        st.info("No decision records exist yet. Create one from an engineering module or the 160 Operating System.")
        return

    outcome_count = int(_query_df("SELECT COUNT(*) AS n FROM shoir_shell_decision_outcomes").iloc[0]["n"])
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Decisions", f"{len(decisions):,}")
    c2.metric("Approved", f"{int(decisions['status'].astype(str).str.lower().eq('approved').sum()):,}")
    c3.metric("Implemented", f"{int(decisions['status'].astype(str).str.lower().isin(['implemented','verified']).sum()):,}")
    c4.metric("Outcomes", f"{outcome_count:,}")

    st.dataframe(decisions[["decision_id","title","module","status","owner","updated_at"]], width="stretch", hide_index=True)
    selected = st.selectbox("Decision to inspect", decisions["decision_id"].tolist(), key="shoir_decision_select")
    row = decisions[decisions["decision_id"] == selected].iloc[0]
    try:
        expected = json.loads(row["metrics_json"]) if row["metrics_json"] else {}
    except Exception:
        expected = {}

    left, right = st.columns([1, 1.25])
    with left:
        st.markdown("### Expected / governed baseline")
        st.json({
            "decision_id": str(row["decision_id"]),
            "title": str(row["title"]),
            "status": str(row["status"]),
            "metrics": expected,
            "assumptions": json.loads(row["assumptions_json"]) if row["assumptions_json"] else {},
            "uncertainty": json.loads(row["uncertainty_json"]) if row["uncertainty_json"] else {},
        })
        with st.form("shoir_decision_outcome_form"):
            actual_text = st.text_area("Actual KPI values (JSON)", value=json.dumps(expected, indent=2, default=str), height=180)
            notes = st.text_area("Observation / learning note", height=90)
            status = st.selectbox("Outcome status", ["Observed", "Verified", "Needs review"], key="shoir_outcome_status")
            submitted = st.form_submit_button("Record actual outcome", type="primary", width="stretch")
            if submitted:
                try:
                    actual = _parse_json_object(actual_text)
                    oid = record_decision_outcome(str(selected), actual, username, status=status, notes=notes)
                    st.session_state["shoir_latest_outcome_id"] = oid
                    shoir_notices.success(f"Outcome {oid} recorded.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Outcome could not be recorded: {plain_reason(exc)}")

    with right:
        st.markdown("### Expected vs actual")
        outcomes = _decision_outcome_frame(str(selected))
        if outcomes.empty:
            st.info("No post-implementation outcome has been recorded yet.")
        else:
            latest = outcomes.iloc[0]
            try:
                actual = json.loads(latest["actual_metrics_json"])
            except Exception:
                actual = {}
            variance = _flatten_variance(expected, actual)
            if variance.empty:
                st.info("No numeric overlapping KPIs were available for variance analysis.")
            else:
                st.dataframe(variance, width="stretch", hide_index=True)
                numeric_variance = variance[pd.to_numeric(variance["Variance"], errors="coerce").notna()].copy()
                if not numeric_variance.empty:
                    fig = px.bar(numeric_variance, x="Metric", y="Variance", title="Actual minus expected")
                    fig.update_layout(height=300, margin=dict(l=10,r=10,t=55,b=10))
                    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            st.caption(f"Latest outcome: {latest['outcome_id']} · {latest['observed_at']} · {latest['status']}")
            if latest["notes"]:
                st.markdown(f"**Learning note:** {latest['notes']}")


def render_trust_center(username: str, tier: str) -> None:
    """Evidence-led Knowledge & Trust workspace.

    The surface reports observed state, provenance and capability evidence
    separately. It never converts readiness into a blanket trust guarantee.
    """
    from shoir_160 import feature_matrix, feature_readiness_by_area

    metrics = _trust_metrics(username, tier)
    df, source_key = _first_dataframe()
    provenance = metrics["provenance"]
    docs = st.session_state.get("knowledge_documents", [])
    docs = docs if isinstance(docs, list) else []

    st.markdown(
        """
        <style>
        .kt-hero{padding:25px 28px;border-radius:22px;background:linear-gradient(135deg,#0b1220,#172554 55%,#0f766e);color:#fff;box-shadow:0 16px 36px rgba(15,23,42,.14);margin-bottom:16px}
        .kt-kicker{font-size:11px;font-weight:850;letter-spacing:.12em;text-transform:uppercase;color:#7dd3fc}
        .kt-title{font-size:30px;font-weight:900;letter-spacing:-.03em;margin-top:4px}
        .kt-sub{font-size:13px;color:#dbeafe;max-width:1000px;margin-top:7px}
        .kt-pill{display:inline-block;padding:5px 10px;border-radius:999px;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.14);font-size:11px;margin:12px 6px 0 0}
        .kt-note{padding:13px 15px;border:1px solid #dbe4f0;border-radius:14px;background:#f8fafc;color:#475569}
        </style>
        <div class="kt-hero">
          <div class="kt-kicker">Knowledge · Evidence · Governance</div>
          <div class="kt-title">📚 Knowledge & Trust Center</div>
          <div class="kt-sub">See what Shoir-IE actually knows, where the current data came from, what has been verified, and which capabilities are evidence-backed. Imported, simulated and live states stay explicitly separated.</div>
          <span class="kt-pill">Provenance-aware</span><span class="kt-pill">Evidence ledger</span><span class="kt-pill">Knowledge library</span><span class="kt-pill">No blanket trust claims</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Data readiness", f"{metrics['data_readiness']:.0f}%")
    c2.metric("Current data state", provenance)
    c3.metric("Set-up checks passed", f"{metrics['platform_health']:.0f}%", help="Tables exist and four built-in functions return the expected value. This does not test engineering results.")
    c4.metric("Capabilities marked Implemented", f"{metrics['implemented_capabilities']}/{metrics['capabilities']}", help="The product team's own description, not a test result.")

    tabs = st.tabs(["Overview", "Knowledge Library", "Evidence & Lineage", "Capability Coverage"])

    with tabs[0]:
        left, right = st.columns([1.35, 1])
        with left:
            st.markdown("### Current evidence state")
            rows = [
                {"Signal":"Provenance","Value":provenance,"Meaning":"LIVE / IMPORTED / SIMULATED / DEMO state of the active workspace data."},
                {"Signal":"Active dataset","Value":dataset_label(source_key),"Meaning":"The dataset currently exposed to shared engineering surfaces."},
                {"Signal":"Rows × columns","Value":f"{len(df):,} × {len(df.columns):,}","Meaning":"Observed size of the active dataset."},
                {"Signal":"Data warnings","Value":str(len(metrics["warnings"])),"Meaning":"Deterministic data-readiness warnings from the current dataset."},
                {"Signal":"Assumptions recorded","Value":str(metrics["assumptions"]),"Meaning":"Explicit assumptions stored in the workspace."},
                {"Signal":"Knowledge documents","Value":str(len(docs)),"Meaning":"Documents currently linked to this workspace session."},
            ]
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            if source_key:
                st.markdown(
                    f"<div class='kt-note'><b>Trace:</b> {html.escape(dataset_label(source_key))} · "
                    f"<b>version:</b> {html.escape(str(st.session_state.get('shoir_data_version','session/latest')))} · "
                    f"<b>source file hash:</b> {html.escape(str(st.session_state.get('shoir_data_hash') or 'not recorded')[:20])}</div>",
                    unsafe_allow_html=True,
                )
            for warning in metrics["warnings"]:
                st.warning(warning)
        with right:
            matrix = feature_matrix()
            coverage_counts = matrix["coverage"].value_counts().rename_axis("Coverage").reset_index(name="Features")
            if not coverage_counts.empty:
                st.plotly_chart(
                    px.pie(coverage_counts, names="Coverage", values="Features", title="Capability evidence coverage", hole=0.58),
                    width="stretch",
                    config={"displayModeBar": False},
                )
            st.caption("Capability coverage is a descriptive inventory of recorded evidence states, not a guarantee of runtime behavior.")

    with tabs[1]:
        st.markdown("### Knowledge library")
        st.caption("Add manuals, SOPs, standards, engineering notes and research references that Copilot can treat as workspace context.")
        try:
            from shoir_enterprise_services import render_knowledge_layer
            render_knowledge_layer(username)
        except Exception as exc:
            st.error(f"Knowledge library could not load: {plain_reason(exc)}")

    with tabs[2]:
        st.markdown("### Evidence and lineage")
        st.caption("Trace datasets and capability claims without exposing secrets.")
        evidence = _query_df(
            "SELECT source_type, COUNT(*) AS records, AVG(confidence) AS mean_confidence FROM os160_evidence_ledger GROUP BY source_type ORDER BY records DESC"
        )
        lineage = _query_df(
            "SELECT source_module, operation, COUNT(*) AS records FROM os160_lineage GROUP BY source_module, operation ORDER BY records DESC LIMIT 50"
        )
        a, b = st.columns(2)
        with a:
            st.markdown("#### Evidence ledger")
            if evidence.empty:
                st.info("No capability evidence records are currently indexed.")
            else:
                st.dataframe(evidence, width="stretch", hide_index=True)
                st.plotly_chart(
                    px.bar(evidence, x="source_type", y="records", title="Evidence records by source"),
                    width="stretch",
                    config={"displayModeBar": False},
                )
        with b:
            st.markdown("#### Data lineage")
            if lineage.empty:
                st.info("No lineage events are currently indexed.")
            else:
                st.dataframe(lineage, width="stretch", hide_index=True)
                st.plotly_chart(
                    px.bar(lineage.head(12), x="records", y="source_module", orientation="h", title="Lineage activity by module"),
                    width="stretch",
                    config={"displayModeBar": False},
                )
        st.markdown("#### Current run / version trace")
        trace = pd.DataFrame([
            {"Trace item":"Latest run ID","Value":st.session_state.get("shoir_latest_run_id") or st.session_state.get("last_run_id") or "Not assigned"},
            {"Trace item":"Data version","Value":st.session_state.get("shoir_data_version","session/latest")},
            {"Trace item":"Data source","Value":dataset_label(source_key)},
            {"Trace item":"Workspace","Value":st.session_state.get("shoir_workspace_name") or st.session_state.get("workspace") or "default"},
        ])
        st.dataframe(trace, width="stretch", hide_index=True)

    with tabs[3]:
        st.markdown("### Capability coverage by area")
        by_area = feature_readiness_by_area()
        if not by_area.empty:
            fig = px.bar(
                by_area,
                x="area",
                y="Features",
                color="state",
                barmode="stack",
                title="Recorded capability state by product area",
            )
            fig.update_layout(height=420, xaxis_title="", yaxis_title="Capabilities", legend_title="State")
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            st.dataframe(by_area, width="stretch", hide_index=True)
        st.markdown("#### Capability list")
        st.caption("This is the product team's own description of each capability, not a test result.")
        st.dataframe(feature_matrix(), width="stretch", hide_index=True)

    st.caption(
        "Trust is built from traceable evidence: the center reports observed data, provenance, capability records and governance context separately rather than using a single confidence score."
    )


def render_presentation_mode(username: str, tier: str, module: str) -> None:
    st.markdown("<style>section[data-testid='stSidebar']{display:none !important;} .block-container{max-width:1450px !important;}</style>", unsafe_allow_html=True)
    df, source_key = _first_dataframe()
    provenance = infer_provenance()
    ready = data_readiness(df)
    st.markdown(
        f"""
<div style='padding:25px 28px;border-radius:23px;background:linear-gradient(135deg,#08111f,#172554 52%,#0f766e);color:white;margin-bottom:18px'>
  <div style='font-size:11px;font-weight:900;letter-spacing:.14em;color:#7dd3fc'>SHOIR-IE · PRESENTATION MODE</div>
  <div style='font-size:34px;font-weight:900;letter-spacing:-.03em;margin-top:4px'>{module}</div>
  <div style='font-size:14px;color:#dbeafe;margin-top:8px'>Engineering decision workspace · {provenance}</div>
</div>
""",
        unsafe_allow_html=True,
    )

    numeric = [col for col in df.columns if pd.api.types.is_numeric_dtype(df[col])]
    metrics = []
    for col in numeric[:4]:
        series = pd.to_numeric(df[col], errors="coerce").dropna()
        if not series.empty:
            metrics.append((str(col), float(series.mean()), float(series.iloc[-1] - series.mean())))
    fallback = [("Readiness", ready["score"], None), ("Rows", len(df), None), ("Columns", len(df.columns), None), ("State", provenance, None)]
    while len(metrics) < 4:
        metrics.append(fallback[len(metrics)])

    cols = st.columns(4)
    for c, (label, value, delta) in zip(cols, metrics[:4]):
        c.metric(label, f"{value:.2f}" if isinstance(value, float) else str(value), f"{delta:+.2f}" if isinstance(delta, (int,float)) else None)

    st.markdown("### Decision view")
    if numeric:
        y = numeric[0]
        x_candidates = [c for c in df.columns if c != y]
        x = x_candidates[0] if x_candidates else None
        plot = df[[x,y]].dropna() if x else df[[y]].dropna()
        fig = px.line(plot, x=x, y=y, markers=True, title=f"{module} · {y}") if x else px.line(plot, y=y, title=f"{module} · {y}")
        fig.update_layout(height=430, margin=dict(l=8,r=8,t=60,b=8))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    else:
        st.info("No numeric active dataset is available for a primary trend chart.")

    st.markdown(
        f"""
<div class="shoir-shell-card">
  <b>Evidence context</b>
  <div class="shoir-shell-muted">Dataset source: {html.escape(dataset_label(source_key))} · Readiness: {ready['score']:.1f}% · State: {provenance}</div>
</div>
""",
        unsafe_allow_html=True,
    )

    if st.button("← Return to engineering workspace", type="primary", width="stretch", key="shoir_presentation_return"):
        close_shell_page()
        st.rerun()


def render_new_study(username: str, tier: str, current_module: str) -> None:
    st.markdown("## New Engineering Study")
    st.caption("Start with an objective, then let the common workflow connect data, modeling, scenarios and decisions.")
    title = st.text_input("Study title", value=f"{current_module} study", key="shoir_new_study_title")
    objective = st.text_area("Decision objective", placeholder="What operational or research decision are you trying to support?", height=110, key="shoir_new_study_objective")
    if st.button("Create study workspace", type="primary", width="stretch", key="shoir_create_study"):
        try:
            from shoir_studies import leave_study
            from shoir_unified_product import create_unified_study
            previous = st.session_state.get("unified_study_id")
            sid = create_unified_study(title, current_module, username, objective or "Engineering decision support")
            if previous and previous != sid:
                leave_study(st.session_state, previous)
            st.session_state["unified_study_id"] = sid
            st.session_state["shoir_project_name"] = title
            st.session_state["shoir_studies_pick"] = sid  # The list below is drawn next, with the new study chosen.
            st.success(f"Study {sid} created.")
        except Exception as exc:
            st.error(f"Study could not be created: {plain_reason(exc)}")
    st.info("Your module data is kept. If another study was open, its dataset and decision are taken out of the study "
            "workspace, so that they do not go into the new one. Scenario figures that you typed and did not save stay until "
            "you open a study from the list below.")
    from shoir_studies import open_workspace, render_studies
    render_studies(username, lambda module: open_workspace(module, st.session_state.get("shoir_shell_allowed_modules") or []))


def render_shell_surface(surface: str, username: str, tier: str, module: str, allowed_modules: Sequence[str], is_admin: bool = False) -> None:
    surface = str(surface or "")
    if surface in {"navigation_empty", "search_empty"}:
        section = str(st.session_state.get("shoir_shell_section", "WORKBENCH"))
        section_label = NAV_GROUPS.get(section, section.title())
        st.markdown("## Module selection")
        if surface == "search_empty":
            st.info(f"No legacy module matched this search in {section_label}.")
            st.caption("Specialist tools are searched separately. Their match count or a search-engine diagnostic appears under Module Launcher; module access restrictions remain in effect for your plan.")
        else:
            st.info(f"No modules are available in {section_label} for the {tier} plan.")
            st.caption("Choose another navigation section, or use the global search to find a module available to your account.")
        st.markdown("### Next steps")
        st.write("Use **Home** for the workspace overview, **Workbench** for the complete set of modules allowed by your plan, or select a section that matches the task you want to perform.")
    elif surface == "home":
        render_industrial_home(username, tier, allowed_modules)
    elif surface == "catalog":
        render_data_catalog(username, tier)
    elif surface == "runs":
        render_run_center(username, tier)
    elif surface == "decisions":
        render_decision_center(username, tier)
    elif surface == "trust":
        render_trust_center(username, tier)
    elif surface == "presentation":
        render_presentation_mode(username, tier, module)
    elif surface == "new_study":
        render_new_study(username, tier, module)
    elif surface == "workbench":
        # The primary Workbench navigation must open the complete specialist
        # tool directory, not the separate guided-adoption landing surface.
        # Carry the current launcher query into the 100-target directory.
        _workbench_query = str(
            st.session_state.get("shoir_shell_module_search") or ""
        ).strip()
        st.session_state["shoir_100_tool_query"] = _workbench_query
        st.session_state["workbench_module_search"] = _workbench_query
        st.session_state["shoir_100_tool_workbench"] = "All workbenches"
        st.session_state["shoir_100_tool_status"] = "All statuses"
        st.session_state["shoir_expand_target_directory"] = True
        st.switch_page("pages/Industrial_Engineering_Workbench.py")
    elif surface == "guided_workbench":
        try:
            from shoir_adoption_engine import render_adoption_center
            render_adoption_center(username, tier, initial_tab="Home")
        except Exception as exc:
            st.error(f"Guided Workbench could not render: {plain_reason(exc)}")
    elif surface == "copilot":
        try:
            from shoir_copilot_orchestrator import build_workflow_plan
            df, _ = _first_dataframe()
            if df.empty:
                st.info("Upload or select a dataset before starting a module-aware Copilot workflow.")
            else:
                prompt = st.text_area("Ask Shoir to orchestrate the engineering task", placeholder="Clean this workbook, determine data readiness, run an analysis and prepare the evidence pack.", height=120, key="shoir_shell_copilot_prompt")
                if st.button("Plan workflow", type="primary", width="stretch", key="shoir_shell_copilot_plan"):
                    st.session_state["shoir_shell_copilot_plan_result"] = build_workflow_plan(prompt, module, df)
                plan = st.session_state.get("shoir_shell_copilot_plan_result")
                if plan:
                    st.markdown("### Proposed workflow")
                    for idx, step in enumerate(plan.get("steps", []), 1):
                        st.markdown(f"{idx}. **{step.get('tool','step')}** — {step.get('detail','')}")
                    st.caption("State-changing operations remain approval-gated by the existing Copilot/runtime controls.")
        except Exception as exc:
            st.warning(f"Copilot shell could not render: {exc}")
    elif surface == "os":
        try:
            from shoir_160 import render_160_command_center
            render_160_command_center(username, tier)
        except Exception as exc:
            st.error(f"Industrial Operating System could not render: {plain_reason(exc)}")
    elif surface == "excellence":
        try:
            from industrial_excellence_hub import render_platform_excellence_hub
            render_platform_excellence_hub(username, tier)
        except Exception as exc:
            st.error(f"Excellence Hub could not render: {plain_reason(exc)}")
    elif surface == "admin" and is_admin:
        st.info("Administrative capabilities remain in the existing Admin Panel. The application shell keeps them visually separate from engineering workflows.")


def render_post_module_context(module: str, username: str, tier: str) -> None:
    provenance = infer_provenance()
    render_module_workflow(module, provenance)
    render_inspector(module, username, tier)


def shell_health_snapshot() -> dict[str, Any]:
    df, source_key = _first_dataframe()
    return {
        "shell_version": SHELL_VERSION,
        "provenance": infer_provenance(),
        "source_key": source_key,
        "readiness": data_readiness(df),
        "spec_updates": dict(PASTED_SPEC_UPDATES),
    }
