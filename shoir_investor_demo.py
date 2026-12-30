"""Investor-grade Industrial Control Center demo.

This module deliberately keeps the incubator story in one place:
Plant Risk -> Digital Thread -> Predictive Maintenance -> Simulation
-> Multi-Objective Optimization -> Decision -> ROI -> Simulated outcome.

The scenario is synthetic/demo data. It is designed to demonstrate workflow,
evidence traceability and business impact without pretending that live plant
data exists when it does not.
"""
from __future__ import annotations

import hashlib
import math
import time
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import shoir_notices

from shoir_enterprise_layer import (
    build_control_tower_health,
    save_twin_snapshot,
    save_twin_scenario,
    twin_what_if,
    twin_replay,
)
from shoir_optimization import pareto_weight_sweep
from shoir_enterprise_services import record_workspace_artifact


DEMO_KEY = "investor_control_center"
STAGES = [
    ("risk", "🚨", "Plant Risk"),
    ("thread", "🧬", "Digital Thread"),
    ("maintenance", "🛠️", "Predictive Maintenance"),
    ("simulation", "🧪", "Simulation"),
    ("optimization", "⚖️", "Optimization"),
    ("decision", "🎯", "Decision"),
    ("impact", "💰", "ROI / Impact"),
    ("verification", "🔎", "Simulated Outcome"),
]
# The cost, actions and benefits of the demo story belong to this plan, whatever the optimizer picks.
DEMO_PLAN = "Preventive Rescue"
SERVICE_TARGET_PCT = 95.0


def _state(key: str, default: Any = None) -> Any:
    return st.session_state.get(f"{DEMO_KEY}_{key}", default)


def _set(key: str, value: Any) -> None:
    st.session_state[f"{DEMO_KEY}_{key}"] = value


def _default_inputs() -> dict[str, float]:
    return {
        "production_oee": 76.0,
        "quality_yield": 96.2,
        "maintenance_risk": 90.0,
        "inventory_cover": 1.4,
        "order_protection": 86.0,
        "demand_multiplier": 1.0,
        "energy_kwh_unit": 1.48,
        "scrap_pct": 3.8,
        "maintenance_backlog_h": 42.0,
        "supplier_delay_h": 18.0,
        "overtime_sar": 86000.0,
    }


def _plant_from_inputs(values: dict[str, float]) -> pd.DataFrame:
    production = float(values["production_oee"])
    quality = float(values["quality_yield"])
    maintenance = float(values["maintenance_risk"])
    inventory = float(values["inventory_cover"])
    order = float(values["order_protection"])
    energy = float(values["energy_kwh_unit"])
    scrap = float(values.get("scrap_pct", 3.8))
    backlog = float(values.get("maintenance_backlog_h", 42.0))
    supplier_delay = float(values.get("supplier_delay_h", 18.0))

    quality_health = float(np.clip(100.0 - scrap * 12.0, 25.0, 100.0))
    inventory_health = float(np.clip(inventory / 5.0 * 100.0, 20.0, 100.0))
    energy_health = float(np.clip(100.0 - max(0.0, energy - 1.0) * 120.0, 25.0, 100.0))
    workforce_health = float(np.clip(100.0 - backlog * 1.2, 25.0, 100.0))
    supply_health = float(np.clip(100.0 - supplier_delay * 2.0, 20.0, 100.0))
    rows = [
        ["Production", round(production, 1), "Attention" if production < 88 else "Healthy", "Line 2 OEE", f"{production:.0f}% OEE"],
        ["Supply", round(supply_health, 1), "At Risk" if supply_health < 70 else "Healthy", "Supplier delay", f"{supplier_delay:.0f} h late"],
        ["Quality", round(quality_health, 1), "Critical" if scrap >= 4.0 else "Review", "Scrap rate", f"+{scrap:.1f}%"],
        ["Maintenance", round(100.0 - maintenance * 0.18, 1), "Critical" if maintenance >= 75 else ("Review" if maintenance >= 50 else "Healthy"), "Compressor C-204", f"{maintenance:.0f}% risk"],
        ["Inventory", round(inventory_health, 1), "At Risk" if inventory < 2 else "Review", "Motor bearings", f"{inventory:.1f} days cover"],
        ["Workforce", round(workforce_health, 1), "At Risk" if backlog >= 30 else "Healthy", "Maintenance backlog", f"{backlog:.0f} h"],
        ["Energy", round(energy_health, 1), "At Risk" if energy > 1.40 else "Healthy", "Specific energy", f"{energy:.2f} kWh/unit"],
        ["Customer Order", round(order, 1), "At Risk" if order < 90 else "Protected", "72h order", f"{order:.0f}% protected"],
    ]
    return pd.DataFrame(rows, columns=["Area", "Health %", "Status", "Primary Signal", "KPI"])


def _ensure_defaults() -> None:
    if _state("started") is None:
        _set("started", False)
    if _state("completed") is None:
        _set("completed", [])
    if _state("inputs") is None:
        _set("inputs", _default_inputs())
    if _state("plant") is None:
        _set("plant", _plant_from_inputs(_state("inputs")))


def _reset_flow_only() -> None:
    for key in ("started", "completed", "risk", "thread", "tower", "maintenance",
                "simulation", "optimization", "decision", "impact", "verification",
                "rescue_case", "decision_persisted", "twin_persistence_warning", "decision_persistence_warning", "optimization_warning", "simulation_chart_warning"):
        st.session_state.pop(f"{DEMO_KEY}_{key}", None)
    for key in list(st.session_state.keys()):
        if str(key).startswith(f"{DEMO_KEY}_input_"):
            st.session_state.pop(key, None)
    _set("started", False)
    _set("completed", [])


def _apply_inputs(values: dict[str, float], username: str, preset_name: str = "") -> None:
    _set("inputs", {k: float(v) for k, v in values.items()})
    _set("active_preset", str(preset_name or ""))
    _set("plant", _plant_from_inputs(_state("inputs")))
    _reset_flow_only()
    _set("active_preset", str(preset_name or ""))
    try:
        save_twin_scenario(
            username,
            "Investor Demo · Custom Plant State",
            _state("inputs"),
            parent_name="Live",
            notes="User-adjusted synthetic demo assumptions.",
        )
    except Exception:
        pass


def _preset(name: str) -> dict[str, float]:
    base = _default_inputs()
    presets = {
        "Compressor deterioration": {
            **base,
            "production_oee": 76.0,
            "maintenance_risk": 90.0,
            "inventory_cover": 1.4,
            "order_protection": 86.0,
            "energy_kwh_unit": 1.48,
        },
        "Demand surge": {
            **base,
            "production_oee": 84.0,
            "quality_yield": 96.0,
            "maintenance_risk": 68.0,
            "inventory_cover": 2.0,
            "order_protection": 78.0,
            "demand_multiplier": 1.20,
            "energy_kwh_unit": 1.36,
        },
        "Flagship 72-hour crisis": {
            **base,
            "production_oee": 76.0,
            "quality_yield": 96.2,
            "maintenance_risk": 90.0,
            "inventory_cover": 1.4,
            "order_protection": 86.0,
            "demand_multiplier": 1.0,
            "energy_kwh_unit": 1.48,
            "scrap_pct": 3.8,
            "maintenance_backlog_h": 42.0,
            "supplier_delay_h": 18.0,
            "overtime_sar": 86000.0,
        },
        "Stable recovery": {
            **base,
            "production_oee": 93.0,
            "quality_yield": 98.2,
            "maintenance_risk": 24.0,
            "inventory_cover": 4.5,
            "order_protection": 98.0,
            "demand_multiplier": 1.00,
            "energy_kwh_unit": 1.16,
        },
    }
    return presets.get(name, base)


