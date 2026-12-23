"""Shoir-IE Platform Excellence Layer.

This module strengthens the existing industrial_platform service layer without
creating a second application data model. It adds:
- canonical tier mapping and module governance
- deep validation / data profiling
- digital-thread relationships and impact analysis
- constrained planning/scheduling helpers
- richer quality/reliability analytics
- experiment-ready simulation statistics
- 3D layout collision and flow checks
- multi-objective / robust decision analysis
- engineering economics, workforce and sustainability scenario tools
- model/decision/approval governance
- deterministic Copilot workflow planning with an approval gate
- connector configuration validation and security-safe audit helpers

It deliberately does not fake plant connectivity or security protocols. Live
protocol sessions still require customer endpoints, credentials, and deployment
infrastructure.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import product
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy import stats
from scipy.optimize import brentq
from shoir_table_checks import duplicated_rows
from shoir_records import connect_records

from shoir_optimization import pareto_mask
from shoir_target_engines import analyze_crossed_gage_rr, analyze_process_capability, analyze_spc_individuals

CANONICAL_TIERS = [
    {
        "key": "Starter",
        "legacy": ["Starter", "Starter Tier"],
        "label": "Starter",
        "focus": "Core engineering, clean data, validation and guided analysis",
        "module_limit": "Core",
    },
    {
        "key": "Professional",
        "legacy": ["Mid-Tier Pro", "Professional", "Professional Tier"],
        "label": "Professional",
        "focus": "Advanced planning, quality, workforce, economics and sustainability",
        "module_limit": "Professional",
    },
    {
        "key": "Operations",
        "legacy": ["Operations", "Industrial Operations Tier"],
        "label": "Industrial Operations",
        "focus": "Connected manufacturing, simulation, control and operational execution",
        "module_limit": "Enterprise",
    },
    {
        "key": "Enterprise",
        "legacy": ["Enterprise", "Enterprise Tier"],
        "label": "Enterprise",
        "focus": "Optimization, digital thread, governance, simulation and collaboration",
        "module_limit": "Enterprise",
    },
    {
        "key": "Enterprise Plus",
        "legacy": ["Enterprise Plus", "Enterprise Plus Tier", "Industrial Enterprise"],
        "label": "Enterprise Plus",
        "focus": "Advanced Copilot, live twin, governance and enterprise-scale orchestration",
        "module_limit": "Enterprise Plus",
    },
    {
        "key": "Research",
        "legacy": ["Research Pack", "Research & Innovation", "Research Tier"],
        "label": "Research & Innovation",
        "focus": "Experiments, reproducibility, advanced analytics and academic workflows",
        "module_limit": "Enterprise + Research-only",
    },
]

TIER_ORDER = [x["key"] for x in CANONICAL_TIERS]

MODULE_MATRIX = [
    ("Platform","Industrial Operating System","Enterprise"),
    ("Core Platform","Engineering Validation Center","Starter"),
    ("Core Platform","Excel Data Cleaning & Import","Starter"),
    ("Digital Thread","Industrial Data Model & Digital Thread","Professional"),
    ("Planning","Advanced Planning & Scheduling","Professional"),
    ("Planning","Production Planning & Control (PPC)","Professional"),
    ("Manufacturing","Manufacturing Execution System","Operations"),
    ("Manufacturing","Lean Manufacturing & Shop Floor Operations","Professional"),
    ("Quality","Quality Engineering & Reliability","Professional"),
    ("Quality","Quality Control, Six Sigma & Reliability","Professional"),
    ("Simulation","Industrial Simulation Lab","Enterprise"),
    ("Simulation","Digital Twin & Discrete-Event Simulation","Enterprise"),
    ("Facilities","3D Factory Designer","Enterprise"),
    ("Connectivity","Industrial Connectivity Hub","Enterprise"),
    ("Optimization","MILP Solvers","Starter"),
    ("Optimization","Multi-Objective Optimization","Enterprise"),
    ("Optimization","Robust & Resilient Optimization","Enterprise"),
    ("Inventory","MEIO Matrix","Professional"),
    ("Supply Chain","Fleet Routing","Professional"),
    ("Supply Chain","Supplier Risk Matrix","Professional"),
    ("Analytics","Advanced ML Demand Forecasting","Enterprise"),
    ("Maintenance","Predictive Maintenance Hub","Enterprise"),
    ("Maintenance","Predictive Maintenance Digital Twin","Enterprise Plus"),
    ("Economics","Capital Investment & Engineering Economics","Professional"),
    ("Workforce","Workforce Engineering","Professional"),
    ("Sustainability","Industrial Sustainability & LCA","Professional"),
    ("Benchmarking","Benchmarking & Engineering Standards","Professional"),
    ("Governance","Engineering Model Registry","Enterprise"),
    ("Governance","Scenario Versioning & Comparison","Professional"),
    ("Governance","Experiment Lab","Enterprise"),
    ("Governance","Engineering Decision Center","Enterprise"),
    ("Governance","Enterprise Security & Governance","Enterprise Plus"),
    ("Collaboration","Team Workspaces & RBAC","Enterprise"),
    ("Reporting","Executive Report Center","Enterprise"),
    ("Control","Industrial Control Center","Enterprise"),
    ("AI","Advanced Engineering Copilot","Enterprise Plus"),
    ("AI","AI Copilot","Enterprise"),
    ("Global","Localization & Multi-Currency","Professional"),
]

UNIT_DIMENSIONS = {
    "kg": "mass", "g": "mass", "lb": "mass",
    "m": "length", "cm": "length", "mm": "length", "ft": "length",
    "s": "time", "sec": "time", "min": "time", "hr": "time", "day": "time",
    "kwh": "energy", "mwh": "energy",
    "usd": "currency", "eur": "currency", "sar": "currency",
    "%": "ratio", "pct": "ratio",
    "units": "count", "unit": "count",
}

ROLE_PERMISSIONS = {
    "Owner": {"read","write","execute","approve","admin"},
    "Planner": {"read","write","execute"},
    "Engineer": {"read","write","execute"},
    "Manager": {"read","write","execute","approve"},
    "Viewer": {"read"},
}

@dataclass(frozen=True)
class ApprovalState:
    status: str
    actor: str
    changed_at: str
    note: str = ""

def _now() -> str:
    return datetime.utcnow().isoformat(timespec="seconds")

def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").strip().lower()).strip()

def canonical_tier(value: str) -> str:
    v = _norm(value)
    for tier in CANONICAL_TIERS:
        if any(_norm(alias) == v for alias in tier["legacy"]):
            return tier["key"]
    if "enterprise plus" in v or "industrial enterprise" in v:
        return "Enterprise Plus"
    if "enterprise" in v:
        return "Enterprise"
    if "operations" in v:
        return "Operations"
    if "professional" in v or "mid tier pro" in v or v == "pro":
        return "Professional"
    if "research" in v:
        return "Research"
    return "Starter"

def tier_allows(current: str, required: str) -> bool:
    """Check legacy Workbench module access without conflating the Research add-on.

    Research Pack inherits ordinary modules through Enterprise plus its Research
    capability. It is not a higher cumulative tier than Enterprise Plus.
    """
    c = canonical_tier(current)
    r = canonical_tier(required)
    if c == "Research":
        return r in {"Starter", "Professional", "Operations", "Enterprise", "Research"}
    if r == "Research":
        return c == "Research"
    return TIER_ORDER.index(c) >= TIER_ORDER.index(r)

def tier_matrix() -> pd.DataFrame:
    rows = []
    for t in CANONICAL_TIERS:
        rows.append({
            "Tier": t["label"],
            "Focus": t["focus"],
            "Level": TIER_ORDER.index(t["key"]) + 1,
            "Module Limit": t["module_limit"],
        })
    return pd.DataFrame(rows)

def module_matrix() -> pd.DataFrame:
    return pd.DataFrame(MODULE_MATRIX, columns=["Category","Module","Required Tier"])

def module_availability(current: str) -> pd.DataFrame:
    d = module_matrix()
    d["Available"] = d["Required Tier"].map(lambda r: tier_allows(current, r))
    return d

def ensure_excellence_db(db_path: str = "enterprise_full_workspace.db") -> bool:
    with connect_records(db_path) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS digital_thread_links(
            relationship_id TEXT PRIMARY KEY,
            from_entity TEXT NOT NULL,
            relationship TEXT NOT NULL,
            to_entity TEXT NOT NULL,
            created_by TEXT,
            created_at TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS decision_approvals(
            approval_id TEXT PRIMARY KEY,
            decision_id TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            note TEXT,
            created_at TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS connector_health(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            connector_name TEXT,
            system_type TEXT,
            status TEXT,
            message TEXT,
            tested_at TEXT,
            tested_by TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS platform_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor TEXT,
            event_type TEXT,
            payload_json TEXT,
            created_at TEXT
        )""")
        c.commit()
    return True

