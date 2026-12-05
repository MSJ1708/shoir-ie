from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_workflow(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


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
