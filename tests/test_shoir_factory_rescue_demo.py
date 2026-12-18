from __future__ import annotations

import io
import json
import zipfile

import pandas as pd
import pytest

from shoir_factory_rescue_demo import (
    build_demo_events,
    build_factory_rescue_bundle,
    build_factory_rescue_excel,
    run_factory_rescue_demo,
)


def test_factory_rescue_demo_runs_oee_recovery_des_and_evidence():
    result = run_factory_rescue_demo(
        downtime_reduction_fraction=0.25,
        contribution_margin_sar=18.0,
        intervention_cost_sar=35000.0,
        job_count=100,
        replications=5,
        random_seed=42,
    )

    assert result["title"] == "72-Hour Factory Rescue"
    assert result["manifest"]["data_provenance"] == "SYNTHETIC_DEMO"
    assert result["summary"]["review_window_hours"] == 72
    assert result["summary"]["line_count"] == 3
    assert result["summary"]["shift_count"] == 9
    assert result["summary"]["candidate_lowest_oee_line"] == "Line B"
    assert len(result["baseline_metrics"]) == 3
    assert len(result["scenario_comparison"]) == 4
    assert result["scenario_comparison"]["Estimated additional good units"].is_monotonic_increasing
    assert len(result["des_baseline_replications"]) == 5
    assert len(result["des_recovery_replications"]) == 5
    assert result["summary"]["des_queue_wait_reduction_pct"] > 0
    assert len(result["manifest"]["scenario_bundle_sha256"]) == 64
    assert result["manifest"]["financial_assumptions"]["classification"] == (
        "ILLUSTRATIVE_CONTRIBUTION_PROXY_NOT_REALIZED_SAVINGS"
    )


def test_factory_rescue_demo_does_not_mutate_user_input():
    frame = build_demo_events()
    original = frame.copy(deep=True)
    run_factory_rescue_demo(frame, job_count=80, replications=5)
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"downtime_reduction_fraction": -0.01},
        {"downtime_reduction_fraction": 1.01},
        {"contribution_margin_sar": -1.0},
        {"intervention_cost_sar": -1.0},
        {"job_count": 20},
        {"replications": 2},
    ],
)
def test_factory_rescue_demo_rejects_invalid_scenario_parameters(kwargs):
    with pytest.raises(ValueError):
        run_factory_rescue_demo(**kwargs)


def test_factory_rescue_demo_rejects_invalid_production_input():
    frame = build_demo_events()
    frame.loc[0, "GoodCount"] = 999999
    with pytest.raises(ValueError, match="did not pass validation"):
        run_factory_rescue_demo(frame, job_count=80, replications=5)


def test_factory_rescue_evidence_workbook_and_bundle_are_readable():
    from openpyxl import load_workbook

    result = run_factory_rescue_demo(job_count=80, replications=5)
    workbook_bytes = build_factory_rescue_excel(result)
    workbook = load_workbook(io.BytesIO(workbook_bytes), data_only=False)
    assert {
        "Executive Summary",
        "72-Hour Input Data",
        "Baseline OEE",
        "Recovery Scenarios",
        "DES Comparison",
        "Evidence Manifest",
    }.issubset(set(workbook.sheetnames))

    bundle = zipfile.ZipFile(io.BytesIO(build_factory_rescue_bundle(result)))
    names = set(bundle.namelist())
    assert "72_hour_factory_rescue_evidence.xlsx" in names
    assert "synthetic_72_hour_production_events.csv" in names
    assert "presenter_brief.md" in names
    manifest = json.loads(bundle.read("evidence_manifest.json"))
    assert manifest["scenario"] == "72-Hour Factory Rescue"
    assert "synthetic demonstration" in bundle.read("presenter_brief.md").decode("utf-8")


def test_factory_rescue_page_renders_for_enterprise_plus_account():
    from streamlit.testing.v1 import AppTest
    from pathlib import Path

    page = Path(__file__).resolve().parents[1] / "pages" / "72_Hour_Factory_Rescue.py"
    at = AppTest.from_file(page, default_timeout=90)
    at.session_state["current_user"] = "factory-rescue-demo-checker"
    at.session_state["authenticated"] = True
    at.session_state["user_tier"] = "Enterprise Plus Tier"
    at.run(timeout=90)

    assert not at.exception, "\\n".join(str(error.value) for error in at.exception)
    assert any("72-Hour Factory Rescue" in str(x.value) for x in at.title)
    assert at.session_state.get("factory_rescue_result") is not None
    assert any(x.label == "▶ Run full scenario" for x in at.button)
    assert any(x.key == "factory_rescue_bundle" for x in at.get("download_button"))


def test_zero_recovery_case_has_no_division_by_zero_in_brief():
    result = run_factory_rescue_demo(
        downtime_reduction_fraction=0.0,
        job_count=80,
        replications=5,
    )
    assert result["summary"]["estimated_additional_good_units"] == pytest.approx(0.0)
    assert result["summary"]["breakeven_contribution_margin_sar_per_unit"] is None
    assert "not defined because the selected case estimates zero additional units" in result["presenter_brief"]