def audit_event(actor: str, event_type: str, payload: Mapping[str, Any] | None = None,
                db_path: str = "enterprise_full_workspace.db") -> None:
    ensure_excellence_db(db_path)
    with connect_records(db_path) as c:
        c.execute(
            "INSERT INTO platform_events(actor,event_type,payload_json,created_at) VALUES(?,?,?,?)",
            (actor, event_type, json.dumps(payload or {}, default=str), _now()),
        )
        c.commit()

def dataframe_fingerprint(df: pd.DataFrame) -> str:
    raw = df.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def infer_column_types(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for col in df.columns:
        s = df[col]
        numeric = pd.to_numeric(s, errors="coerce")
        parsed = pd.to_datetime(s, errors="coerce", format="mixed")
        if numeric.notna().mean() >= 0.95:
            kind = "numeric"
        elif parsed.notna().mean() >= 0.95:
            kind = "datetime"
        elif s.dropna().astype(str).str.lower().isin(["true","false","yes","no"]).mean() >= 0.95 if len(s.dropna()) else False:
            kind = "boolean"
        else:
            kind = "text/categorical"
        rows.append({
            "Column": str(col),
            "Storage dtype": str(s.dtype),
            "Inferred type": kind,
            "Missing %": round(float(s.isna().mean()*100),2),
            "Unique values": int(s.nunique(dropna=True)),
        })
    return pd.DataFrame(rows)

def deep_data_quality(df: pd.DataFrame) -> dict:
    if df is None:
        return {"score":0.0,"rows":0,"columns":0,"issues":["No dataframe supplied"],"fingerprint":None}
    rows, cols = len(df), len(df.columns)
    issues: List[str] = []
    missing_pct = float(df.isna().mean().mean()*100) if cols else 100.0
    duplicate_pct = float(duplicated_rows(df).mean()*100) if rows else 0.0
    if missing_pct > 0:
        issues.append(f"Missing cells: {missing_pct:.1f}%")
    if duplicate_pct > 0:
        issues.append(f"Duplicate rows: {duplicate_pct:.1f}%")
    if df.columns.duplicated().any():
        issues.append("Duplicate column names")
    for col in df.select_dtypes(include=np.number).columns:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(s) >= 8:
            q1, q3 = s.quantile(.25), s.quantile(.75)
            iqr = q3-q1
            if iqr > 0:
                out_pct = float(((s < q1-1.5*iqr) | (s > q3+1.5*iqr)).mean()*100)
                if out_pct > 1:
                    issues.append(f"Potential outliers in {col}: {out_pct:.1f}%")
    score = 100.0 - min(70.0, missing_pct*0.7) - min(20.0, duplicate_pct*0.5) - min(20.0, max(0,len(issues)-1)*3)
    return {
        "score": round(max(0,min(100,score)),1),
        "rows": rows, "columns": cols,
        "missing_pct": round(missing_pct,2),
        "duplicate_pct": round(duplicate_pct,2),
        "issues": issues,
        "fingerprint": dataframe_fingerprint(df),
    }

def validate_schema(df: pd.DataFrame, required: Sequence[str] = (),
                    unique: Sequence[str] = (), numeric_ranges: Mapping[str, Tuple[float,float]] | None = None) -> dict:
    errors: List[str] = []
    warnings: List[str] = []
    for c in required:
        if c not in df.columns:
            errors.append(f"Missing required column: {c}")
    for c in unique:
        if c in df.columns and df[c].duplicated(keep=False).any():
            errors.append(f"Uniqueness violation: {c}")
    for c, (lo, hi) in (numeric_ranges or {}).items():
        if c in df.columns:
            vals = pd.to_numeric(df[c], errors="coerce")
            bad = int(((vals < lo) | (vals > hi)).fillna(False).sum())
            if bad:
                errors.append(f"{bad} values outside {c} range [{lo}, {hi}]")
    q = deep_data_quality(df)
    warnings.extend(q["issues"])
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "quality": q,
        "types": infer_column_types(df).to_dict("records"),
    }

