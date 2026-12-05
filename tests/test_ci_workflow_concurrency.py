"""Protect CI capacity by coalescing superseded commits on each branch/PR."""
from pathlib import Path

WORKFLOWS = (
    ".github/workflows/shoir-ie-tests.yml",
    ".github/workflows/edge-function-check.yml",
    ".github/workflows/engine-regression.yml",
    ".github/workflows/security-quality.yml",
    ".github/workflows/excel-intelligence-check.yml",
    ".github/workflows/subscription-transaction-integration.yml",
    ".github/workflows/platform-tests.yml",
    ".github/workflows/shoir-validation.yml",
)
EXPECTED_GROUP = (
    "group: ${{ github.workflow }}-"
    "${{ github.event.pull_request.number || github.ref }}-"
    "${{ github.event_name }}"
)


def test_ci_workflows_coalesce_only_superseded_runs_per_event_and_ref():
    root = Path(__file__).resolve().parents[1]
    for relative_path in WORKFLOWS:
        source = (root / relative_path).read_text(encoding="utf-8")
        assert any(line == "concurrency:" for line in source.splitlines()), relative_path
        assert EXPECTED_GROUP in source, relative_path
        assert "cancel-in-progress: true" in source, relative_path

BRANCH_FILTER_WORKFLOWS = (
    ".github/workflows/shoir-ie-tests.yml",
    ".github/workflows/edge-function-check.yml",
    ".github/workflows/engine-regression.yml",
    ".github/workflows/security-quality.yml",
    ".github/workflows/platform-tests.yml",
    ".github/workflows/shoir-validation.yml",
    ".github/workflows/research-lifecycle.yml",
)


def test_feature_branch_pushes_use_pr_checks_without_duplicate_push_suites():
    root = Path(__file__).resolve().parents[1]
    for relative_path in BRANCH_FILTER_WORKFLOWS:
        source = (root / relative_path).read_text(encoding="utf-8")
        assert "pull_request:" in source, relative_path
        assert "main" in source, relative_path
        assert "staging-e2e-20261019" in source, relative_path
        assert "feature/**" not in source, relative_path
        assert "feat/**" not in source, relative_path
