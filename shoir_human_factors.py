"""Lifting and posture screens for the Human Factors module.

The lifting numbers come only from ``shoir_ergonomics``, which holds the
published NIOSH tables. This file asks for the inputs that equation needs and
shows the result. It never shows a limit the method does not support.
"""
from __future__ import annotations

import uuid

import streamlit as st

from shoir_ergonomics import (
    NIOSH_RNLE_METHOD_VERSION,
    NIOSH_RNLE_SOURCE,
    calculate_rnle_lifting_index,
)

# The published frequency table has three duration columns.
DURATIONS = {
    "More than 2 and up to 8 hours": 8.0,
    "More than 1 and up to 2 hours": 2.0,
    "Up to 1 hour": 1.0,
}
COUPLINGS = ["Good", "Fair", "Poor"]
MULTIPLIERS = {
    "horizontal_multiplier": "Horizontal (HM)",
    "vertical_multiplier": "Vertical (VM)",
    "distance_multiplier": "Travel distance (DM)",
    "asymmetric_multiplier": "Twisting (AM)",
    "frequency_multiplier": "Frequency and duration (FM)",
    "coupling_multiplier": "Grip (CM)",
    "recommended_weight_limit_kg": "Weight limit (kg)",
}


def lifting_band(lifting_index: float) -> str:
    """Describe the index without claiming that any lift is safe."""
    if lifting_index <= 1.0:
        return "At or below the recommended limit"
    if lifting_index <= 3.0:
        return "Above the recommended limit"
    return "Far above the recommended limit"


def _endpoint_inputs(endpoint: str, vertical_default: float) -> dict[str, float | str]:
    name = endpoint.lower()
    st.markdown(f"**{endpoint}**")
    return {
        f"horizontal_{name}_cm": st.number_input(
            "Horizontal distance from ankles to hands (cm)", 0.0, 100.0, 35.0, 1.0, key=f"hf_h_{name}",
        ),
        f"vertical_{name}_cm": st.number_input(
            "Hand height above the floor (cm)", 0.0, 200.0, vertical_default, 1.0, key=f"hf_v_{name}",
        ),
        f"asymmetry_{name}_degrees": st.number_input(
            "Twist away from straight ahead (degrees)", 0.0, 180.0, 0.0, 5.0, key=f"hf_a_{name}",
        ),
        f"coupling_quality_{name}": st.selectbox(
            "Grip (coupling) quality", COUPLINGS, index=1, key=f"hf_coupling_{name}",
        ),
    }


def render_lifting_calculator() -> None:
    st.markdown("#### ⚖️ NIOSH Lifting Equation Calculator")
    st.caption(
        "Revised NIOSH Lifting Equation for one two-handed lifting task. Measure both the start and the end of "
        "the lift: the worse of the two sets the limit."
    )
    task, start, end = st.columns(3)
    with task:
        st.markdown("**Task**")
        load = st.number_input("Weight lifted (kg)", 0.1, 200.0, 18.5, 0.5, key="hf_load")
        frequency = st.number_input("Lifts per minute", 0.01, 30.0, 2.0, 0.5, key="hf_frequency")
        duration = st.selectbox(
            "Time spent lifting without a light-work break", list(DURATIONS), key="hf_duration",
            help="The longer the lifting continues, the lower the limit. If you are unsure, keep the longest option.",
        )
    with start:
        origin = _endpoint_inputs("Origin", 75.0)
    with end:
        destination = _endpoint_inputs("Destination", 125.0)

    confirmed = st.checkbox(
        "This is a single, two-handed, standing lift of a stable load on a firm, non-slip floor. The worker is not "
        "carrying, pushing, pulling, sitting, kneeling or working in a tight space.",
        key="hf_confirmed",
    )
    if not confirmed:
        st.info("Confirm that the method fits this task to see a weight limit. It does not apply to other kinds of lift.")
        return

    try:
        result = calculate_rnle_lifting_index(
            load_kg=load, frequency_lifts_per_minute=frequency, duration_hours=DURATIONS[duration],
            applicability_confirmed=confirmed, **origin, **destination,
        )
    except ValueError as exc:
        st.error(f"No weight limit can be given for this lift. {exc}")
        return

    limit = result["recommended_weight_limit_kg"]
    index = result["lifting_index"]
    band = lifting_band(index)
    left, right = st.columns(2)
    left.metric("Recommended Weight Limit (RWL)", f"{limit:.2f} kg")
    right.metric("Lifting Index (LI)", f"{index:.2f}")
    message = f"**{band}.** {result['interpretation']}"
    if index <= 1.0:
        st.info(message)
    elif index <= 3.0:
        st.warning(message)
    else:
        st.error(message)
    st.caption(f"The {result['limiting_endpoint']} of the lift sets this limit. {result['formula']}")

    with st.expander("Multipliers, assumptions and source"):
        st.table({
            "Factor": list(MULTIPLIERS.values()),
            **{
                endpoint.title(): [f"{values[key]:.3f}" for key in MULTIPLIERS]
                for endpoint, values in result["endpoint_results"].items()
            },
        })
        for note in result["warnings"]:
            st.markdown(f"- {note}")
        st.markdown(f"Source: [{NIOSH_RNLE_METHOD_VERSION}]({NIOSH_RNLE_SOURCE})")

    station = st.text_input("Workstation or task name", key="hf_station", max_chars=120)
    if st.button("📌 Log Assessment to Risk Register", use_container_width=True, key="hf_log"):
        task_id = f"T-{uuid.uuid4().hex[:6].upper()}"
        st.session_state.setdefault("ergonomic_tasks", []).append({
            "task_id": task_id,
            "station": station.strip() or "Not named",
            "load_kg": float(load),
            "rwl_kg": round(limit, 2),
            "li": round(index, 2),
            "risk": band,
            "frequency_per_min": float(frequency),
            "duration": duration,
            "limiting_end": result["limiting_endpoint"],
            "method": NIOSH_RNLE_METHOD_VERSION,
        })
        st.success(f"Assessment **{task_id}** added to the risk register.")


def render_posture_notice() -> None:
    st.markdown("#### 🦴 RULA / REBA posture scoring")
    st.warning(
        "Posture scoring is not available. An earlier version averaged three sliders and called the result a "
        "RULA/REBA level. That is not how either method works, so do not rely on scores recorded from it."
    )
    st.markdown(
        "Score the posture with the published RULA or REBA worksheet, and have a qualified ergonomist review the "
        "result before you change or approve a job."
    )


__all__ = ["lifting_band", "render_lifting_calculator", "render_posture_notice"]
