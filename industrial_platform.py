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
from shoir_plain_errors import plain_reason
import io, json, math, os, re, sqlite3, hashlib, heapq, time, html
from datetime import datetime, timedelta, timezone
from itertools import product
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from shoir_table_checks import duplicated_rows
from shoir_lineage import activate_dataset
from shoir_records import connect_records, connect_shared
from industrial_experience import (
    render_experience_shell, render_blank_module_studio, create_decision,
    transition_decision, save_decision_spec, load_decision_spec,
    decision_approval_history,
)
from shoir_enterprise_services import record_workspace_artifact
from shoir_upgrade import align_imported_table
from shoir_forecasting import engineering_forecast, infer_forecast_target, FORECAST_TARGETS
from shoir_target_engines import IRR_SEARCH_PCT, analyze_engineering_economics, analyze_spc_individuals, balance_production_line
from shoir_optimization import (
    solve_linear_program, solve_quadratic_program, solve_robust_linear_program,
    solve_stochastic_linear_program, pareto_weight_sweep,
)
from shoir_engine_studio import (
    render_experiment_engine, render_forecasting_studio,
    render_optimization_studio, render_decision_center_studio,
)
from shoir_investor_demo import render_investor_control_center
from shoir_connector_guard import CONNECTION_ERRORS, ConnectorBlocked, guarded_get, query_isolated_tables
from industrial_platform_excellence import capability_extended, emissions_table, gage_rr_extended, numeric_readings, pareto_frontier_v2, read_schedule_orders, reliability_summary
from shoir_tier_capabilities import normalize_tier, tier_allows  # noqa: F401 - other modules import these from here.
from shoir_workspace_rbac import list_workspace_members, save_workspace_members, WORKSPACE_ROLES
from shoir_table_editor import keeping_editor

PLATFORM_CATALOG = [
    {"tier":"Starter","category":"AI & Automation","name":"Excel Data Cleaning & Import",
     "when":"Turn raw Excel/CSV exports into structured, traceable and presentation-ready engineering workbooks.",
     "example":"Upload a messy multi-sheet workbook and receive CLEAN working sheets, a START HERE map, quality checks, data dictionary, cleaning audit and hidden RAW archives."},
    {"tier":"Research Pack","category":"Research AI","name":"Research AI",
     "when":"Use a research-focused assistant for protocols, hypotheses, statistical planning, reproducibility and peer-review preparation.",
     "example":"Load a study and dataset, then ask Research AI to structure the analysis plan and identify evidence gaps without inventing results or citations."},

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
        "Industrial Data Platform","ShadowShift — Micro-Loss & Recovery Intelligence","Advanced Planning & Scheduling","Quality Engineering & Reliability",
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
        "Industrial Data Platform","ShadowShift — Micro-Loss & Recovery Intelligence","Advanced Planning & Scheduling","Quality Engineering & Reliability",
        "Capital Investment & Engineering Economics","Workforce Engineering","Industrial Sustainability & LCA",
        "Benchmarking & Engineering Standards","Industrial Data Model & Digital Thread",
    ],
}

SECURITY_LOG_SQL="CREATE TABLE IF NOT EXISTS security_events(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, event_type TEXT, details TEXT, created_at TEXT)"

