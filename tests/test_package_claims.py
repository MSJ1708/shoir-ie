"""The scan that stands behind the pilot package and the Arabic review package (independent review, finding 7).

Both packages promise that nothing in them has been measured, approved or reviewed. Their tests used to look for a few
patterns (a price, a percentage, "saves ... minutes"), so a sentence worded another way passed. The scan in
``package_claims`` finds sentences of certain kinds (a figure, a benefit, a result, an approval, a title and a name). It does not
find every wording: a review planted "Two plants use the product today", "The contract is in place" and "The product is secure",
and the scan does not see them. So the package tests also pin every sentence of each package (``unpinned``). These tests show what
the scan finds, what the pin check finds, and that plain sentences are left alone.

The sentences below are invented for this test. None of them is in either package.
"""
from __future__ import annotations

import re

import pytest
from package_claims import PINS, claim_sentences, numbers, pinned, sentences, stale, unpinned, unreviewed

# (invented sentence, a kind the scan must report for it)
INVENTED = [
    ("The pilot costs $4,500 a year.", "price or percentage"),
    ("The fee is SAR 3000 a month.", "price or percentage"),
    ("Customers confirmed a 20 % benefit.", "price or percentage"),
    ("The fee is forty per cent of the first year.", "quantity of time or money"),
    ("A pilot saves 30 minutes a week.", "benefit"),
    ("A pilot customer finishes in thirty minutes.", "quantity of time or money"),
    ("Planners finish the weekly schedule in half the time.", "multiplier"),
    ("Set-up is twice as quick.", "multiplier"),
    ("The first pilot cut set-up time by a third.", "multiplier"),
    ("Cycle time improved after the first month.", "benefit"),
    ("Customers see less rework.", "comparison"),
    ("Error rate went from 8 to 2.", "number"),
    ("Reviewed by Dr. Hassan Al-Qahtani.", "person"),
    ("The reviewer Fatima Al-Harbi signed the terms.", "person"),
    ("Reviewer: Fatima Al-Harbi.", "person"),
    ("Three customers reported a better week.", "reported outcome"),
    ("Users loved the dashboard.", "reported outcome"),
    ("The sponsor accepted the pilot.", "approval or result"),
    ("The tenant isolation test passed.", "approval or result"),
    ("The first pilot succeeded.", "approval or result"),
    ("Arabic is supported.", "capability claim"),
    ("The product is fully compliant.", "capability claim"),
]

# Plain sentences of the kind a template needs. The scan must not ask a person to read these.
PLAIN = [
    "Written 2026-12-27.",
    "The planning aim is three to five organisations.",
    "See section 4 and stages 4, 6 and 9 of the outline.",
    "Contacting a partner, naming a price and signing anything need the owner (D-13 and D-15).",
    "The baseline is the customer's own way of working, from data preparation to export.",
    "Every cell that is not filled stays blank.",
    "Annex 7.4 and FU 28 name the items.",
]


@pytest.mark.parametrize(("sentence", "kind"), INVENTED)
def test_an_invented_sentence_is_found_and_the_scan_names_why(sentence, kind):
    found = claim_sentences(sentence)
    assert [s for s, _ in found] == [sentence]
    assert kind in found[0][1]


@pytest.mark.parametrize("sentence", PLAIN)
def test_a_plain_sentence_is_left_alone(sentence):
    assert claim_sentences(sentence) == []


def test_the_old_patterns_missed_some_of_these_and_the_scan_does_not():
    """The checks that the package tests had before: a price or percentage, or 'saves ... minutes'."""
    number = r"\d+(?:,\d{3})*(?:\.\d+)?"
    old_price = rf"(?:[$€£]|USD|SAR|EUR)\s?{number}|{number}\s?(?:%|per cent|percent|USD|SAR)"
    old_saving = r"\b(?:saves?|saved|reduces?|reduced)\b.{0,40}\b(?:minutes?|hours?|days?)\b"
    missed = [s for s, _ in INVENTED if not re.search(old_price, s) and not re.search(old_saving, s, re.I)]
    # Working: the old patterns find only the four sentences with a currency sign, a percent sign or "saves ... minutes".
    assert len(INVENTED) - len(missed) == 4
    assert len(missed) == 18
    assert [s for s in missed if not claim_sentences(s)] == []


