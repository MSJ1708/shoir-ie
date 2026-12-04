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
