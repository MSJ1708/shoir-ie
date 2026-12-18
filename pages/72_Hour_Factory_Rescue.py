"""Presentation-ready 72-Hour Factory Rescue demonstration page."""
from __future__ import annotations

import plotly.express as px
import streamlit as st

from shoir_factory_rescue_demo import (
    ASSUMPTIONS,
    build_demo_events,
    build_factory_rescue_bundle,
    build_factory_rescue_excel,
    run_factory_rescue_demo,
)
from shoir_tool_registry import tier_allows_tool

st.set_page_config(
    page_title="72-Hour Factory Rescue | SHOIR-IE",
    page_icon="🏭",
    layout="wide",
)

username = str(st.session_state.get("current_user") or "")
authenticated = st.session_state.get("authenticated") is True
tier = str(st.session_state.get("user_tier") or "Starter")
if not authenticated or not username or username.casefold() in {"guest", "guest visitor", "unknown", "anonymous"}:
    st.error("Sign in to SHOIR-IE with an active authenticated account to open the Factory Rescue scenario.")
    st.stop()
if not tier_allows_tool(tier, "T071"):
    st.error("The complete Factory Rescue demonstration requires Enterprise-level simulation access.")
    st.caption("This page combines production recovery with the discrete-event simulation capability (T071).")
    st.stop()

if "factory_rescue_events" not in st.session_state:
    st.session_state["factory_rescue_events"] = build_demo_events()
if "factory_rescue_downtime_pct" not in st.session_state:
    st.session_state["factory_rescue_downtime_pct"] = 25
if "factory_rescue_margin_sar" not in st.session_state:
    st.session_state["factory_rescue_margin_sar"] = 18.0
if "factory_rescue_intervention_cost_sar" not in st.session_state:
    st.session_state["factory_rescue_intervention_cost_sar"] = 1500.0
if "factory_rescue_replications" not in st.session_state:
    st.session_state["factory_rescue_replications"] = 10

header_left, header_right = st.columns([5, 1])
with header_left:
    st.title("72-Hour Factory Rescue")
    st.caption("A guided, presentation-ready industrial engineering case · synthetic Saudi manufacturing example")
with header_right:
    if st.button("← Workbench", use_container_width=True, key="factory_rescue_back_workbench"):
        st.switch_page("pages/Industrial_Engineering_Workbench.py")

st.warning(
    "DEMONSTRATION DATA — This is a fictional case. The input records, model outputs and financial assumptions "
    "are synthetic / illustrative, not a customer's plant data, not achieved savings and not a validated production plan."
)

st.markdown(
    """
**The problem:** Three production lines are reviewed across a 72-hour window. The engineering question is
where to investigate first, how much good output might be recovered under a bounded downtime assumption,
and whether an additional parallel Assembly server improves queue performance in a separate process model.

**What the walkthrough demonstrates:** validate production events → calculate baseline OEE → compare recovery
scenarios → run a discrete-event queue experiment → inspect economic assumptions → export traceable evidence.
"""
)

with st.expander("Presentation settings and assumptions", expanded=True):
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        recovery_pct = st.slider(
            "Assumed downtime recovery (%)", 0, 75, int(st.session_state["factory_rescue_downtime_pct"]), 5,
            key="factory_rescue_downtime_pct_control",
        )
        st.session_state["factory_rescue_downtime_pct"] = recovery_pct
    with c2:
        margin = st.number_input(
            "Contribution margin assumption (SAR / good unit)",
            min_value=0.0,
            max_value=100000.0,
            value=float(st.session_state["factory_rescue_margin_sar"]),
            step=1.0,
            key="factory_rescue_margin_control",
        )
        st.session_state["factory_rescue_margin_sar"] = margin
    with c3:
        intervention_cost = st.number_input(
            "One-time intervention cost assumption (SAR)",
            min_value=0.0,
            max_value=100000000.0,
            value=float(st.session_state["factory_rescue_intervention_cost_sar"]),
            step=1000.0,
            key="factory_rescue_intervention_cost_control",
        )
        st.session_state["factory_rescue_intervention_cost_sar"] = intervention_cost
    with c4:
        replications = st.select_slider(
            "Simulation replications",
            options=[5, 10, 15, 20],
            value=int(st.session_state["factory_rescue_replications"]),
            key="factory_rescue_replications_control",
        )
        st.session_state["factory_rescue_replications"] = int(replications)