def test_a_number_that_is_only_a_pointer_is_not_a_figure():
    assert numbers("Section 4, item 20, stages 4, 6 and 9, V11A-7.4, D-13, FU-29, 2026-12-27, test_shoir_160.py") == []
    assert numbers("Item 20 went from 58 to 57.") == ["58", "57"]


def test_list_numbers_heading_numbers_and_index_cells_are_not_sentences():
    markdown = "## 2. What every record states\n\n1. First thing.\n2. Second thing.\n\n| # | Item |\n|---|---|\n| 1 | Objective |\n"
    assert sentences(markdown) == ["What every record states", "First thing.", "Second thing.", "Item", "Objective"]


def test_markdown_emphasis_and_backticks_do_not_hide_or_change_a_sentence():
    assert sentences("**Status: not sent.** The fee is `40 %` of it.") == ["Status: not sent.", "The fee is 40 % of it."]
    assert [s for s, _ in claim_sentences("The fee is **40 %** of it.")] == ["The fee is 40 % of it."]


def test_a_sentence_in_a_table_cell_is_found():
    table = "| Measurement | Required evidence |\n|---|---|\n| Traditional task time | Customers save 12 minutes |\n"
    assert [s for s, _ in claim_sentences(table)] == ["Customers save 12 minutes"]


def test_a_sentence_in_a_code_block_is_not_prose():
    assert claim_sentences("```\nsaves 30 minutes\n```\nNothing else.") == []


def test_unpinned_finds_an_added_a_removed_a_repeated_and_a_code_block_sentence():
    text = "# Title\n\nFirst sentence. Second sentence.\n\n| Cell one | Cell two |\n"
    pins = ["# Title", "First sentence.", "Second sentence.", "Cell one", "Cell two", "[row]"]
    assert unpinned(text, pins) == ([], [])
    assert unpinned(text + "\nA new sentence.\n", pins) == (["A new sentence."], [])
    assert unpinned(text.replace("Second", "Third"), pins) == (["Third sentence."], ["Second sentence."])
    assert unpinned(text + "\nFirst sentence.\n", pins) == (["First sentence."], []), "a sentence repeated once more is new"
    assert unpinned(text + "\n```\nFifty companies are waiting.\n```\n", pins) == (["[code] Fifty companies are waiting."], [])


# Independent review of a2eef4a0 (finding D): the pin check did not compare order, dropped a fence that opens and closes on one line,
# and dropped a unit that is only digits or a dash. Each case below got through; each is now reported.
def test_a_sentence_moved_to_another_place_is_reported_as_added_and_as_removed():
    pins = ["# Title", "First sentence.", "Second sentence.", "Third sentence."]
    moved = "# Title\n\nSecond sentence. First sentence. Third sentence.\n"
    added, removed = unpinned(moved, pins)
    assert added == removed and len(added) == 1, (added, removed)


def test_two_cells_swapped_in_a_table_are_reported():
    table = "| Item | Evidence |\n|---|---|\n| Security | Exists | Report one |\n| Limits | Exists | Report two |\n"
    pins = sentences(table, pin=True)
    assert pins[-1] == "[row]" and "Report one" in pins
    assert unpinned(table, pins) == ([], [])
    swapped = table.replace("Report one", "@@").replace("Report two", "Report one").replace("@@", "Report two")
    assert unpinned(swapped, pins) != ([], [])


@pytest.mark.parametrize(("planted", "pins"), [
    ("```Fifty companies are waiting.```", ["# Title"]),
    ("Some text ```Fifty companies are waiting.``` more text.", ["# Title", "Some text", "more text."]),  # the fence splits the paragraph
])
def test_a_fence_that_opens_and_closes_on_one_line_is_pinned_as_code(planted, pins):
    assert unpinned(f"# Title\n\n{planted}\n", pins) == (["[code] Fifty companies are waiting."], [])


