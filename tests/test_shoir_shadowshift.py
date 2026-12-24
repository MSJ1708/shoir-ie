import json
import sqlite3

import pandas as pd
import pytest

from shoir_shadowshift import (
    CAUSES, EVENT_TYPES, add_event, calculate_loss_metrics, clean_event_frame,
    create_study, ensure_shadowshift_schema, list_experiments, list_studies, load_events,
    rank_next_experiments, record_experiment_result, save_analysis_snapshot, save_experiment,
    load_snapshots, replace_events, require_event_numbers,
)


def _events():
    return pd.DataFrame([
        {"Event type": "Waiting / blocked", "Station": "A", "Interruption min": 10, "Recovery min": 5,
         "People affected": 2, "Suspected cause": "Material / tool availability",
         "Evidence strength (1-5)": 3, "Evidence source": "Direct observation", "Notes": "Observed"},
        {"Event type": "Equipment stop / reset", "Station": "B", "Interruption min": 20, "Recovery min": 5,
         "People affected": 1, "Suspected cause": "Equipment / reset",
         "Evidence strength (1-5)": 4, "Evidence source": "Machine / system log", "Notes": "Observed"},
    ])


def test_metrics_separate_interruption_recovery_and_modelled_stress():
    result = calculate_loss_metrics(_events(), 60, 480, 250, 50, 1.5)
    assert result["interruption_minutes_observed"] == 30
    assert result["recovery_minutes_observed"] == 10
    assert result["observed_elapsed_burden_minutes"] == 40
    assert result["people_weighted_labor_minutes_observed"] == 55
    assert result["projected_elapsed_burden_minutes_per_shift"] == 320
    assert result["modeled_downstream_extra_minutes_per_shift"] == 160
    assert result["projected_labor_hours_per_shift"] == 55 / 60 * 8
    assert result["annual_gross_labor_exposure_sar"] == (55 / 60 * 8) * 250 * 50
    assert result["is_extrapolation"] is True


def test_empty_events_give_zero_exposure():
    result = calculate_loss_metrics(pd.DataFrame(), 60, 480, 250, 50, 2)
    assert result["event_count"] == 0
    assert result["observed_elapsed_burden_minutes"] == 0
    assert result["annual_gross_labor_exposure_sar"] == 0
    assert result["modeled_downstream_extra_minutes_per_shift"] == 0
    assert result["is_extrapolation"] is False


def test_event_normalization_bounds_invalid_values():
    d = clean_event_frame(pd.DataFrame([{
        "Event type": "bogus", "Station": "X", "Interruption min": -5, "Recovery min": "bad",
        "People affected": 0, "Suspected cause": "unmapped", "Evidence strength (1-5)": 99,
        "Evidence source": "web", "Notes": "test",
    }]))
    row = d.iloc[0]
    assert row["Event type"] == "Other / unclassified"
    assert row["Interruption min"] == 0
    assert row["Recovery min"] == 0
    assert row["People affected"] == 1
    assert row["Suspected cause"] == "Unknown / not yet tested"
    assert row["Evidence strength (1-5)"] == 5
    assert row["Evidence source"] == "Operator report"


def test_next_experiment_has_baseline_recommendation_without_events():
    ranked = rank_next_experiments(pd.DataFrame())
    assert ranked.iloc[0]["Cause"] == "Unknown / not yet tested"
    assert ranked.iloc[0]["Priority score (relative)"] == 100
    assert "next 5 events" in ranked.iloc[0]["Recommended test"]


def test_observed_causes_produce_ranked_test_candidates():
    ranked = rank_next_experiments(_events())
    assert ranked.iloc[0]["Priority score (relative)"] == 100
    assert ranked["Cause"].isin(CAUSES).all()
    assert ranked["Rank"].tolist() == list(range(1, len(ranked) + 1))
    assert ranked["Effort min"].gt(0).all()


def test_study_and_experiment_persistence_is_owner_scoped(tmp_path):
    db = str(tmp_path / "shadowshift.sqlite")
    ensure_shadowshift_schema(db)
    study_id = create_study("alice", db_path=db)
    assert len(list_studies("alice", db_path=db)) == 1
    assert list_studies("bob", db_path=db).empty
    add_event(study_id, "alice", {
        "Event type": EVENT_TYPES[0], "Station": "A", "Interruption min": 2, "Recovery min": 1,
        "People affected": 1, "Suspected cause": CAUSES[0], "Evidence strength (1-5)": 3,
        "Evidence source": "Direct observation", "Notes": "test",
    }, db_path=db)
    assert len(load_events(study_id, "alice", db_path=db)) == 1
    assert load_events(study_id, "bob", db_path=db).empty
    eid = save_experiment(study_id, "alice", {
        "hypothesis": "Testable hypothesis", "comparison_condition": "Current method",
        "test_condition": "Checklist", "primary_metric": "Recovery", "unit": "min",
        "target_n": 5, "planned_minutes": 20, "expected_direction": "Decrease",
    }, db_path=db)
    result = {"control_value": 4, "test_value": 2, "unit": "min", "observations_completed": 5,
              "conclusion": "Supports hypothesis", "notes": "Small pilot"}
    assert record_experiment_result(eid, study_id, "alice", result, db_path=db)
    assert not record_experiment_result(eid, study_id, "bob", result, db_path=db)
    data = list_experiments(study_id, "alice", db_path=db)
    assert len(data) == 1
    assert data.iloc[0]["Status"] == "Measured"
    assert json.loads(data.iloc[0]["Result"])["test_value"] == 2



