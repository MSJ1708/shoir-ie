import json

import pandas as pd
import pytest

from shoir_shadowshift import (
    CAUSES, EVENT_TYPES, add_event, calculate_loss_metrics, clean_event_frame,
    create_study, ensure_shadowshift_schema, list_experiments, list_studies, load_events,
    rank_next_experiments, record_experiment_result, save_analysis_snapshot, save_experiment,
    load_snapshots, replace_events, require_event_numbers, update_study,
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
    assert row["Evidence source"] == "Not stated"  # Nobody said that it was an operator's report.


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
    with pytest.raises(ValueError, match="'stable-event' is there more than once"):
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
    assert pd.isna(row["Evidence strength (1-5)"])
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
    assert at.session_state["shadowshift_loss_summary_df"].empty  # No events: no table of zeros.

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
    # Nobody has said how long the process was watched: nothing is projected, also once a cost is entered.
    assert shown["Projected labor hours / shift"] == shown["Scenario stress increment"] == "n/a"
    assert at.session_state["shadowshift_loss_summary_df"]["Status"].tolist() == ["Observed"] * 3
    next(n for n in at.number_input if n.label.startswith("Loaded labor cost")).set_value(50.0)
    next(b for b in at.button if b.label == "Save study settings").click().run()
    assert {m.label: m.value for m in at.metric}["Annual gross labor exposure"] == "n/a" and any("window was not entered" in i.value for i in at.info)
    next(n for n in at.number_input if n.label.startswith("Observed window")).set_value(60.0)
    next(b for b in at.button if b.label == "Save study settings").click().run()
    # 55 person-minutes in a 60-minute window, 8-hour shifts, 250 shifts, SAR 50: 55/60 x 8 x 250 x 50 = 91,667.
    assert {m.label: m.value for m in at.metric}["Annual gross labor exposure"] == "SAR 91,667"


def _signed_in_study():
    """The page of a signed-in user with one study, and the file that holds the records of that user."""
    from streamlit.testing.v1 import AppTest
    from shoir_records import records_path_for
    at = AppTest.from_function(_study_page, default_timeout=60)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "synthetic-user"
    at.run()  # The first visit makes the file and an empty study.
    db = records_path_for("synthetic-user")
    return at, db, list_studies("synthetic-user", db_path=db)["study_id"].iloc[0]


def test_an_empty_new_line_of_the_editor_is_not_saved_as_an_event(tmp_path, monkeypatch):
    import streamlit as st
    monkeypatch.chdir(tmp_path)
    at, db, study = _signed_in_study()
    replace_events(study, "synthetic-user", _events().iloc[[0]], db_path=db)
    # AppTest cannot type into the editor, so it gives back the log with what a user adds.
    added = {}
    monkeypatch.setattr(st, "data_editor", lambda frame, **_: pd.concat([frame, pd.DataFrame([added], columns=frame.columns)], ignore_index=True))
    at.run()
    next(b for b in at.button if b.label.endswith("Save log edits")).click().run()
    assert not at.exception and len(load_events(study, "synthetic-user", db_path=db)) == 1
    added["Station"] = "B"  # A line that somebody began and did not finish.
    next(b for b in at.button if b.label.endswith("Save log edits")).click().run()
    assert any("event row 2" in e.value for e in at.error) and len(load_events(study, "synthetic-user", db_path=db)) == 1


def test_what_a_log_does_not_say_is_kept_as_not_stated(tmp_path):
    db = str(tmp_path / "shadowshift.sqlite")
    study = create_study("alice", db_path=db)
    log = _events().drop(columns=["Evidence strength (1-5)", "Evidence source"])
    replace_events(study, "alice", log, db_path=db)
    stored = load_events(study, "alice", db_path=db)
    assert stored["Evidence strength (1-5)"].isna().all() and set(stored["Evidence source"]) == {"Not stated"} and set(stored["Observed at"]) == {""}
    metrics = calculate_loss_metrics(stored, 60)
    assert metrics["mean_evidence_strength"] is None and metrics["high_evidence_events"] == 0
    ranked = rank_next_experiments(stored)
    assert ranked["Mean evidence (1-5)"].isna().all() and ranked["Evidence gap"].eq(1).all()
    half = stored.assign(**{"Suspected cause": CAUSES[0], "Evidence strength (1-5)": [4, None]})
    assert rank_next_experiments(half)["Evidence gap"].tolist() == [pytest.approx(0.6)]  # 4 of the 10 points that two events can have.
    replace_events(study, "alice", stored, db_path=db)  # Saved once more, it still says nothing.
    assert load_events(study, "alice", db_path=db)["Evidence strength (1-5)"].isna().all()


@pytest.mark.parametrize("column, value", [
    ("Evidence strength (1-5)", "abc"), ("Evidence strength (1-5)", 9), ("Evidence strength (1-5)", 2.5),
    ("Observed at", "yesterday"), ("Observed at", "03/04/2026"), ("Observed at", "14:30"), ("Observed at", 46115), ("Observed at", "Fri 03/04/2026"), ("Observed at", "03/04/26 1430"), ("Observed at", "03/04/26 at 1430"), ("Observed at", "10:30 03/04/2026"),
    ("Observed at", "03 04 2026"), ("Observed at", "3,4,2026"), ("Observed at", 2026.5),
    ("People affected", 20_000), ("Interruption min", 600_000_000),
])
def test_what_is_written_but_not_usable_is_refused(column, value):
    log = _events().astype(object)
    log["Observed at"] = pd.Series(["2026-04-03 14:30", "13/04/2026"], dtype=object)  # The second can only be 13 April.
    require_event_numbers(log)
    log.loc[1, column] = value
    with pytest.raises(ValueError, match=r"event row 2"):
        require_event_numbers(log)


def test_a_readable_time_is_kept():
    log = _events()
    log["Observed at"] = ["2026-04-03 14:30", pd.Timestamp("2026-04-13")]
    assert [t[:16] for t in clean_event_frame(log)["Observed at"]] == ["2026-04-03T14:30", "2026-04-13T00:00"]


def test_two_columns_for_one_thing_and_an_id_of_another_study_are_refused_in_words(tmp_path):
    with pytest.raises(ValueError, match="'Interruption min' and 'interruption_minutes'"):
        require_event_numbers(_events().assign(interruption_minutes=1))
    db = str(tmp_path / "shadowshift.sqlite")
    first, second = create_study("alice", db_path=db), create_study("alice", db_path=db)
    log = _events().assign(**{"Event ID": ["E1", "E2"]})
    replace_events(first, "alice", log, db_path=db)
    with pytest.raises(ValueError, match="'E1' is already used in another study"):
        replace_events(second, "alice", log, db_path=db)
    assert len(load_events(first, "alice", db_path=db)) == 2


@pytest.mark.parametrize("window", [None, 0, float("nan")])
def test_nothing_is_projected_without_an_observed_window(window):
    result = calculate_loss_metrics(_events(), window, 480, 250, 50, 1.5)
    assert result["observed_elapsed_burden_minutes"] == 40
    for key in ("projected_elapsed_burden_minutes_per_shift", "projected_labor_hours_per_shift", "annual_projected_labor_hours",
                "annual_gross_labor_exposure_sar", "modeled_downstream_extra_minutes_per_shift"):
        assert result[key] is None


@pytest.mark.parametrize("change", [{"observations_completed": 0}, {"control_value": None}, {"test_value": float("nan")}])
def test_a_result_that_nobody_measured_is_not_stored(tmp_path, change):
    db = str(tmp_path / "shadowshift.sqlite")
    study = create_study("alice", db_path=db)
    experiment = save_experiment(study, "alice", {"hypothesis": "h"}, db_path=db)
    with pytest.raises(ValueError, match="Enter "):
        record_experiment_result(experiment, study, "alice", {"control_value": 0, "test_value": 2, "observations_completed": 5, **change}, db_path=db)
    assert list_experiments(study, "alice", db_path=db).iloc[0]["Status"] == "Planned"


def test_the_screen_does_not_store_an_empty_result(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    at, db, study = _signed_in_study()
    save_experiment(study, "synthetic-user", {"hypothesis": "h"}, db_path=db)
    at.run()
    next(b for b in at.button if b.label == "Save measured result").click().run()
    assert not at.exception and any("The result was not saved" in e.value for e in at.error)
    assert list_experiments(study, "synthetic-user", db_path=db).iloc[0]["Status"] == "Planned"


def test_ids_are_compared_as_they_are_stored(tmp_path):
    db = str(tmp_path / "shadowshift.sqlite")
    study = create_study("alice", db_path=db)
    with pytest.raises(ValueError, match="more than once"):
        replace_events(study, "alice", _events().assign(**{"Event ID": ["x" * 64 + "1", "x" * 64 + "2"]}), db_path=db)
    # A column of numbers with a gap is read as 9.0.
    assert clean_event_frame(_events().assign(**{"Event ID": [9.0, float("nan")]}))["Event ID"].iloc[0] == "9"


def test_a_source_that_is_not_in_the_list_is_kept_in_the_notes():
    once = clean_event_frame(_events().assign(**{"Evidence source": ["Sensor 4", "operator report"]}))
    assert once["Evidence source"].tolist() == ["Not stated", "Operator report"]
    assert clean_event_frame(once)["Notes"].tolist() == ["Source in the log: Sensor 4. Observed", "Observed"]


def test_an_empty_result_of_an_earlier_version_is_not_shown_as_measured(tmp_path):
    from shoir_records import connect_records
    db = str(tmp_path / "shadowshift.sqlite")
    study = create_study("alice", db_path=db)
    old, real = (save_experiment(study, "alice", {"hypothesis": h}, db_path=db) for h in "ab")
    record_experiment_result(real, study, "alice", {"control_value": 0, "test_value": 0, "observations_completed": 3}, db_path=db)
    with connect_records(db) as conn:
        conn.execute("UPDATE shadowshift_experiments SET status='Measured', result_json=? WHERE experiment_id=?",
                     (json.dumps({"control_value": 0.0, "test_value": 0.0, "observations_completed": 0}), old))
    shown = list_experiments(study, "alice", db_path=db).set_index("Experiment ID")["Status"]
    assert shown[old] == "No observations recorded" and shown[real] == "Measured"


def test_the_form_shows_what_was_entered_and_not_the_zeros_of_an_untouched_form():
    from shoir_shadowshift import _entered_result
    untouched = {"control_value": 0.0, "test_value": 0.0, "observations_completed": 0, "conclusion": "Inconclusive", "notes": ""}
    assert _entered_result(json.dumps(untouched)) == {} and _entered_result(None) == {} and _entered_result("[1]") == {}
    for part in ({"control_value": 12.5, "test_value": 9.1}, {"notes": "5 cycles by stopwatch"}, {"observations_completed": 3}):
        assert _entered_result(json.dumps({**untouched, **part})) == {**untouched, **part}


def test_a_date_with_the_year_first_is_read_with_any_time():
    log = clean_event_frame(_events().assign(**{"Observed at": ["2026-04-03 10:30", "2026/04/03 09:08:07"]}))
    assert log["Observed at"].tolist() == ["2026-04-03T10:30:00+00:00", "2026-04-03T09:08:07+00:00"]


def test_the_report_has_null_for_what_is_not_stated():
    from shoir_shadowshift import _records
    log = clean_event_frame(_events().drop(columns="Evidence strength (1-5)"))
    for table, field in ((log, "Evidence strength (1-5)"), (rank_next_experiments(log), "Mean evidence (1-5)")):
        assert json.loads(json.dumps(_records(table), allow_nan=False))[0][field] is None


def test_more_minutes_than_the_window_are_pointed_out(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    at, db, study = _signed_in_study()
    replace_events(study, "synthetic-user", _events(), db_path=db)  # 40 minutes.
    for window, warned in ((40, False), (39, True)):
        update_study(study, "synthetic-user", {"observation_window_min": window}, db_path=db)
        at.run()
        assert any("more than the observed window" in w.value for w in at.warning) == warned


def test_a_saved_event_that_blocks_an_import_is_said_to_be_the_saved_one(tmp_path, monkeypatch):
    from shoir_records import connect_records
    monkeypatch.chdir(tmp_path)
    at, db, study = _signed_in_study()
    replace_events(study, "synthetic-user", _events().iloc[[0]], db_path=db)
    with connect_records(db) as conn:
        conn.execute("UPDATE shadowshift_events SET interruption_min=5e8")
    at.run()
    at.file_uploader[0].upload("log.csv", b"Interruption min,Recovery min,People affected\n1,1,1\n", "text/csv").run()
    next(b for b in at.button if b.label == "Append imported events").click().run()
    assert any("already in this study" in e.value for e in at.error)