def _mark(stage: str) -> None:
    completed = list(_state("completed", []))
    if stage not in completed:
        completed.append(stage)
        _set("completed", completed)


def _is_done(stage: str) -> bool:
    return stage in _state("completed", [])


def _reset() -> None:
    prefix = f"{DEMO_KEY}_"
    for key in list(st.session_state.keys()):
        if str(key).startswith(prefix):
            st.session_state.pop(key, None)


def _pretty_number(value: float, digits: int = 0) -> str:
    return f"{float(value):,.{digits}f}"


def _format_sar(value: float) -> str:
    return f"SAR {_pretty_number(value)}"


def _risk_analysis(inputs: dict[str, float] | None = None) -> pd.DataFrame:
    v = inputs or _state("inputs", _default_inputs())
    production_risk = float(np.clip(100.0 - v["production_oee"], 5.0, 95.0))
    inventory_risk = float(np.clip(75.0 - v["inventory_cover"] * 8.0, 10.0, 90.0))
    quality_risk = float(np.clip((100.0 - v["quality_yield"]) * 14.0 + v.get("scrap_pct", 0.0) * 2.0, 5.0, 90.0))
    supply_risk = float(np.clip(v.get("supplier_delay_h", 0.0) * 2.2, 5.0, 95.0))
    workforce_risk = float(np.clip(v.get("maintenance_backlog_h", 0.0) * 1.5, 5.0, 95.0))
    energy_risk = float(np.clip(max(0.0, v.get("energy_kwh_unit", 1.2) - 1.15) * 55.0, 5.0, 90.0))
    return pd.DataFrame(
        [
            ["C-204", "Compressor", round(v["maintenance_risk"], 1), "Vibration + temperature trend", "Critical" if v["maintenance_risk"] >= 75 else "Medium", "Maintenance"],
            ["LINE-02", "Production line", round(production_risk, 1), "OEE deterioration + stops", "High" if production_risk >= 20 else "Medium", "Production"],
            ["INV-MTR", "Bearing stock", round(inventory_risk, 1), "Low critical-spares cover", "High" if inventory_risk >= 60 else "Medium", "Inventory"],
            ["Q-07", "Quality signal", round(quality_risk, 1), "Scrap / process drift", "High" if quality_risk >= 35 else "Medium", "Quality"],
            ["SUP-18", "Supplier delivery", round(supply_risk, 1), "Late critical-part delivery", "High" if supply_risk >= 40 else "Medium", "Supply"],
            ["MW-BACKLOG", "Maintenance workforce", round(workforce_risk, 1), "Maintenance backlog", "High" if workforce_risk >= 40 else "Medium", "Workforce"],
            ["COMP-ENERGY", "Energy signal", round(energy_risk, 1), "Compressor loading / energy", "High" if energy_risk >= 30 else "Medium", "Energy"],
        ],
        columns=["Asset", "Type", "Risk %", "Evidence", "Severity", "Domain"],
    )


def _twin_frame() -> pd.DataFrame:
    v = _state("inputs", _default_inputs())
    return pd.DataFrame(
        [
            ["FAC-RYD-01", "Facility", "Al Noor Advanced Manufacturing", "Operational"],
            ["LINE-01", "Process", "Assembly Line 1", "Healthy"],
            ["LINE-02", "Process", "Assembly Line 2", f"OEE {v['production_oee']:.0f}% · At Risk"],
            ["LINE-03", "Process", "Assembly Line 3", "Available for re-sequencing"],
            ["C-204", "Asset", "Main Air Compressor", f"{v['maintenance_risk']:.0f}% maintenance risk"],
            ["WO-4821", "Order", "Customer Order · 72h horizon", f"{v['order_protection']:.0f}% protected"],
            ["MAT-BRG-08", "Material", "Motor Bearing", f"{v['inventory_cover']:.1f} days cover"],
            ["Q-07", "Quality", "Seal inspection characteristic", f"Scrap +{v.get('scrap_pct', 3.8):.1f}%"],
            ["SUP-18", "Supplier", "Critical component supplier", f"{v.get('supplier_delay_h', 18.0):.0f} h late"],
            ["MW-BACKLOG", "Workforce", "Maintenance team", f"{v.get('maintenance_backlog_h', 42.0):.0f} h backlog"],
            ["ENERGY-01", "Energy", "Compressor energy signal", f"{v.get('energy_kwh_unit', 1.48):.2f} kWh/unit"],
            ["OUT-72H", "Outcome", "Customer delivery outcome", "Tracking"],
        ],
        columns=["ID", "Type", "Name", "State"],
    )


def _thread_figure() -> go.Figure:
    labels = [
        "Facility", "Line 2", "Compressor C-204", "Bearing Material",
        "72h Order", "Quality Signal", "Supplier", "Workforce",
        "Energy", "Production Plan", "Decision", "Simulated Outcome"
    ]
    source = [0, 1, 2, 3, 4, 5, 6, 7, 2, 1, 9]
    target = [1, 2, 10, 2, 10, 10, 4, 10, 8, 9, 11]
    value = [3, 4, 5, 2, 6, 3, 2, 2, 2, 4, 6]
    fig = go.Figure(
        go.Sankey(
            arrangement="snap",
            node=dict(label=labels, pad=18, thickness=18),
            link=dict(source=source, target=target, value=value),
        )
    )
    fig.update_layout(
        title="Digital Thread · Asset → Process → Order → Decision → Outcome",
        height=360,
        margin=dict(l=10, r=10, t=50, b=10),
    )
    return fig



