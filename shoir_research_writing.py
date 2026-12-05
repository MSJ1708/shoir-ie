"""Evidence-linked student research manuscript drafting and editable DOCX export.

This module organizes only user-supplied text and selected saved evidence. It
never invents literature, citations, data, results, author contributions or
official organiser templates.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Mapping, Sequence



APA7_REFERENCE_TYPES = (
    "journal_article", "book", "webpage", "report", "conference_paper", "thesis",
)


def _reference_authors(value: Any) -> list[str]:
    if isinstance(value, str):
        values = value.splitlines()
    elif isinstance(value, Sequence):
        values = list(value)
    else:
        values = []
    return [str(item).strip() for item in values if str(item).strip()]


def _apa7_author_text(authors: list[str]) -> str:
    if not authors:
        raise ValueError("At least one author or corporate author is required.")
    if len(authors) > 20:
        rendered = ", ".join(authors[:19]) + ", …, " + authors[-1]
    elif len(authors) == 1:
        rendered = authors[0]
    elif len(authors) == 2:
        rendered = authors[0] + ", & " + authors[1]
    else:
        rendered = ", ".join(authors[:-1]) + ", & " + authors[-1]
    # Preserve periods in initials and add only a missing sentence terminator.
    return rendered if rendered.endswith(".") else rendered + "."


def _reference_locator(reference: Mapping[str, Any]) -> str:
    doi = _nonblank(reference.get("doi"))
    url = _nonblank(reference.get("url"))
    if doi:
        doi = doi.removeprefix("https://doi.org/").removeprefix("http://doi.org/")
        if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            raise ValueError("DOI must look like 10.xxxx/identifier or be a DOI URL.")
        return "https://doi.org/" + doi
    if url:
        if not re.match(r"^https?://[^\s]+$", url, flags=re.I):
            raise ValueError("URL must be a complete http:// or https:// link.")
        return url
    return ""


def format_apa7_reference(reference: Mapping[str, Any]) -> dict[str, Any]:
    """Format user-supplied metadata into an APA 7 reference-list pattern.

    Author strings must already be in APA author form (e.g. Surname, A. B.
    or the full name of a corporate author). Source identity and metadata
    remain user supplied and are not independently verified.
    """
    kind = str(reference.get("reference_type") or "journal_article").strip()
    if kind not in APA7_REFERENCE_TYPES:
        raise ValueError("Unsupported reference type.")
    authors = _reference_authors(reference.get("authors") or reference.get("author_list"))
    author_text = _apa7_author_text(authors)
    year = _nonblank(reference.get("year"))
    if not re.fullmatch(r"(?:\d{4}|n\.d\.)", year, flags=re.I):
        raise ValueError("Year must be a four-digit year or n.d.")
    title = _nonblank(reference.get("title"))
    if not title:
        raise ValueError("Reference title is required.")
    locator = _reference_locator(reference)
    source = _nonblank(reference.get("source_title"))
    publisher = _nonblank(reference.get("publisher"))
    volume = _nonblank(reference.get("volume"))
    issue = _nonblank(reference.get("issue"))
    pages = _nonblank(reference.get("pages"))
    conference = _nonblank(reference.get("conference_name"))
    location = _nonblank(reference.get("location"))
    institution = _nonblank(reference.get("institution"))
    repository = _nonblank(reference.get("repository"))
    title = title.rstrip(".")
    if kind == "journal_article":
        if not source or not volume:
            raise ValueError("Journal name and volume are required for a journal article.")
        serial = f"*{source}*, *{volume}*"
        if issue:
            serial += f"({issue})"
        if pages:
            serial += f", {pages}"
        rendered = f"{author_text} ({year}). {title}. {serial}."
    elif kind == "book":
        if not publisher:
            raise ValueError("Publisher is required for a book.")
        rendered = f"{author_text} ({year}). *{title}*. {publisher}."
    elif kind == "webpage":
        rendered = f"{author_text} ({year}). {title}."
        if source and source.casefold() not in {author.casefold() for author in authors}:
            rendered += f" *{source}*."
    elif kind == "report":
        if not publisher:
            raise ValueError("Publisher/issuing organization is required for a report.")
        rendered = f"{author_text} ({year}). *{title}*. {publisher}."
    elif kind == "conference_paper":
        if not conference:
            raise ValueError("Conference name is required for a conference paper.")
        conference_detail = conference + (f", {location}" if location else "")
        rendered = f"{author_text} ({year}). {title} [Conference paper]. *{conference_detail}*."
    else:
        if not institution:
            raise ValueError("Degree-granting institution is required for a thesis.")
        thesis_type = _nonblank(reference.get("thesis_type")) or "Undergraduate thesis"
        rendered = f"{author_text} ({year}). *{title}* [{thesis_type}, {institution}]."
        if repository:
            rendered += f" {repository}."
    if locator:
        rendered += " " + locator
    citation_author = _nonblank(reference.get("citation_author")) or authors[0].split(",", 1)[0].strip()
    citation = (
        f"({citation_author} et al., {year})" if len(authors) >= 3
        else (
            f"({citation_author} & {authors[1].split(',', 1)[0].strip()}, {year})"
            if len(authors) == 2 else f"({citation_author}, {year})"
        )
    )
    return {
        **dict(reference),
        "reference_type": kind,
        "authors": authors,
        "year": year,
        "apa7_text": rendered,
        "in_text_citation_example": citation,
        "locator": locator,
        "source_verification": "USER_SUPPLIED_NOT_VERIFIED",
    }


def audit_apa7_references(references: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Check structured reference completeness and duplicate locators, not source truth."""
    formatted = []
    errors = []
    seen_ids: set[str] = set()
    seen_locators: set[str] = set()
    for index, item in enumerate(references, start=1):
        reference_id = str(item.get("reference_id") or "").strip()
        if not reference_id:
            errors.append({"index": index, "issue": "MISSING_REFERENCE_ID"})
        elif reference_id in seen_ids:
            errors.append({"index": index, "issue": "DUPLICATE_REFERENCE_ID", "reference_id": reference_id})
        seen_ids.add(reference_id)
        try:
            value = format_apa7_reference(item)
            locator = str(value.get("locator") or "").casefold()
            if locator and locator in seen_locators:
                errors.append({"index": index, "issue": "DUPLICATE_DOI_OR_URL", "locator": locator})
            if locator:
                seen_locators.add(locator)
            formatted.append(value)
        except Exception as exc:
            errors.append({
                "index": index, "reference_id": reference_id,
                "issue": "INVALID_REFERENCE",
                "detail": f"{type(exc).__name__}: {exc}",
            })
    return {
        "status": "REQUIRES_REVIEW" if errors or formatted else "NO_REFERENCES",
        "reference_count": len(references),
        "formatted_count": len(formatted),
        "errors": errors,
        "source_verification": "NOT_PERFORMED",
        "limitations": [
            "Authors, year, title, journal/publisher, DOI and URL are user-supplied and have not been checked against the original source.",
            "APA capitalization, author initials, italics, source type and DOI/URL must be compared with the target publisher's requirements before submission.",
            "In-text citation examples use the supplied first author/corporate author; verify spelling, disambiguation and citation placement manually.",
        ],
    }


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
    structured_references = list(content.get("structured_references") or [])
    for key, label in MANUSCRIPT_SECTIONS:
        value = _nonblank(manuscript.get(key))
        present = bool(value) or (key == "references" and bool(structured_references))
        sections[key] = present
        if not present:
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
    reference_audit = audit_apa7_references(structured_references)
    if not structured_references and not _nonblank(manuscript.get("references")):
        missing.append("Researcher-supplied references")
    return {
        "status": "CONTENT_DRAFT_INCOMPLETE" if missing else "CONTENT_PRESENT_REQUIRES_HUMAN_REVIEW",
        "missing_sections": missing,
        "reference_audit": reference_audit,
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
    doc.add_paragraph("This document is NOT an official organiser template. Confirm the required format with the organiser before submission.")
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
        elif key == "references" and content.get("structured_references"):
            pass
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

        if key == "references":
            structured_references = list(content.get("structured_references") or [])
            valid_references = []
            for reference in structured_references:
                try:
                    valid_references.append(format_apa7_reference(reference))
                except Exception:
                    continue
            if valid_references:
                doc.add_heading("Structured APA 7 references (user-supplied metadata)", level=2)
                for reference in valid_references:
                    paragraph = doc.add_paragraph()
                    # The reference formatter wraps APA-italic segments in
                    # single asterisks. Convert those markers to actual Word
                    # run italics instead of printing Markdown characters.
                    for segment in re.split(r"(\*[^*]+\*)", reference["apa7_text"]):
                        if not segment:
                            continue
                        if segment.startswith("*") and segment.endswith("*"):
                            run = paragraph.add_run(segment[1:-1])
                            run.italic = True
                        else:
                            paragraph.add_run(segment)
                    paragraph.paragraph_format.left_indent = Inches(0.5)
                    paragraph.paragraph_format.first_line_indent = Inches(-0.5)
                    paragraph.paragraph_format.line_spacing = 2
                    paragraph.paragraph_format.space_after = Pt(0)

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
