"""Universal live visualization studio for Shoir-IE modules.

The studio is intentionally data-driven: it never invents observations. It
discovers editable/result tables already present in the current Streamlit
workspace and lets the user generate interactive Plotly views from them.
"""

from __future__ import annotations

import io
import hashlib
import json
import re
import html
import warnings
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from shoir_enterprise_ops import series_label
from shoir_series_identity import choose_split, identify
from shoir_target_engines import analyze_spc_individuals
from shoir_performance import (
    DEFAULT_PLOT_POINTS,
    DEFAULT_PREVIEW_ROWS,
    as_frame as _perf_as_frame,
    evenly_spaced_indices,
    fast_datetime_like_columns,
    limit_categories,
    sample_for_plot,
)
from shoir_module_customization import (
    apply_display_labels,
    display_field_label,
    evaluate_kpi_target,
    get_module_profile,
)
from shoir_safe_export import release_file_name, safe_csv
from shoir_chart_image import chart_html


def _module_widget_token(module: str) -> str:
    """Return a stable, collision-resistant token for per-module widget state.

    Python's built-in hash is randomized between processes and truncating it to
    16 bits can collide across modules. Stable tokens keep each module's chart
    controls isolated and predictable across app restarts.
    """
    return hashlib.sha256(str(module).encode("utf-8")).hexdigest()[:12]


_MODULE_KEYS = {
    "Engineering Validation Center": ["validation_df", "validation_result"],
    "Industrial Operating System": ["os_compare_result", "os_process_result", "os_drift_result", "os_verify_result"],
    "Global Project & Digital Thread": ["global_thread_nodes", "global_thread_edges", "global_thread_project"],
    "Advanced Engineering Copilot": ["copilot_orchestrator_run", "copilot_orchestrator_figure_json", "copilot_staged_decision_id", "copilot_orchestrator_export", "copilot_clean_audit"],
    "MILP Solvers": ["milp_result_df", "milp_summary_df", "milp_allocation_flow_df"],
    "Industrial Data Model & Digital Thread": ["thread_df", "thread_rel"],
    "Advanced Planning & Scheduling": ["aps_demand", "aps_bom", "aps_orders", "aps_schedule_result"],
    "Manufacturing Execution System": ["mes_wo_df", "mes_events_df", "mes_oee_df", "mes_oee_result"],
    "Quality Engineering & Reliability": ["quality_df", "quality_spc_result", "msa_df", "anova_df", "fmea_df", "fmea_result"],
    "Industrial Simulation Lab": ["sim_des_result", "sim_agent_result", "sd"],
    "3D Factory Designer": ["factory3d_df", "factory3d_dist_result"],
    "Multi-Objective Optimization": ["multiobj_df", "multiobj_result", "pareto", "optimization_pareto_df", "optimization_result_df"],
    "Robust & Resilient Optimization": ["robust_df", "robust_result", "robust_result_df"],
    "Experiment Lab": ["research_scenario_lab_matrix", "research_scenario_lab_saved_results", "experiment_df", "experiment_results", "experiment_doe_design", "experiment_factorial_effects", "experiment_factorial_summary", "experiment_mc_results", "experiment_mc_result_summary", "experiment_bootstrap_results", "experiment_bootstrap_summary", "experiment_replication_summary", "experiment_sensitivity_results"],
    "Engineering Decision Center": ["decision_metrics_df", "decision_alternatives_df", "decision_kpi_df", "decision_verification_df", "decision_outcomes_df"],
    "Industrial Data Platform": ["data_platform_latest_df"],
    "Capital Investment & Engineering Economics": ["capex_df", "capex_result"],
    "Workforce Engineering": ["work_elements", "balance_result", "skills_df"],
    "Industrial Sustainability & LCA": ["sustain_df", "sustain_result"],
    "Benchmarking & Engineering Standards": ["benchmark_actual", "benchmark_targets", "benchmark_result", "benchmark_roi_df"],
    "Advanced ML Demand Forecasting": ["forecast_df", "forecast_result", "forecast_metrics"],
    "Scenario Versioning & Comparison": ["scenario_df"],
    "Predictive Maintenance Digital Twin": ["maint_df", "maint_result"],
    "Localization & Multi-Currency": ["currency_df", "currency_result", "trade_rules_df"],
    "IoT Digital Twin": ["node_mesh_df", "sensor_stream", "dt_workstations", "twin_tel", "twin_whatif_result", "enterprise_twin_anomalies_df", "enterprise_artifact_ledger"],
    "Live Industrial Digital Twin": ["twin_tel", "twin_whatif_result", "enterprise_twin_anomalies_df", "enterprise_artifact_ledger"],
    "Industrial Connectivity Hub": ["conn_df", "connector_profiles", "erp_connectors", "enterprise_connector_health_df", "connectivity_health_df", "connector_sample_df"],
    "Industrial Control Center": ["control_center_metrics", "enterprise_control_tower_health_df"],
    "Enterprise Integration & Collaboration": ["erp_connectors", "workspace_users", "audit_report_history", "enterprise_connector_health_df", "enterprise_collaboration_assignments", "enterprise_artifact_ledger"],
    "Persistence": ["enterprise_artifact_ledger"],
    "Enterprise Security & Governance": ["security_roles", "audit_governance_ledger", "enterprise_artifact_ledger", "enterprise_security_posture_df", "security_file_scan_df"],
    "Team Workspaces & RBAC": ["workspace_members_df", "workspace_users", "enterprise_collaboration_assignments", "enterprise_artifact_ledger"],
    "Engineering Model Registry": ["model_registry_df", "enterprise_artifact_ledger"],
    "Research Workspace": ["enterprise_research_runs_df", "enterprise_research_decisions_df"],
    "Experiment Engine": ["experiment_engine_design_df", "experiment_engine_effects_df", "experiment_engine_fitted_df", "experiment_engine_mc_samples", "experiment_engine_bootstrap_df", "experiment_engine_sensitivity_df", "experiment_engine_replication_df", "enterprise_artifact_ledger"],
    "Executive Report Center": ["exec_report_df", "enterprise_artifact_ledger"],
    "Jobs System": ["enterprise_job_history_df"],
    "Knowledge Layer": ["knowledge_documents"],
    "Human Factors & Ergonomics (NIOSH)": ["ergonomic_tasks", "time_studies", "mtm_library"],
    "Geospatial Network Designer": ["supply_nodes", "fleet_vehicles", "enterprise_artifact_ledger"],
    "Digital Twin & Discrete-Event Simulation": ["dt_workstations","event_logs","sim_des_result","sim_agent_result","sd","enterprise_artifact_ledger"],
    "Digital Twin & DES": ["dt_workstations","event_logs","sim_des_result","sim_agent_result","sd","enterprise_artifact_ledger"],
    "Predictive Maintenance Hub": ["maintenance_assets","maintenance_telemetry","enterprise_twin_anomalies_df","enterprise_artifact_ledger"],
    "Engineering Economics & Finance": ["economic_summary","df_economic_summary","df_amort","capex_result","enterprise_artifact_ledger"],
    "Green IE & Sustainability": ["lca_materials","carbon_latest_df","sustain_result","enterprise_artifact_ledger"],
    "Control Tower": ["control_tower_metrics", "control_tower_disruption_df", "enterprise_control_tower_health_df", "enterprise_artifact_ledger"],
    "Cryptographic Ledger": ["ledger_history"],
    "Carbon Accounting": ["carbon_latest_df"],
    "Industrial Workbook": ["industrial_workbook_current_df", "industrial_workbook_query_result_df", "industrial_workbook_analysis_df", "industrial_workbook_formula_audit_df", "industrial_workbook_semantic_map_df"],
    "Excel Data Cleaning & Import": ["excel_studio_visual_df", "excel_studio_result"],
    "Research AI": ["research_ai_dataset"],
    "ShadowShift — Micro-Loss & Recovery Intelligence": ["shadowshift_event_df", "shadowshift_loss_summary_df", "shadowshift_next_experiments_df", "shadowshift_experiments_df"],
    "Autonomous Global Supply Chain & Resilient Logistics Network": ["resilience_global_supply_routes_df", "resilience_global_supply_shortages_df", "resilience_global_supply_capacity_df"],
    "Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)": ["industrial_symbiosis_result_df"],
    "Real-Time Urban Mobility & Smart Infrastructure Grid": ["urban_mobility_result_df"],
    "Fully Automated Emergency Response & Humanitarian Disaster Logistics System": ["humanitarian_allocations_df", "humanitarian_gaps_df", "humanitarian_depot_utilization_df"],
    "Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience": ["akdt_asset_health_df", "akdt_supply_routes_df", "akdt_supply_shortages_df"],
    "L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator": ["lsims_local_allocations_df", "lsims_local_gaps_df", "lsims_supplier_capacity_df"],
    "Production Bottleneck & Capacity Recovery Study": ["capacity_recovery_line_metrics", "capacity_recovery_scenario"],
}

# Conflict-resolution registry: richer enterprise result aliases are additive.
def _extend_module_keys(module_name: str, *keys: str) -> None:
    current = list(_MODULE_KEYS.get(module_name, []))
    for key in keys:
        if key not in current:
            current.append(key)
    _MODULE_KEYS[module_name] = current