def _rescue_case(inputs: dict[str, float] | None = None) -> dict[str, Any]:
    """Return the repeatable flagship case study and intervention impact."""
    v = inputs or _state("inputs", _default_inputs())
    flagship = str(_state("active_preset", "")) == "Flagship 72-hour crisis"
    if flagship:
        baseline = {
            "Customer delivery": "AT RISK",
            "Production shortfall %": 9.4,
            "Unplanned downtime h": 14.2,
            "Scrap change %": 3.8,
            "Overtime SAR": 86000.0,
            "Energy change %": 8.1,
            "Financial exposure SAR": 1520000.0,
        }
        intervention = {
            "Customer delivery": "PROTECTED",
            "Production shortfall %": 0.8,
            "Unplanned downtime h": 3.1,
            "Scrap change %": 0.9,
            "Overtime SAR": 29000.0,
            "Energy change %": 2.4,
            "Financial exposure SAR": 210000.0,
        }
    else:
        severity = float(np.clip((100.0 - v["production_oee"]) / 24.0 + v["maintenance_risk"] / 120.0, 0.5, 2.0))
        baseline = {
            "Customer delivery": "AT RISK" if v["order_protection"] < 90 else "PROTECTED",
            "Production shortfall %": round(5.0 * severity, 1),
            "Unplanned downtime h": round(7.1 * severity, 1),
            "Scrap change %": round(v.get("scrap_pct", 2.5), 1),
            "Overtime SAR": round(v.get("overtime_sar", 60000.0), 0),
            "Energy change %": round(max(0.0, (v["energy_kwh_unit"] - 1.20) * 28.0), 1),
            "Financial exposure SAR": round(850000.0 * severity, 0),
        }
        baseline["Customer delivery"] = "AT RISK" if baseline["Production shortfall %"] > 5 else baseline["Customer delivery"]
        intervention = {
            "Customer delivery": "PROTECTED",
            "Production shortfall %": round(max(0.4, baseline["Production shortfall %"] * 0.16), 1),
            "Unplanned downtime h": round(max(2.4, baseline["Unplanned downtime h"] * 0.22), 1),
            "Scrap change %": round(max(0.4, baseline["Scrap change %"] * 0.24), 1),
            "Overtime SAR": round(max(20000.0, baseline["Overtime SAR"] * 0.34), 0),
            "Energy change %": round(max(1.2, baseline["Energy change %"] * 0.30), 1),
            "Financial exposure SAR": round(baseline["Financial exposure SAR"] * 0.14, 0),
        }
    return {
        "baseline": baseline,
        "intervention": intervention,
        "intervention_cost": 152000.0,
        "avoided_exposure": max(0.0, baseline["Financial exposure SAR"] - intervention["Financial exposure SAR"]),
        "action_plan": [
            "Move maintenance into the next planned micro-window",
            "Reallocate two technicians to C-204",
            "Reserve critical bearing inventory",
            "Re-sequence production across Lines 2 and 3",
            "Shift selected jobs to Line 3",
            "Adjust compressor operating parameters",
            "Increase temporary quality inspection",
            "Recalculate the 72-hour production schedule",
            "Monitor C-204 and the order continuously",
        ],
    }


def _predictive_maintenance(inputs: dict[str, float] | None = None) -> pd.DataFrame:
    v = inputs or _state("inputs", _default_inputs())
    hours = np.arange(0, 72, 6)
    rng = np.random.default_rng(20261004)
    rows = []
    for asset, start, slope in [
        ("C-204", float(v["maintenance_risk"]) * 0.56, 0.49),
        ("LINE-02", float(100.0 - v["production_oee"]) + 18.0, 0.30),
        ("MTR-117", max(10.0, float(75.0 - v["inventory_cover"] * 10.0)), 0.16),
    ]:
        noise = rng.normal(0, 1.2, len(hours))
        risk = np.clip(start + slope * hours, 0, 99) + noise
        for h, r in zip(hours, risk):
            rows.append([asset, int(h), float(np.clip(r, 0, 99))])
    return pd.DataFrame(rows, columns=["Asset", "Hour", "Risk %"])


def _simulation(inputs: dict[str, float] | None = None, seed: int = 20261004) -> Dict[str, Any]:
    v = inputs or _state("inputs", _default_inputs())
    rng = np.random.default_rng(seed)
    reps = 1500
    horizon = 72
    demand = 9000.0 * float(v["demand_multiplier"])
    capacity = 130.0
    baseline_availability = float(np.clip(v["production_oee"] / 100.0, 0.55, 0.99))
    intervention_availability = float(np.clip(
        baseline_availability + 0.06 + (v["maintenance_risk"] / 100.0) * 0.05, 0.60, 0.995
    ))
    baseline_quality = float(np.clip(v["quality_yield"] / 100.0, 0.80, 0.999))
    intervention_quality = float(np.clip(baseline_quality + 0.015, 0.82, 0.999))
    scenarios = {
        "Baseline": {"availability": baseline_availability, "quality": baseline_quality, "energy": float(v["energy_kwh_unit"])},
        "Intervention": {"availability": intervention_availability, "quality": intervention_quality, "energy": max(0.85, float(v["energy_kwh_unit"]) - 0.08)},
    }
    summary = []
    samples = {}
    for name, p in scenarios.items():
        hourly = np.clip(
            rng.normal(p["availability"], 0.035, (reps, horizon)), 0.55, 0.995
        )
        gross = hourly.sum(axis=1) * capacity
        output = gross * p["quality"]
        downtime = horizon * (1.0 - hourly.mean(axis=1))
        otif = np.clip(output / demand * 100.0, 0, 100)
        energy = output * p["energy"]
        summary.append(
            [
                name,
                float(np.mean(output)),
                float(np.percentile(output, 10)),
                float(np.percentile(output, 90)),
                float(np.mean(otif)),
                float(np.mean(downtime)),
                float(np.mean(energy)),
            ]
        )
        samples[name] = output

    result = pd.DataFrame(
        summary,
        columns=[
            "Scenario", "Throughput", "P10 Throughput", "P90 Throughput",
            "OTIF %", "Downtime h", "Energy kWh",
        ],
    )
    return {"summary": result, "samples": samples, "reps": reps, "horizon": horizon}


def _optimization(inputs: dict[str, float] | None = None) -> Dict[str, Any]:
    v = inputs or _state("inputs", _default_inputs())
    sim = _state("simulation")
    if sim is not None:
        base_otif = float(sim["summary"].loc[sim["summary"]["Scenario"].eq("Baseline"), "OTIF %"].iloc[0])
    else:
        base_otif = float(np.clip(v["order_protection"], 50.0, 99.0))
    base_risk = float(v["maintenance_risk"])
    alternatives = pd.DataFrame(
        [
            ["Do Nothing", 0, 1190, base_risk, round(base_otif, 1), "No intervention"],
            ["Preventive Rescue", 152000, 1120, max(8.0, base_risk - 28.0), min(99.0, base_otif + 7.0), "Inspect C-204 + stage bearing kit"],
            ["Reroute + Rescue", 167000, 1180, max(6.0, base_risk - 34.0), min(99.0, base_otif + 9.0), "Rescue + order reroute"],
            ["Capacity Expansion", 210000, 1220, max(5.0, base_risk - 24.0), min(99.0, base_otif + 11.0), "Add temporary capacity"],
        ],
        columns=["Alternative", "Cost SAR", "Carbon kg", "Risk", "Service %", "Intervention"],
    )
    feasible = alternatives[alternatives["Service %"] >= SERVICE_TARGET_PCT].copy()
    if feasible.empty:
        feasible = alternatives.sort_values("Service %", ascending=False).head(1).copy()
    # The optimization layer is intentionally fail-safe: a numerical/solver/
    # pandas edge case must never prevent the rest of the investor flow from
    # rendering the already-computed risk and simulation evidence.
    try:
        scored = pareto_weight_sweep(
            feasible,
            ["Cost SAR", "Risk", "Carbon kg"],
            weights=[0.45, 0.35, 0.20],
            minimize=[True, True, True],
        )
        if scored.empty:
            raise ValueError("Optimization returned no candidate alternatives.")
        choice = scored.iloc[0].to_dict()
    except Exception as exc:
        _set("optimization_warning", f"{type(exc).__name__}: {exc}")
        scored = feasible.copy()
        if scored.empty:
            scored = alternatives.head(1).copy()
        cost = pd.to_numeric(scored["Cost SAR"], errors="coerce").fillna(0.0)
        risk = pd.to_numeric(scored["Risk"], errors="coerce").fillna(100.0)
        carbon = pd.to_numeric(scored["Carbon kg"], errors="coerce").fillna(999999.0)
        scored["Composite Score"] = (
            0.45 * cost.rank(pct=True, method="min")
            + 0.35 * risk.rank(pct=True, method="min")
            + 0.20 * carbon.rank(pct=True, method="min")
        )
        scored["Pareto Candidate"] = True
        scored = scored.sort_values(["Composite Score", "Service %"], ascending=[True, False]).reset_index(drop=True)
        choice = scored.iloc[0].to_dict()
    return {"alternatives": alternatives, "scored": scored, "choice": choice}


