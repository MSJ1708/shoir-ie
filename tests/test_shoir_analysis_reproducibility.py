"""Reproducibility checks for saved research statistical analysis records."""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from shoir_research_data import (
    run_before_after_analysis,
    run_correlation_analysis,
    run_holdout_regression,
    run_two_group_analysis,
    safe_csv_bytes,
    summarize_numeric_columns,
)
from shoir_validation_center import validate_analysis_reproducibility


def _record(frame, method, result):
    return {
        "record_id": "synthetic-analysis",
        "method": method,
        "dataset": "source:synthetic",
        "data_sha256": hashlib.sha256(safe_csv_bytes(frame)).hexdigest(),
        "result": result,
    }


def test_descriptive_analysis_reproduces_from_fingerprint_matched_source():
    frame = pd.DataFrame({"cycle_time": ["10", "12", "", "14"], "item": ["A", "B", "C", "D"]})
    result = summarize_numeric_columns(frame, ["cycle_time"]).to_dict(orient="records")
    report = validate_analysis_reproducibility(
        frame, _record(frame, "Descriptive statistics", result)
    )
    assert report["status"] == "REQUIRES_REVIEW"
    assert report["counts"]["failed"] == 0
    assert report["not_performed"]


def test_two_group_result_reproduces_and_detects_tampered_saved_p_value():
    frame = pd.DataFrame({
        "group": ["A"] * 8 + ["B"] * 8,
        "value": [10, 11, 9, 10, 12, 11, 10, 9, 13, 14, 12, 15, 14, 13, 16, 12],
    })
    result = run_two_group_analysis(
        frame, value_column="value", group_column="group",
        group_a="A", group_b="B",
    )
    record = _record(frame, result["method"], result)
    report = validate_analysis_reproducibility(frame, record)
    assert report["status"] == "REQUIRES_REVIEW"

    tampered = dict(record)
    tampered_result = dict(result)
    tampered_result["p_value"] = 0.999
    tampered["result"] = tampered_result
    failed = validate_analysis_reproducibility(frame, tampered)
    assert failed["status"] == "FAILED"
    assert any(item["check"] == "analysis_recalculation" for item in failed["confirmed_errors"])


def test_analysis_reproducibility_refuses_changed_source_fingerprint():
    frame = pd.DataFrame({"group": ["A", "A", "B", "B"], "value": [1, 2, 4, 5]})
    result = run_two_group_analysis(
        frame, value_column="value", group_column="group",
        group_a="A", group_b="B",
    )
    record = _record(frame, result["method"], result)
    changed = frame.copy()
    changed.loc[0, "value"] = 999
    report = validate_analysis_reproducibility(changed, record)
    assert report["status"] == "FAILED"
    assert report["counts"]["not_performed"] == 1


def test_paired_and_correlation_results_reproduce_from_same_dataset():
    frame = pd.DataFrame({
        "subject": ["S1", "S2", "S3", "S4", "S5", "S6"],
        "before": [1, 2, 1, 3, 2, 4],
        "after": [3, 3, 4, 4, 5, 5],
        "volume": [10, 20, 30, 40, 50, 60],
    })
    paired = run_before_after_analysis(
        frame, subject_column="subject", before_column="before",
        after_column="after", method="paired_t",
    )
    paired_report = validate_analysis_reproducibility(
        frame, _record(frame, paired["method"], paired)
    )
    assert paired_report["status"] == "REQUIRES_REVIEW"

    correlation = run_correlation_analysis(
        frame, x_column="volume", y_column="after", method="spearman"
    )
    correlation_report = validate_analysis_reproducibility(
        frame, _record(frame, correlation["method"], correlation)
    )
    assert correlation_report["status"] == "REQUIRES_REVIEW"


def test_holdout_regression_result_reproduces_with_same_seed_and_partition():
    x = np.arange(1, 31, dtype=float)
    frame = pd.DataFrame({"demand": x, "capacity": x * 2, "output": 3 + 4 * x})
    result = run_holdout_regression(
        frame, feature_columns=["demand", "capacity"],
        target_column="output", test_fraction=0.25, random_seed=17,
    )
    report = validate_analysis_reproducibility(
        frame, _record(frame, result["method"], result)
    )
    assert report["status"] == "REQUIRES_REVIEW"
    assert report["counts"]["failed"] == 0



def test_group_aware_regression_result_reproduces_with_same_group_partition():
    rows = []
    for group in range(12):
        for repeat in range(2):
            x = group * 2 + repeat + 1
            rows.append({"subject_id": f"S{group:02d}", "x": x, "y": 4 * x + 3})
    frame = pd.DataFrame(rows)
    result = run_holdout_regression(
        frame, feature_columns=["x"], target_column="y",
        test_fraction=0.25, random_seed=42,
        split_strategy="group", group_column="subject_id",
    )
    report = validate_analysis_reproducibility(
        frame, _record(frame, result["method"], result)
    )
    assert report["status"] == "REQUIRES_REVIEW"
    assert report["counts"]["failed"] == 0


def test_chronological_regression_result_reproduces_with_saved_date_cutoff():
    dates = pd.date_range("2026-01-01", periods=15, freq="D")
    rows = []
    for index, date in enumerate(dates):
        for replicate in range(2):
            x = index * 2 + replicate + 1
            rows.append({"event_date": date.isoformat(), "x": x, "y": 2 * x + 1})
    frame = pd.DataFrame(rows)
    result = run_holdout_regression(
        frame, feature_columns=["x"], target_column="y",
        test_fraction=0.25, split_strategy="chronological",
        time_column="event_date",
    )
    report = validate_analysis_reproducibility(
        frame, _record(frame, result["method"], result)
    )
    assert report["status"] == "REQUIRES_REVIEW"
    assert report["counts"]["failed"] == 0
