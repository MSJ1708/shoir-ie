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



def test_structured_apa7_journal_reference_formats_doi_and_citation_example():
    from shoir_research_writing import format_apa7_reference

    result = format_apa7_reference({
        "reference_id": "ref-1",
        "reference_type": "journal_article",
        "authors": ["Aldawood, A. A.", "Smith, J. R.", "Khan, M."],
        "year": "2026",
        "title": "Barriers to mobility assistive technology provision in healthcare",
        "source_title": "Journal of Assistive Technology",
        "volume": "12",
        "issue": "2",
        "pages": "101-118",
        "doi": "10.1234/example.2026.001",
    })
    assert result["apa7_text"].startswith(
        "Aldawood, A. A., Smith, J. R., & Khan, M. (2026)."
    )
    assert "*Journal of Assistive Technology*, *12*(2), 101-118." in result["apa7_text"]
    assert result["apa7_text"].endswith("https://doi.org/10.1234/example.2026.001")
    assert result["in_text_citation_example"] == "(Aldawood et al., 2026)"
    assert result["source_verification"] == "USER_SUPPLIED_NOT_VERIFIED"


def test_apa7_supports_webpage_book_report_conference_and_thesis_patterns():
    from shoir_research_writing import format_apa7_reference

    base = {"authors": ["World Health Organization"], "year": "2025"}
    cases = [
        (
            {**base, "reference_type": "webpage", "title": "Mobility support", "source_title": "WHO", "url": "https://example.org/page"},
            "*WHO*",
        ),
        (
            {**base, "reference_type": "book", "title": "Operations research", "publisher": "Example Press"},
            "*Operations research*. Example Press.",
        ),
        (
            {**base, "reference_type": "report", "title": "Annual report", "publisher": "Example Institute"},
            "*Annual report*. Example Institute.",
        ),
        (
            {**base, "reference_type": "conference_paper", "title": "Queueing model", "conference_name": "IEOM Conference", "location": "Kuala Lumpur, Malaysia"},
            "[Conference paper]. *IEOM Conference, Kuala Lumpur, Malaysia*.",
        ),
        (
            {**base, "reference_type": "thesis", "title": "Inventory policy", "institution": "Example University"},
            "[Undergraduate thesis, Example University].",
        ),
    ]
    for reference, expected in cases:
        assert expected in format_apa7_reference(reference)["apa7_text"]


def test_apa7_reference_audit_flags_bad_doi_duplicate_locator_and_missing_fields():
    from shoir_research_writing import audit_apa7_references

    base = {
        "reference_id": "r1",
        "reference_type": "journal_article",
        "authors": ["Smith, J."],
        "year": "2024",
        "title": "Example article",
        "source_title": "Example Journal",
        "volume": "1",
        "doi": "not-a-doi",
    }
    report = audit_apa7_references([
        base,
        {**base, "reference_id": "r2", "doi": "not-a-doi"},
        {**base, "reference_id": "r1", "doi": "10.1234/example"},
        {**base, "reference_id": "r3", "doi": "10.1234/example"},
        {**base, "reference_id": "r4", "volume": ""},
    ])
    assert report["status"] == "REQUIRES_REVIEW"
    assert report["source_verification"] == "NOT_PERFORMED"
    assert any(item["issue"] == "DUPLICATE_REFERENCE_ID" for item in report["errors"])
    assert any(item["issue"] == "DUPLICATE_DOI_OR_URL" for item in report["errors"])
    assert any(item["issue"] == "INVALID_REFERENCE" for item in report["errors"])


def test_docx_includes_structured_references_with_real_italics_and_no_false_missing_marker():
    project = _project()
    project["content"]["structured_references"] = [{
        "reference_id": "ref-1",
        "reference_type": "journal_article",
        "authors": ["Smith, J. R."],
        "year": "2026",
        "title": "Inventory policy comparison",
        "source_title": "Operations Journal",
        "volume": "8",
        "issue": "1",
        "pages": "1-10",
        "doi": "10.1234/operations.2026.1",
    }]
    manuscript = {
        "title": "Inventory study",
        "abstract": "A user-authored abstract.",
        "results": "Results pending review.",
    }
    payload, report = build_manuscript_docx(
        project, manuscript,
        selected_analysis_ids=["analysis-1"],
        selected_validation_ids=["validation-1"],
    )
    document = Document(io.BytesIO(payload))
    paragraphs = document.paragraphs
    text = "\n".join(paragraph.text for paragraph in paragraphs)
    assert "Smith, J. R. (2026). Inventory policy comparison." in text
    assert "MISSING — researcher must supply the references" not in text
    assert report["reference_audit"]["formatted_count"] == 1
    assert any(run.italic for paragraph in paragraphs for run in paragraph.runs)
