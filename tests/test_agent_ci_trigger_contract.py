from pathlib import Path

from scripts.cleanup_superseded_ci_runs import feature_push_is_enabled


ROOT = Path(__file__).resolve().parents[1]


def read_workflow(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def test_edge_function_workflow_runs_for_account_registration_and_approval_changes() -> None:
    workflow = read_workflow("edge-function-check.yml")
    push_paths = workflow.split("  push:", 1)[1].split("  pull_request:", 1)[0]
    pull_paths = workflow.split("  pull_request:", 1)[1].split("\n\npermissions:", 1)[0]
    required_paths = (
        '"app.py"',
        '"durable_account_store.py"',
        '"supabase/migrations/**"',
        '"tests/test_beta_legal_referrals.py"',
        '"tests/test_durable_accounts.py"',
    )
    for path in required_paths:
        assert path in push_paths, f"Edge Function push verification is missing {path}"
        assert path in pull_paths, f"Edge Function PR verification is missing {path}"


def test_validation_workflow_limits_pushes_to_protected_branches() -> None:
    workflow = read_workflow("shoir-validation.yml")
    assert (
        "  push:\n    branches:\n      - main\n"
        "      - staging-e2e-20261019"
    ) in workflow
    assert "  pull_request:\n    branches:" in workflow
    assert "cancel-in-progress: true" in workflow
    assert "github.event_name" in workflow


def test_engine_regression_limits_pushes_to_protected_branches() -> None:
    workflow = read_workflow("engine-regression.yml")
    assert (
        "  push:\n    branches:\n      - main\n"
        "      - staging-e2e-20261019"
    ) in workflow
    assert "  pull_request:\n    branches:" in workflow
    assert "cancel-in-progress: true" in workflow
    assert "github.event_name" in workflow


def test_guarded_queue_cleanup_requires_a_live_candidate_sha() -> None:
    workflow = read_workflow("guarded-ci-queue-cleanup.yml")
    assert "expected_candidate_sha:" in workflow
    sha_input = workflow.split("expected_candidate_sha:", 1)[1].split("confirm_cancel:", 1)[0]
    assert "required: true" in sha_input
    assert "default:" not in sha_input
    assert "da4bd4d72813d2d4a941124b63050d9e762398d9" not in workflow


def test_feature_push_branch_filter_excludes_candidate_branch() -> None:
    workflow = """on:
  push:
    branches:
      - main
      - staging-e2e-20261019
  pull_request:
    branches:
      - main
"""
    assert feature_push_is_enabled(workflow, "feat/ieom-2027-research-intake-20261204") is False
    assert feature_push_is_enabled(workflow, "main") is True


def test_unfiltered_or_ambiguous_push_trigger_is_preserved() -> None:
    assert feature_push_is_enabled("on:\n  push:\n", "feat/example") is True
    assert feature_push_is_enabled("on:\n  push: branches: [main]\n", "feat/example") is True


def test_feature_wildcard_push_trigger_is_preserved() -> None:
    workflow = """on:
  push:
    branches:
      - main
      - "feat/**"
"""
    assert feature_push_is_enabled(workflow, "feat/example") is True


def test_missing_push_trigger_is_not_treated_as_a_feature_push() -> None:
    workflow = """on:
  pull_request:
    branches:
      - main
"""
    assert feature_push_is_enabled(workflow, "feat/example") is False
