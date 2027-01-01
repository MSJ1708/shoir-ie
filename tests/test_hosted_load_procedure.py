"""The hosted load procedure (V11-43) must stay a procedure: it cites real files and real limits, and holds no result."""
from __future__ import annotations

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCEDURE = (ROOT / "docs" / "enterprise" / "HOSTED_LOAD_TEST_PROCEDURE.md").read_text(encoding="utf-8")


def section(number: int) -> str:
    match = re.search(rf"^## {number}\. .*?(?=^## \d+\. |\Z)", PROCEDURE, re.S | re.M)
    assert match, f"section {number} is missing"
    return match.group(0)


def test_every_file_it_names_exists():
    named = set(re.findall(r"`((?:scripts|docs|tests)/[A-Za-z0-9_./-]+)`", PROCEDURE))
    assert named >= {"scripts/staging_e2e_guard.py", "scripts/local_load_check.py", "scripts/provision_staging_e2e_accounts.py"}
    assert [name for name in sorted(named) if not (ROOT / name).exists()] == []


def test_the_sheet_holds_no_result():
    rows = [line for line in section(7).splitlines() if line.startswith("| ") and not line.startswith("| Date") and not line.startswith("|---")]
    assert len(rows) == 7
    for row in rows:
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        # Only the people and repeat columns carry a label; every other cell is an empty "—".
        assert [cell for index, cell in enumerate(cells) if index not in (3, 4)] == ["—"] * (len(cells) - 2), row


def test_the_local_figures_it_quotes_are_the_ones_in_the_register():
    register = {row["id"]: row for row in csv.DictReader((ROOT / "docs/enterprise/ENTERPRISE_GAP_REGISTER.csv").open(encoding="utf-8", newline=""))}
    text = register["V11-43"]["impact"]
    quoted = section(6)
    for figure in ("0.17 s", "0.27 s", "2.0 s", "0.53 s", "2.6 s"):
        assert figure in text, f"{figure} is not in the register's V11-43 impact"
        assert figure in quoted, f"{figure} is not quoted in section 6"


def test_the_sign_in_limits_it_quotes_are_the_ones_in_the_account_service():
    source = (ROOT / "supabase/functions/shoir-persistence/security.ts").read_text(encoding="utf-8")
    assert "add(`user:${usernameLc}`, 8, true);" in source  # 8 per account without a visitor
    assert "add(`ip:${serverAddress}`, visitor ? 600 : 30)" in source  # 30 per address, 600 with a named visitor
    quoted = section(4)
    assert "30 sign-ins per ten minutes" in quoted and "8 per account" in quoted and "600" in quoted
    assert "p_window_seconds: 600" in (ROOT / "supabase/functions/shoir-persistence/index.ts").read_text(encoding="utf-8")


def test_it_says_nothing_has_been_measured_on_the_hosted_app():
    assert "**Status: not run. No measurement of the hosted app exists.**" in PROCEDURE
    assert "`MEASURED_LOCALLY`" in section(9)