def _decision() -> Dict[str, Any]:
    opt = _state("optimization")
    choice = opt["choice"]
    sim = _state("simulation")
    summary = sim["summary"]
    base = summary.loc[summary["Scenario"].eq("Baseline")].iloc[0]
    inter = summary.loc[summary["Scenario"].eq("Intervention")].iloc[0]
    rescue = _state("rescue_case", _rescue_case())
    decision = {
        "title": "72-Hour Factory Rescue",
        "recommendation": DEMO_PLAN,
        "recommendation_basis": "Scripted demo plan",
        "optimizer_choice": str(choice["Alternative"]),
        "why": "Protect the customer order while reducing maintenance risk, quality loss, overtime and energy exposure without buying permanent capacity.",
        "baseline_otif": float(base["OTIF %"]),
        "expected_otif": float(inter["OTIF %"]),
        "baseline_downtime": float(rescue["baseline"]["Unplanned downtime h"]),
        "expected_downtime": float(rescue["intervention"]["Unplanned downtime h"]),
        "expected_throughput": float(inter["Throughput"]),
        "intervention_cost": float(rescue["intervention_cost"]),
        "risk_before": float(_state("inputs", _default_inputs())["maintenance_risk"]),
        "risk_after": max(8.0, float(_state("inputs", _default_inputs())["maintenance_risk"]) - 28.0),
        "rescue_case": rescue,
    }
    return decision


def _impact(decision: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """The modelled value of the demo plan. The exposure, the cost and the benefit are set by the scenario script.

    ROI is the net value as a share of the cost, so with no cost there is none: it is ``None``, not a ratio on an invented 1.
    No time saving is held here. Nobody has measured one, and the screen asks the visitor for their own two times.
    """
    rescue = decision.get("rescue_case") or _rescue_case()
    baseline_exposure = float(rescue["baseline"]["Financial exposure SAR"])
    avoided_exposure = float(rescue["avoided_exposure"])
    intervention_cost = float(rescue["intervention_cost"])
    net_value = avoided_exposure - intervention_cost
    roi = net_value / intervention_cost * 100.0 if intervention_cost > 0 else None
    return {
        "baseline_exposure": baseline_exposure,
        "avoided_exposure": avoided_exposure,
        "net_value": net_value,
        "roi": roi,
    }


def _time_difference(manual_hours: Any, platform_minutes: Any) -> Optional[Dict[str, float]]:
    """The time between two times that the visitor typed in, or ``None`` until both are usable.

    Worked by hand: 2.0 h is 120 min, so 30 min on the platform leaves 90 min, which is 1.5 h and 90 / 120 = 75% of the
    analyst's time. A time that is missing, zero, negative or not finite gives ``None`` and never zero: a missing time is not
    a short one.
    """
    try:
        manual_min = float(manual_hours) * 60.0
        platform_min = float(platform_minutes)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(manual_min) and math.isfinite(platform_min)) or manual_min <= 0 or platform_min <= 0:
        return None
    saved_min = manual_min - platform_min
    return {"saved_hours": saved_min / 60.0, "share": saved_min / manual_min}


def _simulated_outcome(decision: Dict[str, Any]) -> pd.DataFrame:
    """Expected values with fixed demo offsets. Nothing here was measured, so it verifies nothing."""
    expected = {
        "Throughput": decision["expected_throughput"],
        "OTIF %": decision["expected_otif"],
        "Downtime h": decision["expected_downtime"],
        "Maintenance risk": decision["risk_after"],
    }
    actual = {
        "Throughput": expected["Throughput"] * 0.998,
        "OTIF %": expected["OTIF %"] - 0.25,
        "Downtime h": expected["Downtime h"] + 0.18,
        "Maintenance risk": expected["Maintenance risk"] + 0.8,
    }
    targets = {
        "Throughput": (9000.0, "≥", 50.0),
        "OTIF %": (95.0, "≥", 0.5),
        "Downtime h": (6.5, "≤", 0.6),
        "Maintenance risk": (15.0, "≤", 2.0),
    }
    rows = []
    for metric, value in actual.items():
        target, direction, tolerance = targets[metric]
        passed = value >= target - tolerance if direction == "≥" else value <= target + tolerance
        rows.append(
            [
                metric,
                expected[metric],
                value,
                target,
                direction,
                tolerance,
                "Within tolerance" if passed else "Outside tolerance",
            ]
        )
    return pd.DataFrame(
        rows,
        columns=["KPI", "Expected", "Simulated outcome", "Target", "Rule", "Tolerance", "Against target"],
    )


DEMO_TWIN_WORKSPACE = "investor-demo"  # the demo's made-up assets stay out of the twin state of the visitor's own workspace


def _persist_twin(username: str) -> None:
    try:
        twin = _twin_frame().rename(columns={"ID": "Asset"})
        twin["Scenario"] = "Investor Demo · Live"
        twin["Value"] = twin["State"]
        save_twin_snapshot(
            username,
            twin[["Asset", "Type", "Name", "Value", "Scenario"]],
            source="investor-demo",
            scenario_name="Investor Demo · Live",
            workspace=DEMO_TWIN_WORKSPACE,
        )
        save_twin_scenario(
            username,
            "72-Hour Factory Rescue",
            {
                "scenario": "Synthetic plant rescue",
                "plant": "Al Noor Advanced Manufacturing",
                "seed": 20261004,
                "horizon_hours": 72,
            },
            parent_name="Live",
            notes="Investor demo scenario; synthetic data only.",
            workspace=DEMO_TWIN_WORKSPACE,
        )
        _set("twin_persistence_warning", None)
    except Exception as exc:
        _set("twin_persistence_warning", f"{type(exc).__name__}: {exc}")


def _persist_decision(username: str, decision: Dict[str, Any]) -> None:
    try:
        payload = {
            "title": decision["title"],
            "recommendation": decision["recommendation"],
            "recommendation_basis": decision["recommendation_basis"],
            "optimizer_choice": decision["optimizer_choice"],
            "expected_otif": round(decision["expected_otif"], 2),
            "expected_throughput": round(decision["expected_throughput"], 1),
            "intervention_cost": round(decision["intervention_cost"], 2),
            "risk_before": decision["risk_before"],
            "risk_after": decision["risk_after"],
            "source": "investor-demo",
        }
        record_workspace_artifact(
            "investor_decision",
            "72-Hour Factory Rescue",
            username,
            payload,
        )
        save_twin_scenario(
            username,
            "72-Hour Factory Rescue · Approved",
            payload,
            parent_name="72-Hour Factory Rescue",
            notes="Decision record created by the investor demonstration flow.",
        )
        _set("decision_persisted", True)
        _set("decision_persistence_warning", None)
    except Exception as exc:
        _set("decision_persisted", False)
        _set("decision_persistence_warning", f"{type(exc).__name__}: {exc}")


