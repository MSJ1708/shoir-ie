"""Tests for the general-purpose research poster export."""
from shoir_ieom_competition import build_poster_exports


def test_poster_context_is_generic_and_keeps_requested_print_geometry():
    record = {
        "poster_context": "University research poster",
        "title": "Inventory policy comparison",
        "authors_affiliation": "Student researcher, University",
        "data_provenance": "SYNTHETIC",
        "data_source": "Synthetic test fixture",
        "overview": "A documented research problem.",
        "objectives": "Compare two policies.",
        "methodology": "Use a deterministic planning model.",
        "results_summary": "Computed test outputs only.",
        "conclusion": "No operational claim is made.",
        "limitations": "Synthetic data only.",
        "validation_evidence": "Automated unit-test fixture only.",
        "references": "Reference review pending.",
        "validation_completed": False,
        "chart_labels": ["Baseline", "Proposed"],
        "chart_values": [10, 12],
        "chart_title": "Illustrative comparison",
        "chart_source": "Synthetic test fixture",
        "chart_unit": "units",
    }
    exports = build_poster_exports(record)
    assert exports["readiness"]["status"] == "DRAFT_ONLY"
    assert exports["readiness"]["width_inches"] == 30
    assert exports["readiness"]["height_inches"] == 40
    assert b"University research poster" in exports["pdf"]



def test_poster_exports_are_exact_size_editable_and_not_ieom_branded_for_generic_context():
    import io
    import re

    from pptx import Presentation

    record = {
        "poster_context": "University research poster",
        "title": "Inventory policy comparison",
        "authors_affiliation": "Student researcher, University",
        "data_provenance": "SYNTHETIC",
        "data_source": "Synthetic test fixture",
        "overview": "A documented research problem.",
        "objectives": "Compare two policies.",
        "methodology": "Use a deterministic planning model.",
        "results_summary": "Computed test outputs only.",
        "conclusion": "No operational claim is made.",
        "limitations": "Synthetic data only.",
        "validation_evidence": "Automated unit-test fixture only.",
        "references": "Reference review pending.",
        "validation_completed": False,
        "chart_labels": ["Baseline", "Proposed"],
        "chart_values": [10, 12],
        "chart_title": "Illustrative comparison",
        "chart_source": "Synthetic test fixture",
        "chart_unit": "units",
    }
    exports = build_poster_exports(record)
    presentation = Presentation(io.BytesIO(exports["pptx"]))
    assert presentation.slide_width == 30 * 914400
    assert presentation.slide_height == 40 * 914400
    assert len(presentation.slides) == 1
    for shape in presentation.slides[0].shapes:
        assert shape.left >= 0
        assert shape.top >= 0
        assert shape.left + shape.width <= presentation.slide_width
        assert shape.top + shape.height <= presentation.slide_height

    media = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", exports["pdf"])
    assert media is not None
    assert float(media.group(1)) == 2160.0
    assert float(media.group(2)) == 2880.0
    assert b"University research poster" in exports["pdf"]
    assert b"IEOM 2027" not in exports["pdf"]


def test_poster_export_rejects_title_that_cannot_fit_pdf_header():
    import pytest

    record = {
        "poster_context": "Generic research poster",
        "title": "Research title " * 100,
        "authors_affiliation": "Student researcher",
        "data_provenance": "SYNTHETIC",
        "overview": "Overview",
        "objectives": "Objectives",
        "methodology": "Methods",
        "results_summary": "Results",
        "conclusion": "Conclusion",
        "limitations": "Limitations",
        "validation_evidence": "Review pending",
        "references": "References",
        "validation_completed": False,
        "chart_labels": ["A", "B"],
        "chart_values": [1, 2],
        "chart_title": "Result",
        "chart_source": "Synthetic fixture",
    }
    with pytest.raises(ValueError, match="title is too long"):
        build_poster_exports(record)
