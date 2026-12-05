from __future__ import annotations

import json


def test_long_research_deliverables_brief_roundtrips_without_protocol_note_truncation(
    tmp_path, monkeypatch
):
    """A real owner-scoped protocol read must return the entire saved brief."""
    monkeypatch.chdir(tmp_path)
    import industrial_experience as experience
    monkeypatch.setattr(experience, "durable_backend_configured", lambda: False)
    create_research_protocol = experience.create_research_protocol
    load_research_protocol = experience.load_research_protocol

    study_id = "STUDY-LONG-BRIEF-TEST"
    owner = "research-deliverables-persistence-test"
    brief = {
        "_shoir_deliverables_version": 1,
        "brief": {
            "title": "Beyond Downtime",
            "research_question": "A question supported by the study design.",
            "literature_review": "L" * 8000,
            "methodology": "M" * 8000,
            "results": "R" * 8000,
        },
        "previous_notes": "",
    }
    notes = json.dumps(brief, ensure_ascii=False, separators=(",", ":"))
    assert len(notes) > 3000

    payload = {
        "title": "Beyond Downtime",
        "objective": "Assess the defined industrial-engineering question.",
        "research_question": brief["brief"]["research_question"],
        "methodology": "Applied industrial engineering",
        "primary_domain": "Industrial Engineering and Operations Management",
        "primary_endpoint": "Owner-specified primary outcome",
        "protocol_notes": notes,
        "evidence_references": [],
    }
    create_research_protocol(study_id, payload, owner)
    loaded = load_research_protocol(study_id, owner=owner)

    assert loaded is not None
    assert loaded["protocol_notes"] == notes
    restored = json.loads(loaded["protocol_notes"])
    assert restored["brief"]["literature_review"] == "L" * 8000
    assert restored["brief"]["methodology"] == "M" * 8000
    assert restored["brief"]["results"] == "R" * 8000


def test_research_brief_normalization_caps_sections_and_total_payload():
    from shoir_research_deliverables import FIELDS, normalise_brief

    brief = normalise_brief({
        **{key: "X" * 9000 for key in FIELDS},
        "project_type": "Supply Chain & Logistics case study",
    })
    assert all(len(brief[key]) <= 8000 for key in FIELDS)
    assert len(json.dumps(brief, ensure_ascii=False).encode("utf-8")) <= 190_000
