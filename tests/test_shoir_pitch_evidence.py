"""Regression tests for pitch-safe synthetic evidence export."""
import hashlib
import json

import pandas as pd

from shoir_pitch_evidence import build_pitch_evidence_bundle


def test_demo_evidence_bundle_is_explicitly_synthetic_and_not_customer_proof():
    bundle = build_pitch_evidence_bundle(
        inputs={"supplier_delay_h": 18, "production_oee": 76},
        risk=pd.DataFrame([{"Asset": "C-204", "Risk %": 82.0}]),
        decision={"title": "Demo decision", "recommendation": "Illustrative option", "expected_otif": 96.0},
        impact={"avoided_exposure": 12000, "roi": 40},
        illustrative_outcome=pd.DataFrame([{"KPI": "OTIF %", "Demo status": "DEMO PASS"}]),
        completed_stages=["risk", "decision", "verification"],
    )
    payload = bundle["payload"]
    assert payload["scenario"]["data_provenance"] == "SYNTHETIC_DEMO_ONLY"
    assert payload["scenario"]["live_plant_connection"] is False
    assert payload["claim_boundaries"]["customer_result"] is False
    assert payload["claim_boundaries"]["human_approval"] == "NOT_RECORDED_BY_THIS_DEMO"
    assert payload["claim_boundaries"]["independent_calculation_signoff"] == "NOT_PERFORMED_BY_THIS_DEMO"
    assert payload["modelled_impact"]["roi"] == 40.0
    assert payload["risk_signals"][0]["Asset"] == "C-204"
    assert len(bundle["integrity"]["digest"]) == 64


def test_demo_evidence_sha256_is_reproducible_for_the_same_payload():
    bundle = build_pitch_evidence_bundle(inputs={"production_oee": 76})
    payload = bundle["payload"]
    canonical = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    ).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == bundle["integrity"]["digest"]


def test_demo_evidence_export_excludes_user_identity_and_secrets():
    bundle = build_pitch_evidence_bundle(inputs={"production_oee": 76, "api_key": "not-included"})
    serialized = json.dumps(bundle)
    assert "username" not in serialized.casefold()
    assert "password" not in serialized.casefold()
    assert "api_key" not in serialized.casefold()
    assert "not-included" not in serialized
