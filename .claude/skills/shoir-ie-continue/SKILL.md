---
name: shoir-ie-continue
description: "Resume SHOIR-IE work safely from the real repository and the latest handoff. Use at the start of a session, after a context reset or usage limit, or when told to continue the audit or development."
---

# Continue SHOIR-IE from where it stopped

This skill resumes work; it does not restart it. It never commits, pushes, merges, deploys, applies a migration, changes
billing or touches customer data. Those need the owner's approval at the time (see `CLAUDE.md` and the approval gates in
the handoff).

## 1. Recover the state (read-only)

```bash
git status --short && git branch --show-current && git log --oneline | head -8
git stash list
sed -n 1,80p docs/enterprise/SESSION_HANDOFF.md
```

- Keep the session branch. Do not create a branch or worktree. Never use `git reset --hard`, `git clean` or a force-push.
- Staged, unstaged and untracked changes belong to earlier work. Read them (`git diff --stat`) before editing the same file.
- If a background test run or reviewer from the handoff is still running, wait for it. Do not start a second copy.

## 2. Pick the next task

1. The handoff's "Next actions", in order.
2. Open items in `docs/enterprise/ENTERPRISE_GAP_REGISTER.csv` (status `ISSUE_IDENTIFIED`, then `IMPLEMENTED` that can be
   tested here). Highest severity first: data loss, tenant isolation, wrong engineering output, then the rest.
3. Rows in `docs/enterprise/PROMPT_REQUIREMENTS_TRACEABILITY.csv` that are `NOT_STARTED` or `PARTIAL`.

## 3. Work the change

- Read the code and its tests first. Match the rule files in `.claude/rules/` for the area.
- Write the test first; it must fail without the change. To prove that, run it against a clean copy of `HEAD`:
  `git checkout-index -a --prefix=<scratch>/old/` and copy the new test file in.
- Run the focused test, then the group around it. The full suite takes about 90 s with `-n 4`; split it into parts that
  run at the same time and keep each command under two minutes (background with `nohup` and read the log).
- Use `shoir-app-check` to look at a screen, `shoir-engineering-validation` before changing a calculation, and
  `shoir-tenant-isolation-check` after a change to a query, table, cache, workspace or connector.
- High-consequence changes (sign-in, tenant isolation, SQL, persistence, safety calculations) get a review by a different
  agent (`shoir-13-independent-qa`, `shoir-02-security-privacy`, `shoir-05-ie-math-validation`) with the strongest
  available model and effort. Start at most three agents at once.

## 4. Record

- Update the gap register CSV, then run `python scripts/build_gap_summary.py`.
- Update `docs/enterprise/SESSION_HANDOFF.md` and `docs/enterprise/TEST_EVIDENCE_INDEX.md` with exact commands and
  results. Say "not run" or "blocked" where that is the truth. Never round a count.
- Clean up after tests: `enterprise_full_workspace.db*` and `customer_records/` in the working directory.

## 5. Stop safely

Stop at an approval gate or a usage limit. Leave the handoff accurate: branch, commit, uncommitted files, tests run and
their results, what is in progress, and the next three actions. Report the model and effort only as far as the session
shows them; the router (AutoMode) is not this skill's concern and must not be duplicated here.
