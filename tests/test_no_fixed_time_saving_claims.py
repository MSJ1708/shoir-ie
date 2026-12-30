"""V7-030, principle 16: no screen states a fixed time saving, and none claims to replace a named simulation package.

Nobody has measured how long a study takes with and without the platform, so a sentence such as "from 1-2 days to 5 minutes",
"saves 80% of your time" or "10x faster" would be an invented result (CLAUDE.md). A time saving may appear only as something the
person computes from times they typed in (Venture Studio does this and says where the figures come from).

Every text a person reads starts as a string constant in the code. The test reads the string constants of every Python file that
renders a screen (the syntax tree, not a text search of the files) and checks them against the patterns below. The patterns are
proved on known claims and on ordinary wording first, so that the test can fail.

Limit: the number in an f-string that is filled in at run time is not a constant, so a claim built from a fixed number and a
computed one is not seen by the text scan. A second scan, further down, reads the numbers instead: no screen file may bind a fixed
number to a name that says it is a manual, analyst, platform or Shoir-IE time, or a time saved (the investor demo held
``time_manual_hours = 7.0`` and printed the saving between that and ``8.0`` minutes). It sees a number held under such a name, not
one held under another name or computed from several. A third check opens every app module through the global search, in
Streamlit's AppTest, and reads the text of each for the same patterns (scripts/scan_modules_through_search.py; its runs, and what
it cannot show, are in docs/enterprise/TEST_EVIDENCE_INDEX.md). It is not a browser.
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


def test_no_python_file_outside_the_tests_names_simul8():
    """V7-030: the discrete-event tool is a companion to a simulation package, not a SIMUL8 engine, and the code never names the product."""
    named = [
        str(path.relative_to(ROOT))
        for folder in (ROOT, ROOT / "pages", ROOT / "scripts")
        for path in folder.glob("*.py")
        if re.search(r"simul8", path.read_text(encoding="utf-8", errors="replace"), re.I)
    ]
    assert named == []


# --------------------------------------------------------------------------------- a fixed time that the code holds in a variable

UNITS = {"hour", "hours", "minute", "minutes", "min", "mins", "day", "days"}

# A fixed time that a screen is allowed to hold, because a test shows the screen calling it a demonstration value next to the
# numbers. (file name, the name it is held under): the test that proves it. An entry without its code is refused below, so the
# list cannot be left behind to excuse a later claim of the same name.
LABELLED_SAMPLES = {
    ("shoir_venture_studio.py", "Shoir-IE hours / study"): "tests/test_venture_studio.py",  # the demo's ROI / Report tab, on a second run too
}


def _says_a_time(name: str) -> bool:
    """Whether a name says that it is a manual, analyst, platform or Shoir-IE time, or a time saved. Worked word by word."""
    words = set(re.split(r"[^a-z]+", name.lower()))
    return bool((words & {"manual", "analyst", "shoir", "platform"} and words & UNITS)
                or (words & {"saved", "saving", "savings"} and words & (UNITS | {"time"})))


def _number(node: ast.AST):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _number(node.operand)
        return -inner if inner is not None else None
    return None


def _fixed_times(source: str) -> list[tuple[int, str, float]]:
    """(line, name, number) for every fixed non-zero number held under a name that says it is such a time or a saving.

    A name is a variable (``x = 7.0``, ``x: float = 7.0``) or the key of a dictionary (``{"manual_hours": 7.0}``). Zero is a
    placeholder and is left alone, and so is a number that is typed in, computed or taken from a column.
    """
    found = []
    for node in ast.walk(ast.parse(source)):
        pairs: list[tuple[str, ast.AST]] = []
        if isinstance(node, ast.Assign):
            pairs = [(t.id, node.value) for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            pairs = [(node.target.id, node.value)]
        elif isinstance(node, ast.Dict):
            pairs = [(k.value, v) for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        for name, value in pairs:
            number = _number(value)
            if number and _says_a_time(name):
                found.append((node.lineno, name, number))
    return found


FIXED_TIMES = [
    "time_manual_hours = 7.0",
    "time_shoir_minutes = 8",
    "analyst_hours: float = 6",
    "times = {'manual_hours': 7.0}",
    "time_saved_hours = 6.9",
    "hours_saved = 12",
    "platform_minutes = 5",
    "row = {'Shoir-IE hours / study': 3.0}",
]
ORDINARY_CODE = [
    "time_manual_hours = typed_in",
    "hours_saved = baseline - shoir",
    "manual_hours = 0.0",
    "baseline_lead_time_hours = 24",
    "shift_minutes = 480",
    "saved_view = 1",
    "platform_name = 'x'",
    "times = {'manual_hours': hours_from_the_form}",
    "planning = {'Planning hours': 8}",
]


@pytest.mark.parametrize("code", FIXED_TIMES)
def test_the_rule_finds_a_fixed_time_in_code(code):
    assert _fixed_times(code), f"not found: {code!r}"


@pytest.mark.parametrize("code", ORDINARY_CODE)
def test_the_rule_leaves_ordinary_code_alone(code):
    assert _fixed_times(code) == [], f"wrongly found: {code!r}"


def test_the_demo_as_it_was_would_have_been_found():
    """The two lines that the investor demo held until 2026-12-29, with the line that printed the saving between them."""
    old = "time_manual_hours = 7.0\ntime_shoir_minutes = 8.0\nsaved = time_manual_hours - time_shoir_minutes / 60.0\n"
    assert [(line, name) for line, name, _ in _fixed_times(old)] == [(1, "time_manual_hours"), (2, "time_shoir_minutes")]


def test_no_screen_file_fixes_a_time_that_nobody_measured():
    problems = []
    for path in _screen_files():
        for line, name, number in _fixed_times(path.read_text(encoding="utf-8")):
            if (path.name, name) not in LABELLED_SAMPLES:
                problems.append(f"{path.relative_to(ROOT)}:{line}: {name} = {number}")
    assert problems == [], "A time must be typed in by the person, or listed in LABELLED_SAMPLES with the test that shows its label:\n" + "\n".join(problems)


def test_each_labelled_sample_is_still_in_the_code_and_still_has_its_test():
    present = {(path.name, name) for path in _screen_files() for _, name, _ in _fixed_times(path.read_text(encoding="utf-8"))}
    assert set(LABELLED_SAMPLES) <= present, sorted(set(LABELLED_SAMPLES) - present)
    for proof in LABELLED_SAMPLES.values():
        assert (ROOT / proof).is_file(), proof
