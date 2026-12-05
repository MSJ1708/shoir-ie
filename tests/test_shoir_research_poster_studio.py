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



def test_poster_chart_accepts_negative_values_and_preserves_them_in_editable_chart():
    import io

    from pptx import Presentation

    record = {
        "poster_context": "Industrial engineering research",
        "title": "Cost variance by scenario",
        "authors_affiliation": "Student researcher",
        "data_provenance": "IMPORTED",
        "data_source": "Verified synthetic fixture",
        "overview": "Compare observed scenario cost deviations.",
        "objectives": "Show positive and negative changes.",
        "methodology": "Calculate variance from a stated baseline.",
        "results_summary": "Some scenarios improve and others worsen.",
        "conclusion": "Interpret the direction and magnitude with context.",
        "limitations": "Synthetic test data only.",
        "validation_evidence": "Unit-test fixture; not operational validation.",
        "references": "Reference check pending.",
        "validation_completed": False,
        "chart_labels": ["Increase", "Decrease", "Neutral"],
        "chart_values": [5.0, -3.0, 0.0],
        "chart_title": "Cost variance",
        "chart_source": "Synthetic test fixture",
        "chart_unit": "SAR",
    }
    exports = build_poster_exports(record)
    presentation = Presentation(io.BytesIO(exports["pptx"]))
    chart_shapes = [
        shape for shape in presentation.slides[0].shapes
        if getattr(shape, "has_chart", False)
    ]
    assert len(chart_shapes) == 1
    assert list(chart_shapes[0].chart.series[0].values) == [5.0, -3.0, 0.0]
    assert exports["pdf"].startswith(b"%PDF")
