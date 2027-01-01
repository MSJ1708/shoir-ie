"""Reference checks for calculations that previously returned wrong or invented results.

Each expected value here is worked out independently of the code under test:
from the published NIOSH equation by hand, from the published AIAG ANOVA table,
or by counting a small example.
"""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings, strategies as st
from streamlit.testing.v1 import AppTest

from application_text import application_text

ROOT = Path(__file__).resolve().parents[1]

# AIAG Measurement Systems Analysis reference study: 10 parts, 3 appraisers, 3 trials.
AIAG = {
    "A": [
        [0.29, -0.56, 1.34, 0.47, -0.80, 0.02, 0.59, -0.31, 2.26, -1.36],
        [0.41, -0.68, 1.17, 0.50, -0.92, -0.11, 0.75, -0.20, 1.99, -1.25],
        [0.64, -0.58, 1.27, 0.64, -0.84, -0.21, 0.66, -0.17, 2.01, -1.31],
    ],
    "B": [
        [0.08, -0.47, 1.19, 0.01, -0.56, -0.20, 0.47, -0.63, 1.80, -1.68],
        [0.25, -1.22, 0.94, 1.03, -1.20, 0.22, 0.55, 0.08, 2.12, -1.62],
        [0.07, -0.68, 1.34, 0.20, -1.28, 0.06, 0.83, -0.34, 2.19, -1.50],
    ],
    "C": [
        [0.04, -1.38, 0.88, 0.14, -1.46, -0.29, 0.02, -0.46, 1.77, -1.49],
        [-0.11, -1.13, 1.09, 0.20, -1.07, -0.67, 0.01, -0.56, 1.45, -1.77],
        [-0.15, -0.96, 0.67, 0.11, -1.45, -0.49, 0.21, -0.49, 1.87, -2.16],
    ],
}


def aiag_study() -> pd.DataFrame:
    return pd.DataFrame([
        {"Part": part, "Operator": operator, "Measurement": value}
        for operator, trials in AIAG.items()
        for trial in trials
        for part, value in enumerate(trial, start=1)
    ])


def test_the_crossed_anova_reproduces_the_published_aiag_table():
    from shoir_target_engines import analyze_crossed_gage_rr

    records = [
        {"part": part, "operator": operator, "trial": trial, "measurement": value}
        for operator, trials in AIAG.items()
        for trial, row in enumerate(trials, start=1)
        for part, value in enumerate(row, start=1)
    ]
    table = analyze_crossed_gage_rr(records)["anova_table"].set_index("Source")
    assert table["Sum of squares"].round(4).tolist() == [88.3619, 3.1673, 0.3590, 2.7589]
    assert table["df"].tolist() == [9, 2, 18, 60]


def both_gage_functions():
    from industrial_platform import gage_rr
    from industrial_platform_excellence import gage_rr_extended

    return gage_rr, gage_rr_extended


@pytest.mark.parametrize("index", [0, 1])
def test_gage_rr_includes_the_operator_and_reports_study_variation(index):
    # Worked from the published ANOVA table, without pooling the interaction:
    # repeatability 0.04598, interaction max(0, (0.01994-0.04598)/3) = 0,
    # operator (1.58363-0.01994)/30 = 0.05212, part (9.81799-0.01994)/9 = 1.08867.
    grr_variance = 2.7589 / 60 + (3.1673 / 2 - 0.3590 / 18) / 30
    part_variance = (88.3619 / 9 - 0.3590 / 18) / 9
    total = grr_variance + part_variance
    result = both_gage_functions()[index](aiag_study())
    assert result["%GRR"] == pytest.approx(100 * math.sqrt(grr_variance / total), abs=0.01)
    assert result["%Contribution"] == pytest.approx(100 * grr_variance / total, abs=0.01)
    assert result["ndc"] == 4
    assert result["%GRR"] == pytest.approx(28.75, abs=0.05)


@pytest.mark.parametrize("index", [0, 1])
def test_an_operator_bias_makes_the_measurement_system_worse(index):
    gage = both_gage_functions()[index]
    study = aiag_study()
    biased = study.assign(Measurement=study["Measurement"] + study["Operator"].eq("C") * 2.0)
    assert gage(biased)["%GRR"] > gage(study)["%GRR"] + 20


