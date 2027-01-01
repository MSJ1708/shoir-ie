"""The two registers and the completion matrix must agree.

The real files are checked, and so are small synthetic registers with a planted
fault, so each check is shown to be able to fail.
"""
from __future__ import annotations

import pandas as pd
import pytest

from scripts import build_completion_matrix as matrix
from scripts import build_gap_summary


def gap(id_: str, status: str = "TEST_PASSED", **extra: str) -> dict[str, str]:
    row = {
        "id": id_, "workstream": "Security", "component": "Sign-in", "evidence": "Found in review",
        "severity": "High", "confidence": "Confirmed", "status": status, "test_method": "tests/test_x.py",
        "residual_risk": "None known", "owner": "Engineering", "solution": "Fixed",
    }
    row.update(extra)
    return row


def req(id_: str, status: str = "IN_PROGRESS", **extra: str) -> dict[str, str]:
    row = {
        "requirement_id": id_, "source_prompt": "Prompt X", "source_section": "1.2",
        "requirement_summary": "Do the thing", "priority": "P1", "status": status,
        "defer_reason": "Not finished", "expected_evidence": "A test", "tests": "tests/test_y.py",
        "workstream_owner": "Engineering", "independent_review": "",
    }
    row.update(extra)
    return row


def hand(category: str, action: str = "Do it") -> dict[str, str]:
    return {"category": category, "external_dependency": "", "next_action": action}


def matrix_for(gaps, reqs, categories):
    """Build a matrix the way --write does, from categories keyed by ID."""
    seed = {}
    for g in gaps:
        if g["id"] in categories:
            seed[("defect", g["id"])] = hand(categories[g["id"]])
    for r in reqs:
        if r["requirement_id"] in categories:
            seed[("requirement", r["requirement_id"])] = hand(categories[r["requirement_id"]])
    rows = matrix.build_rows(gaps, reqs, seed)
    return {(r["register"], r["id"]): r for r in rows}


# --- the real files ---------------------------------------------------------

def test_real_registers_have_unique_ids_and_one_known_status_each():
    problems = matrix.check_registers(matrix.read_rows(matrix.GAP_CSV), matrix.read_rows(matrix.REQ_CSV))
    assert problems == []


def test_real_completion_matrix_covers_every_outstanding_row_and_is_current():
    gaps, reqs = matrix.read_rows(matrix.GAP_CSV), matrix.read_rows(matrix.REQ_CSV)
    assert matrix.check_matrix(gaps, reqs, matrix.load_matrix()) == []


def test_real_matrix_summary_file_is_the_one_the_registers_produce():
    gaps, reqs = matrix.read_rows(matrix.GAP_CSV), matrix.read_rows(matrix.REQ_CSV)
    rows = matrix.build_rows(gaps, reqs, matrix.load_matrix())
    assert matrix.MATRIX_MD.read_text(encoding="utf-8") == matrix.render_summary(gaps, reqs, rows)


def test_real_gap_summary_file_is_the_one_the_register_produces():
    produced = build_gap_summary.summary(pd.read_csv(build_gap_summary.REGISTER, keep_default_na=False))
    assert build_gap_summary.SUMMARY.read_text(encoding="utf-8") == produced


def test_every_defect_that_is_not_fixed_is_in_the_matrix_with_a_category():
    gaps = matrix.read_rows(matrix.GAP_CSV)
    stored = matrix.load_matrix()
    open_ids = {g["id"] for g in gaps if g["status"] in matrix.GAP_OUTSTANDING}
    assert open_ids  # the register does list unfinished work
    assert {i for (reg, i) in stored if reg == "defect"} >= open_ids
    assert all(stored[("defect", i)]["category"] in matrix.CATEGORIES for i in open_ids)


# --- planted faults in synthetic registers ----------------------------------

def test_a_repeated_defect_id_is_named():
    problems = matrix.check_registers([gap("SEC-1"), gap("SEC-1", "OPEN")], [])
    assert problems == ["defect ID SEC-1 appears 2 times"]


def test_a_repeated_requirement_id_is_named():
    problems = matrix.check_registers([], [req("REQ-9"), req("REQ-9")])
    assert problems == ["requirement ID REQ-9 appears 2 times"]


def test_an_unknown_status_is_named():
    problems = matrix.check_registers([gap("SEC-2", "DONE")], [req("REQ-1", "FINISHED")])
    assert problems == [
        "defect SEC-2 has status 'DONE', which is not a known status",
        "requirement REQ-1 has status 'FINISHED', which is not a known status",
    ]


def test_a_row_without_an_id_is_reported():
    assert matrix.check_registers([gap("")], []) == ["defect row without an ID"]


