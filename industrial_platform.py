"""Shoir-IE Industrial Platform Suite.

Additive, production-oriented services for the unified industrial decision platform:
digital thread, APS/MRP, MES, quality/reliability, simulation, 3D layout,
connectivity, multi-objective/robust optimization, registry/experiments,
economics, workforce, sustainability, validation, benchmarking, decision center,
and enterprise governance.

The module functions are deterministic where possible, persist important metadata,
and return explicit diagnostics rather than inventing data.
"""
from __future__ import annotations
import io, json, math, os, re, sqlite3, hashlib, heapq, time, html
from shoir_sqlite import ClosingSQLiteConnection
from datetime import datetime, timedelta, timezone
from itertools import product
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from industrial_experience import (
    render_experience_shell, render_blank_module_studio, create_decision,
    transition_decision, save_decision_spec, load_decision_spec,
    decision_approval_history,
)
from shoir_enterprise_services import record_workspace_artifact
from shoir_forecasting import engineering_forecast, infer_forecast_target, FORECAST_TARGETS
from shoir_optimization import (
    solve_linear_program, solve_quadratic_program, solve_robust_linear_program,
    solve_stochastic_linear_program, pareto_weight_sweep,
)
from shoir_engine_studio import (
    render_experiment_engine, render_forecasting_studio,
    render_optimization_studio, render_decision_center_studio,
)
from shoir_investor_demo import render_investor_control_center
from shoir_workspace_rbac import list_workspace_members, save_workspace_members, WORKSPACE_ROLES
from shoir_excel_entitlements import excel_intelligence_allowed, excel_intelligence_entitlement_config, excel_intelligence_minimum_tier

PLATFORM_CATALOG = [
    {"tier":"Starter","category":"AI & Automation","name":"Excel Data Cleaning & Import",
     "when":"Turn raw Excel/CSV exports into structured, traceable and presentation-ready engineering workbooks.",
     "example":"Upload a messy multi-sheet workbook and receive CLEAN working sheets, a START HERE map, quality checks, data dictionary, cleaning audit and hidden RAW archives."},
    {"tier":"Research Pack","category":"Research AI","name":"Research AI",
     "when":"Use a research-focused assistant for protocols, hypotheses, statistical planning, reproducibility, peer-review preparation and editable research deliverables.",
     "example":"Save separate study briefs, inspect data and evidence gaps, then build editable abstract/paper drafts, a poster, a timed oral deck, a panel Q&A guide and a readiness audit without inventing results or citations."},

    {"tier":"Starter","category":"Core Platform","name":"Industrial Workbook","when":"Work with engineering data in an editable Excel-like workspace that connects formulas, analysis, templates and the Digital Thread.","example":"Import an existing workbook, edit cells, calculate engineering formulas, clean data, analyze results and send the evidence into Shoir-IE workflows."},
    {"tier":"Enterprise","category":"Platform","name":"Industrial Operating System","when":"Unified KPI, method, scenario, process, model-health, improvement and decision-verification workspace.","example":"Connect engineering analysis outputs through one governed decision layer with reusable templates and exports."},
    {"tier":"Enterprise","category":"Project & Traceability","name":"Global Project & Digital Thread","when":"Connect datasets, assets, processes, KPIs, models, experiments, decisions and outcomes across the entire Shoir-IE workspace.","example":"Trace a KPI from its source dataset and asset through the model and experiment that informed a decision, then track the verified outcome."},
    {"tier":"Starter","category":"Core Platform","name":"Engineering Validation Center","when":"Validate tables, model assumptions, units, ranges and result health before acting.","example":"Upload an engineering table and receive a data-quality, feasibility and reproducibility checklist."},
    {"tier":"Mid-Tier Pro","category":"Industrial Model","name":"Industrial Data Model & Digital Thread","when":"Keep products, customers, suppliers, facilities, machines, people, materials, routes and orders linked.","example":"Change a facility or machine attribute once and trace the affected planning records."},
    {"tier":"Professional","category":"Planning","name":"Advanced Planning & Scheduling","when":"Create finite-capacity schedules that respect machines, labor, setup time, material availability and due dates.","example":"Schedule rush orders around maintenance downtime without overbooking a machine."},
    {"tier":"Professional","category":"Quality","name":"Quality Engineering & Reliability","when":"Run statistical quality, measurement, FMEA and reliability analysis from one workspace.","example":"Combine SPC, Cp/Cpk, Gage R&R, DOE, ANOVA and Weibull analysis for a process study."},
    {"tier":"Professional","category":"Economics","name":"Capital Investment & Engineering Economics","when":"Compare industrial investments using NPV, IRR, payback and sensitivity.","example":"Compare automation CAPEX against labor, maintenance and energy savings."},
    {"tier":"Professional","category":"Workforce","name":"Workforce Engineering","when":"Design staffing, takt, balance, shifts, skills and ergonomic workloads.","example":"Balance work elements to takt and identify understaffed stations."},
    {"tier":"Professional","category":"Sustainability","name":"Industrial Sustainability & LCA","when":"Evaluate energy, water, waste and lifecycle emissions alongside cost and service.","example":"Compare process alternatives on carbon, water, waste and operating cost."},
    {"tier":"Professional","category":"Benchmarking","name":"Benchmarking & Engineering Standards","when":"Compare configurable KPIs against your chosen benchmark sources and dates.","example":"Compare OEE, OTIF, inventory turns and energy per unit against configured targets."},
    {"tier":"Enterprise","category":"Manufacturing","name":"Manufacturing Execution System","when":"Connect work orders, dispatch, actual production, downtime, quality, WIP and genealogy.","example":"Track a work order from dispatch through production confirmation and quality release."},
    {"tier":"Enterprise","category":"Simulation","name":"Industrial Simulation Lab","when":"Test DES, agent-based and system-dynamics scenarios before changing the real operation.","example":"Compare queue throughput under one versus two packing stations with confidence intervals."},
    {"tier":"Enterprise","category":"Facilities","name":"3D Factory Designer","when":"Model equipment, people, storage, flow, travel distance and facility geometry visually.","example":"Place machines in 3D, review travel paths and feed the same layout into simulation."},
    {"tier":"Enterprise","category":"Connectivity","name":"Industrial Connectivity Hub","when":"Manage and test REST, SQL, MQTT and OPC-UA connector profiles.","example":"Test a plant endpoint, record sync health and keep credentials out of analytics logs."},
    {"tier":"Enterprise","category":"Optimization","name":"Multi-Objective Optimization","when":"Trade off cost, service, carbon, risk, inventory, lead time and capacity together.","example":"Explore the Pareto frontier between logistics cost and carbon."},
    {"tier":"Enterprise","category":"Optimization","name":"Robust & Resilient Optimization","when":"Evaluate decisions against demand, lead-time, supplier, energy and capacity uncertainty.","example":"Compare nominal capacity with the probability of meeting demand across thousands of shocks."},
    {"tier":"Enterprise","category":"Governance","name":"Engineering Model Registry","when":"Version models, parameters, data hashes, assumptions, solvers and results for reproducibility.","example":"Reproduce a planning study six months later from its registered snapshot."},
    {"tier":"Enterprise","category":"Experimentation","name":"Experiment Lab","when":"Run many controlled scenarios and compare cost, service, risk, inventory, carbon and capacity.","example":"Batch-test baseline, demand surge, supplier outage and capacity-expansion cases."},
    {"tier":"Enterprise","category":"Research & Experimentation","name":"Experiment Engine","when":"Design randomized DOE, factorial experiments, replications, bootstrap studies, Monte Carlo uncertainty propagation, effect sizes and sensitivity analyses.","example":"Generate a reproducible factorial study, quantify effects, propagate uncertainty and export statistical evidence."},
    {"tier":"Enterprise","category":"Control","name":"Industrial Control Center","when":"See demand, inventory, production, supplier, transport, machine, quality, carbon, risk and finance health together.","example":"Click a red issue and jump into the module responsible for the underlying KPI."},
    {"tier":"Enterprise","category":"Operations Intelligence","name":"ShadowShift — Micro-Loss & Recovery Intelligence","when":"Capture interruption and recovery separately, map observed micro-losses, rank evidence gaps and register the next low-cost experiment.","example":"Log a blocked assembly cycle, quantify recorded recovery burden, compare stations, register a testable hypothesis and export an evidence-hashed study without presenting modelled exposure as verified savings."},
    {"tier":"Enterprise","category":"Decisions","name":"Engineering Decision Center","when":"Turn model results into auditable decisions with assumptions, deltas, uncertainty and approvals.","example":"Create an approval-ready decision card from a network optimization run."},
    {"tier":"Enterprise","category":"Data Platform","name":"Industrial Data Platform","when":"Ingest, profile, hash, catalog and prepare operational datasets for downstream modules.","example":"Upload a multi-sheet workbook, validate schema and register a reusable dataset."},
    {"tier":"Enterprise","category":"Resource Intelligence","name":"Industrial Resource Intelligence","when":"Build facility resource passports, screen resource losses, qualify resource compatibility, optimize constrained exchanges and model supply disruptions with explicit provenance and human safety gates.","example":"Industrial Resource Intelligence & Resilience System (IEIT): resource efficiency, resource recovery, industrial symbiosis, waste heat recovery, water reuse, industrial resource exchange, network optimization and industrial cluster resilience. Results remain limited to entered evidence; no live suppliers, physical infrastructure or verified savings are assumed."},
    {"tier":"Enterprise Plus","category":"AI","name":"Advanced Engineering Copilot","when":"Orchestrate multi-step engineering workflows with preview, approval and tool execution.","example":"Clean a workbook, forecast demand, test risk, compare scenarios and prepare a report after one approval."},
    {"tier":"Enterprise Plus","category":"Digital Twin","name":"Live Industrial Digital Twin","when":"Maintain a common live state for assets, telemetry, production and planning.","example":"Combine telemetry and production events into a current machine and line state."},
    {"tier":"Enterprise","category":"AI & Forecasting","name":"Advanced ML Demand Forecasting","when":"Forecast SKU demand using history plus seasonality and optional promotions, weather and macroeconomic variables.","example":"Train a transparent regression forecast with external drivers and export the forecast and uncertainty."},
    {"tier":"Mid-Tier Pro","category":"Scenario Management","name":"Scenario Versioning & Comparison","when":"Save named baseline and alternative configurations and compare their KPI deltas.","example":"Compare Baseline Q3 Logistics with High-Tariff Expansion side by side."},
    {"tier":"Enterprise","category":"Collaboration","name":"Team Workspaces & RBAC","when":"Share industrial projects with planners, engineers, managers and viewers using explicit permissions.","example":"Give planners edit rights while managers can approve decisions and viewers remain read-only."},
    {"tier":"Enterprise","category":"Reporting","name":"Executive Report Center","when":"Turn solver tables and charts into board-ready PDF and PowerPoint packages.","example":"Export a scenario comparison with KPIs, charts, assumptions and decision notes."},
    {"tier":"Enterprise Plus","category":"Maintenance","name":"Predictive Maintenance Digital Twin","when":"Use telemetry trends or labeled failures to estimate maintenance risk and remaining-useful-life proxies.","example":"Score assets from vibration, temperature and runtime data and schedule inspection candidates."},
    {"tier":"Mid-Tier Pro","category":"Global Operations","name":"Localization & Multi-Currency","when":"Normalize financial values across currencies and maintain configurable regional trade-compliance rules.","example":"Convert facility costs to a reporting currency and flag routes requiring a compliance rule review."},
    {"tier":"Enterprise Plus","category":"Security","name":"Enterprise Security & Governance","when":"Manage policy, audit, API access, retention, workspace isolation and identity configuration.","example":"Review security posture, role assignments and auditable configuration changes."},

    {"tier":"Enterprise","category":"Supply Chain Resilience","name":"Autonomous Global Supply Chain & Resilient Logistics Network","when":"Stress-test multi-supplier logistics networks against capacity loss, supplier risk, lead-time variation, carbon trade-offs and demand shocks.","example":"Edit suppliers and demand nodes, simulate an interruption, compare modeled allocations, visible shortage and Monte Carlo service distributions."},
    {"tier":"Enterprise","category":"Circular Manufacturing","name":"Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)","when":"Quantify material, water and heat recovery across an industrial site using editable process streams and reuse demand.","example":"Compare circularity and residual waste under different capture efficiencies, reuse demand and user-entered utility values."},
    {"tier":"Enterprise","category":"Urban Systems","name":"Real-Time Urban Mobility & Smart Infrastructure Grid","when":"Explore aggregated urban demand, road/transit capacity, signal efficiency, delay and emissions proxies.","example":"Edit synthetic junction data, test peak demand and review modeled road and transit capacity trade-offs."},
    {"tier":"Enterprise","category":"Humanitarian Logistics","name":"Fully Automated Emergency Response & Humanitarian Disaster Logistics System","when":"Model relief-stock allocation against aggregated humanitarian demand, urgency, depot capacity and disruption uncertainty.","example":"Test demand spikes and depot outages to reveal modeled aid coverage and shortages; local coordination remains authoritative."},
    {"tier":"Enterprise Plus","category":"Industrial Digital Twin","name":"Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience","when":"Stress-test an industrial digital-twin concept using synthetic asset telemetry, alternate capacity and edge-buffering assumptions.","example":"Simulate asset health and supplier disruption in an industrial sandbox. No live routing or controller access is performed."},
    {"tier":"Enterprise","category":"Local Manufacturing Capability","name":"L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator","when":"Map aggregated domestic manufacturing and repair capacity for generic industrial spare-part families and localization research.","example":"Compare local capacity, lead time, qualification confidence and monthly industrial demand to find capability gaps."},
    {"tier":"Mid-Tier Pro","category":"Production","name":"Production Bottleneck & Capacity Recovery Study",
     "when":"Find candidate production constraints from validated line data and quantify a transparent downtime-recovery what-if without replacing your MES or ERP.",
     "example":"Import production-event CSV rows, validate planned time, downtime, ideal cycle, total output and good output, compare line OEE, then export calculated baseline metrics and clearly labeled simulated recovery estimates with input/result hashes."},
]

TIER_FEATURES = {
    "Starter": ["Engineering Validation Center", "Excel Data Cleaning & Import", "AI Copilot"],
    "Mid-Tier Pro": [
        "Industrial Data Model & Digital Thread",
        "Engineering Validation Center",
        "Excel Data Cleaning & Import",
        "Carbon Accounting",
        "MEIO Matrix",
        "Fleet Routing",
        "Production Planning & Control (PPC)",
    ],
    "Professional": [
        "Industrial Data Model & Digital Thread","Advanced Planning & Scheduling","Quality Engineering & Reliability",
        "Capital Investment & Engineering Economics","Workforce Engineering","Industrial Sustainability & LCA",
        "Benchmarking & Engineering Standards","Engineering Validation Center","Excel Data Cleaning & Import",
        "Carbon Accounting",
    ],
    "Enterprise": [
        "Autonomous Global Supply Chain & Resilient Logistics Network",
        "Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)",
        "Real-Time Urban Mobility & Smart Infrastructure Grid",
        "Fully Automated Emergency Response & Humanitarian Disaster Logistics System",
        "L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator",
        "Industrial Operating System",
        "Manufacturing Execution System","Industrial Simulation Lab","3D Factory Designer",
        "Industrial Connectivity Hub","Multi-Objective Optimization","Robust & Resilient Optimization",
        "Engineering Model Registry","Experiment Lab","Experiment Engine","Industrial Control Center","Engineering Decision Center",
        "Industrial Data Platform","Industrial Resource Intelligence","ShadowShift — Micro-Loss & Recovery Intelligence","Advanced Planning & Scheduling","Quality Engineering & Reliability",
        "Capital Investment & Engineering Economics","Workforce Engineering","Industrial Sustainability & LCA",
        "Benchmarking & Engineering Standards","Industrial Data Model & Digital Thread",
        "AI Copilot","Monte Carlo Sim","Sensitivity Analysis","Digital Twin & Discrete-Event Simulation",
    ],
    "Enterprise Plus": [
        "Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience",
        "Autonomous Global Supply Chain & Resilient Logistics Network",
        "Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)",
        "Real-Time Urban Mobility & Smart Infrastructure Grid",
        "Fully Automated Emergency Response & Humanitarian Disaster Logistics System",
        "L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator",
        "Advanced Engineering Copilot","Live Industrial Digital Twin","Enterprise Security & Governance",
        "Manufacturing Execution System","Industrial Simulation Lab","3D Factory Designer",
        "Industrial Connectivity Hub","Multi-Objective Optimization","Robust & Resilient Optimization",
        "Engineering Model Registry","Experiment Lab","Experiment Engine","Industrial Control Center","Engineering Decision Center",
        "Industrial Data Platform","Industrial Resource Intelligence","ShadowShift — Micro-Loss & Recovery Intelligence","Advanced Planning & Scheduling","Quality Engineering & Reliability",
        "Capital Investment & Engineering Economics","Workforce Engineering","Industrial Sustainability & LCA",
        "Benchmarking & Engineering Standards","Industrial Data Model & Digital Thread",
    ],
}

TIER_ORDER = ["Starter","Mid-Tier Pro","Professional","Enterprise","Enterprise Plus","Research Pack"]

def normalize_tier(value: str) -> str:
    v=str(value or "Starter").lower()
    if "research" in v: return "Research Pack"
    if "enterprise plus" in v or "industrial enterprise" in v: return "Enterprise Plus"
    if "enterprise" in v: return "Enterprise"
    if "professional" in v: return "Professional"
    if "pro" in v: return "Mid-Tier Pro"
    return "Starter"

def tier_allows(current: str, required: str) -> bool:
    # The app's Research Pack menu is Enterprise-level functionality plus
    # research tools. It must not imply the separate Enterprise Plus package.
    c=normalize_tier(current)
    r=normalize_tier(required)
    if c == "Research Pack":
        return r in {"Starter", "Mid-Tier Pro", "Professional", "Enterprise", "Research Pack"}
    if r == "Research Pack":
        return c == "Research Pack"
    return TIER_ORDER.index(c) >= TIER_ORDER.index(r)