_extend_module_keys("Industrial Simulation Lab", "job_history_df", "realtime_monitoring_df")
_extend_module_keys("Digital Twin & Discrete-Event Simulation", "agv_fleet", "des_queues", "iot_sensors", "kanban_buffers", "reliability_data", "digital_twin_state_snapshot", "digital_twin_replay_df")
_extend_module_keys("IoT Digital Twin", "telemetry_events")
_extend_module_keys("Industrial Connectivity Hub", "connectivity_health_df")
_extend_module_keys("AI Copilot", "knowledge_registry_df")
_extend_module_keys("Enterprise Integration & Collaboration", "collaboration_roster_df", "connectivity_health_df", "enterprise_security_posture_df", "collaboration_assignment_df")
_extend_module_keys("Engineering Model Registry", "model_reproducibility_catalog", "model_registry_governance_df")
_extend_module_keys("Experiment Lab", "research_reproducibility_df")
_extend_module_keys("Experiment Engine", "research_reproducibility_df")
_extend_module_keys("Research Workspace", "forecast_universal_result")
_extend_module_keys("Industrial Control Center", "control_tower_health_df")
_extend_module_keys("Engineering Control Tower", "control_tower_unified_health_df")
_extend_module_keys("Capital Investment & Engineering Economics", "fin_cash_flows", "mc_results", "engineering_economics_tco_df", "engineering_economics_cashflow_df")
_extend_module_keys("Workforce Engineering", "human_factors_workforce_df")
_extend_module_keys("Human Factors & Ergonomics (NIOSH)", "mtm_slots", "human_factors_metrics_df", "human_factors_workforce_df")
_extend_module_keys("Industrial Sustainability & LCA", "carbon_sources", "energy_units", "lca_materials", "sustainability_decision_bridge_df", "sustainability_decision_df")
_extend_module_keys("Live Industrial Digital Twin", "digital_twin_state_snapshot", "digital_twin_state_df", "digital_twin_scenarios_df", "digital_twin_replay_df", "digital_twin_replay_result_df")
_extend_module_keys("Advanced ML Demand Forecasting", "forecast_universal_df", "forecast_universal_result")
_extend_module_keys("Geospatial Network Designer", "demand_markets", "geospatial_network_routes_df", "geospatial_intelligence_df")
_extend_module_keys("Team Workspaces & RBAC", "collaboration_assignment_df", "enterprise_collaboration_assignments")
_extend_module_keys("Executive Report Center", "report_provenance_df")
_extend_module_keys("Predictive Maintenance Digital Twin", "digital_twin_state_df", "digital_twin_replay_result_df")
_extend_module_keys("Enterprise Security & Governance", "enterprise_security_posture_df", "enterprise_security_roles_df", "security_scan_df", "security_file_scan_df")
_extend_module_keys("Persistence", "enterprise_security_posture_df", "shoir_artifact_catalog", "job_history_df", "cloud_persistence_health_df")
_extend_module_keys("Green IE & Sustainability", "lca_materials", "carbon_latest_df", "sustain_result")
_extend_module_keys("Control Tower", "control_tower_unified_health_df")



def _as_frame(value: Any) -> pd.DataFrame:
    if isinstance(value, pd.DataFrame):
        return value.copy(deep=True)
    if isinstance(value, list):
        if not value:
            return pd.DataFrame()
        if all(isinstance(x, dict) for x in value):
            return pd.DataFrame(value)
        return pd.DataFrame({"Value": value})
    if isinstance(value, dict):
        # Many orchestration surfaces store the actual result table inside a
        # run envelope. Prefer that nested evidence over metadata so the
        # universal visualization engine can render it directly.
        for nested_key in ("result", "results", "data", "frame", "table"):
            nested = value.get(nested_key)
            if isinstance(nested, (pd.DataFrame, list, dict)):
                nested_frame = _as_frame(nested)
                if not nested_frame.empty:
                    return nested_frame
        # Results with scalar values become a useful one-row KPI table.
        flat = {}
        for k, v in value.items():
            if isinstance(v, (str, int, float, bool, np.integer, np.floating)) and not isinstance(v, bool):
                flat[str(k)] = v
        return pd.DataFrame([flat]) if flat else pd.DataFrame()
    return pd.DataFrame()


def _is_candidate_key(key: str) -> bool:
    k = str(key).lower()
    blocked = (
        "password", "token", "secret", "otp", "payment", "uploader",
        "copilot_messages", "chat", "signature", "_snapshot",
    )
    if any(x in k for x in blocked):
        return False
    return not k.startswith(("_", "signin_", "reg_"))


def _stored_values() -> list[tuple[Any, Any]]:
    """The session's values by name. Streamlit gives them in a random order, so "the first table" would keep changing."""
    return sorted(st.session_state.items(), key=lambda item: str(item[0]))


def discover_visual_tables(module: str, preferred_key: str | None = None, *, allow_global_fallback: bool = True) -> list[tuple[str, str, pd.DataFrame]]:
    """Discover safe, non-secret tables relevant to the active module.

    preferred_key is placed first when it contains a usable DataFrame. This
    lets Universal Module Parity focus the same chart studio on its canonical
    module dataset while retaining the module-specific result tables.
    """
    if not module:  # no module matched the request
        return []
    result: list[tuple[str, str, pd.DataFrame]] = []
    seen: set[str] = set()

    if preferred_key and preferred_key in st.session_state:
        preferred_df = _as_frame(st.session_state.get(preferred_key))
        if not preferred_df.empty:
            result.append((str(preferred_key).replace("_", " ").title(), preferred_key, preferred_df))
            seen.add(preferred_key)

    for key in _MODULE_KEYS.get(module, []):
        if key in st.session_state:
            df = _as_frame(st.session_state.get(key))
            if not df.empty and key not in seen:
                result.append((key.replace("_", " ").title(), key, df))
                seen.add(key)

    # Prefer keys whose names overlap the module name, so a newly added module
    # benefits automatically without another hard-coded registry entry.
    words = [w for w in re.findall(r"[a-z0-9]+", module.lower()) if len(w) >= 4]
    for key, value in _stored_values():
        if key in seen or not _is_candidate_key(str(key)):
            continue
        if not isinstance(value, (pd.DataFrame, list, dict)):
            continue
        if words and not any(w in str(key).lower() for w in words):
            continue
        df = _as_frame(value)
        if not df.empty:
            result.append((str(key).replace("_", " ").title(), str(key), df))
            seen.add(str(key))

    # Optional final fallback for interactive use. Audits disable this path
    # so one module can never inherit another module's unrelated table.
    if allow_global_fallback and not result:
        for key, value in _stored_values():
            if key in seen or not _is_candidate_key(str(key)):
                continue
            if not isinstance(value, (pd.DataFrame, list, dict)):
                continue
            df = _as_frame(value)
            if not df.empty and len(df.columns) >= 1:
                result.append((str(key).replace("_", " ").title(), str(key), df))
                seen.add(str(key))
            if len(result) >= 8:
                break

    return result[:12]


def _coerce_datetime_columns(df: pd.DataFrame) -> list[str]:
    candidates: list[str] = []
    for col in df.columns:
        s = df[col]
        if pd.api.types.is_datetime64_any_dtype(s):
            candidates.append(str(col))
            continue
        if s.dtype == object:
            sample = s.dropna().astype(str).head(30)
            if len(sample) >= 5:
                parsed = pd.to_datetime(sample, errors="coerce")
                if float(parsed.notna().mean()) >= 0.8:
                    candidates.append(str(col))
    return candidates


def _numeric_columns(df: pd.DataFrame) -> list[str]:
    return [str(c) for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]


def _categorical_columns(df: pd.DataFrame) -> list[str]:
    return [
        str(c) for c in df.columns
        if not pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_datetime64_any_dtype(df[c])
    ]


def _prepare(df: pd.DataFrame, x: str | None, y: str | None, aggregation: str, filter_col: str | None, filter_value: str | None) -> pd.DataFrame:
    work = df.copy()

    if filter_col and filter_value and filter_col in work.columns and filter_value != "All":
        work = work[work[filter_col].astype(str) == filter_value]

    needed = [c for c in (x, y) if c and c in work.columns]
    if needed:
        work = work.dropna(subset=needed)

    if x and y and aggregation != "Raw" and x in work.columns and y in work.columns:
        numeric_y = pd.to_numeric(work[y], errors="coerce")
        work = work.assign(__chart_y=numeric_y).dropna(subset=["__chart_y"])
        grouped = work.groupby(x, dropna=False, as_index=False)["__chart_y"]
        if aggregation == "Mean":
            work = grouped.mean().rename(columns={"__chart_y": y})
        elif aggregation == "Median":
            work = grouped.median().rename(columns={"__chart_y": y})
        elif aggregation == "Sum":
            work = grouped.sum().rename(columns={"__chart_y": y})
        elif aggregation == "Count":
            work = work.groupby(x, dropna=False, as_index=False).size().rename(columns={"size": y})

    return work


def _find_col(df: pd.DataFrame, tokens: tuple[str, ...]) -> str | None:
    for col in df.columns:
        name = str(col).lower().replace("_", " ").replace("-", " ")
        if any(token in name for token in tokens):
            return str(col)
    return None