def test_a_requirement_missing_from_the_matrix_is_reported_with_what_it_lacks():
    reqs = [req("REQ-1")]
    problems = matrix.check_matrix([], reqs, {})
    assert "requirement REQ-1 has no category A to F" in problems
    assert "requirement REQ-1 has no next action" in problems
    assert "requirement REQ-1 is missing from the matrix" in problems


def test_a_copied_column_that_no_longer_matches_the_register_is_reported():
    reqs = [req("REQ-1")]
    stored = matrix_for([], reqs, {"REQ-1": "A"})
    reqs[0]["defer_reason"] = "Changed in the register after the matrix was written"
    problems = matrix.check_matrix([], reqs, stored)
    assert problems == ["requirement REQ-1: column exact_remaining_gap is out of date; run --write"]


def test_a_matrix_row_for_an_id_the_register_does_not_have_is_reported():
    stored = matrix_for([], [req("REQ-1")], {"REQ-1": "A"})
    stored[("requirement", "REQ-404")] = {"register": "requirement", "id": "REQ-404", **hand("A")}
    problems = matrix.check_matrix([], [req("REQ-1")], stored)
    assert problems == ["matrix row REQ-404 (requirement) is not in its register"]


@pytest.mark.parametrize(
    ("register", "status", "category", "allowed"),
    [
        ("defect", "IMPLEMENTED", "C", ["A", "B"]),   # waiting on a decision is not IMPLEMENTED
        ("defect", "BLOCKED", "A", ["C", "D"]),       # blocked means Claude has nothing to do
        ("requirement", "PROCESS_RULE", "A", ["F"]),
        ("requirement", "DEFERRED", "A", ["E"]),
        ("requirement", "BLOCKED", "B", ["C", "D", "F"]),
    ],
)
def test_a_status_and_category_that_contradict_each_other_are_reported(register, status, category, allowed):
    gaps = [gap("G-1", status)] if register == "defect" else []
    reqs = [req("R-1", status)] if register == "requirement" else []
    ident = "G-1" if register == "defect" else "R-1"
    stored = matrix_for(gaps, reqs, {ident: category})
    problems = matrix.check_matrix(gaps, reqs, stored)
    assert problems == [
        f"{register} {ident} is {status} in its register but category {category}; expected one of {allowed}"
    ]


def test_a_fixed_defect_is_left_out_unless_the_matrix_lists_it_for_a_production_step():
    gaps = [gap("SEC-7"), gap("SEC-8"), gap("SEC-9", "OPEN")]
    stored = matrix_for(gaps, [], {"SEC-8": "B", "SEC-9": "A"})
    ids = {i for (_, i) in stored}
    assert ids == {"SEC-8", "SEC-9"}  # SEC-7 is fixed and unlisted; SEC-8 has an open production step
    assert matrix.check_matrix(gaps, [], stored) == []


# --- the words of the directive ----------------------------------------------

@pytest.mark.parametrize(
    ("register_status", "category", "expected"),
    [
        ("IN_PROGRESS", "A", "IN PROGRESS"),
        ("NOT_STARTED", "A", "NOT STARTED"),
        ("IMPLEMENTED", "A", "IMPLEMENTED"),
        ("VERIFIED", "C", "BLOCKED — USER"),
        ("IMPLEMENTED", "B", "IMPLEMENTED — AWAITING DEPLOYMENT"),
        ("BLOCKED", "C", "BLOCKED — USER"),
        ("IN_PROGRESS", "D", "BLOCKED — EXTERNAL"),
        ("DEFERRED", "E", "DEFERRED — AWAITING SCOPE DECISION"),
        ("PROCESS_RULE", "F", "PROCESS RULE — EVIDENCE OF FOLLOWING"),
    ],
)
def test_directive_status_words(register_status, category, expected):
    assert matrix.directive_status(register_status, category) == expected


def test_a_deferred_row_is_never_called_approved():
    for category in matrix.CATEGORIES:
        assert "APPROVED" not in matrix.directive_status("DEFERRED", category)


def test_summary_counts_add_up_to_the_row_totals():
    gaps = [gap("G-1"), gap("G-2"), gap("G-3", "OPEN")]
    reqs = [req("R-1"), req("R-2", "PROCESS_RULE")]
    rows = matrix.build_rows(gaps, reqs, {
        ("defect", "G-3"): hand("A"), ("requirement", "R-1"): hand("A"), ("requirement", "R-2"): hand("F"),
    })
    text = matrix.render_summary(gaps, reqs, rows)
    assert "| TEST_PASSED | 2 |" in text and "| OPEN | 1 |" in text and "Total: 3" in text
    assert "| IN_PROGRESS | 1 |" in text and "| PROCESS_RULE | 1 |" in text and "Total: 2" in text
    assert "Matrix rows: 3 (defects 1, requirements 2)." in text