def validate_units(units: Mapping[str,str]) -> dict:
    unknown = {}
    dimensions = {}
    for name, unit in units.items():
        u = str(unit).strip().lower()
        dimensions[name] = UNIT_DIMENSIONS.get(u)
        if dimensions[name] is None:
            unknown[name] = unit
    return {"valid": not unknown, "unknown": unknown, "dimensions": dimensions}

def referential_integrity(left: pd.DataFrame, left_key: str, right: pd.DataFrame, right_key: str) -> dict:
    if left_key not in left.columns or right_key not in right.columns:
        return {"valid": False, "missing": None, "message": "Reference columns not found"}
    left_vals = set(left[left_key].dropna().astype(str))
    right_vals = set(right[right_key].dropna().astype(str))
    missing = sorted(left_vals-right_vals)
    return {"valid": not missing, "missing": missing[:100], "missing_count": len(missing)}

def upsert_relationships(rows: pd.DataFrame, username: str,
                         db_path: str = "enterprise_full_workspace.db") -> int:
    req = {"From","Relationship","To"}
    if not req.issubset(rows.columns):
        raise ValueError(f"Relationship table requires {sorted(req)}")
    ensure_excellence_db(db_path)
    count = 0
    with connect_records(db_path) as c:
        for r in rows.to_dict("records"):
            raw = f"{r['From']}|{r['Relationship']}|{r['To']}"
            rid = "REL-" + hashlib.sha256(raw.encode()).hexdigest()[:12].upper()
            c.execute(
                "INSERT OR REPLACE INTO digital_thread_links VALUES(?,?,?,?,?,?)",
                (rid, str(r["From"]), str(r["Relationship"]), str(r["To"]), username, _now()),
            )
            count += 1
        c.commit()
    audit_event(username, "digital_thread_relationship_upsert", {"count":count}, db_path)
    return count

def impact_analysis(entity_id: str, max_hops: int = 3,
                    db_path: str = "enterprise_full_workspace.db") -> pd.DataFrame:
    ensure_excellence_db(db_path)
    edges = pd.DataFrame()
    with connect_records(db_path) as c:
        edges = pd.read_sql('SELECT from_entity AS "From", relationship AS "Relationship", to_entity AS "To" FROM digital_thread_links', c)
    if edges.empty:
        return pd.DataFrame(columns=["Entity","Hops","Path"])
    frontier = [(entity_id,0,entity_id)]
    seen = {entity_id}
    out = []
    while frontier:
        node, hops, path = frontier.pop(0)
        if hops >= max_hops:
            continue
        next_edges = edges[edges["From"].eq(node)]
        for r in next_edges.itertuples(index=False):
            target = str(r.To)
            if target not in seen:
                seen.add(target)
                new_path = f"{path} → {r.Relationship} → {target}"
                out.append({"Entity":target,"Hops":hops+1,"Path":new_path})
                frontier.append((target,hops+1,new_path))
    return pd.DataFrame(out)

def read_schedule_orders(orders: pd.DataFrame) -> pd.DataFrame:
    """Check an order table and work out how long each order takes, in dispatch order.

    ``ProcessingMin`` is the run time for the whole order, whatever its quantity. A value in the
    optional ``MinutesPerUnit`` column replaces it with quantity x minutes per unit.
    """
    d = orders.dropna(how="all").copy()
    d["DueDate"] = pd.to_datetime(d["DueDate"], errors="coerce")
    for column, default in {"SetupMin": 0.0, "Priority": 0.0, "MinutesPerUnit": np.nan}.items():
        d[column] = pd.to_numeric(d[column], errors="coerce") if column in d.columns else default
    d["SetupMin"] = d["SetupMin"].fillna(0.0)
    d["Priority"] = d["Priority"].fillna(0.0)
    d["Qty"] = pd.to_numeric(d["Qty"], errors="coerce")
    d["ProcessingMin"] = (d["Qty"] * d["MinutesPerUnit"]).where(d["MinutesPerUnit"].notna(), pd.to_numeric(d["ProcessingMin"], errors="coerce"))
    for column, label in {"Qty": "a quantity", "ProcessingMin": "a processing time"}.items():
        bad = d.loc[~(np.isfinite(d[column]) & (d[column] > 0)), "Order"]
        if len(bad):
            raise ValueError(f"Enter {label} above zero for: {', '.join(map(str, bad))}.")
    if (d["SetupMin"] < 0).any():
        raise ValueError("Setup time cannot be negative.")
    return d.sort_values(["Priority", "DueDate"], ascending=[False, True], kind="stable").reset_index(drop=True)


SCHEDULE_COLUMNS = ["Order", "Product", "Qty", "Machine", "Start", "Finish", "DueDate", "ProcessingMin", "SetupMin", "LateMin", "OnTime"]