def _run_all(username: str) -> None:
    _set("started", True)
    inputs = _state("inputs", _default_inputs())
    _set("plant", _plant_from_inputs(inputs))
    _set("risk", _risk_analysis(inputs))
    _set("rescue_case", _rescue_case(inputs))
    _mark("risk")
    _set("thread", _twin_frame())
    _set("tower", build_control_tower_health(
        {
            "Production": {"records": 128, "alerts": 4, "status": "Attention", "kpi": "83% OEE"},
            "Supply": {"records": 41, "alerts": 1, "status": "Review", "kpi": "95% supplier fill"},
            "Inventory": {"records": 84, "alerts": 2, "status": "Review", "kpi": "2.1 days bearing cover"},
            "Quality": {"records": 67, "alerts": 1, "status": "Review", "kpi": "1.8× drift signal"},
            "Maintenance": {"records": 22, "alerts": 3, "status": "Attention", "kpi": "82% C-204 risk"},
            "Transport": {"records": 19, "alerts": 0, "status": "Healthy", "kpi": "94% route readiness"},
            "Workforce": {"records": 58, "alerts": 1, "status": "Review", "kpi": "97% staffing"},
            "Energy": {"records": 72, "alerts": 0, "status": "Healthy", "kpi": "1.32 kWh/unit"},
            "Carbon": {"records": 9, "alerts": 0, "status": "Healthy", "kpi": "1.19 tCO2e modelled"},
        }
    ))
    _persist_twin(username)
    _mark("thread")
    _set("maintenance", _predictive_maintenance(inputs))
    _mark("maintenance")
    _set("simulation", _simulation(inputs))
    _mark("simulation")
    _set("optimization", _optimization(inputs))
    _mark("optimization")
    _set("decision", _decision())
    _persist_decision(username, _state("decision"))
    _mark("decision")
    _set("impact", _impact(_state("decision")))
    _mark("impact")
    _set("verification", _simulated_outcome(_state("decision")))
    _mark("verification")


def _button(stage: str, label: str) -> None:
    disabled = False
    if stage != "risk":
        previous = STAGES[[x[0] for x in STAGES].index(stage) - 1][0]
        disabled = not _is_done(previous)
    if st.button(label, type="primary", use_container_width=True, disabled=disabled, key=f"{DEMO_KEY}_btn_{stage}"):
        _run_single(stage)


def _run_single(stage: str) -> None:
    # Single-step mode intentionally uses the same deterministic functions as
    # full-flow mode so the evidence is identical regardless of presentation style.
    username = str(st.session_state.get("current_user") or "demo_user")
    if stage == "risk":
        _set("started", True)
        inputs = _state("inputs", _default_inputs())
        _set("risk", _risk_analysis(inputs))
        _set("rescue_case", _rescue_case(inputs))
        _mark("risk")
    elif stage == "thread":
        _set("thread", _twin_frame())
        _persist_twin(username)
        _mark("thread")
    elif stage == "maintenance":
        _set("maintenance", _predictive_maintenance())
        _mark("maintenance")
    elif stage == "simulation":
        _set("simulation", _simulation())
        _mark("simulation")
    elif stage == "optimization":
        _set("optimization", _optimization())
        _mark("optimization")
    elif stage == "decision":
        _set("decision", _decision())
        _persist_decision(username, _state("decision"))
        _mark("decision")
    elif stage == "impact":
        if _state("decision") is None:
            _set("decision", _decision())
        _set("impact", _impact(_state("decision")))
        _mark("impact")
    elif stage == "verification":
        _set("verification", _simulated_outcome(_state("decision")))
        _mark("verification")