def init_platform_db(db_path: str="enterprise_full_workspace.db") -> bool:
    with connect_records(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        ddl = [
            ("industrial_entities","CREATE TABLE IF NOT EXISTS industrial_entities(entity_id TEXT PRIMARY KEY, entity_type TEXT, name TEXT, attributes_json TEXT, updated_at TEXT)"),
            ("industrial_relationships","CREATE TABLE IF NOT EXISTS industrial_relationships(source_entity_id TEXT,target_entity_id TEXT,relationship TEXT,attributes_json TEXT,updated_at TEXT,PRIMARY KEY(source_entity_id,target_entity_id,relationship))"),
            ("mes_quality_releases","CREATE TABLE IF NOT EXISTS mes_quality_releases(id INTEGER PRIMARY KEY AUTOINCREMENT,work_order TEXT,lot TEXT,status TEXT,defect_qty REAL,notes TEXT,operator TEXT,created_at TEXT)"),
            ("mes_genealogy","CREATE TABLE IF NOT EXISTS mes_genealogy(id INTEGER PRIMARY KEY AUTOINCREMENT,work_order TEXT,lot TEXT,parent_lot TEXT,material TEXT,quantity REAL,created_at TEXT)"),
            ("platform_datasets","CREATE TABLE IF NOT EXISTS platform_datasets(dataset_id TEXT PRIMARY KEY, name TEXT, source_name TEXT, row_count INTEGER, column_count INTEGER, sha256 TEXT, created_at TEXT, schema_json TEXT)"),
            ("platform_models","CREATE TABLE IF NOT EXISTS platform_models(model_id TEXT PRIMARY KEY, name TEXT, version TEXT, model_type TEXT, parameters_json TEXT, data_hash TEXT, assumptions_json TEXT, created_by TEXT, created_at TEXT, status TEXT, solver_version TEXT, result_hash TEXT)"),
            ("platform_experiments","CREATE TABLE IF NOT EXISTS platform_experiments(experiment_id TEXT PRIMARY KEY, name TEXT, module TEXT, scenarios_json TEXT, results_json TEXT, created_by TEXT, created_at TEXT)"),
            ("platform_benchmarks","CREATE TABLE IF NOT EXISTS platform_benchmarks(id INTEGER PRIMARY KEY AUTOINCREMENT, metric TEXT, value REAL, unit TEXT, source TEXT, source_date TEXT, created_at TEXT)"),
            ("platform_decisions","CREATE TABLE IF NOT EXISTS platform_decisions(decision_id TEXT PRIMARY KEY, title TEXT, module TEXT, metrics_json TEXT, assumptions_json TEXT, uncertainty_json TEXT, created_by TEXT, created_at TEXT, status TEXT)"),
            ("mes_work_orders","CREATE TABLE IF NOT EXISTS mes_work_orders(work_order TEXT PRIMARY KEY, product TEXT, quantity REAL, due_date TEXT, status TEXT, machine TEXT, operator TEXT, updated_at TEXT)"),
            ("mes_events","CREATE TABLE IF NOT EXISTS mes_events(id INTEGER PRIMARY KEY AUTOINCREMENT, work_order TEXT, event_type TEXT, event_time TEXT, quantity REAL, reason TEXT, operator TEXT)"),
            ("quality_runs","CREATE TABLE IF NOT EXISTS quality_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, study_name TEXT, metric TEXT, result_json TEXT, created_by TEXT, created_at TEXT)"),
            ("connector_profiles","CREATE TABLE IF NOT EXISTS connector_profiles(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, system_type TEXT, endpoint TEXT, status TEXT, last_test TEXT, notes TEXT, created_by TEXT)"),
            ("telemetry_events","CREATE TABLE IF NOT EXISTS telemetry_events(id INTEGER PRIMARY KEY AUTOINCREMENT, asset_id TEXT, ts TEXT, metric TEXT, value REAL, source TEXT)"),
            ("platform_scenarios","CREATE TABLE IF NOT EXISTS platform_scenarios(scenario_id TEXT PRIMARY KEY, name TEXT UNIQUE, parent_name TEXT, parameters_json TEXT, kpis_json TEXT, created_by TEXT, created_at TEXT)"),
            ("fx_rates","CREATE TABLE IF NOT EXISTS fx_rates(currency TEXT PRIMARY KEY, rate_to_base REAL, updated_at TEXT)"),
            ("trade_rules","CREATE TABLE IF NOT EXISTS trade_rules(id INTEGER PRIMARY KEY AUTOINCREMENT, region_from TEXT, region_to TEXT, product_class TEXT, rule TEXT, active INTEGER, updated_at TEXT)"),
        ]
        for _,sql in ddl: conn.execute(sql)
        for column, definition in [
            ("solver_version", "TEXT"),
            ("result_hash", "TEXT"),
            ("dataset_id", "TEXT"),
            ("run_id", "TEXT"),
        ]:
            try:
                conn.execute(f"ALTER TABLE platform_models ADD COLUMN {column} {definition}")
            except sqlite3.OperationalError:
                pass
        conn.commit()
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok": raise RuntimeError("SQLite quick_check failed")
    return True

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def log_security_event(username: str, event_type: str, details: str="", db_path: str="enterprise_full_workspace.db"):
    """Add to the application's security log, which administrators read. It is not a customer record."""
    try:
        with connect_shared(db_path) as c:
            c.execute(SECURITY_LOG_SQL)
            c.execute("INSERT INTO security_events(username,event_type,details,created_at) VALUES(?,?,?,?)",(username,event_type,details,_now()))
            c.commit()
    except Exception:
        pass

def register_dataset(name: str, source_name: str, df: pd.DataFrame, db_path: str="enterprise_full_workspace.db") -> str:
    raw=df.to_csv(index=False).encode()
    dataset_id="DS-"+hashlib.sha256((name+source_name+str(len(raw))).encode()).hexdigest()[:12].upper()
    schema={str(c):str(df[c].dtype) for c in df.columns}
    with connect_records(db_path) as c:
        c.execute("INSERT OR REPLACE INTO platform_datasets VALUES(?,?,?,?,?,?,?,?)",(dataset_id,name,source_name,len(df),len(df.columns),hashlib.sha256(raw).hexdigest(),_now(),json.dumps(schema)))
        c.commit()
    return dataset_id

def data_quality_report(df: pd.DataFrame) -> dict:
    if df is None: return {"score":0.0,"rows":0,"columns":0,"missing_pct":100.0,"duplicate_pct":100.0,"issues":["No data"]}
    rows=max(1,len(df)); missing=float(df.isna().mean().mean()*100) if df.shape[1] else 100.0
    duplicate=float(duplicated_rows(df).mean()*100) if len(df) else 0.0
    issues=[]
    if missing>10: issues.append(f"Missing values: {missing:.1f}%")
    if duplicate>5: issues.append(f"Duplicate rows: {duplicate:.1f}%")
    from shoir_series_identity import fenced_outliers, not_checked_text
    outside,unknown=fenced_outliers(df)
    issues+=[f"Potential outliers: {col}" for col,count in outside.items() if count>0.1*df[[c for c in df.columns if str(c)==col][0]].count()]
    if unknown: issues.append(not_checked_text(unknown))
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
    with connect_records(db_path) as c:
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
    with connect_records(db_path) as c:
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
    with connect_records(db_path) as c:
        return pd.read_sql("SELECT source_entity_id AS FromEntity,target_entity_id AS ToEntity,relationship AS Relationship,updated_at AS Updated FROM industrial_relationships ORDER BY updated_at DESC",c)


def mes_transition_work_order(work_order: str, status: str, operator: str="", db_path: str="enterprise_full_workspace.db") -> bool:
    allowed={"Planned","Released","Dispatched","Running","Paused","Completed","On Hold","Cancelled"}
    if status not in allowed: raise ValueError(f"Unsupported MES status: {status}")
    with connect_records(db_path) as c:
        if not c.execute("SELECT 1 FROM mes_work_orders WHERE work_order=?",(work_order,)).fetchone(): raise ValueError(f"Work order {work_order} was not found.")
        c.execute("UPDATE mes_work_orders SET status=?,operator=?,updated_at=? WHERE work_order=?",(status,operator,_now(),work_order))
        c.execute("INSERT INTO mes_events(work_order,event_type,event_time,quantity,reason,operator) VALUES(?,?,?,?,?,?)",(work_order,status.upper().replace(" ","_"),_now(),0,"Lifecycle transition",operator))
        c.commit()
    return True


def mes_record_event(work_order: str, event_type: str, quantity: float=0.0, reason: str="", operator: str="", db_path: str="enterprise_full_workspace.db") -> int:
    allowed={"START","PAUSE","RESUME","GOOD","SCRAP","COMPLETE","DOWNTIME","HOLD","RELEASE","DISPATCH"}
    event=str(event_type).upper().strip()
    if event not in allowed: raise ValueError(f"Unsupported MES event: {event}")
    with connect_records(db_path) as c:
        if not c.execute("SELECT 1 FROM mes_work_orders WHERE work_order=?",(work_order,)).fetchone(): raise ValueError(f"Work order {work_order} was not found.")
        cur=c.execute("INSERT INTO mes_events(work_order,event_type,event_time,quantity,reason,operator) VALUES(?,?,?,?,?,?)",(work_order,event,_now(),max(0.0,float(quantity or 0)),str(reason or ""),str(operator or "")))
        c.commit()
        return int(cur.lastrowid)


def mes_execution_summary(db_path: str="enterprise_full_workspace.db") -> pd.DataFrame:
    with connect_records(db_path) as c:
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
    """One order at a time on each machine: highest priority first, then earliest due date.

    ProcessingMin is the time for the whole order. An optional MinutesPerUnit value is
    multiplied by the quantity instead. Shifts, labor and material are not considered.
    """
    req={"Order","Product","Qty","DueDate","ProcessingMin"}
    missing=req-set(orders.columns)
    if missing: raise ValueError(f"Missing scheduling columns: {sorted(missing)}")
    if machine_capacity: raise ValueError("This schedule has no machine capacity limits. Use the constrained schedule in the Industrial Engineering Workbench.")
    d=read_schedule_orders(orders)
    d["Machine"]=(d["Machine"] if "Machine" in d.columns else pd.Series("M-01",index=d.index)).fillna("M-01").astype(str)
    avail={m:(start_time or datetime.now()) for m in d["Machine"].unique()}
    rows=[]
    for r in d.itertuples(index=False):
        m=str(r.Machine); ready=avail[m]; duration=max(0.1,float(r.ProcessingMin)+float(r.SetupMin))
        finish=ready+timedelta(minutes=duration)
        # Without a due date lateness is unknown, not zero.
        due=r.DueDate.to_pydatetime() if pd.notna(r.DueDate) else None
        rows.append({"Order":r.Order,"Product":r.Product,"Qty":r.Qty,"Machine":m,"Start":ready,"Finish":finish,"DueDate":due,"ProcessingMin":float(r.ProcessingMin),"SetupMin":float(r.SetupMin),"LateMin":max(0.0,(finish-due).total_seconds()/60) if due else np.nan})
        avail[m]=finish
    return pd.DataFrame(rows)

def mrp_explode(demand: pd.DataFrame, bom: pd.DataFrame, lead_times: Optional[pd.DataFrame]=None) -> pd.DataFrame:
    """Gross requirements through every level of the bill of materials. Level 1 is the parts of the demanded product.

    A product with no bill of materials gives no rows and is named in ``result.attrs["warnings"]``.
    """
    if not {"Product","DemandQty"}<=set(demand.columns) or not {"Parent","Component","QtyPer"}<=set(bom.columns): raise ValueError("Demand needs Product/DemandQty and BOM needs Parent/Component/QtyPer")
    dt=demand.dropna(how="all").copy(); b=bom.dropna(how="all").copy()
    for table,col in ((dt,"DemandQty"),(b,"QtyPer")):
        table[col]=pd.to_numeric(table[col],errors="coerce")
        if not (np.isfinite(table[col])&(table[col]>=0)).all(): raise ValueError(f"Every row needs a {col} of zero or more.")
    children: dict[str,list[tuple[str,float]]]={}
    for q in b.itertuples(index=False):
        children.setdefault(str(q.Parent),[]).append((str(q.Component),float(q.QtyPer)))
    out=[]; no_bom=[]
    def explode(parent: str, quantity: float, level: int, path: tuple[str,...]) -> None:
        for component,per in children.get(parent,[]):
            if component in path or component==parent: raise ValueError(f"The bill of materials loops: {' > '.join((*path,component))}.")
            if level>25: raise ValueError("The bill of materials has more than 25 levels.")
            out.append({"Level":level,"Parent":parent,"Component":component,"Gross Requirement":quantity*per})
            explode(component,quantity*per,level+1,(*path,component))
    for r in dt.itertuples(index=False):
        product=str(r.Product)
        if product not in children: no_bom.append(product)
        explode(product,float(r.DemandQty),1,(product,))
    res=pd.DataFrame(out,columns=["Level","Parent","Component","Gross Requirement"])
    # Components needed through several parents are listed once per parent and level, so nothing is added up silently.
    if no_bom: res.attrs["warnings"]=[f"No bill of materials was found for: {', '.join(dict.fromkeys(no_bom))}. Nothing is listed for them."]
    if lead_times is not None and not res.empty and {"Component","LeadTimeDays"}<=set(lead_times.columns):
        res=res.merge(lead_times,on="Component",how="left")
    return res

def calculate_oee(availability: float, performance: float, quality: float) -> dict:
    """OEE from three percentages. Performance above 100% is kept: it means the ideal cycle time is too slow."""
    a,p,q=float(availability),float(performance),float(quality)
    if not (0<=a<=100 and 0<=q<=100 and p>=0 and math.isfinite(p)): raise ValueError("Availability and quality must be from 0 to 100%, and performance zero or more.")
    return {"Availability %":a,"Performance %":p,"Quality %":q,"OEE %":a*p*q/10000}

def oee_from_events(events: pd.DataFrame) -> dict:
    """OEE over several production runs, each with its own ideal cycle time."""
    req={"PlannedMin","DowntimeMin","IdealCycleSec","TotalCount","GoodCount"}
    if not req<=set(events.columns): raise ValueError(f"OEE events require {sorted(req)}")
    ev=events.dropna(how="all")
    if ev.empty: raise ValueError("Enter at least one production run.")
    d=ev[sorted(req)].apply(pd.to_numeric,errors="coerce")
    checks=[
        (~np.isfinite(d).all(axis=1),"has an empty or non-numeric cell"),
        ((d["PlannedMin"]<=0)|(d["IdealCycleSec"]<=0)|(d["DowntimeMin"]<0)|(d["TotalCount"]<0)|(d["GoodCount"]<0),"needs planned time and ideal cycle above zero, and no negative values"),
        (d["DowntimeMin"]>d["PlannedMin"],"has more downtime than planned time"),
        (d["GoodCount"]>d["TotalCount"],"has more good units than total units"),
        ((d["DowntimeMin"]==d["PlannedMin"])&(d["TotalCount"]>0),"has output but no run time"),
    ]
    for bad,reason in checks:
        if bad.any(): raise ValueError(f"Row {int(np.flatnonzero(bad)[0])+1} {reason}.")
    planned=float(d["PlannedMin"].sum()); run=planned-float(d["DowntimeMin"].sum()); total=float(d["TotalCount"].sum())
    if run<=0 or total<=0: raise ValueError("OEE needs some run time and at least one unit produced.")
    # Each row keeps its own ideal cycle time; a sum of cycle times times a sum of counts would mix products.
    ideal_total=float((d["TotalCount"]*d["IdealCycleSec"]).sum())/60; ideal_good=float((d["GoodCount"]*d["IdealCycleSec"]).sum())/60
    out=calculate_oee(run/planned*100,ideal_total/run*100,ideal_good/ideal_total*100)
    out["Good units %"]=float(d["GoodCount"].sum())/total*100
    out["Note"]="Quality is weighted by ideal cycle time, so OEE equals ideal minutes of good output divided by planned minutes."
    if out["Performance %"]>100: out["Warning"]="Performance is above 100%. The ideal cycle time is set slower than the line really runs, or a count or downtime is wrong, so OEE is overstated."
    return out

def spc_limits(values: Sequence[float], sigma: float=3.0) -> dict:
    """Individuals (I-MR) limits from the average moving range. Readings must be in time order."""
    x=numeric_readings(values); r=analyze_spc_individuals(x); mean,within=r["mean"],r["estimated_within_sigma"]
    ucl,lcl=mean+sigma*within,mean-sigma*within
    return {"mean":mean,"ucl":ucl,"lcl":lcl,"sigma":within,"overall_std":float(np.std(x,ddof=1)),"mr_bar":r["moving_range_average"],"mr_ucl":r["moving_range_ucl"],"out_of_control":sum(v>ucl or v<lcl for v in x)}

def capability(values: Sequence[float], lsl: float, usl: float) -> dict:
    """Cp/Cpk from within variation (average moving range) and Pp/Ppk from the overall standard deviation."""
    r=capability_extended(values,lsl,usl)
    return {"mean":r["Mean"],"std":r["Std"],"within_std":r["Within Std"],"Cp":r["Cp"],"Cpk":r["Cpk"],"Pp":r["Pp"],"Ppk":r["Ppk"]}

def pareto_counts(values: Sequence[Any]) -> pd.DataFrame:
    s=pd.Series(values).astype(str); out=s.value_counts().rename_axis("Category").reset_index(name="Count"); out["Cumulative %"]=out["Count"].cumsum()/max(1,out["Count"].sum())*100; return out

def gage_rr(measurements: pd.DataFrame, part_col="Part", operator_col="Operator", value_col="Measurement") -> dict:
    """Crossed Gage R&R. See ``gage_rr_extended`` for what each percentage means."""
    return gage_rr_extended(measurements, part_col, operator_col, value_col)

def slotting_velocity_match(skus: pd.DataFrame, sku_col="SKU", velocity_col="Velocity (picks/wk)", zone_col="Zone") -> dict:
    """Share of weekly picks whose SKU already sits in the zone its velocity earns.

    SKUs are ranked by picks per week and dealt into the zones in name order,
    with each zone keeping the number of SKUs it holds today. SKUs with equal
    velocity are interchangeable, so one that can stay where it is does.
    """
    frame = skus.reset_index(drop=True)
    if frame.empty:
        raise ValueError("Enter at least one SKU.")
    velocity = pd.to_numeric(frame[velocity_col], errors="coerce")
    if not (np.isfinite(velocity) & velocity.ge(0)).all():
        raise ValueError("Every SKU needs a pick velocity of zero or more.")
    if velocity.sum() <= 0:
        raise ValueError("At least one SKU must have weekly picks.")
    zones = frame[zone_col].fillna("").astype(str).str.strip()
    if zones.eq("").any():
        raise ValueError("Every SKU needs a storage zone.")

    places = sorted(zones)
    ranked = pd.Series(index=frame.index, dtype=object)
    start = 0
    for _, group in sorted(velocity.groupby(velocity), reverse=True):
        available = places[start:start + len(group)]
        start += len(group)
        movers = []
        for row in group.index:
            if zones[row] in available:
                available.remove(zones[row])
                ranked[row] = zones[row]
            else:
                movers.append(row)
        for row, zone in zip(movers, available):
            ranked[row] = zone
    matched = ranked.eq(zones)
    table = pd.DataFrame({
        sku_col: frame[sku_col], velocity_col: velocity, zone_col: zones,
        "Velocity-ranked zone": ranked, "In ranked zone": matched,
    }).sort_values(velocity_col, ascending=False, kind="stable").reset_index(drop=True)
    return {
        "match_pct": float(100 * velocity[matched].sum() / velocity.sum()),
        "table": table,
        "method": (
            "SKUs are ranked by picks per week and assigned to zones in name order (Zone A first, as the zone nearest "
            "dispatch), keeping the number of SKUs each zone holds today. Travel distance, weight, size and pallet "
            "capacity are not considered."
        ),
    }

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
    """Risk priority number for each failure mode. Every score is a whole number from 1 to 10."""
    d=df.dropna(how="all").copy()
    if d.empty: raise ValueError("Enter at least one failure mode.")
    for c in [severity,occurrence,detection]:
        d[c]=pd.to_numeric(d[c],errors="coerce")
        if not d[c].isin(range(1,11)).all(): raise ValueError(f"Every {c} score must be a whole number from 1 to 10.")
    d["RPN"]=d[severity]*d[occurrence]*d[detection]
    return d.sort_values("RPN",ascending=False)

def _failed_flags(values: Iterable[Any]) -> list[bool]:
    """Turn a Failed column into "still running" flags. Empty means still running; unclear text is refused."""
    running=[]
    for value in values:
        word="" if pd.isna(value) else str(value).strip().casefold()
        if word in {"true","yes","y","1","1.0","failed"}: running.append(False)
        elif word in {"","false","no","n","0","0.0","running"}: running.append(True)
        else: raise ValueError(f"Failed must be yes or no, not '{value}'.")
    return running

def weibull_analysis(failures: Sequence[float], running: Optional[Sequence[bool]]=None) -> dict:
    """Weibull fit to times in service. ``running`` marks units that had not failed at their time."""
    r=reliability_summary(failures,running)
    return {"Shape (Beta)":r["Beta"],"Scale (Eta)":r["Eta"],"B10 Life":r["B10"],"Mean Life":r["MTTF"],"Failures":r["Failures"],"Still Running":r["Still running"],"Note":r["warning"]}

def full_factorial_2level(factors: Sequence[str]) -> pd.DataFrame:
    rows=[]
    for vals in product([-1,1], repeat=len(factors)):
        rows.append(dict(zip(factors,vals)))
    return pd.DataFrame(rows)

def queue_simulation(arrival_rate: float, service_rate: float, servers: int=1, duration_min: float=1440, replications: int=10, seed: int=42) -> pd.DataFrame:
    """First-come, first-served queue with random (exponential) arrivals and service, starting empty."""
    if min(arrival_rate,service_rate,servers,duration_min,replications)<=0: raise ValueError("Rates, servers, duration and replications must be positive.")
    if arrival_rate>=servers*service_rate: raise ValueError(f"The queue never settles: {arrival_rate:g} arrivals per hour is at or above the capacity of {servers*service_rate:g} per hour, so waiting time keeps growing. Add servers or speed up service.")
    rows=[]; rng=np.random.default_rng(seed)
    for rep in range(replications):
        arrivals=[]; t=rng.exponential(60/arrival_rate)
        while t<=duration_min: arrivals.append(t); t+=rng.exponential(60/arrival_rate)
        servers_heap=[0.0]*servers; heapq.heapify(servers_heap); waits=[]
        for a in arrivals:
            available=heapq.heappop(servers_heap); start=max(a,available); waits.append(start-a)
            finish=start+rng.exponential(60/service_rate); heapq.heappush(servers_heap,finish)
        rows.append({"Replication":rep+1,"Arrivals":len(arrivals),"Mean Wait Min":float(np.mean(waits)) if waits else np.nan,"P95 Wait Min":float(np.percentile(waits,95)) if waits else np.nan,"Utilization":float(min(1.0, len(arrivals)/(max(1,servers)*max(1,duration_min*service_rate/60))))})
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
    """Non-dominated rows. A row with a missing objective cannot be compared and is left out."""
    if not objectives: return df.copy()
    return pareto_frontier_v2(df,objectives,list(minimize or [True]*len(objectives)))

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
    """NPV, IRR and simple payback from one cash flow per year, starting at year 1. IRR is a fraction or None."""
    flows=[-abs(float(initial_investment)),*cash_flows]
    if len(flows)<2: raise ValueError("Enter at least one yearly cash flow.")
    result=analyze_engineering_economics([*flows[:-1],flows[-1]+float(salvage_value)],float(discount_rate)*100,currency="as entered")
    irr=result["irr_pct"]
    changes=result["sign_changes_in_nonzero_cash_flows"]
    note="" if irr is not None else (
        f"IRR is not calculated: the cash flows change sign {changes} times, so more than one rate can fit. Use NPV." if changes>1 else
        (f"IRR is not calculated: it lies outside {IRR_SEARCH_PCT[0]:,.0f}% to {IRR_SEARCH_PCT[1]:,.0f}%."
         if result["irr_status"]=="IRR_OUTSIDE_SUPPORTED_SEARCH_RANGE" else "IRR is not defined for these cash flows."))
    return {"NPV":result["npv"],"IRR":None if irr is None else irr/100,"Payback Period":result["simple_payback_periods"],"Note":note}

def capital_table_metrics(initial_investment: float, table: pd.DataFrame, discount_rate: float, salvage_value: float=0.0) -> dict:
    """Capital metrics from a table with the columns Year and Cash Flow. Rows are placed by year, not by position."""
    rows=table.dropna(how="all")
    if rows.empty: raise ValueError("Enter at least one yearly cash flow.")
    years=pd.to_numeric(rows["Year"],errors="coerce"); amounts=pd.to_numeric(rows["Cash Flow"],errors="coerce")
    if not (np.isfinite(years)&np.isfinite(amounts)).all(): raise ValueError("Every row needs a year and a cash flow. Enter 0 for a year without one.")
    if sorted(years)!=list(range(1,len(years)+1)): raise ValueError("Number the years 1, 2, 3 and so on, each once. Enter 0 for a year without a cash flow.")
    return capital_metrics(initial_investment,amounts.iloc[np.argsort(years.to_numpy(),kind="stable")].tolist(),discount_rate,salvage_value)

def line_balance(elements: pd.DataFrame, takt_min: float, element_col="Element", time_col="TimeMin") -> Tuple[pd.DataFrame,dict]:
    """Group work elements into stations within takt.

    With a ``Predecessors`` column (element names separated by commas) the work order is respected.
    Without one, elements are treated as free to go anywhere and the metrics say so.
    """
    if not takt_min>0: raise ValueError("Takt must be positive.")
    d=elements.dropna(how="all").copy(); d[time_col]=pd.to_numeric(d[time_col],errors="coerce")
    names=d[element_col].fillna("").astype(str).str.strip()
    if d.empty or names.eq("").any() or names.duplicated().any(): raise ValueError("Give each work element its own name.")
    d[element_col]=names
    bad=names[~(np.isfinite(d[time_col])&(d[time_col]>0))]
    if len(bad): raise ValueError(f"Enter a time above zero for: {', '.join(bad)}.")
    too_long=names[d[time_col]>takt_min+1e-9]
    base={"Stations":None,"Balance Efficiency %":None,"Idle Min":None,"Theoretical minimum stations":max(1,math.ceil(float(d[time_col].sum())/takt_min-1e-9))}
    if len(too_long):
        return pd.DataFrame(columns=["Station","Load Min","Utilization %","Elements"]),{**base,"Status":"NOT FEASIBLE","Method":f"Longer than takt: {', '.join(too_long)}. Split the element, add a parallel station or raise takt."}
    if "Predecessors" in d.columns:
        before=[[p.strip() for p in str(v).split(",") if p.strip()] if pd.notna(v) else [] for v in d["Predecessors"]]
        r=balance_production_line([{"task_id":n,"duration":float(t),"predecessors":p} for n,t,p in zip(names,d[time_col],before)],float(takt_min),time_unit="minutes")
        s=r["station_summary"]
        table=pd.DataFrame({"Station":"S"+s["Station"].astype(str),"Load Min":s["Work content (minutes)"],"Utilization %":s["Station utilization (%)"],"Elements":s["Tasks"]})
        return table,{**base,"Stations":r["station_count"],"Balance Efficiency %":r["efficiency_pct"],"Idle Min":float(s["Idle time (minutes)"].sum()),"Status":"FEASIBLE","Method":"Respects the listed predecessors. A rule of thumb, so fewer stations may be possible."}
    d=d.sort_values(time_col,ascending=False,kind="stable")
    stations=[]; loads=[]
    for r in d.itertuples(index=False):
        idx=next((i for i,l in enumerate(loads) if l+float(getattr(r,time_col))<=takt_min+1e-9),None)
        if idx is None: loads.append(0.0); stations.append([]); idx=len(loads)-1
        stations[idx].append({"Element":getattr(r,element_col),"TimeMin":float(getattr(r,time_col))}); loads[idx]+=float(getattr(r,time_col))
    out=[]; 
    for i,(items,load) in enumerate(zip(stations,loads),1):
        out.append({"Station":f"S{i}","Load Min":load,"Utilization %":load/takt_min*100,"Elements":", ".join(x["Element"] for x in items)})
    return pd.DataFrame(out),{"Stations":len(out),"Balance Efficiency %":sum(loads)/(len(loads)*takt_min)*100,"Idle Min":len(loads)*takt_min-sum(loads),"Theoretical minimum stations":base["Theoretical minimum stations"],"Status":"FEASIBLE","Method":"Work order was not entered, so every element is assumed free to go anywhere. Add predecessors for a real line."}

def staffing_capacity(staff: int, minutes_per_shift: float, productive_pct: float, days: int=1) -> dict:
    productive=max(0,min(100,float(productive_pct))); capacity=max(0,int(staff))*minutes_per_shift*(productive/100)*days
    return {"Staff":int(staff),"Available Min":staff*minutes_per_shift*days,"Productive Min":capacity,"Productive %":productive}

def sustainability_accounting(df: pd.DataFrame) -> pd.DataFrame:
    return emissions_table(df)

def lca_summary(df: pd.DataFrame) -> pd.DataFrame:
    d=emissions_table(df); group=[c for c in ["LifeCycleStage","Scope"] if c in d.columns] or ["Scope"]; return d.groupby(group,as_index=False)["tCO2e"].sum()

def benchmark_compare(actual: pd.DataFrame, benchmarks: pd.DataFrame, metric_col="Metric", actual_col="Actual", benchmark_col="Benchmark") -> pd.DataFrame:
    x=actual.merge(benchmarks,on=metric_col,how="left",suffixes=("","_bench")); x["Delta"]=pd.to_numeric(x[actual_col],errors="coerce")-pd.to_numeric(x[benchmark_col],errors="coerce"); x["Gap %"]=x["Delta"]/pd.to_numeric(x[benchmark_col],errors="coerce").replace(0,np.nan)*100; return x

def create_decision_card(title: str, module: str, metrics: dict, assumptions: dict, uncertainty: dict, status="Proposed") -> dict:
    return {"title":title,"module":module,"metrics":metrics,"assumptions":assumptions,"uncertainty":uncertainty,"status":status,"created_at":_now()}

def save_decision_card(card: dict, username: str, db_path="enterprise_full_workspace.db") -> str:
    """Persist one Decision Center card into the shared decision lifecycle ledger."""
    did="DEC-"+hashlib.sha256(json.dumps(card,sort_keys=True,default=str).encode()).hexdigest()[:12].upper()
    with connect_records(db_path) as c:
        c.execute("INSERT OR REPLACE INTO platform_decisions VALUES(?,?,?,?,?,?,?,?,?)",(did,card["title"],card["module"],json.dumps(card["metrics"],default=str),json.dumps(card["assumptions"],default=str),json.dumps(card["uncertainty"],default=str),username,card["created_at"],card["status"]))
        c.commit()

    # Mirror the same decision ID into the experience lifecycle so
    # implementation, actual results, variance and lessons are not stored in
    # a second unrelated decision namespace.
    try:
        from industrial_experience import ensure_experience_db
        ensure_experience_db(db_path)
        lifecycle_status = {"Under Review": "Review"}.get(str(card.get("status")), str(card.get("status", "Draft")))
        with connect_records(db_path) as c:
            c.execute(
                """INSERT OR REPLACE INTO experience_decisions(
                    decision_id,title,module,status,metrics_json,assumptions_json,
                    uncertainty_json,owner,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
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
    with connect_records(db_path) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO platform_models
            (model_id,name,version,model_type,parameters_json,data_hash,assumptions_json,created_by,created_at,status,solver_version,result_hash,dataset_id,run_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                mid, name, str(version or "1.0.0"), model_type,
                json.dumps(parameters, default=str), data_hash,
                json.dumps(assumptions, default=str), username, _now(), status,
                solver_version, result_hash, dataset_id, run_id,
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
    with connect_records(db_path) as c:
        c.execute(
            """INSERT INTO platform_experiments
               (experiment_id, name, module, scenarios_json, results_json, created_by, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                eid, name, module,
                json.dumps(scenarios, default=str),
                json.dumps(results, default=str),
                username, created_at,
            ),
        )
        c.commit()
    return eid

def export_pdf(title: str, tables: Sequence[Tuple[str,pd.DataFrame]], figures: Sequence[Tuple[str,Any]]=()) -> bytes:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    out=io.BytesIO(); doc=SimpleDocTemplate(out,pagesize=landscape(A4)); styles=getSampleStyleSheet()
    story=[Paragraph(html.escape(str(title or ""), quote=False),styles["Title"]),Spacer(1,8)]
    for label,df in tables:
        safe=df.head(30).fillna("").astype(str)
        story.append(Paragraph(html.escape(str(label), quote=False),styles["Heading2"]))
        if len(safe.columns):
            t=Table([list(safe.columns)]+safe.values.tolist(),repeatRows=1); t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#1E3A8A")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),.25,colors.grey),("FONTSIZE",(0,0),(-1,-1),7)])); story += [t,Spacer(1,8)]
    for label,fig in figures:
        safe_label=html.escape(str(label), quote=False)
        try:
            png=fig.to_image(format="png",width=1200,height=650,scale=2)
            story += [Paragraph(safe_label,styles["Heading2"]),Image(io.BytesIO(png),width=10.5*inch,height=5.7*inch)]
        except Exception:
            # Keep the report complete and explain the missing static chart,
            # rather than failing the entire PDF export.
            story += [Paragraph(
                f"{safe_label} (static chart rendering was unavailable; include the underlying table where supplied)",
                styles["Normal"],
            )]
    doc.build(story); return out.getvalue()

def export_pptx(title: str, tables: Sequence[Tuple[str,pd.DataFrame]], figures: Sequence[Tuple[str,Any]]=()) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches
    prs=Presentation(); cover=prs.slides.add_slide(prs.slide_layouts[0]); cover.shapes.title.text=str(title or "Shoir-IE Report"); cover.placeholders[1].text="Shoir-IE Industrial Decision Platform"
    for label,fig in figures:
        safe_label=str(label or "Chart")[:180]
        try:
            png=fig.to_image(format="png",width=1600,height=900,scale=2)
            s=prs.slides.add_slide(prs.slide_layouts[5]); s.shapes.title.text=safe_label
            s.shapes.add_picture(io.BytesIO(png),Inches(.4),Inches(1.1),width=Inches(12.5))
        except Exception:
            # A missing chart image should not silently vanish from a delivered deck.
            s=prs.slides.add_slide(prs.slide_layouts[5]); s.shapes.title.text=safe_label
            box=s.shapes.add_textbox(Inches(.6),Inches(1.6),Inches(12.0),Inches(2.0))
            box.text_frame.text=(
                "The chart image could not be rendered in this export environment. "
                "Retry with chart-rendering support enabled, and include the related data table for a traceable result."
            )
    for label,df in tables:
        d=df.head(15).fillna("").astype(str); s=prs.slides.add_slide(prs.slide_layouts[5]); s.shapes.title.text=str(label)
        rows=max(1,len(d)+1); cols=max(1,len(d.columns)); table=s.shapes.add_table(rows,cols,Inches(.25),Inches(1.1),Inches(12.8),Inches(5.6)).table
        for j,col in enumerate(d.columns): table.cell(0,j).text=str(col)
        for i,row in enumerate(d.itertuples(index=False),1):
            for j,val in enumerate(row): table.cell(i,j).text=str(val)
    b=io.BytesIO(); prs.save(b); return b.getvalue()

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


def render_export_bar(module: str, tables: Sequence[Tuple[str,pd.DataFrame]], figures: Sequence[Tuple[str,Any]]=(), tier: Optional[str]=None, username: str="unknown", place: str=""):
    """Offer the results as files. A second bar on the same page needs its own ``place``, or its buttons clash."""
    import streamlit as st
    figures, tier, username = _normalize_render_export_args(figures, tier, username)
    from shoir_upgrade import build_excel_report
    if not tables: return
    st.markdown("---")
    st.subheader("📤 Results & Executive Exports")
    a,b,c=st.columns(3)
    slug=re.sub(r"[^A-Za-z0-9]+","_",module).strip("_").lower() or "module"
    key=lambda kind: f"export_{kind}_{slug}_{place}" if place else None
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
            if st.download_button("📊 Download Excel",x,f"shoir_ie_{slug}.xlsx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",type="primary",use_container_width=True,key=key("xlsx")):
                log_security_event(username,"report_export",module+"|xlsx")
        else:
            st.error("Excel export could not be generated for this result set.")
    with b:
        if tier_allows(tier,"Enterprise"):
            try:
                y=export_pdf("Shoir-IE | "+module,tables,figures)
                if st.download_button("📄 Download PDF",y,f"shoir_ie_{slug}.pdf","application/pdf",use_container_width=True,key=key("pdf")): log_security_event(username,"report_export",module+"|pdf")
            except Exception:
                st.warning("PDF export could not be generated for this result set.")
        else: st.info("PDF export: Enterprise")
    with c:
        if tier_allows(tier,"Enterprise"):
            try:
                z=export_pptx("Shoir-IE | "+module,tables,figures)
                if st.download_button("📽️ Download PowerPoint",z,f"shoir_ie_{slug}.pptx","application/vnd.openxmlformats-officedocument.presentationml.presentation",use_container_width=True,key=key("pptx")): log_security_event(username,"report_export",module+"|pptx")
            except Exception:
                st.warning("PowerPoint export could not be generated for this result set.")
        else: st.info("PowerPoint: Enterprise")

MODULE_TABLE_KEYS = {
    "Engineering Validation Center":["validation_df"],
    "Industrial Data Model & Digital Thread":["thread_df","thread_rel"],
    "Advanced Planning & Scheduling":["aps_demand","aps_bom","aps_orders"],
    "Manufacturing Execution System":["mes_wo_df","mes_events_df","mes_oee_df"],
    "Quality Engineering & Reliability":["quality_df","msa_df","anova_df","fmea_df","weibull_df"],
    "Industrial Simulation Lab":[],
    "3D Factory Designer":["factory3d_df"],
    "Industrial Connectivity Hub":["conn_df"],
    "Multi-Objective Optimization":["multiobj_df","multiobj_result","pareto","optimization_pareto_df","optimization_result_df"],
    "Robust & Resilient Optimization":["robust_df","robust_result_df"],
    "Engineering Model Registry":["model_registry_df"],
    "Advanced ML Demand Forecasting":["forecast_universal_df"],
    "Experiment Lab":["research_scenario_lab_matrix","experiment_df","experiment_doe_design","experiment_factorial_effects","experiment_factorial_summary","experiment_mc_results","experiment_mc_result_summary","experiment_bootstrap_results","experiment_bootstrap_summary","experiment_replication_summary","experiment_sensitivity_results"],
    "Industrial Data Platform":[],
    "Capital Investment & Engineering Economics":["capex_df"],
    "Workforce Engineering":["work_elements","skills_df"],
    "Industrial Sustainability & LCA":["sustain_df"],
    "Benchmarking & Engineering Standards":["benchmark_actual","benchmark_targets"],
    "Live Industrial Digital Twin":["twin_tel"],
    "Predictive Maintenance Digital Twin":["maint_df","maint_limits_df"],
    "Enterprise Security & Governance":["security_roles"],
}

def _module_slug(module: str) -> str:
    return re.sub(r"[^a-z0-9]+","_",module.lower()).strip("_")

def module_reset(module: str, st) -> None:
    for key in MODULE_TABLE_KEYS.get(module, []):
        st.session_state.pop(key, None)
        st.session_state.pop(key.replace("_df","_editor"), None)
    slug=_module_slug(module)
    for key in list(st.session_state.keys()):
        if str(key).startswith(f"{slug}_"):
            st.session_state.pop(key,None)

def render_module_data_exchange(module: str, st, tier: str, username: str) -> None:
    """Provide one consistent, safe import/activation surface for every module.

    Specialist modules can consume compatible tables through MODULE_TABLE_KEYS;
    modules without an explicit table contract can still publish the imported
    frame to the shared industrial dataset used by workbook/Copilot surfaces.
    """
    slug = _module_slug(module)
    table_keys = list(MODULE_TABLE_KEYS.get(module, []))
    target_exists = any(isinstance(st.session_state.get(key), pd.DataFrame) for key in table_keys)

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
                    st.session_state[f"{slug}_import_df"] = imported_frame
                    st.session_state[f"{slug}_import_source"] = f"{up.name} · {sheet}"
            except Exception as exc:
                st.error(f"Import failed: {exc}")

        imported = st.session_state.get(f"{slug}_import_df")
        if isinstance(imported, pd.DataFrame) and not imported.empty:
            source = st.session_state.get(f"{slug}_import_source", "Imported dataset")
            st.success(f"{source} · {len(imported):,} rows × {len(imported.columns):,} columns staged.")
            st.dataframe(imported.head(12), use_container_width=True, hide_index=True)

            actions = st.columns(2)
            if target_exists:
                with actions[0]:
                    if st.button("🔄 Apply to module tables", use_container_width=True, key=f"{slug}_apply_import"):
                        applied = 0
                        for key in table_keys:
                            target = st.session_state.get(key)
                            if isinstance(target, pd.DataFrame) and len(set(imported.columns) & set(target.columns)):
                                st.session_state[key] = align_imported_table(imported, target)
                                st.session_state.pop(key.replace("_df", "_editor"), None)
                                applied += 1
                        if applied:
                            activate_dataset(st.session_state, imported, source=source)
                            st.success(f"Imported data applied to {applied} compatible module table(s).")
                            st.rerun()
                        else:
                            st.warning("The uploaded columns do not match this module's editable tables.")
            else:
                with actions[0]:
                    st.info("This module does not expose a dedicated table contract; the imported data can still drive shared platform analysis.")

            with actions[1]:
                if st.button("⚡ Activate as shared dataset", type="primary", use_container_width=True, key=f"{slug}_activate_import"):
                    activate_dataset(st.session_state, imported, source=source, source_key=f"module:{slug}")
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
    metrics.setdefault("MAE", metrics["MAE (in-sample)"])  # Read by the Copilot reply in app.py.
    return out.drop(columns=["Series"], errors="ignore"), metrics


def save_scenario(name: str, parent_name: str, parameters: dict, kpis: dict, username: str, db_path="enterprise_full_workspace.db") -> str:
    sid="SCN-"+hashlib.sha256((name+username).encode()).hexdigest()[:12].upper()
    with connect_records(db_path) as c:
        c.execute("INSERT OR REPLACE INTO platform_scenarios VALUES(?,?,?,?,?,?,?)",(sid,name,parent_name,json.dumps(parameters,default=str),json.dumps(kpis,default=str),username,_now())); c.commit()
    return sid

def scenario_table(db_path="enterprise_full_workspace.db") -> pd.DataFrame:
    with connect_records(db_path) as c: return pd.read_sql("SELECT * FROM platform_scenarios ORDER BY created_at DESC",c)

# Reading column -> (alert limit column, action limit column). Hours are due for service at one limit.
MAINTENANCE_LIMITS={"Temperature":("Temperature Alert","Temperature Action"),"Vibration":("Vibration Alert","Vibration Action"),"RuntimeHours":("Service Hours","Service Hours")}
MAINTENANCE_LIMIT_COLUMNS=["AssetClass","Temperature Alert","Temperature Action","Vibration Alert","Vibration Action","Service Hours"]
MAINTENANCE_CONDITIONS=("Action limit reached","Insufficient data","No limits entered","Alert limit reached","Below entered limits")
_MAINTENANCE_ACTIONS=dict(zip(MAINTENANCE_CONDITIONS,("Inspect and plan maintenance now","Get the missing readings","Enter limits for this asset class","Check the cause and monitor closely","Continue planned maintenance")))

def _maintenance_limits(limits: Optional[pd.DataFrame]) -> dict:
    """Check the limits table and return {asset class: {column: limit}}."""
    table={}
    if limits is None: return table
    if "AssetClass" not in limits.columns: raise ValueError("The limits table needs an AssetClass column.")
    for row in limits.dropna(how="all").to_dict("records"):
        name="" if pd.isna(row["AssetClass"]) else str(row["AssetClass"]).strip()
        entered={c:row[c] for c in MAINTENANCE_LIMIT_COLUMNS[1:] if c in row and not pd.isna(row[c])}
        if not entered: continue
        if not name: raise ValueError("Name the asset class for every row of limits.")
        if name.casefold() in table: raise ValueError(f"Asset class {name} has two rows of limits.")
        values={c:pd.to_numeric(v,errors="coerce") for c,v in entered.items()}
        if not all(np.isfinite(v) and v>0 for v in values.values()): raise ValueError(f"Every limit for {name} must be a number above zero.")
        for alert,action in MAINTENANCE_LIMITS.values():
            if alert in values and action in values and values[alert]>values[action]: raise ValueError(f"{alert} for {name} is above its action limit.")
        table[name.casefold()]=values
    return table

def predictive_maintenance_score(df: pd.DataFrame, limits: Optional[pd.DataFrame]=None) -> pd.DataFrame:
    """Compare each asset's readings with the limits entered for its class.

    ``limits`` has one row per AssetClass with the columns in MAINTENANCE_LIMIT_COLUMNS. Risk Score is the
    reading closest to its action limit (or service hours), as a percentage of that limit. It is left empty
    when a reading or a limit is missing. "Highest Readings Rank" only orders the assets in this table.
    """
    req={"Asset","Temperature","Vibration","RuntimeHours"}
    if not req<=set(df.columns): raise ValueError(f"Maintenance scoring requires {sorted(req)}")
    d=df.dropna(how="all").reset_index(drop=True)
    if d.empty: raise ValueError("Enter at least one asset.")
    known=_maintenance_limits(limits); readings=list(MAINTENANCE_LIMITS)
    for col in readings: d[col]=pd.to_numeric(d[col],errors="coerce").replace([np.inf,-np.inf],np.nan)
    for col in ("Vibration","RuntimeHours"): d[col]=d[col].where(d[col]>=0)  # A negative value is a sensor fault.
    if "AssetClass" not in d.columns: d.insert(1,"AssetClass","")
    d["AssetClass"]=d["AssetClass"].fillna("").astype(str).str.strip()
    rows=[]
    for r in d.to_dict("records"):
        own=known.get(r["AssetClass"].casefold(),{})
        acted=[c for c in readings if pd.notna(r[c]) and MAINTENANCE_LIMITS[c][1] in own and r[c]>=own[MAINTENANCE_LIMITS[c][1]]]
        alerted=[c for c in readings if pd.notna(r[c]) and MAINTENANCE_LIMITS[c][0] in own and r[c]>=own[MAINTENANCE_LIMITS[c][0]]]
        absent=[c for c in readings if pd.isna(r[c])]
        unset=[x for c in readings for x in dict.fromkeys(MAINTENANCE_LIMITS[c]) if x not in own]
        # A reading at its action limit is reported even when another reading is missing.
        if acted: condition,reason=MAINTENANCE_CONDITIONS[0],f"{', '.join(acted)} at or above the action limit."
        elif absent: condition,reason=MAINTENANCE_CONDITIONS[1],f"No valid reading for {', '.join(absent)}."
        elif unset: condition,reason=MAINTENANCE_CONDITIONS[2],f"No {', '.join(unset)} limit for asset class '{r['AssetClass'] or 'not given'}'."
        elif alerted: condition,reason=MAINTENANCE_CONDITIONS[3],f"{', '.join(alerted)} at or above the alert limit."
        else: condition,reason=MAINTENANCE_CONDITIONS[4],"Every reading is below its entered limits. This does not prove the asset is sound."
        # A missing reading or limit must not hide an alert that is already known.
        if alerted and (absent or unset) and not acted: reason=f"{', '.join(alerted)} at or above the alert limit. {reason}"
        elif acted and absent: reason+=f" No valid reading for {', '.join(absent)}."
        score=np.nan if absent or unset else max(r[c]/own[MAINTENANCE_LIMITS[c][1]]*100 for c in readings)
        rows.append({"Condition":condition,"Risk Score":score,"Maintenance Action":(_MAINTENANCE_ACTIONS["Alert limit reached"]+". " if alerted and condition in MAINTENANCE_CONDITIONS[1:3] else "")+_MAINTENANCE_ACTIONS[condition],"Reason":reason,"_alert":bool(alerted)})
    out=pd.concat([d,pd.DataFrame(rows)],axis=1)
    # Average rank of the three readings within this table: 1 is the highest. It says nothing about condition.
    out["Highest Readings Rank"]=d[readings].rank(ascending=False,na_option="keep").mean(axis=1,skipna=False).rank(method="min")
    order=out["Condition"].map({c:i for i,c in enumerate(MAINTENANCE_CONDITIONS)})
    return out.assign(_order=order).sort_values(["_order","_alert","Risk Score"],ascending=[True,False,False],kind="stable").drop(columns=["_order","_alert"])

def currency_convert(df: pd.DataFrame, amount_col: str, currency_col: str, base_currency: str, rates: dict) -> pd.DataFrame:
    if amount_col not in df.columns or currency_col not in df.columns: raise ValueError("Currency conversion requires amount and currency columns.")
    d=df.dropna(how="all").copy(); d[amount_col]=pd.to_numeric(d[amount_col],errors="coerce"); d[currency_col]=d[currency_col].fillna("").astype(str).str.strip().str.upper()
    if not np.isfinite(d[amount_col]).all(): raise ValueError("Every row needs an amount.")
    base=str(base_currency).strip().upper(); table={str(k).strip().upper():float(v) for k,v in dict(rates).items()}
    if not all(math.isfinite(v) and v>0 for v in table.values()): raise ValueError("Every rate must be a number above zero.")
    if table.setdefault(base,1.0)!=1: raise ValueError(f"The rate for the base currency {base} must be 1.")
    unknown=sorted(set(d[currency_col])-set(table))
    if unknown: raise ValueError(f"No rate was entered for: {', '.join(c or 'a row without a currency' for c in unknown)}.")
    d["Base Amount"]=d[amount_col]/d[currency_col].map(table)
    d["Base Currency"]=base; return d

def _inputs_mark(inputs: Sequence[Any]) -> str:
    text=[x.to_csv(index=False) if isinstance(x,pd.DataFrame) else repr(x) for x in inputs]
    return hashlib.sha256("\x1f".join(text).encode("utf-8","replace")).hexdigest()

def _run_result(key: str, problem: str, work: Callable[[], Any], *inputs: Any) -> None:
    """Calculate and keep a result with a mark of its inputs. After an error no earlier result is left."""
    import streamlit as st
    try: value=work()
    except Exception as exc:
        st.session_state.pop(key,None); st.error(f"{problem} {exc}")
    else:
        st.session_state[key]=value; st.session_state[key+"_inputs"]=_inputs_mark(inputs)

def _is_current(key: str, *inputs: Any) -> bool:
    """True while the kept result still belongs to the inputs on the screen. An old result is removed."""
    import streamlit as st
    if key not in st.session_state: return False
    if st.session_state.get(key+"_inputs")==_inputs_mark(inputs): return True
    st.session_state.pop(key); st.info("The inputs have changed, so the earlier result was removed. Run it again.")
    return False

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
        if old_key in st.session_state:
            legacy_value = st.session_state.get(old_key)
            # A prior release sometimes used the same key for a button and a result.
            # Preserve a valid DataFrame under the new key; otherwise discard only the
            # incompatible widget scalar/object.
            if isinstance(legacy_value, pd.DataFrame) and new_key not in st.session_state:
                st.session_state[new_key] = legacy_value.copy(deep=True)
            if not isinstance(legacy_value, pd.DataFrame):
                st.session_state.pop(old_key, None)

    if "quality_spc" in st.session_state and not isinstance(st.session_state.get("quality_spc"), dict):
        st.session_state.pop("quality_spc", None)
    if "quality_limits" in st.session_state and not isinstance(st.session_state.get("quality_limits"), dict):
        st.session_state.pop("quality_limits", None)

    # Legacy AGV collections can contain records from older schemas.
    fleet = st.session_state.get("agv_fleet")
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
        st.session_state["agv_fleet"] = normalized

def render_module(module: str, tier: str, username: str):
    import streamlit as st
    import plotly.express as px
    init_platform_db()
    sanitize_module_session_state(st)

    required=next((x["tier"] for x in PLATFORM_CATALOG if x["name"]==module),None)
    if required and not tier_allows(tier,required):
        st.warning(f"🔒 {module} requires {required}. Your current tier is {tier}. Open Subscriptions to review upgrade options.")
        return

    if module=="Excel Data Cleaning & Import":
        # Use the safe/lazy renderer so upload itself never builds the full
        # XLSX + ZIP evidence package and takes down the Streamlit process.
        from shoir_excel_runtime import render_excel_intelligence_safe
        render_excel_intelligence_safe(tier, username)
        return

    if module=="Research AI":
        from shoir_research_ai import render_research_ai
        render_research_ai(tier, username)
        return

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
        df=st.session_state.setdefault("validation_df",pd.DataFrame({"Metric":["Cost","Service Level","Capacity"],"Value":[100000,95,12000],"Unit":["USD","%","units"]}))
        edited=st.data_editor(df,num_rows="dynamic",use_container_width=True,key="validation_editor")
        if st.button("🔎 Validate Model",type="primary",use_container_width=True,key="validation_run"):
            res=validate_table(edited,required=["Metric","Value"]); st.session_state["validation_result"]=res
        if st.session_state.get("validation_result"):
            res=st.session_state.validation_result; st.metric("Data Quality",f'{res["quality"]["score"]:.1f}%'); st.write(res)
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
            df=keeping_editor(st.session_state.setdefault("thread_df",default_entity),num_rows="dynamic",use_container_width=True,hide_index=True,key="thread_editor_v2")
            st.session_state["thread_df"]=df.copy(deep=True)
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
                except Exception as exc: st.error(f"Entity registration failed: {exc}")
            with connect_records("enterprise_full_workspace.db") as con:
                ent=pd.read_sql("SELECT entity_id,entity_type,name,attributes_json,updated_at FROM industrial_entities ORDER BY updated_at DESC LIMIT 500",con)
            st.dataframe(ent,use_container_width=True,hide_index=True)
        with tabs[1]:
            with connect_records("enterprise_full_workspace.db") as con:
                entity_frame=pd.read_sql("SELECT entity_id,entity_type,name FROM industrial_entities ORDER BY entity_type,name",con)
            entity_ids=entity_frame["entity_id"].astype(str).tolist() if not entity_frame.empty else ["Facility:FAC-001","Machine:MCH-001"]
            default_rel=pd.DataFrame({"From":[entity_ids[0]],"Relationship":["contains"],"To":[entity_ids[1] if len(entity_ids)>1 else entity_ids[0]],"Evidence":["User-entered relationship"]})
            rel=keeping_editor(st.session_state.setdefault("thread_rel",default_rel),num_rows="dynamic",use_container_width=True,hide_index=True,key="thread_rel_editor_v2")
            st.session_state["thread_rel"]=rel.copy(deep=True)
            persisted_rel=load_entity_relationships()
            a,b,c2=st.columns(3); a.metric("Registered entities",f"{len(entity_ids):,}"); b.metric("Persisted links",f"{len(persisted_rel):,}"); c2.metric("Relation types",f"{persisted_rel['Relationship'].nunique() if not persisted_rel.empty else 0:,}")
            if st.button("💾 Save explicit relationships",type="primary",use_container_width=True,key="thread_rel_save_v2"):
                try:
                    n=upsert_relationships(rel)
                    st.success(f"{n:,} relationship(s) persisted.")
                    st.rerun()
                except Exception as exc: st.error(f"Relationship save blocked: {plain_reason(exc)}")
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
            with connect_records("enterprise_full_workspace.db") as con:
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
            demand=st.data_editor(st.session_state.setdefault("aps_demand",pd.DataFrame({"Product":["P-100","P-200"],"DemandQty":[1000,600]})),num_rows="dynamic",use_container_width=True,key="aps_demand_editor")
            bom=st.data_editor(st.session_state.setdefault("aps_bom",pd.DataFrame({"Parent":["P-100","P-200"],"Component":["C-1","C-2"],"QtyPer":[2,3]})),num_rows="dynamic",use_container_width=True,key="aps_bom_editor")
            if st.button("🧮 Explode MRP",use_container_width=True,key="aps_mrp"): _run_result("aps_mrp_result","Requirements were not calculated.",lambda: mrp_explode(demand,bom),demand,bom)
            if _is_current("aps_mrp_result",demand,bom):
                for note in st.session_state["aps_mrp_result"].attrs.get("warnings",[]): st.warning(note)
                st.dataframe(st.session_state["aps_mrp_result"],use_container_width=True)
        with tabs[1]:
            orders=st.data_editor(st.session_state.setdefault("aps_orders",pd.DataFrame({"Order":["WO-001","WO-002","WO-003"],"Product":["P-100","P-200","P-100"],"Qty":[100,200,150],"DueDate":[datetime.now()+timedelta(hours=8),datetime.now()+timedelta(hours=10),datetime.now()+timedelta(hours=12)],"ProcessingMin":[30,40,25],"SetupMin":[5,10,5],"Machine":["M-01","M-01","M-02"],"Priority":[2,1,3]})),num_rows="dynamic",use_container_width=True,key="aps_orders_editor")
            st.caption("ProcessingMin is the time for the whole order, not for one unit. To use a time per unit, add a MinutesPerUnit column when you import your orders.")
            if st.button("📅 Build Finite Schedule",type="primary",use_container_width=True,key="aps_schedule"):
                _run_result("aps_schedule_result","The schedule was not built.",lambda: finite_schedule(orders),orders)
            if _is_current("aps_schedule_result",orders):
                _undated=st.session_state["aps_schedule_result"]["DueDate"].isna().sum()
                if _undated: st.warning(f"{_undated} order(s) have no due date, so their lateness is not known.")
                sch=st.session_state["aps_schedule_result"]; st.dataframe(sch,use_container_width=True); fig=px.timeline(sch,x_start="Start",x_end="Finish",y="Machine",color="Product",hover_data=["Order","LateMin"]); st.plotly_chart(fig,use_container_width=True)
        with tabs[2]:
            st.info("Dispatch uses the validated finite schedule as the release list. Export it as Excel/PDF/PPT from the panel below.")
            st.dataframe(st.session_state.get("aps_schedule_result",pd.DataFrame()),use_container_width=True)
        tables=[("Demand",demand),("BOM",bom),("Finite Schedule",st.session_state.get("aps_schedule_result",pd.DataFrame()))]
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
                with connect_records("enterprise_full_workspace.db") as con:
                    event_counts=pd.read_sql("SELECT event_type AS Event, COUNT(*) AS Count FROM mes_events GROUP BY event_type ORDER BY Count DESC",con)
                if not event_counts.empty:
                    st.plotly_chart(px.bar(event_counts,x="Event",y="Count",title="Shop-floor event mix"),use_container_width=True)
            except Exception:
                pass
        with tabs[1]:
            wo_default=pd.DataFrame({"Work Order":["WO-001","WO-002"],"Product":["P-100","P-200"],"Quantity":[1000,600],"Due Date":[str(datetime.now()+timedelta(days=1)),str(datetime.now()+timedelta(days=2))],"Status":["Released","Released"],"Machine":["M-01","M-02"],"Operator":["",""]})
            wo=keeping_editor(st.session_state.setdefault("mes_wo_df",wo_default),num_rows="dynamic",use_container_width=True,hide_index=True,key="mes_wo_editor_v2")
            st.session_state["mes_wo_df"]=wo.copy(deep=True)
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
                        with connect_records("enterprise_full_workspace.db") as con:
                            con.execute("INSERT INTO mes_work_orders(work_order,product,quantity,due_date,status,machine,operator,updated_at) VALUES(?,?,?,?,?,?,?,?)",(new_wo.strip(),new_product,float(new_qty),str(new_due),"Released",new_machine,"",_now()))
                            con.commit()
                        st.success(f"Created {new_wo} and released it."); st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("That work-order ID already exists.")
                    except Exception as exc:
                        st.error(f"Work-order creation failed: {exc}")
            with right:
                # Only created orders have a state. The table above is a plan.
                ids=sorted(set(summary["Work Order"].astype(str))) if not summary.empty else []
                selected_wo=st.selectbox("Selected work order",ids,key="mes_selected_wo") if ids else ""
                if not ids: st.info("Create a work order first. Then you can change its state here.")
                operator=st.text_input("Operator / supervisor",key="mes_operator")
                lifecycle=st.selectbox("Lifecycle action",["Released","Dispatched","Running","Paused","Completed","On Hold","Cancelled"],key="mes_lifecycle")
                if st.button("⚙️ Apply lifecycle action",type="primary",use_container_width=True,key="mes_transition",disabled=not ids):
                    try:
                        mes_transition_work_order(selected_wo,lifecycle,operator); st.success(f"{selected_wo} moved to {lifecycle}."); st.rerun()
                    except Exception as exc:
                        st.error(f"Lifecycle transition failed: {exc}")
            with connect_records("enterprise_full_workspace.db") as con:
                saved=pd.read_sql("SELECT * FROM mes_work_orders ORDER BY updated_at DESC",con)
            st.dataframe(saved,use_container_width=True,hide_index=True)
        with tabs[2]:
            ids=sorted(set(summary["Work Order"].astype(str))) if not summary.empty else []
            selected_event_wo=st.selectbox("Work order",ids,key="mes_event_wo") if ids else ""
            if not ids: st.info("Create a work order in the previous tab first. Events are recorded against an order.")
            e1,e2,e3=st.columns(3)
            with e1:
                event_type=st.selectbox("Event",["START","PAUSE","RESUME","GOOD","SCRAP","COMPLETE","DOWNTIME","HOLD","RELEASE","DISPATCH"],key="mes_event_type")
                event_qty=st.number_input("Quantity",0.0,1000000.0,0.0,key="mes_event_qty")
            with e2:
                event_reason=st.text_input("Reason / note",key="mes_event_reason")
                event_operator=st.text_input("Operator",key="mes_event_operator")
            with e3:
                st.write(" ")
                if st.button("📝 Record shop-floor event",type="primary",use_container_width=True,key="mes_record_event_v2",disabled=not ids):
                    try:
                        mes_record_event(selected_event_wo,event_type,event_qty,event_reason,event_operator)
                        status_map={"COMPLETE":"Completed","START":"Running","PAUSE":"Paused","RESUME":"Running","HOLD":"On Hold","RELEASE":"Released","DISPATCH":"Dispatched"}
                        if event_type in status_map: mes_transition_work_order(selected_event_wo,status_map[event_type],event_operator)
                        st.success("Event recorded and work-order state synchronized."); st.rerun()
                    except Exception as exc:
                        st.error(f"Event capture failed: {exc}")
            with connect_records("enterprise_full_workspace.db") as con:
                events=pd.read_sql("SELECT id,work_order,event_type,event_time,quantity,reason,operator FROM mes_events ORDER BY id DESC LIMIT 500",con)
            st.dataframe(events,use_container_width=True,hide_index=True)
        with tabs[3]:
            oe_default=pd.DataFrame({"PlannedMin":[480],"DowntimeMin":[45],"IdealCycleSec":[30],"TotalCount":[800],"GoodCount":[760]})
            oe=keeping_editor(st.session_state.setdefault("mes_oee_df",oe_default),num_rows="dynamic",use_container_width=True,hide_index=True,key="mes_oee_editor_v2")
            st.session_state["mes_oee_df"]=oe.copy(deep=True)
            if st.button("📊 Calculate OEE",type="primary",use_container_width=True,key="mes_oee_run_v2"):
                try: st.session_state["mes_oee_result"]=oee_from_events(oe)
                except Exception as exc: st.session_state.pop("mes_oee_result",None); st.error(f"OEE was not calculated. {exc}")
            res=st.session_state.get("mes_oee_result")
            if isinstance(res,dict):
                a,b,c2,d2=st.columns(4)
                a.metric("Availability",f"{float(res.get('Availability %',0)):.1f}%"); b.metric("Performance",f"{float(res.get('Performance %',0)):.1f}%"); c2.metric("Quality",f"{float(res.get('Quality %',0)):.1f}%"); d2.metric("OEE",f"{float(res.get('OEE %',0)):.1f}%")
                if res.get("Warning"): st.warning(res["Warning"])
                if res.get("Note"): st.caption(res["Note"])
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
                with connect_records("enterprise_full_workspace.db") as con:
                    con.execute("INSERT INTO mes_quality_releases(work_order,lot,status,defect_qty,notes,operator,created_at) VALUES(?,?,?,?,?,?,?)",(qwo,lot,qstatus,float(defect_qty),qnotes,qoperator,_now())); con.commit()
                st.success("Quality release recorded."); st.rerun()
            with connect_records("enterprise_full_workspace.db") as con:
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
                    with connect_records("enterprise_full_workspace.db") as con:
                        con.execute("INSERT INTO mes_genealogy(work_order,lot,parent_lot,material,quantity,created_at) VALUES(?,?,?,?,?,?)",(gwo,glot,parent,material,float(gqty),_now())); con.commit()
                    st.success("Genealogy link recorded."); st.rerun()
            with connect_records("enterprise_full_workspace.db") as con:
                genealogy=pd.read_sql("SELECT * FROM mes_genealogy ORDER BY id DESC LIMIT 300",con)
            st.dataframe(genealogy,use_container_width=True,hide_index=True)
        render_export_bar(module,[("Work Orders",wo),("Execution Events",events if 'events' in locals() else pd.DataFrame()),("Execution Summary",summary),("OEE Input",oe),("Quality Releases",qreleases if 'qreleases' in locals() else pd.DataFrame()),("Genealogy",genealogy if 'genealogy' in locals() else pd.DataFrame())],tier,username)
    elif module=="Quality Engineering & Reliability":
        tabs=st.tabs(["SPC & Capability","MSA","DOE / ANOVA / Regression","FMEA & Reliability"])
        with tabs[0]:
            qc=st.data_editor(st.session_state.setdefault("quality_df",pd.DataFrame({"Sample":range(1,21),"Measurement":np.random.default_rng(1).normal(10,0.2,20)})),num_rows="dynamic",use_container_width=True,key="quality_editor")
            st.caption("Sample readings. Replace them with your own, one row per reading in the order they were measured.")
            lsl=st.number_input("LSL",value=9.0,key="quality_lsl"); usl=st.number_input("USL",value=11.0,key="quality_usl")
            if st.button("📈 Analyze SPC & Capability",type="primary",use_container_width=True,key="quality_spc_run"):
                _run_result("quality_spc_result","Quality analysis was not run.",lambda: {**capability(qc["Measurement"],lsl,usl),**spc_limits(qc["Measurement"])},qc,lsl,usl)
            if _is_current("quality_spc_result",qc,lsl,usl):
                _qr = st.session_state["quality_spc_result"]
                _shown=[("Cp","Cp"),("Cpk","Cpk"),("Pp","Pp"),("Ppk","Ppk"),("Mean","mean"),("σ within","within_std"),("σ overall","std"),("Lower control limit","lcl"),("Upper control limit","ucl")]
                for _row in (_shown[:4],_shown[4:]):
                    for _col,(_label,_key) in zip(st.columns(len(_row)),_row): _col.metric(_label,f"{_qr.get(_key,float('nan')):.3f}")
                st.caption("Cp, Cpk and the control limits use short-term variation (average moving range / 1.128). Pp and Ppk use all the variation in the data. If Ppk is well below Cpk, the process moves over time.")
                if _qr.get("out_of_control"): st.warning(f"{_qr['out_of_control']} reading(s) fall outside the control limits. The process is not stable, so do not use the capability values until the cause is found.")
                st.json(_qr)
        with tabs[1]:
            msa=st.data_editor(st.session_state.setdefault("msa_df",pd.DataFrame({"Part":[1,1,1,1,2,2,2,2,3,3,3,3],"Operator":["A","A","B","B"]*3,"Measurement":[10.1,10.12,10.2,10.17,11.0,10.97,10.9,10.93,9.9,9.93,10.0,9.98]})),num_rows="dynamic",use_container_width=True,key="msa_editor")
            st.caption("Sample readings. Replace them with your own study: every operator must measure every part at least twice, one row per reading.")
            if st.button("🔬 Calculate Gage R&R",use_container_width=True,key="msa_run"):
                try:
                    msa_result=gage_rr(msa)
                except ValueError as exc:
                    st.error(f"Gage R&R was not calculated. {exc}")
                else:
                    g1,g2,g3=st.columns(3)
                    g1.metric("%GRR (study variation)",f"{msa_result['%GRR']:.1f}%"); g2.metric("% contribution (variance)",f"{msa_result['%Contribution']:.1f}%"); g3.metric("Distinct categories (ndc)",str(msa_result["ndc"]) if msa_result["ndc"] is not None else "n/a")
                    st.info(msa_result["AIAG guideline"]+" At least 5 distinct categories are normally expected.")
                    st.json(msa_result)
        with tabs[2]:
            anova=st.data_editor(st.session_state.setdefault("anova_df",pd.DataFrame({"Group":["A","A","B","B","C","C"],"Value":[1.0,1.1,1.8,1.7,2.2,2.1],"X1":[1,2,3,4,5,6]})),num_rows="dynamic",use_container_width=True,key="anova_editor")
            if st.button("🧪 Run ANOVA",use_container_width=True,key="anova_run"): st.json(one_way_anova(anova,"Group","Value"))
            target=st.selectbox("Regression target",list(anova.columns),key="quality_reg_target"); feats=st.multiselect("Regression features",[c for c in anova.columns if c!=target],key="quality_reg_feats")
            if feats and st.button("📐 Fit Regression",use_container_width=True,key="reg_run"): coef,met=regression_fit(anova,target,feats); st.dataframe(coef); st.json(met)
        with tabs[3]:
            fmea=st.data_editor(st.session_state.setdefault("fmea_df",pd.DataFrame({"Failure Mode":["Bearing wear","Loose fastener"],"Severity":[8,6],"Occurrence":[5,4],"Detection":[3,5]})),num_rows="dynamic",use_container_width=True,key="fmea_editor")
            if st.button("⚠️ Calculate RPN",use_container_width=True,key="fmea_run"): _run_result("fmea_result","RPN was not calculated.",lambda: fmea_score(fmea),fmea)
            if _is_current("fmea_result",fmea): st.dataframe(st.session_state["fmea_result"],use_container_width=True)
            st.markdown("#### Weibull life analysis")
            st.caption("Sample data. Replace it with your own: one row per unit, its time in service, and whether it failed. Leave Failed empty for a unit that is still running.")
            life=st.data_editor(st.session_state.setdefault("weibull_df",pd.DataFrame({"Hours":[120.0,210.0,260.0,340.0,410.0,480.0,560.0,600.0,600.0,600.0],"Failed":[True]*7+[False]*3})),num_rows="dynamic",use_container_width=True,key="weibull_editor")
            if st.button("📉 Fit Weibull",use_container_width=True,key="weibull_run"):
                def _fit_weibull():
                    if not {"Hours","Failed"}<=set(life.columns): raise ValueError("The table needs the columns Hours and Failed.")
                    _units=life.dropna(how="all")
                    return weibull_analysis(_units["Hours"],_failed_flags(_units["Failed"]))
                _run_result("weibull_result","Weibull analysis was not run.",_fit_weibull,life)
            if _is_current("weibull_result",life):
                _w=st.session_state["weibull_result"]
                for _col,(_label,_value) in zip(st.columns(5),[("Shape (beta)",f"{_w['Shape (Beta)']:.3g}"),("Scale (eta), hours",f"{_w['Scale (Eta)']:.4g}"),("B10 life, hours",f"{_w['B10 Life']:.4g}"),("Failures",str(_w["Failures"])),("Still running",str(_w["Still Running"]))]): _col.metric(_label,_value)
                st.caption(_w["Note"])
        render_export_bar(module,[("Quality Data",qc),("MSA",msa),("ANOVA",anova),("FMEA",fmea),("Weibull Life Data",life)],tier,username)
    elif module=="Industrial Simulation Lab":
        tabs=st.tabs(["Discrete Event","Agent Based","System Dynamics"])
        with tabs[0]:
            c1,c2,c3=st.columns(3); ar=c1.number_input("Arrival rate / hr",1.0,1000.0,20.0,key="sim_ar"); sr=c2.number_input("Service rate / hr / server",1.0,1000.0,25.0,key="sim_sr"); servers=c3.number_input("Servers",1,20,2,key="sim_servers")
            if st.button("▶ Run DES Replications",type="primary",use_container_width=True,key="sim_des_run"):
                _run_result("sim_des_result","The simulation was not run.",lambda: queue_simulation(ar,sr,servers),ar,sr,servers)
            _sim_des_result = _safe_df(st.session_state["sim_des_result"]) if _is_current("sim_des_result",ar,sr,servers) else pd.DataFrame()
            if not _sim_des_result.empty:
                st.dataframe(_sim_des_result,use_container_width=True)
                st.caption("Each row is a separate 24-hour run that starts with an empty queue, with random arrivals and service times. Close to capacity, one day is too short to reach the long-run waiting time.")
        with tabs[1]:
            agents=st.slider("Agents",5,200,30,key="sim_agents"); steps=st.slider("Steps",20,500,100,key="sim_steps")
            if st.button("🤖 Run Agent Simulation",use_container_width=True,key="sim_agent_run"):
                _run_result("sim_agent_result","The simulation was not run.",lambda: agent_simulation(agents,steps),agents,steps)
            _sim_agent_result = _safe_df(st.session_state["sim_agent_result"]) if _is_current("sim_agent_result",agents,steps) else pd.DataFrame()
            if not _sim_agent_result.empty:
                st.dataframe(_sim_agent_result,use_container_width=True)
        with tabs[2]:
            inv=st.number_input("Initial inventory",0.0,100000.0,5000.0,key="sd_inv"); demand=st.number_input("Demand/day",0.1,10000.0,500.0,key="sd_dem"); repl=st.number_input("Replenishment/day",0.0,10000.0,550.0,key="sd_repl")
            if st.button("📈 Run System Dynamics",use_container_width=True,key="sd_run"): _run_result("sd","The simulation was not run.",lambda: system_dynamics_inventory(inv,demand,repl),inv,demand,repl)
            if _is_current("sd",inv,demand,repl): st.dataframe(st.session_state["sd"],use_container_width=True); st.line_chart(st.session_state["sd"].set_index("Day")[["Inventory","Demand","Replenishment"]])
        figs=[]; tables=[]
        if "sim_des_result" in st.session_state: tables.append(("DES Replications",st.session_state["sim_des_result"]))
        if "sim_agent_result" in st.session_state: tables.append(("Agent Summary",st.session_state["sim_agent_result"]))
        if "sd" in st.session_state: tables.append(("System Dynamics",st.session_state["sd"]))
        render_export_bar(module,tables,[],tier,username)
    elif module=="3D Factory Designer":
        df=st.data_editor(st.session_state.setdefault("factory3d_df",pd.DataFrame({"Asset":["CNC-01","Assembly","Packing","WIP Buffer"],"Type":["Machine","Station","Station","Storage"],"X":[0,6,12,3],"Y":[0,2,2,5],"Z":[0,0,0,0],"Length":[2,4,4,3],"Width":[2,2,2,3],"Height":[2,3,3,2]})),num_rows="dynamic",use_container_width=True,key="factory3d_editor")
        fig=px.scatter_3d(df,x="X",y="Y",z="Z",color="Type",text="Asset",size="Height",title="3D Factory Model"); st.plotly_chart(fig,use_container_width=True)
        if st.button("📏 Analyze Travel Distances",use_container_width=True,key="factory3d_dist_run"):
            try:
                pts=pd.to_numeric(df[["X","Y","Z"]].stack(),errors="coerce").unstack().fillna(0).to_numpy(); pairs=[]
                for i in range(len(pts)):
                    for j in range(i+1,len(pts)):
                        pairs.append({"From":df.iloc[i]["Asset"],"To":df.iloc[j]["Asset"],"Distance":float(np.linalg.norm(pts[i]-pts[j]))})
                st.session_state["factory3d_dist_result"]=pd.DataFrame(pairs).sort_values("Distance")
            except Exception as exc:
                st.error(f"Travel analysis failed: {exc}")
        _factory3d_dist_result = _safe_df(st.session_state.get("factory3d_dist_result"))
        if not _factory3d_dist_result.empty:
            st.dataframe(_factory3d_dist_result.head(50),use_container_width=True)
        render_export_bar(module,[("3D Layout",df),("Travel Matrix",st.session_state.get("factory3d_dist_result",pd.DataFrame()))],[("3D Factory",fig)],tier,username)
    elif module=="Industrial Connectivity Hub":
        tabs=st.tabs(["REST / SAP / Oracle / WMS","SQL","MQTT / OPC-UA"])
        with tabs[0]:
            conn_df=st.data_editor(st.session_state.setdefault("conn_df",pd.DataFrame({"Name":["SAP Demo","Oracle Demo","WMS Demo"],"System Type":["SAP","Oracle","WMS"],"Endpoint":["https://example.com","",""],"Status":["Not Tested","",""]})),num_rows="dynamic",use_container_width=True,key="conn_editor")
            selected=st.selectbox("Connector",conn_df["Name"].tolist(),key="conn_selected"); token=st.text_input("Bearer token (session only)",type="password",key="conn_token")
            if st.button("🔌 Test REST Connector",type="primary",use_container_width=True,key="conn_rest"):
                row=conn_df[conn_df["Name"]==selected].iloc[0]; url=str(row["Endpoint"]).strip()
                if not url: st.error("Enter an endpoint.")
                else:
                    try:
                        response=guarded_get(url,token=token,timeout=10)
                        (st.success if 200<=response.status<300 else st.warning)(f"HTTP {response.status}")
                        log_security_event(username,"connector_test",f"{selected}|HTTP {response.status}")
                    except ConnectorBlocked as exc: st.error(str(exc))
                    except CONNECTION_ERRORS as exc: st.error(f"The endpoint could not be reached ({type(exc).__name__}).")
        with tabs[1]:
            st.caption("Query your own tables with SQL. Your upload is available as `uploaded` and the connector list as `connectors`. Queries run in a private in-memory database and cannot see other data.")
            source=st.file_uploader("CSV or Excel table to query (optional)",type=["csv","xlsx"],key="conn_sql_file")
            query=st.text_area("SQL query","SELECT * FROM connectors",key="conn_sql_query")
            if st.button("🗄️ Run query",use_container_width=True,key="conn_sql"):
                try:
                    tables={"connectors":conn_df}
                    if source is not None: tables["uploaded"]=pd.read_csv(source) if source.name.lower().endswith(".csv") else pd.read_excel(source)
                    st.dataframe(query_isolated_tables(tables,query),use_container_width=True,hide_index=True)
                except ConnectorBlocked as exc: st.error(str(exc))
                except Exception as exc: st.error(f"The file could not be read as a table ({type(exc).__name__}).")
        with tabs[2]:
            st.info("MQTT and OPC-UA connectors are configuration-ready. Live sessions require the site broker/server and protocol libraries.")
            mqtt_topic=st.text_input("MQTT topic","factory/telemetry/#"); opc_url=st.text_input("OPC-UA endpoint","opc.tcp://localhost:4840")
            if st.button("🧪 Validate Connector Settings",use_container_width=True,key="conn_validate"): st.write({"MQTT":mqtt_topic,"OPC-UA":opc_url,"Status":"Configuration accepted; no live connection attempted."})
        render_export_bar(module,[("Connector Profiles",conn_df)],tier,username)
    elif module=="Multi-Objective Optimization":
        st.subheader("⚖️ Multi-Objective Optimization & Pareto Studio")
        tabs_mo=st.tabs(["📈 Pareto Explorer","🧮 LP / Nonlinear / Robust / Stochastic"])
        with tabs_mo[0]:
            df=keeping_editor(
                st.session_state.setdefault("multiobj_df",pd.DataFrame({
                    "Scenario":["A","B","C","D"],"Cost":[100,90,130,110],"Carbon":[80,120,60,75],
                    "Service":[94,97,99,96],"Risk":[12,20,8,15]
                })),num_rows="dynamic",use_container_width=True,key="multiobj_editor"
            )
            st.session_state["multiobj_df"]=df.copy(deep=True)
            weights={x:st.number_input(x+" weight",0.0,1.0,0.25,key="mo_w_"+x) for x in ["Cost","Carbon","Service","Risk"]}
            if st.button("⚖️ Calculate Trade-offs & Pareto Frontier",type="primary",use_container_width=True,key="multiobj_run"):
                try:
                    st.session_state["multiobj_result"]=multiobjective_score(df,weights,{"Service":False,"Cost":True,"Carbon":True,"Risk":True})
                    st.session_state["pareto"]=pareto_frontier(df,["Cost","Carbon","Risk","Service"],[True,True,True,False])
                    st.session_state["optimization_pareto_df"]=pareto_weight_sweep(df,["Cost","Carbon","Risk"],weights=[weights["Cost"],weights["Carbon"],weights["Risk"]],minimize=[True,True,True])
                except Exception as exc: st.error(f"Multi-objective analysis failed: {exc}")
            result=st.session_state.get("multiobj_result",df); st.dataframe(result,use_container_width=True,hide_index=True)
            pareto=st.session_state.get("pareto",pd.DataFrame())
            if not pareto.empty:
                st.dataframe(pareto,use_container_width=True,hide_index=True)
                if {"Cost","Carbon"}<=set(pareto.columns):
                    fig=px.scatter(pareto,x="Cost",y="Carbon",hover_data=["Scenario"] if "Scenario" in pareto.columns else None,title="Pareto Exploration · Cost vs Carbon")
                    st.plotly_chart(fig,use_container_width=True)
            render_export_bar(module,[("Scenarios",df),("Scored Scenarios",result),("Pareto",pareto)],tier,username)
        with tabs_mo[1]:
            method=st.selectbox("Optimization method",["LP","Nonlinear (Quadratic)","Robust LP","Stochastic LP"],key="optimization_method")
            obj=st.data_editor(st.session_state.setdefault("optimization_objective_df",pd.DataFrame({"Variable":["X1","X2","X3"],"Coefficient":[10.0,12.0,8.0],"Quadratic":[0.0,0.0,0.0]})),num_rows="fixed",use_container_width=True,key="optimization_objective_editor")
            cons=st.data_editor(st.session_state.setdefault("optimization_constraints_df",pd.DataFrame({"Constraint":["Capacity","Required Output"],"X1":[1.0,-1.0],"X2":[1.0,-1.0],"X3":[1.0,-1.0],"RHS":[100.0,-100.0]})),num_rows="dynamic",use_container_width=True,key="optimization_constraint_editor")
            vars_=[str(v) for v in obj["Variable"].tolist()]
            scen_df=st.session_state.setdefault("optimization_scenarios_df",pd.DataFrame({"Scenario":["Base","Demand Surge","Supply Shock"],"Probability":[0.6,0.25,0.15],"X1":[10,13,15],"X2":[12,15,18],"X3":[8,10,14]}))
            if method in {"Robust LP","Stochastic LP"}:
                scen_df=keeping_editor(scen_df,num_rows="dynamic",use_container_width=True,key="optimization_scenario_editor")
                st.session_state["optimization_scenarios_df"]=scen_df.copy(deep=True)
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
                    st.session_state["optimization_result_df"]=pd.DataFrame([out])
                    st.session_state["optimization_summary"]={k:v for k,v in sol.items() if k not in {"variables","scenario_objectives","probabilities","expected_coefficients","scenario_std"}}
                    st.success(f"{method} solve completed: {sol.get('status')}")
                except Exception as exc: st.error(f"{method} optimization failed: {exc}")
            if "optimization_result_df" in st.session_state:
                st.dataframe(st.session_state["optimization_result_df"],use_container_width=True,hide_index=True)
                st.json(st.session_state.get("optimization_summary",{}))
            st.caption("MILP remains the production facility-location/allocation solver; this studio adds LP, nonlinear, robust and stochastic method families.")
    elif module=="Robust & Resilient Optimization":
        st.subheader("🛡️ Robust & Resilient Optimization Studio")
        tabs_r=st.tabs(["🎲 Monte Carlo Risk","🧮 Robust / Stochastic Optimization"])
        with tabs_r[0]:
            d=st.data_editor(st.session_state.setdefault("robust_df",pd.DataFrame({
                "Metric":["Demand Mean","Demand Std","Capacity","Lead Time Mean","Lead Time Std","Disruption Probability","Disruption Capacity Multiplier"],
                "Value":[1000,150,1100,7,1.5,.05,.6]
            })),num_rows="dynamic",use_container_width=True,key="robust_editor")
            sims=st.number_input("Risk simulations",500,100000,5000,500,key="robust_sims")
            if st.button("🎲 Run Robust Risk Analysis",type="primary",use_container_width=True,key="robust_run"):
                try:
                    vals=d.set_index("Metric")["Value"].to_dict()
                    res=robust_risk_analysis(float(vals["Demand Mean"]),float(vals["Demand Std"]),float(vals["Capacity"]),float(vals["Lead Time Mean"]),float(vals["Lead Time Std"]),float(vals["Disruption Probability"]),float(vals["Disruption Capacity Multiplier"]),int(sims))
                    st.session_state["robust_result"]=res; st.session_state["robust_result_df"]=pd.DataFrame([res])
                except Exception as exc: st.error(f"Robust risk analysis failed: {exc}")
            if "robust_result_df" in st.session_state:
                st.dataframe(st.session_state["robust_result_df"],use_container_width=True,hide_index=True)
                st.metric("Service probability",f'{float(st.session_state["robust_result"]["Service Probability"])*100:.1f}%')
            render_export_bar(module,[("Risk Inputs",d),("Risk Result",st.session_state.get("robust_result_df",pd.DataFrame()))],tier,username)
        with tabs_r[1]:
            st.info("Use Multi-Objective Optimization → Robust / Stochastic Optimization for explicit mathematical models. Results are shared with Universal Visualization and workspace evidence.")

    elif module=="Engineering Model Registry":
        df=st.data_editor(st.session_state.setdefault("model_registry_df",pd.DataFrame({"Model Name":["Network Baseline"],"Type":["MILP"],"Version":["1.0.0"],"Status":["Draft"],"Data Hash":[""]})),num_rows="dynamic",use_container_width=True,key="model_registry_editor")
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
        with connect_records("enterprise_full_workspace.db") as c: reg=pd.read_sql("SELECT * FROM platform_models ORDER BY created_at DESC",c)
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
            st.session_state.setdefault("decision_alternatives_df",pd.DataFrame({
                "Alternative":["Baseline","Alternative A","Alternative B"],"Cost":[100000,92000,96000],
                "Service":[95,97,96],"Carbon":[1000,840,780],"Risk":[10,12,8]
            })),
            num_rows="dynamic",use_container_width=True,key="decision_alternatives_editor"
        )
        constraints=st.text_area("Constraints","Budget <= 100000; Service >= 95%; capacity and regulatory requirements must be respected.",height=65,key="decision_constraints")
        kpis=st.data_editor(
            st.session_state.setdefault("decision_kpi_df",pd.DataFrame({
                "KPI":["Cost","Service","Carbon","Risk"],"Target":[100000,95,800,10],"Unit":["USD","%","kg CO2e","index"]
            })),
            num_rows="dynamic",use_container_width=True,key="decision_kpi_editor"
        )
        uncertainty_text=st.text_area("Uncertainty / confidence","Record confidence intervals, scenario ranges, model validation metrics and limitations.",height=65,key="decision_uncertainty")
        evidence_text=st.text_area("Evidence references","Dataset IDs, model IDs, experiment/run IDs, result hashes, validation records or chart/evidence paths (one per line).",height=70,key="decision_evidence")
        verification=st.data_editor(
            st.session_state.setdefault("decision_verification_df",pd.DataFrame({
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
            st.session_state["decision_verification_df"]=ver

        did=st.session_state.get("decision_active_id")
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
                st.session_state["decision_active_id"]=did
                st.success(f"Decision card saved: {did}")
            except Exception as exc:
                st.error(f"Decision card save failed: {exc}")

        did=st.session_state.get("decision_active_id")
        if did:
            spec=load_decision_spec(did,username) or {}
            with connect_records("enterprise_full_workspace.db") as conn:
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
                        st.error(f"Decision transition blocked: {plain_reason(exc)}")
                hist=decision_approval_history(did)
                if not hist.empty:
                    st.markdown("#### Approval history"); st.dataframe(hist,use_container_width=True,hide_index=True)
        st.session_state["decision_alternatives_df"]=alternatives.copy(deep=True)
        st.session_state["decision_kpi_df"]=kpis.copy(deep=True)
        st.session_state["decision_verification_df"]=ver.copy(deep=True)
        render_export_bar(module,[("Decision Alternatives",alternatives),("Decision KPIs",kpis),("Decision Verification",ver)],tier,username)
    elif module=="Industrial Data Platform":
        up=st.file_uploader("📥 Ingest CSV / XLSX",type=["csv","xlsx"],key="data_platform_upload")
        if up is not None:
            try:
                raw=up.getvalue(); lower=up.name.lower()
                sheets={"CSV":pd.read_csv(io.BytesIO(raw))} if lower.endswith(".csv") else {s:pd.read_excel(io.BytesIO(raw),sheet_name=s) for s in pd.ExcelFile(io.BytesIO(raw)).sheet_names}
                st.write({"file":up.name,"sheets":list(sheets),"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
                for name,df in sheets.items():
                    did=register_dataset(name,up.name,df)
                    st.session_state["data_platform_latest_df"] = df.copy(deep=True)
                    st.subheader(name); st.write(data_quality_report(df)); st.dataframe(df.head(25),use_container_width=True)
                    st.success(f"Registered dataset {did}")
                with connect_records("enterprise_full_workspace.db") as c: cat=pd.read_sql("SELECT * FROM platform_datasets ORDER BY created_at DESC",c)
                st.dataframe(cat,use_container_width=True,hide_index=True)
            except Exception as exc: st.error(f"Ingestion failed: {exc}")
    elif module=="Capital Investment & Engineering Economics":
        cf=st.data_editor(st.session_state.setdefault("capex_df",pd.DataFrame({"Year":[1,2,3,4,5],"Cash Flow":[45000,50000,55000,60000,65000]})),num_rows="dynamic",use_container_width=True,key="capex_editor")
        initial=st.number_input("Initial investment",0.0,100000000.0,180000.0,key="capex_initial"); rate=st.number_input("Discount rate",0.0,1.0,.1,key="capex_rate")
        salvage=st.number_input("Salvage value",0.0,100000000.0,0.0,key="capex_salvage")
        if st.button("💰 Calculate NPV / IRR / Payback",type="primary",use_container_width=True,key="capex_run"): _run_result("capex_result","The investment was not evaluated.",lambda: capital_table_metrics(initial,cf,rate,salvage),initial,cf,rate,salvage)
        if _is_current("capex_result",initial,cf,rate,salvage):
            _capex=st.session_state["capex_result"]; st.json({k:v for k,v in _capex.items() if k!="Note"})
            if _capex.get("Note"): st.info(_capex["Note"])
            st.caption("Cash flows fall at the end of each year. The salvage value is added to the last year. IRR is a fraction: 0.12 means 12%. Payback is not discounted.")
        render_export_bar(module,[("Cash Flows",cf),("Capital Metrics",pd.DataFrame([st.session_state.get("capex_result",{})]))],tier,username)
    elif module=="Workforce Engineering":
        tabs=st.tabs(["Balance & Takt","Staffing","Skills / Ergonomics"])
        with tabs[0]:
            elems=st.data_editor(st.session_state.setdefault("work_elements",pd.DataFrame({"Element":["Pick","Assemble","Inspect","Pack"],"TimeMin":[2.5,3.5,1.5,2.0],"Predecessors":["","Pick","Assemble","Inspect"]})),num_rows="dynamic",use_container_width=True,key="work_editor")
            st.caption("Sample data. In Predecessors, list the elements that must be finished first, separated by commas.")
            takt=st.number_input("Takt time (min)",0.1,120.0,5.0,key="takt")
            if st.button("⚖️ Balance Line",type="primary",use_container_width=True,key="balance_run"):
                def _balance_line():
                    st.session_state["balance_result"],metrics=line_balance(elems,takt)
                    return metrics
                _run_result("balance_metrics","The line was not balanced.",_balance_line,elems,takt)
            if not _is_current("balance_metrics",elems,takt): st.session_state.pop("balance_result",None)
            elif "balance_result" in st.session_state:
                _balance=st.session_state["balance_metrics"]
                if _balance.get("Status")!="NOT FEASIBLE": st.dataframe(st.session_state["balance_result"],use_container_width=True); st.caption(_balance.get("Method",""))
                else: st.error(f"Not feasible at this takt. {_balance['Method']}")
                st.json(_balance)
        with tabs[1]:
            staff=st.number_input("Staff",1,500,10,key="staff"); mins=st.number_input("Minutes/shift",60.0,1440.0,480.0,key="staff_mins"); prod=st.slider("Productive %",10,100,85,key="staff_prod")
            st.json(staffing_capacity(staff,mins,prod))
        with tabs[2]:
            skill=st.data_editor(st.session_state.setdefault("skills_df",pd.DataFrame({"Employee":["E1","E2","E3"],"Skill":["Welding","Assembly","Inspection"],"Level":[3,2,4]})),num_rows="dynamic",use_container_width=True,key="skills_editor")
            st.dataframe(skill,use_container_width=True)
        render_export_bar(module,[("Work Elements",elems),("Balance",st.session_state.get("balance_result",pd.DataFrame())),("Skills",skill)],tier,username)
    elif module=="Industrial Sustainability & LCA":
        df=st.data_editor(st.session_state.setdefault("sustain_df",pd.DataFrame({"Activity":["Electricity","Diesel","Freight"],"Scope":["Scope 2","Scope 1","Scope 3"],"LifeCycleStage":["Operations","Operations","Distribution"],"Quantity":[10000,2500,15000],"EmissionFactor":[0.42,2.68,0.1]})),num_rows="dynamic",use_container_width=True,key="sustain_editor")
        if st.button("🌱 Calculate Footprint",type="primary",use_container_width=True,key="sustain_run"): _run_result("sustain_result","The footprint was not calculated.",lambda: sustainability_accounting(df),df)
        st.caption("Sample data. EmissionFactor is in kg CO2e per unit of Quantity, so check that both use the same unit. Take factors from a source you can cite.")
        if _is_current("sustain_result",df):
            res=st.session_state["sustain_result"]; st.metric("Total tCO2e",f'{res["tCO2e"].sum():,.2f}'); st.dataframe(lca_summary(res),use_container_width=True); fig=px.bar(res,x="Activity",y="tCO2e",color="Scope",title="Lifecycle Footprint")
            st.plotly_chart(fig,use_container_width=True)
        render_export_bar(module,[("Sustainability Inputs",df),("Footprint",st.session_state.get("sustain_result",pd.DataFrame()))],[("Footprint",fig)] if "fig" in locals() else [],tier,username)
    elif module=="Benchmarking & Engineering Standards":
        actual=st.data_editor(st.session_state.setdefault("benchmark_actual",pd.DataFrame({"Metric":["OEE","OTIF","Inventory Turns","Energy per Unit"],"Actual":[82,96,5.2,1.8]})),num_rows="dynamic",use_container_width=True,key="benchmark_actual_editor")
        bench=st.data_editor(st.session_state.setdefault("benchmark_targets",pd.DataFrame({"Metric":["OEE","OTIF","Inventory Turns","Energy per Unit"],"Benchmark":[85,98,6.0,1.5],"Unit":["%","%","x","kWh/unit"],"Source":["Company Target"]*4,"Source Date":["2026-01"]*4})),num_rows="dynamic",use_container_width=True,key="benchmark_targets_editor")
        if st.button("📏 Compare Benchmarks",type="primary",use_container_width=True,key="benchmark_run"): _run_result("benchmark_result","The comparison was not made.",lambda: benchmark_compare(actual,bench),actual,bench)
        if _is_current("benchmark_result",actual,bench): st.dataframe(st.session_state["benchmark_result"],use_container_width=True)
        render_export_bar(module,[("Actual",actual),("Benchmarks",bench),("Comparison",st.session_state.get("benchmark_result",pd.DataFrame()))],tier,username)
    elif module=="Engineering Validation Center":
        st.subheader("✅ Engineering Validation Center")
        st.caption("Validate structure, required fields, numeric ranges, data quality, model feasibility and result health before using a module output in a decision.")
        staged_validation = st.session_state.get(f"{_module_slug(module)}_import_df")
        if "validation_df" not in st.session_state:
            st.session_state["validation_df"] = (
                staged_validation.copy(deep=True)
                if isinstance(staged_validation, pd.DataFrame) and not staged_validation.empty
                else pd.DataFrame({
                    "Metric":["Cost","Service Level","Capacity","Lead Time"],
                    "Value":[100000,95,12000,7],
                    "Unit":["USD","%","units","days"],
                })
            )
        default_validation = st.session_state["validation_df"]
        validation_df = keeping_editor(
            default_validation,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            key="validation_editor_v2",
        )
        st.session_state["validation_df"] = validation_df.copy(deep=True)

        st.markdown("#### Numeric validation limits")
        default_ranges = st.session_state.setdefault(
            "validation_ranges_df",
            pd.DataFrame({
                "Field":["Value"],
                "Minimum":[0.0],
                "Maximum":[1000000.0],
            }),
        )
        ranges_df = keeping_editor(
            default_ranges,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            key="validation_ranges_editor",
        )
        st.session_state["validation_ranges_df"] = ranges_df.copy(deep=True)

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
            st.session_state["validation_result"] = result
            st.session_state["validation_health"] = health

        result = st.session_state.get("validation_result")
        health = st.session_state.get("validation_health")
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
        tel=st.data_editor(st.session_state.setdefault("twin_tel",pd.DataFrame({"Asset":["CNC-01","CNC-01","Packing-01"],"Timestamp":[_now(),_now(),_now()],"Metric":["Temperature","Vibration","Temperature"],"Value":[65,2.4,72],"Source":["simulated","simulated","simulated"]})),num_rows="dynamic",use_container_width=True,key="twin_editor")
        if st.button("🌐 Update Twin State",type="primary",use_container_width=True,key="twin_update"):
            with connect_records("enterprise_full_workspace.db") as c:
                for r in tel.to_dict("records"): c.execute("INSERT INTO telemetry_events(asset_id,ts,metric,value,source) VALUES(?,?,?,?,?)",(r["Asset"],str(r["Timestamp"]),r["Metric"],float(r["Value"]),r["Source"]))
                c.commit()
        with connect_records("enterprise_full_workspace.db") as c: stored=pd.read_sql("SELECT * FROM telemetry_events ORDER BY id DESC LIMIT 100",c)
        st.dataframe(stored,use_container_width=True,hide_index=True)
        st.success("Twin state synchronized from persisted telemetry.")
        render_export_bar(module,[("Telemetry Input",tel),("Stored Telemetry",stored)],tier,username)
    elif module=="Advanced ML Demand Forecasting":
        st.subheader("📈 Advanced Engineering Forecasting Studio")
        st.caption("Forecast demand, capacity, downtime, inventory, lead time, quality and energy with one transparent validated engine.")
        df=st.data_editor(
            st.session_state.setdefault("forecast_df",pd.DataFrame({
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
        from shoir_series_choice import choose_forecast_series
        chosen=choose_forecast_series(df,[date_col,target_col,*ext],"forecast_ml")
        if st.button("🧠 Train, Validate & Forecast",type="primary",use_container_width=True,key="forecast_run"):
            def _forecast():
                result,st.session_state["forecast_metrics"]=engineering_forecast(df,date_col,target_col,ext,int(horizon),holdout=int(holdout),series_col=chosen.column,series_value=chosen.value,ignore_columns=chosen.ignore)
                return result
            _run_result("forecast_result","The forecast was not made.",_forecast,df,date_col,target_col,ext,horizon,holdout,chosen.column,chosen.value,chosen.ignore)
        if _is_current("forecast_result",df,date_col,target_col,ext,horizon,holdout,chosen.column,chosen.value,chosen.ignore):
            fr=st.session_state["forecast_result"]; met=st.session_state.get("forecast_metrics",{})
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
        base=st.data_editor(st.session_state.setdefault("scenario_df",pd.DataFrame({"Scenario":["Baseline Q3 Logistics","High-Tariff Expansion","Supplier Shock"],"Cost":[100000,125000,140000],"Service":[95,91,84],"Capacity":[10000,9500,8200],"Carbon":[1000,1100,1250]})),num_rows="dynamic",use_container_width=True,key="scenario_editor")
        if st.button("💾 Save Scenario Versions",type="primary",use_container_width=True,key="scenario_save"):
            for r in base.to_dict("records"): save_scenario(r["Scenario"],"Baseline Q3 Logistics",r,{},username)
            st.success("Scenario versions saved.")
        saved=scenario_table(); st.dataframe(saved,use_container_width=True,hide_index=True)
        if len(base)>=2:
            st.plotly_chart(px.bar(base,x="Scenario",y=["Cost","Service","Capacity","Carbon"],barmode="group",title="Side-by-side Scenario Comparison"),use_container_width=True)
        render_export_bar(module,[("Scenario Inputs",base),("Persisted Scenarios",saved)],tier,username)
    elif module=="Team Workspaces & RBAC":
        st.subheader("👥 Team Workspace & Role-Based Access")
        st.caption("Membership changes are checked server-side. Only current workspace Owners/Admins can edit members; membership and role values are validated before persistence.")
        ws=st.text_input("Workspace name","Plant-01 Engineering",key="workspace_name")
        try:
            saved=list_workspace_members(ws,username)
        except Exception as exc:
            st.error(f"Workspace access was denied or could not be loaded: {plain_reason(exc)}")
            st.info("Check the workspace name or ask its Owner to add your account before continuing.")
            return
        members_key="workspace_members_df_"+hashlib.sha256(ws.strip().casefold().encode("utf-8")).hexdigest()[:12]
        if members_key not in st.session_state:
            st.session_state[members_key]=saved.copy(deep=True)
        members=st.data_editor(
            st.session_state[members_key],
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
                st.session_state[members_key]=saved.copy(deep=True)
                st.success("Workspace membership saved after server-side identity and role validation.")
            except Exception as exc:
                st.error(f"Workspace membership was not changed: {plain_reason(exc)}")
        st.markdown("### Members available to this workspace")
        st.dataframe(saved,use_container_width=True,hide_index=True)
        render_export_bar(module,[("Workspace Members",saved)],tier,username)
    elif module=="Executive Report Center":
        st.subheader("📋 Executive Report Center")
        report=st.data_editor(st.session_state.setdefault("exec_report_df",pd.DataFrame({"KPI":["Cost","Service Level","Carbon","Risk"],"Baseline":[100,95,100,10],"Scenario":[92,97,84,8],"Unit":["index","%","index","index"]})),num_rows="dynamic",use_container_width=True,key="exec_report_editor")
        fig=px.bar(report,x="KPI",y=["Baseline","Scenario"],barmode="group",title="Executive KPI Comparison")
        st.plotly_chart(fig,use_container_width=True)
        render_export_bar(module,[("Executive KPIs",report)],[("Executive KPI Chart",fig)],tier,username)
    elif module=="Predictive Maintenance Digital Twin":
        st.subheader("🛠️ Predictive Maintenance")
        st.caption("Sample readings. Temperature is in °C, vibration in mm/s RMS. Use the same units for the limits.")
        maint=st.data_editor(st.session_state.setdefault("maint_df",pd.DataFrame({"Asset":["CNC-01","Press-02","Packing-01"],"AssetClass":["CNC machine","Press","Packing line"],"Temperature":[65,82,71],"Vibration":[1.1,3.8,2.2],"RuntimeHours":[1200,3200,2100]})),num_rows="dynamic",use_container_width=True,key="maint_editor")
        st.markdown("#### Limits for each asset class")
        st.caption("Enter your own limits. Take them from the maker's manual, your baseline readings, or a vibration standard such as ISO 20816 for the machine type. Without limits an asset gets no score.")
        maint_limits=st.data_editor(st.session_state.setdefault("maint_limits_df",pd.DataFrame({"AssetClass":["CNC machine","Press","Packing line"],**{c:pd.Series([np.nan]*3,dtype=float) for c in MAINTENANCE_LIMIT_COLUMNS[1:]}})),num_rows="dynamic",use_container_width=True,key="maint_limits_editor")
        if st.button("🔮 Score Maintenance Risk",type="primary",use_container_width=True,key="maint_run"):
            _run_result("maint_result","Maintenance analysis was not run.",lambda: predictive_maintenance_score(maint,maint_limits),maint,maint_limits)
        if _is_current("maint_result",maint,maint_limits):
            st.dataframe(st.session_state["maint_result"],use_container_width=True,hide_index=True)
            st.caption("Risk Score is the reading closest to its action limit, as a percentage of that limit. It is not a probability of failure. Highest Readings Rank only orders the assets in this table.")
        render_export_bar(module,[("Telemetry Features",maint),("Maintenance Risk",st.session_state.get("maint_result",pd.DataFrame()))],tier,username)
    elif module=="Localization & Multi-Currency":
        st.subheader("🌍 Localization & Multi-Currency")
        fx=st.data_editor(st.session_state.setdefault("currency_df",pd.DataFrame({"Item":["Facility A","Facility B","Supplier C"],"Amount":[100000,85000,120000],"Currency":["USD","EUR","SAR"],"Region":["US","EU","SA"]})),num_rows="dynamic",use_container_width=True,key="currency_editor")
        rates=st.text_area("Rates to base currency (1 base = rate units)",'{"USD":1,"EUR":0.92,"SAR":3.75}',key="currency_rates")
        base_cur=st.text_input("Base currency","USD",key="base_currency")
        if st.button("💱 Convert to Base Currency",type="primary",use_container_width=True,key="currency_run"):
            _run_result("currency_result","The amounts were not converted.",lambda: currency_convert(fx,"Amount","Currency",base_cur,json.loads(rates)),fx,rates,base_cur)
        if _is_current("currency_result",fx,rates,base_cur): st.dataframe(st.session_state["currency_result"],use_container_width=True)
        rules=st.data_editor(st.session_state.setdefault("trade_rules_df",pd.DataFrame({"Region From":["SA","EU"],"Region To":["EU","SA"],"Product Class":["Industrial","Industrial"],"Rule":["Check customs code","Check origin documentation"],"Active":[True,True]})),num_rows="dynamic",use_container_width=True,key="trade_rules_editor")
        render_export_bar(module,[("Currency Inputs",fx),("Converted",st.session_state.get("currency_result",pd.DataFrame())),("Trade Rules",rules)],tier,username)
    elif module=="Enterprise Security & Governance":
        tabs=st.tabs(["Posture","Roles","Audit"])
        with tabs[0]:
            st.json({"MFA":"Configuration surface — provider enforcement not verified","SSO/OIDC":"Configuration surface — connection not verified","SAML":"Configuration surface — provider flow not verified","SCIM":"Configuration surface — provisioning not verified","Workspace isolation":"Partial — Team Workspaces membership is checked server-side; remaining routes require review","Audit logging":"Available in the application database; deployment durability not verified","Data retention":"Configurable — deletion/retention execution requires verification","Secrets":"Use Streamlit secrets/environment variables; deployment configuration requires review"})
        with tabs[1]:
            role=st.session_state.setdefault("security_roles",pd.DataFrame({"Role":["Owner","Planner","Engineer","Viewer"],"Read":["Yes","Yes","Yes","Yes"],"Write":["Yes","Yes","Yes","No"],"Execute":["Yes","Yes","Yes","No"],"Admin":["Yes","No","No","No"]}))
            st.caption("Role matrix preview only. Editing this display does not change authorization policy. Enforced access checks are server-side and separately tested.")
            st.dataframe(role,use_container_width=True,hide_index=True)
        with tabs[2]:
            audit_workspace=str(
                st.session_state.get("shoir_workspace_name")
                or st.session_state.get("workspace")
                or st.session_state.get("active_workspace_name")
                or "default"
            )
            try:
                from shoir_enterprise_layer import enforce_action_gate
                enforce_action_gate(username,"view_audit_log",audit_workspace)
            except Exception as exc:
                st.error(f"Security audit access denied: {plain_reason(exc)}")
                st.info("The security event log is restricted to authenticated administrators. This denial is independent of subscription tier.")
            else:
                with connect_shared() as c:
                    c.execute(SECURITY_LOG_SQL)
                    audit=pd.read_sql("SELECT * FROM security_events ORDER BY id DESC LIMIT 200",c)
                st.dataframe(audit,use_container_width=True,hide_index=True)
                render_export_bar(module,[("Roles",role),("Security Events",audit)],tier,username)
    else:
        render_experience_shell(module, tier, username)
        render_blank_module_studio(module, tier, username)