@pytest.mark.parametrize("index", [0, 1])
def test_a_study_without_repeat_trials_is_refused_instead_of_reported_as_perfect(index):
    study = pd.DataFrame({
        "Part": [1, 1, 2, 2, 3, 3],
        "Operator": ["A", "B"] * 3,
        "Measurement": [10.1, 10.2, 11.0, 10.9, 9.9, 10.0],
    })
    with pytest.raises(ValueError, match="repeat"):
        both_gage_functions()[index](study)


@pytest.mark.parametrize("index", [0, 1])
def test_a_missing_reading_is_refused_instead_of_silently_dropped(index):
    study = aiag_study()
    study.loc[5, "Measurement"] = None
    with pytest.raises(ValueError, match="balanced|missing"):
        both_gage_functions()[index](study)


@settings(max_examples=40, deadline=None)
@given(
    scale=st.floats(0.01, 1000),
    shift=st.floats(-1000, 1000),
)
def test_gage_percentages_do_not_depend_on_the_measurement_unit(scale, shift):
    from industrial_platform import gage_rr

    study = aiag_study()
    moved = study.assign(Measurement=study["Measurement"] * scale + shift)
    assert gage_rr(moved)["%GRR"] == pytest.approx(gage_rr(study)["%GRR"], rel=1e-5)


def test_the_two_result_columns_are_one_whole():
    from industrial_platform import gage_rr

    result = gage_rr(aiag_study())
    assert result["%Contribution"] + result["%Part contribution"] == pytest.approx(100)
    assert result["%GRR"] ** 2 + result["%Part"] ** 2 == pytest.approx(100 ** 2)


# --- NIOSH lifting tab -------------------------------------------------------

def lifting_app():
    import streamlit as st

    import shoir_human_factors

    st.session_state.setdefault("ergonomic_tasks", [])
    shoir_human_factors.render_lifting_calculator()


def lifting_tab(**values) -> AppTest:
    at = AppTest.from_function(lifting_app, default_timeout=30).run()
    assert not at.exception
    settings_by_key = {
        "hf_load": 20.0, "hf_h_origin": 25.0, "hf_h_destination": 25.0,
        "hf_v_origin": 75.0, "hf_v_destination": 75.0,
        "hf_a_origin": 0.0, "hf_a_destination": 0.0, "hf_frequency": 5.0,
        "hf_coupling_origin": "Good", "hf_coupling_destination": "Good",
        **values,
    }
    duration = settings_by_key.pop("hf_duration", None)
    couplings = {k: settings_by_key.pop(k) for k in list(settings_by_key) if "coupling" in k}
    confirmed = settings_by_key.pop("hf_confirmed", True)
    for key, value in settings_by_key.items():
        at.number_input(key=key).set_value(value)
    for key, value in couplings.items():
        at.selectbox(key=key).set_value(value)
    if duration:
        at.selectbox(key="hf_duration").set_value(duration)
    if confirmed:
        at.checkbox(key="hf_confirmed").check()
    at.run()
    assert not at.exception
    return at


def metric(at: AppTest, label: str) -> str:
    return next(m.value for m in at.metric if m.label == label)


def test_the_lifting_limit_uses_the_long_shift_frequency_multiplier():
    # 23 kg x HM 1 x VM 1 x DM 1 x AM 1 x FM 0.35 x CM 1 = 8.05 kg. The old tab showed 13.80 kg.
    at = lifting_tab(hf_duration="More than 2 and up to 8 hours")
    assert metric(at, "Recommended Weight Limit (RWL)") == "8.05 kg"
    assert metric(at, "Lifting Index (LI)") == "2.48"


def test_duration_changes_the_limit():
    # FM at 5 lifts/min below 76.2 cm: 0.80 (1 h), 0.60 (2 h), 0.35 (8 h).
    limits = [
        metric(lifting_tab(hf_duration=label), "Recommended Weight Limit (RWL)")
        for label in ("Up to 1 hour", "More than 1 and up to 2 hours", "More than 2 and up to 8 hours")
    ]
    assert limits == ["18.40 kg", "13.80 kg", "8.05 kg"]


