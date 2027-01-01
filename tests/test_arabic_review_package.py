"""The Arabic review package (V11A-11.4) must stay a package: real files, real counts, true statements, no result.

The facts it states about today's behaviour are run here, with expected values written out and not computed.
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import pandas as pd
import pytest
from application_text import application_text
from package_claims import pinned, stale, unpinned, unreviewed

from scripts import build_arabic_review_terms as terms
from shoir_excel_studio import process_uploaded_workbook
from shoir_safe_export import safe_csv

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = (ROOT / "docs" / "enterprise" / "ARABIC_REVIEW_PACKAGE.md").read_text(encoding="utf-8")


# Every sentence of the package that matches a kind of claim: a number, a benefit word, an approval or result word, a title and a
# name (see ``package_claims``). Each was read on 2026-12-27 by the session that wrote the change; the owner has not read them. A
# new sentence of such a kind fails the test below until someone adds it here. The scan by kind does not find every wording, so
# every sentence is also pinned (``test_every_sentence_of_the_package_is_pinned``).
READ_AND_ALLOWED = [
    # Counts and facts about the repository, each held by a test of its own (named in the comment).
    "The 196 names in ARABIC_REVIEW_TERMS.csv and the screens of section 4",  # test_the_term_sheet_is_the_module_registry...
    "Term sheet: docs/enterprise/ARABIC_REVIEW_TERMS.csv: 196 names (100 workbench tools and 96 app modules), with the columns "
    "arabic_term, reviewer_comment and reviewer_decision empty.",  # the same test
    "The 160-feature list now says Not available for \"Arabic / RTL support\" and \"Arabic / RTL readiness\" (features 81 and 120), "
    "and neither counts as Implemented.",  # tests/test_shoir_160.py
    "Two other lists now say \"Not available\": the hub's control table (control \"Arabic / RTL\") and item 20 of the 60-item catalog.",
    "The catalog figure shown to customers went from 58 of 60 to 57 of 60.",  # tests/test_industrial_experience.py asserts 57
    "Arabic-Indic digits and the Arabic decimal separator (\u0661\u0662\u066b\u0665) are not read as numbers.",  # the digit-style test
    # What the table does and does not do.
    "No code reads or writes it, so no preference can be saved.",
    "Both described a preference that cannot be saved.",
    "industrial_experience.py, read; every module of the application was searched for a statement that touches the table, and none "
    "was found; tests/test_shoir_160.py fails if one appears or if a right-to-left layout appears",
    "How it was found",
    # What the two lists said before 2026-12-27, quoted so that the correction is plain.
    "Both said Operational until 2026-12-27.",
    "Feature 81 was named \"Arabic / RTL first-class support\" up to commit 1cb32039, and \"Arabic / RTL support (a saved preference; "
    "no right-to-left layout yet)\" in commit e378c8c9, which was also untrue.",  # git history: git show <commit>:shoir_160.py
    "Until 2026-12-27 the hub's Status column said \"Preference support present\" (Evidence: \"Locale/direction persistence exists; "
    "complete RTL walkthrough not verified\") and the catalog said \"Implemented\" (description: \"Persisted locale/direction "
    "preference.\").",  # git history: git show 1cb32039:industrial_excellence_hub.py, :industrial_experience.py
    # Conditions of the gate in section 5. They say what must be true before a claim, not that it is true.
    "A reviewer is named, with the date of the review and the scope, and has approved the terms in writing.",
    "A lawyer qualified for the country has reviewed the Arabic legal notices.",
    "Arabic strings alone prove nothing.",
    # What only the owner decides.
    "Approval of the final terms",
    "Whether a layout is built",
    "Which documents are translated first",
    # Conditions of the gate in section 5, stated as what must happen before a claim.
    "A right-to-left layout exists and was walked through in a real browser on every screen of section 4.",
    "A PDF report with Arabic text was rendered and looked at, with a font that holds the letters.",
    "tests/test_shoir_160.py was changed together with the change that built the layout, and the capability list was graded again.",
    # How today's facts were found, and the one that was not checked.
    "What exists today (measured or read on 2026-12-27)",
    "PDF reports are made with ReportLab's built-in fonts, which do not hold Arabic letters.",  # test_no_code_registers_a_font...
    "industrial_platform.py, read; not checked by rendering a PDF",
]


GATE_ONE = "1. A reviewer is named, with the date of the review and the scope, and has approved the terms in writing.\n"
GATE_FIVE = "5. A lawyer qualified for the country has reviewed the Arabic legal notices.\n"
FENCED_ARABIC = "```The interface is available in Arabic.```"


def _move_two_gate_conditions_under_the_status_paragraph(text: str) -> str:
    assert GATE_ONE in text and GATE_FIVE in text
    facts = "A reviewer is named, with the date of the review and the scope, and has approved the terms in writing. " \
            "A lawyer qualified for the country has reviewed the Arabic legal notices."
    return text.replace(GATE_ONE, "").replace(GATE_FIVE, "").replace("Nothing in it is a result.", f"Nothing in it is a result.\n\n{facts}\n", 1)


@pytest.mark.parametrize(("name", "plant"), [
    # Independent review of a2eef4a0 (finding D): each of these passed the pin check of that commit.
    ("a fence opened and closed on its own line", lambda s: s.replace("## 5. Gate before any Arabic claim", f"{FENCED_ARABIC}\n\n## 5. Gate before any Arabic claim")),
    ("a fence opened and closed inside a paragraph", lambda s: s.replace("Nothing in it is a result.", f"Nothing in it is a result. {FENCED_ARABIC}")),
    ("two gate conditions moved under the status paragraph", _move_two_gate_conditions_under_the_status_paragraph),
    ("a line of only a year", lambda s: s.replace("## 5. Gate before any Arabic claim", "2026\n\n## 5. Gate before any Arabic claim")),
    ("a line of only a number", lambda s: s.replace("## 5. Gate before any Arabic claim", "12000\n\n## 5. Gate before any Arabic claim")),
    ("a list item of only a number", lambda s: s.replace("## 5. Gate before any Arabic claim", "- 95\n\n## 5. Gate before any Arabic claim")),
    # Independent review of eb1c700e: markers and structure.
    ("a number written as a list marker", lambda s: s.replace("5. A lawyer qualified for the country", "50. A lawyer qualified for the country")),
    ("a list item turned into a paragraph", lambda s: s.replace("4. A PDF report with Arabic text", "A PDF report with Arabic text")),
    ("a heading level changed", lambda s: s.replace("## 5. Gate before any Arabic claim", "### 5. Gate before any Arabic claim")),
])
def test_a_change_that_got_through_an_earlier_pin_check_is_now_reported(name, plant):
    planted = plant(PACKAGE)
    assert planted != PACKAGE, name
    added, removed = unpinned(planted, pinned("ARABIC_REVIEW_PACKAGE.txt"))
    assert added or removed, name
    if "opened and closed" in name:
        assert "[code] The interface is available in Arabic." in added


def test_every_sentence_of_the_package_is_pinned():
    """A unit that is new, changed, moved or repeated fails until someone changes tests/package_sentences/ARABIC_REVIEW_PACKAGE.txt.

    This is what finds a claim whose wording no scan by kind expects, such as a company that is running the pilot. It shows that
    a change was seen in a diff, not that a sentence is true.
    """
    added, removed = unpinned(PACKAGE, pinned("ARABIC_REVIEW_PACKAGE.txt"))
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
    planted = PACKAGE + f"\n\n{invented}\n"
    assert unreviewed(planted, READ_AND_ALLOWED) == [], "control: the scan by kind does not see it"
    assert unpinned(planted, pinned("ARABIC_REVIEW_PACKAGE.txt")) == ([invented], [])


def section(number: int) -> str:
    match = re.search(rf"^## {number}\. .*?(?=^## \d+\. |\Z)", PACKAGE, re.S | re.M)
    assert match, f"section {number} is missing"
    return match.group(0)


def sheet_of(csv_text: str) -> pd.DataFrame:
    result = process_uploaded_workbook(csv_text.encode("utf-8"), "r.csv", make_files=False)
    return next(iter(result["cleaned_sheets"].values()))


# --- the package itself ---------------------------------------------------------------------------------

def test_it_says_that_nothing_is_sent_and_nothing_is_claimed():
    head = PACKAGE.split("## 1.")[0]
    assert "Status: not sent" in head and "No reviewer is chosen" in head and "not claimed" in head


def test_every_file_it_names_exists():
    named = set(re.findall(r"`([A-Za-z0-9_./-]+\.(?:py|md|csv))`", PACKAGE))
    assert {"ARABIC_REVIEW_TERMS.csv", "scripts/build_arabic_review_terms.py", "tests/test_shoir_160.py"} <= named
    folders = (ROOT, ROOT / "docs", ROOT / "docs" / "enterprise")
    assert [name for name in sorted(named) if not any((folder / name).exists() for folder in folders)] == []


def test_the_term_sheet_is_the_module_registry_and_holds_no_reviewer_text():
    registry = terms.read(terms.REGISTRY)
    sheet = terms.read(terms.SHEET)
    assert terms.problems(registry, sheet) == []
    kinds = {kind: sum(1 for row in registry if row["kind"] == kind) for kind in ("Workbench tool", "App module")}
    assert (len(sheet), kinds) == (196, {"Workbench tool": 100, "App module": 96})
    assert "196 names (100 workbench tools and 96 app modules)" in section(4)
    # Until a review is returned no row has an Arabic term, a comment or a decision.
    assert [row["id"] for row in sheet if any(row[column] for column in terms.FROM_REVIEWER)] == []


def test_the_screens_it_asks_the_reviewer_to_open_are_modules_of_the_app():
    names = {row["name"] for row in terms.read(terms.REGISTRY)}
    quoted = re.findall(r'"([^"]+)"', section(4).split("2. **Screens")[1].split("3. **Legal")[0])
    assert quoted == ["Excel Data Cleaning & Import", "Time Study and Standard Time", "OEE and Loss Analysis",
                      "Industrial Workbook", "Executive Report Center"]
    assert [name for name in quoted if name not in names] == []


def test_every_sentence_that_could_carry_a_figure_a_benefit_a_result_an_approval_or_a_name_has_been_read():
    assert unreviewed(PACKAGE, READ_AND_ALLOWED) == []
    assert stale(PACKAGE, READ_AND_ALLOWED) == []  # an entry whose sentence was removed or changed is not left behind


@pytest.mark.parametrize("invented", [
    "Reviewed by Dr. Hassan Al-Qahtani on 3 March.",
    "The reviewer Fatima Al-Harbi signed the terms.",
    "The native-speaker review passed.",
    "Arabic is supported.",
    "A right-to-left layout was added and every screen was checked.",
    "Reviewers rated the terms eight out of ten.",
    "Translation cost forty per cent less than planned.",
    "The review took three weeks and the owner accepted it.",
    "Dr Example reviewed it and approved Arabic.",
])
def test_an_invented_review_or_result_added_to_the_package_is_found(invented):
    planted = PACKAGE.replace("## 6. Result sheet", f"{invented}\n\n## 6. Result sheet")
    assert planted != PACKAGE
    assert unreviewed(planted, READ_AND_ALLOWED) == [invented]


def test_a_count_changed_inside_an_allowed_sentence_is_found():
    changed = PACKAGE.replace("The 196 names in `ARABIC_REVIEW_TERMS.csv`", "The 250 names in `ARABIC_REVIEW_TERMS.csv`")
    assert changed != PACKAGE
    assert unreviewed(changed, READ_AND_ALLOWED) == ["The 250 names in ARABIC_REVIEW_TERMS.csv and the screens of section 4"]
    assert stale(changed, READ_AND_ALLOWED) == ["The 196 names in ARABIC_REVIEW_TERMS.csv and the screens of section 4"]


def test_the_result_sheet_holds_no_result():
    rows = [line for line in section(6).splitlines() if line.startswith("| ") and not line.startswith(("| Date", "|---"))]
    assert len(rows) == 2
    assert all(set(cell.strip() for cell in row.strip("|").split("|")) == {"—"} for row in rows)


def test_a_term_sheet_that_disagrees_with_the_registry_is_found():
    registry = terms.read(terms.REGISTRY)
    sheet = terms.read(terms.SHEET)
    sheet[0] = {**sheet[0], "english_name": "3D Factory Designer (renamed)"}
    assert terms.problems(registry, sheet) == ["M001: english_name is '3D Factory Designer (renamed)', the registry says '3D Factory Designer'"]
    assert terms.problems(registry, sheet[1:]) != []


def test_the_reviewers_own_text_survives_a_rewrite_of_the_sheet():
    registry = terms.read(terms.REGISTRY)
    sheet = terms.read(terms.SHEET)
    sheet[1] = {**sheet[1], "arabic_term": "موزّع مركبات الإرشاد الآلي", "reviewer_decision": "approved"}
    again = terms.expected(registry, sheet)
    assert (again[1]["arabic_term"], again[1]["reviewer_decision"]) == ("موزّع مركبات الإرشاد الآلي", "approved")
    assert again[0]["arabic_term"] == ""


# --- the facts it states about today's behaviour ----------------------------------------------------------

def test_arabic_headings_and_text_are_imported_unchanged_and_western_digits_are_numbers():
    table = sheet_of("الآلة,الدقائق,الحالة\nمكبس 1,12.5,يعمل\nمكبس 2,3.0,متوقف\n")
    assert list(table.columns) == ["الآلة", "الدقائق", "الحالة"]
    assert table.values.tolist() == [["مكبس 1", 12.5, "يعمل"], ["مكبس 2", 3.0, "متوقف"]]
    assert str(table["الدقائق"].dtype) == "Float64"


@pytest.mark.parametrize("digits", [["١٢٫٥", "٣٫٠", "٤٥"], ["۱۲", "۳", "۴۵"]], ids=["arabic-indic", "extended arabic-indic"])
def test_other_digit_styles_stay_text_and_are_never_read_as_another_number(digits):
    table = sheet_of("machine,minutes\n" + "".join(f"Press {i},{value}\n" for i, value in enumerate(digits, 1)))
    assert table["minutes"].tolist() == digits  # the original text, character for character
    assert str(table["minutes"].dtype) == "string"


def test_arabic_text_written_to_a_csv_is_read_back_unchanged():
    frame = pd.DataFrame({"الآلة": ["مكبس 1", "فرن"], "ملاحظة": ["يعمل، بدون عطل", 'قال: "توقف"']})
    back = pd.read_csv(io.StringIO(safe_csv(frame, index=False)))
    pd.testing.assert_frame_equal(back, frame)
    assert list(csv.reader(io.StringIO(safe_csv(frame, index=False))))[1] == ["مكبس 1", "يعمل، بدون عطل"]


def test_no_code_registers_a_font_so_the_package_must_keep_saying_pdf_is_not_checked():
    code = application_text()
    assert "registerFont" not in code and "TTFont" not in code
    assert "not checked by rendering a PDF" in section(3)
