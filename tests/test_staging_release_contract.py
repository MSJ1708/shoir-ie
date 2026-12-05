"""Staging release-contract checks for the real research candidate.

These checks do not substitute for the authenticated hosted browser gate; they
ensure that the gate is bound to the correct staging project, current shell
version, and exact active-module evidence before it can report acceptance.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from staging_e2e_guard import validate_app_url, validate_edge_url, validate_publishable_key


def test_staging_matrix_requires_candidate_build_and_explicit_active_route():
    matrix = (ROOT / "scripts/authenticated_module_matrix.py").read_text(encoding="utf-8")
    browser = (ROOT / "scripts/authenticated_browser_matrix.py").read_text(encoding="utf-8")
    preflight = (ROOT / "scripts/staging_candidate_build_preflight.py").read_text(encoding="utf-8")

    for script in (matrix, browser):
        assert 'CANDIDATE_BUILD_MARKER = "SHOIR-IE SHELL VERSION: 3.3"' in script
        assert 'data-testid="shoir-active-module"' in script
        assert "STAGING TEST ENVIRONMENT" in script
    assert "active_module_confirmed" in matrix
    assert "read_active_module_label" in browser

    assert 'EXPECTED_MARKER = "SHOIR-IE SHELL VERSION: 3.3"' in preflight
    assert "validate_app_from_env" in preflight
    assert "SHOIR_E2E_EXPECTED_CANDIDATE_SHA" in preflight
    assert "candidate_sha_match" in preflight
    assert "deployed_build_sha" in preflight
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "get_deployed_commit_sha" in app
    assert "SHOIR-IE BUILD SHA:" in app


def test_staging_module_inventory_is_unique_and_covers_the_research_modules():
    inventory = ROOT / "docs" / "MODULE_TIER_INVENTORY.csv"
    with inventory.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    names = [str(row.get("module_name") or "").strip() for row in rows]
    assert len(names) >= 99
    assert all(names)
    assert len(names) == len(set(names))
    assert any(name == "Research Poster Studio" for name in names)
    assert any(name == "Simulation Experiment Companion" for name in names)


def test_staging_release_gate_runs_candidate_preflight_before_authenticated_checks():
    workflow = (ROOT / ".github" / "workflows" / "authenticated-release-gate.yml").read_text(encoding="utf-8")
    preflight = workflow.index("python scripts/staging_candidate_build_preflight.py")
    backend = workflow.index("python scripts/authenticated_release_gate.py")
    module_matrix = workflow.index("python scripts/authenticated_module_matrix.py")
    browser = workflow.index("python scripts/authenticated_browser_matrix.py")

    assert preflight < backend < module_matrix < browser
    assert "steps.candidate_build.conclusion == 'success'" in workflow
    assert "SHOIR_E2E_RESEARCH_MODULE_USERNAME" in workflow
    assert "SHOIR_E2E_EXPECTED_STAGING_APP_HOST" in workflow
    assert "candidate_branch:" in workflow
    assert "candidate_sha:" in workflow
    assert "ref: ${{ inputs.candidate_sha }}" in workflow
    assert "git rev-parse HEAD" in workflow
    assert "git ls-remote" in workflow
    assert "SHOIR_E2E_EXPECTED_CANDIDATE_SHA" in workflow


def test_staging_guard_rejects_production_and_service_role_credentials():
    with pytest.raises(ValueError):
        validate_edge_url("https://gcsamrdaeraxieaagsta.supabase.co/functions/v1/shoir-persistence")
    with pytest.raises(ValueError):
        validate_app_url(
            "https://shoir-ie-app.streamlit.app/",
            "shoir-ie-app.streamlit.app",
        )
    with pytest.raises(ValueError):
        validate_publishable_key("sb_secret_do_not_use_this_key")