st.markdown("### 1 · Production evidence — 72-hour input table")
st.caption("Nine synthetic records: three lines × three 8-hour shifts. Replace them with approved, validated data before any operational use.")
edited_events = st.data_editor(
    st.session_state["factory_rescue_events"],
    use_container_width=True,
    hide_index=True,
    num_rows="dynamic",
    key="factory_rescue_events_editor",
    column_config={
        "Line": st.column_config.TextColumn("Production line"),
        "PlannedMin": st.column_config.NumberColumn("Planned minutes", min_value=1, step=1),
        "DowntimeMin": st.column_config.NumberColumn("Downtime minutes", min_value=0, step=1),
        "IdealCycleSec": st.column_config.NumberColumn("Ideal cycle (sec/unit)", min_value=0.001, step=1.0),
        "TotalCount": st.column_config.NumberColumn("Total output", min_value=0, step=1),
        "GoodCount": st.column_config.NumberColumn("Good output", min_value=0, step=1),
    },
)

run_left, run_right = st.columns([1, 4])
with run_left:
    run_clicked = st.button(
        "▶ Run full scenario",
        type="primary",
        use_container_width=True,
        key="factory_rescue_run",
    )
with run_right:
    st.caption("The scenario runs the existing OEE/capacity-recovery engine and existing discrete-event simulation engine. Results update only when you run.")

if run_clicked or "factory_rescue_result" not in st.session_state:
    try:
        result = run_factory_rescue_demo(
            edited_events,
            downtime_reduction_fraction=recovery_pct / 100.0,
            contribution_margin_sar=margin,
            intervention_cost_sar=intervention_cost,
            replications=int(replications),
            random_seed=42,
        )
        st.session_state["factory_rescue_events"] = edited_events.copy(deep=True)
        st.session_state["factory_rescue_result"] = result
        st.session_state["factory_rescue_run_signature"] = result["manifest"]["scenario_bundle_sha256"]
        st.success("Scenario run completed. Results below are model outputs for the current assumptions.")
    except Exception as exc:
        st.error(f"Scenario could not be completed: {type(exc).__name__}: {exc}")
        st.stop()

result = st.session_state["factory_rescue_result"]
summary = result["summary"]
st.caption(
    f"Latest run · {summary['line_count']} lines · {summary['shift_count']} shift records · "
    f"{replications} simulation replications · bundle SHA-256 {result['manifest']['scenario_bundle_sha256'][:16]}…"
)

st.markdown("### 2 · Executive result")
a, b, c, d = st.columns(4)
a.metric("Lowest calculated OEE", f"{summary['candidate_lowest_oee_pct']:.1f}%", summary["candidate_lowest_oee_line"])
b.metric("Estimated additional good units", f"{summary['estimated_additional_good_units']:.1f}", f"{summary['selected_downtime_recovery_pct']:.0f}% downtime recovery")
c.metric("DES queue wait reduction", f"{summary['des_queue_wait_reduction_pct']:.1f}%", "Separate FCFS model")
d.metric("Net contribution proxy", f"SAR {summary['net_contribution_proxy_sar']:,.0f}", "Illustrative assumptions only")

st.caption(
    "Interpretation guardrail: the lowest-OEE line is an investigation candidate, not confirmed proof of a physical bottleneck. "
    "The queue experiment is separate from the downtime-recovery arithmetic."
)