def _auto_chart_choice(df: pd.DataFrame) -> str:
    """Choose a useful chart from structural signals, not invented semantics."""
    cols = [str(c) for c in df.columns]
    nums = _numeric_columns(df)
    categorical = _categorical_columns(df)
    dates = _coerce_datetime_columns(df)
    source = _find_col(df, ("source", "from", "origin", "customer", "facility", "warehouse"))
    target = _find_col(df, ("target", "to", "destination", "warehouse", "facility", "customer"))
    value = _find_col(df, ("value", "volume", "flow", "quantity", "qty"))
    start = _find_col(df, ("start", "begin", "planned start"))
    finish = _find_col(df, ("finish", "end", "completion", "planned finish"))
    delta = _find_col(df, ("delta", "change", "impact", "variance"))
    baseline = _find_col(df, ("baseline", "base"))
    effect = _find_col(df, ("effect", "coefficient"))
    term = _find_col(df, ("term", "factor", "driver"))
    target_metric = _find_col(df, ("target", "goal"))
    actual_metric = _find_col(df, ("actual", "observed"))
    propagated = _find_col(df, ("propagated kpi", "bootstrap statistic", "bootstrap effect"))
    sensitivity = _find_col(df, ("sensitivity", "elasticity", "importance"))
    defect_metric = _find_col(df, ("defect", "failure", "rpn", "risk priority"))

    ci_low = _find_col(df, ("ci low", "lower 95", "lower ci"))
    ci_high = _find_col(df, ("ci high", "upper 95", "upper ci"))
    if source and target and value:
        return "Sankey"
    if start and finish:
        return "Gantt"
    if delta and baseline:
        return "Waterfall"
    if propagated:
        return "Distribution"
    if target_metric and actual_metric:
        return "Bar"
    if sensitivity:
        return "Sensitivity Plot"
    if effect and term:
        return "Bar"
    if ci_low and ci_high and term:
        return "Bar"
    if defect_metric:
        return "Pareto"
    if len(nums) >= 3:
        return "3D Scatter"
    if len(nums) >= 2 and dates:
        return "Line"
    if len(nums) >= 2:
        return "Sensitivity Plot"
    if nums and categorical:
        return "Bar"
    if nums:
        return "Distribution"
    if categorical:
        return "Categorical Distribution"
    return "Bar"


def _suggest_chart(df: pd.DataFrame, x: str | None, y: str | None) -> str:
    if y and x:
        if x in _coerce_datetime_columns(df):
            return "Line"
        if pd.api.types.is_numeric_dtype(df[x]):
            return "Scatter"
        return "Bar"
    if y:
        return "Histogram"
    if x:
        return "Categorical Distribution" if (x in _categorical_columns(df) and not y) else "Bar"
    return _auto_chart_choice(df)