def constrained_schedule(orders: pd.DataFrame,
                         maintenance: pd.DataFrame | None = None,
                         labor: Mapping[str,float] | None = None,
                         materials: Mapping[str,float] | None = None,
                         setup_matrix: Mapping[Tuple[str,str],float] | None = None,
                         start_time: datetime | None = None) -> tuple[pd.DataFrame,dict]:
    """Dispatch orders by priority, then due date, within labor hours, material and maintenance limits.

    ``labor`` is the total labor hours available on each machine for this plan; each order uses its
    setup and processing time. The plan is feasible only if every order is scheduled and none is late.
    This is one dispatch sequence, not an optimum: another sequence may do better.
    """
    req = {"Order","Product","Qty","DueDate","ProcessingMin","Machine"}
    missing = req - set(orders.columns)
    if missing:
        raise ValueError(f"Scheduling requires {sorted(missing)}")
    d = read_schedule_orders(orders)
    d["MaterialReady"] = pd.to_datetime(d["MaterialReady"], errors="coerce") if "MaterialReady" in d.columns else pd.NaT
    maint = maintenance.copy() if maintenance is not None else pd.DataFrame(columns=["Machine","Start","End"])
    if not maint.empty:
        maint["Start"] = pd.to_datetime(maint["Start"], errors="coerce")
        maint["End"] = pd.to_datetime(maint["End"], errors="coerce")
    avail = {m: (start_time or datetime.now()) for m in d["Machine"].astype(str).unique()}
    previous_product: Dict[str,str] = {}
    material_remaining = {str(k): float(v) for k, v in (materials or {}).items()}
    labor_remaining = {str(k): float(v) for k, v in (labor or {}).items()}
    if not all(math.isfinite(v) and v >= 0 for v in [*material_remaining.values(), *labor_remaining.values()]):
        raise ValueError("Labor hours and available material must be numbers of zero or more.")
    rows = []
    blocked = []
    for r in d.itertuples(index=False):
        machine = str(r.Machine)
        ready = avail[machine]
        if pd.notna(r.MaterialReady):
            ready = max(ready, r.MaterialReady.to_pydatetime())
        qty = float(r.Qty)
        mat_available = material_remaining.get(str(r.Product), math.inf)
        if mat_available < qty:
            blocked.append({"Order":r.Order,"Reason":f"Material shortfall: need {qty:g}, available {mat_available:g}"})
            continue
        setup = float(r.SetupMin)
        prev = previous_product.get(machine)
        if setup_matrix and prev is not None:
            setup += float(setup_matrix.get((prev,str(r.Product)), setup_matrix.get((str(r.Product),prev),0)))
        finish = ready + timedelta(minutes=max(.1,float(r.ProcessingMin)+setup))
        # Push through maintenance windows until it does not overlap.
        changed = True
        while changed and not maint.empty:
            changed = False
            windows = maint[(maint["Machine"].astype(str)==machine)]
            for m in windows.itertuples(index=False):
                ms, me = m.Start, m.End
                if pd.isna(ms) or pd.isna(me):
                    continue
                if ready < me.to_pydatetime() and finish > ms.to_pydatetime():
                    ready = max(ready, me.to_pydatetime())
                    finish = ready + timedelta(minutes=max(.1,float(r.ProcessingMin)+setup))
                    changed = True
        hours = max(.1,float(r.ProcessingMin)+setup)/60
        hours_left = labor_remaining.get(machine, math.inf)
        if hours > hours_left + 1e-9:
            blocked.append({"Order":r.Order,"Reason":f"Labor shortfall on {machine}: need {hours:.2f} h, {hours_left:.2f} h left"})
            continue
        due = r.DueDate.to_pydatetime() if pd.notna(r.DueDate) else None
        late = max(0.0,(finish-due).total_seconds()/60) if due else None
        rows.append({
            "Order":r.Order,"Product":r.Product,"Qty":qty,"Machine":machine,
            "Start":ready,"Finish":finish,"DueDate":due,"ProcessingMin":float(r.ProcessingMin),"SetupMin":setup,
            "LateMin":round(late,2) if due else np.nan,"OnTime":late<=0 if due else None,
        })
        if machine in labor_remaining:
            labor_remaining[machine] = hours_left - hours
        avail[machine] = finish
        previous_product[machine] = str(r.Product)
        if str(r.Product) in material_remaining:
            material_remaining[str(r.Product)] -= qty
    out = pd.DataFrame(rows, columns=SCHEDULE_COLUMNS)
    late_orders = int((out["LateMin"] > 0).sum())
    dated = int(d["DueDate"].notna().sum())
    undated = [str(r.Order) for r in d.itertuples(index=False) if pd.isna(r.DueDate)]
    status = "INFEASIBLE_FOR_THIS_SEQUENCE" if blocked or late_orders else "ATTENTION_DUE_DATES_MISSING" if undated else "FEASIBLE"
    assumed = [f"no labor limit for {m}" for m in avail if labor and m not in labor_remaining]
    assumed += [f"no material limit for {p}" for p in sorted(set(d["Product"].astype(str))) if materials and p not in material_remaining]
    diagnostics = {
        "status": status,
        "scheduled_orders": len(out),
        "blocked_orders": len(blocked),
        "late_orders": late_orders,
        "blocked": blocked,
        "orders_without_due_date": undated,
        "total_late_min": float(out["LateMin"].sum()) if not out.empty else 0.0,
        # An order that could not be scheduled is not on time.
        "on_time_rate": float((out["LateMin"] == 0).sum()/dated*100) if dated else None,
        "capacity_feasible": not blocked,
        "due_dates_met": None if undated else not blocked and not late_orders,
        "feasible": status == "FEASIBLE",
        "labor_hours_left": labor_remaining,
        "method": "Highest priority first, then earliest due date. One dispatch sequence, not an optimised plan; another sequence may do better.",
        "assumptions": "Labor hours are the total for the plan. ProcessingMin is the time for the whole order." + (f" Not entered, so treated as unlimited: {'; '.join(assumed)}." if assumed else ""),
    }
    return out, diagnostics

