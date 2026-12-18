"""Presentation-ready, synthetic 72-Hour Factory Rescue demonstration.

This composes existing deterministic capacity-recovery and discrete-event
simulation methods. It is a demonstration case, not customer/plant evidence.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from typing import Any, Mapping

import pandas as pd

from shoir_capacity_recovery import analyze_capacity_recovery
from shoir_target_engines import simulate_discrete_event_process

SCENARIO_TITLE = "72-Hour Factory Rescue"
SCENARIO_VERSION = "1.0"
SYNTHETIC_SOURCE = "72-hour factory rescue · synthetic demonstration records"

ASSUMPTIONS = [
    "All production-event rows are synthetic and represent three 8-hour shifts over a 72-hour review window.",
    "Line B is flagged because it has the lowest calculated OEE in this dataset; this is a screening signal, not proof of the physical system bottleneck.",
    "Downtime-recovery cases assume the selected fraction of recorded downtime can be recovered while observed row-level performance and quality remain unchanged.",
    "The discrete-event model is a separate, illustrative two-station FCFS queue experiment. It does not consume the OEE table or model breakdowns, setups, rework, alternate routing or shared labor.",
    "The proposed additional Assembly server is a scenario assumption, not an approved staffing, layout or capital decision.",
    "SAR contribution margin and intervention cost are editable planning assumptions. Their difference is a gross/net contribution proxy, not realized savings, an ROI forecast or a customer result.",
    "A qualified engineer must verify source definitions, causes, product mix, flow/WIP, parts, staffing, demand and safety constraints before operational action.",
    "Results and workspace controls are session-based in this demonstration. Download the evidence bundle to retain the scenario outside the current session.",
]

def build_demo_events() -> pd.DataFrame:
    """Return three synthetic 8-hour shifts per line (three days = 72 hours)."""
    rows = [
        ("Line A", 480, 42, 48, 520, 505),
        ("Line A", 480, 38, 48, 530, 515),
        ("Line A", 480, 45, 48, 515, 500),
        ("Line B", 480, 78, 60, 390, 378),
        ("Line B", 480, 72, 60, 402, 389),
        ("Line B", 480, 85, 60, 380, 367),
        ("Line C", 480, 55, 54, 455, 439),
        ("Line C", 480, 51, 54, 462, 446),
        ("Line C", 480, 60, 54, 448, 430),
    ]
    return pd.DataFrame(
        rows,
        columns=["Line", "PlannedMin", "DowntimeMin", "IdealCycleSec", "TotalCount", "GoodCount"],
    )


def _mean_metric(simulation: Mapping[str, Any], metric: str) -> float:
    frame = simulation["metric_summary"]
    row = frame.loc[frame["Metric"] == metric, "Mean across replications"]
    if row.empty:
        raise ValueError(f"Simulation metric is missing: {metric}")
    return float(row.iloc[0])


def run_factory_rescue_demo(
    events: pd.DataFrame | None = None,
    *,
    downtime_reduction_fraction: float = 0.25,
    contribution_margin_sar: float = 18.0,
    intervention_cost_sar: float = 1500.0,
    job_count: int = 240,
    replications: int = 10,
    random_seed: int = 42,
) -> dict[str, Any]:
    """Run baseline, downtime what-if, DES queue comparison and evidence hashes."""
    frame = (events if events is not None else build_demo_events()).copy(deep=True)
    fraction = float(downtime_reduction_fraction)
    margin = float(contribution_margin_sar)
    cost = float(intervention_cost_sar)
    if not 0.0 <= fraction <= 1.0:
        raise ValueError("Downtime-recovery assumption must be between 0% and 100%.")
    if margin < 0.0 or cost < 0.0:
        raise ValueError("Financial assumptions must be non-negative.")
    if not isinstance(job_count, int) or not 50 <= job_count <= 2000:
        raise ValueError("Simulation job count must be a whole number from 50 to 2,000.")
    if not isinstance(replications, int) or not 3 <= replications <= 50:
        raise ValueError("Simulation replications must be a whole number from 3 to 50.")

    selected = analyze_capacity_recovery(
        frame,
        downtime_reduction_fraction=fraction,
        source_name=SYNTHETIC_SOURCE if events is None else "user-edited 72-hour scenario table",
        source_type="SYNTHETIC_DEMO" if events is None else "USER_EDITED_UNVERIFIED",
    )
    if not selected["validation"]["valid"] or selected["evidence"] is None:
        raise ValueError("Production-event data did not pass validation: " + "; ".join(selected["validation"]["errors"]))

    baseline = selected["line_metrics"].copy()
    selected_recovery = selected["recovery_scenario"].copy()
    scenario_rows = []
    for level in (0.0, 0.25, 0.50, 0.75):
        scenario = analyze_capacity_recovery(
            frame,
            downtime_reduction_fraction=level,
            source_name=SYNTHETIC_SOURCE if events is None else "user-edited 72-hour scenario table",
            source_type="SYNTHETIC_DEMO" if events is None else "USER_EDITED_UNVERIFIED",
        )
        recovery = scenario["recovery_scenario"]
        scenario_rows.append({
            "Downtime recovery assumption (%)": level * 100.0,
            "Recovered downtime (minutes)": float(recovery["RecoveredDowntimeMin"].sum()),
            "Estimated additional good units": float(recovery["EstimatedAdditionalGoodUnits"].sum()),
            "Classification": "SIMULATED_WHAT_IF",
        })
    scenario_comparison = pd.DataFrame(scenario_rows)

    # This queue experiment is deliberately separate from the OEE recovery
    # arithmetic. It tests the impact of an additional parallel Assembly server.
    common = {
        "job_count": job_count,
        "mean_interarrival_time": 1.6,
        "arrival_distribution": "exponential",
        "warmup_jobs": min(20, job_count - 1),
        "replications": replications,
        "random_seed": random_seed,
        "time_unit": "minutes",
    }
    baseline_stations = [
        {"station": "Assembly / Line B", "servers": 1, "mean_service_time": 1.8, "service_distribution": "exponential"},
        {"station": "Inspection", "servers": 1, "mean_service_time": 1.2, "service_distribution": "exponential"},
    ]
    recovery_stations = [
        {"station": "Assembly / Line B", "servers": 2, "mean_service_time": 1.8, "service_distribution": "exponential"},
        {"station": "Inspection", "servers": 1, "mean_service_time": 1.2, "service_distribution": "exponential"},
    ]
    des_baseline = simulate_discrete_event_process(baseline_stations, **common)
    des_recovery = simulate_discrete_event_process(recovery_stations, **common)
    throughput_col = "Throughput (jobs/minutes)"
    wait_col = "Average total queue wait (minutes)"
    des_comparison = pd.DataFrame([
        {
            "Queue scenario": "Baseline · 1 Assembly server",
            "Assembly servers": 1,
            "Throughput (jobs/minute)": _mean_metric(des_baseline, throughput_col),
            "Average total queue wait (minutes)": _mean_metric(des_baseline, wait_col),
            "Classification": "SIMULATED_DISCRETE_EVENT",
        },
        {
            "Queue scenario": "Intervention · 2 Assembly servers",
            "Assembly servers": 2,
            "Throughput (jobs/minute)": _mean_metric(des_recovery, throughput_col),
            "Average total queue wait (minutes)": _mean_metric(des_recovery, wait_col),
            "Classification": "SIMULATED_DISCRETE_EVENT",
        },
    ])

    incremental_units = float(selected_recovery["EstimatedAdditionalGoodUnits"].sum())
    gross_contribution_proxy = incremental_units * margin
    net_contribution_proxy = gross_contribution_proxy - cost
    lowest = baseline.loc[baseline["OEEPct"].idxmin()]
    total_planned = float(baseline["PlannedMin"].sum())
    total_downtime = float(baseline["DowntimeMin"].sum())
    total_good_units = float(baseline["GoodCount"].sum())

    summary = {
        "review_window_hours": 72,
        "line_count": int(baseline["Line"].nunique()),
        "shift_count": int(len(frame)),
        "planned_minutes": total_planned,
        "recorded_downtime_minutes": total_downtime,
        "recorded_good_units": total_good_units,
        "selected_downtime_recovery_pct": fraction * 100.0,
        "estimated_additional_good_units": incremental_units,
        "candidate_lowest_oee_line": str(lowest["Line"]),
        "candidate_lowest_oee_pct": float(lowest["OEEPct"]),
        "contribution_margin_assumption_sar_per_unit": margin,
        "intervention_cost_assumption_sar": cost,
        "gross_contribution_proxy_sar": gross_contribution_proxy,
        "net_contribution_proxy_sar": net_contribution_proxy,
        "breakeven_contribution_margin_sar_per_unit": (cost / incremental_units if incremental_units > 0 else None),
        "baseline_des_throughput_jobs_per_minute": _mean_metric(des_baseline, throughput_col),
        "intervention_des_throughput_jobs_per_minute": _mean_metric(des_recovery, throughput_col),
        "baseline_des_average_queue_wait_minutes": _mean_metric(des_baseline, wait_col),
        "intervention_des_average_queue_wait_minutes": _mean_metric(des_recovery, wait_col),
        "des_queue_wait_reduction_pct": (
            (1.0 - _mean_metric(des_recovery, wait_col) / _mean_metric(des_baseline, wait_col)) * 100.0
            if _mean_metric(des_baseline, wait_col) > 0 else 0.0
        ),
    }

    manifest = dict(selected["evidence"])
    manifest.update({
        "scenario_title": SCENARIO_TITLE,
        "scenario_version": SCENARIO_VERSION,
        "data_provenance": "SYNTHETIC_DEMO" if events is None else "USER_EDITED_UNVERIFIED",
        "review_window": "72 hours represented as three 8-hour shifts for each of three lines",
        "queue_model": {
            "arrival_distribution": common["arrival_distribution"],
            "mean_interarrival_time_minutes": common["mean_interarrival_time"],
            "job_count": job_count,
            "warmup_jobs_excluded": common["warmup_jobs"],
            "replications": replications,
            "random_seed": random_seed,
            "baseline_stations": baseline_stations,
            "intervention_stations": recovery_stations,
            "model_limitation": "Separate FCFS process-route model; not coupled to OEE or breakdown/repair events.",
        },
        "financial_assumptions": {
            "contribution_margin_sar_per_unit": margin,
            "intervention_cost_sar": cost,
            "classification": "ILLUSTRATIVE_CONTRIBUTION_PROXY_NOT_REALIZED_SAVINGS",
        },
        "assumptions_and_limits": ASSUMPTIONS,
    })
    stable_payload = json.dumps({
        "input_sha256": manifest["input_sha256"],
        "result_sha256": manifest["result_sha256"],
        "queue_model": manifest["queue_model"],
        "financial_assumptions": manifest["financial_assumptions"],
        "summary": summary,
        "scenario_comparison": scenario_comparison.to_dict(orient="records"),
        "des_comparison": des_comparison.to_dict(orient="records"),
    }, sort_keys=True, separators=(",", ":"), default=str)
    manifest["scenario_bundle_sha256"] = hashlib.sha256(stable_payload.encode("utf-8")).hexdigest()

    return {
        "title": SCENARIO_TITLE,
        "summary": summary,
        "input_events": frame,
        "baseline_metrics": baseline,
        "selected_recovery": selected_recovery,
        "scenario_comparison": scenario_comparison,
        "des_baseline_replications": des_baseline["replication_results"],
        "des_recovery_replications": des_recovery["replication_results"],
        "des_baseline_stations": des_baseline["station_summary"],
        "des_recovery_stations": des_recovery["station_summary"],
        "des_comparison": des_comparison,
        "manifest": manifest,
        "assumptions": ASSUMPTIONS,
        "des_limitations": des_baseline["limitations"],
        "presenter_brief": build_presenter_brief(summary),
    }


def build_presenter_brief(summary: Mapping[str, Any]) -> str:
    """Create a short, honest talk track for a live walkthrough."""
    breakeven = summary.get("breakeven_contribution_margin_sar_per_unit")
    breakeven_text = (f"SAR {float(breakeven):.2f} per additional good unit" if breakeven is not None else "not defined because the selected case estimates zero additional units")
    return f"""# 72-Hour Factory Rescue — presenter brief