def test_event_replacement_is_atomic_when_import_contains_duplicate_ids(tmp_path):
    db = str(tmp_path / "shadowshift.sqlite")
    ensure_shadowshift_schema(db)
    study_id = create_study("alice", db_path=db)
    original = _events().iloc[[0]].copy()
    original["Event ID"] = "stable-event"
    assert replace_events(study_id, "alice", original, db_path=db) == 1
    before = load_events(study_id, "alice", db_path=db)

    invalid_replacement = pd.concat([original, original], ignore_index=True)
    with pytest.raises(sqlite3.IntegrityError):
        replace_events(study_id, "alice", invalid_replacement, db_path=db)

    after = load_events(study_id, "alice", db_path=db)
    pd.testing.assert_frame_equal(before, after)


def test_snapshots_are_owner_scoped_and_hash_normalized_event_evidence(tmp_path):
    db = str(tmp_path / "shadowshift.sqlite")
    ensure_shadowshift_schema(db)
    study_id = create_study("alice", db_path=db)
    events = _events()
    snapshot_id, evidence_hash = save_analysis_snapshot(
        study_id, "alice", {"observation_window_min": 60},
        {"observed_burden_min": 40}, events, db_path=db,
    )
    assert len(evidence_hash) == 64
    assert snapshot_id in set(load_snapshots(study_id, "alice", db_path=db)["Snapshot ID"])
    assert load_snapshots(study_id, "bob", db_path=db).empty


def test_cross_owner_event_mutations_are_rejected(tmp_path):
    db = str(tmp_path / "shadowshift.sqlite")
    ensure_shadowshift_schema(db)
    study_id = create_study("alice", db_path=db)
    with pytest.raises(ValueError, match="current owner"):
        add_event(study_id, "bob", _events().iloc[0].to_dict(), db_path=db)
    with __import__("pytest").raises(ValueError, match="current owner"):
        replace_events(study_id, "bob", _events(), db_path=db)



def test_non_finite_measurements_are_normalized_before_projection():
    frame = clean_event_frame(pd.DataFrame([{
        "Event type": EVENT_TYPES[0],
        "Station": "A",
        "Interruption min": float("inf"),
        "Recovery min": float("-inf"),
        "People affected": float("inf"),
        "Evidence strength (1-5)": float("inf"),
    }]))
    row = frame.iloc[0]
    assert row["Interruption min"] == 0
    assert row["Recovery min"] == 0
    assert row["People affected"] == 1
    assert row["Evidence strength (1-5)"] == 3
    metrics = calculate_loss_metrics(frame, 60, 480, 250, 50, 2)
    assert metrics["observed_elapsed_burden_minutes"] == 0
    assert metrics["annual_gross_labor_exposure_sar"] == 0


@pytest.mark.parametrize("rate", [0, None, -5, float("nan"), "abc"])
def test_no_money_figure_without_a_labor_cost(rate):
    result = calculate_loss_metrics(_events(), 60, 480, 250, rate, 1)
    assert result["annual_gross_labor_exposure_sar"] is None
    assert result["annual_projected_labor_hours"] == pytest.approx(55 / 60 * 8 * 250)  # The hours do not need a rate.


@pytest.mark.parametrize("column, value", [
    ("Interruption min", None), ("Interruption min", "ten"), ("Interruption min", -1), ("Interruption min", float("inf")),
    ("Recovery min", None), ("People affected", None), ("People affected", 0), ("People affected", 1.5),
])
def test_an_event_with_a_missing_number_is_refused_and_its_row_named(column, value):
    log = _events().astype({column: object})
    require_event_numbers(log)
    log.loc[1, column] = value
    with pytest.raises(ValueError, match=f"'{column}'.*event row 2"):
        require_event_numbers(log)


def test_a_log_without_the_minutes_is_refused_and_other_spellings_are_read():
    with pytest.raises(ValueError, match="needs a column 'Recovery min'"):
        require_event_numbers(_events().drop(columns="Recovery min"))
    spelled = _events().rename(columns={"Interruption min": "interruption_minutes", "People affected": "Headcount"})
    require_event_numbers(pd.concat([spelled, pd.DataFrame([{}])]))  # With an empty last line.


def _study_page():
    import shoir_shadowshift as shadow
    shadow.render_shadowshift("Enterprise Plus Tier", "synthetic-user")


def test_the_screen_refuses_an_incomplete_log_and_shows_no_money_without_a_cost(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.chdir(tmp_path)
    at = AppTest.from_function(_study_page, default_timeout=60).run()
    assert not at.exception

    def import_log(text):
        at.file_uploader[0].upload("log.csv", text.encode(), "text/csv").run()
        next(b for b in at.button if b.label == "Append imported events").click().run()
        assert not at.exception
        return {m.label: m.value for m in at.metric}

    shown = import_log("Station,Interruption min,Recovery min,People affected\nA,10,5,2\nB,,5,1\n")
    assert shown["Observed events"] == "0" and any("event row 2" in e.value for e in at.error)
    shown = import_log("Station,Interruption min,Recovery min,People affected\nA,10,5,2\nB,20,5,1\n")
    assert shown["Observed events"] == "2" and shown["Interruption"] == "30.0 min"
    assert shown["Annual gross labor exposure"] == "n/a" and any("No labor cost" in i.value for i in at.info)
    next(n for n in at.number_input if n.label.startswith("Loaded labor cost")).set_value(50.0)
    next(b for b in at.button if b.label == "Save study settings").click().run()
    # 55 person-minutes in a 60-minute window, 8-hour shifts, 250 shifts, SAR 50: 55/60 x 8 x 250 x 50 = 91,667.
    assert {m.label: m.value for m in at.metric}["Annual gross labor exposure"] == "SAR 91,667"
