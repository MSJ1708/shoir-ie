"""The pilot package (V11A-7.3, 7.4, 7.5, FU-29) must stay a template: every required item present, true statements, no figure.

The lists of required items are copied here from the Annex (7.3, 7.4, 7.5) and from the follow-up prompt (28, 29), so a missing item is
found even when the package and its table are changed together.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTERPRISE = ROOT / "docs" / "enterprise"
PACKAGE = (ENTERPRISE / "PILOT_PACKAGE.md").read_text(encoding="utf-8")

ANNEX_7_4 = ["Objective", "Customer problem", "Participants", "Business sponsor", "Technical owner",
             "Module or workflow being evaluated", "Scope and exclusions", "Duration", "Customer data ownership", "Data handling",
             "Security responsibilities", "Confidentiality", "Support responsibilities", "Deliverables", "Price and payment conditions",
             "Success metrics", "Acceptance criteria", "Failure criteria", "Change control", "Completion and termination",
             "Permission for case studies or public claims"]
ANNEX_7_5 = ["Traditional task time", "SHOIR-IE task time", "Calculation accuracy", "Repeatability", "User adoption",
             "Customer outcomes", "Errors", "Support burden", "Customer satisfaction", "Commercial interest"]
FOLLOW_UP_29 = ["Target use-case definition", "Named personas and workflow", "Synthetic demonstration environment",
                "Data onboarding checklist and mapping templates", "Security and tenant-isolation evidence",
                "Engineering calculation validation evidence", "User guide and training path", "Support and incident contact process",
                "Pilot success metrics and exit criteria", "Known limitations and excluded use cases", "Backup and restore evidence",
                "Release, version and change log", "Customer feedback and defect triage process"]
ANNEX_7_3 = ["Ideal customer profile", "Customer qualification scorecard", "Design-partner invitation", "Discovery interview guide",
             "Problem-validation questionnaire", "Data-readiness checklist", "Security-readiness pack", "Pilot proposal",
             "Evaluation agreement", "Success measurement framework", "Pilot close-out report"]
CLAIM_KINDS = ["modelled benefit", "pilot-observed benefit", "customer-confirmed benefit", "published case-study claim"]


def section(number: int, text: str = PACKAGE) -> str:
    match = re.search(rf"^## {number}\. .*?(?=^## \d+\. |\Z)", text, re.S | re.M)
    assert match, f"section {number} is missing"
    return match.group(0)


def table(text: str) -> list[list[str]]:
    """The body rows of the first table in ``text``, as lists of cells."""
    body = [line for line in text.splitlines() if line.startswith("|")][2:]
    return [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in body]


def figures(text: str) -> list[str]:
    """A price, a percentage or a currency amount: none may be in the package, because none has been measured or decided."""
    number = r"\d+(?:,\d{3})*(?:\.\d+)?"
    return re.findall(rf"(?:[$€£]|USD|SAR|EUR)\s?{number}|{number}\s?(?:%|per cent|percent|USD|SAR)", text)


def read(name: str) -> str:
    return (ENTERPRISE / name).read_text(encoding="utf-8")


# --- the package states no more than it is -------------------------------------------------------

def test_it_says_that_no_one_is_contacted_nothing_is_priced_and_nothing_is_sent():
    head = PACKAGE.split("## 1.")[0]
    for stated in ("Status: not sent", "No organisation has been contacted", "none has agreed", "no price is proposed", "no proposal is issued"):
        assert stated in head, stated


def test_every_file_it_names_exists():
    named = set(re.findall(r"`([A-Za-z0-9_./-]+\.(?:py|md|csv))`", PACKAGE))
    assert {"READINESS_BY_SEGMENT.md", "OWNER_DECISIONS.md", "PENETRATION_TEST_PACKAGE.md", "tests/test_first_steps.py"} <= named
    folders = (ROOT, ROOT / "docs", ENTERPRISE)
    assert [name for name in sorted(named) if not any((folder / name).exists() for folder in folders)] == []


def test_it_holds_no_price_no_percentage_and_no_time_saving():
    assert figures(PACKAGE) == []
    assert not re.search(r"\b(?:saves?|saved|reduces?|reduced)\b.{0,40}\b(?:minutes?|hours?|days?)\b", PACKAGE, re.I)


def test_the_scan_for_figures_finds_a_price_and_a_percentage():
    assert figures("The pilot costs $4,500 and saves 12%.") == ["$4,500", "12%"]
    assert figures("The fee is SAR 3000, or 40 percent of that.") == ["SAR 3000", "40 percent"]
    assert figures("Six weeks, three to five organisations, version 2026-10-21") == []


# --- every item the Annex and the follow-up prompt require ---------------------------------------

def test_the_pilot_record_has_every_item_of_annex_7_4_in_order_and_the_price_is_not_set_here():
    rows = table(section(2))
    assert [row[1] for row in rows] == ANNEX_7_4
    assert [row[0] for row in rows] == [str(i) for i in range(1, 22)]
    price = next(row for row in rows if row[1] == "Price and payment conditions")
    assert price[2] == "Owner" and "Not proposed here" in price[3] and price[4] == "—"
    assert {row[2] for row in rows} <= {"Joint", "Customer", "Owner", "Owner and customer", "Owner and customer, with a lawyer"}


def test_the_measurements_of_annex_7_5_and_the_four_kinds_of_claim_are_there():
    text = section(4)
    assert [row[0] for row in table(text)] == ANNEX_7_5
    assert all(row[1] for row in table(text))
    for kind in CLAIM_KINDS:
        assert kind in text, kind
    for rule in ("sample size", "median", "range", "never compared with only the last step"):
        assert rule in text, rule


def test_the_evidence_index_has_the_thirteen_items_of_the_follow_up_prompt_and_each_state_is_true_to_its_files():
    rows = table(section(3))
    assert [row[0] for row in rows] == FOLLOW_UP_29
    for item, state, where in rows:
        assert state in {"Exists", "Partly", "Not available"}, item
        paths = re.findall(r"`([A-Za-z0-9_./-]+\.(?:py|md|csv))`", where)
        if state == "Not available":
            assert where == "—" and paths == [], item
        else:
            assert paths and all(any((folder / p).exists() for folder in (ROOT, ROOT / "docs", ENTERPRISE)) for p in paths), item


def test_the_design_partner_documents_of_annex_7_3_are_all_listed_and_none_is_claimed_as_sent():
    rows = table(section(9))
    assert [row[0] for row in rows] == ANNEX_7_3
    assert {row[1] for row in rows} <= {"Exists", "Exists as a template", "Partly", "Not written", "Not issued"}
    assert "Pilot proposal" in {row[0] for row in rows if row[1] == "Not issued"}


def test_the_registers_of_pilots_and_the_measurement_sheets_hold_no_result():
    rows = table(section(8))
    assert len(rows) == 3 and all(set(row) == {"—"} for row in rows)


# --- the statements about the rest of the repository are the ones in those files ------------------

def test_the_verdict_and_the_open_items_it_quotes_are_the_ones_in_their_own_files():
    assert "**No-Go today, nearest to a pilot**" in read("READINESS_BY_SEGMENT.md")
    assert "**No-Go today** for a small business" in section(1)
    assert "No named support person" in read("READINESS_BY_SEGMENT.md")
    assert "The live project was never restored" in read("READINESS_BY_SEGMENT.md")
    assert "The eight fixes below are in git only" in read("EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md")
    assert "**Status: not sent." in read("PENETRATION_TEST_PACKAGE.md")
    assert "**Status: not run." in read("HOSTED_LOAD_TEST_PROCEDURE.md")
    for stated in ("eight account-service fixes are not deployed", "No outside security test", "No load has been measured", "never restored", "No named support person"):
        assert stated in section(1), stated


def test_the_draft_statements_it_cites_are_in_the_customer_trust_document():
    trust = read("CUSTOMER_TRUST_AND_LIFECYCLE.md")
    for heading in ("## Export and deletion", "## Data inventory (what the app stores)", "## Implementation method (Annex 12.19)"):
        assert heading in trust, heading
    assert "A draft for the owner. No customer has been contacted, and no price is proposed." in trust
    assert "- **Length:** 6 weeks." in trust and "six-week outline" in section(2)


def test_it_names_the_three_stop_conditions_of_the_customer_trust_outline():
    trust = read("CUSTOMER_TRUST_AND_LIFECYCLE.md")
    stops = ["a result is used for a safety decision", "data of another customer appears", "saved work is lost"]
    assert all(stop in section(5) for stop in stops)
    assert "**Stop at once if:** a result is used for a safety decision, data of another customer appears, or saved work is lost." in trust
