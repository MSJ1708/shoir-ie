"""The governance documents that finished rows of the requirement register rest on (V7-070, V7-130, V7-210, V11A-10.4, V11B-7, V11D-G7).

Those rows said "checked by script", "not applicable" or "see expected_evidence", and no test stood behind them (independent review,
finding 3). The checks here are the ones that a test can make: the skills registry is complete and agrees with the folders and the
provenance file, no row claims an effect that was never measured, the claims table promises nothing without evidence, and the
four documents that section 13 of the v7 prompt asks for exist. The rest of section 13 is not checked: its list is in the v7 prompt,
which is not in this repository (V7-130 is therefore IN_PROGRESS).

They do not decide whether the 50 repositories are the 50 that the v7 prompt names: that list is in a prompt, not in this
repository, and it was compared once by a script that is not kept here.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "enterprise"
SKILLS = ROOT / ".claude" / "skills"
STATUS_COLUMNS = ["inspected", "selected", "installed", "discovered", "used", "effective"]
DECISIONS = {"ADAPT", "INSTALL", "REFERENCE", "REJECT", "DEFER"}


def registry() -> list[dict[str, str]]:
    with (DOCS / "SKILLS_AND_RESOURCES_REGISTRY.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def provenance() -> list[tuple[list[str], str, str]]:
    """Rows of the table in ``.claude/skills/PROVENANCE.md``: the skills, the source repository and the commit."""
    rows = []
    for line in (SKILLS / "PROVENANCE.md").read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if line.startswith("|") and len(cells) == 5 and cells[0] not in ("Skill", "---"):
            rows.append(([name.strip() for name in cells[0].split(",")], cells[1], cells[2]))
    return rows


# --- the skills registry (V7-070, V11B-7, V11D-G7) -----------------------------------------------------------

def test_the_registry_has_fifty_distinct_repositories_each_with_a_commit_a_licence_a_risk_note_and_a_decision():
    rows = registry()
    assert len(rows) == 50
    assert [row["no"] for row in rows] == [str(n) for n in range(1, 51)]
    assert len({row["repository"] for row in rows}) == 50
    for row in rows:
        assert re.fullmatch(r"[0-9a-f]{40}", row["reviewed_commit"]), row["repository"]
        assert row["licence"] and row["scripts_and_risk"] and row["reason"], row["repository"]
        assert row["decision"] in DECISIONS, row["repository"]


def test_what_was_inspected_selected_installed_discovered_used_and_effective_are_kept_apart():
    rows = registry()
    assert all(column in rows[0] for column in STATUS_COLUMNS)
    selected = {row["repository"] for row in rows if row["selected"] == "yes"}
    chosen = {row["repository"] for row in rows if row["decision"] in ("ADAPT", "INSTALL")}
    assert selected == chosen and len(selected) == 8
    assert all(row["installed"] == "no" for row in rows if row["repository"] not in selected)


def test_no_row_claims_an_effect_because_none_was_measured():
    """Whether a skill helped was never compared before and after, so the registry must keep saying so."""
    assert [row["repository"] for row in registry() if not row["effective"].startswith("not measured")] == []


def test_every_skill_folder_a_row_says_is_installed_exists_and_every_copied_folder_is_in_the_provenance_file():
    rows = registry()
    named = {name.strip() for row in rows if row["installed"] != "no" and not row["installed"].startswith("first-party")
             for name in row["installed"].split(";")}
    folders = {path.name for path in SKILLS.iterdir() if path.is_dir()}
    assert sorted(named - folders) == []
    for name in named:
        assert (SKILLS / name / "SKILL.md").is_file(), name
    copied = {name for names, _, _ in provenance() for name in names}
    assert copied == named
    # Folders that are neither copied nor listed in the provenance file start with "shoir-": written for the project.
    assert sorted(f for f in folders - copied if not f.startswith("shoir-")) == []


def test_the_provenance_commit_of_each_copied_skill_is_the_commit_the_registry_reviewed():
    by_repository = {row["repository"]: row["reviewed_commit"] for row in registry()}
    table = provenance()
    assert len(table) == 6
    for names, source, commit in table:
        assert by_repository[source].startswith(commit), (names, source, commit)


# --- the claims table (V11A-10.4) -----------------------------------------------------------------------------

def claims() -> list[tuple[str, str, str]]:
    text = (DOCS / "CUSTOMER_TRUST_AND_LIFECYCLE.md").read_text(encoding="utf-8")
    block = text.split("## Claims and their evidence (Annex 10.4)")[1].split("\n## ")[0]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in block.splitlines() if line.startswith("|")][2:]
    return [(row[0], row[1], row[2]) for row in rows]


def test_the_claims_table_lists_eleven_claims_and_allows_a_claim_only_where_there_is_evidence():
    rows = claims()
    assert len(rows) == 11
    for claim, evidence, status in rows:
        if evidence.startswith("None"):
            assert status == "Do not claim", claim
    allowed = [claim for claim, _, status in rows if status.startswith("Allowed")]
    assert allowed == ["A module is available", "Customers can take their data out"]


def test_every_test_file_the_claims_table_cites_exists():
    cited = {name for _, evidence, _ in claims() for name in re.findall(r"`(tests/[A-Za-z0-9_]+\.py)`", evidence)}
    assert cited == {"tests/test_data_export.py"}
    assert [name for name in cited if not (ROOT / name).is_file()] == []


# --- the documents section 13 of the v7 prompt asks for (V7-130) ----------------------------------------------

def test_the_required_documents_exist_under_the_names_this_repository_uses():
    # Name in the v7 prompt -> the file that holds it here. Only these four are known from the register row; the whole of section 13
    # is not in this repository, so this test does not show that "all artefacts in section 13 exist".
    held = {"SKILL_RESOURCE_REGISTRY.csv": "SKILLS_AND_RESOURCES_REGISTRY.csv",
            "ENGINEERING_METHOD_REGISTER.md": "ENGINEERING_METHODOLOGY_REGISTER.csv",
            "ARCHITECTURE_DECISIONS.md": "ARCHITECTURE_ASSESSMENT.md",
            "SESSION_HANDOFF.md": "SESSION_HANDOFF.md"}
    assert [name for name in held.values() if not (DOCS / name).is_file()] == []
    assert not (DOCS / "ARCHITECTURE_DECISIONS.md").exists()  # there is no separate decision file, and the row says so