## Opening (20 seconds)
This is a fictional Saudi manufacturing case built with synthetic records. We will use a 72-hour review window to demonstrate how an industrial engineer can screen operating performance, test bounded recovery assumptions, examine queue behavior and prepare an evidence-backed decision. This is not a customer case study.

## What the baseline says (30 seconds)
We model {summary['line_count']} production lines over {summary['review_window_hours']} hours. The lowest calculated OEE is on {summary['candidate_lowest_oee_line']} at {summary['candidate_lowest_oee_pct']:.1f}%. That is a candidate for investigation, not proof of the physical bottleneck. The engineer must confirm routing, WIP, downtime causes and product mix.

## What-if analysis (30 seconds)
At a {summary['selected_downtime_recovery_pct']:.0f}% downtime-recovery assumption, the arithmetic estimates {summary['estimated_additional_good_units']:.1f} additional good units. This holds observed performance and quality constant during the recovered time; it does not prove the downtime can be recovered.

## Queue simulation (30 seconds)
A separate discrete-event experiment compares one with two parallel Assembly servers. Mean modeled throughput moves from {summary['baseline_des_throughput_jobs_per_minute']:.3f} to {summary['intervention_des_throughput_jobs_per_minute']:.3f} jobs/minute, while mean queue wait changes from {summary['baseline_des_average_queue_wait_minutes']:.2f} to {summary['intervention_des_average_queue_wait_minutes']:.2f} minutes. This is a separate synthetic FCFS model, not calibrated plant behavior.

