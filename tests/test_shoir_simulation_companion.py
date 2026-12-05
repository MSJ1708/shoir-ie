"""Unit tests for tool-neutral simulation companion workflows."""
import io
import zipfile

import pandas as pd
import pytest

from shoir_simulation_companion import (
    build_simulation_companion_bundle,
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