@pytest.mark.parametrize(("line", "unit"), [("12000", "12000"), ("- 95", "- 95"), ("### 40", "### 40"), ("1. 95", "1. 95"), ("2026", "2026")])
def test_a_line_that_is_only_a_number_is_not_ignored(line, unit):
    assert unpinned(f"# Title\n\n{line}\n", ["# Title"]) == ([unit], [])


# Independent review of eb1c700e: a number written as a list marker in front of a pinned unit, and structure (heading level, list item
# turned paragraph, empty cell, row boundary, separator row, a lone fence line) were not compared. Markers and structure are pinned now.

def test_a_number_written_as_a_list_marker_is_seen():
    base = "# Title\n\nNone is contacted and none has agreed.\n"
    pins = sentences(base, pin=True)
    assert unpinned(base, pins) == ([], [])
    planted = base.replace("None is", "40. None is")
    assert unpinned(planted, pins) == (["40. None is contacted and none has agreed."], ["None is contacted and none has agreed."])
    cell = "| Item | Value |\n|---|---|\n| Agreement | — |\n"
    cell_pins = sentences(cell, pin=True)
    assert unpinned(cell.replace("| — |", "| 12000. — |"), cell_pins) == (["12000. —"], ["—"])


def test_a_marker_that_is_pinned_passes_and_one_that_changed_is_reported():
    text = "# Title\n\n## 5. Gate\n\n1. First item.\n2. Second item.\n\nPlain paragraph.\n"
    pins = ["# Title", "## 5. Gate", "1. First item.", "2. Second item.", "Plain paragraph."]
    assert unpinned(text, pins) == ([], [])
    for changed in (text.replace("## 5. Gate", "### 5. Gate"),              # heading level
                    text.replace("## 5. Gate", "5. Gate"),                  # heading turned into a list item
                    text.replace("## 5. Gate", "Gate"),                    # heading turned into plain text
                    text.replace("2. Second item.", "Second item."),       # list item turned into a paragraph
                    text.replace("2. Second item.", "3. Second item.")):   # renumbered
        assert unpinned(changed, pins) != ([], []), changed


def test_table_structure_is_pinned():
    table = "| A | B |\n|---|---|\n| x | y |\n| z | w |\n"
    pins = sentences(table, pin=True)
    assert unpinned(table, pins) == ([], [])
    for changed in (table.replace("| x | y |", "| x |  | y |"),               # an empty cell inserted
                    table.replace("| x | y |\n| z | w |", "| x | y | z | w |"),  # two rows merged
                    table.replace("|---|---|\n", "|---|---|\n|---|---|\n"),  # an extra separator row
                    table.replace("| z | w |", "| z |  | w |")):
        assert unpinned(changed, pins) != ([], []), changed


def test_a_lone_fence_line_is_seen():
    assert unpinned("# Title\n\n```\n\nPlain paragraph.\n", ["# Title", "Plain paragraph."]) != ([], [])


def test_a_dash_cell_is_pinned_and_a_number_in_its_place_is_reported():
    pins = ["Participants", "—", "[row]"]
    assert unpinned("| Participants | — |\n", pins) == ([], [])
    assert unpinned("| Participants | 40 |\n", pins) == (["40"], ["—"])
    assert unpinned("| Participants | 12000 |\n", pins) == (["12000"], ["—"])


def test_the_pin_files_hold_comments_and_sentences_and_nothing_else():
    for name in ("PILOT_PACKAGE.txt", "ARABIC_REVIEW_PACKAGE.txt"):
        raw = (PINS / name).read_text(encoding="utf-8").splitlines()
        assert raw[0].startswith("// ") and "owner has not read them" in raw[1]
        assert len(pinned(name)) == len([line for line in raw if line.strip() and not line.startswith("// ")]) > 100


def test_unreviewed_and_stale_work_in_both_directions():
    text = "The pilot saves 30 minutes. No one has agreed."
    assert unreviewed(text, {"No one has agreed."}) == ["The pilot saves 30 minutes."]
    assert unreviewed(text, {"No one has agreed.", "The pilot saves 30 minutes."}) == []
    assert stale(text, {"No one has agreed.", "A sentence that was removed."}) == ["A sentence that was removed."]