tab_overview, tab_recovery, tab_simulation, tab_decision, tab_evidence = st.tabs([
    "Baseline & OEE",
    "Recovery what-if",
    "Discrete-event simulation",
    "Decision brief",
    "Evidence & export",
])

with tab_overview:
    st.markdown("#### Baseline line performance")
    metrics = result["baseline_metrics"]
    left, right = st.columns([3, 2])
    with left:
        st.dataframe(metrics, use_container_width=True, hide_index=True)
    with right:
        fig = px.bar(
            metrics,
            x="Line",
            y="OEEPct",
            title="Calculated OEE by line · synthetic baseline",
            labels={"OEEPct": "OEE (%)"},
        )
        fig.update_layout(yaxis_range=[0, 100], height=350, margin=dict(l=10, r=10, t=55, b=10))
        st.plotly_chart(fig, use_container_width=True)
    st.info(
        f"Initial review candidate: **{summary['candidate_lowest_oee_line']}** at "
        f"**{summary['candidate_lowest_oee_pct']:.1f}% OEE**. Confirm the physical constraint with throughput, "
        "routing, WIP/queues and resource data; lowest OEE alone does not establish a bottleneck."
    )

with tab_recovery:
    st.markdown("#### Bounded downtime recovery cases")
    st.caption("The study assumes observed performance and quality remain unchanged during recovered time.")
    scenarios = result["scenario_comparison"]
    fig = px.line(
        scenarios,
        x="Downtime recovery assumption (%)",
        y="Estimated additional good units",
        markers=True,
        title="Estimated additional good units under alternative recovery assumptions",
    )
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=55, b=10))
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(scenarios, use_container_width=True, hide_index=True)
    st.markdown("#### Selected case by line")
    st.dataframe(result["selected_recovery"], use_container_width=True, hide_index=True)
    st.caption(
        "These are simulated what-if estimates, not forecasts. Validate downtime reason codes, staffing, material availability, "
        "product mix, demand and setup constraints before relying on an intervention estimate."
    )

with tab_simulation:
    st.markdown("#### Separate queue experiment: add one parallel Assembly server")
    st.caption(
        "FCFS serial process route · exponential arrivals/service · seeded replications. "
        "This model does not share inputs with the OEE recovery engine and does not simulate failures, setups, rework or alternate routes."
    )
    sim = result["des_comparison"]
    c1, c2 = st.columns(2)
    with c1:
        st.metric(
            "Baseline average queue wait",
            f"{summary['baseline_des_average_queue_wait_minutes']:.2f} min",
        )
        st.metric(
            "Baseline throughput",
            f"{summary['baseline_des_throughput_jobs_per_minute']:.3f} jobs/min",
        )
    with c2:
        st.metric(
            "Intervention average queue wait",
            f"{summary['intervention_des_average_queue_wait_minutes']:.2f} min",
            f"{summary['des_queue_wait_reduction_pct']:.1f}% modeled reduction",
        )
        st.metric(
            "Intervention throughput",
            f"{summary['intervention_des_throughput_jobs_per_minute']:.3f} jobs/min",
        )
    st.dataframe(sim, use_container_width=True, hide_index=True)
    chart = px.bar(
        sim,
        x="Queue scenario",
        y="Average total queue wait (minutes)",
        title="Modeled average queue wait",
    )
    chart.update_layout(height=350, margin=dict(l=10, r=10, t=55, b=10))
    st.plotly_chart(chart, use_container_width=True)
    with st.expander("Replication results and station diagnostics"):
        st.markdown("**Baseline replications**")
        st.dataframe(result["des_baseline_replications"], use_container_width=True, hide_index=True)
        st.markdown("**Intervention replications**")
        st.dataframe(result["des_recovery_replications"], use_container_width=True, hide_index=True)
        st.markdown("**Baseline station utilization**")
        st.dataframe(result["des_baseline_stations"], use_container_width=True, hide_index=True)
        st.markdown("**Intervention station utilization**")
        st.dataframe(result["des_recovery_stations"], use_container_width=True, hide_index=True)

