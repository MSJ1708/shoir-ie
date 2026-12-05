"""Unit tests for tool-neutral simulation companion workflows."""
import io
import zipfile

import pandas as pd
import pytest

from shoir_simulation_companion import (
    build_experiment_plan_bundle,
    build_simulation_companion_bundle,
    build_native_simulation_evidence_bundle,
    summarize_simulation_replications,
    validate_simulation_output_import,
)


def _outputs():
    return pd.DataFrame([
        {"run_id":"R1","scenario_id":"base","replication":1,"metric_name":"throughput","metric_value":10,"unit":"units/hour","software_name":"Example DES","software_version":"1.0"},
        {"run_id":"R1","scenario_id":"base","replication":2,"metric_name":"throughput","metric_value":12,"unit":"units/hour","software_name":"Example DES","software_version":"1.0"},
        {"run_id":"R1","scenario_id":"stress","replication":1,"metric_name":"throughput","metric_value":7,"unit":"units/hour","software_name":"Example DES","software_version":"1.0"},
        {"run_id":"R1","scenario_id":"stress","replication":2,"metric_name":"throughput","metric_value":9,"unit":"units/hour","software_name":"Example DES","software_version":"1.0"},
    ])


def test_import_and_replication_summary_calculate_means_and_intervals():
    frame = _outputs()
    assert validate_simulation_output_import(frame)["status"] == "STRUCTURE_VALIDATED_ONLY"
    summary = summarize_simulation_replications(frame)
    base = summary.loc[summary["scenario_id"] == "base"].iloc[0]
    assert base["mean"] == 11
    assert base["replications"] == 2
    assert base["ci_lower"] < base["mean"] < base["ci_upper"]


def test_import_rejects_duplicate_replication_measure():
    frame = _outputs()
    with pytest.raises(ValueError, match="Duplicate"):
        validate_simulation_output_import(pd.concat([frame, frame.iloc[[0]]], ignore_index=True))


def test_import_rejects_nonfinite_metric_values():
    frame = _outputs()
    frame["metric_value"] = frame["metric_value"].astype(float)
    frame.loc[0, "metric_value"] = float("inf")
    with pytest.raises(ValueError, match="finite"):
        validate_simulation_output_import(frame)


def test_companion_bundle_contains_templates_not_native_model_files():
    bundle = build_simulation_companion_bundle()
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        names = archive.namelist()
        assert "model_specification.json" in names
        assert "templates/simulation_outputs.csv" in names
        assert not any(name.endswith(".s8") for name in names)
        assert "does not create or execute a native model" in archive.read("README.txt").decode()



def test_experiment_plan_bundle_requires_explicit_model_fields_and_scenario_values():
    model = {
        "problem_definition": "Reduce queue waiting time.",
        "system_boundary": "One service station and its queue.",
        "entities": "Jobs with arrival timestamp.",
        "arrivals": "Poisson arrivals; lambda 4 jobs/hour.",
        "activities": "One processing activity; mean 10 minutes.",
        "queues": "FCFS, capacity 100.",
        "resources": "One operator; 1 server.",
        "routing": "All jobs to service then exit.",
        "assumptions": "No breakdowns; stationary arrival pattern.",
        "software_name": "Simul8",
        "software_version": "User supplied version",
        "time_unit": "minutes",
    }
    scenarios = [
        {"scenario_id": "base", "scenario_name": "Baseline", "run_length": 480, "warm_up": 60, "replications": 30, "random_seed": 2026, "time_unit": "minutes"},
        {"scenario_id": "staff2", "scenario_name": "Two operators", "changed_inputs": "servers=2", "run_length": 480, "warm_up": 60, "replications": 30, "random_seed": 2027, "time_unit": "minutes"},
    ]
    bundle = build_experiment_plan_bundle(model, scenarios)
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        assert "model_specification.json" in archive.namelist()
        assert "scenario_plan.csv" in archive.namelist()
        plan = pd.read_csv(io.BytesIO(archive.read("scenario_plan.csv")))
        assert plan["scenario_id"].tolist() == ["base", "staff2"]
        assert plan["replications"].tolist() == [30, 30]
        assert not any(name.endswith(".s8") for name in archive.namelist())


def test_experiment_plan_bundle_rejects_duplicate_scenario_and_invalid_warmup():
    model = {
        "problem_definition": "p", "system_boundary": "s", "entities": "e",
        "arrivals": "a", "activities": "a", "queues": "q", "resources": "r",
        "routing": "r", "assumptions": "x", "software_name": "software",
        "software_version": "1", "time_unit": "minutes",
    }
    duplicate = [
        {"scenario_id": "base", "scenario_name": "A", "run_length": 10, "warm_up": 2, "replications": 2, "random_seed": 1},
        {"scenario_id": "base", "scenario_name": "B", "run_length": 10, "warm_up": 2, "replications": 2, "random_seed": 2},
    ]
    with pytest.raises(ValueError, match="Duplicate scenario ID"):
        build_experiment_plan_bundle(model, duplicate)
    invalid = [
        {"scenario_id": "bad", "scenario_name": "Bad", "run_length": 10, "warm_up": 10, "replications": 2, "random_seed": 1},
    ]
    with pytest.raises(ValueError, match="run_length > warm_up"):
        build_experiment_plan_bundle(model, invalid)


