"""V7-170 to V7-174: the 22 playbooks that the v7 prompt names, and where each one lives (docs/enterprise/PLAYBOOK_INVENTORY.md).

The names come from the requirements register, not from the inventory, so a playbook cannot be dropped from the file without this
failing. The file is a claim about what exists in the repository: every file it names must exist, a Missing playbook names no
procedure, and a procedure that it calls Written must be more than a stub. The control cases corrupt a copy of the real text and
expect the checker to say what is wrong, so the checker is shown to be able to fail.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "enterprise"
VERDICTS = ("Written", "Partly", "Missing")
ROW = re.compile(r"^\| (\d+) \|")


def named_in_the_register() -> list[str]:
    with (DOCS / "PROMPT_REQUIREMENTS_TRACEABILITY.csv").open(newline="", encoding="utf-8") as handle:
        summaries = {row["requirement_id"]: row["requirement_summary"] for row in csv.DictReader(handle)}
    names: list[str] = []
    for key in ("V7-170", "V7-171", "V7-172", "V7-173", "V7-174"):
        assert summaries[key].startswith("Playbooks: "), summaries[key]
        names += summaries[key].removeprefix("Playbooks: ").split("; ")
    return names


def real() -> str:
    return (DOCS / "PLAYBOOK_INVENTORY.md").read_text(encoding="utf-8")


def steps(path: Path) -> int:
    """How many numbered or bulleted items a file has, numbered headings included. A paragraph of prose has none."""
    return len(re.findall(r"^(?:#+[ \t]+)?[ \t]*(?:\d+\.|[-*])[ \t]", path.read_text(encoding="utf-8"), re.MULTILINE))


def problems(text: str, root: Path = ROOT, min_steps: int = 5) -> list[str]:
    """What is wrong with an inventory, in words. An empty list means it holds up."""
    found: list[str] = []
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in text.splitlines() if ROW.match(line)]
    names = named_in_the_register()
    if len(rows) != len(names):
        found.append(f"{len(rows)} rows for {len(names)} playbooks")
    for index, (row, name) in enumerate(zip(rows, names), start=1):
        number, playbook, verdict, written, related, _missing = row  # a lost column raises here
        if number != str(index) or not playbook.lower().startswith(name.lower()) or not playbook.endswith(f"(17.{index})"):
            found.append(f"row {index}: {playbook!r} is not playbook {name!r} (17.{index})")
        if verdict not in VERDICTS:
            found.append(f"row {index}: verdict {verdict!r}")
        procedures = re.findall(r"`([^`]+)`", written)
        if (verdict == "Missing") != (written == "-"):
            found.append(f"row {index}: verdict {verdict} with procedure cell {written!r}")
        for path in procedures + re.findall(r"`([^`]+)`", related):
            if "/" in path and not (root / path).is_file():
                found.append(f"row {index}: {path} does not exist")
        for path in procedures:
            if "/" in path and (root / path).is_file() and steps(root / path) < min_steps:
                found.append(f"row {index}: {path} has {steps(root / path)} steps, fewer than {min_steps}: not a procedure")
    counted = {verdict: sum(1 for row in rows if row[2] == verdict) for verdict in VERDICTS}
    said = re.search(r"\*\*Written (\d+), Partly (\d+), Missing (\d+) of (\d+)\.\*\*", text)
    if not said or tuple(map(int, said.groups())) != (*counted.values(), len(rows)):
        found.append(f"the counts in the text {said and said.groups()} are not those of the table {counted}")
    return found


def test_the_inventory_names_every_playbook_of_the_prompt_and_every_file_it_cites_exists():
    assert problems(real()) == []


def test_the_register_names_the_playbooks_in_the_order_of_section_17():
    names = named_in_the_register()
    # 17.1-17.4, 17.5-17.6, 17.7-17.9, 17.10-17.13 and 17.14-17.22 are 4 + 2 + 3 + 4 + 9 playbooks, one section number each.
    assert len(names) == 22 and names[1] == "tenant data access and RLS" and names[17] == "performance" and names[21] == "demonstrations"


def test_a_dropped_playbook_is_seen():
    text = "".join(line for line in real().splitlines(keepends=True) if not line.startswith("| 7 |"))
    assert any("21 rows for 22 playbooks" in found for found in problems(text))


def test_a_renamed_playbook_is_seen():
    text = real().replace("| Natural-language search (17.6) |", "| Search (17.6) |")
    assert any("is not playbook 'natural-language search'" in found for found in problems(text))


def test_a_wrong_section_number_is_seen():
    text = real().replace("(17.18)", "(17.19)", 1)
    assert any("row 18" in found and "is not playbook" in found for found in problems(text))


def test_a_verdict_outside_the_three_is_seen():
    text = real().replace("| Written |", "| Verified |", 1)
    assert any("verdict 'Verified'" in found for found in problems(text))


def test_a_missing_playbook_that_names_a_procedure_is_seen():
    cell = "| Written | `docs/enterprise/playbooks/search-synonyms.md` |"
    assert cell in real()
    text = real().replace(cell, "| Missing | `docs/enterprise/playbooks/search-synonyms.md` |")
    assert any("verdict Missing with procedure cell" in found for found in problems(text))


def test_a_playbook_that_is_not_missing_and_names_no_procedure_is_seen():
    cell = "| Written | `docs/enterprise/playbooks/search-synonyms.md` |"
    assert cell in real()
    assert any("row 6" in found and "procedure cell '-'" in found for found in problems(real().replace(cell, "| Partly | - |")))


def test_a_file_that_does_not_exist_is_seen():
    text = real().replace("`tests/test_shoir_tool_search.py`", "`tests/test_shoir_tool_serach.py`")
    assert any("tests/test_shoir_tool_serach.py does not exist" in found for found in problems(text))


def test_a_file_without_steps_is_not_a_procedure(tmp_path):
    prose = tmp_path / "docs" / "enterprise" / "PROSE.md"
    prose.parent.mkdir(parents=True)
    prose.write_text("A long paragraph about the area. " * 80 + "\n", encoding="utf-8")
    assert steps(prose) == 0
    prose.write_text("# Steps\n1. Open it.\n2. Read it.\n   - Note it.\n## 3. Close it\n* Done\n", encoding="utf-8")
    assert steps(prose) == 5  # two numbered lines, a bullet under them, a numbered heading and a star bullet
    # And the checker applies the rule to the real procedures: demand more steps than any of them has.
    found = problems(real(), min_steps=10**6)
    assert any("shoir-tenant-isolation-check/SKILL.md" in item and "not a procedure" in item for item in found)
    assert any("HOSTED_LOAD_TEST_PROCEDURE.md" in item and "not a procedure" in item for item in found)


def test_counts_that_do_not_match_the_table_are_seen():
    assert "**Written 11, Partly 11, Missing 0 of 22.**" in real()
    text = real().replace("**Written 11, Partly 11, Missing 0 of 22.**", "**Written 12, Partly 10, Missing 0 of 22.**")
    assert any("counts in the text" in found for found in problems(text))


PLAYBOOKS = sorted((DOCS / "playbooks").glob("*.md"))


def missing_from_the_code(text: str) -> list[str]:
    """Bold screen words and file paths of a playbook that the repository does not hold."""
    source = "".join(path.read_text(encoding="utf-8") for path in sorted(ROOT.glob("*.py")))
    absent = [label for label in re.findall(r"\*\*([^*]+)\*\*", text) if label not in source]
    cited = re.findall(r"`((?:docs|tests|scripts|\.claude)/[^` ]+)`", text) + re.findall(r"(?<![\w/])(tests/test_\w+\.py)", text)
    return absent + [path for path in cited if not (ROOT / path).exists()]


def test_the_playbooks_name_screen_words_and_files_that_exist():
    assert len(PLAYBOOKS) == 8
    assert {path.name: missing_from_the_code(path.read_text(encoding="utf-8")) for path in PLAYBOOKS} == {
        path.name: [] for path in PLAYBOOKS}


def test_a_screen_word_or_a_file_that_does_not_exist_is_seen():
    text = "Press **Approve and post a letter** and run `tests/test_no_such_thing.py`."
    assert missing_from_the_code(text) == ["Approve and post a letter", "tests/test_no_such_thing.py", "tests/test_no_such_thing.py"]
