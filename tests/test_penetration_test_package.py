"""The package for an outside penetration tester (V11A-5.1) must match the account service it describes and claim no result."""
from __future__ import annotations

import re
from pathlib import Path

from application_text import application_text

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = (ROOT / "docs" / "enterprise" / "PENETRATION_TEST_PACKAGE.md").read_text(encoding="utf-8")
FUNCTION = ROOT / "supabase" / "functions" / "shoir-persistence"
INDEX = (FUNCTION / "index.ts").read_text(encoding="utf-8")
SECURITY = (FUNCTION / "security.ts").read_text(encoding="utf-8")


def package_actions() -> dict[str, str]:
    """Action name -> the text of its "Who may call" cell, from the table in section 5.1."""
    rows = re.findall(r"^\| `([a-z_]+)` \| ([^|]+) \|", PACKAGE, re.M)
    return {name: who.strip() for name, who in rows}


def source_blocks() -> dict[str, str]:
    """The text of each top-level ``if (action === "...")`` handler in the account service."""
    lines, blocks, name, start = INDEX.splitlines(), {}, None, 0
    for number, line in enumerate(lines + ['    if (action === "END") {']):
        match = re.match(r'^    if \(action === "(\w+)"\) \{', line)
        if match or re.match(r"^    if \($", line):
            if name:
                blocks[name] = "\n".join(lines[start:number])
            name, start = (match.group(1) if match else "admin_group"), number
    return blocks


def test_the_table_lists_every_action_the_service_handles_and_no_other():
    in_source = set(re.findall(r'action === "([a-z_]+)"', INDEX))
    assert in_source == set(package_actions()), sorted(in_source ^ set(package_actions()))
    assert "15 actions" in PACKAGE and len(in_source) == 15


def test_who_may_call_each_action_is_what_the_source_checks():
    blocks, listed = source_blocks(), package_actions()
    for name, who in listed.items():
        if name.startswith("admin_"):
            first = INDEX.index(f'"{name}"')
            assert "adminSession(" in INDEX[first : first + 400], name
            assert who == "administrator", name
        elif name == "logout":
            assert "getSession(" not in blocks[name] and who == "token holder"
        elif name in ("login", "account_exists", "register_request"):
            assert "getSession(" not in blocks[name] and who == "anyone", name
        elif '"either"' in blocks[name]:
            assert who == "workspace or renewal session", name
        else:
            assert "getSession(" in blocks[name] and who == "workspace session", name


def test_the_actions_the_package_says_are_counted_are_the_ones_that_are():
    blocks = source_blocks()
    counted = {name for name, text in blocks.items() if "refuseTooManyAttempts(" in text}
    assert counted == {"login", "register_request", "change_password", "renew_request"}
    for name in ("login", "change_password", "renew_request"):
        line = next(row for row in PACKAGE.splitlines() if row.startswith(f"| `{name}`"))
        assert "counted" in line.lower(), name


def test_the_limits_it_quotes_are_the_ones_in_the_source():
    assert "MAX_REQUEST_BODY_BYTES = 12 * 1024 * 1024" in SECURITY and "12 MiB" in PACKAGE
    assert "MAX_WORKSPACE_STATE_BYTES = 8 * 1024 * 1024" in SECURITY and "8 MiB" in PACKAGE
    assert "MAX_PAYMENT_PROOF_BYTES = 512 * 1024" in INDEX and "512 KiB" in PACKAGE
    # Every size the package quotes, not only the first: a changed number elsewhere must not slip through.
    assert set(re.findall(r"(\d+) MiB", PACKAGE)) == {"12", "8"}
    assert set(re.findall(r"(\d+) KiB", PACKAGE)) == {"512"}
    assert "ttlMs = 30 * 24 * 60 * 60 * 1000" in INDEX and "lasts 30 days" in PACKAGE
    assert '"renewal",\n          60 * 60 * 1000' in INDEX and "renewal-only session one hour" in PACKAGE
    assert 'row.username_lc !== "sho" || row.role !== "Enterprise Admin"' in INDEX
    assert "the account named `sho`" in PACKAGE
    assert 'return response({ exists: false });' in INDEX and "Always answers `exists: false`" in PACKAGE


def test_the_app_facts_it_quotes_are_true():
    assert len(list((ROOT / "pages").glob("*.py"))) == 3 and "(`app.py`, 3 pages)" in PACKAGE
    application = application_text()  # every module, so the check still holds when the function is moved out of app.py
    assert "def is_login_rate_limited(username, max_attempts=5, window_minutes=10):" in application
    limiter = application[application.index("def is_login_rate_limited") :]
    assert "except Exception:\n        return False" in limiter[:900]  # it lets a sign-in through when its database cannot be read
    assert "five refused passwords per account" in PACKAGE and "lets a sign-in through" in PACKAGE


def test_every_file_it_names_exists():
    named = set(re.findall(r"`((?:scripts|docs|tests)/[A-Za-z0-9_./-]+|[a-z_]+\.(?:py|ts))`", PACKAGE))
    assert {"scripts/staging_e2e_guard.py", "tests/test_safe_exports.py", "shoir_connector_guard.py", "handler_test.ts"} <= named
    here = [ROOT, FUNCTION]
    assert [name for name in sorted(named) if not any((base / name).exists() for base in here)] == []


def test_it_says_nothing_was_sent_and_no_outside_test_was_done():
    assert PACKAGE.startswith("# Package for an independent penetration tester")
    assert "**Status: not sent. No tester is chosen, nothing is agreed, and no outside test has been done.**" in PACKAGE
    assert "none has an outcome yet" in PACKAGE and "none has been tried by an outsider" in PACKAGE
    assert "never \"penetration tested\"" in PACKAGE