def test_single_replication_summary_marks_confidence_interval_unavailable():
    frame = _outputs().iloc[[0]].copy()
    summary = summarize_simulation_replications(frame)
    assert summary.iloc[0]["replications"] == 1
    assert summary.iloc[0]["ci_lower"] is None
    assert summary.iloc[0]["interval_status"] == "NOT_CALCULABLE_SINGLE_REPLICATION"


def test_replication_summary_never_pools_distinct_runs_or_software():
    frame = pd.DataFrame([
        {"run_id":"RUN-A","scenario_id":"base","replication":1,"metric_name":"throughput","metric_value":10,"unit":"units/hour","software_name":"Simul8","software_version":"18"},
        {"run_id":"RUN-B","scenario_id":"base","replication":1,"metric_name":"throughput","metric_value":100,"unit":"units/hour","software_name":"Other DES","software_version":"2"},
    ])
    summary = summarize_simulation_replications(frame)
    assert len(summary) == 2
    assert summary["run_id"].tolist() == ["RUN-A", "RUN-B"]
    assert summary["mean"].tolist() == [10.0, 100.0]
    assert summary["interval_status"].tolist() == [
        "NOT_CALCULABLE_SINGLE_REPLICATION",
        "NOT_CALCULABLE_SINGLE_REPLICATION",
    ]



def test_native_t071_evidence_bundle_contains_inputs_replications_station_metrics_and_hashes():
    import hashlib
    import json

    from shoir_target_engines import simulate_discrete_event_process

    inputs = {
        "stations": [
            {"station": "Receiving", "servers": 1, "mean_service_time": 2, "service_distribution": "deterministic"},
            {"station": "Picking", "servers": 2, "mean_service_time": 3, "service_distribution": "exponential"},
        ],
        "job_count": 40,
        "mean_interarrival_time": 1.5,
        "arrival_distribution": "exponential",
        "warmup_jobs": 5,
        "replications": 3,
        "random_seed": 17,
        "time_unit": "minutes",
        "engine": "SHOIR-IE T071",
    }
    result = simulate_discrete_event_process(
        inputs["stations"],
        job_count=inputs["job_count"],
        mean_interarrival_time=inputs["mean_interarrival_time"],
        arrival_distribution=inputs["arrival_distribution"],
        warmup_jobs=inputs["warmup_jobs"],
        replications=inputs["replications"],
        random_seed=inputs["random_seed"],
        time_unit=inputs["time_unit"],
    )
    bundle = build_native_simulation_evidence_bundle(inputs, result)
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        names = set(archive.namelist())
        assert "model_inputs.json" in names
        assert "analysis/metric_summary.csv" in names
        assert "analysis/replication_results.csv" in names
        assert "analysis/station_summary.csv" in names
        assert "analysis/station_replication_details.csv" in names
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["engine"] == "SHOIR-IE T071 native FCFS serial discrete-event engine"
        assert manifest["model_input_sha256"] == hashlib.sha256(archive.read("model_inputs.json")).hexdigest()
        assert manifest["row_counts"]["replication_results"] == 3
        assert manifest["row_counts"]["station_summary"] == 2
        assert "not Simul8 output" in manifest["competition_boundary"]


def test_native_t071_evidence_bundle_refuses_incomplete_or_unfinished_results():
    with pytest.raises(ValueError, match="completed native T071"):
        build_native_simulation_evidence_bundle(
            {"model": "test"},
            {"status": "SPECIFICATION_SAVED_NOT_SIMULATED"},
        )
    with pytest.raises(ValueError, match="missing output tables"):
        build_native_simulation_evidence_bundle(
            {"model": "test"},
            {
                "status": "DISCRETE_EVENT_SIMULATION_COMPLETED",
                "metric_summary": pd.DataFrame(),
            },
        )



def test_simulation_csv_import_preserves_run_ids_leading_zeroes_and_na_codes():
    from shoir_simulation_companion import read_simulation_output_csv

    raw = (
        b"run_id,scenario_id,replication,metric_name,metric_value,unit,software_name,software_version\n"
        b"0001,NA,1,throughput,10,jobs,Simul8,18.0\n"
        b"0002,BASE,2,throughput,12,jobs,Simul8,18.0\n"
    )
    frame = read_simulation_output_csv(raw)
    assert frame["run_id"].tolist() == ["0001", "0002"]
    assert frame["scenario_id"].tolist() == ["NA", "BASE"]
    checked = validate_simulation_output_import(frame)
    assert checked["runs"] == 2
    summary = summarize_simulation_replications(frame)
    assert summary.loc[summary["scenario_id"] == "NA", "mean"].iloc[0] == 10


def test_simulation_csv_import_rejects_duplicate_source_headers():
    from shoir_simulation_companion import read_simulation_output_csv

    raw = (
        b"run_id,scenario_id,run_id,replication,metric_name,metric_value,unit,software_name,software_version\n"
        b"0001,BASE,0002,1,throughput,10,jobs,Simul8,18.0\n"
    )
    with pytest.raises(ValueError, match="Duplicate source CSV headers"):
        read_simulation_output_csv(raw)
