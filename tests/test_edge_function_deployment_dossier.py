"""The deployment dossier for the account service must describe the files that are in the repository.

Each check can fail: change a deployed file, add a handler test the dossier does not name, break a planted fault, widen
the permission the workflow gives the Deno tests, or use a table or function that no migration creates.
"""
from __future__ import annotations

import csv
import hashlib
import re
from pathlib import Path

import pytest

from scripts.plant_edge_function_faults import PERMISSION, PLANTS, SOURCE

ROOT = Path(__file__).resolve().parents[1]
DOSSIER = (ROOT / "docs" / "enterprise" / "EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md").read_text(encoding="utf-8")
FIXES = ["SEC-15", "SEC-20", "SEC-23", "SEC-35", "SEC-36", "SEC-37", "SEC-41", "R2-16"]

# Section 5 of the dossier names these. The expected sets are written out here, not read from the code under test.
TABLES = {
    "shoir_accounts", "shoir_referrals", "shoir_sessions", "shoir_subscription_requests", "shoir_workspace_states",
}
FUNCTIONS = {
    "shoir_check_login_throttle", "shoir_create_registration_request", "shoir_finalize_subscription_request",
}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def deno_test_names(path: Path) -> set[str]:
    """The quoted names of the Deno tests in a file. A name built from a template is not included."""
    return set(re.findall(r'(?:scenario|Deno\.test)\(\s*"([^"]+)"', read(path)))


def section_three_rows() -> list[str]:
    start = DOSSIER.index("## 3. The eight fixes")
    end = DOSSIER.index("## 4. ")
    return [line for line in DOSSIER[start:end].splitlines() if re.match(r"\| (SEC|R2)-\d+", line)]


@pytest.mark.parametrize("name", ["index.ts", "security.ts"])
def test_the_dossier_gives_the_hash_of_each_deployed_file(name: str) -> None:
    # Line endings are normalised so that a checkout on another system gives the same digest.
    digest = hashlib.sha256((SOURCE / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert digest in DOSSIER, (
        f"{name} has changed (sha256 {digest}). Update section 1 of the dossier and check every row that names it."
    )


def test_each_fix_has_one_row_in_section_three() -> None:
    first_cells = [row.split("|")[1].strip().split(" ")[0] for row in section_three_rows()]
    assert sorted(first_cells) == sorted(FIXES)


def test_every_test_the_dossier_quotes_exists_and_every_handler_test_is_quoted() -> None:
    handler = deno_test_names(SOURCE / "handler_test.ts")
    existing = handler | deno_test_names(SOURCE / "security_test.ts")
    quoted = {text for row in section_three_rows() for text in re.findall(r'"([^"]+)"', row)}
    assert not quoted - existing, f"The dossier quotes tests that do not exist: {sorted(quoted - existing)}"
    assert not handler - quoted, f"Handler tests the dossier does not name: {sorted(handler - quoted)}"


def test_the_gap_register_names_the_handler_tests_for_every_fix() -> None:
    with open(ROOT / "docs" / "enterprise" / "ENTERPRISE_GAP_REGISTER.csv", newline="", encoding="utf-8") as handle:
        rows = {row["id"]: row for row in csv.DictReader(handle)}
    missing = [fix for fix in FIXES if "handler_test.ts" not in rows[fix]["test_method"]]
    assert not missing, f"test_method does not name handler_test.ts for {missing}"


def test_the_function_uses_only_tables_and_functions_that_the_migrations_create() -> None:
    source = read(SOURCE / "index.ts")
    sql = "\n".join(read(path) for path in sorted((ROOT / "supabase" / "migrations").glob("*.sql")))
    tables = set(re.findall(r'\.from\("(shoir_[a-z_]+)"\)', source))
    functions = set(re.findall(r'\.rpc\(\s*"([a-z_]+)"', source))
    assert tables == TABLES, "The function uses a table the dossier (section 5) does not list."
    assert functions == FUNCTIONS, "The function calls a database function the dossier (section 5) does not list."
    for table in sorted(TABLES):
        assert re.search(rf"create\s+table\s+(if\s+not\s+exists\s+)?(public\.)?{table}\b", sql, re.I), table
        assert table in DOSSIER
    for function in sorted(FUNCTIONS):
        assert re.search(rf"create\s+(or\s+replace\s+)?function\s+(public\.)?{function}\s*\(", sql, re.I), function
        assert function in DOSSIER
    assert re.search(r"add\s+column\s+if\s+not\s+exists\s+scope\b", sql, re.I), "shoir_sessions.scope"


@pytest.mark.parametrize("plant", PLANTS, ids=[plant[0] for plant in PLANTS])
def test_each_planted_fault_applies_once_and_changes_the_text(plant: tuple[str, str, str, str, list[str]]) -> None:
    _, filename, old, new, expected = plant
    assert read(SOURCE / filename).count(old) == 1, "The text to replace no longer occurs exactly once."
    assert old != new
    handler = read(SOURCE / "handler_test.ts")
    for part in expected:
        assert part in handler, f"No handler test is named like '{part}'."


def workflow_steps() -> list[tuple[str, str]]:
    """(name, command) of each step of the Deno workflow, read line by line."""
    steps: list[tuple[str, str]] = []
    name = ""
    for line in read(ROOT / ".github" / "workflows" / "edge-function-check.yml").splitlines():
        text = line.strip()
        if text.startswith("- name:"):
            name = text.removeprefix("- name:").strip()
        elif text.startswith("run:"):
            steps.append((name, text.removeprefix("run:").strip()))
    return steps


def test_the_workflow_formats_checks_and_runs_the_handler_tests() -> None:
    commands = [command for _, command in workflow_steps()]
    for prefix in ("deno fmt --check", "deno check"):
        matching = [command for command in commands if command.startswith(prefix)]
        assert len(matching) == 1 and "handler_test.ts" in matching[0], prefix
    running = [command for command in commands if command.startswith("deno test") and "handler_test.ts" in command]
    assert len(running) == 1
    assert PERMISSION in running[0].split(), "The permission differs from the one the planted-fault script uses."


def test_the_workflow_gives_the_deno_tests_no_more_than_the_three_names() -> None:
    allowed = {"--allow-env=SUPABASE_URL,SUPABASE_SERVICE_ROLE_KEY,SHOIR_APP_SERVER_SECRET"}
    for name, command in workflow_steps():
        if command.startswith("deno test"):
            flags = {part for part in command.split() if part.startswith("-")}
            assert flags <= allowed, f"{name}: unexpected permission flags {sorted(flags - allowed)}"


def test_the_setup_guide_states_the_sign_in_limits_the_function_sets() -> None:
    """The guide once said that, without the secret, only the account is limited. The function limits the address too."""
    guide = read(ROOT / "docs" / "release" / "REMAINING_TOOLS_CONFIG_SETUP.md")
    section = guide[guide.index("## Account service: naming the app server") :]
    section = section[: section.index("\n## ", 5)]
    security = read(ROOT / "supabase" / "functions" / "shoir-persistence" / "security.ts")
    # The numbers in the guide are the ones the function counts with.
    assert "add(`user:${usernameLc}`, 8, true);" in security
    assert "add(`ip:${serverAddress}`, visitor ? 600 : 30)" in security
    assert "add(`user-total:${usernameLc}`, 60);" in security and "add(`visitor:${visitor}`, 60);" in security
    for stated in ("(8 in ten minutes)", "(30 in ten minutes)", "per visitor (8)", "each visitor (60)", "rises to 600"):
        assert stated in section, stated
    assert "limits sign-ins for each account only" not in section