## Value and decision (20 seconds)
The financial view uses an editable contribution margin and intervention cost. Break-even contribution margin is {breakeven_text}. Any net figure is only a planning proxy, not realized savings. The sensible next step is a measured pilot: verify the data, investigate Line B, validate staffing/quality/parts constraints, then compare actual before-and-after results.

## Questions to invite
- Which downtime causes explain Line B's performance gap?
- Is Line B actually the flow constraint, based on throughput, WIP and routing?
- Can a second Assembly server be staffed and supplied without moving the bottleneck downstream?
- What would we measure during a controlled pilot to validate the model?
"""


def build_factory_rescue_excel(result: Mapping[str, Any]) -> bytes:
    """Build a multi-sheet evidence workbook with formula/URL injection disabled."""
    buffer = io.BytesIO()
    sheets = [
        ("Executive Summary", pd.DataFrame([result["summary"]])),
        ("72-Hour Input Data", result["input_events"]),
        ("Baseline OEE", result["baseline_metrics"]),
        ("Recovery Scenarios", result["scenario_comparison"]),
        ("Selected Recovery", result["selected_recovery"]),
        ("DES Comparison", result["des_comparison"]),
        ("DES Base Replications", result["des_baseline_replications"]),
        ("DES Recovery Replications", result["des_recovery_replications"]),
        ("DES Base Stations", result["des_baseline_stations"]),
        ("DES Recovery Stations", result["des_recovery_stations"]),
        ("Assumptions", pd.DataFrame({"Assumption": result["assumptions"]})),
        ("Evidence Manifest", pd.DataFrame([{
            key: (json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, (dict, list, tuple)) else value)
            for key, value in result["manifest"].items()
        }])),
    ]
    with pd.ExcelWriter(
        buffer,
        engine="xlsxwriter",
        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}},
    ) as writer:
        for name, frame in sheets:
            frame.to_excel(writer, sheet_name=name[:31], index=False)
            worksheet = writer.sheets[name[:31]]
            worksheet.freeze_panes(1, 0)
            if len(frame.columns):
                worksheet.autofilter(0, 0, max(0, len(frame)), len(frame.columns) - 1)
    return buffer.getvalue()


def build_factory_rescue_bundle(result: Mapping[str, Any]) -> bytes:
    """Bundle the workbook, source data, outputs, manifest and presenter brief."""
    workbook = build_factory_rescue_excel(result)
    payload = {
        "scenario": result["title"],
        "summary": result["summary"],
        "manifest": result["manifest"],
        "assumptions": result["assumptions"],
        "des_limitations": result["des_limitations"],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("72_hour_factory_rescue_evidence.xlsx", workbook)
        archive.writestr("synthetic_72_hour_production_events.csv", result["input_events"].to_csv(index=False))
        archive.writestr("baseline_oee.csv", result["baseline_metrics"].to_csv(index=False))
        archive.writestr("downtime_recovery_scenarios.csv", result["scenario_comparison"].to_csv(index=False))
        archive.writestr("discrete_event_comparison.csv", result["des_comparison"].to_csv(index=False))
        archive.writestr("evidence_manifest.json", json.dumps(payload, indent=2, default=str))
        archive.writestr("presenter_brief.md", result["presenter_brief"])
    return buffer.getvalue()
