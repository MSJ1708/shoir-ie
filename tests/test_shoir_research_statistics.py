"""Tests for project-linked statistical methods and leakage-safe holdout fits."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from shoir_research_data import (
    run_before_after_analysis,
    run_correlation_analysis,
    run_holdout_regression,
    run_two_group_analysis,
    summarize_numeric_columns,
)


def test_descriptive_statistics_report_valid_missing_and_invalid_counts():
    frame = pd.DataFrame({"cycle_time": [10.0, 12.0, None, "not-recorded", 14.0]})
    result = summarize_numeric_columns(frame, ["cycle_time"]).iloc[0]
    assert result["n_valid"] == 3
    assert result["n_missing"] == 1
    assert result["n_non_numeric"] == 1
    assert result["mean"] == pytest.approx(12.0)
    assert result["standard_deviation"] == pytest.approx(2.0)


def test_welch_analysis_returns_ci_effect_assumptions_and_fingerprint():
    frame = pd.DataFrame({
        "group": ["A"] * 8 + ["B"] * 8,
        "value": [10, 11, 9, 10, 12, 11, 10, 9, 13, 14, 12, 15, 14, 13, 16, 12],
    })
    result = run_two_group_analysis(
        frame, value_column="value", group_column="group",
        group_a="A", group_b="B", method="welch_t",
    )
    assert result["method"] == "Welch independent-samples t-test"
    assert result["sample_sizes"] == {"a": 8, "b": 8}
    assert result["confidence_interval"][0] < result["estimate_a_minus_b"] < result["confidence_interval"][1]
    assert result["effect_size_name"].startswith("Hedges")
    assert result["p_value"] < 0.05
    assert result["assumptions_and_checks"]["variance_equality"] == "NOT_REQUIRED_WELCH"
    assert len(result["data_fingerprint"]) == 64


def test_mann_whitney_analysis_produces_reproducible_bootstrap_interval():
    frame = pd.DataFrame({
        "group": ["A"] * 5 + ["B"] * 5,
        "value": [1, 2, 1, 3, 2, 7, 8, 7, 9, 8],
    })
    first = run_two_group_analysis(
        frame, value_column="value", group_column="group",
        group_a="A", group_b="B", method="mann_whitney",
    )
    second = run_two_group_analysis(
        frame, value_column="value", group_column="group",
        group_a="A", group_b="B", method="mann_whitney",
    )
    assert first["effect_size_name"] == "Rank-biserial correlation"
    assert first["effect_size"] < 0
    assert first["confidence_interval"] == second["confidence_interval"]
    assert first["assumptions_and_checks"]["bootstrap"]["resamples"] == 3000


def test_two_group_analysis_rejects_same_group_and_too_small_samples():
    frame = pd.DataFrame({"group": ["A", "A", "B"], "value": [1, 2, 3]})
    with pytest.raises(ValueError, match="different groups"):
        run_two_group_analysis(
            frame, value_column="value", group_column="group",
            group_a="A", group_b="A",
        )
    with pytest.raises(ValueError, match="at least two"):
        run_two_group_analysis(
            frame, value_column="value", group_column="group",
            group_a="A", group_b="B",
        )


def test_holdout_regression_fits_training_rows_only_and_is_reproducible():
    x = np.arange(1, 41, dtype=float)
    frame = pd.DataFrame({"demand": x, "capacity": x * 2, "output": 3 + 4 * x})
    first = run_holdout_regression(
        frame, feature_columns=["demand", "capacity"], target_column="output",
        test_fraction=0.25, random_seed=17,
    )
    second = run_holdout_regression(
        frame, feature_columns=["demand", "capacity"], target_column="output",
        test_fraction=0.25, random_seed=17,
    )
    assert first["fit_scope"] == "TRAINING_ROWS_ONLY"
    assert first["partition_overlap"] is False
    assert first["train_rows"] + first["holdout_rows"] == 40
    assert first["holdout_rmse"] == pytest.approx(0.0, abs=1e-8)
    assert first["data_fingerprint"] == second["data_fingerprint"]
    assert first["random_seed"] == 17


def test_holdout_regression_refuses_missing_rows_until_exclusion_is_confirmed():
    frame = pd.DataFrame({
        "x": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, None],
        "y": [2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24],
    })
    with pytest.raises(ValueError, match="explicitly confirm"):
        run_holdout_regression(frame, feature_columns=["x"], target_column="y")
    result = run_holdout_regression(
        frame, feature_columns=["x"], target_column="y",
        allow_complete_case_exclusion=True,
    )
    assert result["excluded_rows"] == 1
    assert result["sample_size"] == 11


def test_holdout_regression_rejects_target_leakage_and_invalid_features():
    frame = pd.DataFrame({"x": range(20), "y": range(20)})
    with pytest.raises(ValueError, match="cannot also be a predictor"):
        run_holdout_regression(frame, feature_columns=["y"], target_column="y")
    with pytest.raises(ValueError, match="unique predictor"):
        run_holdout_regression(frame, feature_columns=[], target_column="y")



def test_paired_before_after_analysis_uses_matched_subjects_and_reports_effect_ci():
    frame = pd.DataFrame({
        "subject_id": [f"S{i}" for i in range(1, 9)],
        "before": [10, 11, 9, 12, 10, 8, 13, 11],
        "after": [12, 12, 11, 14, 11, 10, 15, 13],
    })
    result = run_before_after_analysis(
        frame,
        subject_column="subject_id",
        before_column="before",
        after_column="after",
        method="paired_t",
    )
    assert result["method"] == "Paired-samples t-test"
    assert result["sample_size"] == 8
    assert result["mean_paired_difference_after_minus_before"] == pytest.approx(1.75)
    assert result["confidence_interval"][0] < 1.75 < result["confidence_interval"][1]
    assert result["effect_size_name"].startswith("Cohen dz")
    assert result["assumptions_and_checks"]["matched_pairs"] is True


def test_paired_before_after_refuses_duplicate_subjects_and_missing_pairs_are_reported():
    frame = pd.DataFrame({
        "subject_id": ["S1", "S1", "S2", "S3", "S4"],
        "before": [1, 2, 3, 4, None],
        "after": [2, 3, 4, 5, 6],
    })
    with pytest.raises(ValueError, match="Each subject must appear once"):
        run_before_after_analysis(
            frame, subject_column="subject_id",
            before_column="before", after_column="after",
        )
    frame = pd.DataFrame({
        "subject_id": ["S1", "S2", "S3", "S4"],
        "before": [1, 2, None, 4],
        "after": [2, 3, 4, 5],
    })
    result = run_before_after_analysis(
        frame, subject_column="subject_id",
        before_column="before", after_column="after",
    )
    assert result["sample_size"] == 3
    assert result["excluded_pairs"] == 1
    assert result["status"] == "INDETERMINATE_ZERO_VARIANCE"
    assert result["p_value"] is None
    assert result["confidence_interval"] is None


def test_wilcoxon_paired_analysis_uses_reproducible_bootstrap_interval():
    frame = pd.DataFrame({
        "id": [1, 2, 3, 4, 5, 6],
        "before": [1, 2, 1, 3, 2, 4],
        "after": [3, 3, 4, 4, 5, 5],
    })
    first = run_before_after_analysis(
        frame, subject_column="id", before_column="before",
        after_column="after", method="wilcoxon",
    )
    second = run_before_after_analysis(
        frame, subject_column="id", before_column="before",
        after_column="after", method="wilcoxon",
    )
    assert first["method"] == "Wilcoxon signed-rank test"
    assert first["confidence_interval"] == second["confidence_interval"]
    assert first["assumptions_and_checks"]["bootstrap"]["seed"] == 2026


def test_correlation_analysis_returns_coefficient_ci_and_refuses_constants():
    frame = pd.DataFrame({
        "x": list(range(1, 21)),
        "y": [3 * value + (1 if value % 2 else -1) for value in range(1, 21)],
    })
    pearson = run_correlation_analysis(frame, x_column="x", y_column="y", method="pearson")
    assert pearson["sample_size"] == 20
    assert pearson["correlation_coefficient"] > 0.99
    assert pearson["confidence_interval"][0] < pearson["correlation_coefficient"] < pearson["confidence_interval"][1]
    spearman = run_correlation_analysis(frame, x_column="x", y_column="y", method="spearman")
    assert spearman["method"] == "Spearman rank correlation"
    assert spearman["confidence_interval"] is None
    with pytest.raises(ValueError, match="constant variable"):
        run_correlation_analysis(
            pd.DataFrame({"x": [1, 1, 1, 1], "y": [1, 2, 3, 4]}),
            x_column="x", y_column="y",
        )



def test_group_aware_holdout_keeps_all_subject_rows_in_one_partition():
    rows = []
    for group in range(12):
        for repeat in range(2):
            x = group * 2 + repeat + 1
            rows.append({
                "subject_id": f"S{group:02d}",
                "x": x,
                "y": 4 * x + 3,
            })
    frame = pd.DataFrame(rows)
    result = run_holdout_regression(
        frame,
        feature_columns=["x"],
        target_column="y",
        test_fraction=0.25,
        random_seed=42,
        split_strategy="group",
        group_column="subject_id",
    )
    assert result["split_strategy"] == "group"
    assert result["group_overlap"] is False
    assert result["train_group_count"] + result["holdout_group_count"] == 12
    assert result["train_group_count"] > 0
    assert result["holdout_group_count"] > 0
    assert result["partition_overlap"] is False
    assert result["fit_scope"] == "TRAINING_ROWS_ONLY"


def test_chronological_holdout_trains_only_on_earlier_dates():
    dates = pd.date_range("2026-01-01", periods=15, freq="D")
    rows = []
    for index, date in enumerate(dates):
        for replicate in range(2):
            x = index * 2 + replicate + 1
            rows.append({"event_date": date.isoformat(), "x": x, "y": 2 * x + 1})
    frame = pd.DataFrame(rows)
    result = run_holdout_regression(
        frame,
        feature_columns=["x"],
        target_column="y",
        test_fraction=0.25,
        split_strategy="chronological",
        time_column="event_date",
    )
    assert result["split_strategy"] == "chronological"
    assert result["chronological_order_verified"] is True
    assert result["group_overlap"] is None
    assert result["holdout_time_cutoff_utc"].startswith("2026-01-12")
    assert result["train_rows"] == 22
    assert result["holdout_rows"] == 8
    assert result["partition_overlap"] is False


def test_group_and_time_identifiers_cannot_be_used_as_regression_predictors():
    frame = pd.DataFrame({
        "subject": [f"S{i}" for i in range(12)],
        "time": pd.date_range("2026-01-01", periods=12, freq="D").astype(str),
        "x": range(1, 13),
        "y": range(2, 14),
    })
    with pytest.raises(ValueError, match="Group identifiers cannot"):
        run_holdout_regression(
            frame, feature_columns=["subject", "x"], target_column="y",
            split_strategy="group", group_column="subject",
        )
    with pytest.raises(ValueError, match="Time split fields cannot"):
        run_holdout_regression(
            frame, feature_columns=["time", "x"], target_column="y",
            split_strategy="chronological", time_column="time",
        )



def test_descriptive_statistics_reconciles_blank_missing_non_numeric_and_nonfinite_cells():
    frame = pd.DataFrame({
        "measurement": ["1", "", "not-recorded", "inf", "5", None, "-inf"],
    })
    result = summarize_numeric_columns(frame, ["measurement"]).iloc[0]
    assert result["n_valid"] == 2
    assert result["n_missing"] == 2
    assert result["n_non_numeric"] == 1
    assert result["n_non_finite"] == 2
    assert (
        result["n_valid"] + result["n_missing"]
        + result["n_non_numeric"] + result["n_non_finite"]
    ) == len(frame)



def test_holdout_regression_uses_positional_rows_when_source_index_labels_repeat():
    rows = []
    for group in range(10):
        for repeat in range(2):
            x = group * 2 + repeat + 1
            rows.append({
                "subject_id": f"S{group:02d}",
                "x": x,
                "y": 3 * x + 2,
            })
    frame = pd.DataFrame(rows)
    # Simulate a source frame created by concatenating tables that retained
    # their original index labels.
    frame.index = [index // 2 for index in range(len(frame))]
    assert frame.index.has_duplicates
    result = run_holdout_regression(
        frame,
        feature_columns=["x"],
        target_column="y",
        test_fraction=0.3,
        random_seed=11,
        split_strategy="group",
        group_column="subject_id",
    )
    assert result["sample_size"] == 20
    assert result["train_rows"] + result["holdout_rows"] == 20
    assert result["partition_overlap"] is False
    assert result["group_overlap"] is False