def test_the_worse_end_of_the_lift_sets_the_limit():
    # Destination HM = 25/40 = 0.625, so 8.05 kg drops to 5.03 kg.
    at = lifting_tab(hf_h_destination=40.0)
    assert metric(at, "Recommended Weight Limit (RWL)") == "5.03 kg"
    assert any("destination" in c.value.lower() for c in at.caption)


def test_no_limit_is_shown_until_the_method_is_confirmed_to_apply():
    at = lifting_tab(hf_confirmed=False)
    assert not at.metric
    assert not [b for b in at.button if b.key == "hf_log"]


def test_a_frequency_the_method_rejects_shows_no_number():
    at = lifting_tab(hf_frequency=12.0)
    assert not at.metric
    assert any("multiplier is zero" in e.value for e in at.error)
    assert not [b for b in at.button if b.key == "hf_log"]


def test_the_tab_never_calls_a_lift_safe():
    at = lifting_tab(hf_load=5.0)
    shown = " ".join(e.value for group in (at.success, at.info, at.warning, at.caption, at.markdown) for e in group)
    assert "at or below" in shown.lower()
    assert "safe lift" not in shown.lower() and "is safe" not in shown.lower()


def test_a_logged_assessment_records_the_method_and_the_inputs_that_set_it():
    at = lifting_tab()
    at.button(key="hf_log").click().run()
    assert not at.exception
    (row,) = at.session_state["ergonomic_tasks"]
    assert row["load_kg"] == 20.0 and row["rwl_kg"] == 8.05 and row["li"] == 2.48
    assert row["risk"] == "Above the recommended limit"
    assert row["frequency_per_min"] == 5.0 and row["duration"] == "More than 2 and up to 8 hours"
    assert "NIOSH" in row["method"]


@pytest.mark.parametrize("index, band", [
    (0.4, "At or below the recommended limit"),
    (1.0, "At or below the recommended limit"),
    (1.01, "Above the recommended limit"),
    (3.0, "Above the recommended limit"),
    (3.01, "Far above the recommended limit"),
])
def test_lifting_bands(index, band):
    from shoir_human_factors import lifting_band

    assert lifting_band(index) == band


@settings(max_examples=60, deadline=None)
@given(
    horizontal=st.floats(25, 60), vertical=st.floats(10, 160), angle=st.floats(0, 120),
    frequency=st.floats(0.2, 8), extra=st.floats(0.1, 3),
)
def test_a_harder_lift_never_gets_a_higher_limit(horizontal, vertical, angle, frequency, extra):
    from shoir_ergonomics import calculate_rnle_lifting_index

    def limit(**changes):
        inputs = dict(
            load_kg=10, horizontal_origin_cm=horizontal, horizontal_destination_cm=horizontal,
            vertical_origin_cm=vertical, vertical_destination_cm=vertical,
            asymmetry_origin_degrees=angle, asymmetry_destination_degrees=angle,
            frequency_lifts_per_minute=frequency, duration_hours=1,
            coupling_quality_origin="Good", coupling_quality_destination="Good",
            applicability_confirmed=True,
        )
        return calculate_rnle_lifting_index(**{**inputs, **changes})["recommended_weight_limit_kg"]

    base = limit()
    assert base <= 23.0
    assert limit(horizontal_destination_cm=horizontal + extra) <= base + 1e-9
    assert limit(asymmetry_origin_degrees=angle + extra) <= base + 1e-9
    assert limit(frequency_lifts_per_minute=frequency + extra / 3) <= base + 1e-9
    assert limit(duration_hours=8) <= limit(duration_hours=2) <= base
    assert limit(coupling_quality_origin="Poor") <= limit(coupling_quality_origin="Fair") <= base


# --- Posture tab -------------------------------------------------------------

def posture_app():
    import shoir_human_factors

    shoir_human_factors.render_posture_notice()