def init_platform_db(db_path: str="enterprise_full_workspace.db") -> bool:
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        ddl = [
            ("industrial_entities","CREATE TABLE IF NOT EXISTS industrial_entities(entity_id TEXT PRIMARY KEY, entity_type TEXT, name TEXT, attributes_json TEXT, updated_at TEXT)"),
            ("industrial_relationships","CREATE TABLE IF NOT EXISTS industrial_relationships(source_entity_id TEXT,target_entity_id TEXT,relationship TEXT,attributes_json TEXT,updated_at TEXT,PRIMARY KEY(source_entity_id,target_entity_id,relationship))"),
            ("mes_quality_releases","CREATE TABLE IF NOT EXISTS mes_quality_releases(id INTEGER PRIMARY KEY AUTOINCREMENT,work_order TEXT,lot TEXT,status TEXT,defect_qty REAL,notes TEXT,operator TEXT,created_at TEXT)"),
            ("mes_genealogy","CREATE TABLE IF NOT EXISTS mes_genealogy(id INTEGER PRIMARY KEY AUTOINCREMENT,work_order TEXT,lot TEXT,parent_lot TEXT,material TEXT,quantity REAL,created_at TEXT)"),
            ("platform_datasets","CREATE TABLE IF NOT EXISTS platform_datasets(dataset_id TEXT PRIMARY KEY, name TEXT, source_name TEXT, row_count INTEGER, column_count INTEGER, sha256 TEXT, created_at TEXT, schema_json TEXT, current_version INTEGER, version_fingerprint TEXT)"),
            ("platform_dataset_versions","CREATE TABLE IF NOT EXISTS platform_dataset_versions(dataset_id TEXT NOT NULL, version INTEGER NOT NULL, data_hash TEXT NOT NULL, version_fingerprint TEXT NOT NULL, schema_json TEXT NOT NULL, transformations_json TEXT NOT NULL DEFAULT '[]', row_count INTEGER NOT NULL, column_count INTEGER NOT NULL, created_by TEXT, created_at TEXT NOT NULL, PRIMARY KEY(dataset_id,version))"),
            ("platform_models","CREATE TABLE IF NOT EXISTS platform_models(model_id TEXT PRIMARY KEY, name TEXT, version TEXT, model_type TEXT, parameters_json TEXT, data_hash TEXT, assumptions_json TEXT, created_by TEXT, created_at TEXT, status TEXT, solver_version TEXT, result_hash TEXT)"),
            ("platform_experiments","CREATE TABLE IF NOT EXISTS platform_experiments(experiment_id TEXT PRIMARY KEY, name TEXT, module TEXT, scenarios_json TEXT, results_json TEXT, created_by TEXT, created_at TEXT)"),
            ("platform_benchmarks","CREATE TABLE IF NOT EXISTS platform_benchmarks(id INTEGER PRIMARY KEY AUTOINCREMENT, metric TEXT, value REAL, unit TEXT, source TEXT, source_date TEXT, created_at TEXT)"),
            ("platform_decisions","CREATE TABLE IF NOT EXISTS platform_decisions(decision_id TEXT PRIMARY KEY, title TEXT, module TEXT, metrics_json TEXT, assumptions_json TEXT, uncertainty_json TEXT, created_by TEXT, created_at TEXT, status TEXT)"),
            ("mes_work_orders","CREATE TABLE IF NOT EXISTS mes_work_orders(work_order TEXT PRIMARY KEY, product TEXT, quantity REAL, due_date TEXT, status TEXT, machine TEXT, operator TEXT, updated_at TEXT)"),
            ("mes_events","CREATE TABLE IF NOT EXISTS mes_events(id INTEGER PRIMARY KEY AUTOINCREMENT, work_order TEXT, event_type TEXT, event_time TEXT, quantity REAL, reason TEXT, operator TEXT)"),
            ("quality_runs","CREATE TABLE IF NOT EXISTS quality_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, study_name TEXT, metric TEXT, result_json TEXT, created_by TEXT, created_at TEXT)"),
            ("connector_profiles","CREATE TABLE IF NOT EXISTS connector_profiles(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, system_type TEXT, endpoint TEXT, status TEXT, last_test TEXT, notes TEXT, created_by TEXT)"),
            ("telemetry_events","CREATE TABLE IF NOT EXISTS telemetry_events(id INTEGER PRIMARY KEY AUTOINCREMENT, asset_id TEXT, ts TEXT, metric TEXT, value REAL, source TEXT)"),
            ("security_events","CREATE TABLE IF NOT EXISTS security_events(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, event_type TEXT, details TEXT, created_at TEXT)"),
            ("platform_usage_events","CREATE TABLE IF NOT EXISTS platform_usage_events(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, module TEXT, event_time TEXT)"),
            ("platform_scenarios","CREATE TABLE IF NOT EXISTS platform_scenarios(scenario_id TEXT PRIMARY KEY, name TEXT UNIQUE, parent_name TEXT, parameters_json TEXT, kpis_json TEXT, created_by TEXT, created_at TEXT)"),
            ("workspace_members","CREATE TABLE IF NOT EXISTS workspace_members(workspace TEXT, username TEXT, role TEXT, updated_at TEXT, PRIMARY KEY(workspace,username))"),
            ("fx_rates","CREATE TABLE IF NOT EXISTS fx_rates(currency TEXT PRIMARY KEY, rate_to_base REAL, updated_at TEXT)"),
            ("trade_rules","CREATE TABLE IF NOT EXISTS trade_rules(id INTEGER PRIMARY KEY AUTOINCREMENT, region_from TEXT, region_to TEXT, product_class TEXT, rule TEXT, active INTEGER, updated_at TEXT)"),
        ]
        for _,sql in ddl: conn.execute(sql)

        # Older candidate schemas enforced one row per dataset/content hash. That
        # prevents a valid A -> B -> A lifecycle from receiving a new monotonically
        # increasing version number. Rebuild only that table/index shape, retaining
        # every historical version row and its immutable metadata.
        unique_indexes = conn.execute(
            "PRAGMA index_list('platform_dataset_versions')"
        ).fetchall()
        rebuild_version_table = False
        for index_row in unique_indexes:
            index_name = str(index_row[1])
            is_unique = bool(index_row[2])
            if not is_unique:
                continue
            escaped_index = index_name.replace('"', '""')
            indexed_columns = tuple(
                str(column_row[2])
                for column_row in conn.execute(f'PRAGMA index_info("{escaped_index}")').fetchall()
            )
            if set(indexed_columns) == {"dataset_id", "data_hash", "version_fingerprint"} and len(indexed_columns) == 3:
                rebuild_version_table = True
                break
        if rebuild_version_table:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """CREATE TABLE platform_dataset_versions_rebuilt(
                    dataset_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    data_hash TEXT NOT NULL,
                    version_fingerprint TEXT NOT NULL,
                    schema_json TEXT NOT NULL,
                    transformations_json TEXT NOT NULL DEFAULT '[]',
                    row_count INTEGER NOT NULL,
                    column_count INTEGER NOT NULL,
                    created_by TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(dataset_id,version)
                )"""
            )
            conn.execute(
                """INSERT INTO platform_dataset_versions_rebuilt(
                    dataset_id,version,data_hash,version_fingerprint,schema_json,
                    transformations_json,row_count,column_count,created_by,created_at
                )
                SELECT dataset_id,version,data_hash,version_fingerprint,schema_json,
                       transformations_json,row_count,column_count,created_by,created_at
                FROM platform_dataset_versions"""
            )
            conn.execute("DROP TABLE platform_dataset_versions")
            conn.execute(
                "ALTER TABLE platform_dataset_versions_rebuilt RENAME TO platform_dataset_versions"
            )
            conn.commit()

        column_migrations = {
            "platform_datasets": {
                "current_version": "INTEGER",
                "version_fingerprint": "TEXT",
            },
            "platform_models": {
                "solver_version": "TEXT",
                "result_hash": "TEXT",
                "dataset_id": "TEXT",
                "run_id": "TEXT",
                "dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
                "dataset_dependency_status": "TEXT NOT NULL DEFAULT 'NOT_LINKED'",
                "stale_dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
            },
            "platform_experiments": {
                "dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
                "dataset_dependency_status": "TEXT NOT NULL DEFAULT 'NOT_LINKED'",
                "stale_dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
            },
            "platform_scenarios": {
                "dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
                "dataset_dependency_status": "TEXT NOT NULL DEFAULT 'NOT_LINKED'",
                "stale_dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
            },
            "platform_decisions": {
                "dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
                "dataset_dependency_status": "TEXT NOT NULL DEFAULT 'NOT_LINKED'",
                "stale_dataset_dependencies_json": "TEXT NOT NULL DEFAULT '[]'",
            },
        }
        for table_name, columns in column_migrations.items():
            existing_columns = {
                row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            for column, definition in columns.items():
                if column not in existing_columns:
                    conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column} {definition}")

        # Backfill an explicit version-1 history entry for legacy datasets. This
        # records only the hash and schema that were already present; it does not
        # claim that historical artifacts were linked to that dataset.
        legacy_datasets = conn.execute(
            "SELECT dataset_id,sha256,schema_json,row_count,column_count,created_at,current_version,version_fingerprint FROM platform_datasets"
        ).fetchall()
        for dataset_id, data_hash, schema_json, row_count, column_count, created_at, current_version, version_fingerprint in legacy_datasets:
            dataset_id = str(dataset_id or "").strip().upper()
            data_hash = str(data_hash or "").strip().lower()
            if not dataset_id or not re.fullmatch(r"[0-9a-f]{64}", data_hash):
                continue
            schema_text = str(schema_json or "{}")
            try:
                schema_value = json.loads(schema_text)
                if not isinstance(schema_value, Mapping):
                    schema_value = {}
            except Exception:
                schema_value = {}
            fingerprint = str(version_fingerprint or "").strip().lower()
            if not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
                fingerprint = hashlib.sha256(json.dumps({
                    "dataset_id": dataset_id,
                    "data_hash": data_hash,
                    "schema": schema_value,
                    "transformations": [],
                }, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
            version_value = int(current_version or 1)
            conn.execute(
                """INSERT OR IGNORE INTO platform_dataset_versions(
                    dataset_id,version,data_hash,version_fingerprint,schema_json,
                    transformations_json,row_count,column_count,created_by,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    dataset_id, version_value, data_hash, fingerprint, schema_text,
                    "[]", int(row_count or 0), int(column_count or 0), None,
                    str(created_at or _now()),
                ),
            )
            conn.execute(
                "UPDATE platform_datasets SET current_version=?,version_fingerprint=? WHERE dataset_id=?",
                (version_value, fingerprint, dataset_id),
            )
        conn.commit()
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok": raise RuntimeError("SQLite quick_check failed")
    return True

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _collect_legacy_dataset_references(value: Any, *, depth: int = 0) -> list[dict[str, Any]]:
    """Collect explicit dataset references from known artifact metadata containers."""
    if depth > 8 or not isinstance(value, Mapping):
        return []
    references: list[dict[str, Any]] = []
    direct = value.get("dataset_dependencies")
    if direct is not None:
        if isinstance(direct, (str, bytes)) or not isinstance(direct, Sequence):
            raise ValueError("dataset_dependencies must be a list of reference objects.")
        for item in direct:
            if not isinstance(item, Mapping):
                raise ValueError("Each dataset dependency must be an object.")
            references.append(dict(item))
    elif value.get("dataset_id") or value.get("data_hash"):
        references.append({
            "dataset_id": value.get("dataset_id"),
            "version": value.get("dataset_version", value.get("version")),
            "data_hash": value.get("data_hash"),
            "version_fingerprint": value.get("version_fingerprint"),
        })
    for key in (
        "parameters", "kpis", "metrics", "assumptions", "uncertainty",
        "scenarios", "results", "input", "output", "source",
        "dataset_context", "provenance",
    ):
        nested = value.get(key)
        if isinstance(nested, Mapping):
            references.extend(_collect_legacy_dataset_references(nested, depth=depth + 1))
        elif isinstance(nested, (list, tuple)):
            for item in nested[:1000]:
                if isinstance(item, Mapping):
                    references.extend(_collect_legacy_dataset_references(item, depth=depth + 1))
    return references


def _resolve_legacy_dataset_dependencies(
    conn: sqlite3.Connection,
    *payloads: Any,
) -> tuple[list[dict[str, Any]], str]:
    """Resolve caller-declared references against the local immutable version registry."""
    raw_refs: list[dict[str, Any]] = []
    for payload in payloads:
        if isinstance(payload, Mapping):
            raw_refs.extend(_collect_legacy_dataset_references(payload))
        elif isinstance(payload, (list, tuple)):
            for item in payload[:1000]:
                if isinstance(item, Mapping):
                    raw_refs.extend(_collect_legacy_dataset_references(item))

    if not raw_refs:
        return [], "NOT_LINKED"

    resolved: dict[tuple[str, int | None, str], dict[str, Any]] = {}
    unresolved = False
    stale = False
    for raw in raw_refs:
        dataset_id = str(raw.get("dataset_id") or "").strip().upper()
        data_hash = str(raw.get("data_hash") or "").strip().lower()
        version = raw.get("version")
        fingerprint = str(raw.get("version_fingerprint") or "").strip().lower()
        if not re.fullmatch(r"DS-[A-F0-9]{12,32}", dataset_id):
            unresolved = True
            continue
        if not re.fullmatch(r"[0-9a-f]{64}", data_hash):
            unresolved = True
            continue
        if version is not None and (
            isinstance(version, bool) or not isinstance(version, int) or version < 1
        ):
            unresolved = True
            continue
        if fingerprint and not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            unresolved = True
            continue

        query = (
            "SELECT version,data_hash,version_fingerprint,created_at "
            "FROM platform_dataset_versions WHERE dataset_id=? AND data_hash=?"
        )
        params: list[Any] = [dataset_id, data_hash]
        if version is not None:
            query += " AND version=?"
            params.append(version)
        query += " ORDER BY version DESC LIMIT 1"
        found = conn.execute(query, params).fetchone()
        if not found:
            unresolved = True
            continue
        resolved_version, resolved_hash, resolved_fingerprint, registered_at = found
        if fingerprint and fingerprint != resolved_fingerprint:
            unresolved = True
            continue
        head = conn.execute(
            "SELECT current_version,sha256,version_fingerprint FROM platform_datasets WHERE dataset_id=?",
            (dataset_id,),
        ).fetchone()
        is_current = bool(
            head
            and int(head[0] or 0) == int(resolved_version)
            and str(head[1] or "").lower() == str(resolved_hash).lower()
            and str(head[2] or "").lower() == str(resolved_fingerprint).lower()
        )
        if not is_current:
            stale = True
        item = {
            "dataset_id": dataset_id,
            "version": int(resolved_version),
            "data_hash": str(resolved_hash),
            "version_fingerprint": str(resolved_fingerprint),
            "registered_at": str(registered_at or ""),
            "resolved_from_local_registry": True,
            "current_version_verified": is_current,
        }
        resolved[(dataset_id, int(resolved_version), str(resolved_hash))] = item
    dependencies = list(resolved.values())
    if stale:
        return dependencies, "STALE"
    if unresolved:
        return dependencies, "UNVERIFIED_REFERENCE"
    return dependencies, "CURRENT" if dependencies else "NOT_LINKED"


def _mark_legacy_dataset_artifacts_stale(
    conn: sqlite3.Connection,
    dataset_id: str,
    current_version: int,
    current_data_hash: str,
    current_version_fingerprint: str,
) -> dict[str, list[str]]:
    """Invalidate local SQLite artifacts that explicitly reference an older dataset version."""
    import json as _json

    normalized_id = str(dataset_id).strip().upper()
    data_hash = str(current_data_hash).strip().lower()
    fingerprint = str(current_version_fingerprint).strip().lower()
    targets = {
        "platform_models": ("model_id",),
        "platform_experiments": ("experiment_id",),
        "platform_scenarios": ("scenario_id",),
        "platform_decisions": ("decision_id",),
        "experience_decisions": ("decision_id",),
        "experience_decision_outcomes": ("outcome_id",),
        "experience_module_runs": ("run_id",),
    }
    affected: dict[str, list[str]] = {table: [] for table in targets}
    for table, (id_column,) in targets.items():
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
        if not table_exists:
            continue
        columns = {
            str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        required_lineage_columns = {
            "dataset_dependencies_json",
            "stale_dataset_dependencies_json",
            "dataset_dependency_status",
        }
        if not required_lineage_columns.issubset(columns):
            # An older experience table is migrated by ensure_experience_db on
            # its next governed write. Do not attempt a partial update here.
            continue
        rows = conn.execute(
            f"SELECT {id_column},dataset_dependencies_json,stale_dataset_dependencies_json,dataset_dependency_status "
            f"FROM {table}"
        ).fetchall()
        for artifact_id, raw_dependencies, raw_stale, current_status in rows:
            try:
                dependencies = _json.loads(raw_dependencies or "[]")
                markers = _json.loads(raw_stale or "[]")
            except Exception:
                # Corrupt lineage metadata must not be silently rewritten.
                continue
            if not isinstance(dependencies, list) or not isinstance(markers, list):
                continue
            matching: list[dict[str, Any]] = []
            for dependency in dependencies:
                if not isinstance(dependency, Mapping):
                    continue
                if str(dependency.get("dataset_id") or "").strip().upper() != normalized_id:
                    continue
                old_version = dependency.get("version")
                old_hash = str(dependency.get("data_hash") or "").strip().lower()
                old_fingerprint = str(dependency.get("version_fingerprint") or "").strip().lower()
                if (
                    old_version == current_version
                    and old_hash == data_hash
                    and old_fingerprint == fingerprint
                ):
                    continue
                marker = {
                    "dataset_id": normalized_id,
                    "previous_version": old_version,
                    "previous_data_hash": old_hash or None,
                    "previous_version_fingerprint": old_fingerprint or None,
                    "current_version": current_version,
                    "current_data_hash": data_hash,
                    "current_version_fingerprint": fingerprint,
                    "reason": "The local dataset head no longer matches the immutable version used by this artifact.",
                }
                if not any(
                    isinstance(existing, Mapping)
                    and str(existing.get("dataset_id") or "").upper() == normalized_id
                    and existing.get("previous_version") == old_version
                    and existing.get("current_version") == current_version
                    and str(existing.get("current_data_hash") or "").lower() == data_hash
                    for existing in [*markers, *matching]
                ):
                    matching.append(marker)
            # Some older outcome rows predate per-outcome dependency snapshots.
            # Their parent decision may still have an explicit, versioned dependency.
            # Inherit the parent's stale marker so an old outcome cannot remain current
            # merely because it was written before outcome-level lineage was introduced.
            if table == "experience_decision_outcomes" and not matching:
                parent = conn.execute(
                    """
                    SELECT d.dataset_dependencies_json, d.stale_dataset_dependencies_json
                    FROM experience_decisions AS d
                    JOIN experience_decision_outcomes AS o
                      ON o.decision_id = d.decision_id
                    WHERE o.outcome_id = ?
                    """,
                    (artifact_id,),
                ).fetchone()
                if parent:
                    try:
                        parent_dependencies = _json.loads(parent[0] or "[]")
                        parent_markers = _json.loads(parent[1] or "[]")
                    except Exception:
                        parent_dependencies, parent_markers = [], []
                    if isinstance(parent_dependencies, list):
                        for dependency in parent_dependencies:
                            if not isinstance(dependency, Mapping):
                                continue
                            if str(dependency.get("dataset_id") or "").strip().upper() != normalized_id:
                                continue
                            old_version = dependency.get("version")
                            old_hash = str(dependency.get("data_hash") or "").strip().lower()
                            old_fingerprint = str(dependency.get("version_fingerprint") or "").strip().lower()
                            if (
                                old_version == current_version
                                and old_hash == data_hash
                                and old_fingerprint == fingerprint
                            ):
                                continue
                            inherited = {
                                "dataset_id": normalized_id,
                                "previous_version": old_version,
                                "previous_data_hash": old_hash or None,
                                "previous_version_fingerprint": old_fingerprint or None,
                                "current_version": current_version,
                                "current_data_hash": data_hash,
                                "current_version_fingerprint": fingerprint,
                                "reason": "The parent decision uses an older immutable dataset version; its outcome is stale with that decision.",
                            }
                            if not any(
                                isinstance(existing, Mapping)
                                and str(existing.get("dataset_id") or "").upper() == normalized_id
                                and existing.get("previous_version") == old_version
                                and existing.get("current_version") == current_version
                                and str(existing.get("current_data_hash") or "").lower() == data_hash
                                for existing in [*markers, *matching]
                            ):
                                matching.append(inherited)
                    if not matching and isinstance(parent_markers, list):
                        for inherited in parent_markers:
                            if (
                                not isinstance(inherited, Mapping)
                                or str(inherited.get("dataset_id") or "").upper() != normalized_id
                            ):
                                continue
                            propagated = dict(inherited)
                            propagated["reason"] = (
                                "The parent decision has stale dataset lineage; its historical outcome remains stale."
                            )
                            matching.append(propagated)
                            break

            # Older model snapshots already have dataset_id/data_hash columns.
            # Link those only when the old hash resolves to a recorded historical version.
            if table == "platform_models" and not dependencies:
                model = conn.execute(
                    "SELECT dataset_id,data_hash FROM platform_models WHERE model_id=?",
                    (artifact_id,),
                ).fetchone()
                if model and str(model[0] or "").strip().upper() == normalized_id:
                    old = conn.execute(
                        "SELECT version,version_fingerprint FROM platform_dataset_versions "
                        "WHERE dataset_id=? AND data_hash=? ORDER BY version DESC LIMIT 1",
                        (normalized_id, str(model[1] or "").strip().lower()),
                    ).fetchone()
                    if old and (
                        int(old[0]) != current_version
                        or str(model[1] or "").lower() != data_hash
                        or str(old[1] or "").lower() != fingerprint
                    ):
                        matching.append({
                            "dataset_id": normalized_id,
                            "previous_version": int(old[0]),
                            "previous_data_hash": str(model[1] or "").lower(),
                            "previous_version_fingerprint": str(old[1] or "").lower(),
                            "current_version": current_version,
                            "current_data_hash": data_hash,
                            "current_version_fingerprint": fingerprint,
                            "reason": "The model snapshot references an older registered dataset hash.",
                        })
            if matching:
                markers.extend(matching)
                conn.execute(
                    f"UPDATE {table} SET dataset_dependency_status='STALE', "
                    "stale_dataset_dependencies_json=? WHERE " + id_column + "=?",
                    (_json.dumps(markers, ensure_ascii=False, sort_keys=True), artifact_id),
                )
                affected[table].append(str(artifact_id))
    return affected


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def log_security_event(username: str, event_type: str, details: str="", db_path: str="enterprise_full_workspace.db"):
    try:
        with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
            c.execute("INSERT INTO security_events(username,event_type,details,created_at) VALUES(?,?,?,?)",(username,event_type,details,_now()))
            c.commit()
    except Exception:
        pass

def _industrial_platform_session_state():
    """Return Streamlit session state lazily so calculation imports remain headless-safe."""
    try:
        import streamlit
    except ImportError as exc:
        raise RuntimeError(
            "The authenticated Streamlit workspace is not available in this runtime."
        ) from exc
    return streamlit.session_state




def _dataset_scope_from_session(state: Mapping[str, Any], username: str) -> dict[str, str]:
    """Resolve optional organization workspace fields from the authenticated UI session."""
    context = state.get("shoir_active_organization_workspace")
    if context is None:
        return {}
    if not isinstance(context, Mapping):
        raise PermissionError("The active organization workspace context is invalid.")
    organization_id = str(context.get("organization_id") or "").strip()
    organization_workspace_id = str(context.get("organization_workspace_id") or "").strip()
    actor = str(state.get("current_user") or "").strip()
    if not organization_id or not organization_workspace_id:
        raise PermissionError("The active organization workspace identifiers are incomplete.")
    if state.get("authenticated") is not True or actor.casefold() != str(username or "").strip().casefold():
        raise PermissionError("The requested dataset actor does not match the authenticated organization workspace.")
    return {
        "organization_id": organization_id,
        "organization_workspace_id": organization_workspace_id,
    }


def _activate_registered_dataset_dependency(
    state: dict[str, Any],
    username: str,
    workspace: str,
    source_name: str,
    registration: Mapping[str, Any],
    scope: Mapping[str, str],
) -> dict[str, Any] | None:
    """Revalidate dataset lineage and persist its canonical Thread node on every activation."""
    import re

    dataset_id = str(registration.get("dataset_id") or "").strip().upper()
    version = registration.get("version")
    data_hash = str(registration.get("data_hash") or "").strip().lower()
    fingerprint = str(registration.get("version_fingerprint") or "").strip().lower()
    if (
        not re.fullmatch(r"DS-[A-F0-9]{12,32}", dataset_id)
        or isinstance(version, bool) or not isinstance(version, int) or version < 1
        or not re.fullmatch(r"[0-9a-f]{64}", data_hash)
        or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
    ):
        state["shoir_dataset_lineage_blocked"] = True
        state["shoir_dataset_lineage_invalidation"] = {
            "status": "BLOCKED_MISSING_VERIFIED_VERSION_METADATA",
            "dataset_id": dataset_id or None,
            "version": version,
        }
        return None

    organization_id = str(scope.get("organization_id") or "").strip() or None
    workspace_id = str(
        scope.get("organization_workspace_id")
        or state.get("shoir_workspace_name")
        or state.get("workspace")
        or workspace
        or "personal"
    ).strip()
    dependency = {
        "dataset_id": dataset_id,
        "version": version,
        "data_hash": data_hash,
        "version_fingerprint": fingerprint,
        "organization_id": organization_id,
        "workspace_id": workspace_id,
        "source_name": str(source_name or "")[:240],
        "registered_at": str(registration.get("registered_at") or "")[:80] or None,
        "current_version_verified": True,
    }
    # The invalidation routine persists this active dependency together with
    # the current Dataset node and lineage event in one managed workspace save.
    state["shoir_active_dataset_dependency"] = dependency
    state["shoir_dataset_dependency_tracking_enabled"] = True
    state["shoir_dataset_lineage_blocked"] = False
    state["shoir_dataset_lineage_invalidation"] = {
        "status": "PENDING_AUTHENTICATED_LINEAGE_REVALIDATION",
        "dataset_id": dataset_id,
        "current_version": version,
    }

    authenticated_enterprise_session = (
        state.get("authenticated") is True
        and str(state.get("current_user") or "").strip().casefold() == str(username).strip().casefold()
        and tier_allows(str(state.get("user_tier") or "Starter"), "Enterprise")
    )
    if authenticated_enterprise_session:
        try:
            # Always re-run the idempotent invalidation, including on a fresh
            # login that reopens an already-current version. This repairs a
            # prior failed save after the session-local block was lost.
            from shoir_industrial_intelligence import invalidate_dataset_dependents

            invalidation = invalidate_dataset_dependents(
                username,
                str(state.get("user_tier") or "Enterprise"),
                dataset_id,
                version,
                data_hash,
                fingerprint,
            )
            if invalidation.get("status") not in {
                "DEPENDENTS_MARKED_STALE",
                "NO_STALE_DEPENDENTS",
            } or not invalidation.get("current_dataset_thread_node_id"):
                raise RuntimeError(
                    "Dataset lineage invalidation did not confirm a current Digital Thread node."
                )
            state["shoir_dataset_lineage_blocked"] = False
            state["shoir_active_dataset_thread_node_id"] = invalidation["current_dataset_thread_node_id"]
            state["shoir_dataset_thread_sync_status"] = "SAVED"
        except Exception as exc:
            invalidation = {
                "status": "INVALIDATION_FAILED",
                "dataset_id": dataset_id,
                "current_version": version,
                "error": str(exc)[:500],
            }
            state["shoir_dataset_lineage_blocked"] = True
            state["shoir_dataset_thread_sync_status"] = "SAVE_FAILED"
            state["shoir_dataset_thread_sync_error"] = str(exc)[:500]
    else:
        invalidation = {
            "status": "INVALIDATION_NOT_RUN_NO_AUTHENTICATED_ENTERPRISE_SESSION",
            "dataset_id": dataset_id,
            "current_version": version,
        }
        # A first local metadata import with no authenticated session does not
        # have prior dependent outputs to invalidate. A later version change
        # without an authenticated Enterprise session must fail closed.
        if version > 1 or state.get("shoir_dataset_lineage_blocked") is True:
            state["shoir_dataset_lineage_blocked"] = True
        state["shoir_dataset_thread_sync_status"] = "NOT_RUN_NO_AUTHENTICATED_ENTERPRISE_SESSION"

    state["shoir_active_dataset_dependency"] = dependency
    state["shoir_dataset_dependency_tracking_enabled"] = True
    state["shoir_dataset_lineage_invalidation"] = invalidation
    return dependency


def _activate_dataset_for_shared_workspace(
    df: pd.DataFrame,
    filename: str,
    sheet: str,
    signature: str,
) -> None:
    """Use the original application shell's single shared-dataset activation contract."""
    from shoir_application_shell import _activate_shared_dataset

    _activate_shared_dataset(
        df,
        filename=str(filename),
        sheet=str(sheet),
        signature=str(signature),
    )


def register_dataset(
    name: str,
    source_name: str,
    df: pd.DataFrame,
    db_path: str = "enterprise_full_workspace.db",
    username: str = "",
    workspace: str = "default",
    token: str = "",
    transformations: Optional[Sequence[Mapping[str, Any]]] = None,
    dataset_id: Optional[str] = None,
) -> str:
    """Register a dataset; staging uses immutable managed versions, local uses SQLite."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("Dataset registration requires a pandas DataFrame.")
    raw = df.to_csv(index=False, lineterminator="\n").encode("utf-8")
    data_hash = hashlib.sha256(raw).hexdigest()
    logical_key = json.dumps(
        {"name": str(name).strip(), "source": str(source_name).strip()},
        sort_keys=True, separators=(",", ":"),
    )
    resolved_dataset_id = str(dataset_id or "").strip().upper()
    if resolved_dataset_id:
        if not re.fullmatch(r"DS-[A-F0-9]{12,32}", resolved_dataset_id):
            raise ValueError("Existing dataset ID must use the canonical DS- identifier format.")
    else:
        resolved_dataset_id = "DS-" + hashlib.sha256(logical_key.encode("utf-8")).hexdigest()[:12].upper()
    schema = {
        str(column): {
            "dtype": str(df[column].dtype),
            "nullable": bool(df[column].isna().any()),
        }
        for column in df.columns
    }
    transform_log = [dict(item) for item in (transformations or ())]
    if len(transform_log) > 50:
        raise ValueError("Dataset transformation history is limited to 50 entries.")
    fingerprint_payload = {
        "dataset_id": resolved_dataset_id,
        "data_hash": data_hash,
        "schema": schema,
        "transformations": transform_log,
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    state = _industrial_platform_session_state()
    dataset_scope = _dataset_scope_from_session(state, username)
    try:
        from durable_account_store import APP_ENVIRONMENT, edge_upload_and_register_dataset_version
    except Exception:
        APP_ENVIRONMENT = "local"
        edge_upload_and_register_dataset_version = None

    if str(APP_ENVIRONMENT).casefold() == "staging":
        if not username or not token or edge_upload_and_register_dataset_version is None:
            raise PermissionError(
                "An authenticated staging session is required to register a durable dataset version."
            )
        result = edge_upload_and_register_dataset_version(
            username=username,
            token=token,
            workspace=workspace,
            dataset_id=resolved_dataset_id,
            name=str(name),
            source_name=str(source_name),
            file_bytes=raw,
            data_hash=data_hash,
            version_fingerprint=fingerprint,
            row_count=int(len(df)),
            column_count=int(len(df.columns)),
            schema=schema,
            transformations=transform_log,
            **dataset_scope,
        )
        registration = dict(result.get("registration") or {})
        registration.setdefault("dataset_id", resolved_dataset_id)
        registration.setdefault("data_hash", data_hash)
        registration.setdefault("version_fingerprint", fingerprint)
        state["data_platform_latest_registration"] = dict(registration)
        state["data_platform_latest_dataset_id"] = resolved_dataset_id
        state["data_platform_latest_version"] = int(registration.get("version") or 1)
        _activate_registered_dataset_dependency(
            state, username, workspace, source_name, registration, dataset_scope
        )
        return resolved_dataset_id

    if str(APP_ENVIRONMENT).casefold() not in {"local", "development", "test"}:
        raise RuntimeError(
            "Managed dataset versioning is not configured for this deployment. "
            "The local SQLite fallback is disabled outside local/development/test environments."
        )

    # Initialise the local schema before standalone registration. The app shell
    # normally does this at startup, but library callers and fresh workspaces may
    # reach this path without that startup sequence. This is idempotent and local
    # only; staging has already returned through the authenticated managed API.
    init_platform_db(db_path)
    # Migrate an already-existing experience ledger before invalidating dataset
    # dependents. This ensures legacy outcome tables receive the additive lineage
    # columns before the stale-marking pass runs. Do not create the experience
    # subsystem solely because a standalone dataset is registered.
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as schema_conn:
        existing_experience_tables = {
            str(row[0])
            for row in schema_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name IN ('experience_decisions','experience_decision_outcomes')"
            ).fetchall()
        }
    if existing_experience_tables:
        from industrial_experience import ensure_experience_db
        ensure_experience_db(db_path)

    created_new_version = False
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT current_version,sha256,version_fingerprint FROM platform_datasets WHERE dataset_id=?",
            (resolved_dataset_id,),
        ).fetchone()
        current_version = int(existing[0] or 0) if existing else 0
        current_hash = str(existing[1] or "").strip().lower() if existing else ""
        current_fingerprint = str(existing[2] or "").strip().lower() if existing else ""
        if (
            existing
            and current_hash == data_hash
            and current_fingerprint == fingerprint
        ):
            version_number = current_version or 1
        else:
            version_number = current_version + 1 if current_version else 1
            created_new_version = True
            conn.execute(
                """INSERT INTO platform_dataset_versions(
                    dataset_id,version,data_hash,version_fingerprint,schema_json,
                    transformations_json,row_count,column_count,created_by,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    resolved_dataset_id, version_number, data_hash, fingerprint,
                    json.dumps(schema, sort_keys=True, ensure_ascii=False),
                    json.dumps(transform_log, sort_keys=True, ensure_ascii=False),
                    int(len(df)), int(len(df.columns)), str(username or "") or None, _now(),
                ),
            )
        conn.execute(
            """INSERT INTO platform_datasets(
                dataset_id,name,source_name,row_count,column_count,sha256,created_at,
                schema_json,current_version,version_fingerprint
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(dataset_id) DO UPDATE SET
                name=excluded.name,
                source_name=excluded.source_name,
                row_count=excluded.row_count,
                column_count=excluded.column_count,
                sha256=excluded.sha256,
                created_at=excluded.created_at,
                schema_json=excluded.schema_json,
                current_version=excluded.current_version,
                version_fingerprint=excluded.version_fingerprint""",
            (
                resolved_dataset_id, name, source_name, len(df), len(df.columns),
                data_hash, _now(), json.dumps(schema, sort_keys=True, ensure_ascii=False),
                version_number, fingerprint,
            ),
        )
        invalidated = {}
        if created_new_version and version_number > 1:
            invalidated = _mark_legacy_dataset_artifacts_stale(
                conn, resolved_dataset_id, version_number, data_hash, fingerprint
            )
        conn.commit()

    registration = {
        "dataset_id": resolved_dataset_id,
        "version": version_number,
        "data_hash": data_hash,
        "version_fingerprint": fingerprint,
        "registered_at": _now(),
        "created_new_version": created_new_version,
        "invalidated_legacy_artifacts": invalidated,
    }
    state["data_platform_latest_registration"] = dict(registration)
    state["data_platform_latest_dataset_id"] = resolved_dataset_id
    state["data_platform_latest_version"] = version_number
    _activate_registered_dataset_dependency(
        state, username, workspace, source_name, registration, dataset_scope
    )
    return resolved_dataset_id

def load_registered_dataset(
    dataset_id: str,
    username: str,
    workspace: str = "default",
    token: str = "",
    version: Optional[int] = None,
) -> pd.DataFrame:
    """Load a selected immutable staging dataset version and verify its bytes."""
    from durable_account_store import APP_ENVIRONMENT, edge_download_dataset_version

    state = _industrial_platform_session_state()
    dataset_scope = _dataset_scope_from_session(state, username)
    if str(APP_ENVIRONMENT).casefold() != "staging":
        raise RuntimeError("Managed dataset loading is currently available through staging persistence.")
    content, metadata = edge_download_dataset_version(
        username=username,
        token=token,
        workspace=workspace,
        dataset_id=dataset_id,
        version=version,
        **dataset_scope,
    )
    frame = pd.read_csv(io.BytesIO(content))
    if len(frame) != int(metadata.get("row_count") or 0):
        raise RuntimeError("Downloaded dataset row count does not match its registered metadata.")
    if len(frame.columns) != int(metadata.get("column_count") or 0):
        raise RuntimeError("Downloaded dataset column count does not match its registered metadata.")
    version = int(metadata.get("version") or 1)
    signature = str(metadata.get("data_hash") or "")
    version_fingerprint = str(metadata.get("version_fingerprint") or "")
    if not bool(metadata.get("is_current_version")) or version != int(metadata.get("current_version") or 0):
        state["shoir_dataset_lineage_blocked"] = True
    registration = {
        "dataset_id": dataset_id,
        "version": version,
        "data_hash": signature,
        "version_fingerprint": version_fingerprint,
        "registered_at": metadata.get("registered_at"),
        "created_new_version": False,
    }
    _activate_dataset_for_shared_workspace(
        frame,
        filename=dataset_id,
        sheet=f"Version {version}",
        signature=signature,
    )
    state["data_platform_latest_registration"] = dict(registration)
    state["data_platform_latest_dataset_id"] = dataset_id
    state["data_platform_latest_version"] = version
    if bool(metadata.get("is_current_version")) and version == int(metadata.get("current_version") or 0):
        _activate_registered_dataset_dependency(
            state, username, workspace, str(metadata.get("source_name") or dataset_id),
            registration, dataset_scope,
        )
    else:
        historical_dependency = {
            "dataset_id": dataset_id,
            "version": version,
            "data_hash": signature,
            "version_fingerprint": version_fingerprint,
            "organization_id": str(dataset_scope.get("organization_id") or "").strip() or None,
            "workspace_id": str(dataset_scope.get("organization_workspace_id") or workspace or "default"),
            "source_name": str(metadata.get("source_name") or dataset_id)[:240],
            "registered_at": str(metadata.get("registered_at") or "")[:80] or None,
            "current_version_verified": False,
        }
        state["shoir_active_dataset_dependency"] = historical_dependency
        state["shoir_dataset_dependency_tracking_enabled"] = True
        state["shoir_dataset_lineage_blocked"] = True
    state["shoir_data_provenance"] = "IMPORTED"
    state["shoir_active_dataset_id"] = dataset_id
    state["shoir_active_dataset_version"] = version
    return frame


def data_quality_report(df: pd.DataFrame) -> dict:
    if df is None: return {"score":0.0,"rows":0,"columns":0,"missing_pct":100.0,"duplicate_pct":100.0,"issues":["No data"]}
    rows=max(1,len(df)); missing=float(df.isna().mean().mean()*100) if df.shape[1] else 100.0
    duplicate=float(df.duplicated().mean()*100) if len(df) else 0.0
    issues=[]
    if missing>10: issues.append(f"Missing values: {missing:.1f}%")
    if duplicate>5: issues.append(f"Duplicate rows: {duplicate:.1f}%")
    for col in df.select_dtypes(include=np.number).columns:
        s=pd.to_numeric(df[col],errors="coerce").dropna()
        if len(s)>=8:
            q1,q3=s.quantile(.25),s.quantile(.75); iqr=q3-q1
            if iqr>0 and ((s<q1-1.5*iqr)|(s>q3+1.5*iqr)).mean()>0.1: issues.append(f"Potential outliers: {col}")
    score=max(0.0,min(100.0,100-missing*0.7-duplicate*0.5-min(30,len(issues)*5)))
    return {"score":round(score,1),"rows":len(df),"columns":len(df.columns),"missing_pct":round(missing,2),"duplicate_pct":round(duplicate,2),"issues":issues}

def validate_table(df: pd.DataFrame, required: Optional[Sequence[str]]=None, numeric_ranges: Optional[dict]=None) -> dict:
    errors=[]; warnings=[]
    required=list(required or [])
    for c in required:
        if c not in df.columns: errors.append(f"Missing required column: {c}")
    if len(df)==0: errors.append("Table is empty")
    if df.columns.duplicated().any(): errors.append("Duplicate column names")
    if numeric_ranges:
        for c,(lo,hi) in numeric_ranges.items():
            if c in df.columns:
                s=pd.to_numeric(df[c],errors="coerce")
                bad=int(((s<lo)|(s>hi)).fillna(False).sum())
                if bad: errors.append(f"{bad} values outside {c} range [{lo}, {hi}]")
    q=data_quality_report(df); warnings.extend(q["issues"])
    feasible=len(errors)==0
    return {"valid":feasible,"quality":q,"errors":errors,"warnings":warnings}

def model_health(df: pd.DataFrame, feasible: bool=True, solver_status: str="Not Run", stability: str="Not assessed", uncertainty: str="Not assessed", reproducible: bool=True) -> dict:
    q=data_quality_report(df)
    return {"data_quality":q["score"],"feasibility":"Pass" if feasible else "Fail","solver_status":solver_status,"model_stability":stability,"forecast_uncertainty":uncertainty,"reproducible":"Yes" if reproducible else "No","issues":q["issues"]}

def upsert_entities(df: pd.DataFrame, entity_type: str, id_col: str, db_path: str="enterprise_full_workspace.db") -> int:
    if id_col not in df.columns: raise KeyError(f"{id_col} not found")
    count=0
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        for rec in df.to_dict("records"):
            eid=f"{entity_type}:{rec[id_col]}"
            name=str(rec.get("name",rec.get("Customer",rec.get("Product",rec[id_col]))))
            attrs={k:v for k,v in rec.items() if k!=id_col}
            c.execute("INSERT OR REPLACE INTO industrial_entities VALUES(?,?,?, ?, ?)",(eid,entity_type,name,json.dumps(attrs,default=str),_now()))
            count+=1
        c.commit()
    return count

def upsert_relationships(df: pd.DataFrame, source_col: str="From", relation_col: str="Relationship", target_col: str="To", db_path: str="enterprise_full_workspace.db") -> int:
    req={source_col,relation_col,target_col}
    if not req <= set(df.columns): raise ValueError(f"Relationships require {sorted(req)}")
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        valid={str(x[0]) for x in c.execute("SELECT entity_id FROM industrial_entities").fetchall()}
        count=0
        for rec in df.to_dict("records"):
            source,target,relation=str(rec.get(source_col,"")).strip(),str(rec.get(target_col,"")).strip(),str(rec.get(relation_col,"")).strip()
            if not source or not target or not relation: continue
            if valid and (source not in valid or target not in valid): raise ValueError(f"Unknown entity reference: {source} → {target}")
            attrs={k:v for k,v in rec.items() if k not in {source_col,relation_col,target_col}}
            c.execute("INSERT OR REPLACE INTO industrial_relationships VALUES(?,?,?,?,?)",(source,target,relation,json.dumps(attrs,default=str),_now()))
            count+=1
        c.commit()
    return count


def load_entity_relationships(db_path: str="enterprise_full_workspace.db") -> pd.DataFrame:
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        return pd.read_sql("SELECT source_entity_id AS FromEntity,target_entity_id AS ToEntity,relationship AS Relationship,updated_at AS Updated FROM industrial_relationships ORDER BY updated_at DESC",c)


def mes_transition_work_order(work_order: str, status: str, operator: str="", db_path: str="enterprise_full_workspace.db") -> bool:
    allowed={"Planned","Released","Dispatched","Running","Paused","Completed","On Hold","Cancelled"}
    if status not in allowed: raise ValueError(f"Unsupported MES status: {status}")
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        if not c.execute("SELECT 1 FROM mes_work_orders WHERE work_order=?",(work_order,)).fetchone(): raise ValueError(f"Work order {work_order} was not found.")
        c.execute("UPDATE mes_work_orders SET status=?,operator=?,updated_at=? WHERE work_order=?",(status,operator,_now(),work_order))
        c.execute("INSERT INTO mes_events(work_order,event_type,event_time,quantity,reason,operator) VALUES(?,?,?,?,?,?)",(work_order,status.upper().replace(" ","_"),_now(),0,"Lifecycle transition",operator))
        c.commit()
    return True


def mes_record_event(work_order: str, event_type: str, quantity: float=0.0, reason: str="", operator: str="", db_path: str="enterprise_full_workspace.db") -> int:
    allowed={"START","PAUSE","RESUME","GOOD","SCRAP","COMPLETE","DOWNTIME","HOLD","RELEASE","DISPATCH"}
    event=str(event_type).upper().strip()
    if event not in allowed: raise ValueError(f"Unsupported MES event: {event}")
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        if not c.execute("SELECT 1 FROM mes_work_orders WHERE work_order=?",(work_order,)).fetchone(): raise ValueError(f"Work order {work_order} was not found.")
        cur=c.execute("INSERT INTO mes_events(work_order,event_type,event_time,quantity,reason,operator) VALUES(?,?,?,?,?,?)",(work_order,event,_now(),max(0.0,float(quantity or 0)),str(reason or ""),str(operator or "")))
        c.commit()
        return int(cur.lastrowid)


def mes_execution_summary(db_path: str="enterprise_full_workspace.db") -> pd.DataFrame:
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        wo=pd.read_sql("SELECT * FROM mes_work_orders",c); ev=pd.read_sql("SELECT * FROM mes_events",c)
    if wo.empty: return pd.DataFrame(columns=["Work Order","Product","Planned Qty","Good Qty","Scrap Qty","WIP Qty","Status","Machine"])
    if ev.empty:
        good,scrap=pd.Series(dtype=float),pd.Series(dtype=float)
    else:
        ev["quantity"]=pd.to_numeric(ev["quantity"],errors="coerce").fillna(0)
        good=ev[ev["event_type"].astype(str).str.upper()=="GOOD"].groupby("work_order")["quantity"].sum()
        scrap=ev[ev["event_type"].astype(str).str.upper()=="SCRAP"].groupby("work_order")["quantity"].sum()
    out=wo.rename(columns={"work_order":"Work Order","product":"Product","quantity":"Planned Qty","status":"Status","machine":"Machine"})[["Work Order","Product","Planned Qty","Status","Machine"]].copy()
    out["Good Qty"]=out["Work Order"].map(good).fillna(0); out["Scrap Qty"]=out["Work Order"].map(scrap).fillna(0)
    out["WIP Qty"]=(pd.to_numeric(out["Planned Qty"],errors="coerce").fillna(0)-out["Good Qty"]-out["Scrap Qty"]).clip(lower=0)
    return out


def finite_schedule(orders: pd.DataFrame, machine_capacity: Optional[dict]=None, start_time: Optional[datetime]=None) -> pd.DataFrame:
    req={"Order","Product","Qty","DueDate","ProcessingMin"}
    missing=req-set(orders.columns)
    if missing: raise ValueError(f"Missing scheduling columns: {sorted(missing)}")
    d=orders.copy()
    d["DueDate"]=pd.to_datetime(d["DueDate"],errors="coerce")
    d["Qty"]=pd.to_numeric(d["Qty"],errors="coerce").fillna(0)
    d["ProcessingMin"]=pd.to_numeric(d["ProcessingMin"],errors="coerce").fillna(0)
    d["SetupMin"]=pd.to_numeric(d.get("SetupMin",0),errors="coerce").fillna(0)
    d["Machine"]=d.get("Machine","M-01").astype(str)
    d["Priority"]=pd.to_numeric(d.get("Priority",0),errors="coerce").fillna(0)
    d=d.sort_values(["Priority","DueDate"],ascending=[False,True]).reset_index(drop=True)
    avail={m:(start_time or datetime.now()) for m in d["Machine"].unique()}
    rows=[]
    for r in d.itertuples(index=False):
        m=str(r.Machine); ready=avail[m]; duration=max(0.1,float(r.ProcessingMin)+float(r.SetupMin))
        finish=ready+timedelta(minutes=duration)
        due=r.DueDate.to_pydatetime() if pd.notna(r.DueDate) else finish
        rows.append({"Order":r.Order,"Product":r.Product,"Qty":r.Qty,"Machine":m,"Start":ready,"Finish":finish,"DueDate":due,"LateMin":max(0,(finish-due).total_seconds()/60)})
        avail[m]=finish
    return pd.DataFrame(rows)

def mrp_explode(demand: pd.DataFrame, bom: pd.DataFrame, lead_times: Optional[pd.DataFrame]=None) -> pd.DataFrame:
    if not {"Product","DemandQty"}<=set(demand.columns) or not {"Parent","Component","QtyPer"}<=set(bom.columns): raise ValueError("Demand needs Product/DemandQty and BOM needs Parent/Component/QtyPer")
    dt=demand.copy(); b=bom.copy()
    dt["DemandQty"]=pd.to_numeric(dt["DemandQty"],errors="coerce").fillna(0); b["QtyPer"]=pd.to_numeric(b["QtyPer"],errors="coerce").fillna(0)
    out=[]
    for r in dt.itertuples(index=False):
        for q in b[b["Parent"].astype(str)==str(r.Product)].itertuples(index=False):
            out.append({"Parent":r.Product,"Component":q.Component,"Gross Requirement":float(r.DemandQty)*float(q.QtyPer)})
    res=pd.DataFrame(out)
    if lead_times is not None and not res.empty and {"Component","LeadTimeDays"}<=set(lead_times.columns):
        res=res.merge(lead_times,on="Component",how="left")
    return res

def calculate_oee(availability: float, performance: float, quality: float) -> dict:
    a=max(0,min(100,float(availability))); p=max(0,min(100,float(performance))); q=max(0,min(100,float(quality)))
    oee=a*p*q/10000
    return {"Availability %":a,"Performance %":p,"Quality %":q,"OEE %":oee}

def oee_from_events(events: pd.DataFrame) -> dict:
    req={"PlannedMin","DowntimeMin","IdealCycleSec","TotalCount","GoodCount"}
    if not req<=set(events.columns): raise ValueError(f"OEE events require {sorted(req)}")
    r=events.sum(numeric_only=True)
    planned=max(1,float(r.PlannedMin)); run=max(0,planned-float(r.DowntimeMin))
    avail=run/planned*100; perf=((float(r.TotalCount)*float(r.IdealCycleSec))/60)/max(run,1)*100; qual=float(r.GoodCount)/max(float(r.TotalCount),1)*100
    return calculate_oee(avail,perf,qual)

def spc_limits(values: Sequence[float], sigma: float=3.0) -> dict:
    x=pd.to_numeric(pd.Series(values),errors="coerce").dropna().astype(float)
    if len(x)<2: raise ValueError("At least two observations are required.")
    mean=float(x.mean()); sd=float(x.std(ddof=1))
    return {"mean":mean,"ucl":mean+sigma*sd,"lcl":mean-sigma*sd,"sigma":sd}

def capability(values: Sequence[float], lsl: float, usl: float) -> dict:
    x=pd.to_numeric(pd.Series(values),errors="coerce").dropna().astype(float)
    if len(x)<2 or usl<=lsl: raise ValueError("Need at least two values and USL > LSL.")
    sd=float(x.std(ddof=1)); mean=float(x.mean())
    cp=(usl-lsl)/(6*sd) if sd else math.inf; cpu=(usl-mean)/(3*sd) if sd else math.inf; cpl=(mean-lsl)/(3*sd) if sd else math.inf
    return {"mean":mean,"std":sd,"Cp":cp,"Cpk":min(cpu,cpl)}

def pareto_counts(values: Sequence[Any]) -> pd.DataFrame:
    s=pd.Series(values).astype(str); out=s.value_counts().rename_axis("Category").reset_index(name="Count"); out["Cumulative %"]=out["Count"].cumsum()/max(1,out["Count"].sum())*100; return out

def gage_rr(measurements: pd.DataFrame, part_col="Part", operator_col="Operator", value_col="Measurement") -> dict:
    req={part_col,operator_col,value_col}
    if not req<=set(measurements.columns): raise ValueError(f"Gage R&R requires {sorted(req)}")
    d=measurements.copy(); d[value_col]=pd.to_numeric(d[value_col],errors="coerce"); d=d.dropna(subset=[value_col])
    grand=d[value_col].mean(); part_means=d.groupby(part_col)[value_col].mean(); op_means=d.groupby(operator_col)[value_col].mean()
    repeat_var=float(d.groupby([part_col,operator_col])[value_col].var(ddof=1).fillna(0).mean()); part_var=float(part_means.var(ddof=1)) if len(part_means)>1 else 0.0; op_var=float(op_means.var(ddof=1)) if len(op_means)>1 else 0.0
    total_var=max(1e-12,repeat_var+part_var+op_var); return {"Repeatability SD":math.sqrt(repeat_var),"Part-to-Part SD":math.sqrt(max(part_var,0)),"Operator SD":math.sqrt(max(op_var,0)),"%GRR":repeat_var/total_var*100,"%Part":part_var/total_var*100,"Mean":float(grand)}

def one_way_anova(df: pd.DataFrame, group_col: str, value_col: str) -> dict:
    groups=[g[value_col].dropna().values for _,g in df.groupby(group_col)]
    if len(groups)<2: raise ValueError("Need at least two groups.")
    stat,p=stats.f_oneway(*groups); return {"F":float(stat),"p_value":float(p),"groups":len(groups)}

def regression_fit(df: pd.DataFrame, target: str, features: Sequence[str]) -> tuple[pd.DataFrame,dict]:
    d=df.dropna(subset=[target]+list(features)).copy()
    X=d[list(features)].apply(pd.to_numeric,errors="coerce"); y=pd.to_numeric(d[target],errors="coerce")
    mask=X.notna().all(axis=1)&y.notna(); X=X.loc[mask]; y=y.loc[mask]
    if len(X)<3: raise ValueError("Need at least three complete observations.")
    model=LinearRegression().fit(X,y); pred=model.predict(X); metrics={"R2":float(r2_score(y,pred)),"MAE":float(mean_absolute_error(y,pred)),"RMSE":float(math.sqrt(mean_squared_error(y,pred)))}
    coef=pd.DataFrame({"Feature":list(features),"Coefficient":model.coef_}); metrics["Intercept"]=float(model.intercept_); return coef,metrics

def fmea_score(df: pd.DataFrame, severity="Severity", occurrence="Occurrence", detection="Detection") -> pd.DataFrame:
    d=df.copy()
    for c in [severity,occurrence,detection]:
        d[c]=pd.to_numeric(d[c],errors="coerce")
    d["RPN"]=d[severity]*d[occurrence]*d[detection]
    return d.sort_values("RPN",ascending=False)

def weibull_analysis(failures: Sequence[float]) -> dict:
    x=pd.to_numeric(pd.Series(failures),errors="coerce").dropna().values
    if len(x)<3 or np.any(x<=0): raise ValueError("Need at least three positive failure times.")
    shape,loc,scale=stats.weibull_min.fit(x,floc=0)
    return {"Shape (Beta)":float(shape),"Scale (Eta)":float(scale),"B10 Life":float(scale*(-math.log(0.9))**(1/shape))}

def full_factorial_2level(factors: Sequence[str]) -> pd.DataFrame:
    rows=[]
    for vals in product([-1,1], repeat=len(factors)):
        rows.append(dict(zip(factors,vals)))
    return pd.DataFrame(rows)

def queue_simulation(arrival_rate: float, service_rate: float, servers: int=1, duration_min: float=1440, replications: int=10, seed: int=42) -> pd.DataFrame:
    if min(arrival_rate,service_rate,servers,duration_min,replications)<=0: raise ValueError("Rates, servers, duration and replications must be positive.")
    rows=[]; rng=np.random.default_rng(seed)
    for rep in range(replications):
        t=0.; arrivals=[]; n=int(max(1,duration_min*arrival_rate/60*1.25))
        for _ in range(n):
            t += rng.exponential(60/arrival_rate); 
            if t<=duration_min: arrivals.append(t)
        servers_heap=[0.0]*servers; heapq.heapify(servers_heap); waits=[]
        for a in arrivals:
            available=heapq.heappop(servers_heap); start=max(a,available); waits.append(start-a)
            finish=start+rng.exponential(60/service_rate); heapq.heappush(servers_heap,finish)
        rows.append({"Replication":rep+1,"Arrivals":len(arrivals),"Mean Wait Min":float(np.mean(waits) if waits else 0),"P95 Wait Min":float(np.percentile(waits,95) if waits else 0),"Utilization":float(min(1.0, len(arrivals)/(max(1,servers)*max(1,duration_min*service_rate/60))))})
    return pd.DataFrame(rows)

def agent_simulation(agents: int=20, steps: int=100, step_size: float=1.0, seed: int=42) -> pd.DataFrame:
    rng=np.random.default_rng(seed); pos=rng.uniform(-10,10,size=(agents,2)); rows=[]
    for step in range(steps):
        direction=rng.normal(size=(agents,2)); norm=np.linalg.norm(direction,axis=1,keepdims=True); direction=direction/np.maximum(norm,1e-9); pos+=direction*step_size
        rows.append({"Step":step,"Mean Distance":float(np.linalg.norm(pos,axis=1).mean()),"Max Distance":float(np.linalg.norm(pos,axis=1).max())})
    return pd.DataFrame(rows)

def system_dynamics_inventory(initial_inventory: float, demand_per_day: float, replenishment_per_day: float, feedback: float=0.15, days: int=90) -> pd.DataFrame:
    inv=float(initial_inventory); rows=[]
    for day in range(1,days+1):
        demand=max(0,demand_per_day*(1+feedback*(1000/(1000+max(inv,0))-0.5)))
        inv=max(0,inv+replenishment_per_day-demand)
        rows.append({"Day":day,"Inventory":inv,"Demand":demand,"Replenishment":replenishment_per_day})
    return pd.DataFrame(rows)

def pareto_frontier(df: pd.DataFrame, objectives: Sequence[str], minimize: Optional[Sequence[bool]]=None) -> pd.DataFrame:
    if not objectives: return df.copy()
    d=df.copy(); mins=list(minimize or [True]*len(objectives))
    mask=np.ones(len(d),dtype=bool)
    arr=d[list(objectives)].apply(pd.to_numeric,errors="coerce").to_numpy()
    for i in range(len(arr)):
        for j in range(len(arr)):
            if i==j: continue
            better_or_equal=True; strictly=False
            for k in range(len(objectives)):
                if mins[k]:
                    if arr[j,k] > arr[i,k]: better_or_equal=False; break
                    if arr[j,k] < arr[i,k]: strictly=True
                else:
                    if arr[j,k] < arr[i,k]: better_or_equal=False; break
                    if arr[j,k] > arr[i,k]: strictly=True
            if better_or_equal and strictly: mask[i]=False; break
    return d.loc[mask].reset_index(drop=True)

def robust_risk_analysis(demand_mean: float, demand_std: float, capacity: float, lead_time_mean: float, lead_time_std: float, disruption_probability: float=0.0, disruption_capacity_multiplier: float=0.6, simulations: int=5000, seed: int=42) -> dict:
    rng=np.random.default_rng(seed); demand=np.maximum(0,rng.normal(demand_mean,max(demand_std,1e-9),simulations)); lead=np.maximum(0,rng.normal(lead_time_mean,max(lead_time_std,1e-9),simulations)); shock=rng.random(simulations)<max(0,min(1,disruption_probability)); effective=np.maximum(0,capacity*np.where(shock,disruption_capacity_multiplier,1.0)); service=(demand<=effective).astype(float); exposure=np.maximum(0,demand-effective)*(1+np.maximum(0,lead-lead_time_mean)/max(lead_time_mean,1e-9))
    return {"Service Probability":float(service.mean()),"Stockout Probability":float(1-service.mean()),"P50 Exposure":float(np.percentile(exposure,50)),"P90 Exposure":float(np.percentile(exposure,90)),"P95 Exposure":float(np.percentile(exposure,95)),"P99 Exposure":float(np.percentile(exposure,99))}

def multiobjective_score(df: pd.DataFrame, weights: dict, minimize: Optional[dict]=None) -> pd.DataFrame:
    d=df.copy(); minimize=minimize or {k:True for k in weights}; score=np.zeros(len(d))
    for col,w in weights.items():
        x=pd.to_numeric(d[col],errors="coerce").astype(float); lo,hi=x.min(),x.max(); norm=(x-lo)/(hi-lo) if hi>lo else pd.Series(np.zeros(len(d)),index=d.index)
        score += float(w)*(norm if minimize.get(col,True) else 1-norm)
    d["Composite Score"]=score
    return d.sort_values("Composite Score").reset_index(drop=True)

def capital_metrics(initial_investment: float, cash_flows: Sequence[float], discount_rate: float=0.1, salvage_value: float=0.0) -> dict:
    flows=np.array([-abs(initial_investment)]+[float(x) for x in cash_flows],dtype=float); flows[-1]+=float(salvage_value)
    npv=float(sum(flows[t]/((1+discount_rate)**t) for t in range(len(flows))))
    def npv_at(r): return float(sum(flows[t]/((1+r)**t) for t in range(len(flows))))
    lo,hi=-0.99,10.0
    low_val, high_val = npv_at(lo), npv_at(hi)
    if low_val * high_val > 0:
        irr = None
    else:
        mid = 0.1
        for _ in range(200):
            mid=(lo+hi)/2; val=npv_at(mid)
            if abs(val)<1e-8: break
            if npv_at(lo)*val<=0: hi=mid
            else: lo=mid
        irr=float(mid)
    cumulative=-abs(initial_investment); payback=None
    for i,cf in enumerate(flows[1:],1):
        prev=cumulative; cumulative+=cf
        if cumulative>=0 and cf!=0:
            payback=(i-1)+(-prev)/cf; break
    return {"NPV":npv,"IRR":irr,"Payback Period":payback}

def line_balance(elements: pd.DataFrame, takt_min: float, element_col="Element", time_col="TimeMin") -> Tuple[pd.DataFrame,dict]:
    if takt_min<=0: raise ValueError("Takt must be positive.")
    d=elements.copy(); d[time_col]=pd.to_numeric(d[time_col],errors="coerce").fillna(0); d=d.sort_values(time_col,ascending=False)
    stations=[]; loads=[]
    for r in d.itertuples(index=False):
        idx=next((i for i,l in enumerate(loads) if l+float(getattr(r,time_col))<=takt_min),None)
        if idx is None: loads.append(0.0); stations.append([]); idx=len(loads)-1
        stations[idx].append({"Element":getattr(r,element_col),"TimeMin":float(getattr(r,time_col))}); loads[idx]+=float(getattr(r,time_col))
    out=[]; 
    for i,(items,load) in enumerate(zip(stations,loads),1):
        out.append({"Station":f"S{i}","Load Min":load,"Utilization %":load/takt_min*100,"Elements":", ".join(x["Element"] for x in items)})
    return pd.DataFrame(out),{"Stations":len(out),"Balance Efficiency %":sum(loads)/(len(loads)*takt_min)*100,"Idle Min":sum(len(loads)*[takt_min][0]-sum(loads) for _ in [0])}

def staffing_capacity(staff: int, minutes_per_shift: float, productive_pct: float, days: int=1) -> dict:
    productive=max(0,min(100,float(productive_pct))); capacity=max(0,int(staff))*minutes_per_shift*(productive/100)*days
    return {"Staff":int(staff),"Available Min":staff*minutes_per_shift*days,"Productive Min":capacity,"Productive %":productive}

def sustainability_accounting(df: pd.DataFrame) -> pd.DataFrame:
    cols=set(df.columns); required={"Activity","Scope","Quantity","EmissionFactor"}
    if not required<=cols: raise ValueError(f"Sustainability data requires {sorted(required)}")
    d=df.copy(); d["Quantity"]=pd.to_numeric(d["Quantity"],errors="coerce").fillna(0); d["EmissionFactor"]=pd.to_numeric(d["EmissionFactor"],errors="coerce").fillna(0); d["tCO2e"]=d["Quantity"]*d["EmissionFactor"]/1000
    if "Energy_kWh" in d.columns: d["Energy_kWh"]=pd.to_numeric(d["Energy_kWh"],errors="coerce").fillna(0)
    if "Water_m3" in d.columns: d["Water_m3"]=pd.to_numeric(d["Water_m3"],errors="coerce").fillna(0)
    if "Waste_kg" in d.columns: d["Waste_kg"]=pd.to_numeric(d["Waste_kg"],errors="coerce").fillna(0)
    return d

def lca_summary(df: pd.DataFrame) -> pd.DataFrame:
    d=sustainability_accounting(df); group=[c for c in ["LifeCycleStage","Scope"] if c in d.columns] or ["Scope"]; return d.groupby(group,as_index=False)["tCO2e"].sum()

def benchmark_compare(actual: pd.DataFrame, benchmarks: pd.DataFrame, metric_col="Metric", actual_col="Actual", benchmark_col="Benchmark") -> pd.DataFrame:
    x=actual.merge(benchmarks,on=metric_col,how="left",suffixes=("","_bench")); x["Delta"]=pd.to_numeric(x[actual_col],errors="coerce")-pd.to_numeric(x[benchmark_col],errors="coerce"); x["Gap %"]=x["Delta"]/pd.to_numeric(x[benchmark_col],errors="coerce").replace(0,np.nan)*100; return x

def create_decision_card(title: str, module: str, metrics: dict, assumptions: dict, uncertainty: dict, status="Proposed") -> dict:
    return {"title":title,"module":module,"metrics":metrics,"assumptions":assumptions,"uncertainty":uncertainty,"status":status,"created_at":_now()}

def save_decision_card(card: dict, username: str, db_path="enterprise_full_workspace.db") -> str:
    """Persist one Decision Center card into the shared decision lifecycle ledger."""
    did="DEC-"+hashlib.sha256(json.dumps(card,sort_keys=True,default=str).encode()).hexdigest()[:12].upper()
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        c.execute("BEGIN IMMEDIATE")
        dependencies, dependency_status = _resolve_legacy_dataset_dependencies(c, card)
        if dependency_status == "STALE":
            raise ValueError("Cannot register a new decision from a stale dataset version. Reload the current dataset and rerun the decision analysis.")
        c.execute(
            """INSERT OR REPLACE INTO platform_decisions(
                decision_id,title,module,metrics_json,assumptions_json,uncertainty_json,
                created_by,created_at,status,dataset_dependencies_json,
                dataset_dependency_status,stale_dataset_dependencies_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                did,card["title"],card["module"],json.dumps(card["metrics"],default=str),
                json.dumps(card["assumptions"],default=str),json.dumps(card["uncertainty"],default=str),
                username,card["created_at"],card["status"],
                json.dumps(dependencies,sort_keys=True),dependency_status,"[]",
            ),
        )
        c.commit()

    # Mirror the same decision ID into the experience lifecycle so
    # implementation, actual results, variance and lessons are not stored in
    # a second unrelated decision namespace.
    try:
        from industrial_experience import ensure_experience_db
        ensure_experience_db(db_path)
        lifecycle_status = {"Under Review": "Review"}.get(str(card.get("status")), str(card.get("status", "Draft")))
        with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
            c.execute("BEGIN IMMEDIATE")
            platform_lineage = c.execute(
                """SELECT dataset_dependencies_json,dataset_dependency_status,
                          stale_dataset_dependencies_json
                   FROM platform_decisions WHERE decision_id=?""",
                (did,),
            ).fetchone()
            mirror_dependencies_json = str(platform_lineage[0] or "[]") if platform_lineage else json.dumps(dependencies, sort_keys=True)
            mirror_dependency_status = str(platform_lineage[1] or dependency_status) if platform_lineage else dependency_status
            mirror_stale_json = str(platform_lineage[2] or "[]") if platform_lineage else "[]"
            c.execute(
                """INSERT OR REPLACE INTO experience_decisions(
                    decision_id,title,module,status,metrics_json,assumptions_json,
                    uncertainty_json,owner,created_at,updated_at,dataset_dependencies_json,
                    dataset_dependency_status,stale_dataset_dependencies_json
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    did,
                    str(card.get("title", ""))[:180],
                    str(card.get("module", "Engineering Decision Center"))[:120],
                    lifecycle_status[:40],
                    json.dumps(card.get("metrics", {}), default=str),
                    json.dumps(card.get("assumptions", {}), default=str),
                    json.dumps(card.get("uncertainty", {}), default=str),
                    str(username),
                    str(card.get("created_at") or _now()),
                    _now(),
                    mirror_dependencies_json,
                    mirror_dependency_status,
                    mirror_stale_json,
                ),
            )
            c.commit()
    except Exception:
        # The platform decision remains persisted; lifecycle mirroring must
        # never erase or invalidate the governed card itself.
        pass
    return did

def save_model_snapshot(
    name: str,
    model_type: str,
    parameters: dict,
    data_hash: str,
    username: str,
    assumptions: dict,
    status="Draft",
    db_path="enterprise_full_workspace.db",
    solver_version: str = "",
    result_hash: str = "",
    version: str = "1.0.0",
    dataset_id: str = "",
    run_id: str = "",
) -> str:
    base = f"{name}|{json.dumps(parameters,sort_keys=True,default=str)}|{data_hash}|{version}|{solver_version}|{result_hash}|{dataset_id}|{run_id}"
    mid = "MOD-" + hashlib.sha256(base.encode()).hexdigest()[:12].upper()
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        c.execute("BEGIN IMMEDIATE")
        dependency_payload = {"dataset_id": dataset_id, "data_hash": data_hash} if dataset_id else {}
        dependencies, dependency_status = _resolve_legacy_dataset_dependencies(c, dependency_payload)
        if dependency_status == "STALE":
            raise ValueError("Cannot register a new model snapshot against a stale dataset version. Reload the current dataset and rerun the model.")
        c.execute(
            """
            INSERT OR REPLACE INTO platform_models
            (model_id,name,version,model_type,parameters_json,data_hash,assumptions_json,created_by,created_at,status,solver_version,result_hash,dataset_id,run_id,dataset_dependencies_json,dataset_dependency_status,stale_dataset_dependencies_json)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                mid, name, str(version or "1.0.0"), model_type,
                json.dumps(parameters, default=str), data_hash,
                json.dumps(assumptions, default=str), username, _now(), status,
                solver_version, result_hash, dataset_id, run_id,
                json.dumps(dependencies,sort_keys=True), dependency_status, "[]",
            ),
        )
        c.commit()
    return mid

EXPERIMENT_METRIC_COLUMNS = ("Cost", "Service", "Risk", "Inventory", "Carbon")


def analyze_experiment_scenarios(
    scenarios: pd.DataFrame,
    baseline_scenario: Optional[str] = None,
) -> pd.DataFrame:
    """Validate scenario inputs and calculate deltas against an explicit baseline.

    The function is deliberately independent of Streamlit so scenario
    validation and calculations can be covered by regression tests.
    """
    if not isinstance(scenarios, pd.DataFrame):
        scenarios = pd.DataFrame(scenarios)
    if scenarios.empty:
        raise ValueError("Add at least one scenario before analyzing the experiment.")
    if "Scenario" not in scenarios.columns:
        raise ValueError("The scenario table must include a 'Scenario' column.")

    result = scenarios.copy(deep=True)
    names = result["Scenario"].fillna("").astype(str).str.strip()
    if names.eq("").any():
        raise ValueError("Every scenario needs a non-empty name.")
    if names.duplicated().any():
        duplicates = names[names.duplicated(keep=False)].drop_duplicates().tolist()
        raise ValueError("Scenario names must be unique. Rename: " + ", ".join(duplicates))
    result["Scenario"] = names

    numeric_columns = [column for column in EXPERIMENT_METRIC_COLUMNS if column in result.columns]
    if not numeric_columns:
        raise ValueError(
            "Include at least one numeric KPI column: Cost, Service, Risk, Inventory or Carbon."
        )

    for column in numeric_columns:
        converted = pd.to_numeric(result[column], errors="coerce")
        invalid = result[column].notna() & converted.isna()
        if invalid.any():
            raise ValueError(f"'{column}' contains non-numeric values. Correct those cells and retry.")
        if converted.notna().sum() == 0:
            raise ValueError(f"'{column}' needs at least one numeric value.")
        result[column] = converted

    if baseline_scenario is None:
        baseline_scenario = str(result.iloc[0]["Scenario"])
    baseline_matches = result.index[result["Scenario"].eq(str(baseline_scenario))].tolist()
    if not baseline_matches:
        raise ValueError(f"Baseline scenario '{baseline_scenario}' is not in the scenario table.")
    baseline_index = baseline_matches[0]
    baseline = result.loc[baseline_index]

    for column in numeric_columns:
        baseline_value = baseline[column]
        if pd.isna(baseline_value):
            raise ValueError(
                f"The baseline scenario has no numeric value for '{column}'. "
                "Enter a baseline value or choose another baseline."
            )
        result[f"{column}Delta"] = result[column] - float(baseline_value)

    result["Baseline"] = result["Scenario"].eq(str(baseline_scenario))
    return result


def save_experiment(name: str, module: str, scenarios: list, results: dict, username: str, db_path="enterprise_full_workspace.db") -> str:
    """Persist a complete experiment record using the explicit table schema."""
    # Nanosecond entropy prevents rapid repeated saves from colliding when
    # multiple runs occur within the same second.
    created_at = _now()
    eid = "EXP-" + hashlib.sha256(
        f"{name}|{module}|{username}|{time.time_ns()}".encode("utf-8")
    ).hexdigest()[:12].upper()
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        c.execute("BEGIN IMMEDIATE")
        dependencies, dependency_status = _resolve_legacy_dataset_dependencies(c, scenarios, results)
        if dependency_status == "STALE":
            raise ValueError("Cannot save an experiment from a stale dataset version. Reload the current dataset and rerun the experiment.")
        c.execute(
            """INSERT INTO platform_experiments
               (experiment_id, name, module, scenarios_json, results_json, created_by, created_at,
                dataset_dependencies_json,dataset_dependency_status,stale_dataset_dependencies_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                eid, name, module,
                json.dumps(scenarios, default=str),
                json.dumps(results, default=str),
                username, created_at,
                json.dumps(dependencies,sort_keys=True), dependency_status, "[]",
            ),
        )
        c.commit()
    return eid

def export_pdf(title: str, tables: Sequence[Tuple[str,pd.DataFrame]], figures: Sequence[Tuple[str,Any]]=()) -> bytes:
    """Build a paginated PDF without silently truncating source tables."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle, Image
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch

    out = io.BytesIO()
    # Landscape reports need a wider usable canvas: with the default 1-inch
    # side margins, a two-column table's text anchors span only ~349 pt on an
    # 842-pt page, making the report look unnecessarily narrow. Keep modest
    # margins so tabular columns use the page width while retaining vertical
    # room for pagination and repeated headers.
    doc = SimpleDocTemplate(
        out,
        pagesize=landscape(A4),
        leftMargin=0.25 * inch,
        rightMargin=0.25 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
    )
    styles = getSampleStyleSheet()
    story = [Paragraph(html.escape(str(title or ""), quote=False), styles["Title"]), Spacer(1, 8)]
    for label, df in tables:
        safe = df.fillna("").astype(str)
        story.append(Paragraph(html.escape(str(label), quote=False), styles["Heading2"]))
        if len(safe.columns):
            # LongTable repeats the column header on every page and splits rows
            # across pages instead of dropping rows beyond a fixed preview cap.
            # Explicitly occupy the usable landscape width. ReportLab's
            # inferred widths can otherwise leave a two-column report as a
            # narrow strip centered on the page.
            column_count = len(safe.columns)
            table = LongTable(
                [list(safe.columns)] + safe.values.tolist(),
                colWidths=[doc.width / column_count] * column_count,
                repeatRows=1,
                splitByRow=1,
            )
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), .25, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
            ]))
            story += [table, Spacer(1, 8)]
    for label, fig in figures:
        safe_label = html.escape(str(label), quote=False)
        try:
            png = fig.to_image(format="png", width=1200, height=650, scale=2)
            story += [
                Paragraph(safe_label, styles["Heading2"]),
                Image(io.BytesIO(png), width=10.5 * inch, height=5.7 * inch),
            ]
        except Exception:
            # Keep the report complete and explain the missing static chart,
            # rather than failing the entire PDF export.
            story += [Paragraph(
                f"{safe_label} (static chart rendering was unavailable; include the underlying table where supplied)",
                styles["Normal"],
            )]
    doc.build(story)
    return out.getvalue()


def export_pptx(title: str, tables: Sequence[Tuple[str,pd.DataFrame]], figures: Sequence[Tuple[str,Any]]=()) -> bytes:
    """Build a widescreen PowerPoint report with complete, continued tables."""
    from pptx import Presentation
    from pptx.util import Inches
    from pptx.enum.text import MSO_ANCHOR

    prs = Presentation()
    # Report content below uses 16:9 coordinates; set the page size explicitly
    # instead of inheriting python-pptx's 4:3 default template dimensions.
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)

    def set_report_title(slide, text: str):
        title_shape = slide.shapes.title
        title_shape.text = str(text or "Shoir-IE Report")[:180]
        title_shape.left = Inches(.25)
        title_shape.top = Inches(.15)
        title_shape.width = Inches(12.8)
        title_shape.height = Inches(1.0)
        return title_shape

    cover = prs.slides.add_slide(prs.slide_layouts[0])
    cover_title = cover.shapes.title
    cover_title.text = str(title or "Shoir-IE Report")
    cover_title.left = Inches(.5)
    cover_title.top = Inches(2.15)
    cover_title.width = Inches(12.333333)
    cover_title.height = Inches(1.15)
    cover_title.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    subtitle = cover.placeholders[1]
    subtitle.text = "Shoir-IE Industrial Decision Platform"
    subtitle.left = Inches(.5)
    subtitle.top = Inches(3.55)
    subtitle.width = Inches(12.333333)
    subtitle.height = Inches(.8)
    subtitle.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE

    for label, fig in figures:
        safe_label = str(label or "Chart")[:180]
        try:
            png = fig.to_image(format="png", width=1600, height=900, scale=2)
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            set_report_title(slide, safe_label)
            # Keep a 16:9 chart proportion and leave an explicit title gap.
            chart_width = 10.2
            chart_height = chart_width * 9 / 16
            chart_left = (13.333333 - chart_width) / 2
            slide.shapes.add_picture(
                io.BytesIO(png), Inches(chart_left), Inches(1.3),
                width=Inches(chart_width), height=Inches(chart_height),
            )
        except Exception:
            # A missing chart image should not silently vanish from a delivered deck.
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            set_report_title(slide, safe_label)
            box = slide.shapes.add_textbox(Inches(.6), Inches(1.6), Inches(12.0), Inches(2.0))
            box.text_frame.text = (
                "The chart image could not be rendered in this export environment. "
                "Retry with chart-rendering support enabled, and include the related data table for a traceable result."
            )

    # Ten data rows plus the header leave enough vertical room for
    # readable text in LibreOffice/PowerPoint renderers. Do not rely on
    # shape-level bounds alone: explicitly size each cell row and text.
    max_data_rows_per_slide = 10
    for label, df in tables:
        safe = df.fillna("").astype(str)
        base_label = str(label or "Data")
        if len(safe):
            chunks = [
                safe.iloc[offset:offset + max_data_rows_per_slide]
                for offset in range(0, len(safe), max_data_rows_per_slide)
            ]
        else:
            # Preserve the header-only table as a usable empty-state export.
            chunks = [safe]
        for chunk_index, chunk in enumerate(chunks):
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            slide_title = base_label if chunk_index == 0 else f"{base_label} (continued {chunk_index + 1})"
            set_report_title(slide, slide_title)
            rows = len(chunk) + 1
            cols = max(1, len(chunk.columns))
            table = slide.shapes.add_table(
                rows, cols, Inches(.25), Inches(1.4), Inches(12.8), Inches(5.5)
            ).table
            # Fixed row heights and explicit text styling avoid the last
            # row being clipped by renderer-specific auto-fit behavior.
            table_height = Inches(5.2)
            table.rows[0].height = Inches(.42)
            data_row_height = Inches(.46)
            for row_index in range(1, rows):
                table.rows[row_index].height = data_row_height
            for j, col in enumerate(chunk.columns):
                table.cell(0, j).text = str(col)
            for i, row in enumerate(chunk.itertuples(index=False), 1):
                for j, val in enumerate(row):
                    table.cell(i, j).text = str(val)
            for row_index in range(rows):
                for cell in table.rows[row_index].cells:
                    cell.margin_top = Inches(.025)
                    cell.margin_bottom = Inches(.025)
                    cell.margin_left = Inches(.06)
                    cell.margin_right = Inches(.06)
                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    for paragraph in cell.text_frame.paragraphs:
                        for run in paragraph.runs:
                            run.font.size = Inches(.14)
            # Check effective row extents, not just the containing shape.
            assert sum(r.height for r in table.rows) <= table_height
    payload = io.BytesIO()
    prs.save(payload)
    return payload.getvalue()

def _normalize_render_export_args(figures, tier, username):
    """Accept the legacy (module, tables, tier, username) calling convention safely.

    The export function originally placed figures before tier. A large set of
    existing module renderers still pass tier as the third positional argument.
    Without normalization, the tier string is treated as a figure list, while
    export entitlement checks silently fall back to Starter.
    """
    if isinstance(figures, str):
        legacy_tier = figures
        # When a fourth positional argument was supplied, Python places that
        # username in tier. A keyword username remains in username.
        if tier is not None:
            username = tier
        figures = ()
        tier = legacy_tier
    elif tier is None:
        tier = "Starter"
    return figures, str(tier or "Starter"), str(username or "unknown")


def render_export_bar(module: str, tables: Sequence[Tuple[str,pd.DataFrame]], figures: Sequence[Tuple[str,Any]]=(), tier: Optional[str]=None, username: str="unknown"):
    import streamlit as st
    figures, tier, username = _normalize_render_export_args(figures, tier, username)
    from shoir_upgrade import build_excel_report
    if not tables: return
    st.markdown("---")
    st.subheader("📤 Results & Executive Exports")
    st.caption("Every module keeps its working results available and uses a verified data-first export path.")
    a,b,c=st.columns(3)
    slug=re.sub(r"[^A-Za-z0-9]+","_",module).strip("_").lower() or "module"
    with a:
        x=None
        try:
            x=build_excel_report("Shoir-IE | "+module,tables,figures)
            if isinstance(x,(bytearray,memoryview)): x=bytes(x)
            if not isinstance(x,bytes) or not x: raise ValueError("Empty XLSX payload")
        except Exception:
            try:
                x=build_excel_report("Shoir-IE | "+module,[(str(n), d.copy(deep=True) if isinstance(d,pd.DataFrame) else pd.DataFrame(d)) for n,d in tables],[])
            except Exception:
                x=None
        if x:
            if st.download_button("📊 Download Excel",x,f"shoir_ie_{slug}.xlsx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",type="primary",use_container_width=True):
                log_security_event(username,"report_export",module+"|xlsx")
        else:
            st.error("Excel export could not be generated for this result set.")
    with b:
        if tier_allows(tier,"Enterprise"):
            try:
                y=export_pdf("Shoir-IE | "+module,tables,figures)
                if st.download_button("📄 Download PDF",y,f"shoir_ie_{slug}.pdf","application/pdf",use_container_width=True): log_security_event(username,"report_export",module+"|pdf")
            except Exception:
                st.warning("PDF export could not be generated for this result set.")
        else: st.info("PDF export: Enterprise")
    with c:
        if tier_allows(tier,"Enterprise"):
            try:
                z=export_pptx("Shoir-IE | "+module,tables,figures)
                if st.download_button("📽️ Download PowerPoint",z,f"shoir_ie_{slug}.pptx","application/vnd.openxmlformats-officedocument.presentationml.presentation",use_container_width=True): log_security_event(username,"report_export",module+"|pptx")
            except Exception:
                st.warning("PowerPoint export could not be generated for this result set.")
        else: st.info("PowerPoint: Enterprise")

MODULE_TABLE_KEYS = {
    "Engineering Validation Center":["validation_df"],
    "Industrial Data Model & Digital Thread":["thread_df","thread_rel"],
    "Advanced Planning & Scheduling":["aps_demand","aps_bom","aps_orders"],
    "Manufacturing Execution System":["mes_wo_df","mes_events_df","mes_oee_df"],
    "Quality Engineering & Reliability":["quality_df","msa_df","anova_df","fmea_df"],
    "Industrial Simulation Lab":[],
    "3D Factory Designer":["factory3d_df"],
    "Industrial Connectivity Hub":["conn_df"],
    "Multi-Objective Optimization":["multiobj_df","multiobj_result","pareto","optimization_pareto_df","optimization_result_df"],
    "Robust & Resilient Optimization":["robust_df","robust_result_df"],
    "Engineering Model Registry":["model_registry_df"],
    "Experiment Lab":["research_scenario_lab_matrix","experiment_df","experiment_doe_design","experiment_factorial_effects","experiment_factorial_summary","experiment_mc_results","experiment_mc_result_summary","experiment_bootstrap_results","experiment_bootstrap_summary","experiment_replication_summary","experiment_sensitivity_results"],
    "Industrial Data Platform":[],
    "Capital Investment & Engineering Economics":["capex_df"],
    "Workforce Engineering":["work_elements","skills_df"],
    "Industrial Sustainability & LCA":["sustain_df"],
    "Benchmarking & Engineering Standards":["benchmark_actual","benchmark_targets"],
    "Live Industrial Digital Twin":["twin_tel"],
    "Enterprise Security & Governance":["security_roles"],
}

def _module_slug(module: str) -> str:
    return re.sub(r"[^a-z0-9]+","_",module.lower()).strip("_")

def module_reset(module: str, st) -> None:
    for key in MODULE_TABLE_KEYS.get(module, []):
        _industrial_platform_session_state().pop(key, None)
        _industrial_platform_session_state().pop(key.replace("_df","_editor"), None)
    slug=_module_slug(module)
    for key in list(_industrial_platform_session_state().keys()):
        if str(key).startswith(f"{slug}_"):
            _industrial_platform_session_state().pop(key,None)

def render_module_data_exchange(module: str, st, tier: str, username: str) -> None:
    """Provide one consistent, safe import/activation surface for every module.

    Specialist modules can consume compatible tables through MODULE_TABLE_KEYS;
    modules without an explicit table contract can still publish the imported
    frame to the shared industrial dataset used by workbook/Copilot surfaces.
    """
    slug = _module_slug(module)
    table_keys = list(MODULE_TABLE_KEYS.get(module, []))
    target_exists = any(isinstance(_industrial_platform_session_state().get(key), pd.DataFrame) for key in table_keys)

    with st.expander("📥 Import / activate module data", expanded=not target_exists):
        st.caption(
            "Bring Excel, CSV, TSV or TXT data directly into this module. "
            "Nothing is overwritten until you explicitly apply or activate it."
        )
        up = st.file_uploader(
            "Choose a dataset",
            type=["xlsx", "xlsm", "xls", "csv", "tsv", "txt"],
            key=f"{slug}_first_upload",
            help="Workbook files expose their sheets before activation; delimited files are loaded as a single table.",
        )
        if up is not None:
            try:
                from shoir_upgrade import read_uploaded_workbook
                books = read_uploaded_workbook(up.getvalue(), up.name)
                if not books:
                    raise ValueError("No readable sheets/tables were found in the uploaded file.")
                sheet = st.selectbox("Source sheet / table", list(books), key=f"{slug}_import_sheet")
                imported_frame = books[sheet].copy(deep=True)
                if imported_frame.empty:
                    st.warning("The selected sheet contains no rows.")
                else:
                    _industrial_platform_session_state()[f"{slug}_import_df"] = imported_frame
                    _industrial_platform_session_state()[f"{slug}_import_source"] = f"{up.name} · {sheet}"
            except Exception as exc:
                st.error(f"Import failed safely: {type(exc).__name__}: {exc}")

        imported = _industrial_platform_session_state().get(f"{slug}_import_df")
        if isinstance(imported, pd.DataFrame) and not imported.empty:
            source = _industrial_platform_session_state().get(f"{slug}_import_source", "Imported dataset")
            st.success(f"{source} · {len(imported):,} rows × {len(imported.columns):,} columns staged.")
            st.dataframe(imported.head(12), use_container_width=True, hide_index=True)

            actions = st.columns(2)
            if target_exists:
                with actions[0]:
                    if st.button("🔄 Apply to module tables", use_container_width=True, key=f"{slug}_apply_import"):
                        applied = 0
                        for key in table_keys:
                            target = _industrial_platform_session_state().get(key)
                            if isinstance(target, pd.DataFrame) and len(set(imported.columns) & set(target.columns)):
                                _industrial_platform_session_state()[key] = align_imported_table(imported, target)
                                _industrial_platform_session_state().pop(key.replace("_df", "_editor"), None)
                                applied += 1
                        if applied:
                            _industrial_platform_session_state()["universal_active_dataset"] = imported.copy(deep=True)
                            _industrial_platform_session_state()["industrial_workbook_current_df"] = imported.copy(deep=True)
                            _industrial_platform_session_state()["shoir_data_status"] = "IMPORTED"
                            _industrial_platform_session_state()["shoir_data_source"] = source
                            st.success(f"Imported data applied to {applied} compatible module table(s).")
                            st.rerun()
                        else:
                            st.warning("The uploaded columns do not match this module's editable tables.")
            else:
                with actions[0]:
                    st.info("This module does not expose a dedicated table contract; the imported data can still drive shared platform analysis.")

            with actions[1]:
                if st.button("⚡ Activate as shared dataset", type="primary", use_container_width=True, key=f"{slug}_activate_import"):
                    _industrial_platform_session_state()["universal_active_dataset"] = imported.copy(deep=True)
                    _industrial_platform_session_state()["industrial_workbook_current_df"] = imported.copy(deep=True)
                    _industrial_platform_session_state()["shoir_data_status"] = "IMPORTED"
                    _industrial_platform_session_state()["shoir_data_source"] = source
                    _industrial_platform_session_state()["shoir_data_source_key"] = f"module:{slug}"
                    _industrial_platform_session_state()["shoir_data_version"] = f"module-import:{datetime.now().strftime('%Y%m%d-%H%M%S')}"
                    st.success("Dataset activated in the shared industrial workspace. Downstream shared surfaces can now reuse it.")

    with st.expander("⚙️ Module workspace controls", expanded=False):
        st.caption("Reset only this module's transient state; durable account, dataset and project records remain untouched.")
        if st.button("↩️ Reset module workspace", use_container_width=True, key=f"{slug}_reset"):
            module_reset(module, st)
            st.rerun()

def ml_demand_forecast(
    df: pd.DataFrame,
    date_col: str,
    target_col: str,
    external_cols: Sequence[str] = (),
    horizon: int = 12,
) -> tuple[pd.DataFrame, dict]:
    """Backward-compatible wrapper around the generalized forecasting engine."""
    forecast, metrics = engineering_forecast(
        df, date_col, target_col, external_cols, horizon=int(horizon)
    )
    out = forecast.loc[forecast["Series"].astype(str).eq("Forecast")].copy()
    # Preserve the legacy R2 key while exposing the richer in-sample/holdout metrics.
    if "R2" not in metrics and "R2 (in-sample)" in metrics:
        metrics["R2"] = metrics["R2 (in-sample)"]
    return out.drop(columns=["Series"], errors="ignore"), metrics


def save_scenario(name: str, parent_name: str, parameters: dict, kpis: dict, username: str, db_path="enterprise_full_workspace.db") -> str:
    sid="SCN-"+hashlib.sha256((name+username).encode()).hexdigest()[:12].upper()
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c:
        c.execute("BEGIN IMMEDIATE")
        dependencies, dependency_status = _resolve_legacy_dataset_dependencies(c, parameters, kpis)
        if dependency_status == "STALE":
            raise ValueError("Cannot save a scenario from a stale dataset version. Reload the current dataset and rerun the scenario.")
        c.execute(
            """INSERT OR REPLACE INTO platform_scenarios(
                scenario_id,name,parent_name,parameters_json,kpis_json,created_by,created_at,
                dataset_dependencies_json,dataset_dependency_status,stale_dataset_dependencies_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                sid,name,parent_name,json.dumps(parameters,default=str),json.dumps(kpis,default=str),
                username,_now(),json.dumps(dependencies,sort_keys=True),dependency_status,"[]",
            ),
        )
        c.commit()
    return sid

def scenario_table(db_path="enterprise_full_workspace.db") -> pd.DataFrame:
    with sqlite3.connect(db_path, factory=ClosingSQLiteConnection) as c: return pd.read_sql("SELECT * FROM platform_scenarios ORDER BY created_at DESC",c)

def predictive_maintenance_score(df: pd.DataFrame) -> pd.DataFrame:
    req={"Asset","Temperature","Vibration","RuntimeHours"}
    if not req<=set(df.columns): raise ValueError(f"Maintenance scoring requires {sorted(req)}")
    d=df.copy()
    for col in ["Temperature","Vibration","RuntimeHours"]: d[col]=pd.to_numeric(d[col],errors="coerce").fillna(0)
    d["Risk Score"]=0.35*(d["Temperature"]/(d["Temperature"].abs().median()+1e-9)).clip(0,2)*50 + 0.45*(d["Vibration"]/(d["Vibration"].abs().median()+1e-9)).clip(0,2)*50 + 0.20*(d["RuntimeHours"]/(d["RuntimeHours"].abs().median()+1e-9)).clip(0,2)*50
    d["Risk Score"]=d["Risk Score"].clip(0,100); d["Maintenance Action"]=np.select([d["Risk Score"]>=75,d["Risk Score"]>=50],["Inspect / schedule maintenance","Monitor closely"],default="Normal monitoring")
    return d.sort_values("Risk Score",ascending=False)

def currency_convert(df: pd.DataFrame, amount_col: str, currency_col: str, base_currency: str, rates: dict) -> pd.DataFrame:
    if amount_col not in df.columns or currency_col not in df.columns: raise ValueError("Currency conversion requires amount and currency columns.")
    d=df.copy(); d[amount_col]=pd.to_numeric(d[amount_col],errors="coerce").fillna(0); d[currency_col]=d[currency_col].astype(str).str.upper()
    d["Base Amount"]=d.apply(lambda r: r[amount_col]/float(rates[r[currency_col]]) if r[currency_col] in rates and float(rates[r[currency_col]])>0 else np.nan,axis=1)
    d["Base Currency"]=base_currency.upper(); return d

def _safe_df(value: Any, default: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Return only a real DataFrame; never pass widget/session-state scalars to st.dataframe."""
    if isinstance(value, pd.DataFrame):
        return value
    if isinstance(value, (list, tuple)):
        try:
            candidate = pd.DataFrame(value)
            return candidate
        except Exception:
            pass
    if isinstance(value, dict):
        # A scalar result dict is one record; nested objects become strings safely.
        try:
            return pd.DataFrame([value])
        except Exception:
            pass
    return default.copy() if isinstance(default, pd.DataFrame) else pd.DataFrame()

def sanitize_module_session_state(st) -> None:
    """Migrate/clear legacy result keys created by previous Shoir-IE releases."""
    legacy_result_keys = {
        "sim_des": "sim_des_result",
        "sim_agent": "sim_agent_result",
        "factory3d_dist": "factory3d_dist_result",
    }
    for old_key, new_key in legacy_result_keys.items():
        if old_key in _industrial_platform_session_state():
            legacy_value = _industrial_platform_session_state().get(old_key)
            # A prior release sometimes used the same key for a button and a result.
            # Preserve a valid DataFrame under the new key; otherwise discard only the
            # incompatible widget scalar/object.
            if isinstance(legacy_value, pd.DataFrame) and new_key not in _industrial_platform_session_state():
                _industrial_platform_session_state()[new_key] = legacy_value.copy(deep=True)
            if not isinstance(legacy_value, pd.DataFrame):
                _industrial_platform_session_state().pop(old_key, None)

    if "quality_spc" in _industrial_platform_session_state() and not isinstance(_industrial_platform_session_state().get("quality_spc"), dict):
        _industrial_platform_session_state().pop("quality_spc", None)
    if "quality_limits" in _industrial_platform_session_state() and not isinstance(_industrial_platform_session_state().get("quality_limits"), dict):
        _industrial_platform_session_state().pop("quality_limits", None)

    # Legacy AGV collections can contain records from older schemas.
    fleet = _industrial_platform_session_state().get("agv_fleet")
    if isinstance(fleet, list):
        normalized = []
        seen = set()
        for idx, item in enumerate(fleet):
            if not isinstance(item, dict):
                continue
            agv_id = str(item.get("agv_id") or item.get("id") or item.get("ID") or f"AGV-{idx+1:02d}").strip()
            if not agv_id or agv_id in seen:
                agv_id = f"AGV-{idx+1:02d}"
            seen.add(agv_id)
            try: battery = float(item.get("battery", item.get("battery_pct", 100)))
            except Exception: battery = 100.0
            try: x = float(item.get("x", 50))
            except Exception: x = 50.0
            try: y = float(item.get("y", 45))
            except Exception: y = 45.0
            normalized.append({
                "agv_id": agv_id,
                "task": str(item.get("task") or item.get("mission") or "Unassigned"),
                "battery": max(0.0, min(100.0, battery)),
                "status": str(item.get("status") or "Idle"),
                "x": x,
                "y": y,
            })
        _industrial_platform_session_state()["agv_fleet"] = normalized

def _dataset_profile_figures(
    df: pd.DataFrame,
    dataset_name: str = "Dataset",
    max_numeric_charts: int = 3,
) -> list[tuple[str, Any]]:
    """Build bounded, labelled quality plots without changing source data."""
    if not isinstance(df, pd.DataFrame) or df.empty or len(df.columns) == 0:
        return []
    import plotly.express as px

    figures: list[tuple[str, Any]] = []
    missing = (
        df.isna().mean().mul(100.0)
        .rename("Missing (%)")
        .rename_axis("Column")
        .reset_index()
        .sort_values("Missing (%)", ascending=False, kind="stable")
    )
    missing_figure = px.bar(
        missing,
        x="Column",
        y="Missing (%)",
        title=f"{dataset_name} · Missing values by column",
        hover_data={"Missing (%)": ":.2f"},
    )
    missing_figure.update_layout(
        xaxis_title="Source column",
        yaxis_title="Missing values (%)",
        template="plotly_white",
    )
    figures.append(("Missingness", missing_figure))

    numeric_columns = list(df.select_dtypes(include=[np.number]).columns)
    for column in numeric_columns[:max(0, int(max_numeric_charts))]:
        values = pd.to_numeric(df[column], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        ).dropna()
        if values.empty:
            continue
        if len(values) > 100_000:
            values = values.sample(n=100_000, random_state=42)
        distribution = pd.DataFrame({str(column): values})
        figure = px.histogram(
            distribution,
            x=str(column),
            nbins=30,
            title=f"{dataset_name} · Distribution of {column}",
        )
        figure.update_layout(
            xaxis_title=f"{column} (source unit)",
            yaxis_title="Observations",
            template="plotly_white",
        )
        figures.append((f"Distribution · {column}", figure))
    return figures


def _render_dataset_profile(
    df: pd.DataFrame,
    dataset_name: str,
    key_prefix: str,
) -> None:
    """Render quality metrics and real Plotly figures for the selected dataset."""
    import streamlit as st

    quality = data_quality_report(df)
    metric_columns = st.columns(4)
    metric_columns[0].metric("Data quality score", f"{quality['score']:.1f}/100")
    metric_columns[1].metric("Rows", f"{quality['rows']:,}")
    metric_columns[2].metric("Columns", f"{quality['columns']:,}")
    metric_columns[3].metric("Missing values", f"{quality['missing_pct']:.2f}%")
    if quality["issues"]:
        st.warning("Data-quality observations: " + "; ".join(quality["issues"][:6]))
    else:
        st.success("No missing-value or duplicate-row threshold warnings were detected.")
    st.caption(
        "Plots are descriptive summaries of the imported values. They do not imply "
        "process capability, causation, forecasting or a verified engineering conclusion."
    )
    for index, (label, figure) in enumerate(_dataset_profile_figures(df, dataset_name)):
        st.plotly_chart(
            figure,
            use_container_width=True,
            key=f"{key_prefix}_{index}",
        )


def render_module(module: str, tier: str, username: str):
    import streamlit as st
    import plotly.express as px
    init_platform_db()
    sanitize_module_session_state(st)

    required=next((x["tier"] for x in PLATFORM_CATALOG if x["name"]==module),None)
    if required and not tier_allows(tier,required):
        st.warning(f"🔒 {module} requires {required}. Your current tier is {tier}. Open Subscriptions to review upgrade options.")
        return
    if module == "Industrial Resource Intelligence":
        from shoir_resource_intelligence_ui import render_resource_intelligence_workbench
        render_resource_intelligence_workbench(st, user=username, tier=tier)
        return
    if module == "Industrial Data Platform":
        from shoir_tool_registry import require_tool_access
        try:
            require_tool_access(tier, "T020")
        except PermissionError as exc:
            st.warning(f"Industrial Data Platform access denied: {exc}")
            return

    if module=="Excel Intelligence":
        # Enforce the configurable premium entitlement at the renderer boundary,
        # even when this function is called outside the Workbench selector.
        entitlement = excel_intelligence_entitlement_config()
        actor = str(username or "").strip()
        session_actor = str(_industrial_platform_session_state().get("current_user") or "").strip()
        if (
            _industrial_platform_session_state().get("authenticated") is not True
            or actor.casefold() in {"", "guest", "guest visitor", "anonymous"}
            or session_actor.casefold() != actor.casefold()
        ):
            st.warning("Sign in with an active Shoir-IE account before using Excel Intelligence.")
            return
        if not excel_intelligence_allowed(tier):
            st.warning(
                f"Excel Intelligence requires {excel_intelligence_minimum_tier()}. "
                f"Your current tier is {tier}."
            )
            if not entitlement["valid"]:
                st.error(str(entitlement["warning"]))
            return
        with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as _excel_usage_conn:
            _excel_usage_conn.execute(
                "INSERT INTO platform_usage_events(username,module,event_time) VALUES(?,?,?)",
                (username,module,_now()),
            )
            _excel_usage_conn.commit()
        st.markdown("## 📊 Shoir-IE Excel Intelligence")
        st.caption(
            "A governed Data workspace using Shoir-IE's existing Excel processing engine."
        )
        st.info(
            "Available in this staging implementation: workbook import, multi-sheet inspection, "
            "cleaned-table review, quality flags, field intelligence, source provenance, approval-first "
            "Copilot analysis on a copy of the selected cleaned sheet, and separate workbook/evidence exports. "
            "The Microsoft Excel task-pane API/authentication bridge and external generative-model integration "
            "are not connected; workbook contents are not sent to an external AI service by this route."
        )
        if not entitlement["valid"]:
            st.error(str(entitlement["warning"]))
        from shoir_excel_runtime import render_excel_intelligence_safe
        render_excel_intelligence_safe(tier, username, enable_copilot=True)
        return

    if module=="Excel Data Cleaning & Import":
        # Keep the original Starter data-cleaning module and its existing access.
        from shoir_excel_runtime import render_excel_intelligence_safe
        render_excel_intelligence_safe(tier, username)
        return

    if module=="Research AI":
        from shoir_research_ai import render_research_ai
        render_research_ai(tier, username)
        return

    with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as _usage_conn:
        _usage_conn.execute(
            "INSERT INTO platform_usage_events(username,module,event_time) VALUES(?,?,?)",
            (username,module,_now()),
        )
        _usage_conn.commit()
    if module=="Industrial Workbook":
        from shoir_industrial_workbook import render_industrial_workbook
        render_industrial_workbook(tier, username)
        return
    if module=="ShadowShift — Micro-Loss & Recovery Intelligence":
        from shoir_shadowshift import render_shadowshift
        render_shadowshift(tier, username)
        return
    # Experiment Lab uses the full persistent Research Workspace, not the
    # generic import/activation surface. That workspace now also contains the
    # dedicated scenario matrix, KPI comparison charts, history and exports.
    # Keep this route after the usage event and before generic data exchange.
    if module == "Experiment Lab":
        from industrial_experience import render_research_workspace
        render_research_workspace(module, tier, username)
        return

    # Specialist resilience workspaces: route before generic import/activation.
    if module == "Autonomous Global Supply Chain & Resilient Logistics Network":
        from shoir_resilience_suite import render_resilience_module
        render_resilience_module(module, tier, username)
        return
    if module == "Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)":
        from shoir_resilience_suite import render_resilience_module
        render_resilience_module(module, tier, username)
        return
    if module == "Real-Time Urban Mobility & Smart Infrastructure Grid":
        from shoir_resilience_suite import render_resilience_module
        render_resilience_module(module, tier, username)
        return
    if module == "Fully Automated Emergency Response & Humanitarian Disaster Logistics System":
        from shoir_resilience_suite import render_resilience_module
        render_resilience_module(module, tier, username)
        return
    if module == "Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience":
        from shoir_resilience_suite import render_resilience_module
        render_resilience_module(module, tier, username)
        return
    if module == "L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator":
        from shoir_resilience_suite import render_resilience_module
        render_resilience_module(module, tier, username)
        return

    if module == "Production Bottleneck & Capacity Recovery Study":
        from shoir_capacity_recovery import render_capacity_recovery
        render_capacity_recovery(tier, username)
        return

    if module == "Industrial Operating System":
        # Keep the established Operating System screen and compose the new
        # Industrial Intelligence Suite inside its existing Workbench route.
        from industrial_operating_system import render_industrial_operating_system
        render_industrial_operating_system(tier, username)
        from shoir_industrial_intelligence import render_industrial_intelligence_suite
        render_industrial_intelligence_suite(st, username, tier)
        return

    # The investor Control Center has its own scenario controls and should
    # open directly into the command experience instead of the generic import
    # surface. Specialist modules continue to use the shared import/activate UX.
    if module not in ("Industrial Control Center", "ShadowShift — Micro-Loss & Recovery Intelligence"):
        render_module_data_exchange(module, st, tier, username)
    if module=="Experiment Engine":
        render_experiment_engine(tier, username)
        return
    if module=="Advanced ML Demand Forecasting":
        render_forecasting_studio(tier, username)
        return
    if module=="Multi-Objective Optimization":
        render_optimization_studio(tier, username)
        return
    if module=="Engineering Decision Center":
        render_decision_center_studio(tier, username)
        return
    if module=="Engineering Validation Center":
        df=_industrial_platform_session_state().setdefault("validation_df",pd.DataFrame({"Metric":["Cost","Service Level","Capacity"],"Value":[100000,95,12000],"Unit":["USD","%","units"]}))
        edited=st.data_editor(df,num_rows="dynamic",use_container_width=True,key="validation_editor")
        if st.button("🔎 Validate Model",type="primary",use_container_width=True,key="validation_run"):
            res=validate_table(edited,required=["Metric","Value"]); _industrial_platform_session_state()["validation_result"]=res
        if _industrial_platform_session_state().get("validation_result"):
            res=_industrial_platform_session_state().validation_result; st.metric("Data Quality",f'{res["quality"]["score"]:.1f}%'); st.write(res)
        st.dataframe(edited,use_container_width=True)
        render_export_bar(module,[("Validation Table",edited)],tier,username=username)
    elif module=="Industrial Data Model & Digital Thread":
        st.subheader("🧬 Industrial Data Model & Digital Thread")
        st.caption("Create canonical entities, persist explicit relationships, inspect lineage and see change-impact paths in one governed workspace.")
        tabs=st.tabs(["🏗️ Entity Studio","🔗 Relationship Studio","🕸️ Thread Map","🔎 Trace & Impact","✅ Data Quality"])
        with tabs[0]:
            entity_type=st.selectbox("Entity type",["Product","SKU","Customer","Supplier","Facility","Machine","Employee","Material","Route","Operation","Order","Process","Quality","Maintenance","Energy","Cost","Scenario","Decision","Outcome"],key="thread_entity_type_v2")
            id_col=st.text_input("Identity column","ID",key="thread_id_col_v2")
            default_entity=pd.DataFrame({"ID":["FAC-001","MCH-001","WO-001"],"name":["Riyadh DC","CNC-01","WO-001"],"status":["Active","Active","Released"],"owner":["Operations","Maintenance","Production"],"capacity":[1000,80,100],"unit":["units/day","units/hour","units"]})
            df=st.data_editor(_industrial_platform_session_state().setdefault("thread_df",default_entity),num_rows="dynamic",use_container_width=True,hide_index=True,key="thread_editor_v2")
            _industrial_platform_session_state()["thread_df"]=df.copy(deep=True)
            q=data_quality_report(df)
            m1,m2,m3,m4=st.columns(4)
            m1.metric("Rows",f"{len(df):,}"); m2.metric("Fields",f"{len(df.columns):,}"); m3.metric("Quality",f"{q['score']:.1f}%")
            m4.metric("Duplicate IDs",f"{int(df[id_col].duplicated().sum()) if id_col in df.columns else 0:,}")
            if st.button("🔗 Register / update entities",type="primary",use_container_width=True,key="thread_register_v2"):
                try:
                    if id_col not in df.columns: raise ValueError(f"Identity column '{id_col}' is missing.")
                    n=upsert_entities(df,entity_type,id_col)
                    st.success(f"{n:,} {entity_type} record(s) persisted to the Digital Thread.")
                    st.rerun()
                except Exception as exc: st.error(f"Entity registration failed safely: {exc}")
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                ent=pd.read_sql("SELECT entity_id,entity_type,name,attributes_json,updated_at FROM industrial_entities ORDER BY updated_at DESC LIMIT 500",con)
            st.dataframe(ent,use_container_width=True,hide_index=True)
        with tabs[1]:
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                entity_frame=pd.read_sql("SELECT entity_id,entity_type,name FROM industrial_entities ORDER BY entity_type,name",con)
            entity_ids=entity_frame["entity_id"].astype(str).tolist() if not entity_frame.empty else ["Facility:FAC-001","Machine:MCH-001"]
            default_rel=pd.DataFrame({"From":[entity_ids[0]],"Relationship":["contains"],"To":[entity_ids[1] if len(entity_ids)>1 else entity_ids[0]],"Evidence":["User-entered relationship"]})
            rel=st.data_editor(_industrial_platform_session_state().setdefault("thread_rel",default_rel),num_rows="dynamic",use_container_width=True,hide_index=True,key="thread_rel_editor_v2")
            _industrial_platform_session_state()["thread_rel"]=rel.copy(deep=True)
            persisted_rel=load_entity_relationships()
            a,b,c2=st.columns(3); a.metric("Registered entities",f"{len(entity_ids):,}"); b.metric("Persisted links",f"{len(persisted_rel):,}"); c2.metric("Relation types",f"{persisted_rel['Relationship'].nunique() if not persisted_rel.empty else 0:,}")
            if st.button("💾 Save explicit relationships",type="primary",use_container_width=True,key="thread_rel_save_v2"):
                try:
                    n=upsert_relationships(rel)
                    st.success(f"{n:,} relationship(s) persisted.")
                    st.rerun()
                except Exception as exc: st.error(f"Relationship save blocked safely: {exc}")
            st.dataframe(persisted_rel.head(500),use_container_width=True,hide_index=True)
        with tabs[2]:
            rels=load_entity_relationships()
            if rels.empty:
                st.info("Register entities and save at least one relationship to activate the thread graph.")
            else:
                import plotly.graph_objects as go
                all_ids=sorted(set(rels["FromEntity"].astype(str))|set(rels["ToEntity"].astype(str)))
                theta=np.linspace(0,2*np.pi,max(1,len(all_ids)),endpoint=False)
                pos={eid:(float(np.cos(t)),float(np.sin(t))) for eid,t in zip(all_ids,theta)}
                fig=go.Figure()
                for rr in rels.itertuples(index=False):
                    sx,sy=pos[str(rr.FromEntity)]; tx,ty=pos[str(rr.ToEntity)]
                    fig.add_trace(go.Scatter(x=[sx,tx,None],y=[sy,ty,None],mode="lines",showlegend=False,hovertext=[str(rr.Relationship),"",""]))
                labels={str(r.entity_id):f"{r.entity_type} · {r.name}" for r in ent.itertuples()} if isinstance(ent,pd.DataFrame) and not ent.empty else {}
                fig.add_trace(go.Scatter(x=[pos[x][0] for x in all_ids],y=[pos[x][1] for x in all_ids],mode="markers+text",text=[labels.get(x,x) for x in all_ids],textposition="top center",marker=dict(size=16),hovertext=all_ids,showlegend=False))
                fig.update_layout(height=520,showlegend=False,xaxis=dict(visible=False),yaxis=dict(visible=False),margin=dict(l=10,r=10,t=20,b=10))
                st.plotly_chart(fig,use_container_width=True)
                st.dataframe(rels,use_container_width=True,hide_index=True)
        with tabs[3]:
            rels=load_entity_relationships()
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                ents=pd.read_sql("SELECT entity_id,entity_type,name,attributes_json,updated_at FROM industrial_entities",con)
            if ents.empty:
                st.info("No entities registered yet.")
            else:
                labels={str(r.entity_id):f"{r.entity_type} · {r.name} · {r.entity_id}" for r in ents.itertuples()}
                selected_id=st.selectbox("Trace from entity",list(labels),format_func=labels.get,key="thread_trace_id")
                incoming=rels[rels["ToEntity"].eq(selected_id)] if not rels.empty else pd.DataFrame()
                outgoing=rels[rels["FromEntity"].eq(selected_id)] if not rels.empty else pd.DataFrame()
                a,b,c2=st.columns(3); a.metric("Incoming links",len(incoming)); b.metric("Outgoing links",len(outgoing)); c2.metric("Impact paths",len(incoming)+len(outgoing))
                st.markdown("#### Incoming"); st.dataframe(incoming,use_container_width=True,hide_index=True)
                st.markdown("#### Outgoing / downstream"); st.dataframe(outgoing,use_container_width=True,hide_index=True)
                st.markdown("#### Entity attributes"); st.dataframe(ents[ents["entity_id"].astype(str).eq(selected_id)],use_container_width=True,hide_index=True)
        with tabs[4]:
            st.json(data_quality_report(df))
        render_export_bar(module,[("Entities",df),("Relationships",load_entity_relationships())],tier,username=username)
    elif module=="Advanced Planning & Scheduling":
        tabs=st.tabs(["Demand / MRP","Finite Schedule","Dispatch"])
        with tabs[0]:
            demand=st.data_editor(_industrial_platform_session_state().setdefault("aps_demand",pd.DataFrame({"Product":["P-100","P-200"],"DemandQty":[1000,600]})),num_rows="dynamic",use_container_width=True,key="aps_demand_editor")
            bom=st.data_editor(_industrial_platform_session_state().setdefault("aps_bom",pd.DataFrame({"Parent":["P-100","P-200"],"Component":["C-1","C-2"],"QtyPer":[2,3]})),num_rows="dynamic",use_container_width=True,key="aps_bom_editor")
            if st.button("🧮 Explode MRP",use_container_width=True,key="aps_mrp"): _industrial_platform_session_state()["aps_mrp_result"]=mrp_explode(demand,bom)
            if "aps_mrp_result" in _industrial_platform_session_state(): st.dataframe(_industrial_platform_session_state()["aps_mrp_result"],use_container_width=True)
        with tabs[1]:
            orders=st.data_editor(_industrial_platform_session_state().setdefault("aps_orders",pd.DataFrame({"Order":["WO-001","WO-002","WO-003"],"Product":["P-100","P-200","P-100"],"Qty":[100,200,150],"DueDate":[datetime.now()+timedelta(hours=8),datetime.now()+timedelta(hours=10),datetime.now()+timedelta(hours=12)],"ProcessingMin":[30,40,25],"SetupMin":[5,10,5],"Machine":["M-01","M-01","M-02"],"Priority":[2,1,3]})),num_rows="dynamic",use_container_width=True,key="aps_orders_editor")
            if st.button("📅 Build Finite Schedule",type="primary",use_container_width=True,key="aps_schedule"): _industrial_platform_session_state()["aps_schedule_result"]=finite_schedule(orders)
            if "aps_schedule_result" in _industrial_platform_session_state():
                sch=_industrial_platform_session_state()["aps_schedule_result"]; st.dataframe(sch,use_container_width=True); fig=px.timeline(sch,x_start="Start",x_end="Finish",y="Machine",color="Product",hover_data=["Order","LateMin"]); st.plotly_chart(fig,use_container_width=True)
        with tabs[2]:
            st.info("Dispatch uses the validated finite schedule as the release list. Export it as Excel/PDF/PPT from the panel below.")
            st.dataframe(_industrial_platform_session_state().get("aps_schedule_result",pd.DataFrame()),use_container_width=True)
        tables=[("Demand",demand),("BOM",bom),("Finite Schedule",_industrial_platform_session_state().get("aps_schedule_result",pd.DataFrame()))]
        figs=[("Finite Schedule",fig)] if "fig" in locals() else []
        render_export_bar(module,tables,figs,tier,username)
    elif module=="Manufacturing Execution System":
        st.subheader("🏭 Manufacturing Execution System")
        st.caption("Manage the work-order lifecycle, capture shop-floor events, calculate OEE/WIP, release quality, and maintain lot genealogy from one operational record.")
        tabs=st.tabs(["🛰️ Command Center","📋 Work Orders","▶️ Execution","📊 OEE & WIP","🧬 Quality & Genealogy"])
        summary=mes_execution_summary()
        with tabs[0]:
            open_mask=~summary["Status"].astype(str).str.lower().isin(["completed","cancelled"]) if not summary.empty else pd.Series(dtype=bool)
            wip=float(summary.loc[open_mask,"WIP Qty"].sum()) if not summary.empty else 0.0
            total=float(summary["Planned Qty"].sum()) if not summary.empty else 0.0
            completed=int(summary["Status"].astype(str).str.lower().eq("completed").sum()) if not summary.empty else 0
            running=int(summary["Status"].astype(str).str.lower().isin(["running","paused","dispatched"]).sum()) if not summary.empty else 0
            k1,k2,k3,k4=st.columns(4)
            k1.metric("Work orders",f"{len(summary):,}"); k2.metric("WIP qty",f"{wip:,.0f}"); k3.metric("Running / paused",f"{running:,}"); k4.metric("Completed",f"{completed:,}")
            if total:
                st.progress(min(1.0,max(0.0,(total-wip)/total)),text=f"Gross completion {(total-wip)/total*100:.1f}%")
            st.dataframe(summary,use_container_width=True,hide_index=True)
            try:
                with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                    event_counts=pd.read_sql("SELECT event_type AS Event, COUNT(*) AS Count FROM mes_events GROUP BY event_type ORDER BY Count DESC",con)
                if not event_counts.empty:
                    st.plotly_chart(px.bar(event_counts,x="Event",y="Count",title="Shop-floor event mix"),use_container_width=True)
            except Exception:
                pass
        with tabs[1]:
            wo_default=pd.DataFrame({"Work Order":["WO-001","WO-002"],"Product":["P-100","P-200"],"Quantity":[1000,600],"Due Date":[str(datetime.now()+timedelta(days=1)),str(datetime.now()+timedelta(days=2))],"Status":["Released","Released"],"Machine":["M-01","M-02"],"Operator":["",""]})
            wo=st.data_editor(_industrial_platform_session_state().setdefault("mes_wo_df",wo_default),num_rows="dynamic",use_container_width=True,hide_index=True,key="mes_wo_editor_v2")
            _industrial_platform_session_state()["mes_wo_df"]=wo.copy(deep=True)
            left,right=st.columns([1,1])
            with left:
                st.markdown("#### Create work order")
                with st.form("mes_create_wo_form"):
                    new_wo=st.text_input("Work order ID","WO-NEW")
                    new_product=st.text_input("Product","P-100")
                    new_qty=st.number_input("Planned quantity",1.0,1000000.0,100.0)
                    new_due=st.date_input("Due date",datetime.now().date()+timedelta(days=1))
                    new_machine=st.text_input("Machine","M-01")
                    create=st.form_submit_button("➕ Create & Release")
                if create:
                    try:
                        with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                            con.execute("INSERT INTO mes_work_orders(work_order,product,quantity,due_date,status,machine,operator,updated_at) VALUES(?,?,?,?,?,?,?,?)",(new_wo.strip(),new_product,float(new_qty),str(new_due),"Released",new_machine,"",_now()))
                            con.commit()
                        st.success(f"Created {new_wo} and released it."); st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("That work-order ID already exists.")
                    except Exception as exc:
                        st.error(f"Work-order creation failed safely: {exc}")
            with right:
                ids=sorted(set(wo["Work Order"].astype(str))) if "Work Order" in wo.columns else []
                selected_wo=st.selectbox("Selected work order",ids,key="mes_selected_wo") if ids else ""
                operator=st.text_input("Operator / supervisor",key="mes_operator")
                lifecycle=st.selectbox("Lifecycle action",["Released","Dispatched","Running","Paused","Completed","On Hold","Cancelled"],key="mes_lifecycle")
                if st.button("⚙️ Apply lifecycle action",type="primary",use_container_width=True,key="mes_transition"):
                    try:
                        mes_transition_work_order(selected_wo,lifecycle,operator); st.success(f"{selected_wo} moved to {lifecycle}."); st.rerun()
                    except Exception as exc:
                        st.error(f"Lifecycle transition failed safely: {exc}")
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                saved=pd.read_sql("SELECT * FROM mes_work_orders ORDER BY updated_at DESC",con)
            st.dataframe(saved,use_container_width=True,hide_index=True)
        with tabs[2]:
            ids=sorted(set(summary["Work Order"].astype(str))) if not summary.empty else []
            selected_event_wo=st.selectbox("Work order",ids,key="mes_event_wo") if ids else ""
            e1,e2,e3=st.columns(3)
            with e1:
                event_type=st.selectbox("Event",["START","PAUSE","RESUME","GOOD","SCRAP","COMPLETE","DOWNTIME","HOLD","RELEASE","DISPATCH"],key="mes_event_type")
                event_qty=st.number_input("Quantity",0.0,1000000.0,0.0,key="mes_event_qty")
            with e2:
                event_reason=st.text_input("Reason / note",key="mes_event_reason")
                event_operator=st.text_input("Operator",key="mes_event_operator")
            with e3:
                st.write(" ")
                if st.button("📝 Record shop-floor event",type="primary",use_container_width=True,key="mes_record_event_v2"):
                    try:
                        mes_record_event(selected_event_wo,event_type,event_qty,event_reason,event_operator)
                        status_map={"COMPLETE":"Completed","START":"Running","PAUSE":"Paused","RESUME":"Running","HOLD":"On Hold","RELEASE":"Released","DISPATCH":"Dispatched"}
                        if event_type in status_map: mes_transition_work_order(selected_event_wo,status_map[event_type],event_operator)
                        st.success("Event recorded and work-order state synchronized."); st.rerun()
                    except Exception as exc:
                        st.error(f"Event capture failed safely: {exc}")
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                events=pd.read_sql("SELECT id,work_order,event_type,event_time,quantity,reason,operator FROM mes_events ORDER BY id DESC LIMIT 500",con)
            st.dataframe(events,use_container_width=True,hide_index=True)
        with tabs[3]:
            oe_default=pd.DataFrame({"PlannedMin":[480],"DowntimeMin":[45],"IdealCycleSec":[30],"TotalCount":[800],"GoodCount":[760]})
            oe=st.data_editor(_industrial_platform_session_state().setdefault("mes_oee_df",oe_default),num_rows="dynamic",use_container_width=True,hide_index=True,key="mes_oee_editor_v2")
            _industrial_platform_session_state()["mes_oee_df"]=oe.copy(deep=True)
            if st.button("📊 Calculate OEE",type="primary",use_container_width=True,key="mes_oee_run_v2"):
                try: _industrial_platform_session_state()["mes_oee_result"]=oee_from_events(oe)
                except Exception as exc: st.error(f"OEE calculation failed safely: {exc}")
            res=_industrial_platform_session_state().get("mes_oee_result")
            if isinstance(res,dict):
                a,b,c2,d2=st.columns(4)
                a.metric("Availability",f"{float(res.get('Availability %',0)):.1f}%"); b.metric("Performance",f"{float(res.get('Performance %',0)):.1f}%"); c2.metric("Quality",f"{float(res.get('Quality %',0)):.1f}%"); d2.metric("OEE",f"{float(res.get('OEE %',0)):.1f}%")
            st.markdown("#### Live execution summary")
            st.dataframe(summary,use_container_width=True,hide_index=True)
        with tabs[4]:
            st.markdown("#### Quality release")
            q1,q2=st.columns(2)
            with q1:
                qwo=st.selectbox("Work order",sorted(set(summary["Work Order"].astype(str))) if not summary.empty else [""],key="mes_quality_wo")
                lot=st.text_input("Lot / batch","LOT-001",key="mes_lot")
                qstatus=st.selectbox("Release status",["Pending","Released","Hold","Rejected"],key="mes_qstatus")
            with q2:
                defect_qty=st.number_input("Defect quantity",0.0,1000000.0,0.0,key="mes_defect_qty")
                qnotes=st.text_area("Quality notes",height=80,key="mes_quality_notes")
                qoperator=st.text_input("Quality operator",key="mes_quality_operator")
            if st.button("✅ Save quality release",type="primary",use_container_width=True,key="mes_quality_save"):
                with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                    con.execute("INSERT INTO mes_quality_releases(work_order,lot,status,defect_qty,notes,operator,created_at) VALUES(?,?,?,?,?,?,?)",(qwo,lot,qstatus,float(defect_qty),qnotes,qoperator,_now())); con.commit()
                st.success("Quality release recorded."); st.rerun()
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                qreleases=pd.read_sql("SELECT * FROM mes_quality_releases ORDER BY id DESC LIMIT 200",con)
            st.dataframe(qreleases,use_container_width=True,hide_index=True)
            st.markdown("#### Lot genealogy")
            g1,g2,g3=st.columns(3)
            with g1:
                gwo=st.selectbox("WO for genealogy",sorted(set(summary["Work Order"].astype(str))) if not summary.empty else [""],key="mes_genealogy_wo")
                glot=st.text_input("Current lot",value="LOT-001",key="mes_genealogy_lot")
            with g2:
                parent=st.text_input("Parent lot / source","RAW-001",key="mes_genealogy_parent")
                material=st.text_input("Material","MAT-001",key="mes_genealogy_material")
            with g3:
                gqty=st.number_input("Material quantity",0.0,1000000.0,100.0,key="mes_genealogy_qty")
                if st.button("➕ Record genealogy",use_container_width=True,key="mes_genealogy_save"):
                    with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                        con.execute("INSERT INTO mes_genealogy(work_order,lot,parent_lot,material,quantity,created_at) VALUES(?,?,?,?,?,?)",(gwo,glot,parent,material,float(gqty),_now())); con.commit()
                    st.success("Genealogy link recorded."); st.rerun()
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as con:
                genealogy=pd.read_sql("SELECT * FROM mes_genealogy ORDER BY id DESC LIMIT 300",con)
            st.dataframe(genealogy,use_container_width=True,hide_index=True)
        render_export_bar(module,[("Work Orders",wo),("Execution Events",events if 'events' in locals() else pd.DataFrame()),("Execution Summary",summary),("OEE Input",oe),("Quality Releases",qreleases if 'qreleases' in locals() else pd.DataFrame()),("Genealogy",genealogy if 'genealogy' in locals() else pd.DataFrame())],tier,username)
    elif module=="Quality Engineering & Reliability":
        tabs=st.tabs(["SPC & Capability","MSA","DOE / ANOVA / Regression","FMEA & Reliability"])
        with tabs[0]:
            qc=st.data_editor(_industrial_platform_session_state().setdefault("quality_df",pd.DataFrame({"Sample":range(1,21),"Measurement":np.random.default_rng(1).normal(10,0.2,20)})),num_rows="dynamic",use_container_width=True,key="quality_editor")
            lsl=st.number_input("LSL",value=9.0,key="quality_lsl"); usl=st.number_input("USL",value=11.0,key="quality_usl")
            if st.button("📈 Analyze SPC & Capability",type="primary",use_container_width=True,key="quality_spc_run"):
                try:
                    _industrial_platform_session_state()["quality_spc_result"] = capability(qc["Measurement"], lsl, usl)
                    _industrial_platform_session_state()["quality_limits_result"] = spc_limits(qc["Measurement"])
                except Exception as exc:
                    st.error(f"Quality analysis failed safely: {exc}")
            if "quality_spc_result" in _industrial_platform_session_state():
                _qr = {**dict(_industrial_platform_session_state().get("quality_spc_result", {})), **dict(_industrial_platform_session_state().get("quality_limits_result", {}))}
                q1,q2,q3,q4=st.columns(4)
                q1.metric("Cpk", f"{_qr.get('Cpk', float('nan')):.3f}")
                q2.metric("Cp", f"{_qr.get('Cp', float('nan')):.3f}")
                q3.metric("Mean", f"{_qr.get('mean', float('nan')):.3f}")
                q4.metric("σ", f"{_qr.get('sigma', float('nan')):.3f}")
                st.json(_qr)
        with tabs[1]:
            msa=st.data_editor(_industrial_platform_session_state().setdefault("msa_df",pd.DataFrame({"Part":[1,1,2,2,3,3],"Operator":["A","B"]*3,"Measurement":[10.1,10.2,11.0,10.9,9.9,10.0]})),num_rows="dynamic",use_container_width=True,key="msa_editor")
            if st.button("🔬 Calculate Gage R&R",use_container_width=True,key="msa_run"): st.json(gage_rr(msa))
        with tabs[2]:
            anova=st.data_editor(_industrial_platform_session_state().setdefault("anova_df",pd.DataFrame({"Group":["A","A","B","B","C","C"],"Value":[1.0,1.1,1.8,1.7,2.2,2.1],"X1":[1,2,3,4,5,6]})),num_rows="dynamic",use_container_width=True,key="anova_editor")
            if st.button("🧪 Run ANOVA",use_container_width=True,key="anova_run"): st.json(one_way_anova(anova,"Group","Value"))
            target=st.selectbox("Regression target",list(anova.columns),key="quality_reg_target"); feats=st.multiselect("Regression features",[c for c in anova.columns if c!=target],key="quality_reg_feats")
            if feats and st.button("📐 Fit Regression",use_container_width=True,key="reg_run"): coef,met=regression_fit(anova,target,feats); st.dataframe(coef); st.json(met)
        with tabs[3]:
            fmea=st.data_editor(_industrial_platform_session_state().setdefault("fmea_df",pd.DataFrame({"Failure Mode":["Bearing wear","Loose fastener"],"Severity":[8,6],"Occurrence":[5,4],"Detection":[3,5]})),num_rows="dynamic",use_container_width=True,key="fmea_editor")
            if st.button("⚠️ Calculate RPN",use_container_width=True,key="fmea_run"): _industrial_platform_session_state()["fmea_result"]=fmea_score(fmea)
            if "fmea_result" in _industrial_platform_session_state(): st.dataframe(_industrial_platform_session_state()["fmea_result"],use_container_width=True)
            failures=st.number_input("Weibull sample count",1,1000,20,key="weibull_n")
            sample=np.maximum(.1,np.random.default_rng(2).weibull(2,failures)*100)
            if st.button("📉 Fit Weibull",use_container_width=True,key="weibull_run"): st.json(weibull_analysis(sample))
        render_export_bar(module,[("Quality Data",qc),("MSA",msa),("ANOVA",anova),("FMEA",fmea)],tier,username)
    elif module=="Industrial Simulation Lab":
        tabs=st.tabs(["Discrete Event","Agent Based","System Dynamics"])
        with tabs[0]:
            c1,c2,c3=st.columns(3); ar=c1.number_input("Arrival rate / hr",1.0,1000.0,20.0,key="sim_ar"); sr=c2.number_input("Service rate / hr / server",1.0,1000.0,25.0,key="sim_sr"); servers=c3.number_input("Servers",1,20,2,key="sim_servers")
            if st.button("▶ Run DES Replications",type="primary",use_container_width=True,key="sim_des_run"):
                try:
                    _industrial_platform_session_state()["sim_des_result"] = queue_simulation(ar,sr,servers)
                except Exception as exc:
                    st.error(f"DES simulation failed safely: {exc}")
            _sim_des_result = _safe_df(_industrial_platform_session_state().get("sim_des_result"))
            if not _sim_des_result.empty:
                st.dataframe(_sim_des_result,use_container_width=True)
        with tabs[1]:
            agents=st.slider("Agents",5,200,30,key="sim_agents"); steps=st.slider("Steps",20,500,100,key="sim_steps")
            if st.button("🤖 Run Agent Simulation",use_container_width=True,key="sim_agent_run"):
                try:
                    _industrial_platform_session_state()["sim_agent_result"] = agent_simulation(agents,steps)
                except Exception as exc:
                    st.error(f"Agent simulation failed safely: {exc}")
            _sim_agent_result = _safe_df(_industrial_platform_session_state().get("sim_agent_result"))
            if not _sim_agent_result.empty:
                st.dataframe(_sim_agent_result,use_container_width=True)
        with tabs[2]:
            inv=st.number_input("Initial inventory",0.0,100000.0,5000.0,key="sd_inv"); demand=st.number_input("Demand/day",0.1,10000.0,500.0,key="sd_dem"); repl=st.number_input("Replenishment/day",0.0,10000.0,550.0,key="sd_repl")
            if st.button("📈 Run System Dynamics",use_container_width=True,key="sd_run"): _industrial_platform_session_state()["sd"]=system_dynamics_inventory(inv,demand,repl)
            if "sd" in _industrial_platform_session_state(): st.dataframe(_industrial_platform_session_state()["sd"],use_container_width=True); st.line_chart(_industrial_platform_session_state()["sd"].set_index("Day")[["Inventory","Demand","Replenishment"]])
        figs=[]; tables=[]
        if "sim_des_result" in _industrial_platform_session_state(): tables.append(("DES Replications",_industrial_platform_session_state()["sim_des_result"]))
        if "sim_agent_result" in _industrial_platform_session_state(): tables.append(("Agent Summary",_industrial_platform_session_state()["sim_agent_result"]))
        if "sd" in _industrial_platform_session_state(): tables.append(("System Dynamics",_industrial_platform_session_state()["sd"]))
        render_export_bar(module,tables,[],tier,username)
    elif module=="3D Factory Designer":
        df=st.data_editor(_industrial_platform_session_state().setdefault("factory3d_df",pd.DataFrame({"Asset":["CNC-01","Assembly","Packing","WIP Buffer"],"Type":["Machine","Station","Station","Storage"],"X":[0,6,12,3],"Y":[0,2,2,5],"Z":[0,0,0,0],"Length":[2,4,4,3],"Width":[2,2,2,3],"Height":[2,3,3,2]})),num_rows="dynamic",use_container_width=True,key="factory3d_editor")
        fig=px.scatter_3d(df,x="X",y="Y",z="Z",color="Type",text="Asset",size="Height",title="3D Factory Model"); st.plotly_chart(fig,use_container_width=True)
        if st.button("📏 Analyze Travel Distances",use_container_width=True,key="factory3d_dist_run"):
            try:
                pts=pd.to_numeric(df[["X","Y","Z"]].stack(),errors="coerce").unstack().fillna(0).to_numpy(); pairs=[]
                for i in range(len(pts)):
                    for j in range(i+1,len(pts)):
                        pairs.append({"From":df.iloc[i]["Asset"],"To":df.iloc[j]["Asset"],"Distance":float(np.linalg.norm(pts[i]-pts[j]))})
                _industrial_platform_session_state()["factory3d_dist_result"]=pd.DataFrame(pairs).sort_values("Distance")
            except Exception as exc:
                st.error(f"Travel analysis failed safely: {exc}")
        _factory3d_dist_result = _safe_df(_industrial_platform_session_state().get("factory3d_dist_result"))
        if not _factory3d_dist_result.empty:
            st.dataframe(_factory3d_dist_result.head(50),use_container_width=True)
        render_export_bar(module,[("3D Layout",df),("Travel Matrix",_industrial_platform_session_state().get("factory3d_dist_result",pd.DataFrame()))],[("3D Factory",fig)],tier,username)
    elif module=="Industrial Connectivity Hub":
        tabs=st.tabs(["REST / SAP / Oracle / WMS","SQL","MQTT / OPC-UA"])
        with tabs[0]:
            conn_df=st.data_editor(_industrial_platform_session_state().setdefault("conn_df",pd.DataFrame({"Name":["SAP Demo","Oracle Demo","WMS Demo"],"System Type":["SAP","Oracle","WMS"],"Endpoint":["https://example.com","",""],"Status":["Not Tested","",""]})),num_rows="dynamic",use_container_width=True,key="conn_editor")
            selected=st.selectbox("Connector",conn_df["Name"].tolist(),key="conn_selected"); token=st.text_input("Bearer token (session only)",type="password",key="conn_token")
            if st.button("🔌 Test REST Connector",type="primary",use_container_width=True,key="conn_rest"):
                import requests
                row=conn_df[conn_df["Name"]==selected].iloc[0]; url=str(row["Endpoint"]).strip()
                if not url: st.error("Enter an endpoint."); 
                else:
                    try:
                        rr=requests.get(url,headers={"Authorization":"Bearer "+token} if token else {},timeout=10); st.success(f"HTTP {rr.status_code}"); log_security_event(username,"connector_test",f"{selected}|HTTP {rr.status_code}")
                    except Exception as exc: st.error(f"Connection failed safely: {exc}")
        with tabs[1]:
            query=st.text_area("Read-only SQL query","SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            if st.button("🗄️ Execute Read-Only SQL",use_container_width=True,key="conn_sql"):
                if not query.lstrip().lower().startswith("select"): st.error("Only SELECT queries are permitted.")
                else:
                    try:
                        with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as c: st.dataframe(pd.read_sql_query(query,c))
                    except Exception as exc: st.error(f"SQL failed safely: {exc}")
        with tabs[2]:
            st.info("MQTT and OPC-UA connectors are configuration-ready. Live sessions require the site broker/server and protocol libraries.")
            mqtt_topic=st.text_input("MQTT topic","factory/telemetry/#"); opc_url=st.text_input("OPC-UA endpoint","opc.tcp://localhost:4840")
            if st.button("🧪 Validate Connector Settings",use_container_width=True,key="conn_validate"): st.write({"MQTT":mqtt_topic,"OPC-UA":opc_url,"Status":"Configuration accepted; no live connection attempted."})
        render_export_bar(module,[("Connector Profiles",conn_df)],tier,username)
    elif module=="Multi-Objective Optimization":
        st.subheader("⚖️ Multi-Objective Optimization & Pareto Studio")
        tabs_mo=st.tabs(["📈 Pareto Explorer","🧮 LP / Nonlinear / Robust / Stochastic"])
        with tabs_mo[0]:
            df=st.data_editor(
                _industrial_platform_session_state().setdefault("multiobj_df",pd.DataFrame({
                    "Scenario":["A","B","C","D"],"Cost":[100,90,130,110],"Carbon":[80,120,60,75],
                    "Service":[94,97,99,96],"Risk":[12,20,8,15]
                })),num_rows="dynamic",use_container_width=True,key="multiobj_editor"
            )
            _industrial_platform_session_state()["multiobj_df"]=df.copy(deep=True)
            weights={x:st.number_input(x+" weight",0.0,1.0,0.25,key="mo_w_"+x) for x in ["Cost","Carbon","Service","Risk"]}
            if st.button("⚖️ Calculate Trade-offs & Pareto Frontier",type="primary",use_container_width=True,key="multiobj_run"):
                try:
                    _industrial_platform_session_state()["multiobj_result"]=multiobjective_score(df,weights,{"Service":False,"Cost":True,"Carbon":True,"Risk":True})
                    _industrial_platform_session_state()["pareto"]=pareto_frontier(df,["Cost","Carbon","Risk"],[True,True,True])
                    _industrial_platform_session_state()["optimization_pareto_df"]=pareto_weight_sweep(df,["Cost","Carbon","Risk"],weights=[weights["Cost"],weights["Carbon"],weights["Risk"]],minimize=[True,True,True])
                except Exception as exc: st.error(f"Multi-objective analysis failed safely: {exc}")
            result=_industrial_platform_session_state().get("multiobj_result",df); st.dataframe(result,use_container_width=True,hide_index=True)
            pareto=_industrial_platform_session_state().get("pareto",pd.DataFrame())
            if not pareto.empty:
                st.dataframe(pareto,use_container_width=True,hide_index=True)
                if {"Cost","Carbon"}<=set(pareto.columns):
                    fig=px.scatter(pareto,x="Cost",y="Carbon",hover_data=["Scenario"] if "Scenario" in pareto.columns else None,title="Pareto Exploration · Cost vs Carbon")
                    st.plotly_chart(fig,use_container_width=True)
            render_export_bar(module,[("Scenarios",df),("Scored Scenarios",result),("Pareto",pareto)],tier,username)
        with tabs_mo[1]:
            method=st.selectbox("Optimization method",["LP","Nonlinear (Quadratic)","Robust LP","Stochastic LP"],key="optimization_method")
            obj=st.data_editor(_industrial_platform_session_state().setdefault("optimization_objective_df",pd.DataFrame({"Variable":["X1","X2","X3"],"Coefficient":[10.0,12.0,8.0],"Quadratic":[0.0,0.0,0.0]})),num_rows="fixed",use_container_width=True,key="optimization_objective_editor")
            cons=st.data_editor(_industrial_platform_session_state().setdefault("optimization_constraints_df",pd.DataFrame({"Constraint":["Capacity","Required Output"],"X1":[1.0,-1.0],"X2":[1.0,-1.0],"X3":[1.0,-1.0],"RHS":[100.0,-100.0]})),num_rows="dynamic",use_container_width=True,key="optimization_constraint_editor")
            vars_=[str(v) for v in obj["Variable"].tolist()]
            scen_df=_industrial_platform_session_state().setdefault("optimization_scenarios_df",pd.DataFrame({"Scenario":["Base","Demand Surge","Supply Shock"],"Probability":[0.6,0.25,0.15],"X1":[10,13,15],"X2":[12,15,18],"X3":[8,10,14]}))
            if method in {"Robust LP","Stochastic LP"}:
                scen_df=st.data_editor(scen_df,num_rows="dynamic",use_container_width=True,key="optimization_scenario_editor")
                _industrial_platform_session_state()["optimization_scenarios_df"]=scen_df.copy(deep=True)
            risk=st.slider("Risk aversion (stochastic only)",0.0,3.0,0.5,0.1,key="optimization_risk_aversion")
            if st.button("🚀 Solve Optimization Model",type="primary",use_container_width=True,key="optimization_engine_run"):
                try:
                    cvec=pd.to_numeric(obj["Coefficient"],errors="raise").to_numpy(float)
                    A_ub=[[float(row.get(v,0.0)) for v in vars_] for row in cons.to_dict("records")]
                    b_ub=[float(row.get("RHS",0.0)) for row in cons.to_dict("records")]
                    bounds=[(0.0,None)]*len(cvec)
                    if method=="LP": sol=solve_linear_program(cvec,A_ub=A_ub,b_ub=b_ub,bounds=bounds)
                    elif method=="Nonlinear (Quadratic)":
                        q=np.diag(pd.to_numeric(obj["Quadratic"],errors="coerce").fillna(0.0).to_numpy(float))
                        sol=solve_quadratic_program(cvec,q,A_ub=A_ub,b_ub=b_ub,bounds=bounds)
                    else:
                        scen_mat=scen_df[vars_].apply(pd.to_numeric,errors="coerce").to_numpy(float)
                        probs=pd.to_numeric(scen_df["Probability"],errors="coerce").to_numpy(float) if "Probability" in scen_df.columns else None
                        sol=(solve_robust_linear_program(scen_mat,A_ub=A_ub,b_ub=b_ub,bounds=bounds) if method=="Robust LP" else solve_stochastic_linear_program(scen_mat,probabilities=probs,risk_aversion=float(risk),A_ub=A_ub,b_ub=b_ub,bounds=bounds))
                    out={v:float(sol["variables"][i]) for i,v in enumerate(vars_)}
                    out.update({"Objective":float(sol.get("objective",sol.get("worst_case_objective",np.nan))),"Status":str(sol.get("status")),"Iterations":int(sol.get("iterations",0) or 0)})
                    _industrial_platform_session_state()["optimization_result_df"]=pd.DataFrame([out])
                    _industrial_platform_session_state()["optimization_summary"]={k:v for k,v in sol.items() if k not in {"variables","scenario_objectives","probabilities","expected_coefficients","scenario_std"}}
                    st.success(f"{method} solve completed: {sol.get('status')}")
                except Exception as exc: st.error(f"{method} optimization failed safely: {exc}")
            if "optimization_result_df" in _industrial_platform_session_state():
                st.dataframe(_industrial_platform_session_state()["optimization_result_df"],use_container_width=True,hide_index=True)
                st.json(_industrial_platform_session_state().get("optimization_summary",{}))
            st.caption("MILP remains the production facility-location/allocation solver; this studio adds LP, nonlinear, robust and stochastic method families.")
    elif module=="Robust & Resilient Optimization":
        st.subheader("🛡️ Robust & Resilient Optimization Studio")
        tabs_r=st.tabs(["🎲 Monte Carlo Risk","🧮 Robust / Stochastic Optimization"])
        with tabs_r[0]:
            d=st.data_editor(_industrial_platform_session_state().setdefault("robust_df",pd.DataFrame({
                "Metric":["Demand Mean","Demand Std","Capacity","Lead Time Mean","Lead Time Std","Disruption Probability","Disruption Capacity Multiplier"],
                "Value":[1000,150,1100,7,1.5,.05,.6]
            })),num_rows="dynamic",use_container_width=True,key="robust_editor")
            sims=st.number_input("Risk simulations",500,100000,5000,500,key="robust_sims")
            if st.button("🎲 Run Robust Risk Analysis",type="primary",use_container_width=True,key="robust_run"):
                try:
                    vals=d.set_index("Metric")["Value"].to_dict()
                    res=robust_risk_analysis(float(vals["Demand Mean"]),float(vals["Demand Std"]),float(vals["Capacity"]),float(vals["Lead Time Mean"]),float(vals["Lead Time Std"]),float(vals["Disruption Probability"]),float(vals["Disruption Capacity Multiplier"]),int(sims))
                    _industrial_platform_session_state()["robust_result"]=res; _industrial_platform_session_state()["robust_result_df"]=pd.DataFrame([res])
                except Exception as exc: st.error(f"Robust risk analysis failed safely: {exc}")
            if "robust_result_df" in _industrial_platform_session_state():
                st.dataframe(_industrial_platform_session_state()["robust_result_df"],use_container_width=True,hide_index=True)
                st.metric("Service probability",f'{float(_industrial_platform_session_state()["robust_result"]["Service Probability"])*100:.1f}%')
            render_export_bar(module,[("Risk Inputs",d),("Risk Result",_industrial_platform_session_state().get("robust_result_df",pd.DataFrame()))],tier,username)
        with tabs_r[1]:
            st.info("Use Multi-Objective Optimization → Robust / Stochastic Optimization for explicit mathematical models. Results are shared with Universal Visualization and workspace evidence.")

    elif module=="Engineering Model Registry":
        df=st.data_editor(_industrial_platform_session_state().setdefault("model_registry_df",pd.DataFrame({"Model Name":["Network Baseline"],"Type":["MILP"],"Version":["1.0.0"],"Status":["Draft"],"Data Hash":[""]})),num_rows="dynamic",use_container_width=True,key="model_registry_editor")
        name=st.text_input("Model name","My Industrial Model",key="registry_name"); model_type=st.text_input("Model type","Optimization",key="registry_type"); params=st.text_area("Parameters JSON",'{"objective":"cost"}',key="registry_params")
        solver_version=st.text_input("Solver / runtime version","Record the exact solver, library and runtime version",key="registry_solver_version")
        result_hash=st.text_input("Result hash (optional)",value=hashlib.sha256(df.to_csv(index=False).encode()).hexdigest(),key="registry_result_hash")
        if st.button("💾 Register Model Snapshot",type="primary",use_container_width=True,key="registry_save"):
            try:
                data_hash=hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()
                mid=save_model_snapshot(
                    name,model_type,json.loads(params),data_hash,username,{"user_entered":"true"},
                    solver_version=solver_version,result_hash=result_hash,
                )
                record_workspace_artifact("model",name,username,{"data_hash":data_hash,"solver_version":solver_version,"result_hash":result_hash})
                st.success(f"Registered {mid}")
            except Exception as exc: st.error(f"Could not register model: {exc}")
        with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as c: reg=pd.read_sql("SELECT * FROM platform_models ORDER BY created_at DESC",c)
        st.dataframe(reg,use_container_width=True,hide_index=True)
        render_export_bar(module,[("Registry",df),("Persisted Models",reg)],tier,username)
    elif module=="Industrial Control Center":
        render_investor_control_center(tier, username)
    elif module=="Engineering Decision Center":
        st.subheader("🎯 Governed Engineering Decision Center")
        st.caption("Baseline → alternatives → constraints → KPIs → uncertainty → evidence → approval → verification.")
        title=st.text_input("Decision title","Network redesign decision",key="decision_title")
        baseline=st.text_area("Baseline definition","Current operating policy and documented KPI baseline.",height=70,key="decision_baseline")
        alternatives=st.data_editor(
            _industrial_platform_session_state().setdefault("decision_alternatives_df",pd.DataFrame({
                "Alternative":["Baseline","Alternative A","Alternative B"],"Cost":[100000,92000,96000],
                "Service":[95,97,96],"Carbon":[1000,840,780],"Risk":[10,12,8]
            })),
            num_rows="dynamic",use_container_width=True,key="decision_alternatives_editor"
        )
        constraints=st.text_area("Constraints","Budget <= 100000; Service >= 95%; capacity and regulatory requirements must be respected.",height=65,key="decision_constraints")
        kpis=st.data_editor(
            _industrial_platform_session_state().setdefault("decision_kpi_df",pd.DataFrame({
                "KPI":["Cost","Service","Carbon","Risk"],"Target":[100000,95,800,10],"Unit":["USD","%","kg CO2e","index"]
            })),
            num_rows="dynamic",use_container_width=True,key="decision_kpi_editor"
        )
        uncertainty_text=st.text_area("Uncertainty / confidence","Record confidence intervals, scenario ranges, model validation metrics and limitations.",height=65,key="decision_uncertainty")
        evidence_text=st.text_area("Evidence references","Dataset IDs, model IDs, experiment/run IDs, result hashes, validation records or chart/evidence paths (one per line).",height=70,key="decision_evidence")
        verification=st.data_editor(
            _industrial_platform_session_state().setdefault("decision_verification_df",pd.DataFrame({
                "KPI":["Cost","Service","Carbon"],"Target":[100000,95,800],"Actual":[np.nan,np.nan,np.nan],
                "Tolerance":[5000,1,50],"Status":["Pending"]*3
            })),
            num_rows="dynamic",use_container_width=True,key="decision_verification_editor"
        )
        reviewer=st.text_input("Reviewer / approver","Engineering Manager",key="decision_reviewer")
        ver=verification.copy(deep=True)
        if not ver.empty and {"Target","Actual","Tolerance"}<=set(ver.columns):
            tgt=pd.to_numeric(ver["Target"],errors="coerce"); act=pd.to_numeric(ver["Actual"],errors="coerce")
            tol=pd.to_numeric(ver["Tolerance"],errors="coerce").fillna(0).abs()
            ver["Status"]=np.where(act.isna(),"Pending",np.where((act-tgt).abs()<=tol,"Pass","Review"))
            _industrial_platform_session_state()["decision_verification_df"]=ver

        did=_industrial_platform_session_state().get("decision_active_id")
        if st.button("💾 Save / Update Decision Card",type="primary",use_container_width=True,key="decision_save"):
            try:
                metrics={"Baseline":baseline,"Alternatives":alternatives.to_dict("records"),"KPIs":kpis.to_dict("records")}
                assumptions={"Constraints":constraints,"Reviewer":reviewer}
                uncertainty={"Statement":uncertainty_text}
                did=did or create_decision(title,module,metrics,assumptions,uncertainty,username,"Draft")
                save_decision_spec(
                    did,username,{"definition":baseline},alternatives.to_dict("records"),
                    {"definition":constraints},kpis.to_dict("records"),uncertainty,
                    [x.strip() for x in evidence_text.splitlines() if x.strip()],ver.to_dict("records")
                )
                _industrial_platform_session_state()["decision_active_id"]=did
                st.success(f"Decision card saved: {did}")
            except Exception as exc:
                st.error(f"Decision card save failed safely: {exc}")

        did=_industrial_platform_session_state().get("decision_active_id")
        if did:
            spec=load_decision_spec(did,username) or {}
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as conn:
                row=conn.execute("SELECT decision_id,title,status,owner,created_at,updated_at FROM experience_decisions WHERE decision_id=? AND owner=?",(did,username)).fetchone()
            if row:
                status=str(row[2])
                c1,c2,c3,c4=st.columns(4)
                c1.metric("Status",status); c2.metric("Alternatives",len(spec.get("alternatives",[])))
                c3.metric("Evidence items",len(spec.get("evidence",[]))); c4.metric("Verification KPIs",len(spec.get("verification",[])))
                st.dataframe(pd.DataFrame([dict(zip(["ID","Title","Status","Owner","Created","Updated"],row))]),use_container_width=True,hide_index=True)
                transitions={"Draft":"Validated","Validated":"Proposed","Proposed":"Review","Review":"Approved","Approved":"Implemented","Implemented":"Verified"}
                next_status=transitions.get(status)
                comment=st.text_input("Transition comment",f"{next_status or 'No next state'} — reviewed by {reviewer}",key="decision_transition_comment")
                if next_status and st.button(f"➡️ Move to {next_status}",use_container_width=True,key="decision_transition"):
                    try:
                        if next_status in {"Validated","Proposed","Review","Approved"} and (not spec.get("alternatives") or not spec.get("kpis") or not spec.get("evidence")):
                            raise ValueError("Complete alternatives, KPI definitions and evidence before governance progression.")
                        if next_status=="Verified":
                            rows=spec.get("verification",[])
                            if not rows: raise ValueError("At least one verification KPI is required.")
                            pending=[x for x in rows if str(x.get("Status","")).strip().lower() not in {"pass","verified","complete"}]
                            if pending: raise ValueError("Verification contains pending/review KPI rows.")
                        transition_decision(did,username,next_status,comment)
                        st.success(f"Decision moved to {next_status}."); st.rerun()
                    except Exception as exc:
                        st.error(f"Decision transition blocked safely: {exc}")
                hist=decision_approval_history(did)
                if not hist.empty:
                    st.markdown("#### Approval history"); st.dataframe(hist,use_container_width=True,hide_index=True)
        _industrial_platform_session_state()["decision_alternatives_df"]=alternatives.copy(deep=True)
        _industrial_platform_session_state()["decision_kpi_df"]=kpis.copy(deep=True)
        _industrial_platform_session_state()["decision_verification_df"]=ver.copy(deep=True)
        render_export_bar(module,[("Decision Alternatives",alternatives),("Decision KPIs",kpis),("Decision Verification",ver)],tier,username)
    elif module=="Industrial Data Platform":
        st.markdown("### Industrial Data Platform")
        st.caption(
            "Register reusable datasets, inspect their quality, browse immutable versions, "
            "and load a selected version into the shared engineering workspace."
        )
        up = st.file_uploader(
            "📥 Import a CSV or Excel workbook",
            type=["csv", "xlsx"],
            key="data_platform_upload",
            help="Excel sheets are normalized to separate CSV dataset versions. The original workbook is not overwritten.",
        )
        platform_state = _industrial_platform_session_state()
        current_workspace = str(
            platform_state.get("shoir_workspace_name")
            or platform_state.get("workspace")
            or platform_state.get("active_workspace_name")
            or "default"
        )
        dataset_scope = _dataset_scope_from_session(platform_state, username)
        staging_environment = False
        staging_token = str(
            _industrial_platform_session_state().get("remote_session_token") or ""
        )
        try:
            from durable_account_store import APP_ENVIRONMENT, edge_list_platform_records
            staging_environment = str(APP_ENVIRONMENT).casefold() == "staging"
        except Exception:
            edge_list_platform_records = None

        if up is not None:
            try:
                raw = up.getvalue()
                lower = up.name.lower()
                if lower.endswith(".csv"):
                    sheets = {"CSV": pd.read_csv(io.BytesIO(raw))}
                else:
                    with pd.ExcelFile(io.BytesIO(raw)) as workbook:
                        sheets = {
                            sheet: pd.read_excel(workbook, sheet_name=sheet)
                            for sheet in workbook.sheet_names
                        }
                upload_sha256 = hashlib.sha256(raw).hexdigest()
                upload_fingerprint = hashlib.sha256(
                    json.dumps(
                        [
                            str(username).casefold(),
                            current_workspace,
                            up.name,
                            upload_sha256,
                        ],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                ).hexdigest()
                state = _industrial_platform_session_state()
                if state.get("data_platform_processed_upload_fingerprint") == upload_fingerprint:
                    st.info(
                        "This exact file has already been registered in this session. "
                        "The persistent catalogue below shows its saved dataset versions."
                    )
                else:
                    st.write({
                        "file": up.name,
                        "sheets": list(sheets),
                        "bytes": len(raw),
                        "sha256": upload_sha256,
                        "provenance": "IMPORTED",
                    })
                    for sheet_name, frame in sheets.items():
                        if frame.columns.duplicated().any():
                            duplicate_columns = frame.columns[
                                frame.columns.duplicated()
                            ].astype(str).tolist()
                            raise ValueError(
                                "The source contains duplicate column labels; rename them before registration: "
                                + ", ".join(duplicate_columns[:8])
                            )
                        if staging_environment:
                            if (
                                not state.get("authenticated")
                                or str(state.get("current_user") or "").casefold()
                                != str(username or "").casefold()
                                or not staging_token
                            ):
                                raise PermissionError(
                                    "Sign in to the matching staging account before registering a durable dataset."
                                )
                        transform_log = [{
                            "operation": "normalize_sheet_to_csv",
                            "source_file": up.name[:240],
                            "sheet_name": str(sheet_name)[:160],
                            "status": "completed",
                        }]
                        existing_dataset_id = st.text_input(
                            f"Existing dataset ID for \"{sheet_name}\" (optional)",
                            key=(
                                "data_platform_existing_dataset_"
                                + hashlib.sha1(str(sheet_name).encode()).hexdigest()[:12]
                            ),
                            help=(
                                "Leave blank to create a new dataset. Enter an ID copied from "
                                "the registered catalogue to append a new immutable version "
                                "to that dataset."
                            ),
                        ).strip()
                        dataset_id = register_dataset(
                            str(sheet_name),
                            up.name,
                            frame,
                            username=username,
                            workspace=current_workspace,
                            token=staging_token,
                            transformations=transform_log,
                            dataset_id=existing_dataset_id or None,
                        )
                        registration = state.get("data_platform_latest_registration", {})
                        version = registration.get("version")
                        shared_signature = str(
                            registration.get("data_hash")
                            or hashlib.sha256(
                                frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
                            ).hexdigest()
                        )
                        _activate_dataset_for_shared_workspace(
                            frame,
                            filename=up.name,
                            sheet=str(sheet_name),
                            signature=shared_signature,
                        )
                        state["shoir_active_dataset_id"] = dataset_id
                        state["shoir_active_dataset_version"] = int(version or 1)
                        state["data_platform_latest_dataset_id"] = dataset_id
                        state["data_platform_latest_version"] = int(version or 1)
                        st.subheader(str(sheet_name))
                        st.caption(
                            f"IMPORTED · {len(frame):,} rows · {len(frame.columns):,} columns · "
                            f"dataset {dataset_id}"
                        )
                        if version:
                            st.success(f"Registered immutable dataset version {version}.")
                        else:
                            st.success(f"Registered dataset {dataset_id}.")
                        lineage_status = state.get("shoir_dataset_lineage_invalidation", {})
                        if isinstance(lineage_status, Mapping) and str(lineage_status.get("status") or "").endswith("FAILED"):
                            st.error("The dataset was registered, but previous dependent analyses could not be invalidated. Dependent engineering record creation is blocked. Review the lineage status before continuing.")
                        elif state.get("shoir_dataset_lineage_blocked") is True:
                            st.error("The dataset version is saved but lineage has not been accepted; dependent engineering records remain blocked.")
                        _render_dataset_profile(
                            frame,
                            str(sheet_name),
                            f"data_platform_import_{hashlib.sha1(str(sheet_name).encode()).hexdigest()[:10]}",
                        )
                        with st.expander("Preview imported records", expanded=False):
                            st.dataframe(frame.head(100), use_container_width=True)
                    state["data_platform_processed_upload_fingerprint"] = upload_fingerprint
            except Exception as exc:
                st.error(f"Dataset import/registration failed safely: {exc}")

        st.markdown("### Registered dataset catalogue")
        active_dependency = platform_state.get("shoir_active_dataset_dependency")
        lineage_blocked = platform_state.get("shoir_dataset_lineage_blocked") is True
        if isinstance(active_dependency, Mapping):
            st.caption(
                "Active dataset dependency: "
                f"{active_dependency.get('dataset_id')} · version {active_dependency.get('version')} · "
                f"SHA-256 {str(active_dependency.get('data_hash') or '')[:16]}…"
            )
            if not bool(active_dependency.get("current_version_verified")):
                st.error("A historical dataset version is loaded. New dependent engineering records are blocked until the current dataset head is loaded.")
            elif lineage_blocked:
                st.error("Dataset lineage invalidation has not been confirmed. New engineering records are blocked until the stale-dependency check succeeds.")
            tracking_enabled = st.checkbox(
                "Attach the active dataset version to new Industrial Intelligence / Digital Thread records",
                value=bool(platform_state.get("shoir_dataset_dependency_tracking_enabled", True)),
                disabled=lineage_blocked or not bool(active_dependency.get("current_version_verified")),
                key="data_platform_dataset_lineage_tracking",
                help="The saved record stores the immutable dataset ID, version, content hash and version fingerprint. A later dataset version marks old dependent records and Digital Thread nodes stale.",
            )
            platform_state["shoir_dataset_dependency_tracking_enabled"] = bool(tracking_enabled)
        else:
            st.info("Load or register a managed dataset version to enable automatic dataset-to-analysis lineage.")
        catalog = pd.DataFrame()
        version_records: list[dict[str, Any]] = []
        if staging_environment:
            if (
                _industrial_platform_session_state().get("authenticated")
                and str(_industrial_platform_session_state().get("current_user") or "").casefold()
                == str(username or "").casefold()
                and staging_token
                and edge_list_platform_records is not None
            ):
                try:
                    records = edge_list_platform_records(
                        username,
                        staging_token,
                        current_workspace,
                        "dataset",
                        5000,
                        **dataset_scope,
                    )
                    catalog_rows = []
                    for record in records:
                        payload = record.get("payload_json") or {}
                        if isinstance(payload, str):
                            payload = json.loads(payload)
                        if isinstance(payload, dict):
                            catalog_rows.append(payload)
                    catalog = pd.DataFrame(catalog_rows)
                except Exception as exc:
                    st.error(f"Could not load the authenticated dataset catalogue: {exc}")
            else:
                st.info(
                    "Sign in to the matching staging account to browse persisted datasets. "
                    "This route will not fall back to local or guest data."
                )
        else:
            try:
                with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as conn:
                    catalog = pd.read_sql(
                        "SELECT * FROM platform_datasets ORDER BY created_at DESC",
                        conn,
                    )
            except Exception as exc:
                st.error(f"Local dataset catalogue is unavailable: {exc}")

        if catalog.empty:
            st.info("No registered datasets are available in this workspace yet.")
        else:
            visible_columns = [
                column for column in (
                    "dataset_id", "name", "source_name", "version", "row_count",
                    "column_count", "data_hash", "registered_at", "updated_at",
                )
                if column in catalog.columns
            ]
            st.dataframe(
                catalog[visible_columns] if visible_columns else catalog,
                use_container_width=True,
                hide_index=True,
            )

            if staging_environment:
                if edge_list_platform_records is not None and staging_token:
                    try:
                        records = edge_list_platform_records(
                            username,
                            staging_token,
                            current_workspace,
                            "dataset_version",
                            10000,
                            **dataset_scope,
                        )
                        for record in records:
                            payload = record.get("payload_json") or {}
                            if isinstance(payload, str):
                                payload = json.loads(payload)
                            if isinstance(payload, dict):
                                version_records.append(payload)
                    except Exception as exc:
                        st.warning(f"Historical dataset versions could not be loaded: {exc}")

                if "dataset_id" in catalog.columns:
                    dataset_ids = catalog["dataset_id"].dropna().astype(str).drop_duplicates().tolist()
                    if dataset_ids:
                        selected_dataset = st.selectbox(
                            "Dataset",
                            dataset_ids,
                            key="data_platform_load_dataset_id",
                        )
                        available_versions = [
                            row for row in version_records
                            if str(row.get("dataset_id") or "") == selected_dataset
                            and isinstance(row.get("version"), (int, float))
                        ]
                        available_versions.sort(
                            key=lambda row: int(row.get("version") or 0),
                            reverse=True,
                        )
                        current_rows = catalog[
                            catalog["dataset_id"].astype(str) == selected_dataset
                        ]
                        current_version = 1
                        if not current_rows.empty:
                            try:
                                current_version = int(current_rows.iloc[0].get("version") or 1)
                            except (TypeError, ValueError):
                                current_version = 1
                        version_numbers = sorted(
                            {int(row["version"]) for row in available_versions},
                            reverse=True,
                        )
                        if current_version not in version_numbers:
                            version_numbers.insert(0, current_version)
                        selected_version = st.selectbox(
                            "Version",
                            version_numbers,
                            index=0,
                            format_func=lambda value: (
                                f"Version {value}"
                                + (" · current" if int(value) == current_version else " · historical")
                            ),
                            key=f"data_platform_version_{hashlib.sha1(selected_dataset.encode()).hexdigest()[:10]}",
                        )
                        selected_metadata = next(
                            (
                                row for row in available_versions
                                if int(row.get("version") or 0) == int(selected_version)
                            ),
                            {},
                        )
                        if selected_metadata:
                            st.caption(
                                f"SHA-256: {str(selected_metadata.get('data_hash') or '')[:16]}… · "
                                f"{int(selected_metadata.get('row_count') or 0):,} rows · "
                                f"{int(selected_metadata.get('column_count') or 0):,} columns"
                            )
                        if st.button(
                            "Load selected version into the shared workspace",
                            key=f"data_platform_load_{hashlib.sha1((selected_dataset + str(selected_version)).encode()).hexdigest()[:12]}",
                        ):
                            try:
                                loaded = load_registered_dataset(
                                    selected_dataset,
                                    username,
                                    current_workspace,
                                    staging_token,
                                    version=int(selected_version),
                                )
                                st.success(
                                    f"Loaded {selected_dataset} · version {selected_version} · "
                                    f"{len(loaded):,} rows."
                                )
                                _render_dataset_profile(
                                    loaded,
                                    selected_dataset,
                                    f"data_platform_loaded_{hashlib.sha1((selected_dataset + str(selected_version)).encode()).hexdigest()[:10]}",
                                )
                                with st.expander("Preview loaded records", expanded=False):
                                    st.dataframe(loaded.head(100), use_container_width=True)
                            except Exception as load_exc:
                                st.error(f"Dataset version load failed safely: {load_exc}")
            else:
                st.caption(
                    "Local development catalogues track metadata only. Durable file upload, "
                    "historical-version retrieval and shared workspace activation require the staging backend."
                )
    elif module=="Capital Investment & Engineering Economics":
        cf=st.data_editor(_industrial_platform_session_state().setdefault("capex_df",pd.DataFrame({"Year":[1,2,3,4,5],"Cash Flow":[45000,50000,55000,60000,65000]})),num_rows="dynamic",use_container_width=True,key="capex_editor")
        initial=st.number_input("Initial investment",0.0,100000000.0,180000.0,key="capex_initial"); rate=st.number_input("Discount rate",0.0,1.0,.1,key="capex_rate")
        salvage=st.number_input("Salvage value",0.0,100000000.0,0.0,key="capex_salvage")
        if st.button("💰 Calculate NPV / IRR / Payback",type="primary",use_container_width=True,key="capex_run"): _industrial_platform_session_state()["capex_result"]=capital_metrics(initial,cf["Cash Flow"].tolist(),rate,salvage)
        if "capex_result" in _industrial_platform_session_state(): st.json(_industrial_platform_session_state()["capex_result"])
        render_export_bar(module,[("Cash Flows",cf),("Capital Metrics",pd.DataFrame([_industrial_platform_session_state().get("capex_result",{})]))],tier,username)
    elif module=="Workforce Engineering":
        tabs=st.tabs(["Balance & Takt","Staffing","Skills / Ergonomics"])
        with tabs[0]:
            elems=st.data_editor(_industrial_platform_session_state().setdefault("work_elements",pd.DataFrame({"Element":["Pick","Assemble","Inspect","Pack"],"TimeMin":[2.5,3.5,1.5,2.0]})),num_rows="dynamic",use_container_width=True,key="work_editor")
            takt=st.number_input("Takt time (min)",0.1,120.0,5.0,key="takt")
            if st.button("⚖️ Balance Line",type="primary",use_container_width=True,key="balance_run"): _industrial_platform_session_state()["balance_result"],_industrial_platform_session_state()["balance_metrics"]=line_balance(elems,takt)
            if "balance_result" in _industrial_platform_session_state(): st.dataframe(_industrial_platform_session_state()["balance_result"],use_container_width=True); st.json(_industrial_platform_session_state()["balance_metrics"])
        with tabs[1]:
            staff=st.number_input("Staff",1,500,10,key="staff"); mins=st.number_input("Minutes/shift",60.0,1440.0,480.0,key="staff_mins"); prod=st.slider("Productive %",10,100,85,key="staff_prod")
            st.json(staffing_capacity(staff,mins,prod))
        with tabs[2]:
            skill=st.data_editor(_industrial_platform_session_state().setdefault("skills_df",pd.DataFrame({"Employee":["E1","E2","E3"],"Skill":["Welding","Assembly","Inspection"],"Level":[3,2,4]})),num_rows="dynamic",use_container_width=True,key="skills_editor")
            st.dataframe(skill,use_container_width=True)
        render_export_bar(module,[("Work Elements",elems),("Balance",_industrial_platform_session_state().get("balance_result",pd.DataFrame())),("Skills",skill)],tier,username)
    elif module=="Industrial Sustainability & LCA":
        df=st.data_editor(_industrial_platform_session_state().setdefault("sustain_df",pd.DataFrame({"Activity":["Electricity","Diesel","Freight"],"Scope":["Scope 2","Scope 1","Scope 3"],"LifeCycleStage":["Operations","Operations","Distribution"],"Quantity":[10000,2500,15000],"EmissionFactor":[0.42,2.68,0.1]})),num_rows="dynamic",use_container_width=True,key="sustain_editor")
        if st.button("🌱 Calculate Footprint",type="primary",use_container_width=True,key="sustain_run"): _industrial_platform_session_state()["sustain_result"]=sustainability_accounting(df)
        if "sustain_result" in _industrial_platform_session_state():
            res=_industrial_platform_session_state()["sustain_result"]; st.metric("Total tCO2e",f'{res["tCO2e"].sum():,.2f}'); st.dataframe(lca_summary(res),use_container_width=True); fig=px.bar(res,x="Activity",y="tCO2e",color="Scope",title="Lifecycle Footprint")
            st.plotly_chart(fig,use_container_width=True)
        render_export_bar(module,[("Sustainability Inputs",df),("Footprint",_industrial_platform_session_state().get("sustain_result",pd.DataFrame()))],[("Footprint",fig)] if "fig" in locals() else [],tier,username)
    elif module=="Benchmarking & Engineering Standards":
        actual=st.data_editor(_industrial_platform_session_state().setdefault("benchmark_actual",pd.DataFrame({"Metric":["OEE","OTIF","Inventory Turns","Energy per Unit"],"Actual":[82,96,5.2,1.8]})),num_rows="dynamic",use_container_width=True,key="benchmark_actual_editor")
        bench=st.data_editor(_industrial_platform_session_state().setdefault("benchmark_targets",pd.DataFrame({"Metric":["OEE","OTIF","Inventory Turns","Energy per Unit"],"Benchmark":[85,98,6.0,1.5],"Unit":["%","%","x","kWh/unit"],"Source":["Company Target"]*4,"Source Date":["2026-01"]*4})),num_rows="dynamic",use_container_width=True,key="benchmark_targets_editor")
        if st.button("📏 Compare Benchmarks",type="primary",use_container_width=True,key="benchmark_run"): _industrial_platform_session_state()["benchmark_result"]=benchmark_compare(actual,bench)
        if "benchmark_result" in _industrial_platform_session_state(): st.dataframe(_industrial_platform_session_state()["benchmark_result"],use_container_width=True)
        render_export_bar(module,[("Actual",actual),("Benchmarks",bench),("Comparison",_industrial_platform_session_state().get("benchmark_result",pd.DataFrame()))],tier,username)
    elif module=="Engineering Validation Center":
        st.subheader("✅ Engineering Validation Center")
        st.caption("Validate structure, required fields, numeric ranges, data quality, model feasibility and result health before using a module output in a decision.")
        staged_validation = _industrial_platform_session_state().get(f"{_module_slug(module)}_import_df")
        if "validation_df" not in _industrial_platform_session_state():
            _industrial_platform_session_state()["validation_df"] = (
                staged_validation.copy(deep=True)
                if isinstance(staged_validation, pd.DataFrame) and not staged_validation.empty
                else pd.DataFrame({
                    "Metric":["Cost","Service Level","Capacity","Lead Time"],
                    "Value":[100000,95,12000,7],
                    "Unit":["USD","%","units","days"],
                })
            )
        default_validation = _industrial_platform_session_state()["validation_df"]
        validation_df = st.data_editor(
            default_validation,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            key="validation_editor_v2",
        )
        _industrial_platform_session_state()["validation_df"] = validation_df.copy(deep=True)

        st.markdown("#### Numeric validation limits")
        default_ranges = _industrial_platform_session_state().setdefault(
            "validation_ranges_df",
            pd.DataFrame({
                "Field":["Value"],
                "Minimum":[0.0],
                "Maximum":[1000000.0],
            }),
        )
        ranges_df = st.data_editor(
            default_ranges,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            key="validation_ranges_editor",
        )
        _industrial_platform_session_state()["validation_ranges_df"] = ranges_df.copy(deep=True)

        if st.button("🔎 Validate dataset & model health", type="primary", use_container_width=True, key="validation_run_v2"):
            required = ["Metric","Value","Unit"]
            numeric_ranges = {}
            for row in ranges_df.to_dict("records"):
                field = str(row.get("Field","")).strip()
                if not field:
                    continue
                try:
                    lo = float(row.get("Minimum"))
                    hi = float(row.get("Maximum"))
                except (TypeError, ValueError):
                    continue
                if lo > hi:
                    lo, hi = hi, lo
                numeric_ranges[field] = (lo, hi)
            result = validate_table(validation_df, required=required, numeric_ranges=numeric_ranges)
            health = model_health(
                validation_df,
                feasible=bool(result["valid"]),
                solver_status="Validated" if result["valid"] else "Blocked",
                stability="Assessed from deterministic validation rules",
                uncertainty="Not assessed unless explicitly recorded",
                reproducible=True,
            )
            _industrial_platform_session_state()["validation_result"] = result
            _industrial_platform_session_state()["validation_health"] = health

        result = _industrial_platform_session_state().get("validation_result")
        health = _industrial_platform_session_state().get("validation_health")
        if isinstance(result, dict):
            q = result.get("quality", {})
            c1,c2,c3,c4 = st.columns(4)
            c1.metric("Validation", "PASS" if result.get("valid") else "BLOCKED")
            c2.metric("Data quality", f'{float(q.get("score",0)):.1f}%')
            c3.metric("Errors", f'{len(result.get("errors",[])):,}')
            c4.metric("Warnings", f'{len(result.get("warnings",[])):,}')

            if health:
                health_df = pd.DataFrame([
                    {"Check":"Data quality","Status":health.get("data_quality","—")},
                    {"Check":"Feasibility","Status":health.get("feasibility","—")},
                    {"Check":"Model stability","Status":health.get("model_stability","—")},
                    {"Check":"Reproducibility","Status":health.get("reproducible","—")},
                ])
                st.dataframe(health_df, use_container_width=True, hide_index=True)
                numeric_health = pd.DataFrame({
                    "Metric":["Data quality","Errors","Warnings"],
                    "Value":[
                        float(q.get("score",0)),
                        float(len(result.get("errors",[]))),
                        float(len(result.get("warnings",[]))),
                    ],
                })
                st.plotly_chart(
                    px.bar(numeric_health, x="Metric", y="Value", title="Validation health overview"),
                    use_container_width=True,
                )
            if result.get("errors"):
                for item in result["errors"]:
                    st.error(item)
            if result.get("warnings"):
                for item in result["warnings"]:
                    st.warning(item)
            if not result.get("errors") and not result.get("warnings"):
                st.success("No validation errors or data-quality warnings were detected.")
        st.dataframe(validation_df, use_container_width=True, hide_index=True)
        render_export_bar(
            module,
            [
                ("Validation Table", validation_df),
                ("Validation Ranges", ranges_df),
                ("Validation Health", pd.DataFrame([health]) if isinstance(health, dict) else pd.DataFrame()),
            ],
            tier,
            username=username,
        )
    elif module=="Advanced Engineering Copilot":
        st.info("Advanced Copilot orchestration is configured through the main AI Copilot module. Use the AI Copilot to approve multi-step workflows; this module exposes governance and execution history.")
        st.write("Available tool families:",[x["name"] for x in PLATFORM_CATALOG if x["tier"] in ("Starter","Mid-Tier Pro","Professional","Enterprise")][:20])
    elif module=="Live Industrial Digital Twin":
        tel=st.data_editor(_industrial_platform_session_state().setdefault("twin_tel",pd.DataFrame({"Asset":["CNC-01","CNC-01","Packing-01"],"Timestamp":[_now(),_now(),_now()],"Metric":["Temperature","Vibration","Temperature"],"Value":[65,2.4,72],"Source":["simulated","simulated","simulated"]})),num_rows="dynamic",use_container_width=True,key="twin_editor")
        if st.button("🌐 Update Twin State",type="primary",use_container_width=True,key="twin_update"):
            with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as c:
                for r in tel.to_dict("records"): c.execute("INSERT INTO telemetry_events(asset_id,ts,metric,value,source) VALUES(?,?,?,?,?)",(r["Asset"],str(r["Timestamp"]),r["Metric"],float(r["Value"]),r["Source"]))
                c.commit()
        with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as c: stored=pd.read_sql("SELECT * FROM telemetry_events ORDER BY id DESC LIMIT 100",c)
        st.dataframe(stored,use_container_width=True,hide_index=True)
        st.success("Twin state synchronized from persisted telemetry.")
        render_export_bar(module,[("Telemetry Input",tel),("Stored Telemetry",stored)],tier,username)
    elif module=="Advanced ML Demand Forecasting":
        st.subheader("📈 Advanced Engineering Forecasting Studio")
        st.caption("Forecast demand, capacity, downtime, inventory, lead time, quality and energy with one transparent validated engine.")
        df=st.data_editor(
            _industrial_platform_session_state().setdefault("forecast_df",pd.DataFrame({
                "Date":pd.date_range("2026-01-01",periods=36,freq="MS"),
                "Demand":np.maximum(100,np.linspace(500,760,36)+np.sin(np.arange(36))*60),
                "Capacity":[720]*36,
                "Downtime":18+3*np.sin(np.arange(36)/2),
                "Inventory":850+20*np.cos(np.arange(36)/2),
                "Lead Time":6+0.4*np.sin(np.arange(36)/3),
                "Quality":98.0-0.2*np.sin(np.arange(36)/2),
                "Energy":1200+70*np.sin(np.arange(36)/4),
                "Promotion":[0,0,1,0,0,1]*6,
            })),num_rows="dynamic",use_container_width=True,key="forecast_editor"
        )
        subject=st.selectbox("Forecast subject",list(FORECAST_TARGETS.keys()),key="forecast_subject")
        cols=list(df.columns); suggested=infer_forecast_target(cols,subject)
        default_target=cols.index(suggested) if suggested in cols else (1 if len(cols)>1 else 0)
        c1,c2,c3=st.columns(3)
        with c1: date_col=st.selectbox("Time column",cols,index=0,key="forecast_date")
        with c2: target_col=st.selectbox("Target KPI",cols,index=default_target,key="forecast_target")
        with c3: horizon=st.number_input("Forecast periods",1,104,12,key="forecast_horizon")
        ext=st.multiselect("Optional external drivers",[x for x in cols if x not in {date_col,target_col}],key="forecast_ext")
        holdout=st.number_input("Holdout periods",0,24,6,key="forecast_holdout")
        if st.button("🧠 Train, Validate & Forecast",type="primary",use_container_width=True,key="forecast_run"):
            try:
                result,metrics=engineering_forecast(df,date_col,target_col,ext,int(horizon),holdout=int(holdout))
                _industrial_platform_session_state()["forecast_result"]=result; _industrial_platform_session_state()["forecast_metrics"]=metrics
            except Exception as exc: st.error(f"Forecast failed safely: {exc}")
        if "forecast_result" in _industrial_platform_session_state():
            fr=_industrial_platform_session_state()["forecast_result"]; met=_industrial_platform_session_state().get("forecast_metrics",{})
            future=fr[fr["Series"].astype(str).eq("Forecast")].copy() if "Series" in fr.columns else fr
            k1,k2,k3,k4=st.columns(4)
            k1.metric("Holdout MAE",f'{float(met.get("Holdout MAE",float("nan"))):.3g}')
            k2.metric("Holdout R²",f'{float(met.get("Holdout R2",float("nan"))):.3f}')
            k3.metric("Residual σ",f'{float(met.get("Residual Std",0.0)):.3g}')
            k4.metric("Forecast rows",f'{len(future):,}')
            st.dataframe(fr,use_container_width=True,hide_index=True); st.json(met)
            fig=px.line(future,x="Date",y=["Forecast","Lower 95%","Upper 95%"],title=f"{subject} Forecast · 95% uncertainty band")
            st.plotly_chart(fig,use_container_width=True)
            render_export_bar(module,[("History + Forecast",fr),("Forecast Metrics",pd.DataFrame([met]))],[("Engineering Forecast",fig)],tier,username)
    elif module=="Scenario Versioning & Comparison":
        st.subheader("🧪 Scenario Versioning")
        base=st.data_editor(_industrial_platform_session_state().setdefault("scenario_df",pd.DataFrame({"Scenario":["Baseline Q3 Logistics","High-Tariff Expansion","Supplier Shock"],"Cost":[100000,125000,140000],"Service":[95,91,84],"Capacity":[10000,9500,8200],"Carbon":[1000,1100,1250]})),num_rows="dynamic",use_container_width=True,key="scenario_editor")
        if st.button("💾 Save Scenario Versions",type="primary",use_container_width=True,key="scenario_save"):
            for r in base.to_dict("records"): save_scenario(r["Scenario"],"Baseline Q3 Logistics",r,{},username)
            st.success("Scenario versions saved.")
        saved=scenario_table(); st.dataframe(saved,use_container_width=True,hide_index=True)
        if len(base)>=2:
            st.plotly_chart(px.bar(base,x="Scenario",y=["Cost","Service","Capacity","Carbon"],barmode="group",title="Side-by-side Scenario Comparison"),use_container_width=True)
        render_export_bar(module,[("Scenario Inputs",base),("Persisted Scenarios",saved)],tier,username)
    elif module=="Team Workspaces & RBAC":
        st.subheader("👥 Team Workspace & Role-Based Access")
        st.warning(
            "Legacy local membership metadata only. These rows are stored in the "
            "application-local compatibility database and do not grant or revoke "
            "access to organization workspaces, shared workbook data, files or APIs. "
            "Use Organization-managed teams for server-enforced organization roles."
        )
        st.caption("Membership changes are checked server-side. Only current workspace Owners/Admins can edit members; membership and role values are validated before persistence.")
        ws=st.text_input("Workspace name","Plant-01 Engineering",key="workspace_name")
        try:
            saved=list_workspace_members(ws,username)
        except Exception as exc:
            st.error(f"Workspace access was denied or could not be loaded: {type(exc).__name__}: {exc}")
            st.info("Check the workspace name or ask its Owner to add your account before continuing.")
            return
        members_key="workspace_members_df_"+hashlib.sha256(ws.strip().casefold().encode("utf-8")).hexdigest()[:12]
        if members_key not in _industrial_platform_session_state():
            _industrial_platform_session_state()[members_key]=saved.copy(deep=True)
        members=st.data_editor(
            _industrial_platform_session_state()[members_key],
            num_rows="dynamic",
            use_container_width=True,
            key="workspace_members_editor_"+hashlib.sha256(ws.strip().casefold().encode("utf-8")).hexdigest()[:12],
            column_config={
                "Username":st.column_config.TextColumn("Username",required=True),
                "Role":st.column_config.SelectboxColumn("Role",options=list(WORKSPACE_ROLES),required=True),
                "Updated At":st.column_config.TextColumn("Updated At",disabled=True),
            },
        )
        if st.button("💾 Save Workspace Members",type="primary",use_container_width=True,key="workspace_save"):
            try:
                saved=save_workspace_members(ws,username,members.to_dict("records"))
                _industrial_platform_session_state()[members_key]=saved.copy(deep=True)
                st.success("Workspace membership saved after server-side identity and role validation.")
            except Exception as exc:
                st.error(f"Workspace membership was not changed: {type(exc).__name__}: {exc}")
        st.markdown("### Members available to this workspace")
        st.dataframe(saved,use_container_width=True,hide_index=True)
        render_export_bar(module,[("Workspace Members",saved)],tier,username)
    elif module=="Executive Report Center":
        st.subheader("📋 Executive Report Center")
        report=st.data_editor(_industrial_platform_session_state().setdefault("exec_report_df",pd.DataFrame({"KPI":["Cost","Service Level","Carbon","Risk"],"Baseline":[100,95,100,10],"Scenario":[92,97,84,8],"Unit":["index","%","index","index"]})),num_rows="dynamic",use_container_width=True,key="exec_report_editor")
        fig=px.bar(report,x="KPI",y=["Baseline","Scenario"],barmode="group",title="Executive KPI Comparison")
        st.plotly_chart(fig,use_container_width=True)
        render_export_bar(module,[("Executive KPIs",report)],[("Executive KPI Chart",fig)],tier,username)
    elif module=="Predictive Maintenance Digital Twin":
        st.subheader("🛠️ Predictive Maintenance")
        maint=st.data_editor(_industrial_platform_session_state().setdefault("maint_df",pd.DataFrame({"Asset":["CNC-01","Press-02","Packing-01"],"Temperature":[65,82,71],"Vibration":[1.1,3.8,2.2],"RuntimeHours":[1200,3200,2100]})),num_rows="dynamic",use_container_width=True,key="maint_editor")
        if st.button("🔮 Score Maintenance Risk",type="primary",use_container_width=True,key="maint_run"):
            try: _industrial_platform_session_state()["maint_result"]=predictive_maintenance_score(maint)
            except Exception as exc: st.error(f"Maintenance analysis failed safely: {exc}")
        if "maint_result" in _industrial_platform_session_state(): st.dataframe(_industrial_platform_session_state()["maint_result"],use_container_width=True)
        render_export_bar(module,[("Telemetry Features",maint),("Maintenance Risk",_industrial_platform_session_state().get("maint_result",pd.DataFrame()))],tier,username)
    elif module=="Localization & Multi-Currency":
        st.subheader("🌍 Localization & Multi-Currency")
        fx=st.data_editor(_industrial_platform_session_state().setdefault("currency_df",pd.DataFrame({"Item":["Facility A","Facility B","Supplier C"],"Amount":[100000,85000,120000],"Currency":["USD","EUR","SAR"],"Region":["US","EU","SA"]})),num_rows="dynamic",use_container_width=True,key="currency_editor")
        rates=st.text_area("Rates to base currency (1 base = rate units)",'{"USD":1,"EUR":0.92,"SAR":3.75}',key="currency_rates")
        base_cur=st.text_input("Base currency","USD",key="base_currency")
        if st.button("💱 Convert to Base Currency",type="primary",use_container_width=True,key="currency_run"):
            try: _industrial_platform_session_state()["currency_result"]=currency_convert(fx,"Amount","Currency",base_cur,json.loads(rates))
            except Exception as exc: st.error(f"Currency conversion failed safely: {exc}")
        if "currency_result" in _industrial_platform_session_state(): st.dataframe(_industrial_platform_session_state()["currency_result"],use_container_width=True)
        rules=st.data_editor(_industrial_platform_session_state().setdefault("trade_rules_df",pd.DataFrame({"Region From":["SA","EU"],"Region To":["EU","SA"],"Product Class":["Industrial","Industrial"],"Rule":["Check customs code","Check origin documentation"],"Active":[True,True]})),num_rows="dynamic",use_container_width=True,key="trade_rules_editor")
        render_export_bar(module,[("Currency Inputs",fx),("Converted",_industrial_platform_session_state().get("currency_result",pd.DataFrame())),("Trade Rules",rules)],tier,username)
    elif module=="Enterprise Security & Governance":
        tabs=st.tabs(["Posture","Roles","Audit"])
        with tabs[0]:
            st.json({"MFA":"Configuration surface — provider enforcement not verified","SSO/OIDC":"Configuration surface — connection not verified","SAML":"Configuration surface — provider flow not verified","SCIM":"Configuration surface — provisioning not verified","Workspace isolation":"Partial — Team Workspaces membership is checked server-side; remaining routes require review","Audit logging":"Available in the application database; deployment durability not verified","Data retention":"Configurable — deletion/retention execution requires verification","Secrets":"Use Streamlit secrets/environment variables; deployment configuration requires review"})
        with tabs[1]:
            role=_industrial_platform_session_state().setdefault("security_roles",pd.DataFrame({"Role":["Owner","Planner","Engineer","Viewer"],"Read":["Yes","Yes","Yes","Yes"],"Write":["Yes","Yes","Yes","No"],"Execute":["Yes","Yes","Yes","No"],"Admin":["Yes","No","No","No"]}))
            st.caption("Role matrix preview only. Editing this display does not change authorization policy. Enforced access checks are server-side and separately tested.")
            st.dataframe(role,use_container_width=True,hide_index=True)
        with tabs[2]:
            audit_workspace=str(
                _industrial_platform_session_state().get("shoir_workspace_name")
                or _industrial_platform_session_state().get("workspace")
                or _industrial_platform_session_state().get("active_workspace_name")
                or "default"
            )
            try:
                from shoir_enterprise_layer import enforce_action_gate
                enforce_action_gate(username,"view_audit_log",audit_workspace)
            except Exception as exc:
                st.error(f"Security audit access denied: {type(exc).__name__}: {exc}")
                st.info("The security event log is restricted to authenticated administrators. This denial is independent of subscription tier.")
            else:
                with sqlite3.connect("enterprise_full_workspace.db", factory=ClosingSQLiteConnection) as c:
                    audit=pd.read_sql("SELECT * FROM security_events ORDER BY id DESC LIMIT 200",c)
                st.dataframe(audit,use_container_width=True,hide_index=True)
                render_export_bar(module,[("Roles",role),("Security Events",audit)],tier,username)
    else:
        render_experience_shell(module, tier, username)
        render_blank_module_studio(module, tier, username)