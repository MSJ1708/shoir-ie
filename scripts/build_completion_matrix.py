#!/usr/bin/env python3
"""Build and check the completion matrix.

The matrix is a *view* over the two registers. It never replaces them:

* ``docs/enterprise/ENTERPRISE_GAP_REGISTER.csv`` (defects)
* ``docs/enterprise/PROMPT_REQUIREMENTS_TRACEABILITY.csv`` (requirements)

Most columns are copied or derived from a register row, so they cannot drift.
Three columns are written by a person and kept across refreshes:

* ``category``: A to F, see ``CATEGORIES``
* ``external_dependency``: what outside the repository the closure needs
* ``next_action``: the exact next step

Usage::

    python scripts/build_completion_matrix.py --check     # exit 1 on any problem
    python scripts/build_completion_matrix.py --write     # refresh derived columns and the summary
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "enterprise"
GAP_CSV = DOCS / "ENTERPRISE_GAP_REGISTER.csv"
REQ_CSV = DOCS / "PROMPT_REQUIREMENTS_TRACEABILITY.csv"
MATRIX_CSV = DOCS / "COMPLETION_MATRIX.csv"
MATRIX_MD = DOCS / "COMPLETION_MATRIX.md"

CATEGORIES = {
    "A": "Claude can implement and verify within the current environment",
    "B": "Implemented; deployment or infrastructure activation is required",
    "C": "Requires a decision or authorization from the owner",
    "D": "Requires a customer, external reviewer, supplier, identity provider or other outside party",
    "E": "Intentionally deferred; awaiting an explicit scope decision",
    "F": "Process rule; needs evidence that the process was followed",
}

GAP_STATUSES = {
    "TEST_PASSED", "IMPLEMENTED", "BLOCKED", "DEFERRED", "ISSUE_IDENTIFIED",
    "CLOSED", "INDEPENDENTLY_VALIDATED", "OPEN",
}
REQ_STATUSES = {
    "IN_PROGRESS", "PROCESS_RULE", "IMPLEMENTED", "BLOCKED", "NOT_STARTED",
    "DEFERRED", "VERIFIED",
}
# Defect rows that still need an action. TEST_PASSED rows join them only when
# the matrix lists them (a production step is open).
GAP_OUTSTANDING = {"IMPLEMENTED", "BLOCKED", "DEFERRED", "ISSUE_IDENTIFIED", "OPEN"}

HAND_COLUMNS = ("category", "external_dependency", "next_action")
COLUMNS = (
    "register", "id", "original_prompt_and_section", "requirement", "register_status",
    "current_status", "category", "exact_remaining_gap", "acceptance_criteria",
    "required_code_changes", "required_tests", "external_dependency",
    "responsible_owner", "priority_and_risk", "evidence_required_for_closure",
    "next_action",
)


def _text(value: object) -> str:
    text = "" if value is None else str(value).strip()
    return "" if text.lower() == "nan" else text


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return [{k: _text(v) for k, v in row.items()} for row in csv.DictReader(handle)]


def directive_status(register_status: str, category: str) -> str:
    """Map a register status and category to the words of the directive."""
    if category == "B":
        return "IMPLEMENTED — AWAITING DEPLOYMENT"
    if category == "C":
        return "BLOCKED — USER"
    if category == "D":
        return "BLOCKED — EXTERNAL"
    if category == "E":
        return "DEFERRED — AWAITING SCOPE DECISION"
    if category == "F":
        return "PROCESS RULE — EVIDENCE OF FOLLOWING"
    if register_status == "NOT_STARTED":
        return "NOT STARTED"
    if register_status in {"IMPLEMENTED", "VERIFIED"}:
        return register_status
    return "IN PROGRESS"


def _code_change(category: str, next_action: str) -> str:
    return {
        "A": "Yes: " + next_action,
        "B": "None in the app; the edge function or migration is deployed by the owner",
        "C": "None until the owner decides",
        "D": "None until the outside party acts",
        "E": "None; the item is excluded until a scope decision",
        "F": "None; this is a process rule",
    }.get(category, "")


def derive_gap(row: dict[str, str], hand: dict[str, str]) -> dict[str, str]:
    cat = hand.get("category", "")
    tests = row["test_method"]
    if not tests or tests.lower().startswith("no automated test"):
        tests = "No automated test is recorded" + ("; one is required" if cat in {"A", "B"} else "")
    return {
        "register": "defect",
        "id": row["id"],
        "original_prompt_and_section": f"Enterprise gap register, {row['workstream']}",
        "requirement": f"{row['component']}: {row['evidence']}",
        "register_status": row["status"],
        "current_status": directive_status(row["status"], cat),
        "exact_remaining_gap": row["residual_risk"] or "Not stated in the register",
        "acceptance_criteria": row["solution"] or "Not stated in the register",
        "required_code_changes": _code_change(cat, hand.get("next_action", "")),
        "required_tests": tests,
        "responsible_owner": row["owner"],
        "priority_and_risk": f"{row['severity']} severity; confidence {row['confidence']}",
        "evidence_required_for_closure": "Passing test, plus independent review"
        + ("; deployed function checked against the live bundle" if cat == "B" else ""),
    }


def derive_req(row: dict[str, str], hand: dict[str, str]) -> dict[str, str]:
    cat = hand.get("category", "")
    gap = row["defer_reason"] or "Not stated in the register"
    if row["status"] == "VERIFIED" and row["independent_review"]:
        gap = f"{gap} (review: {row['independent_review']})"
    tests = row["tests"]
    if tests in {"", "see expected_evidence"}:
        tests = row["expected_evidence"] or "Not stated in the register"
    return {
        "register": "requirement",
        "id": row["requirement_id"],
        "original_prompt_and_section": f"{row['source_prompt']}, section {row['source_section']}",
        "requirement": row["requirement_summary"],
        "register_status": row["status"],
        "current_status": directive_status(row["status"], cat),
        "exact_remaining_gap": gap,
        "acceptance_criteria": row["expected_evidence"] or "Not stated in the register",
        "required_code_changes": _code_change(cat, hand.get("next_action", "")),
        "required_tests": tests,
        "responsible_owner": row["workstream_owner"],
        "priority_and_risk": row["priority"] or "not rated",
        "evidence_required_for_closure": row["expected_evidence"] or "Not stated in the register",
    }


def load_matrix(path: Path = MATRIX_CSV) -> dict[tuple[str, str], dict[str, str]]:
    if not path.exists():
        return {}
    return {(row["register"], row["id"]): row for row in read_rows(path)}


def build_rows(
    gaps: list[dict[str, str]],
    reqs: list[dict[str, str]],
    existing: dict[tuple[str, str], dict[str, str]],
) -> list[dict[str, str]]:
    """Derived columns come from the registers; hand columns from ``existing``."""
    rows: list[dict[str, str]] = []
    for gap in gaps:
        key = ("defect", gap["id"])
        if gap["status"] in GAP_OUTSTANDING or key in existing:
            hand = existing.get(key, {})
            rows.append({**derive_gap(gap, hand), **{c: hand.get(c, "") for c in HAND_COLUMNS}})
    for req in reqs:
        key = ("requirement", req["requirement_id"])
        hand = existing.get(key, {})
        rows.append({**derive_req(req, hand), **{c: hand.get(c, "") for c in HAND_COLUMNS}})
    return rows


def check_registers(gaps: list[dict[str, str]], reqs: list[dict[str, str]]) -> list[str]:
    """Unique IDs, one status each, every status a known word, no blanks."""
    problems: list[str] = []
    for label, rows, key, allowed in (
        ("defect", gaps, "id", GAP_STATUSES),
        ("requirement", reqs, "requirement_id", REQ_STATUSES),
    ):
        seen = Counter(row[key] for row in rows)
        problems += [f"{label} ID {i} appears {n} times" for i, n in seen.items() if n > 1]
        problems += [f"{label} row without an ID" for row in rows if not row[key]]
        for row in rows:
            if row["status"] not in allowed:
                problems.append(f"{label} {row[key]} has status {row['status']!r}, which is not a known status")
    return problems


# A register status limits the categories it can sit in. IMPLEMENTED means the
# change exists and its local tests pass, so nothing may wait on a decision.
ALLOWED_CATEGORIES = {
    ("defect", "IMPLEMENTED"): {"A", "B"},
    ("defect", "BLOCKED"): {"C", "D"},
    ("requirement", "BLOCKED"): {"C", "D", "F"},
    ("requirement", "DEFERRED"): {"E"},
    ("requirement", "PROCESS_RULE"): {"F"},
}


def check_matrix(
    gaps: list[dict[str, str]],
    reqs: list[dict[str, str]],
    matrix: dict[tuple[str, str], dict[str, str]],
) -> list[str]:
    problems = check_registers(gaps, reqs)
    expected = build_rows(gaps, reqs, matrix)
    expected_keys = {(r["register"], r["id"]) for r in expected}
    for key in matrix:
        if key not in expected_keys:
            problems.append(f"matrix row {key[1]} ({key[0]}) is not in its register")
    for row in expected:
        who = f"{row['register']} {row['id']}"
        if row["category"] not in CATEGORIES:
            problems.append(f"{who} has no category A to F")
        if not row["next_action"]:
            problems.append(f"{who} has no next action")
        allowed = ALLOWED_CATEGORIES.get((row["register"], row["register_status"]))
        if allowed and row["category"] in CATEGORIES and row["category"] not in allowed:
            problems.append(
                f"{who} is {row['register_status']} in its register but category {row['category']}; "
                f"expected one of {sorted(allowed)}"
            )
        stored = matrix.get((row["register"], row["id"]))
        if stored is None:
            problems.append(f"{who} is missing from the matrix")
        else:
            for column in COLUMNS:
                if column not in HAND_COLUMNS and stored.get(column, "") != row[column]:
                    problems.append(f"{who}: column {column} is out of date; run --write")
                    break
    return problems


def counts(gaps, reqs, rows) -> dict[str, Counter]:
    return {
        "defect register": Counter(g["status"] for g in gaps),
        "requirement register": Counter(r["status"] for r in reqs),
        "matrix status": Counter(r["current_status"] for r in rows),
        "matrix category": Counter(r["category"] for r in rows),
    }


def write_csv(rows: list[dict[str, str]], path: Path = MATRIX_CSV) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def render_summary(gaps, reqs, rows) -> str:
    c = counts(gaps, reqs, rows)
    lines = [
        "# Completion matrix",
        "",
        "Generated by `scripts/build_completion_matrix.py` from the two registers. Do not edit the counts by hand.",
        "The registers stay the source of truth. `COMPLETION_MATRIX.csv` adds a category, a dependency and a next",
        "action to every row that still needs one. A test fails if a register row is missing from the matrix or its",
        "copied columns are out of date.",
        "",
        "## Reconciled totals",
        "",
        f"- Defects: {len(gaps)} rows, {len({g['id'] for g in gaps})} unique IDs.",
        f"- Requirements: {len(reqs)} rows, {len({r['requirement_id'] for r in reqs})} unique IDs.",
        "- Each row has exactly one status. The counts below add up to the row totals.",
        "",
        "### Defects by register status",
        "",
        "| Status | Rows |", "|---|---|",
    ]
    lines += [f"| {k} | {v} |" for k, v in sorted(c["defect register"].items())]
    lines += ["", f"Total: {sum(c['defect register'].values())}", "", "### Requirements by register status", "", "| Status | Rows |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(c["requirement register"].items())]
    lines += ["", f"Total: {sum(c['requirement register'].values())}", "", "## Matrix rows by category", "", "| Category | Meaning | Rows |", "|---|---|---|"]
    lines += [f"| {k} | {CATEGORIES[k]} | {c['matrix category'].get(k, 0)} |" for k in sorted(CATEGORIES)]
    lines += ["", f"Matrix rows: {len(rows)} (defects {sum(1 for r in rows if r['register'] == 'defect')}, requirements {sum(1 for r in rows if r['register'] == 'requirement')}).", "", "## Matrix rows by status in the words of the directive", "", "| Status | Rows |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(c["matrix status"].items())]
    lines += [
        "",
        "A row in category A has work Claude can still do here. It may also need something from outside to close;",
        "that is named in `external_dependency`. A deferred row is *awaiting* a scope decision. None is counted as",
        "approved, because no owner decision is recorded for it.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    gaps, reqs = read_rows(GAP_CSV), read_rows(REQ_CSV)
    existing = load_matrix()
    if args.write:
        rows = build_rows(gaps, reqs, existing)
        write_csv(rows)
        MATRIX_MD.write_text(render_summary(gaps, reqs, rows), encoding="utf-8")
        existing = load_matrix()
    problems = check_matrix(gaps, reqs, existing)
    for problem in problems[:60]:
        print("PROBLEM:", problem)
    if len(problems) > 60:
        print(f"... and {len(problems) - 60} more")
    print(f"{len(existing)} matrix rows; {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
