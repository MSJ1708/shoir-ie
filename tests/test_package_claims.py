"""The scan that stands behind the pilot package and the Arabic review package (independent review, finding 7).

Both packages promise that nothing in them has been measured, approved or reviewed. Their tests used to look for a few
patterns (a price, a percentage, "saves ... minutes"), so a sentence worded another way passed. The scan in
``package_claims`` finds every sentence that could carry a figure, a benefit, a result, an approval or a named person, and the
package tests require each one to have been read. These tests show that the scan finds sentences that someone could invent,
including ones that the old patterns missed, and that it leaves plain sentences alone.

The sentences below are invented for this test. None of them is in either package.
"""
from __future__ import annotations

import re

import pytest
from package_claims import claim_sentences, numbers, sentences, stale, unreviewed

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


def test_unreviewed_and_stale_work_in_both_directions():
    text = "The pilot saves 30 minutes. No one has agreed."
    assert unreviewed(text, {"No one has agreed."}) == ["The pilot saves 30 minutes."]
    assert unreviewed(text, {"No one has agreed.", "The pilot saves 30 minutes."}) == []
    assert stale(text, {"No one has agreed.", "A sentence that was removed."}) == ["A sentence that was removed."]
