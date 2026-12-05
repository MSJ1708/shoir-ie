"""Evidence-linked student research manuscript drafting and editable DOCX export.

This module organizes only user-supplied text and selected saved evidence. It
never invents literature, citations, data, results, author contributions or
official organiser templates.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence


MANUSCRIPT_SECTIONS = (
    ("abstract", "Abstract"),
    ("keywords", "Keywords"),
    ("introduction", "Introduction"),
    ("problem_statement", "Problem Statement"),
    ("research_gap", "Research Gap"),
    ("objectives", "Objectives"),
    ("literature_review", "Literature Review"),
    ("methodology", "Methodology"),
    ("data_and_variables", "Data and Variables"),
    ("results", "Results"),
    ("statistical_analysis", "Statistical Analysis"),
    ("discussion", "Discussion"),
    ("limitations", "Limitations"),
    ("conclusion", "Conclusion"),
    ("references", "References"),
)


def _nonblank(value: Any) -> str:
    return str(value or "").strip()


def audit_manuscript(
    project: Mapping[str, Any],
    manuscript: Mapping[str, Any],
    selected_analysis_ids: Sequence[str] = (),
    selected_validation_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Report missing user-authored sections and evidence references."""
    content = dict(project.get("content") or {})
    missing = []
    sections = {}
    for key, label in MANUSCRIPT_SECTIONS:
        value = _nonblank(manuscript.get(key))
        sections[key] = bool(value)
        if not value:
            missing.append(label)
    analyses = {
        str(item.get("record_id")): item
        for item in content.get("analysis_records", [])
        if isinstance(item, Mapping) and item.get("record_id")
    }
    validations = {
        str(item.get("record_id")): item
        for item in content.get("validation_reports", [])
        if isinstance(item, Mapping) and item.get("record_id")
    }
    missing_analysis = [item for item in selected_analysis_ids if str(item) not in analyses]
    missing_validation = [item for item in selected_validation_ids if str(item) not in validations]
    if not selected_analysis_ids:
        missing.append("Selected computed analysis evidence")
    if not selected_validation_ids:
        missing.append("Selected validation evidence")
    if missing_analysis:
        missing.append("Valid selected analysis record IDs")
    if missing_validation:
        missing.append("Valid selected validation record IDs")
    return {
        "status": "CONTENT_DRAFT_INCOMPLETE" if missing else "CONTENT_PRESENT_REQUIRES_HUMAN_REVIEW",
        "missing_sections": missing,
        "section_presence": sections,
        "selected_analysis_records": [str(item) for item in selected_analysis_ids],
        "selected_validation_records": [str(item) for item in selected_validation_ids],
        "analysis_records_resolved": len(selected_analysis_ids) - len(missing_analysis),
        "validation_records_resolved": len(selected_validation_ids) - len(missing_validation),
        "scientific_validation": "NOT_CERTIFIED",
        "authorship": "STUDENT_AUTHORED_CONTENT_NOT_AUTHENTICATED",
        "citations": "ONLY_USER_SUPPLIED_REFERENCES",
        "template_status": "GENERIC_EDITABLE_DOCUMENT_NOT_AN_OFFICIAL_ORGANISER_TEMPLATE",
    }


