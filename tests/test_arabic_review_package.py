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

from scripts import build_arabic_review_terms as terms
from shoir_excel_studio import process_uploaded_workbook
from shoir_safe_export import safe_csv

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = (ROOT / "docs" / "enterprise" / "ARABIC_REVIEW_PACKAGE.md").read_text(encoding="utf-8")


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
