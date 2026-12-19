"""Prevent synthetic investor-demo outputs from being described as verified facts."""
from pathlib import Path


def test_investor_demo_uses_illustrative_not_verified_outcome_language():
    source = (Path(__file__).resolve().parents[1] / "shoir_investor_demo.py").read_text(encoding="utf-8")
    assert '("verification", "🔎", "Illustrative Outcome Review")' in source
    assert 'columns=["KPI", "Expected", "Illustrative outcome", "Demo target", "Rule", "Demo status"]' in source
    assert '"DEMO PASS" if within_demo_target else "DEMO REVIEW"' in source
    assert "72-Hour Factory Rescue · Verified" not in source
    assert "Verified Result" not in source
    assert "Synthetic demonstration output; not a verified customer outcome." in source


def test_investor_demo_does_not_mark_demo_proposal_as_human_approved():
    source = (Path(__file__).resolve().parents[1] / "shoir_investor_demo.py").read_text(encoding="utf-8")
    assert '"human_approval": "NOT_RECORDED_BY_THIS_DEMO"' in source
    assert "72-Hour Factory Rescue · Proposed" in source
    assert "Synthetic demo proposal; no human approval is recorded by this flow." in source
    assert "72-Hour Factory Rescue · Approved" not in source
