"""Pitch-safe evidence and pilot-readiness views for the Industrial Control Center.

All values exported from this surface are explicitly labelled synthetic demo data.
The bundle is an integrity-checked demonstration artifact, not customer evidence.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Mapping

import pandas as pd
import streamlit as st


def _records(value: Any, limit: int = 200) -> list[dict[str, Any]]:
    if not isinstance(value, pd.DataFrame) or value.empty:
        return []
    # JSON conversion normalizes NumPy scalars and timestamps for a portable pack.
    return json.loads(value.head(limit).to_json(orient="records", date_format="iso"))


def _numeric_inputs(values: Mapping[str, Any] | None) -> dict[str, float]:
    result: dict[str, float] = {}
    for key, value in (values or {}).items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number == number and abs(number) != float("inf"):
            result[str(key)] = number
    return result


def build_pitch_evidence_bundle(
    *,
    inputs: Mapping[str, Any] | None = None,
    risk: Any = None,
    decision: Mapping[str, Any] | None = None,
    impact: Mapping[str, Any] | None = None,
    illustrative_outcome: Any = None,
    completed_stages: list[str] | None = None,
) -> dict[str, Any]:
    """Build a safe, synthetic-only demo pack with a reproducible SHA-256 digest."""
    decision = decision or {}
    impact = impact or {}
    decision_fields = (
        "title",
        "recommendation",
        "why",
        "baseline_otif",
        "expected_otif",
        "baseline_downtime",
        "expected_downtime",
        "expected_throughput",
        "intervention_cost",
        "risk_before",
        "risk_after",
    )
    selected_decision = {
        key: decision[key]
        for key in decision_fields
        if key in decision and isinstance(decision[key], (str, int, float, bool))
    }
    impact_fields = (
        "baseline_exposure",
        "avoided_exposure",
        "net_value",
        "roi",
        "manual_hours",
        "shoir_minutes",
        "time_saved_hours",
    )
    selected_impact = {
        key: float(impact[key])
        for key in impact_fields
        if key in impact and isinstance(impact[key], (int, float))
    }

    payload = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "scenario": {
            "name": "72-Hour Factory Rescue",
            "data_provenance": "SYNTHETIC_DEMO_ONLY",
            "plant_name": "Illustrative demo scenario; not a real customer",
            "seed": 20261004,
            "live_plant_connection": False,
        },
        "claim_boundaries": {
            "customer_result": False,
            "real_factory_measurement": False,
            "independent_calculation_signoff": "NOT_PERFORMED_BY_THIS_DEMO",
            "human_approval": "NOT_RECORDED_BY_THIS_DEMO",
            "persistent_cross_session_recovery": "NOT_PROVEN_BY_THIS_EXPORT",
            "interpretation": (
                "Illustrative calculations and deterministic demo outcome only. "
                "Do not present as customer savings, a production result, an approval, "
                "or independent engineering validation."
            ),
        },
        "completed_demo_stages": list(completed_stages or []),
        "synthetic_inputs": _numeric_inputs(inputs),
        "risk_signals": _records(risk),
        "proposed_decision": selected_decision,
        "modelled_impact": selected_impact,
        "illustrative_outcome_review": _records(illustrative_outcome),
    }

    canonical = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    return {
        "payload": payload,
        "integrity": {
            "algorithm": "SHA-256",
            "digest": digest,
            "scope": "payload only; integrity check is not external certification",
        },
    }


def render_pitch_evidence_panel(bundle: dict[str, Any] | None = None) -> None:
    """Render architecture, evidence export and a customer-pilot measurement protocol."""
    with st.expander("Pitch Evidence · Architecture · Pilot Readiness", expanded=False):
        architecture_tab, evidence_tab, pilot_tab = st.tabs(
            ["How SHOIR-IE works", "Demo evidence pack", "Pilot measurement protocol"]
        )

        with architecture_tab:
            st.markdown("#### One governed workflow across existing factory systems")
            stages = [
                ("01 · INPUT", "Factory files", "Approved CSV/XLSX data; ERP/MES only when configured and authorised."),
                ("02 · CHECK", "Validate data", "Schema, identifiers, missing values, units and data readiness."),
                ("03 · LINK", "Digital Thread", "Connect assets, materials, suppliers, orders, processes and KPIs."),
                ("04 · ANALYSE", "Engineering methods", "Inspectable statistics, simulation and optimisation with explicit assumptions."),
                ("05 · DECIDE", "Human decision", "A responsible engineer reviews and approves; AI cannot self-approve."),
                ("06 · LEARN", "Outcome review", "Compare actual post-implementation KPIs with the agreed baseline."),
            ]
            columns = st.columns(3)
            for index, (number, title, description) in enumerate(stages):
                with columns[index % 3]:
                    st.markdown(f"**{number}**")
                    st.markdown(f"### {title}")
                    st.caption(description)
            st.info(
                "AI is an assistive layer for natural-language navigation, method routing and explanation. "
                "It does not replace deterministic engineering calculations or human approval."
            )
            st.caption(
                "Integration boundary: uploaded files can be used in a controlled demonstration. "
                "A live ERP/MES connection must be separately configured, authorised and tested."
            )

        with evidence_tab:
            st.markdown("#### Exportable demonstration evidence")
            if not bundle:
                st.info("Run the synthetic demo workflow to generate its evidence pack.")
            else:
                serialized = json.dumps(bundle, ensure_ascii=False, indent=2, sort_keys=True, default=str)
                digest = bundle["integrity"]["digest"]
                left, right = st.columns(2)
                left.metric("Data provenance", "Synthetic demo only")
                right.metric("Integrity digest", digest[:16] + "…")
                st.download_button(
                    "Download demo evidence (JSON)",
                    data=serialized.encode("utf-8"),
                    file_name="shoir_ie_synthetic_demo_evidence.json",
                    mime="application/json",
                    use_container_width=True,
                    key="pitch_evidence_download_json",
                )
                outcome_rows = bundle["payload"].get("illustrative_outcome_review", [])
                if outcome_rows:
                    outcome_frame = pd.DataFrame(outcome_rows)
                    st.dataframe(outcome_frame, use_container_width=True, hide_index=True)
                    st.download_button(
                        "Download illustrative KPI review (CSV)",
                        data=outcome_frame.to_csv(index=False).encode("utf-8"),
                        file_name="shoir_ie_illustrative_outcome_review.csv",
                        mime="text/csv",
                        use_container_width=True,
                        key="pitch_evidence_download_csv",
                    )
                st.caption(
                    "SHA-256 covers the JSON payload. It is a tamper-evident file fingerprint, "
                    "not a digital signature, external audit or proof that the scenario is real."
                )
                st.caption(
                    "The pack deliberately records that no customer result, independent sign-off, "
                    "human approval or production connection is established by this demo."
                )

        with pilot_tab:
            st.markdown("#### A pilot that produces defensible evidence")
            protocol = pd.DataFrame(
                [
                    ["1 · Scope", "One process, one accountable process owner, one operational decision.", "Signed pilot scope"],
                    ["2 · Baseline", "Agree metric definition, unit, product mix, time window and source before intervention.", "Approved baseline dataset"],
                    ["3 · Method check", "Compare each important calculation with independent hand-checkable reference cases.", "Reference-case results and tolerances"],
                    ["4 · Intervention", "Record the chosen action, assumptions, constraints, approver and implementation date.", "Decision and approval record"],
                    ["5 · Measure", "Capture post-change data using the same KPI definition and comparable operating conditions.", "Dated post-intervention dataset"],
                    ["6 · Verify", "Calculate variance; document confounders and limitations; obtain customer/finance sign-off.", "Reviewed outcome and go/no-go"],
                ],
                columns=["Gate", "Required practice", "Evidence to retain"],
            )
            st.dataframe(protocol, use_container_width=True, hide_index=True)
            st.warning(
                "Do not publish savings or call an outcome verified until comparable post-change evidence "
                "has been reviewed and the customer/finance owner has approved the claim."
            )
            st.caption(
                "Recommended pilot measures: task preparation time, calculation agreement, "
                "scenarios evaluated, adoption, and one customer-selected operational KPI."
            )
