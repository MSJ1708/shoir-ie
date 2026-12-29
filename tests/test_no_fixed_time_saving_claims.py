"""V7-030, principle 16: no screen states a fixed time saving, and none claims to replace a named simulation package.

Nobody has measured how long a study takes with and without the platform, so a sentence such as "from 1-2 days to 5 minutes",
"saves 80% of your time" or "10x faster" would be an invented result (CLAUDE.md). A time saving may appear only as something the
person computes from times they typed in (Venture Studio does this and says where the figures come from).

Every text a person reads starts as a string constant in the code. The test reads the string constants of every Python file that
renders a screen (the syntax tree, not a text search of the files) and checks them against the patterns below. The patterns are
proved on known claims and on ordinary wording first, so that the test can fail.

Limit: the number in an f-string that is filled in at run time is not a constant, so a claim built from a typed-in constant and a
computed number is not seen here. On 2026-12-29 all 96 app modules were also opened in the real app, through global search, and
their text was read for the same patterns; the scan found none (docs/enterprise/EVIDENCE_INDEX.md).
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NUMBER = r"\d+(?:\.\d+)?"
SPAN = rf"{NUMBER}(?:\s*(?:-|–|to)\s*{NUMBER})?"
TOOLS = r"(?:SIMUL8|Simul8|Arena|AnyLogic|Simio|FlexSim|Plant Simulation|Witness)"

CLAIMS = {
    "a span of days or hours cut to minutes": re.compile(
        rf"\b(?:from\s+)?{SPAN}\s*(?:days?|hours?|weeks?)\s*(?:to|→|->|down to)\s*(?:(?:under|less than|about|around|just)\s+)?(?:{NUMBER}|a few)\s*(?:minutes?|seconds?)\b", re.I),
    "saves a number of percent, hours or days": re.compile(
        rf"\b(?:saves?|saving|savings of)\s+(?:up to\s+|about\s+|over\s+)?{NUMBER}\s*(?:%|percent\b|hours?\b|days?\b|weeks?\b|minutes?\b)", re.I),
    "a number of times or percent faster": re.compile(rf"\b{NUMBER}\s*(?:x|×|times|%|percent)\s+(?:faster|quicker|less time)\b", re.I),
    "cuts time, effort or cost by a number": re.compile(
        rf"\b(?:cuts?|reduces?|reducing|shortens?)\s+(?:your\s+|the\s+)?(?:\w+\s+){{0,3}}?(?:time|effort|work|workload|cost|costs|cycle)\s+by\s+(?:up to\s+)?{NUMBER}", re.I),
    "claims to replace a named simulation package": re.compile(
        rf"\b(?:replaces?|replacement for|alternative to|equivalent (?:of|to)|clone of|drop-in for)\s+{TOOLS}\b", re.I),
}

# Wording that makes the claim. Each line has to be caught by at least one pattern.
CAUGHT = [
    "Cut a study from 1-2 days to 5 minutes",
    "From 3 days to under 10 minutes",
    "Saves 80% of your time",
    "Save up to 5 hours a week",
    "Savings of 12 percent in planning time",
    "10x faster than a spreadsheet",
    "Runs 3.5 times faster",
    "40% quicker set-up",
    "Reduces study time by 70%",
    "Cuts your engineering effort by up to 60",
    "A full replacement for SIMUL8",
    "The equivalent of AnyLogic in your browser",
]
# Wording that is fine and has to pass.
ORDINARY = [
    "Hours Saved = Baseline Study Time − Shoir-IE Study Time",
    "Hours saved / study",
    "Annual Capacity Released = Hours Saved × Studies Per Year",
    "Save the study in Study Control first.",
    "Saved studies",
    "A change of 80 in demand means 80% more, and -100 in supply means nothing arrives.",
    "Exposure is not a savings claim.",
    "No universal savings claims",
    "Reference task times are planning assumptions until replaced with customer baseline data.",
    "The estimate continues a straight line. Bearings often get worse faster than that near failure.",
    "A companion to a simulation package, not a native SIMUL8 engine.",
    "Smoothing leaves 17.6% of the variance of uncorrelated demand",
    "Waiting time at 80% load is 4 service times",
    "Turns days to minutes",
]


def _found(text: str) -> list[str]:
    flat = " ".join(text.split())
    return [name for name, pattern in CLAIMS.items() if pattern.search(flat)]


@pytest.mark.parametrize("text", CAUGHT)
def test_the_patterns_catch_known_claims(text):
    assert _found(text), f"not caught: {text!r}"


@pytest.mark.parametrize("text", ORDINARY)
def test_the_patterns_leave_ordinary_wording_alone(text):
    assert _found(text) == [], f"wrongly caught: {text!r}"


def _screen_files() -> list[Path]:
    return sorted([*ROOT.glob("*.py"), *(ROOT / "pages").glob("*.py")])


def test_the_code_that_renders_screens_was_found():
    """A walk that finds nothing would pass for the wrong reason."""
    names = {path.name for path in _screen_files()}
    assert {"app.py", "shoir_application_shell.py", "industrial_experience.py", "shoir_value_evidence.py"} <= names
    assert any(path.parent.name == "pages" for path in _screen_files())
    assert len(names) >= 80


def test_no_screen_text_states_a_fixed_time_saving_or_a_replacement():
    problems = []
    for path in _screen_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for name in _found(node.value):
                    problems.append(f"{path.relative_to(ROOT)}:{node.lineno}: {name}: {' '.join(node.value.split())[:140]!r}")
    assert problems == [], "\n".join(problems)


def test_a_claim_added_to_a_screen_would_be_found(tmp_path):
    """The walk itself, on a file written for the purpose: the claim in a call to st.markdown is reported with its line."""
    page = tmp_path / "page.py"
    page.write_text('import streamlit as st\n\nst.markdown("Now a study takes 5 minutes, saves 80% of your time")\n', encoding="utf-8")
    hits = [
        (node.lineno, name)
        for node in ast.walk(ast.parse(page.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        for name in _found(node.value)
    ]
    assert hits == [(3, "saves a number of percent, hours or days")]


def test_no_python_file_outside_the_tests_names_the_competition():
    """CLAUDE.md: IEOM competition work stays private. The code of a public repository does not name it."""
    named = [
        str(path.relative_to(ROOT))
        for folder in (ROOT, ROOT / "pages", ROOT / "scripts")
        for path in folder.glob("*.py")
        if re.search(r"ieom", path.read_text(encoding="utf-8", errors="replace"), re.I)
    ]
    assert named == []
