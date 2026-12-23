# Session handoff

Written 2026-12-23 at the end of the second working portion. Resume with `/shoir-ie-continue` ("continue from this
handoff"). The live repository wins over this file: re-check `git status` before repeating anything.

## Where things stand

| Item | Value |
|---|---|
| Repository and branch | `MSJ1708/shoir-ie`, `claude/fervent-carson-02vil5` (the session branch; `main` is untouched at e253c67) |
| Last commit | `d6135e9` (receipt content check). It and the earlier commits `cc31fa6`, `3906983` are pushed |
| Working tree | **Dirty and not committed**: 24 modified files, 5 new files (listed below). A commit and push of them was refused by the permission check and is waiting for the owner. Nothing from this portion is pushed |
| Stash | Empty |
| Pull requests | PR 248 is open and is not this session's work; 11 overlapping open PRs are listed in REMAINING_BLOCKERS_AND_RISKS.md. Nothing was merged, closed or changed |
| CI | The session branch has no check runs |
| Deployment | None. The edge function, migrations and app are not deployed by this work |
| Environment | Cloud container (Linux), Python 3.13, a local disposable PostgreSQL on port 55432, Deno from the scratchpad |

## Done in this portion

Independent review round two (three read-only reviewers) found 20 items, now `R2-01` to `R2-20` in
`ENTERPRISE_GAP_REGISTER.csv`. Fixed here, each with a test that fails on the old code:

| Gap | Change | Files |
|---|---|---|
| R2-01 (High) | Stored tables that cannot be opened, and losing versions, are kept in the account's file (`_records_aside`) until a save is confirmed | `shoir_records.py`, `workspace_persistence.py` |
| R2-04 | An earlier version is put back when leaving out the large item is enough | `workspace_snapshot.py` |
| R2-06, R2-07 (High) | An empty single cell is refused by engineering functions (CPK, OEE, EOQ, NPV rate, ...); aggregates skip it; ROUND sends a half away from zero; CPK refuses limits in the wrong order | `shoir_industrial_workbook.py` |
| R2-08 (High) | The result receipt shows no saving without a baseline the customer recorded | `shoir_value_evidence.py` |
| R2-09 | MRP goes through every BOM level, refuses a loop, warns about a product with no BOM | `industrial_platform.py` |
| R2-10 | Connector profile no longer shows an invented latency, error rate or "Adapter Validated" | `shoir_160.py` |
| R2-13 | Customer SQL: bounded LIKE/GLOB/instr, `json_patch` refused | `shoir_connector_guard.py` |
| R2-15 | One total time limit on outbound HTTPS reads | `shoir_connector_guard.py` |
| R2-16 | Sign-in limit per address stays 30 for callers without a proven visitor (not deployed) | `supabase/functions/shoir-persistence/security.ts` |
| R2-17 | Formula-like text neutralised in every cell | `shoir_safe_export.py` |
| R2-18 | The owner account is not locked out of `pages/` | `shoir_page_access.py` |
| R2-19 | PostgreSQL connectors verify the certificate by default | `shoir_connector_guard.py` |

Also: `docs/enterprise/PROMPT_REQUIREMENTS_TRACEABILITY.csv` rewritten in the v7 schema (48 earlier rows kept, 63 v7
rows added); `MODEL_ROUTING_AND_AUTOMODE_EVIDENCE.md` (new); `TEST_EVIDENCE_INDEX.md`, `REMAINING_BLOCKERS_AND_RISKS.md`
and the gap register summary updated; `.claude/skills/shoir-ie-continue/SKILL.md` created (it appeared in the session's
skill list). One existing test was changed on purpose: `=ROUND(2.5,0)` used to be exported as a value because the
workbook rounded half to even; it now rounds like Excel, so the formula is exported, and a positive test replaces the case.

New files: `.claude/skills/shoir-ie-continue/SKILL.md`, `docs/enterprise/MODEL_ROUTING_AND_AUTOMODE_EVIDENCE.md`,
`docs/enterprise/SESSION_HANDOFF.md`, `tests/test_connector_profile_claims.py`, `tests/test_value_receipt_claims.py`.

## Test results (exact numbers are in TEST_EVIDENCE_INDEX.md)

- Full suite without the three PostgreSQL files, run in two groups at the same time: 851 passed and 1 failed, and 1,443
  passed. The one failure was the ROUND export expectation above; after the change `tests/test_safe_exports.py` passed
  alone (33). The final tree was not run as one single suite.
- PostgreSQL files, each on a fresh `shoir_test`: 1, 3 and 1 passed.
- `ruff check .` clean. Deno `security_test.ts`: 12 passed.
- Not run: browser tests, accessibility checks, load tests, backup and restore drill, hosted acceptance, AI red-team,
  mutation tests.

## Model, effort and AutoMode (details in MODEL_ROUTING_AND_AUTOMODE_EVIDENCE.md)

Billing: subscription session, no overage in use. AutoMode 0.12.0 is installed and enabled; its hooks run in this browser
session and routed 153 of 190 requests to Sonnet 5.5 at high effort (the rest ran as Opus 5.6 at medium). Its mod is not
loaded (needs a restart). The three independent reviewers ran at medium effort, below the v7 floor (gap R2-20).
Two AutoMode hook messages asked for a Sonnet "builder" to repair test failures that were the expected old-code failures;
none was started.

## Approval gates (nothing here was done)

1. Commit and push the working tree to the session branch.
2. Deploy the edge function (R2-14, R2-16, SEC-15, SEC-20, SEC-23, SEC-41) and apply migrations.
3. Rotate the admin credential (SEC-33); Pillow advisory (DEP-01); legacy Research Pack rule (R2-14).
4. Confirm that PostgreSQL connectors now verify certificates by default (R2-19).
5. Any change to production settings, customer data, billing, or external systems.

## Next three actions

1. Get approval and commit and push the working tree (message: why ROUND changed on purpose, the fixes above, tests).
2. R2-02 and R2-03 (conflict reload loses a re-entered value; memory and time from small payloads), then re-run the
   persistence reviewer at the highest effort the allowance permits.
3. R2-11, R2-12 and the remaining `NOT_STARTED` rows of the traceability matrix that need no approval: first-party skills for
   persistence recovery and export integrity, and golden cases for slotting and spare-parts criticality.

## Do not overwrite

All uncommitted files above. `docs/enterprise/ENTERPRISE_GAP_REGISTER.md` is generated: change the CSV and run
`python scripts/build_gap_summary.py`. Remove `enterprise_full_workspace.db*` and `customer_records/` after test runs (done at
the end of this portion).