def numeric_readings(values: Sequence[Any]) -> list[float]:
    """Return readings in the order given. Blank cells are skipped; text and infinities are refused."""
    entered = [v for v in list(values) if not (v is None or v is pd.NaT or (isinstance(v, float) and math.isnan(v)) or str(v).strip() == "")]
    numbers = pd.to_numeric(pd.Series(entered, dtype=object), errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(numbers).all():
        raise ValueError("Every reading must be a number.")
    if len(numbers) < 3:
        raise ValueError("Enter at least three readings.")
    if np.ptp(numbers) == 0:
        raise ValueError("All readings are the same, so there is no variation to work with. Check the gauge resolution.")
    return numbers.tolist()

def control_chart(data: Sequence[float], chart: str = "I-MR", sigma: float = 3.0) -> pd.DataFrame:
    """Individuals chart limits from the average moving range (MR-bar / 1.128), in time order."""
    if chart.upper() not in {"I-MR", "INDIVIDUALS"}:
        raise ValueError("Choose I-MR or Individuals for measurements, p or u for counts.")
    x = numeric_readings(data)
    if len(x) < 4:
        raise ValueError("At least four observations are required.")
    limits = analyze_spc_individuals(x)
    mean, sigma_i = limits["mean"], limits["estimated_within_sigma"]
    ucl, lcl = mean + sigma*sigma_i, mean - sigma*sigma_i
    result = pd.DataFrame({"Observation":np.arange(1,len(x)+1),"Value":x,"Z":(np.array(x)-mean)/sigma_i,"Center":mean,"UCL":ucl,"LCL":lcl})
    result["OutOfControl"] = (result["Value"]>ucl)|(result["Value"]<lcl)
    result["MovingRange"] = result["Value"].diff().abs()
    result["MR UCL"] = limits["moving_range_ucl"]
    result["MR OutOfControl"] = result["MovingRange"] > limits["moving_range_ucl"]
    return result

def proportion_chart(counts: Sequence[int], samples: Sequence[int], chart: str="p") -> pd.DataFrame:
    """p chart (share of units defective) or u chart (defects per unit) with limits for each sample size."""
    kind = chart.lower()
    if kind not in {"p", "u"}:
        raise ValueError("Choose a p chart or a u chart.")
    c = pd.to_numeric(pd.Series(list(counts), dtype=object), errors="coerce").to_numpy(dtype=float)
    n = pd.to_numeric(pd.Series(list(samples), dtype=object), errors="coerce").to_numpy(dtype=float)
    if len(c) != len(n):
        raise ValueError(f"Enter one sample size for each count: there are {len(c)} counts and {len(n)} sample sizes.")
    if len(c) < 2:
        raise ValueError("Enter at least two samples.")
    if not (np.isfinite(c).all() and (c >= 0).all() and (c == np.floor(c)).all()):
        raise ValueError("Counts must be whole numbers of zero or more.")
    if not (np.isfinite(n).all() and (n > 0).all()):
        raise ValueError("Every sample size must be above zero.")
    if kind == "p" and ((c > n).any() or (n != np.floor(n)).any()):
        raise ValueError("A p chart counts defective units, so each count must be no more than a whole-number sample size. Use a u chart for defects per unit.")
    rate = c/n
    center = float(c.sum()/n.sum())
    se = np.sqrt(center/n) if kind == "u" else np.sqrt(center*(1-center)/n)
    ucl, lcl = center + 3*se, np.maximum(0,center-3*se)
    if kind == "p":
        ucl = np.minimum(1, ucl)
    return pd.DataFrame({"Sample":np.arange(1,len(rate)+1),"Count":c,"Sample size":n,"Rate":rate,"Center":center,"UCL":ucl,"LCL":lcl,"OutOfControl":(rate>ucl)|(rate<lcl)})

def capability_extended(values: Sequence[float], lsl: float, usl: float, target: float | None=None, subgroup_size: int=1) -> dict:
    """Cp/Cpk from within-subgroup variation and Pp/Ppk from overall variation.

    Readings must be in time order. With ``subgroup_size`` 1 the within variation is the average
    moving range / 1.128; otherwise it is pooled over consecutive subgroups of that size.
    """
    lsl, usl = float(lsl), float(usl)
    if not (math.isfinite(lsl) and math.isfinite(usl) and usl > lsl):
        raise ValueError("The upper specification limit must be above the lower one.")
    x = numeric_readings(values)
    if int(subgroup_size) == 1:
        within = analyze_spc_individuals(x)["estimated_within_sigma"]
        basis = "average moving range / 1.128"
    else:
        within = analyze_process_capability(x, lsl, usl, subgroup_size=int(subgroup_size))["within_sigma"]
        basis = f"pooled within consecutive subgroups of {int(subgroup_size)}"
    mean, sd = float(np.mean(x)), float(np.std(x, ddof=1))
    cpu, cpl = (usl-mean)/(3*within), (mean-lsl)/(3*within)
    ppu, ppl = (usl-mean)/(3*sd), (mean-lsl)/(3*sd)
    # Z bench: the one-sided z value with the same total fraction outside both limits.
    outside = float(stats.norm.sf(3*ppu) + stats.norm.sf(3*ppl))
    out = {
        "Cp":(usl-lsl)/(6*within),"Cpk":min(cpu,cpl),"Pp":(usl-lsl)/(6*sd),"Ppk":min(ppu,ppl),
        "Mean":mean,"Std":sd,"Within Std":within,"Cpu":cpu,"Cpl":cpl,"Ppu":ppu,"Ppl":ppl,
        "Zbench":float(stats.norm.isf(outside)) if outside > 0 else 3*min(ppu,ppl),"Readings":len(x),
        "Method":f"Cp and Cpk use within-subgroup variation ({basis}). Pp, Ppk and Zbench use the overall standard deviation. All assume a stable process and normally distributed readings in time order.",
    }
    if target is not None:
        out["Target"] = float(target)
        out["Cpm"] = (usl-lsl)/(6*math.sqrt(sd**2+(mean-target)**2))
    return out

def gage_rr_extended(df: pd.DataFrame, part="Part", operator="Operator", value="Measurement") -> dict:
    """Crossed Gage R&R from a table of readings, one row per reading.

    ``%GRR`` and ``%Part`` are shares of study variation (standard deviations),
    the figures the AIAG 10% and 30% guidelines refer to. ``%Contribution`` is
    the share of variance, which is always a smaller number.
    """
    required = {part, operator, value}
    if not required.issubset(df.columns):
        raise ValueError(f"Gage R&R requires {sorted(required)}")
    study = df[[part, operator, value]].dropna(how="all")
    if study.empty:
        raise ValueError("No measurements were entered.")
    if study.isna().any().any() or pd.to_numeric(study[value], errors="coerce").isna().any():
        raise ValueError("Every row needs a part, an operator and a numeric reading; at least one is missing.")
    study = pd.DataFrame({
        "part": study[part].astype(str).str.strip(),
        "operator": study[operator].astype(str).str.strip(),
        "measurement": pd.to_numeric(study[value]),
    })
    study["trial"] = study.groupby(["part", "operator"]).cumcount() + 1
    result = analyze_crossed_gage_rr(study.to_dict("records"))
    percent = result["gage_rr_percent_study_variation"]
    if percent < 10:
        guidance = "Under 10%: generally considered acceptable."
    elif percent <= 30:
        guidance = "10% to 30%: may be acceptable, depending on the application, the gauge cost and the repair cost."
    else:
        guidance = "Over 30%: generally considered unacceptable. Improve the measurement system."
    return {
        "Repeatability SD": result["repeatability_sd"],
        "Reproducibility SD": result["reproducibility_sd"],
        "Part SD": result["part_to_part_sd"],
        "%GRR": percent,
        "%Part": 100 * result["part_to_part_sd"] / result["total_study_sd"],
        "%Contribution": result["gage_rr_percent_variance"],
        "%Part contribution": result["part_percent_variance"],
        "ndc": result["number_of_distinct_categories"],
        "Mean": float(study["measurement"].mean()),
        "Parts": result["part_count"],
        "Operators": result["operator_count"],
        "Trials": result["repeat_count"],
        "AIAG guideline": guidance,
        "Method": result["method"],
        "Notes": result["warnings"] + [result["warning"]],
    }

def doe_2level_effects(df: pd.DataFrame, response: str, factors: Sequence[str]) -> pd.DataFrame:
    if response not in df.columns or any(c not in df.columns for c in factors):
        raise ValueError("Response/factor columns not found.")
    d=df[[response,*factors]].copy()
    y=pd.to_numeric(d[response],errors="coerce")
    rows=[]
    for col in factors:
        x=pd.to_numeric(d[col],errors="coerce")
        hi=y[x>0].mean() if (x>0).any() else np.nan
        lo=y[x<0].mean() if (x<0).any() else np.nan
        rows.append({"Factor":col,"Effect":float(hi-lo) if pd.notna(hi) and pd.notna(lo) else np.nan})
    if len(factors) >= 2:
        for a,b in product(factors,factors):
            if a>=b: continue
            xa=pd.to_numeric(d[a],errors="coerce"); xb=pd.to_numeric(d[b],errors="coerce")
            contrast=y[(xa*xb)>0].mean()-y[(xa*xb)<0].mean()
            rows.append({"Factor":f"{a} × {b}","Effect":float(contrast)})
    return pd.DataFrame(rows).sort_values("Effect",key=lambda s:s.abs(),ascending=False)

def reliability_summary(times: Sequence[float], censor: Sequence[bool] | None=None) -> dict:
    """Two-parameter Weibull fit by maximum likelihood, with units that have not failed yet.

    ``censor[i]`` is True when unit i was still running at ``times[i]`` (right-censored). Each failure
    contributes the density and each running unit the probability of surviving to its time.
    """
    t = pd.to_numeric(pd.Series(list(times), dtype=object), errors="coerce").to_numpy(dtype=float)
    if not (np.isfinite(t).all() and (t > 0).all()):
        raise ValueError("Every time must be a number above zero.")
    flags = [False]*len(t) if censor is None else list(censor)
    if len(flags) != len(t):
        raise ValueError(f"Enter one running/failed flag for each time: there are {len(t)} times and {len(flags)} flags.")
    if any(pd.isna(f) or f not in (0, 1) for f in flags):
        raise ValueError("Mark every unit as failed or still running.")
    running = np.array([bool(f) for f in flags])
    failed = t[~running]
    if len(failed) < 3 or len(np.unique(failed)) < 2:
        raise ValueError(f"Enter at least three failures at two or more different times; there are {len(failed)}. Running units help the fit but cannot replace failures.")
    # Maximum likelihood: solve d(log L)/d(beta) = 0, with eta written in terms of beta.
    # The left side rises steadily with beta, so there is exactly one root.
    longest = t.max()
    z = t/longest
    log_z, mean_log_failed = np.log(z), float(np.log(failed/longest).mean())

    def score(beta: float) -> float:
        weight = z**beta
        return float(weight @ log_z/weight.sum()) - 1/beta - mean_log_failed

    low, high = 1.0, 1.0
    while score(low) > 0:
        low /= 2
    while score(high) < 0:
        high *= 2
    shape = float(brentq(score, low, high, xtol=1e-12)) if low < high else low
    scale = float(longest*((z**shape).sum()/len(failed))**(1/shape))
    b10, median = scale*(-math.log(.9))**(1/shape), scale*math.log(2)**(1/shape)
    notes = []
    if len(failed) < 10:
        notes.append(f"Only {len(failed)} failures: beta is uncertain and tends to be too high.")
    if b10 < failed.min():
        notes.append("B10 is earlier than the first failure, so it is an extrapolation.")
    return {"Beta":shape,"Eta":scale,"B10":float(b10),"Median Life":float(median),
            "MTTF":float(scale*math.exp(math.lgamma(1+1/shape))) if shape > 0.01 else None,
            "Failures":int(len(failed)),"Still running":int(running.sum()),
            "method":"Two-parameter Weibull, maximum likelihood, location fixed at zero. Units still running are right-censored.",
            "assumptions":"One failure mode, independent units, and running units that were not removed because they were about to fail.",
            "warning":" ".join(notes + ["This fit is not a maintenance guarantee."])}

def simulation_statistics(replication_df: pd.DataFrame, metric: str) -> dict:
    if metric not in replication_df.columns:
        raise ValueError(f"Metric not found: {metric}")
    x=pd.to_numeric(replication_df[metric],errors="coerce").dropna().astype(float)
    if len(x)<2:
        raise ValueError("At least two replications are required.")
    mean=float(x.mean()); sd=float(x.std(ddof=1)); se=sd/math.sqrt(len(x))
    tcrit=float(stats.t.ppf(.975,len(x)-1))
    return {"Replications":len(x),"Mean":mean,"Std Dev":sd,"SE":se,
            "CI95 Lower":mean-tcrit*se,"CI95 Upper":mean+tcrit*se,
            "Half Width":tcrit*se}

def warmup_diagnostic(series: Sequence[float], window: int = 10) -> dict:
    x=pd.to_numeric(pd.Series(series),errors="coerce").dropna().astype(float).reset_index(drop=True)
    if len(x)<window*2:
        return {"recommended_cutoff":0,"reason":"More observations required","stable":False}
    rolling=x.rolling(window).mean()
    tail=rolling.iloc[-window:].mean()
    candidates=[]
    for i in range(window,len(x)-window):
        local=rolling.iloc[i:i+window].mean()
        if abs(local-tail) <= max(abs(tail)*.02,1e-9):
            candidates.append(i)
    cutoff=int(candidates[0]) if candidates else int(len(x)*.1)
    return {"recommended_cutoff":cutoff,"tail_mean":float(tail),"stable":bool(candidates),"reason":"Rolling mean convergence diagnostic"}

def bbox_collision_check(layout: pd.DataFrame) -> pd.DataFrame:
    req={"Asset","X","Y","Length","Width"}
    if not req.issubset(layout.columns):
        raise ValueError(f"Layout requires {sorted(req)}")
    d=layout.copy()
    for c in ["X","Y","Length","Width"]:
        d[c]=pd.to_numeric(d[c],errors="coerce").fillna(0)
    rows=[]
    for i in range(len(d)):
        a=d.iloc[i]
        ax1, ax2 = a.X-a.Length/2, a.X+a.Length/2
        ay1, ay2 = a.Y-a.Width/2, a.Y+a.Width/2
        for j in range(i+1,len(d)):
            b=d.iloc[j]
            bx1, bx2 = b.X-b.Length/2, b.X+b.Length/2
            by1, by2 = b.Y-b.Width/2, b.Y+b.Width/2
            overlap=(ax1<bx2 and ax2>bx1 and ay1<by2 and ay2>by1)
            if overlap:
                rows.append({"Asset A":a.Asset,"Asset B":b.Asset,"Collision":True})
    return pd.DataFrame(rows, columns=["Asset A","Asset B","Collision"])

def flow_distance(layout: pd.DataFrame, sequence: Sequence[str]) -> dict:
    req={"Asset","X","Y"}
    if not req.issubset(layout.columns):
        raise ValueError(f"Layout requires {sorted(req)}")
    coords=layout.set_index("Asset")[["X","Y"]].apply(pd.to_numeric,errors="coerce")
    total=0.0; legs=[]
    for a,b in zip(sequence,sequence[1:]):
        if a not in coords.index or b not in coords.index:
            continue
        dx=float(coords.loc[b,"X"]-coords.loc[a,"X"]); dy=float(coords.loc[b,"Y"]-coords.loc[a,"Y"])
        dist=math.hypot(dx,dy); total += dist
        legs.append({"From":a,"To":b,"Distance":dist})
    return {"Total Distance":total,"Legs":pd.DataFrame(legs)}

def pareto_frontier_v2(df: pd.DataFrame, objectives: Sequence[str], minimize: Sequence[bool]) -> pd.DataFrame:
    keep,complete=pareto_mask(df[list(objectives)],minimize)
    front=df.loc[keep].reset_index(drop=True)
    front.attrs["incomplete_rows"]=int((~complete).sum())  # Rows with a missing objective are left out.
    return front

def robust_scenarios(base: Mapping[str,float], scenarios: pd.DataFrame, simulations: int=5000, seed: int=42) -> pd.DataFrame:
    rng=np.random.default_rng(seed)
    rows=[]
    for r in scenarios.to_dict("records"):
        demand_mean=float(r.get("Demand Mean",base.get("Demand Mean",1000)))
        demand_std=float(r.get("Demand Std",base.get("Demand Std",100)))
        capacity=float(r.get("Capacity",base.get("Capacity",1100)))
        disruption=float(r.get("Disruption Probability",base.get("Disruption Probability",0.05)))
        multiplier=float(r.get("Disruption Multiplier",base.get("Disruption Multiplier",0.6)))
        demand=np.maximum(0,rng.normal(demand_mean,max(demand_std,1e-9),simulations))
        shock=rng.random(simulations)<np.clip(disruption,0,1)
        cap=capacity*np.where(shock,multiplier,1.0)
        service=float(np.mean(demand<=cap))
        exposure=np.maximum(0,demand-cap)
        rows.append({"Scenario":r.get("Scenario","Unnamed"),"Service Probability":service,
                     "Stockout Probability":1-service,
                     "P95 Exposure":float(np.percentile(exposure,95)),
                     "Mean Exposure":float(np.mean(exposure))})
    return pd.DataFrame(rows)

def economics_sensitivity(initial_investment: float, cash_flows: Sequence[float],
                          discount_rates: Sequence[float], capex_multipliers: Sequence[float]) -> pd.DataFrame:
    rows=[]
    base=np.array(list(cash_flows),dtype=float)
    for rate in discount_rates:
        for mult in capex_multipliers:
            flows=np.r_[-abs(initial_investment)*float(mult),base]
            npv=float(sum(flows[t]/((1+float(rate))**t) for t in range(len(flows))))
            rows.append({"Discount Rate":rate,"CAPEX Multiplier":mult,"NPV":npv})
    return pd.DataFrame(rows)

def workforce_scenario(staff: int, minutes_per_shift: float, productive_pct: float,
                       absenteeism_pct: float, overtime_hours: float, wage_per_hour: float) -> dict:
    effective_staff=max(0,float(staff)*(1-float(absenteeism_pct)/100))
    productive_minutes=effective_staff*minutes_per_shift*float(productive_pct)/100
    overtime_minutes=effective_staff*float(overtime_hours)*60
    labor_cost=(effective_staff*minutes_per_shift/60 + effective_staff*float(overtime_hours))*float(wage_per_hour)
    return {"Effective Staff":effective_staff,"Productive Minutes":productive_minutes,
            "Overtime Minutes":overtime_minutes,"Estimated Labor Cost":labor_cost}

def sustainability_scenario(df: pd.DataFrame) -> dict:
    req={"Activity","Scope","Quantity","EmissionFactor"}
    if not req.issubset(df.columns):
        raise ValueError(f"Sustainability table requires {sorted(req)}")
    d=df.copy()
    d["Quantity"]=pd.to_numeric(d["Quantity"],errors="coerce").fillna(0)
    d["EmissionFactor"]=pd.to_numeric(d["EmissionFactor"],errors="coerce").fillna(0)
    d["tCO2e"]=d["Quantity"]*d["EmissionFactor"]/1000
    scope=d.groupby("Scope",dropna=False)["tCO2e"].sum().reset_index()
    total=float(d["tCO2e"].sum())
    return {"detail":d,"scope_summary":scope,"total_tCO2e":total}

def benchmark_gap(actual: pd.DataFrame, benchmark: pd.DataFrame) -> pd.DataFrame:
    req={"Metric","Actual"}
    if not req.issubset(actual.columns) or not {"Metric","Benchmark"}.issubset(benchmark.columns):
        raise ValueError("Actual needs Metric/Actual; benchmark needs Metric/Benchmark.")
    out=actual.merge(benchmark,on="Metric",how="left")
    out["Delta"]=pd.to_numeric(out["Actual"],errors="coerce")-pd.to_numeric(out["Benchmark"],errors="coerce")
    out["Gap %"]=out["Delta"]/pd.to_numeric(out["Benchmark"],errors="coerce").replace(0,np.nan)*100
    return out

def build_decision_card(title: str, module: str, metrics: Mapping[str,Any],
                       assumptions: Mapping[str,Any], uncertainty: Mapping[str,Any],
                       status: str="Proposed") -> dict:
    return {"title":title,"module":module,"metrics":dict(metrics),
            "assumptions":dict(assumptions),"uncertainty":dict(uncertainty),
            "status":status,"created_at":_now()}

def save_decision(card: dict, username: str, db_path: str="enterprise_full_workspace.db") -> str:
    ensure_excellence_db(db_path)
    raw=json.dumps(card,sort_keys=True,default=str)
    did="DEC-"+hashlib.sha256(raw.encode()).hexdigest()[:12].upper()
    with connect_records(db_path) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS platform_decisions(
            decision_id TEXT PRIMARY KEY,title TEXT,module TEXT,metrics_json TEXT,
            assumptions_json TEXT,uncertainty_json TEXT,created_by TEXT,created_at TEXT,status TEXT)""")
        c.execute("INSERT OR REPLACE INTO platform_decisions VALUES(?,?,?,?,?,?,?,?,?)",
                  (did,card["title"],card["module"],json.dumps(card["metrics"],default=str),
                   json.dumps(card["assumptions"],default=str),json.dumps(card["uncertainty"],default=str),
                   username,card["created_at"],card["status"]))
        c.commit()
    audit_event(username,"decision_created",{"decision_id":did,"module":card["module"]},db_path)
    return did

def record_approval(decision_id: str, actor: str, action: str, note: str="",
                    db_path: str="enterprise_full_workspace.db") -> ApprovalState:
    allowed={"Proposed","Approved","Rejected","Needs Revision"}
    action=str(action)
    if action not in allowed:
        raise ValueError(f"Action must be one of {sorted(allowed)}")
    ensure_excellence_db(db_path)
    with connect_records(db_path) as c:
        aid="APR-"+hashlib.sha256(f"{decision_id}|{actor}|{_now()}".encode()).hexdigest()[:12].upper()
        c.execute("INSERT INTO decision_approvals VALUES(?,?,?,?,?,?)",
                  (aid,decision_id,actor,action,note,_now()))
        c.execute("UPDATE platform_decisions SET status=? WHERE decision_id=?",(action,decision_id))
        c.commit()
    audit_event(actor,"decision_approval",{"decision_id":decision_id,"action":action},db_path)
    return ApprovalState(action,actor,_now(),note)

def permission_check(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role,set())

def connector_validation(name: str, system_type: str, endpoint: str) -> dict:
    stype=_norm(system_type)
    ep=str(endpoint or "").strip()
    errors=[]; warnings=[]
    if not name.strip():
        errors.append("Connector name is required.")
    if not ep and stype not in {"sql","local db","sqlite"}:
        errors.append("Endpoint is required for network connectors.")
    if stype in {"mqtt","opc ua","opc-ua"} and ep and not (ep.startswith("mqtt://") or ep.startswith("mqtts://") or ep.startswith("opc.tcp://")):
        warnings.append("Endpoint scheme does not match the selected protocol.")
    if stype in {"rest","sap","oracle","wms","api"} and ep and not ep.startswith(("http://","https://")):
        warnings.append("REST-style connectors normally use http:// or https://.")
    if stype=="sql" and ep and not any(x in ep.lower() for x in ("sqlite","postgres","mysql","sqlserver")):
        warnings.append("SQL endpoint is syntactically accepted but its dialect should be confirmed.")
    return {"valid":not errors,"errors":errors,"warnings":warnings,"credential_handling":"Session/environment secrets only; never log secret values."}

def copilot_execution_plan(prompt: str) -> dict:
    p=str(prompt or "").lower()
    steps=[]
    def add(key,title,reason,approval=True):
        steps.append({"id":f"S{len(steps)+1}","tool":key,"title":title,"reason":reason,"requires_approval":approval})
    if any(x in p for x in ["import","upload","excel","csv","clean"]):
        add("data.validate","Validate / clean source data","Normalize input and surface data-quality issues before analysis.")
    if any(x in p for x in ["forecast","demand","predict"]):
        add("forecast.ml","Forecast demand","Build a grounded forecast from selected historical and external-driver columns.")
    if any(x in p for x in ["schedule","aps","production"]):
        add("planning.aps","Build constrained production schedule","Respect machine, material, labor, maintenance and setup constraints.")
    if any(x in p for x in ["inventory","safety stock","meio"]):
        add("inventory.optimize","Analyze inventory policy","Evaluate service, stock exposure and inventory trade-offs.")
    if any(x in p for x in ["simulation","monte carlo","risk","disruption"]):
        add("risk.simulate","Run uncertainty / simulation analysis","Quantify ranges and probabilities rather than a single deterministic result.")
    if any(x in p for x in ["optimize","optimization","pareto","cost"]):
        add("optimization.multiobjective","Compare constrained alternatives","Expose objective trade-offs and the Pareto frontier.")
    if any(x in p for x in ["carbon","sustainability","emission","lca"]):
        add("sustainability.lca","Calculate sustainability impacts","Track scope/lifecycle impacts alongside operational metrics.")
    if any(x in p for x in ["report","executive","board","presentation"]):
        add("report.executive","Prepare executive reporting package","Assemble reproducible tables, charts, assumptions and model metadata.")
    if not steps:
        add("analysis.explain","Inspect request and map relevant modules","Build a read-only execution plan before changing data.",False)
    return {"prompt":prompt,"steps":steps,"approval_required":any(s["requires_approval"] for s in steps),
            "guardrail":"No write/execute action should occur until the user approves the proposed plan."}

def model_version(existing_versions: Sequence[str]) -> str:
    nums=[]
    for v in existing_versions:
        m=re.fullmatch(r"(\d+)\.(\d+)\.(\d+)",str(v))
        if m: nums.append(tuple(map(int,m.groups())))
    if not nums: return "1.0.0"
    a,b,c=max(nums)
    return f"{a}.{b}.{c+1}"

def reproducibility_manifest(module: str, inputs: Mapping[str,Any],
                             parameters: Mapping[str,Any], result: Any) -> dict:
    payload={"module":module,"inputs":dict(inputs),"parameters":dict(parameters),
             "result":result,"timestamp":_now()}
    raw=json.dumps(payload,sort_keys=True,default=str).encode()
    return {**payload,"manifest_sha256":hashlib.sha256(raw).hexdigest()}

def result_health(df: pd.DataFrame, feasible: bool, solver_status: str,
                  uncertainty: str, assumptions_complete: bool=True) -> dict:
    q=deep_data_quality(df)
    return {
        "Data Quality":q["score"],
        "Feasibility":"Pass" if feasible else "Fail",
        "Solver Status":solver_status,
        "Uncertainty":uncertainty,
        "Assumptions":"Complete" if assumptions_complete else "Incomplete",
        "Reproducibility":"Ready",
        "Issues":q["issues"],
    }

def export_manifest_tables(module: str, tables: Sequence[Tuple[str,pd.DataFrame]],
                           actor: str) -> pd.DataFrame:
    rows=[]
    for label,df in tables:
        rows.append({
            "Artifact":label,
            "Rows":len(df),
            "Columns":len(df.columns),
            "Fingerprint":dataframe_fingerprint(df),
            "Actor":actor,
            "Generated At":_now(),
        })
    return pd.DataFrame(rows)
