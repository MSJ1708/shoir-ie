"""Tests for evidence-linked editable research manuscript generation."""
from __future__ import annotations

import io
import zipfile

from docx import Document

from shoir_research_writing import audit_manuscript, build_manuscript_docx


def _project():
    return {
        "title": "Inventory replenishment study",
        "owner_lc": "student-a",
        "content": {
            "research_metadata": {
                "research_question": "How does policy A affect fill rate?",
                "objectives": "Compare a baseline and a proposed policy.",
                "methodology": "Historical demand replay and a declared replenishment model.",
                "study_scope": "One warehouse; 12 weeks.",
                "independent_variables": "Policy",
                "dependent_variables": "Fill rate",
                "control_variables": "Demand period",
                "measurement_units": "Each; percentage",
                "study_population": "SKU-week observations",
                "data_collection_method": "Approved inventory export",
                "status": "Analysis",
            },
            "source_files": {
                "f1": {"filename": "inventory.csv", "source_sha256": "a" * 64, "evidence_type": "ORIGINAL_USER_UPLOAD"}
            },
            "analysis_records": [{
                "record_id": "analysis-1",
                "method": "Descriptive statistics",
                "data_sha256": "b" * 64,
                "result": {"mean": 10, "n": 20},
            }],
            "validation_reports": [{
                "record_id": "validation-1",
                "data_sha256": "b" * 64,
                "report": {
                    "status": "REVIEW",
                    "checks": [{"check": "missing_values", "status": "WARNING", "detail": "Two values missing"}],
                },
            }],
        },
    }


def test_manuscript_audit_identifies_missing_sections_and_evidence():
    project = _project()
    audit = audit_manuscript(project, {"title": "Draft"})
    assert audit["status"] == "CONTENT_DRAFT_INCOMPLETE"
    assert "Abstract" in audit["missing_sections"]
    assert "Selected computed analysis evidence" in audit["missing_sections"]
    assert audit["scientific_validation"] == "NOT_CERTIFIED"


def test_docx_is_editable_and_includes_selected_evidence_and_visible_gaps():
    project = _project()
    manuscript = {
        "title": "Inventory replenishment study",
        "authors_affiliation": "Student researcher, University",
        "abstract": "A user-written abstract.",
        "keywords": "inventory; replenishment",
        "introduction": "A user-written introduction.",
        "problem_statement": "A documented problem.",
        "research_gap": "A user-authored literature gap.",
        "objectives": "Compare two policies.",
        "literature_review": "References reviewed by the student.",
        "methodology": "A transparent methodology.",
        "data_and_variables": "Twenty observations from a permitted source.",
        "results": "Results are reported below.",
        "statistical_analysis": "Descriptive analysis only.",
        "discussion": "Interpret the evidence.",
        "limitations": "One location only.",
        "conclusion": "Conclusion pending review.",
        "references": "Author, A. (2024). Example title. Journal, 1(1), 1–5.",
    }
    payload, report = build_manuscript_docx(
        project, manuscript,
        selected_analysis_ids=["analysis-1"],
        selected_validation_ids=["validation-1"],
    )
    assert report["document_format"] == "DOCX"
    assert report["editable"] is True
    assert report["status"] == "CONTENT_PRESENT_REQUIRES_HUMAN_REVIEW"
    assert report["sha256"]
    document = Document(io.BytesIO(payload))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "A user-written abstract." in text
    assert "Selected computed analysis evidence" in text
    assert "validation-1" in text
    assert "NOT an official" in text or "official organiser" in text
    assert "MISSING" not in text


def test_docx_marks_missing_sections_instead_of_fabricating_content():
    payload, report = build_manuscript_docx(
        _project(), {"title": "Incomplete"},
        selected_analysis_ids=["analysis-1"],
        selected_validation_ids=["validation-1"],
    )
    document = Document(io.BytesIO(payload))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "MISSING — researcher must supply the abstract" in text
    assert report["status"] == "CONTENT_DRAFT_INCOMPLETE"
