"""Check that the handler tests notice a fault: plant one at a time in a copy of the account service.

Each entry in PLANTS replaces one piece of text in a copy of ``supabase/functions/shoir-persistence`` and then runs
``handler_test.ts`` against the copy. The tests named in the entry must fail. The files in the repository are only read.

    python scripts/plant_edge_function_faults.py            # needs Deno on PATH, or DENO=/path/to/deno

The exit status is 1 when a plant does not apply, when a named test keeps passing, or when the unchanged copy fails.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "supabase" / "functions" / "shoir-persistence"
PERMISSION = "--allow-env=SUPABASE_URL,SUPABASE_SERVICE_ROLE_KEY,SHOIR_APP_SERVER_SECRET"

# (what is broken, file, text to replace, replacement, parts of the names of the tests that must fail)
PLANTS: list[tuple[str, str, str, str, list[str]]] = [
    ("SEC-36 header returns", "index.ts",
     'headers: { "Content-Type": "application/json" },',
     'headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" },',
     ["SEC-36: no answer carries"]),
    ("SEC-35 no work for an unknown name", "index.ts",
     "row?.password_hash || UNUSED_PASSWORD_HASH,",
     'row?.password_hash || "",',
     ["SEC-35: an unknown name"]),
    ("SEC-35 a switched-off account can sign in", "index.ts",
     "if (!row || row.active === false || !passwordMatches) {",
     "if (!row || !passwordMatches) {",
     ["SEC-35: a switched-off account"]),
    ("SEC-37 removes every customer's ended sessions", "index.ts",
     '.eq("username_lc", usernameLc).lt("expires_at", new Date().toISOString());',
     '.lt("expires_at", new Date().toISOString());',
     ["SEC-37: signing in removes"]),
    ("SEC-37 a failed clean-up stops the sign-in", "index.ts",
     'console.error("Ended sessions were not removed.", error.code || "unknown");',
     "throw error;",
     ["SEC-37: a failed clean-up"]),
    ("SEC-37 clean-up runs before the password check", "index.ts",
     "      const row = await getAccount(username);\n      // The same work",
     "      await removeEndedSessions(usernameLc);\n      const row = await getAccount(username);\n      // The same work",
     ["SEC-37: a refused sign-in"]),
    ("SEC-20 revision is not compared", "index.ts",
     '.eq("username_lc", usernameLc).eq("updated_at", baseRevision)',
     '.eq("username_lc", usernameLc)',
     ["SEC-20: a save of the revision"]),
    ("SEC-20 a conflict is reported as saved", "index.ts",
     'throw new PublicRequestError("WORKSPACE_CONFLICT", 409);',
     "return response({ ok: true, updated_at: updatedAt });",
     ["SEC-20: a save of an older revision"]),
    ("SEC-20 a client without a revision is refused", "index.ts",
     "if (baseRevision) {",
     "if (baseRevision || true) {",
     ["SEC-20: a client that names no revision"]),
    ("SEC-20 an update of a named revision writes an empty workspace", "index.ts",
     ".update({ state_json: workspaceState, updated_at: updatedAt })",
     '.update({ state_json: "{}", updated_at: updatedAt })',
     ["SEC-20: a save of the revision"]),
    ("SEC-20 a save without a revision writes an empty workspace", "index.ts",
     "          state_json: workspaceState,\n",
     '          state_json: "{}",\n',
     ["SEC-20: a client that names no revision"]),
    ("SEC-20 an ended session is accepted", "index.ts",
     "if (error || !data || isExpired(data.expires_at)) {",
     "if (error || !data) {",
     ["SEC-20: a session past its end time"]),
    ("SEC-20 a session opens another customer's workspace", "index.ts",
     "if (username && data.username_lc !== username.trim().toLowerCase()) {",
     "if (false) {",
     ["SEC-20: a session of another customer"]),
    ("SEC-20 the session lookup ignores the token", "index.ts",
     '.eq("token_hash", h).maybeSingle();',
     ".maybeSingle();",
     ["SEC-20: a session is looked up"]),
    ("SEC-41 a password change is not limited", "index.ts",
     'attemptLimits("password", row.username_lc, "", null),',
     "[],",
     ["SEC-41: a password change is limited"]),
    ("SEC-41 the other sessions stay open", "index.ts",
     '.delete().eq("username_lc", row.username_lc)\n        .neq("token_hash", await hashToken(token));',
     '.delete().eq("username_lc", row.username_lc);',
     ["SEC-41: a new password is stored"]),
    ("SEC-41 the current password is not checked", "index.ts",
     '!await verifyPassword(row.password_hash, String(body.password || ""))',
     "false",
     ["SEC-41: a wrong current password"]),
    ("SEC-23 renewal payment method is not checked", "index.ts",
     'if (paymentMethod !== "STC Pay (QR)" || transactionId.length > 128) {',
     "if (false) {",
     ["payment method that is not offered", "payment reference that is too long"]),
    ("SEC-23 renewal plan is not checked", "index.ts",
     "if (!isPlanOnSale(requestedPlan)) {",
     "if (false) {",
     ["plan that is not on sale", "Research Pack on its own"]),
    ("SEC-23 a plan with the Research Pack cannot be renewed", "security.ts",
     "label === plan || label === `${plan} + ${RESEARCH_PACK}`",
     "label === plan",
     ["Research Pack is accepted for renewal"]),
    ("SEC-23 renewal is not limited", "index.ts",
     'attemptLimits("renew", row.username_lc, "", null),',
     "[],",
     ["SEC-23: a renewal is limited"]),
    ("SEC-23 the Research Pack is offered at registration", "index.ts",
     '!isPlanOnSale(tier) || tier.includes("Research Pack")',
     "!isPlanOnSale(tier)",
     ["not offered at registration"]),
    ("R2-16 direct callers get the large limit", "security.ts",
     "visitor ? 600 : 30",
     "600",
     ["R2-16: a caller that does not prove", "R2-16: a visitor named with the wrong"]),
    ("SEC-15 a named visitor is never accepted", "security.ts",
     "return difference === 0 ? visitor : null;",
     "return null;",
     ["SEC-15: a visitor named by the application server"]),
    ("SEC-15 a reached limit does not refuse", "index.ts",
     "return blocked ? response({ error: message }, 429) : null;",
     "return null;",
     ["SEC-15: a reached limit is reported"]),
    ("SEC-15 accounts share one limit when no visitor is named", "security.ts",
     "add(`user:${usernameLc}`, 8, true);",
     "add(`user:`, 8, true);",
     ["SEC-15: two accounts at one address"]),
    ("SEC-15 accounts share one limit when a visitor is named", "security.ts",
     "add(`user:${usernameLc}|visitor:${visitor}`, 8, true);",
     "add(`user:|visitor:${visitor}`, 8, true);",
     ["SEC-15: named visitors and accounts"]),
    ("SEC-15 one visitor can lock an account for everyone", "security.ts",
     "add(`user:${usernameLc}|visitor:${visitor}`, 8, true);",
     "add(`user:${usernameLc}|visitor:`, 8, true);",
     ["SEC-15: named visitors and accounts"]),
    ("SEC-15 a successful sign-in clears nothing", "index.ts",
     "if (limit.resetOnSuccess) {",
     "if (false) {",
     ["SEC-15: a successful sign-in clears"]),
    ("SEC-15 a successful sign-in clears the shared limits", "index.ts",
     "if (limit.resetOnSuccess) {",
     "if (true) {",
     ["SEC-15: a successful sign-in clears"]),
    ("SEC-15 an outage is shown as a wrong password", "index.ts",
     "  } catch {\n    return protectionUnavailable();\n  }\n  return blocked",
     '  } catch {\n    return response({ error: "Invalid username or password." }, 401);\n  }\n  return blocked',
     ["SEC-15: a busy protection service"]),
]


def failing_tests(folder: Path, deno: str) -> list[str]:
    """Names of the tests that fail in ``folder``, or one entry saying that the tests did not run."""
    done = subprocess.run(
        [deno, "test", "--no-check", PERMISSION, "handler_test.ts"],
        cwd=folder, capture_output=True, text=True, check=False,
    )
    text = re.sub(r"\x1b\[[0-9;]*m", "", done.stdout + done.stderr)
    failed = [match.group(1) for match in re.finditer(r"^(.*?) \.\.\. FAILED", text, re.M)]
    if not failed and "passed" not in text:
        lines = text.strip().splitlines() or ["no output"]
        failed = [f"<the tests did not run: {lines[-1][:120]}>"]
    return failed


def main() -> int:
    deno = os.environ.get("DENO") or shutil.which("deno")
    if not deno:
        print("Deno was not found. Put it on PATH or set DENO.", file=sys.stderr)
        return 2
    problems = 0
    with tempfile.TemporaryDirectory(prefix="shoir-plants-") as scratch:
        for number, (name, filename, old, new, expected) in enumerate(PLANTS, 1):
            copy = Path(scratch) / f"plant{number:02d}"
            copy.mkdir()
            for path in SOURCE.glob("*.ts"):
                shutil.copy(path, copy / path.name)
            text = (copy / filename).read_text(encoding="utf-8")
            if text.count(old) != 1:
                print(f"{number:02d} NOT APPLIED  {name}: the text occurs {text.count(old)} times")
                problems += 1
                continue
            (copy / filename).write_text(text.replace(old, new), encoding="utf-8")
            failed = failing_tests(copy, deno)
            missed = [part for part in expected if not any(part in test for test in failed)]
            problems += bool(missed)
            print(f"{number:02d} {'MISSED' if missed else 'CAUGHT':6}  {name}: {len(failed)} failing")
            for test in failed:
                print(f"      {test[:110]}")
            for part in missed:
                print(f"      still passing: {part}")
        clean = Path(scratch) / "unchanged"
        clean.mkdir()
        for path in SOURCE.glob("*.ts"):
            shutil.copy(path, clean / path.name)
        failed = failing_tests(clean, deno)
        problems += bool(failed)
        print("unchanged copy:", failed or "no failing tests")
    print(f"{problems} problem(s) in {len(PLANTS)} planted faults")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
