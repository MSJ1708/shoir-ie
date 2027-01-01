"""The pilot package (V11A-7.3, 7.4, 7.5, FU-29) must stay a template: every required item present, true statements, no figure.

The lists of required items are copied here from the Annex (7.3, 7.4, 7.5) and from the follow-up prompt (28, 29), so a missing item is
found even when the package and its table are changed together.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from package_claims import pinned, stale, unpinned, unreviewed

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

# The state the package gives each item of its two state tables. The words are pinned because a changed word is a claim: "Exists"
# for a document that has never been written would pass every other check (the file named beside it exists). Change a state here
# only together with the file that makes it true.
EVIDENCE_STATE = {
    "Target use-case definition": "Partly", "Named personas and workflow": "Partly",
    "Synthetic demonstration environment": "Partly", "Data onboarding checklist and mapping templates": "Partly",
    "Security and tenant-isolation evidence": "Exists", "Engineering calculation validation evidence": "Partly",
    "User guide and training path": "Exists", "Support and incident contact process": "Partly",
    "Pilot success metrics and exit criteria": "Partly", "Known limitations and excluded use cases": "Exists",
    "Backup and restore evidence": "Partly", "Release, version and change log": "Exists",
    "Customer feedback and defect triage process": "Partly",
}
DOCUMENT_STATE = {
    "Ideal customer profile": "Exists as a template", "Customer qualification scorecard": "Exists as a template", "Design-partner invitation": "Exists as a template",
    "Discovery interview guide": "Exists as a template", "Problem-validation questionnaire": "Exists as a template", "Data-readiness checklist": "Partly",
    "Security-readiness pack": "Partly", "Pilot proposal": "Not issued", "Evaluation agreement": "Not written",
    "Success measurement framework": "Exists", "Pilot close-out report": "Exists as a template",
}

# Every sentence of the package that matches a kind of claim: a number, a benefit word, an approval or result word, a title and a
# name (see ``package_claims``). Each was read on 2026-12-27 by the session that wrote the change and says what the grouping says;
# the owner has not read them. A new sentence of such a kind fails the test below until someone adds it here. The scan by kind
# does not find every wording, so every sentence is also pinned (``test_every_sentence_of_the_package_is_pinned``).
READ_AND_ALLOWED = [
    # Statements that nothing has happened.
    "No organisation has been contacted, none has agreed, no price is proposed and no proposal is issued.",
    "None is contacted and none has agreed.",
    "No figure of any kind is in this package, and none may be quoted until it has been measured.",
    "Pilot register (empty until the owner approves a first contact)",
    # Statements that an approval is needed, and who gives it.
    "A pilot is not an enterprise production approval: a customer still needs its own security, legal, infrastructure, "
    "operational and engineering acceptance.",
    "The owner decides; no one is charged without approval",
    "The owner approves each of these (OWNER_DECISIONS.md, D-02, D-11, D-12).",
    "Section 2 is its skeleton; a proposal needs the owner's approval",
    "Deploy the reviewed version; confirm a backup of the live service and restore it once; approve terms and a data processing "
    "agreement with a lawyer; name a support contact.",
    # What a pilot record or report will hold once there is a pilot. Each says what must be agreed or measured, not a result.
    "The measures of section 4, agreed in writing before the start",
    "How a change of scope, data or dates is agreed in writing",
    "PILOT_PACKAGE.md, section 4; the values are agreed per pilot",
    "The objective of section 2 and whether the sponsor accepted",
    "In the customer's words, confirmed by the sponsor",
    "What may be said in public",
    "Support time and customer-reported issues",
    # The rules for a value that has not been measured.
    "A time saving is reported only with the sample size, the median, the range, the method and the limits.",
    "Four kinds of claim are kept apart: modelled benefit (a calculation or a simulation), pilot-observed benefit (measured during "
    "the pilot), customer-confirmed benefit (confirmed by an authorised customer representative) and published case-study claim "
    "(approved for public use).",
    # The verdict quoted from READINESS_BY_SEGMENT.md, and the one duration the draft in CUSTOMER_TRUST_AND_LIFECYCLE.md gives.
    "Every other segment is No-Go or NOT YET VERIFIED there.",
    "A six-week outline in CUSTOMER_TRUST_AND_LIFECYCLE.md (a draft; the owner decides)",
    # The third stop condition of section 5.
    "saved work is lost.",
    # What has not happened, stated as such. test_the_verdict_and_the_open_items_it_quotes... checks the first three against the
    # files they name.
    "The eight account-service fixes are not deployed (EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md).",
    "No load has been measured on the hosted service (HOSTED_LOAD_TEST_PROCEDURE.md, not run).",
    "The live project was never restored from a backup (PERSISTENCE_AND_RECOVERY_REPORT.md).",
    "PERSISTENCE_AND_RECOVERY_REPORT.md: a restore drill on a disposable database; the live project was never restored",
    # How a value is to be measured once there is a pilot.
    "How value is measured (Annex 7.5 and FU 28)",
    "The baseline is the customer's own way of working, measured before the pilot, including every step: data cleaning, data "
    "preparation, upload, configuration, validation, engineering review, analysis, interpretation, export and rework.",
    "Measured values",
]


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


def test_the_state_of_every_item_in_the_two_state_tables_is_the_one_that_was_read():
    assert {row[0]: row[1] for row in table(section(3))} == EVIDENCE_STATE
    assert {row[0]: row[1] for row in table(section(9))} == DOCUMENT_STATE


def test_a_state_changed_to_a_better_word_is_found_even_when_a_real_file_is_named_beside_it():
    planted = PACKAGE.replace("| Named personas and workflow | Partly | `DESIGN_PARTNER_KIT.md`, section 1: drafts to test in interviews, not research |",
                              "| Named personas and workflow | Exists | `READINESS_BY_SEGMENT.md` |")
    assert planted != PACKAGE
    assert {row[0]: row[1] for row in table(section(3, planted))} != EVIDENCE_STATE
    # The check that was there before accepts it: the state is allowed and the file exists.
    row = next(row for row in table(section(3, planted)) if row[0] == "Named personas and workflow")
    assert row[1] in {"Exists", "Partly", "Not available"} and (ROOT / "docs" / "enterprise" / "READINESS_BY_SEGMENT.md").exists()


def test_every_sentence_that_could_carry_a_figure_a_benefit_a_result_or_an_approval_has_been_read():
    assert unreviewed(PACKAGE, READ_AND_ALLOWED) == []
    assert stale(PACKAGE, READ_AND_ALLOWED) == []  # an entry whose sentence was removed or changed is not left behind


@pytest.mark.parametrize("invented", [
    "A pilot customer saves 30 minutes a week.",
    "The first pilot cut set-up time by a third.",
    "Customers confirmed a 20 % benefit.",
    "Planners finish the weekly schedule in half the time.",
    "Pilot fee: forty per cent of the first year.",
    "Three customers reported less rework.",
    "The first pilot with Gulf Metals succeeded and the sponsor, Khalid Al-Mansour, signed the close-out report.",
    "The tenant isolation test passed.",
    "The pilot costs 5000 dollars a month.",
    "Two have agreed.",
    "Example Foods cut planning time in half.",
])
def test_an_invented_claim_added_to_the_package_is_found_even_when_the_old_patterns_miss_it(invented):
    planted = PACKAGE.replace("## 5. Stop at once if", f"{invented}\n\n## 5. Stop at once if")
    assert planted != PACKAGE
    assert unreviewed(planted, READ_AND_ALLOWED) == [invented]


def test_every_sentence_of_the_package_is_pinned():
    """A unit that is new, changed, moved or repeated fails until someone changes tests/package_sentences/PILOT_PACKAGE.txt.

    It shows that a change was seen in a diff, not that a sentence is true.
    """
    added, removed = unpinned(PACKAGE, pinned("PILOT_PACKAGE.txt"))
    assert added == [], "not pinned: read each, then add it to the pin file"
    assert removed == [], "pinned but no longer in the package: remove it from the pin file"


@pytest.mark.parametrize("invented", [
    # An independent review planted these in the real package on 2026-12-27; no scan by kind found any of them.
    "Gulf Metals is running the pilot at two plants.",
    "Fifty companies are waiting.",
    "The price is five thousand a month.",
    "The package was sent to Fatima Al-Harbi on Sunday.",
    "The interface is available in Arabic.",
])
def test_a_claim_that_no_kind_of_claim_expects_is_found_because_every_sentence_is_pinned(invented):
    planted = PACKAGE.replace("## 5. Stop at once if", f"{invented}\n\n## 5. Stop at once if")
    assert planted != PACKAGE
    assert unreviewed(planted, READ_AND_ALLOWED) == [], "control: the scan by kind does not see it"
    assert unpinned(planted, pinned("PILOT_PACKAGE.txt")) == ([invented], [])


def _swap_two_evidence_cells(text: str) -> str:
    one = "`TENANT_SECURITY_AND_ACCESS_REPORT.md`; internal reviews only, no outside test"
    two = "`REMAINING_BLOCKERS_AND_RISKS.md`; `READINESS_BY_SEGMENT.md`"
    assert one in text and two in text
    return text.replace(one, "@@").replace(two, one).replace("@@", two)


FENCED = "```Fifty companies are waiting and Gulf Metals runs the pilot.```"
PINNED_PILOT = "PILOT_PACKAGE.txt"


@pytest.mark.parametrize(("name", "plant"), [
    # Independent review of a2eef4a0 (finding D): each of these passed the pin check of that commit.
    ("a fence opened and closed on its own line", lambda s: s.replace("## 5. Stop at once if", f"{FENCED}\n\n## 5. Stop at once if")),
    ("a fence opened and closed inside a paragraph", lambda s: s.replace("It holds no result.", f"It holds no result. {FENCED}")),
    ("two evidence cells swapped", _swap_two_evidence_cells),
    ("a dash replaced by 40", lambda s: s.replace("| Named people and their roles | — |", "| Named people and their roles | 40 |")),
    ("a dash replaced by 12000", lambda s: s.replace("| One named person who accepts the result | — |", "| One named person who accepts the result | 12000 |")),
    ("a line of only a number", lambda s: s.replace("## 5. Stop at once if", "12000\n\n## 5. Stop at once if")),
    ("a list item of only a number", lambda s: s.replace("## 5. Stop at once if", "- 95\n\n## 5. Stop at once if")),
    ("a heading of only a number", lambda s: s.replace("## 5. Stop at once if", "### 40\n\n## 5. Stop at once if")),
    ("a numbered item of only a number", lambda s: s.replace("## 5. Stop at once if", "1. 95\n\n## 5. Stop at once if")),
    # Independent review of eb1c700e: markers and the shape of a table.
    ("a number written as a list marker at the start of a line", lambda s: s.replace("\nWritten 2026-12-27.", "\n40. Written 2026-12-27.")),
    ("a number written as a marker in a dash cell", lambda s: s.replace("| Named people and their roles | — |", "| Named people and their roles | 12000. — |")),
    ("a heading level changed", lambda s: s.replace("## 5. Stop at once if", "### 5. Stop at once if")),
    ("an empty cell inserted", lambda s: s.replace("| Named people and their roles | — |", "| Named people and their roles |  | — |")),
    ("an extra separator row", lambda s: re.sub(r"(\n\|[-| :]+\|\n)", r"\1|---|---|\n", s, count=1)),
    ("a fence line that never closes", lambda s: s.replace("## 5. Stop at once if", "```\n\n## 5. Stop at once if")),
])
def test_a_change_that_got_through_an_earlier_pin_check_is_now_reported(name, plant):
    planted = plant(PACKAGE)
    assert planted != PACKAGE, name
    added, removed = unpinned(planted, pinned(PINNED_PILOT))
    assert added, name
    if "opened and closed" in name:
        assert "[code] Fifty companies are waiting and Gulf Metals runs the pilot." in added


def test_a_claim_worded_into_an_allowed_sentence_is_found_because_the_sentence_no_longer_matches():
    changed = PACKAGE.replace("None is contacted and none has agreed.", "Two are contacted and one has agreed.")
    assert changed != PACKAGE
    assert unreviewed(changed, READ_AND_ALLOWED) == ["Two are contacted and one has agreed."]
    assert stale(changed, READ_AND_ALLOWED) == ["None is contacted and none has agreed."]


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