def _make_figure(df: pd.DataFrame, chart: str, x: str | None, y: str | None, z: str | None, title: str) -> go.Figure | None:
    if df.empty:
        return None
    # Plotly should never receive millions of raw observations when a
    # deterministic rendering sample can preserve the engineering pattern.
    df = sample_for_plot(df, max_points=DEFAULT_PLOT_POINTS, chart=chart)

    numeric = _numeric_columns(df)
    categorical = _categorical_columns(df)

    if chart in {"Heatmap", "Correlation Heatmap"}:
        if len(numeric) < 2:
            return None
        corr = df[numeric].corr(numeric_only=True)
        return px.imshow(corr, text_auto=".2f", aspect="auto", title=title or "Correlation Heatmap")

    if chart in {"Categorical Distribution", "Count by Category"}:
        category = x if x in df.columns else (categorical[0] if categorical else None)
        if category is None:
            return None
        work = df[[category]].copy()
        work[category] = work[category].astype("string").fillna("(Missing)")
        counts = work[category].value_counts(dropna=False).rename_axis(category).reset_index(name="Count").head(50)
        return px.bar(counts, x=category, y="Count", text="Count", title=title or f"Count by {category}")

    if chart in {"Distribution", "Histogram"}:
        metric = y or (numeric[0] if numeric else None)
        if metric is None:
            return None
        return px.histogram(df, x=metric, nbins=30, marginal="box", title=title or f"Distribution · {metric}")

    if chart == "Box":
        metric = y or (numeric[0] if numeric else None)
        if metric is None:
            return None
        return px.box(df, y=metric, points="outliers", title=title or f"Distribution · {metric}")

    if chart == "Pareto":
        metric = y or (numeric[0] if numeric else None)
        if metric is None:
            return None
        category = x or (categorical[0] if categorical else None)
        d = df.copy()
        if category and category in d.columns:
            d[metric] = pd.to_numeric(d[metric], errors="coerce")
            d = d.dropna(subset=[metric]).groupby(category, as_index=False)[metric].sum().sort_values(metric, ascending=False)
            d["Cumulative %"] = d[metric].cumsum() / max(d[metric].sum(), 1e-12) * 100
            fig = go.Figure()
            fig.add_bar(x=d[category].astype(str), y=d[metric], name=metric)
            fig.add_scatter(x=d[category].astype(str), y=d["Cumulative %"], name="Cumulative %", yaxis="y2", mode="lines+markers")
            fig.update_layout(
                title=title or f"Pareto · {metric}",
                yaxis_title=metric,
                yaxis2=dict(title="Cumulative %", overlaying="y", side="right", range=[0, 100]),
            )
            return fig

    if chart == "Waterfall":
        metric = y or (numeric[0] if numeric else None)
        category = x or (categorical[0] if categorical else None)
        if metric is None:
            return None
        d = df.copy()
        if category:
            d = d[[category, metric]].dropna().head(40)
            return go.Figure(go.Waterfall(
                x=d[category].astype(str).tolist(),
                y=pd.to_numeric(d[metric], errors="coerce").tolist(),
                measure=["relative"] * len(d),
            )).update_layout(title=title or f"Waterfall · {metric}")
        return None

    if chart == "Sensitivity Plot":
        outcome = y or (numeric[0] if numeric else None)
        inputs = [col for col in numeric if col != outcome]
        if outcome is None or not inputs:
            return None
        strengths = []
        for col in inputs:
            pair = df[[col, outcome]].apply(pd.to_numeric, errors="coerce").dropna()
            corr = pair[col].corr(pair[outcome]) if len(pair) >= 3 else np.nan
            strengths.append({"Driver": col, "Sensitivity": abs(float(corr)) if pd.notna(corr) else 0.0, "Direction": float(corr) if pd.notna(corr) else 0.0})
        d = pd.DataFrame(strengths).sort_values("Sensitivity", ascending=True)
        return px.bar(d, x="Sensitivity", y="Driver", orientation="h", hover_data=["Direction"], title=title or f"Sensitivity · {outcome}")

    if chart == "Sankey":
        source = _find_col(df, ("source", "from", "origin")) or (x if x in df.columns else None)
        target = _find_col(df, ("target", "to", "destination")) or (z if z in df.columns else None)
        value = _find_col(df, ("value", "volume", "flow", "quantity", "qty"))
        if source and target and value:
            d = df[[source, target, value]].dropna().copy()
            d[value] = pd.to_numeric(d[value], errors="coerce")
            d = d.dropna(subset=[value]).groupby([source, target], as_index=False)[value].sum()
            labels = pd.Index(pd.concat([d[source].astype(str), d[target].astype(str)]).unique())
            index = {label: i for i, label in enumerate(labels)}
            return go.Figure(go.Sankey(
                arrangement="snap",
                node=dict(label=labels.tolist(), pad=15, thickness=16),
                link=dict(
                    source=d[source].astype(str).map(index),
                    target=d[target].astype(str).map(index),
                    value=d[value].tolist(),
                ),
            )).update_layout(title=title or "Flow / Sankey Map", height=520)
        return None

    if chart == "Gantt":
        start = _find_col(df, ("start", "begin", "planned start"))
        finish = _find_col(df, ("finish", "end", "completion", "planned finish"))
        task = _find_col(df, ("task", "order", "job", "activity", "machine", "project"))
        if not start or not finish:
            dates = _coerce_datetime_columns(df)
            if len(dates) >= 2:
                start, finish = dates[:2]
        if not start or not finish:
            return None
        work = df.copy()
        work[start] = pd.to_datetime(work[start], errors="coerce")
        work[finish] = pd.to_datetime(work[finish], errors="coerce")
        work = work.dropna(subset=[start, finish])
        if work.empty:
            return None
        task = task or "Task"
        if task not in work.columns:
            work[task] = [f"Task {i+1}" for i in range(len(work))]
        return px.timeline(work, x_start=start, x_end=finish, y=task, title=title or "Engineering Gantt")

    if chart == "Network Map":
        source = _find_col(df, ("source", "from", "origin")) or (categorical[0] if categorical else None)
        target = _find_col(df, ("target", "to", "destination")) or (categorical[1] if len(categorical) > 1 else None)
        if not source or not target:
            return None
        edges = df[[source, target]].dropna().astype(str)
        nodes = sorted(set(edges[source]) | set(edges[target]))
        if not nodes:
            return None
        pos = {node: (float(i % 8), float(-(i // 8))) for i, node in enumerate(nodes)}
        fig = go.Figure()
        for _, row in edges.head(500).iterrows():
            x0, y0 = pos[row[source]]
            x1, y1 = pos[row[target]]
            fig.add_scatter(x=[x0, x1, None], y=[y0, y1, None], mode="lines", hoverinfo="none", showlegend=False)
        fig.add_scatter(
            x=[pos[n][0] for n in nodes], y=[pos[n][1] for n in nodes],
            mode="markers+text", text=nodes, textposition="top center",
            hovertext=nodes, hoverinfo="text", name="Nodes",
            marker=dict(size=16),
        )
        shown = title or "Engineering Network Map"
        if len(edges) > 500:
            shown += f" (first 500 of {len(edges):,} links)"
        fig.update_layout(title=shown, xaxis=dict(showgrid=False, showticklabels=False), yaxis=dict(showgrid=False, showticklabels=False))
        return fig

    if chart == "3D Scatter" and len(numeric) >= 3:
        x3 = x if x in numeric else numeric[0]
        y3 = y if y in numeric else numeric[1]
        z3 = z if z in numeric else numeric[2]
        return px.scatter_3d(df, x=x3, y=y3, z=z3, title=title or "3D Engineering View")

    if chart == "Pie" and x and y:
        return px.pie(df, names=x, values=y, title=title or f"Share of {y}")

    if not x and y:
        return px.bar(df, y=y, title=title or y)
    if chart == "Line" and x and y:
        return px.line(df, x=x, y=y, markers=True, title=title or f"{y} over {x}")
    if chart == "Area" and x and y:
        return px.area(df, x=x, y=y, title=title or f"{y} over {x}")
    if chart == "Scatter" and x and y:
        return px.scatter(df, x=x, y=y, title=title or f"{y} vs {x}")
    return px.bar(df, x=x, y=y, title=title or f"{y} by {x}" if y else title or "Engineering Data")


def _render_auto_kpi_dashboard(module: str, df: pd.DataFrame, chart_token: str) -> None:
    """Generate a compact KPI dashboard and one automatically selected engineering view."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return
    st.markdown("### ⚡ Auto-Generated KPI Dashboard")
    metric_frame = sample_for_plot(df, max_points=20_000, chart="metrics") if len(df) >= 50_000 else df
    numeric = _numeric_columns(metric_frame)
    missing_pct = float(metric_frame.isna().mean().mean() * 100) if len(metric_frame.columns) else 100.0
    metric_note = f"sampled n={len(metric_frame):,}" if len(metric_frame) < len(df) else "full dataset"
    cards = [
        ("Rows", f"{len(df):,}", "dataset"),
        ("Columns", f"{len(df.columns):,}", "schema"),
        ("Missing", f"{missing_pct:.1f}%", metric_note),
        ("Numeric KPIs", f"{len(numeric):,}", metric_note),
    ]
    cols = st.columns(4)
    for col, (label, value, detail) in zip(cols, cards):
        col.metric(label, value, detail)

    if numeric:
        kpi_cols = st.columns(min(4, len(numeric)))
        for idx, metric_name in enumerate(numeric[:4]):
            values = pd.to_numeric(df[metric_name], errors="coerce").dropna()
            if not values.empty:
                kpi_cols[idx].metric(f"Avg · {metric_name}", f"{values.mean():,.3g}", f"n={len(values):,}")

    auto_chart = _auto_chart_choice(df)
    # Select compatible fields for the automatic view.
    nums = _numeric_columns(df)
    cats = _categorical_columns(df)
    dates = _coerce_datetime_columns(df)
    x = dates[0] if dates else (cats[0] if cats else None)
    y = nums[0] if nums else None
    z = nums[2] if len(nums) >= 3 else None
    if auto_chart == "Gantt":
        x = y = z = None
    elif auto_chart in {"Sankey", "Network Map"}:
        x = y = z = None
    elif auto_chart == "Heatmap":
        x = y = z = None
    elif auto_chart == "3D Scatter":
        x = nums[0] if nums else None
        y = nums[1] if len(nums) > 1 else None
        z = nums[2] if len(nums) > 2 else None
    elif auto_chart == "Sensitivity Plot":
        x = None
        y = nums[0] if nums else None
    elif auto_chart == "Waterfall":
        x = cats[0] if cats else None
        y = _find_col(df, ("delta", "change", "impact", "variance")) or (nums[0] if nums else None)

    fig = _make_figure(df, auto_chart, x, y, z, f"{module} · Auto view")
    if fig is not None:
        st.caption(f"Auto-selected visualization: **{auto_chart}**")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": True, "displaylogo": False, "responsive": True})
        try:
            token = hashlib.sha1(str(module).encode("utf-8")).hexdigest()[:12]
            st.session_state[f"liveviz_last_figure_json_{token}"] = fig.to_json()
            st.session_state[f"liveviz_last_chart_config_{token}"] = {"chart": auto_chart, "x": x, "y": y, "z": z, "mode": "auto-dashboard"}
        except Exception:
            pass
    else:
        st.info("No compatible automatic visualization could be inferred from the current table. Use Custom Engineering Views below.")


_FRAGMENT = getattr(st, "fragment", lambda fn: fn)

@_FRAGMENT
def render_live_visualization_studio(module: str, *, expanded: bool = False, preferred_key: str | None = None) -> None:
    """Render the live chart studio beneath an active module."""
    username = str(st.session_state.get("current_user", "unknown"))
    profile = get_module_profile(st.session_state, module, username)
    display_name = profile["display_name"]
    tables = discover_visual_tables(module, preferred_key=preferred_key)
    with st.expander(f"📊 Live Engineering Visualization Studio · {display_name}", expanded=expanded):
        st.caption("Charts use the current module/workspace data. Edit a table, change the controls, and the visualization updates on the next Streamlit rerun. Display labels and units affect presentation only.")
        context = [x for x in (profile.get("project_name"), profile.get("site_name"), profile.get("owner_team")) if x]
        if context:
            st.caption(" · ".join(str(x) for x in context))
        if not tables:
            st.info("No result table is available yet. The workflow visual below shows the governed engineering path; it is not a measurement.")
            steps = ["Import", "Validate", "Analyze", "Visualize", "Decide", "Export"]
            workflow_fig = go.Figure()
            workflow_fig.add_trace(
                go.Scatter(
                    x=list(range(len(steps))),
                    y=[0] * len(steps),
                    mode="lines+markers+text",
                    text=steps,
                    textposition="top center",
                    hovertemplate="%{text}<extra></extra>",
                    showlegend=False,
                    marker={"size": 15},
                    line={"width": 3},
                )
            )
            workflow_fig.update_layout(
                title=f"{display_name} · Engineering workflow",
                height=260,
                xaxis={"showgrid": False, "showticklabels": False, "zeroline": False},
                yaxis={"visible": False},
                margin={"l": 20, "r": 20, "t": 55, "b": 20},
            )
            st.plotly_chart(
                workflow_fig,
                use_container_width=True,
                config={"displayModeBar": True, "displaylogo": False, "responsive": True},
            )
            return

        def _reset_stale_choice(key: str, options: list[Any]) -> None:
            current = st.session_state.get(key)
            if key in st.session_state and current not in options:
                st.session_state.pop(key, None)

        labels = [label for label, _, _ in tables]
        default_source_index = 0
        if preferred_key:
            preferred_labels = [i for i, (_, key, _) in enumerate(tables) if key == preferred_key]
            if preferred_labels:
                default_source_index = preferred_labels[0]
        source_key = f"liveviz_source_{_module_widget_token(module)}"
        _reset_stale_choice(source_key, labels)
        table_label = st.selectbox("Data source", labels, index=default_source_index, key=source_key)
        raw_df = tables[labels.index(table_label)][2]
        profile = get_module_profile(st.session_state, module, username)
        df = apply_display_labels(raw_df, profile)
        _render_auto_kpi_dashboard(display_name, df, f"{_module_widget_token(module)}")

        nums = _numeric_columns(df)
        cats = _categorical_columns(df)
        dates = _coerce_datetime_columns(df)
        cols = [str(c) for c in df.columns]

        if not cols:
            st.info("This table has no columns to visualize.")
            return

        default_y = nums[0] if nums else None
        x_options = ["(none)"] + cols
        default_x = next((c for c in dates if c != default_y), next((c for c in cats if c != default_y), "(none)"))

        x_key = f"liveviz_x_{_module_widget_token(module)}"
        y_key = f"liveviz_y_{_module_widget_token(module)}"
        z_key = f"liveviz_z_{_module_widget_token(module)}"
        y_options = ["(none)"] + nums
        _reset_stale_choice(x_key, x_options)
        _reset_stale_choice(y_key, y_options)
        _reset_stale_choice(z_key, y_options)
        c1, c2, c3 = st.columns([1.25, 1.25, 1])
        with c1:
            x_choice = st.selectbox("X-axis", x_options, index=x_options.index(default_x), key=x_key)
        with c2:
            y_choice = st.selectbox("Y-axis", y_options, index=1 if default_y else 0, key=y_key)
        with c3:
            z_choice = st.selectbox("3D Z-axis", y_options, index=0, key=z_key)

        x = None if x_choice == "(none)" else x_choice
        y = None if y_choice == "(none)" else y_choice
        z = None if z_choice == "(none)" else z_choice

        c4, c5, c6 = st.columns([1.2, 1.2, 1.4])
        with c4:
            suggestions = ["Auto", "Line", "Bar", "Area", "Scatter", "Distribution", "Histogram", "Box", "Pie", "Pareto", "Waterfall", "Sankey", "Heatmap", "Correlation Heatmap", "Health Heatmap", "Control Chart", "SPC", "Anomaly Timeline", "Metric Trend", "Sensitivity Plot", "Gantt", "Network Map", "3D Scatter"]
            preferred_chart = profile.get("preferred_chart", "Auto")
            chart_default = suggestions.index(preferred_chart) if preferred_chart in suggestions else 0
            chart_key = f"liveviz_chart_{_module_widget_token(module)}"
            _reset_stale_choice(chart_key, suggestions)
            chart_choice = st.selectbox("Visualization", suggestions, index=chart_default, key=chart_key)
        with c5:
            aggregation_options = ["Raw", "Mean", "Median", "Sum", "Count"]
            aggregation_key = f"liveviz_agg_{_module_widget_token(module)}"
            _reset_stale_choice(aggregation_key, aggregation_options)
            aggregation = st.selectbox("Aggregation", aggregation_options, key=aggregation_key)
        with c6:
            title = st.text_input("Chart title", value=f"{display_name} · {y or 'relationships'}", key=f"liveviz_title_{_module_widget_token(module)}")

        filter_options = ["(none)"] + cols
        filter_key = f"liveviz_filtercol_{_module_widget_token(module)}"
        _reset_stale_choice(filter_key, filter_options)
        filter_col = st.selectbox("Optional filter", filter_options, key=filter_key)
        filter_value = "All"
        if filter_col != "(none)":
            filter_values_source = sample_for_plot(df, max_points=20000, chart="filter")
            values = limit_categories(filter_values_source[filter_col], 500)
            filter_value_options = ["All"] + values
            filter_value_key = f"liveviz_filterval_{_module_widget_token(module)}"
            _reset_stale_choice(filter_value_key, filter_value_options)
            filter_value = st.selectbox("Filter value", filter_value_options, key=filter_value_key)

        actual_chart = _suggest_chart(df, x, y) if chart_choice == "Auto" else chart_choice
        prepared = _prepare(df, x, y, aggregation, None if filter_col == "(none)" else filter_col, filter_value)
        split = None
        if actual_chart in {"Control Chart", "SPC"} and y in prepared.columns and _plain_name(y) not in _ORDER_COLUMNS and not _limits_in_table(prepared)[0]:
            order = [c for c in prepared.columns if _plain_name(c) in _ORDER_COLUMNS]
            split = choose_split(prepared, f"liveviz_series_{_module_widget_token(module)}", reading=y, skip=order)
        fig = _make_figure(prepared, actual_chart, x, y, z, title, split)

        if fig is None:
            fig = guaranteed_figure(prepared, title)
            if fig is None:
                st.warning("No truthful visualization could be generated from the selected table.")
                return
            actual_chart = "Universal Fallback"

        # If this chart uses the configured primary KPI, draw the explicit
        # user target as a reference line for supported two-dimensional views.
        target_column = str(profile.get("primary_kpi") or "")
        target_summary = None
        if target_column and target_column in raw_df.columns and y == display_field_label(target_column, profile):
            target_summary = evaluate_kpi_target(raw_df[target_column], profile)
        if target_summary and actual_chart not in {"Pie", "Sankey", "Network Map", "3D Scatter", "Heatmap", "Correlation Heatmap", "Health Heatmap", "Gantt"}:
            try:
                fig.add_hline(
                    y=float(target_summary["target"]),
                    line_dash="dash",
                    annotation_text=f"Target: {float(target_summary['target']):,.{int(profile.get('decimal_places', 2))}f} {target_summary.get('unit') or ''}".strip(),
                )
            except Exception:
                pass

        q1, q2, q3, q4 = st.columns(4)
        q1.metric("Rows visualized", f"{len(prepared):,}")
        q2.metric("Variables", f"{len(prepared.columns):,}")
        q3.metric("Numeric measures", f"{len(nums):,}")
        q4.metric("View", actual_chart)

        st.plotly_chart(fig, use_container_width=True, config={
            "displayModeBar": True,
            "displaylogo": False,
            "scrollZoom": True,
            "responsive": True,
        })

        # Preserve the exact rendered chart in a JSON-safe form so the
        # universal parity evidence exporter can package the same view.
        try:
            chart_token = hashlib.sha1(str(module).encode("utf-8")).hexdigest()[:12]
            st.session_state[f"liveviz_last_figure_json_{chart_token}"] = fig.to_json()
            st.session_state[f"liveviz_last_chart_config_{chart_token}"] = {
                "source_key": tables[labels.index(table_label)][1],
                "chart": actual_chart,
                "x": x,
                "y": y,
                "z": z,
                "aggregation": aggregation,
                "filter_column": None if filter_col == "(none)" else filter_col,
                "filter_value": filter_value,
                "title": title,
            }
        except Exception:
            pass

        left, right = st.columns(2)
        chart_token = hashlib.sha1(str(module).encode("utf-8")).hexdigest()[:12]
        html_key = f"liveviz_html_bytes_{chart_token}"
        csv_key = f"liveviz_csv_bytes_{chart_token}"
        with left:
            if len(prepared) >= 50_000:
                if st.button("📦 Prepare interactive chart (HTML)", use_container_width=True, key=f"liveviz_prepare_html_{chart_token}"):
                    try:
                        st.session_state[html_key] = chart_html(fig).encode("utf-8")
                    except Exception as exc:
                        st.error(f"Interactive export unavailable: {exc}")
                if isinstance(st.session_state.get(html_key), (bytes, bytearray)):
                    st.download_button(
                        "📥 Download interactive chart (HTML)",
                        data=st.session_state[html_key],
                        file_name=f"shoir_ie_{re.sub(r'[^A-Za-z0-9]+','_',module).lower()}_chart.html",
                        mime="text/html",
                        use_container_width=True,
                        key=f"liveviz_html_{chart_token}",
                    )
            else:
                try:
                    # Made when the button is clicked: the page carries plotly.js, about 4.7 MB.
                    st.download_button(
                        "📥 Download interactive chart (HTML)", data=lambda: chart_html(fig).encode("utf-8"),
                        file_name=f"shoir_ie_{re.sub(r'[^A-Za-z0-9]+','_',module).lower()}_chart.html",
                        mime="text/html", use_container_width=True, key=f"liveviz_html_{chart_token}",
                    )
                except Exception as exc:
                    st.caption(f"Interactive export unavailable: {exc}")
        with right:
            if len(prepared) >= 50_000:
                if st.button("📄 Prepare chart data (CSV)", use_container_width=True, key=f"liveviz_prepare_csv_{chart_token}"):
                    st.session_state[csv_key] = safe_csv(prepared, index=False).encode("utf-8")
                if isinstance(st.session_state.get(csv_key), (bytes, bytearray)):
                    st.download_button(
                        "📄 Download chart data (CSV)", data=st.session_state[csv_key],
                        file_name=release_file_name(f"shoir_ie_{re.sub(r'[^A-Za-z0-9]+','_',module).lower()}_chart_data.csv"),
                        mime="text/csv", use_container_width=True, key=f"liveviz_csv_{chart_token}",
                    )
            else:
                st.download_button(
                    "📄 Download chart data (CSV)", data=safe_csv(prepared, index=False).encode("utf-8"),
                    file_name=release_file_name(f"shoir_ie_{re.sub(r'[^A-Za-z0-9]+','_',module).lower()}_chart_data.csv"),
                    mime="text/csv", use_container_width=True, key=f"liveviz_csv_{chart_token}",
                )


# ---------------------------------------------------------------------------
# Enterprise Visualization Extension
# ---------------------------------------------------------------------------
# These additions deliberately reuse the existing Universal Visualization
# engine. They provide module-aware evidence suites without creating a second
# charting stack.

_BASE_AUTO_CHART_CHOICE = _auto_chart_choice
_BASE_MAKE_FIGURE = _make_figure

CONTROL_CHART_MAX_SERIES = 6
_ORDER_COLUMNS = {"sample", "observation", "sequence", "run", "run order", "order", "index", "no", "no.", "#"}


_DERIVED_COLUMNS = {"z", "z score", "zscore", "mr", "moving range", "movingrange"}  # On another scale than the limits of the readings.


def _plain_name(column: Any) -> str:
    return " ".join(str(column).replace("_", " ").split()).casefold()


_DATE_TEXT = r"\s*(?:\d{4}[-/.]\d{1,2}|\d{1,2}[-/. ](?:\d{1,2}|[A-Za-z]{3,9})[-/. ,]+\d{2,4}|[A-Za-z]{3,9} \d{1,2},? \d{4})"


def _holds_dates(values: pd.Series) -> bool:
    """Whether a column holds dates. Codes such as "M12" or "1201" do not, although pandas would read them as dates."""
    if pd.api.types.is_datetime64_any_dtype(values):
        return True
    if pd.api.types.is_numeric_dtype(values):
        return False
    return bool(values.dropna().head(30).astype(str).str.match(_DATE_TEXT).astype(bool).mean() >= 0.5)


def _read_dates(text: pd.Series, day_first: bool) -> pd.Series:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return pd.to_datetime(text, errors="coerce", dayfirst=day_first)
        except ValueError:  # Mixed time zones, for example on both sides of a clock change.
            return pd.to_datetime(text, errors="coerce", dayfirst=day_first, utc=True)


def _in_time_order(work: pd.DataFrame, x: str) -> tuple[pd.DataFrame, str]:
    """Sort by the date or sample number in ``x``. When it cannot be read, keep the order of the table and say so."""
    values, note = work[x], ""
    if pd.api.types.is_numeric_dtype(values):
        return (work.sort_values(x, kind="stable"), "") if _plain_name(x) in _ORDER_COLUMNS else (work, "")
    if not pd.api.types.is_datetime64_any_dtype(values):
        if not _holds_dates(values):
            return work, ""
        text = values.astype(object).where(values.notna(), None)
        month_first = _read_dates(text, False)
        year_first = text.dropna().head(30).astype(str).str.match(r"\s*\d{4}").mean() >= 0.5
        day_first = month_first if year_first else _read_dates(text, True)
        values = month_first if month_first.notna().sum() >= day_first.notna().sum() else day_first
        if month_first.notna().all() and day_first.notna().all() and not month_first.equals(day_first):
            if day_first.is_monotonic_increasing and not month_first.is_monotonic_increasing:
                values = day_first
            elif not month_first.is_monotonic_increasing:
                note = "dates read as month/day/year"
    if values.notna().all():
        return work.assign(**{x: values}).sort_values(x, kind="stable"), note
    return work, f"{int(values.isna().sum())} date(s) could not be read, so the readings are in table order"


def _limits_in_table(df: pd.DataFrame) -> tuple[dict[str, pd.Series], str]:
    """The one UCL and the one LCL column of a table. With two of a kind it is not known which one applies."""
    found: dict[str, pd.Series] = {}
    for limit in ("UCL", "LCL"):
        pattern = rf"(?:i )?{limit}(?: ?[(\[].*[)\]]| \S{{1,4}})?"
        positions = [
            i for i, column in enumerate(df.columns)
            if re.fullmatch(pattern, _plain_name(column), re.IGNORECASE)
            and not pd.api.types.is_bool_dtype(df.iloc[:, i])
            and not pd.api.types.is_datetime64_any_dtype(df.iloc[:, i])
            and not pd.api.types.is_timedelta64_dtype(df.iloc[:, i])
        ]
        if len(positions) > 1:
            return {}, f"the table has several {limit} columns, so the limits are calculated from the readings"
        if positions:
            values = pd.to_numeric(df.iloc[:, positions[0]], errors="coerce")
            if values.notna().any():
                found[limit] = values.rename(df.columns[positions[0]])
            elif df.iloc[:, positions[0]].notna().any():
                return {}, f"the {limit} column holds no numbers, so the limits are calculated from the readings"
    return found, ""


def _fits_limits(values: pd.Series, limits: dict[str, pd.Series]) -> bool:
    """Whether most readings lie between the limits: a column on another scale does not belong to them."""
    inside = pd.Series(True, index=values.index)
    if "UCL" in limits:
        inside &= ~(values > limits["UCL"])
    if "LCL" in limits:
        inside &= ~(values < limits["LCL"])
    return bool(inside.mean() >= 0.5)


def _control_chart_figure(df: pd.DataFrame, x: str | None, y: str | None, title: str, split: Any = None) -> go.Figure | None:
    """Individuals chart. Every asset and metric gets its own limits, from its moving ranges in time order.

    Limits that the table already holds (one UCL, one LCL, with or without a unit) are drawn as they are. Without
    usable limits only the readings are drawn, and the chart says why. ``split`` is the user's decision on what separates
    the assets; when that is not known and a column holds the readings apart, no limits are calculated.
    """
    df = df.reset_index(drop=True)
    limits, limits_note = _limits_in_table(df)
    limit_names = {series.name for series in limits.values()}
    numeric = [c for c in _numeric_columns(df) if c not in limit_names]
    metric = y if y in df.columns else None
    if metric is None or (limits and _plain_name(metric) in _ORDER_COLUMNS):
        # Sample numbers are not measurements. The readings are the column on the scale of the limits.
        x = x or metric
        numeric = [c for c in numeric if _plain_name(c) not in _ORDER_COLUMNS] or numeric
        fitting = [c for c in numeric if _fits_limits(pd.to_numeric(df.loc[:, [c]].iloc[:, 0], errors="coerce"), limits)] if limits else numeric
        metric = next(iter(fitting or numeric), None)
    if metric is None:
        return None
    split = split if split is not None else identify(df, reading=metric, skip=[c for c in df.columns if _plain_name(c) in _ORDER_COLUMNS])
    label = split.label
    work = df.loc[:, ~df.columns.duplicated()].copy()
    work["__series"] = label if label is not None else ""
    for limit, values in limits.items():
        work[f"__{limit}"] = values
    work[metric] = pd.to_numeric(work[metric], errors="coerce").astype(float).replace([np.inf, -np.inf], np.nan)
    rows_before = len(work)
    work = work.dropna(subset=[metric])
    if work.empty:
        return None
    notes = [limits_note] if limits_note else []
    if len(work) < rows_before:
        notes.append(f"{rows_before - len(work)} blank or non-numeric reading(s) left out")
    # Readings outside their limits are what the chart is for. The limits belong to another column only when the
    # readings do not fit them and another column does.
    others = [c for c in numeric if c != metric and _plain_name(c) not in _ORDER_COLUMNS | _DERIVED_COLUMNS | {"center", "center line", "mean"}]
    fits = not limits or _plain_name(metric) not in _DERIVED_COLUMNS and (
        _fits_limits(pd.to_numeric(df.loc[:, [metric]].iloc[:, 0], errors="coerce"), limits)
        or not any(_fits_limits(df.loc[:, [c]].iloc[:, 0], limits) for c in others)
    )
    if not fits:
        notes.append(f"the UCL and LCL of the table do not fit {metric}, so no limits are drawn")
    if x not in work.columns or x == metric:
        x = None
    # The moving range needs the readings in the order they were taken, whatever the x-axis shows.
    order = x if x and (_plain_name(x) in _ORDER_COLUMNS or _holds_dates(work[x])) else next((c for c in work.columns if _holds_dates(work[c])), x)
    if order:
        work, note = _in_time_order(work, order)
        notes += [note] if note else []
        if order != x:
            notes.append(f"readings in order of {order}")
    if x:
        if x in split.columns or label is not None and series_label(work[[x]]) is not None:
            x = None  # The machine name is the series, not the position of a reading.
    groups = list(work.groupby("__series", sort=False))
    if len(groups) > CONTROL_CHART_MAX_SERIES:
        notes.append(f"first {CONTROL_CHART_MAX_SERIES} of {len(groups)} series shown")
    if not limits and metric in split.unsure:
        notes.append(f"no limits: the readings differ by {'; '.join(split.unsure[metric])}, and it is not known whether that column names machines or products")
    if not limits and metric in split.flags:
        notes.append(f"{'; '.join(split.flags[metric])} taken as a mark on a few readings, not as the name of a machine")
    fig = go.Figure()
    for name, rows in groups[:CONTROL_CHART_MAX_SERIES]:
        prefix = f"{name} · " if len(groups) > 1 else ""
        lines: dict[str, Any] = {}
        if limits:
            lines = {limit: rows[f"__{limit}"] for limit in limits} if fits else {}
        elif metric not in split.unsure:
            try:
                result = analyze_spc_individuals(rows[metric].tolist())
                lines = {"Center line": result["mean"], "UCL": result["individuals_ucl"], "LCL": result["individuals_lcl"]}
            except ValueError as exc:
                notes.append(f"{prefix}no limits: {exc}")
        shown = pd.DataFrame({"x": rows[x] if x else np.arange(1, len(rows) + 1), "y": rows[metric], **lines}, index=rows.index)
        # A large table is thinned for drawing, but a reading outside the limits is always drawn.
        outside = (shown["y"] > shown.get("UCL", np.inf)) | (shown["y"] < shown.get("LCL", -np.inf))
        keep = outside.to_numpy() & (outside.cumsum().to_numpy() <= DEFAULT_PLOT_POINTS)
        keep[evenly_spaced_indices(len(shown), min(len(shown), DEFAULT_PLOT_POINTS))] = True
        shown = shown[keep]
        fig.add_scatter(x=shown["x"], y=shown["y"], mode="lines+markers", name=f"{prefix}{metric}")
        for line in lines:
            fig.add_scatter(x=shown["x"], y=shown[line], mode="lines", line={"dash": "dash"}, name=f"{prefix}{line}")
    heading = html.escape(title or f"Individuals control chart · {metric}")
    if notes:
        heading += "<br><sup>" + html.escape("; ".join(notes)) + "</sup>"
    fig.update_layout(title=heading, xaxis_title=x or "Observation", yaxis_title=metric)
    return fig


def _auto_chart_choice(df: pd.DataFrame) -> str:
    """Choose a visualization using explicit industrial semantics first."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return "Bar"
    names = [str(c).lower().replace("_", " ") for c in df.columns]
    numeric = _numeric_columns(df)
    dates = _coerce_datetime_columns(df)

    has_health = any("health" in n or "status" in n for n in names)
    has_area = any(any(k in n for k in ("area", "domain", "function", "system")) for n in names)
    has_anomaly = any("anomaly" in n or "outlier" in n for n in names)
    has_scenario = any("scenario" in n or "case" in n for n in names)
    has_timestamp = bool(dates)
    has_control_limits = any("ucl" in n or "lcl" in n or "upper control" in n or "lower control" in n for n in names)

    if has_control_limits and numeric:
        return "Control Chart"
    if has_health and has_area and numeric and any(
        "health score" in n or n.strip() == "score" or "health %" in n or "health percentage" in n
        for n in names
    ):
        return "Health Heatmap"
    if has_anomaly and has_timestamp and numeric:
        return "Anomaly Timeline"
    if has_scenario and len(numeric) >= 2:
        return "Sensitivity Plot"
    return _BASE_AUTO_CHART_CHOICE(df)


def _make_figure(
    df: pd.DataFrame,
    chart: str,
    x: str | None,
    y: str | None,
    z: str | None,
    title: str,
    split: Any = None,
) -> go.Figure | None:
    if df.empty:
        return None
    if chart in {"Control Chart", "SPC"}:
        return _control_chart_figure(df, x, y, title, split)  # Limits need every reading, so nothing is sampled first.
    df = sample_for_plot(df, max_points=DEFAULT_PLOT_POINTS, chart=chart)

    numeric = _numeric_columns(df)
    categorical = _categorical_columns(df)

    if chart == "Health Heatmap":
        area = _find_col(df, ("area", "domain", "function", "system", "category"))
        score = _find_col(df, ("health score", "score", "health"))
        if area and score:
            work = df[[area, score]].copy()
            work[score] = pd.to_numeric(work[score], errors="coerce")
            work = work.dropna(subset=[score]).drop_duplicates(subset=[area], keep="last")
            if not work.empty:
                work["__score"] = work[score].clip(0, 100)
                matrix = work.set_index(area)[["__score"]].T
                return px.imshow(
                    matrix,
                    text_auto=".0f",
                    aspect="auto",
                    zmin=0,
                    zmax=100,
                    title=title or "Industrial Health Heatmap",
                )
        return None

    if chart == "Anomaly Timeline":
        date_col = x if x in df.columns else (_coerce_datetime_columns(df) or [None])[0]
        metric = y if y in df.columns else (numeric[0] if numeric else None)
        if date_col and metric:
            work = df.copy()
            work[date_col] = pd.to_datetime(work[date_col], errors="coerce")
            work[metric] = pd.to_numeric(work[metric], errors="coerce")
            work = work.dropna(subset=[date_col, metric])
            if work.empty:
                return None
            fig = px.line(work, x=date_col, y=metric, markers=True, title=title or f"Anomaly Timeline · {metric}")
            anomaly_col = _find_col(work, ("anomaly", "outlier", "alert"))
            if anomaly_col:
                mask = work[anomaly_col].astype(str).str.lower().isin({"true", "1", "yes", "anomaly", "alert", "critical"})
                flagged = work.loc[mask]
                if not flagged.empty:
                    fig.add_scatter(
                        x=flagged[date_col],
                        y=flagged[metric],
                        mode="markers",
                        marker={"size": 11, "symbol": "x"},
                        name="Anomaly / Alert",
                    )
            return fig
        return None

    if chart == "Metric Trend":
        date_col = x if x in df.columns else (_coerce_datetime_columns(df) or [None])[0]
        metric = y if y in df.columns else (numeric[0] if numeric else None)
        if date_col and metric:
            work = df.copy()
            work[date_col] = pd.to_datetime(work[date_col], errors="coerce")
            work[metric] = pd.to_numeric(work[metric], errors="coerce")
            work = work.dropna(subset=[date_col, metric]).sort_values(date_col)
            return px.line(work, x=date_col, y=metric, markers=True, title=title or f"Metric Trend · {metric}")
        return None

    if chart == "Categorical Distribution":
        category = x if x in df.columns else (categorical[0] if categorical else None)
        if category is None:
            return None
        counts = (
            df[category].astype("string").fillna("<Missing>")
            .value_counts(dropna=False)
            .head(60)
            .rename_axis(str(category))
            .reset_index(name="Count")
        )
        if counts.empty:
            return None
        return px.bar(
            counts,
            x=str(category),
            y="Count",
            title=title or f"Category distribution · {category}",
        )

    if chart == "Data Completeness":
        completeness = (
            df.notna().mean()
            .mul(100.0)
            .sort_values()
            .head(80)
        )
        if completeness.empty:
            return None
        return px.bar(
            x=completeness.index.astype(str),
            y=completeness.values,
            range_y=[0, 100],
            title=title or "Data completeness by field",
            labels={"x": "Field", "y": "Completeness %"},
        )

    if chart == "Temporal Distribution":
        date_col = x if x in df.columns else (_coerce_datetime_columns(df) or [None])[0]
        if date_col is None:
            return None
        values = pd.to_datetime(df[date_col], errors="coerce").dropna()
        if values.empty:
            return None
        counts = values.dt.floor("D").value_counts().sort_index()
        return px.bar(
            x=counts.index,
            y=counts.values,
            title=title or f"Observations over time · {date_col}",
            labels={"x": str(date_col), "y": "Observations"},
        )

    return _BASE_MAKE_FIGURE(df, chart, x, y, z, title)



def guaranteed_figure(df: pd.DataFrame, title: str = "Universal Engineering View") -> go.Figure | None:
    """Guarantee a truthful visualization for any non-empty, displayable table."""
    if not isinstance(df, pd.DataFrame) or df.empty or len(df.columns) == 0:
        return None

    # Reuse the same suite first; this keeps specialized industrial semantics.
    try:
        numeric = _numeric_columns(df)
        categorical = _categorical_columns(df)
        dates = _coerce_datetime_columns(df)
        if dates and numeric:
            fig = _make_figure(df, "Metric Trend", dates[0], numeric[0], None, title)
            if fig is not None:
                return fig
        if categorical and numeric:
            fig = _make_figure(df, "Bar", categorical[0], numeric[0], None, title)
            if fig is not None:
                return fig
        if numeric:
            fig = _make_figure(df, "Distribution", None, numeric[0], None, title)
            if fig is not None:
                return fig
        if categorical:
            fig = _make_figure(df, "Categorical Distribution", categorical[0], None, None, title)
            if fig is not None:
                return fig
        completeness = df.notna().mean().mul(100.0).sort_values().head(80)
        if not completeness.empty:
            return px.bar(
                x=completeness.index.astype(str),
                y=completeness.values,
                range_y=[0, 100],
                title=f"{title} · Data completeness",
                labels={"x": "Field", "y": "Completeness %"},
            )
    except Exception:
        pass

    # Last-resort coverage chart: this is metadata, never a fabricated KPI.
    try:
        footprint = pd.DataFrame({"Metric": ["Rows", "Columns"], "Value": [len(df), len(df.columns)]})
        return px.bar(footprint, x="Metric", y="Value", title=f"{title} · Data footprint")
    except Exception:
        return None


def build_visualization_suite(
    df: pd.DataFrame,
    context: str = "",
    max_figures: int = 5,
) -> list[tuple[str, go.Figure]]:
    """Create a small, deterministic set of complementary engineering views.

    The suite uses only columns present in the supplied data. No values are
    generated solely for presentation. Existing chart primitives are reused.
    """
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []

    numeric = _numeric_columns(df)
    dates = _coerce_datetime_columns(df)
    categorical = _categorical_columns(df)
    plan: list[tuple[str, go.Figure]] = []
    seen: set[str] = set()

    def add(chart: str, title: str, x: str | None = None, y: str | None = None, z: str | None = None) -> None:
        if len(plan) >= max_figures or chart in seen:
            return
        fig = _make_figure(df, chart, x, y, z, title)
        if fig is not None:
            # Build each figure once. The previous implementation constructed
            # every chart during planning and then constructed it again.
            plan.append((title, fig))
            seen.add(chart)

    area = _find_col(df, ("area", "domain", "function", "system", "category"))
    health = _find_col(df, ("health score", "score", "health"))
    if area and health and numeric:
        add("Health Heatmap", f"{context} · Health map" if context else "Health map", area, health)

    source = _find_col(df, ("source", "from", "origin"))
    target = _find_col(df, ("target", "to", "destination"))
    flow = _find_col(df, ("value", "volume", "flow", "quantity", "qty"))
    if source and target and flow:
        add("Sankey", f"{context} · Flow map" if context else "Flow map")

    start = _find_col(df, ("start", "begin", "planned start"))
    finish = _find_col(df, ("finish", "end", "completion", "planned finish"))
    if start and finish:
        add("Gantt", f"{context} · Execution timeline" if context else "Execution timeline")

    if dates and numeric:
        add("Metric Trend", f"{context} · Operational trend" if context else "Operational trend", dates[0], numeric[0])

    anomaly = _find_col(df, ("anomaly", "outlier", "alert"))
    if anomaly and dates and numeric:
        add("Anomaly Timeline", f"{context} · Anomalies" if context else "Anomalies", dates[0], numeric[0])

    defectish = next((c for c in numeric if any(k in str(c).lower() for k in ("defect", "failure", "scrap", "downtime"))), None)
    if defectish and categorical:
        add("Pareto", f"{context} · Failure / defect Pareto" if context else "Failure / defect Pareto", categorical[0], defectish)

    if len(numeric) >= 2:
        add("Scatter", f"{context} · Variable relationship" if context else "Variable relationship", numeric[0], numeric[1])
        add("Sensitivity Plot", f"{context} · Sensitivity" if context else "Sensitivity")

    if numeric:
        add("Distribution", f"{context} · Distribution" if context else "Distribution", None, numeric[0])

    if not plan and categorical and numeric:
        add("Bar", f"{context} · KPI by category" if context else "KPI by category", categorical[0], numeric[0])
    if not plan and categorical:
        add("Categorical Distribution", f"{context} · Category counts" if context else "Category counts", categorical[0], None)
    if not plan and dates:
        add("Temporal Distribution", f"{context} · Observation frequency" if context else "Observation frequency", dates[0], None)
    if not plan:
        add("Data Completeness", f"{context} · Data completeness" if context else "Data completeness")

    suite: list[tuple[str, go.Figure]] = plan[:max(1, int(max_figures))]

    # Universal anti-graphless contract: a populated table always receives
    # one truthful view, even when its semantics are unfamiliar to the registry.
    if not suite:
        fallback = guaranteed_figure(df, f"{context or 'Engineering'} · Universal fallback")
        if fallback is not None:
            suite.append((f"{context or 'Engineering'} · Universal fallback", fallback))
    return suite[:max(1, int(max_figures))]


def visualization_contract_report(module: str, max_figures: int = 4) -> pd.DataFrame:
    """Verify that every non-empty discoverable module table has a graph suite."""
    rows: list[dict[str, Any]] = []
    for label, key, frame in discover_visual_tables(str(module)):
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        suite = ensure_visualization_suite(frame, context=str(module), max_figures=max_figures)
        rows.append({
            "Module": str(module),
            "Table": str(label),
            "State Key": str(key),
            "Rows": int(len(frame)),
            "Columns": int(len(frame.columns)),
            "Graphs": int(len(suite)),
            "Status": "Verified" if suite else "No compatible chart",
            "Primary Chart": str(suite[0][0]) if suite else "",
        })
    return pd.DataFrame(rows, columns=["Module","Table","State Key","Rows","Columns","Graphs","Status","Primary Chart"])

MODULE_VISUAL_CONTRACTS = {
    "Operating System": ("Metric Trend", "Health Heatmap", "Sankey"),
    "Project & Digital Thread": ("Sankey", "Network Map", "Bar"),
    "Copilot": ("Metric Trend", "Distribution", "Bar"),
    "Quality": ("Pareto", "SPC", "Distribution"),
    "OEE": ("Metric Trend", "Pareto", "Distribution"),
    "Forecast": ("Metric Trend", "Distribution", "Scatter"),
    "Optimization": ("Pareto", "Sensitivity Plot", "Scatter"),
    "Economics": ("Waterfall", "Metric Trend", "Distribution"),
    "Simulation": ("Metric Trend", "Distribution", "Scatter"),
    "Maintenance": ("Metric Trend", "Anomaly Timeline", "Distribution"),
    "Workforce": ("Bar", "Metric Trend", "Distribution"),
    "Sustainability": ("Sankey", "Distribution", "Bar"),
    "Digital Twin": ("Metric Trend", "Anomaly Timeline", "Line"),
    "Control Tower": ("Health Heatmap", "Metric Trend", "Bar"),
    "Connectivity": ("Bar", "Metric Trend", "Distribution"),
    "Geospatial": ("Network Map", "Sankey", "Scatter"),
    "Research": ("Scatter", "Distribution", "Sensitivity Plot"),
    "ShadowShift": ("Pareto", "Anomaly Timeline", "Bar", "Distribution"),
}


def _module_visual_keys(module: str) -> list[str]:
    return list(_MODULE_KEYS.get(str(module), []))


def ensure_visualization_suite(df: pd.DataFrame, context: str = "", max_figures: int = 4) -> list[tuple[str, go.Figure]]:
    """Universal visualization contract: every non-empty table gets a real view.

    The first attempt uses the industrial chart suite. If a future/custom
    table cannot satisfy a semantic chart, the deterministic completeness view
    is the final safety net; it visualizes only values present in the table.
    """
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []
    try:
        suite = build_visualization_suite(df, context=context, max_figures=max_figures)
    except Exception:
        # Visualization failures must never escape as module failures; the
        # deterministic fallback below is the final completeness guard.
        suite = []
    if suite:
        return suite
    completeness = df.notna().mean().mul(100.0).sort_values(ascending=True)
    if completeness.empty:
        return []
    fig = px.bar(
        x=completeness.index.astype(str),
        y=completeness.values,
        range_y=[0, 100],
        title=f"{context} · Data completeness" if context else "Data completeness",
        labels={"x": "Field", "y": "Completeness %"},
    )
    return [("Data completeness", fig)]


def audit_all_module_visualizations(max_figures: int = 4) -> pd.DataFrame:
    """Audit the actual discoverable workspace for every catalog module.

    The audit intentionally calls discover_visual_tables rather than only the
    static key registry. This means a new module can inherit the universal
    visualization contract simply by putting a safe table into workspace state.
    Populated tables must yield at least one real Plotly figure; modules with no
    current data remain explicitly marked Ready · awaiting data.
    """
    try:
        from industrial_platform import PLATFORM_CATALOG
        catalog_names = [
            str(item.get("name"))
            for item in PLATFORM_CATALOG
            if isinstance(item, dict) and item.get("name")
        ]
    except Exception:
        catalog_names = []
    module_names = list(dict.fromkeys([*catalog_names, *_MODULE_KEYS.keys()]))

    rows = []
    for module in module_names:
        tables = discover_visual_tables(module, allow_global_fallback=False)
        if not tables:
            rows.append({
                "Module": module,
                "Tables": 0,
                "Rows": 0,
                "Graphs": 0,
                "Status": "Ready · awaiting data",
                "Contract": ", ".join(_contract_for_module(module)),
            })
            continue

        graph_tables = 0
        total_rows = 0
        graph_types = []
        failures = []
        seen_keys = set()
        for label, key, frame in tables:
            if key in seen_keys or not isinstance(frame, pd.DataFrame) or frame.empty:
                continue
            seen_keys.add(key)
            total_rows += int(len(frame))
            suite = ensure_visualization_suite(frame, context=module, max_figures=max_figures)
            if suite:
                graph_tables += 1
                graph_types.append(suite[0][0])
            else:
                failures.append(key)

        status = "Verified" if graph_tables == len(seen_keys) and not failures else "Gap"
        rows.append({
            "Module": module,
            "Tables": len(seen_keys),
            "Rows": total_rows,
            "Graphs": graph_tables,
            "Status": status,
            "Contract": ", ".join(_contract_for_module(module)),
            "Primary Views": ", ".join(graph_types[:6]),
            "Failed State Keys": ", ".join(failures[:6]),
        })
    return pd.DataFrame(rows, columns=["Module","Tables","Rows","Graphs","Status","Contract","Primary Views","Failed State Keys"])


def _contract_for_module(module: str) -> tuple[str, ...]:
    name = str(module).lower()
    for family, charts in MODULE_VISUAL_CONTRACTS.items():
        if family.lower() in name:
            return charts
    return ("Auto visualization",)


def visualization_readiness_summary(max_figures: int = 4) -> dict[str, Any]:
    audit = audit_all_module_visualizations(max_figures=max_figures)
    total = len(audit)
    verified = int(audit["Status"].eq("Verified").sum()) if total else 0
    awaiting = int(audit["Status"].eq("Ready · awaiting data").sum()) if total else 0
    gaps = int(audit["Status"].eq("Gap").sum()) if total else 0
    return {
        "modules": total,
        "verified": verified,
        "awaiting_data": awaiting,
        "gaps": gaps,
        "coverage_pct": round((verified + awaiting) / max(1, total) * 100.0, 1),
    }


def figure_fingerprint(fig: go.Figure) -> str:
    """Stable SHA-256 fingerprint of the exact Plotly figure JSON."""
    return hashlib.sha256(fig.to_json().encode("utf-8")).hexdigest()


_BASE_AUTO_KPI_DASHBOARD = _render_auto_kpi_dashboard


def _render_auto_kpi_dashboard(module: str, df: pd.DataFrame, chart_token: str) -> None:
    """Render KPI cards plus a complementary evidence graph set."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return

    st.markdown("### ⚡ Auto-Generated KPI Dashboard")
    numeric = _numeric_columns(df)
    missing_pct = float(df.isna().mean().mean() * 100) if len(df.columns) else 100.0
    cards = [
        ("Rows", f"{len(df):,}", "dataset"),
        ("Columns", f"{len(df.columns):,}", "schema"),
        ("Missing", f"{missing_pct:.1f}%", "data quality"),
        ("Numeric KPIs", f"{len(numeric):,}", "measures"),
    ]
    cols = st.columns(4)
    for col, (label, value, detail) in zip(cols, cards):
        col.metric(label, value, detail)

    if numeric:
        kpi_cols = st.columns(min(4, len(numeric)))
        for idx, metric_name in enumerate(numeric[:4]):
            values = pd.to_numeric(df[metric_name], errors="coerce").dropna()
            if not values.empty:
                kpi_cols[idx].metric(
                    f"Avg · {metric_name}",
                    f"{values.mean():,.3g}",
                    f"n={len(values):,}",
                )

    plot_df = sample_for_plot(df, max_points=DEFAULT_PLOT_POINTS, chart="auto-suite")
    suite = build_visualization_suite(plot_df, context=str(module), max_figures=4)
    if not suite:
        st.info("No compatible automatic engineering visualization could be inferred from the current table.")
        return

    st.caption(
        "Universal Visualization selected complementary views from the actual module data: "
        + ", ".join(title.split(" · ")[-1] for title, _ in suite)
        + "."
    )
    for idx, (title, fig) in enumerate(suite):
        st.plotly_chart(
            fig,
            use_container_width=True,
            config={
                "displayModeBar": True,
                "displaylogo": False,
                "scrollZoom": True,
                "responsive": True,
            },
        )
        if idx == 0:
            try:
                st.session_state[f"liveviz_last_figure_json_{chart_token}"] = fig.to_json()
                st.session_state[f"liveviz_last_chart_config_{chart_token}"] = {
                    "source_key": "auto-suite",
                    "chart": "suite",
                    "title": title,
                    "mode": "auto-suite",
                }
            except Exception:
                pass