def build_manuscript_docx(
    project: Mapping[str, Any],
    manuscript: Mapping[str, Any],
    *,
    selected_analysis_ids: Sequence[str] = (),
    selected_validation_ids: Sequence[str] = (),
) -> tuple[bytes, dict[str, Any]]:
    """Build an editable Word draft from a research project and user content."""
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Inches, Pt
    except Exception as exc:
        raise RuntimeError(
            "Editable DOCX export requires the python-docx dependency to be installed."
        ) from exc

    content = dict(project.get("content") or {})
    audit = audit_manuscript(
        project, manuscript, selected_analysis_ids, selected_validation_ids
    )
    analysis_by_id = {
        str(item.get("record_id")): item
        for item in content.get("analysis_records", [])
        if isinstance(item, Mapping) and item.get("record_id")
    }
    validation_by_id = {
        str(item.get("record_id")): item
        for item in content.get("validation_reports", [])
        if isinstance(item, Mapping) and item.get("record_id")
    }
    metadata = dict(content.get("research_metadata") or {})

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(6)

    header = section.header.paragraphs[0]
    header.text = "SHOIR-IE · STUDENT RESEARCH DRAFT · REVIEW REQUIRED"
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in header.runs:
        run.italic = True
        run.font.size = Pt(8)

    footer = section.footer.paragraphs[0]
    footer.text = (
        "Editable working document · User-authored content and selected computed evidence · "
        "Not an official organiser template or independent validation"
    )
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in footer.runs:
        run.font.size = Pt(8)

    title = _nonblank(manuscript.get("title")) or _nonblank(project.get("title")) or "Untitled Research Project"
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(title)
    run.bold = True
    run.font.size = Pt(16)
    doc.add_paragraph("DRAFT — complete and review all sections before academic or competition submission.")
    doc.add_paragraph("Project: " + (_nonblank(project.get("title")) or "Untitled project"))
    doc.add_paragraph("Authors / affiliation: " + (_nonblank(manuscript.get("authors_affiliation")) or "NOT PROVIDED"))
    doc.add_paragraph("Research status: " + _nonblank(metadata.get("status") or "Planning"))
    doc.add_paragraph("Research question: " + (_nonblank(metadata.get("research_question")) or "NOT PROVIDED"))

    for key, label in MANUSCRIPT_SECTIONS:
        if key in {"keywords", "references"}:
            heading = doc.add_heading(label, level=1)
        else:
            heading = doc.add_heading(label, level=1)
        value = _nonblank(manuscript.get(key))
        if value:
            for paragraph_text in value.splitlines():
                doc.add_paragraph(paragraph_text)
        else:
            paragraph = doc.add_paragraph()
            missing_run = paragraph.add_run(
                f"[MISSING — researcher must supply the {label.lower()}. No text was generated.]"
            )
            missing_run.italic = True

        if key == "data_and_variables":
            details = [
                ("Study scope", metadata.get("study_scope")),
                ("Independent variables", metadata.get("independent_variables")),
                ("Dependent variables", metadata.get("dependent_variables")),
                ("Control variables", metadata.get("control_variables")),
                ("Measurement units", metadata.get("measurement_units")),
                ("Study population / observation unit", metadata.get("study_population")),
                ("Collection method", metadata.get("data_collection_method")),
            ]
            for name, value in details:
                if _nonblank(value):
                    doc.add_paragraph(f"{name}: {_nonblank(value)}")

        if key == "results" and selected_analysis_ids:
            doc.add_heading("Selected computed analysis evidence (unaltered summary records)", level=2)
            for record_id in selected_analysis_ids:
                item = analysis_by_id.get(str(record_id))
                if not item:
                    continue
                doc.add_paragraph(f"Evidence record: {record_id}")
                doc.add_paragraph(f"Method: {_nonblank(item.get('method'))}")
                doc.add_paragraph(f"Dataset fingerprint: {_nonblank(item.get('data_sha256'))}")
                doc.add_paragraph(
                    json.dumps(item.get("result") or item.get("summary") or {}, ensure_ascii=False, indent=2, default=str)
                )
                doc.add_paragraph("Interpretation is the researcher's responsibility; the stored output is not an independent finding.")

        if key == "statistical_analysis" and selected_validation_ids:
            doc.add_heading("Selected structural validation reports", level=2)
            for record_id in selected_validation_ids:
                item = validation_by_id.get(str(record_id))
                if not item:
                    continue
                report = item.get("report") or {}
                doc.add_paragraph(f"Validation record: {record_id}")
                doc.add_paragraph(f"Dataset fingerprint: {_nonblank(item.get('data_sha256'))}")
                doc.add_paragraph(f"Structural status: {_nonblank(report.get('status'))}")
                for check in report.get("checks", []):
                    if isinstance(check, Mapping):
                        doc.add_paragraph(
                            f"{check.get('check')}: {check.get('status')} — {check.get('detail')}",
                            style="List Bullet",
                        )

    doc.add_heading("Evidence and integrity notes", level=1)
    source_files = content.get("source_files") or {}
    doc.add_paragraph(f"Project-attached source/derived files: {len(source_files)}")
    for file_id, item in source_files.items():
        if isinstance(item, Mapping):
            doc.add_paragraph(
                f"{item.get('filename')} · SHA-256 {item.get('source_sha256')} · "
                f"evidence type {item.get('evidence_type', 'USER_SOURCE')}",
                style="List Bullet",
            )
    doc.add_paragraph(
        "File hashes establish byte integrity only. They do not authenticate source ownership, "
        "institutional permission, measurement validity, authorship, or scientific conclusions."
    )
    doc.add_paragraph(
        "References are reproduced from the researcher-supplied text. Verify every author, title, date, DOI/URL "
        "and style detail against the original publication. No literature records were generated by this export."
    )

    buffer = __import__("io").BytesIO()
    doc.save(buffer)
    payload = buffer.getvalue()
    report = {
        **audit,
        "document_format": "DOCX",
        "editable": True,
        "bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "page_size": "US Letter",
        "margins_inches": 1.0,
        "layout_review": "AUTOMATED_STRUCTURE_ONLY_HUMAN_LAYOUT_REVIEW_REQUIRED",
    }
    return payload, report