def test_the_posture_tab_gives_no_score_it_cannot_support():
    at = AppTest.from_function(posture_app, default_timeout=30).run()
    assert not at.exception
    assert not at.metric and not at.slider
    assert any("not available" in w.value for w in at.warning)


def test_the_invented_results_are_gone_from_the_application():
    # Every module, not only app.py: an invented figure must not survive by moving to another file.
    source = application_text()
    assert "94.2%" not in source
    assert "base_score / 3.0" not in source
    assert "0.60 if lifts_per_min" not in source


# --- Slotting ----------------------------------------------------------------

SLOTTING = [
    {"SKU": "SKU-A101", "Velocity (picks/wk)": 850, "Zone": "Zone A - Front Staging"},
    {"SKU": "SKU-B204", "Velocity (picks/wk)": 320, "Zone": "Zone B - Mid Aisle"},
    {"SKU": "SKU-C309", "Velocity (picks/wk)": 95, "Zone": "Zone C - High Bay Storage"},
    {"SKU": "SKU-D412", "Velocity (picks/wk)": 620, "Zone": "Zone A - Front Staging"},
]


def test_slotting_match_is_counted_from_the_table():
    from industrial_platform import slotting_velocity_match

    result = slotting_velocity_match(pd.DataFrame(SLOTTING))
    assert result["match_pct"] == 100.0

    # Swapping the fastest and slowest SKUs leaves 320 + 620 of 1,885 picks in the right zone.
    swapped = pd.DataFrame(SLOTTING)
    swapped.loc[0, "Zone"], swapped.loc[2, "Zone"] = swapped.loc[2, "Zone"], swapped.loc[0, "Zone"]
    result = slotting_velocity_match(swapped)
    assert result["match_pct"] == pytest.approx(100 * 940 / 1885)
    table = result["table"].set_index("SKU")
    assert table.loc["SKU-A101", "Velocity-ranked zone"] == "Zone A - Front Staging"
    assert table.loc["SKU-C309", "Velocity-ranked zone"] == "Zone C - High Bay Storage"
    assert table["In ranked zone"].tolist().count(False) == 2


def test_equal_velocities_do_not_count_against_the_layout():
    from industrial_platform import slotting_velocity_match

    tied = pd.DataFrame({
        "SKU": ["X", "Y"], "Velocity (picks/wk)": [50, 50], "Zone": ["Zone B", "Zone A"],
    })
    assert slotting_velocity_match(tied)["match_pct"] == 100.0


@pytest.mark.parametrize("rows, message", [
    ([], "at least one SKU"),
    ([{"SKU": "X", "Velocity (picks/wk)": None, "Zone": "Zone A"}], "pick velocity"),
    ([{"SKU": "X", "Velocity (picks/wk)": -4, "Zone": "Zone A"}], "pick velocity"),
    ([{"SKU": "X", "Velocity (picks/wk)": 0, "Zone": "Zone A"}], "picks"),
    ([{"SKU": "X", "Velocity (picks/wk)": 5, "Zone": ""}], "zone"),
])
def test_slotting_refuses_incomplete_data(rows, message):
    from industrial_platform import slotting_velocity_match

    frame = pd.DataFrame(rows, columns=["SKU", "Velocity (picks/wk)", "Zone"])
    with pytest.raises(ValueError, match=message):
        slotting_velocity_match(frame)


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.integers(1, 1000), st.sampled_from("ABC")), min_size=1, max_size=25))
def test_following_the_recommendation_reaches_a_full_match(rows):
    from industrial_platform import slotting_velocity_match

    frame = pd.DataFrame({
        "SKU": [f"S{i}" for i in range(len(rows))],
        "Velocity (picks/wk)": [v for v, _ in rows],
        "Zone": [z for _, z in rows],
    })
    first = slotting_velocity_match(frame)
    assert 0 <= first["match_pct"] <= 100
    moved = first["table"].assign(Zone=first["table"]["Velocity-ranked zone"])
    # The recommendation keeps the number of SKUs each zone holds today.
    assert moved["Zone"].value_counts().to_dict() == frame["Zone"].value_counts().to_dict()
    assert slotting_velocity_match(moved)["match_pct"] == pytest.approx(100.0)