def _render_stage_rail() -> None:
    cols = st.columns(len(STAGES))
    for col, (key, icon, label) in zip(cols, STAGES):
        with col:
            done = _is_done(key)
            marker = "✓" if done else icon
            st.markdown(
                f"<div style='text-align:center;padding:8px 3px;border-radius:12px;"
                f"border:1px solid rgba(120,120,120,.25);min-height:62px;'>"
                f"<div style='font-size:22px'>{marker}</div>"
                f"<div style='font-size:11px;font-weight:600'>{label}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )


def _render_plant_controls(username: str) -> None:
    """Interactive plant scenario controls; edits feed every downstream stage."""
    values = dict(_state("inputs", _default_inputs()))
    st.markdown("### 🎛️ Change Plant Situation")
    st.caption(
        "Edit the synthetic operating conditions below. Shoir-IE will recalculate risk, "
        "maintenance, simulation, optimization, ROI and the simulated outcome from the new state."
    )

    p1, p2, p3 = st.columns(3)
    production = p1.slider(
        "Line 2 OEE (%)", 50.0, 99.0, float(values["production_oee"]), 0.5,
        key=f"{DEMO_KEY}_input_production"
    )
    maintenance = p2.slider(
        "C-204 maintenance risk (%)", 5.0, 99.0, float(values["maintenance_risk"]), 1.0,
        key=f"{DEMO_KEY}_input_maintenance"
    )
    quality = p3.slider(
        "Quality yield (%)", 85.0, 99.9, float(values["quality_yield"]), 0.1,
        key=f"{DEMO_KEY}_input_quality"
    )
    p4, p5, p6 = st.columns(3)
    inventory = p4.slider(
        "Bearing inventory cover (days)", 0.5, 7.0, float(values["inventory_cover"]), 0.1,
        key=f"{DEMO_KEY}_input_inventory"
    )
    order = p5.slider(
        "72h customer order protection (%)", 50.0, 100.0, float(values["order_protection"]), 1.0,
        key=f"{DEMO_KEY}_input_order"
    )
    demand = p6.slider(
        "Demand multiplier", 0.80, 1.50, float(values["demand_multiplier"]), 0.05,
        key=f"{DEMO_KEY}_input_demand"
    )
    energy = st.slider(
        "Specific energy (kWh / unit)", 0.80, 2.50, float(values["energy_kwh_unit"]), 0.01,
        key=f"{DEMO_KEY}_input_energy"
    )

    with st.expander("Advanced crisis factors", expanded=False):
        q1, q2, q3, q4 = st.columns(4)
        scrap = q1.number_input(
            "Scrap change (%)", 0.0, 15.0, float(values.get("scrap_pct", 3.8)), 0.1,
            key=f"{DEMO_KEY}_input_scrap"
        )
        backlog = q2.number_input(
            "Maintenance backlog (h)", 0.0, 200.0, float(values.get("maintenance_backlog_h", 42.0)), 1.0,
            key=f"{DEMO_KEY}_input_backlog"
        )
        supplier_delay = q3.number_input(
            "Supplier delay (h)", 0.0, 120.0, float(values.get("supplier_delay_h", 18.0)), 1.0,
            key=f"{DEMO_KEY}_input_supplier"
        )
        overtime = q4.number_input(
            "Current overtime (SAR)", 0.0, 500000.0, float(values.get("overtime_sar", 86000.0)), 1000.0,
            key=f"{DEMO_KEY}_input_overtime"
        )

    st.markdown("#### 🎬 Recommended incubator scenario")
    if st.button(
        "🚨 LOAD FLAGSHIP 72-HOUR FACTORY CRISIS",
        type="primary",
        use_container_width=True,
        key=f"{DEMO_KEY}_preset_flagship",
    ):
        _apply_inputs(_preset("Flagship 72-hour crisis"), username, "Flagship 72-hour crisis")
        st.rerun()

    a, b, c, d = st.columns([1.2, 1, 1, 1])
    with a:
        if st.button(
            "▶ Apply Plant Changes",
            type="primary",
            use_container_width=True,
            key=f"{DEMO_KEY}_apply_inputs",
        ):
            _apply_inputs(
                {
                    "production_oee": production,
                    "quality_yield": quality,
                    "maintenance_risk": maintenance,
                    "inventory_cover": inventory,
                    "order_protection": order,
                    "demand_multiplier": demand,
                    "energy_kwh_unit": energy,
                    "scrap_pct": float(scrap),
                    "maintenance_backlog_h": float(backlog),
                    "supplier_delay_h": float(supplier_delay),
                    "overtime_sar": float(overtime),
                },
                username,
            )
            shoir_notices.success("Plant state updated. Downstream results have been cleared for re-analysis.")
            st.rerun()
    with b:
        if st.button("⚠️ Compressor deterioration", use_container_width=True, key=f"{DEMO_KEY}_preset_bad"):
            _apply_inputs(_preset("Compressor deterioration"), username, "Compressor deterioration")
            st.rerun()
    with c:
        if st.button("📈 Demand surge", use_container_width=True, key=f"{DEMO_KEY}_preset_surge"):
            _apply_inputs(_preset("Demand surge"), username, "Demand surge")
            st.rerun()
    with d:
        if st.button("🟢 Stable recovery", use_container_width=True, key=f"{DEMO_KEY}_preset_good"):
            _apply_inputs(_preset("Stable recovery"), username, "Stable recovery")
            st.rerun()

    current = _plant_from_inputs(
        {
            "production_oee": production,
            "quality_yield": quality,
            "maintenance_risk": maintenance,
            "inventory_cover": inventory,
            "order_protection": order,
            "demand_multiplier": demand,
            "energy_kwh_unit": energy,
            "scrap_pct": float(scrap),
            "maintenance_backlog_h": float(backlog),
            "supplier_delay_h": float(supplier_delay),
            "overtime_sar": float(overtime),
        }
    )
    st.dataframe(current, use_container_width=True, hide_index=True)
    st.caption(
        "Demo safety: these controls change only the synthetic investor scenario. "
        "They do not modify a connected plant."
    )


def _render_header() -> None:
    st.markdown(
        """
        <div style="padding:22px 24px;border-radius:18px;margin-bottom:16px;
                    background:linear-gradient(135deg,rgba(34,42,54,.96),rgba(19,28,39,.96));
                    border:1px solid rgba(255,255,255,.10);">
          <div style="font-size:13px;letter-spacing:.12em;text-transform:uppercase;opacity:.72;">
            SHOIR-IE · ENTERPRISE PLUS · INVESTOR MODE
          </div>
          <div style="font-size:30px;font-weight:800;margin-top:4px;">
            🏭 Plant Command Center — 72-Hour Factory Rescue
          </div>
          <div style="font-size:15px;opacity:.82;margin-top:8px;max-width:900px;">
            Give Shoir-IE an industrial situation. It finds the risk, connects the evidence,
            tests the future, selects the intervention, estimates the impact and simulates the outcome.
          </div>
          <div style="font-size:12px;opacity:.6;margin-top:9px;">
            DEMO SCENARIO · Al Noor Advanced Manufacturing · Synthetic data · Seed 2026-10-04
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_landing() -> None:
    plant = _state("plant")
    values = _state("inputs", _default_inputs())
    plant_health = float(pd.to_numeric(_state("plant")["Health %"], errors="coerce").mean())
    critical_assets = int(_state("plant")["Status"].astype(str).str.contains("Critical", case=False).sum())
    m = st.columns(4)
    m[0].metric("Customer order", f"{values['order_protection']:.0f}%", "72h horizon")
    m[1].metric("Plant health", f"{plant_health:.0f}%", "calculated from current inputs")
    m[2].metric("Critical assets", f"{critical_assets}", "current state")
    m[3].metric("Decision window", "72 h", "next-shift priority")
    st.markdown("### 🚨 What the Command Center sees")
    left, right = st.columns([1.2, 1])
    with left:
        st.dataframe(plant, use_container_width=True, hide_index=True)
    with right:
        fig = px.bar(
            plant.sort_values("Health %"),
            x="Health %",
            y="Area",
            orientation="h",
            range_x=[0, 100],
            title="Operational health map",
        )
        st.plotly_chart(fig, use_container_width=True)
    st.info(
        "This is the investor demo entry point. Nothing here is represented as a live plant connection; "
        "the point is to demonstrate the complete industrial decision loop."
    )
    c1, c2 = st.columns([2, 1])
    with c1:
        if st.button("🚨 ANALYZE PLANT RISK", type="primary", use_container_width=True, key=f"{DEMO_KEY}_start"):
            _run_all(str(st.session_state.get("current_user") or "demo_user"))
            st.rerun()
    with c2:
        if st.button("↺ Reset Demo", use_container_width=True, key=f"{DEMO_KEY}_reset_landing"):
            _reset()
            st.rerun()


def _render_risk() -> None:
    if not _is_done("risk"):
        return
    st.markdown("### 🚨 01 · Plant risk detected")
    risk = _state("risk")
    c1, c2, c3 = st.columns(3)
    top = risk.sort_values("Risk %", ascending=False).iloc[0]
    order_protection = float(_state("inputs", _default_inputs())["order_protection"])
    c1.metric("Highest-risk asset", str(top["Asset"]), f"{float(top['Risk %']):.0f}% risk")
    c2.metric("Risk signals", f"{len(risk)}", "cross-domain")
    c3.metric("Customer order", f"{order_protection:.0f}%", "protected" if order_protection >= 90 else "at risk")
    st.dataframe(risk, use_container_width=True, hide_index=True)
    fig = px.bar(risk.sort_values("Risk %"), x="Risk %", y="Asset", orientation="h", title="Risk ranking · traceable signals")
    st.plotly_chart(fig, use_container_width=True)


def _render_thread() -> None:
    if not _is_done("thread"):
        return
    st.markdown("### 🧬 02 · Digital Thread")
    c1, c2, c3 = st.columns(3)
    c1.metric("Entities connected", "12", "facility → outcome")
    c2.metric("Relationships", "11", "explicit links")
    c3.metric("Twin snapshot", "Not recorded" if _state("twin_persistence_warning") else "Recorded")
    a, b = st.columns([1, 1.2])
    with a:
        st.dataframe(_state("thread"), use_container_width=True, hide_index=True)
    with b:
        st.plotly_chart(_thread_figure(), use_container_width=True)
    if _state("twin_persistence_warning"):
        st.caption(f"Local persistence note: {_state('twin_persistence_warning')}")
    try:
        replay = twin_replay(str(st.session_state.get("current_user") or "demo_user"), "Investor Demo · Live", limit=3)
        if not replay.empty:
            st.caption(f"Replay history available · {len(replay)} recent snapshot(s)")
    except Exception:
        pass


def _render_maintenance() -> None:
    if not _is_done("maintenance"):
        return
    st.markdown("### 🛠️ 03 · Predictive Maintenance")
    df = _state("maintenance")
    latest = df.sort_values("Hour").groupby("Asset").tail(1).sort_values("Risk %", ascending=False)
    c1, c2, c3 = st.columns(3)
    c1.metric("C-204 projected risk", f"{latest.iloc[0]['Risk %']:.0f}%")
    c2.metric("Inspection window", "Before next shift", "recommended")
    c3.metric("Signals combined", "3", "trend + condition + context")
    fig = px.line(df, x="Hour", y="Risk %", color="Asset", markers=True, title="Maintenance risk trajectory · 72 hours")
    fig.add_hline(y=70, line_dash="dash", annotation_text="High-risk threshold")
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(latest.rename(columns={"Hour": "Horizon h"}), use_container_width=True, hide_index=True)
    st.caption("Risk is a deterministic demo score from synthetic telemetry-style signals; it is not a live failure prediction.")


def _render_simulation() -> None:
    if not _is_done("simulation"):
        return
    st.markdown("### 🧪 04 · Industrial Simulation Lab")
    sim = _state("simulation")
    s = sim["summary"]
    baseline = s[s["Scenario"].eq("Baseline")].iloc[0]
    intervention = s[s["Scenario"].eq("Intervention")].iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Throughput", _pretty_number(intervention["Throughput"]), f"{intervention['Throughput']-baseline['Throughput']:+.0f}")
    c2.metric("OTIF", f"{intervention['OTIF %']:.1f}%", f"{intervention['OTIF %']-baseline['OTIF %']:+.1f} pp")
    c3.metric("Downtime", f"{intervention['Downtime h']:.1f} h", f"{intervention['Downtime h']-baseline['Downtime h']:+.1f} h")
    c4.metric("Replications", f"{sim['reps']:,}", "72h horizon")
    st.dataframe(s.round(2), use_container_width=True, hide_index=True)
    rescue = _state("rescue_case", _rescue_case())
    comparison = pd.DataFrame({
        "Metric": list(rescue["baseline"].keys()),
        "Do Nothing": list(rescue["baseline"].values()),
        "Shoir-IE Rescue": list(rescue["intervention"].values()),
    })
    st.markdown("#### 🆚 What happens if we do nothing?")
    st.dataframe(comparison, use_container_width=True, hide_index=True)
    st.caption("Rescue-case economics are synthetic demonstration assumptions; simulation outputs remain reproducible.")
    # Plotly is a presentation layer only; if a chart-specific edge case occurs,
    # keep the numeric simulation and downstream decision stages intact.
    try:
        plot_df = pd.DataFrame(
            [
                {"Scenario": k, "Throughput": float(v)}
                for k, arr in sim["samples"].items()
                for v in np.quantile(np.asarray(arr, dtype=float), np.linspace(.1, .9, 9))
            ]
        )
        if plot_df.empty:
            raise ValueError("No simulated throughput samples available for distribution chart.")
        fig = px.box(
            plot_df,
            x="Scenario",
            y="Throughput",
            points=False,
            title="Simulated throughput distribution · baseline vs intervention",
        )
        st.plotly_chart(fig, use_container_width=True)
    except Exception as exc:
        _set("simulation_chart_warning", f"{type(exc).__name__}: {exc}")
        st.info("Simulation distribution chart is temporarily unavailable; the numeric simulation results above remain valid.")


def _render_optimization() -> None:
    if not _is_done("optimization"):
        return
    st.markdown("### ⚖️ 05 · Multi-Objective Optimization")
    opt = _state("optimization")
    choice = opt["choice"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Optimizer's choice", choice["Alternative"])
    c2.metric("Service", f"{choice['Service %']:.0f}%")
    c3.metric("Risk", f"{choice['Risk']:.0f}", "index")
    c4.metric("Intervention", _format_sar(choice["Cost SAR"]))
    if _state("optimization_warning"):
        st.info("The optimization fallback selected the best available candidate; the remaining risk, simulation, decision and ROI evidence is unaffected.")
    st.dataframe(opt["scored"].round(2), use_container_width=True, hide_index=True)
    fig = px.scatter(
        opt["alternatives"],
        x="Cost SAR",
        y="Risk",
        size="Service %",
        hover_name="Alternative",
        color="Service %",
        title="Trade-off surface · cost × risk × service",
    )
    st.plotly_chart(fig, use_container_width=True)
    if float(choice["Service %"]) >= SERVICE_TARGET_PCT:
        st.success(
            f"Optimizer's choice: **{choice['Alternative']}**. It has the best weighted score for cost, risk and carbon "
            f"among the alternatives with at least {SERVICE_TARGET_PCT:.0f}% modelled service."
        )
    else:
        st.warning(
            f"No alternative reaches {SERVICE_TARGET_PCT:.0f}% modelled service. The optimizer's choice, **{choice['Alternative']}**, "
            f"has the highest: {float(choice['Service %']):.1f}%."
        )
    if choice["Alternative"] != DEMO_PLAN:
        st.info(f"The demo continues with its scripted plan, **{DEMO_PLAN}**. The optimizer did not choose that plan.")


def _render_decision() -> None:
    if not _is_done("decision"):
        return
    st.markdown("### 🎯 06 · Engineering Decision Center")
    d = _state("decision")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Decision", "Ready")
    c2.metric("Expected OTIF", f"{d['expected_otif']:.1f}%")
    c3.metric("Expected throughput", _pretty_number(d["expected_throughput"]))
    c4.metric("Risk reduction", f"{d['risk_before']-d['risk_after']:.0f} pts")
    st.markdown(
        f"""
        **Demo plan (scripted):** {d['recommendation']}  
        **Optimizer's choice:** {_state('optimization')['choice']['Alternative']}  
        **Why:** {d['why']}  
        **Intervention cost:** {_format_sar(d['intervention_cost'])}
        """
    )
    evidence = pd.DataFrame(
        [
            ["Plant risk", f"{len(_state('risk', pd.DataFrame()))} cross-domain risk signals", "Traceable"],
            ["Digital Thread", "12 entities / 11 links", "Not recorded" if _state("twin_persistence_warning") else "Recorded"],
            ["Simulation", f"{_state('simulation')['reps']:,} replications", "Reproducible"],
            ["Optimization", str(_state("optimization")["choice"]["Alternative"]), "Calculated"],
        ],
        columns=["Evidence", "Result", "State"],
    )
    st.dataframe(evidence, use_container_width=True, hide_index=True)
    rescue = d.get("rescue_case") or _rescue_case()
    st.markdown("#### 🛠️ Shoir-IE intervention plan")
    action_df = pd.DataFrame(
        [(i + 1, action, "Recommended") for i, action in enumerate(rescue["action_plan"])],
        columns=["Step", "Action", "State"],
    )
    st.dataframe(action_df, use_container_width=True, hide_index=True)
    if _state("decision_persisted"):
        st.success("The demo decision was recorded in the enterprise workspace.")
    elif _state("decision_persistence_warning"):
        st.warning("The demo decision was not recorded.")


def _render_impact() -> None:
    if not _is_done("impact"):
        return
    st.markdown("### 💰 07 · ROI / Impact")
    impact = _state("impact")
    rescue = _state("rescue_case", _rescue_case())
    baseline = rescue["baseline"]
    intervention = rescue["intervention"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Avoided exposure", _format_sar(rescue["avoided_exposure"]))
    c2.metric("Intervention cost", _format_sar(rescue["intervention_cost"]))
    c3.metric("Net modelled value", _format_sar(impact["net_value"]))
    c4.metric("Modelled ROI", f"{impact['roi']:.0f}%" if impact["roi"] is not None else "n/a")
    st.caption(f"Demo figures for the {DEMO_PLAN} plan. They are set by the scenario script and were not measured in a plant.")
    st.markdown("#### 🆚 Modelled business effect")
    result_df = pd.DataFrame({
        "Metric": [
            "Customer delivery", "Production shortfall", "Unplanned downtime",
            "Scrap change", "Overtime", "Energy change", "Financial exposure",
        ],
        "Do Nothing": [
            baseline["Customer delivery"], f"{baseline['Production shortfall %']:.1f}%",
            f"{baseline['Unplanned downtime h']:.1f} h", f"+{baseline['Scrap change %']:.1f}%",
            _format_sar(baseline["Overtime SAR"]), f"+{baseline['Energy change %']:.1f}%",
            _format_sar(baseline["Financial exposure SAR"]),
        ],
        "Shoir-IE Decision": [
            intervention["Customer delivery"], f"{intervention['Production shortfall %']:.1f}%",
            f"{intervention['Unplanned downtime h']:.1f} h", f"+{intervention['Scrap change %']:.1f}%",
            _format_sar(intervention["Overtime SAR"]), f"+{intervention['Energy change %']:.1f}%",
            _format_sar(intervention["Financial exposure SAR"]),
        ],
    })
    st.dataframe(result_df, use_container_width=True, hide_index=True)
    st.markdown("#### ⏱️ Time to a decision: your own two times")
    st.caption(
        "Shoir-IE has no measured time saving to quote, so none is shown. Type how long your own team needs and how long the "
        "same analysis takes in Shoir-IE; the difference is worked out from those two numbers and nothing else."
    )
    t1, t2 = st.columns(2)
    manual_hours = t1.number_input(
        "Hours your analyst needs for this analysis today", min_value=0.0, max_value=1000.0, value=0.0, step=0.5,
        key=f"{DEMO_KEY}_input_manual_hours",
    )
    platform_minutes = t2.number_input(
        "Minutes the same analysis takes in Shoir-IE", min_value=0.0, max_value=60000.0, value=0.0, step=5.0,
        key=f"{DEMO_KEY}_input_platform_minutes",
    )
    difference = _time_difference(manual_hours, platform_minutes)
    if difference is None:
        st.info("Enter both times to see the difference. Until then nothing is shown, because nothing was measured.")
    elif difference["saved_hours"] <= 0:
        st.warning("With these two times Shoir-IE is not faster than your analyst, so there is no time saving to show.")
    else:
        m1, m2 = st.columns(2)
        m1.metric("Time saved with your figures", f"{difference['saved_hours']:.1f} h")
        m2.metric("Share of your analyst time", f"{difference['share'] * 100:.0f}%")
        st.caption("Worked out from the two times you typed in. It is not a measurement of Shoir-IE.")


def _render_simulated_outcome() -> None:
    if not _is_done("verification"):
        return
    st.markdown("### 🔎 08 · Simulated Outcome")
    outcome = _simulated_outcome(_state("decision"))
    met = int(outcome["Against target"].eq("Within tolerance").sum())
    c1, c2 = st.columns(2)
    c1.metric("Simulated KPIs within tolerance of target", f"{met} of {len(outcome)}")
    c2.metric("Measured KPIs", "None")
    st.dataframe(outcome.round(2), use_container_width=True, hide_index=True)
    st.info(
        "Nothing was measured or verified. These are the expected values with fixed demo offsets: throughput × 0.998, "
        "OTIF − 0.25 points, downtime + 0.18 h and maintenance risk + 0.8 points. In a real project, this step compares the plan with plant measurements."
    )
    try:
        username = str(st.session_state.get("current_user") or "demo_user")
        digest = hashlib.sha256(outcome.to_csv(index=False).encode("utf-8")).hexdigest()
        save_twin_scenario(
            username,
            "72-Hour Factory Rescue · Simulated outcome",
            {"outcome_sha256": digest, "kpis_within_tolerance": met, "kpis": len(outcome), "measured": False},
            parent_name="72-Hour Factory Rescue · Approved",
            notes="Simulated outcome from the investor demo. No plant measurement.",
        )
        st.caption(f"Hash of this table: {digest[:16]}…")
    except Exception as exc:
        st.caption(f"The simulated outcome was not recorded: {type(exc).__name__}")


def render_investor_control_center(tier: str, username: str) -> None:
    """Render the investor-facing front door for the industrial platform."""
    _ensure_defaults()
    _render_header()
    _render_plant_controls(username)
    _render_stage_rail()

    with st.expander("🎬 Presentation controls", expanded=not _state("started")):
        c1, c2 = st.columns([2, 1])
        with c1:
            st.caption(
                "Recommended live presentation: press ANALYZE PLANT RISK once. "
                "The flow populates the same evidence that can also be run one stage at a time."
            )
            if st.button("🚀 RUN FULL RESCUE FLOW", type="primary", use_container_width=True, key=f"{DEMO_KEY}_full"):
                _run_all(username)
                st.rerun()
        with c2:
            if st.button("↺ Reset", use_container_width=True, key=f"{DEMO_KEY}_reset"):
                _reset()
                st.rerun()

    if not _state("started"):
        _render_landing()
        return

    _render_risk()
    _render_thread()
    _render_maintenance()
    _render_simulation()
    _render_optimization()
    _render_decision()
    _render_impact()
    _render_simulated_outcome()

    if not _is_done("verification"):
        current = next((x for x, _, _ in STAGES if not _is_done(x)), "risk")
        st.divider()
        st.markdown(f"### Next action · {dict((x, l) for x, _, l in STAGES).get(current, current)}")
        labels = {
            "risk": "🚨 Analyze plant risk",
            "thread": "🧬 Build Digital Thread",
            "maintenance": "🛠️ Run predictive maintenance",
            "simulation": "🧪 Run factory simulation",
            "optimization": "⚖️ Optimize intervention",
            "decision": "🎯 Create decision",
            "impact": "💰 Quantify ROI",
            "verification": "🔎 Simulate outcome",
        }
        if st.button(labels[current], type="primary", use_container_width=True, key=f"{DEMO_KEY}_next"):
            _run_single(current)
            st.rerun()