with tab_decision:
    st.markdown("#### Proposed decision sequence — human approval required")
    st.write("1. **Investigate " + summary["candidate_lowest_oee_line"] + "**: review reason-coded downtime, product mix, output and good-count definitions.")
    st.write("2. **Verify the physical constraint**: compare routing, throughput, WIP/queue and downstream capacity; do not infer a bottleneck from OEE alone.")
    st.write("3. **Test a controlled recovery pilot**: validate whether the selected downtime reduction is feasible with operations, maintenance, materials, quality and safety owners.")
    st.write("4. **Validate the Assembly capacity hypothesis**: check staffing, work content, layout, parts and inspection coverage before approving a second server.")
    st.write("5. **Measure actual before/after performance**: retain timestamps, source files, approved KPI definitions, implementation cost and reviewer sign-off.")
    st.markdown("#### Economic assumptions")
    econ = pd.DataFrame([
        {"Item": "Contribution margin per good unit", "Value": f"SAR {summary['contribution_margin_assumption_sar_per_unit']:,.2f}", "Type": "User-entered assumption"},
        {"Item": "Estimated additional good units", "Value": f"{summary['estimated_additional_good_units']:,.1f}", "Type": "Simulated from downtime assumption"},
        {"Item": "Gross contribution proxy", "Value": f"SAR {summary['gross_contribution_proxy_sar']:,.2f}", "Type": "Illustrative model output"},
        {"Item": "One-time intervention cost", "Value": f"SAR {summary['intervention_cost_assumption_sar']:,.2f}", "Type": "User-entered assumption"},
        {"Item": "Net contribution proxy", "Value": f"SAR {summary['net_contribution_proxy_sar']:,.2f}", "Type": "Not realized savings / not an ROI forecast"},
    ])
    st.dataframe(econ, use_container_width=True, hide_index=True)
    st.markdown("#### Presenter talk track")
    st.markdown(result["presenter_brief"])

with tab_evidence:
    st.markdown("#### Traceability")
    st.json({
        "source": result["manifest"].get("source_name"),
        "source_type": result["manifest"].get("data_provenance"),
        "formula_version": result["manifest"].get("formula_version"),
        "input_sha256": result["manifest"].get("input_sha256"),
        "result_sha256": result["manifest"].get("result_sha256"),
        "scenario_bundle_sha256": result["manifest"].get("scenario_bundle_sha256"),
        "scenario_classification": result["manifest"].get("scenario_classification"),
        "financial_classification": result["manifest"]["financial_assumptions"]["classification"],
    })
    st.markdown("#### Assumptions and limitations")
    for item in result["assumptions"]:
        st.write(f"• {item}")
    for item in result["des_limitations"]:
        st.write(f"• DES: {item}")

    excel_bytes = build_factory_rescue_excel(result)
    bundle_bytes = build_factory_rescue_bundle(result)
    st.download_button(
        "📊 Download scenario evidence workbook (.xlsx)",
        data=excel_bytes,
        file_name="72_hour_factory_rescue_evidence.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        use_container_width=True,
        key="factory_rescue_workbook",
    )
    st.download_button(
        "📦 Download complete presentation evidence bundle (.zip)",
        data=bundle_bytes,
        file_name="72_hour_factory_rescue_presentation_pack.zip",
        mime="application/zip",
        use_container_width=True,
        key="factory_rescue_bundle",
    )
    st.download_button(
        "📝 Download presenter brief (.md)",
        data=result["presenter_brief"].encode("utf-8"),
        file_name="72_hour_factory_rescue_presenter_brief.md",
        mime="text/markdown",
        use_container_width=True,
        key="factory_rescue_presenter_brief",
    )

st.divider()
st.caption(
    "Release boundary: a working synthetic demonstration is suitable for explaining the workflow and discussing methods. "
    "It is not evidence that all SHOIR-IE tools are end-to-end production-verified."
)
