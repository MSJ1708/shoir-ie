# Implementation baseline (2026-12-30)

Where the work stood when the "remaining work" assignment began. Staging was read, not changed. Production was not read.

## Repository

| Item | State |
|---|---|
| Repository and branch | `MSJ1708/shoir-ie`, `claude/friendly-ritchie-2x5tdv` |
| Commit measured | `d7850128` (local). The remote branch is at `fae7cf1d` |
| Against `main` (`e253c678`) | 189 commits ahead, 0 behind. No pull request |
| Working tree at measurement | clean |

## Test baseline on that tree

| Check | Result |
|---|---|
| Full Python suite, `PYTHONPATH=. python -m pytest -q -p no:cacheprovider -n 4 --dist worksteal` | 6,274 passed, 56 skipped, 0 failed |
| The six PostgreSQL files, each on a fresh `shoir_test`, temporary local PostgreSQL 16 | 56 passed |
| Staging function with the proposed patch, `deno check` and `deno test` | 67 passed |
| `ruff check .` | clean |
| `build_completion_matrix.py --check`, `build_traceability_map.py --check` | 0 problems |

The full suite ran before the last record edits; the document tests (1,231 passed, 41 skipped) ran after them.
Not run for this commit: a real-browser journey, any call to a hosted service, a hosted load test.

## Records and their counts

| Source | Count |
|---|---|
| `ENTERPRISE_GAP_REGISTER.csv` | 288 defects: 258 `TEST_PASSED`, 11 `BLOCKED`, 8 `IMPLEMENTED`, 4 `DEFERRED`, 2 `ISSUE_IDENTIFIED`, 2 `CLOSED`, 2 `INDEPENDENTLY_VALIDATED`, 1 `OPEN` |
| `PROMPT_REQUIREMENTS_TRACEABILITY.csv` | 329 requirements: 220 `IN_PROGRESS`, 46 `PROCESS_RULE`, 37 `IMPLEMENTED`, 14 `BLOCKED`, 9 `NOT_STARTED`, 2 `DEFERRED`, 1 `VERIFIED` |
| `COMPLETION_MATRIX.csv` | 363 open items: A (can be done here) 103, B (needs deployment) 13, C (owner decision) 96, D (outside party) 61, E (deferred) 17, F (process rule) 73 |
| Owner decisions | D-01 to D-18 in `OWNER_DECISIONS.md` |

`TEST_PASSED` means a test passes here. It does not mean deployed or independently verified.

## Defects not closed

| Severity | Rows |
|---|---|
| High | SEC-33 (administrator account step) |
| Medium | ARC-07, ARC-08, ARC-09, QA-N7, R2-14, R2-20, R2-25, V11-43, R2-39, R2-41 |
| Low | MOD-20, QA-N9, R2-05, R2-29, R2-33, R2-38, R2-40 |

Several Medium rows have an applied part and a part only the owner can finish; the register text says which.

Found after this measurement: R2-42 (Medium), a plan label with the Research Pack passes higher-plan checks on
staging's function; R2-43 (Medium), a storage rule on staging that lost `AS RESTRICTIVE`; R2-44 (Low), the backup
reader's wide read access.

## What differs from the earlier handoff and from the assignment's text

- Staging runs `shoir-persistence` version 15, which is commit `96029ce3` of
  `feat/shoir-ie-release-hardening-20261105`, not this branch and not `main`. It has organisation, record and dataset
  actions this branch lacks. It lacks most of the eight December fixes; dossier section 12 lists what it has.
- Staging has 24 applied migrations. 21 match repository files. Three differ in text; the checks in the two functions
  match by pattern, length and size.
- The assignment says staging's migrations have stronger validation than the files. That is not borne out: the
  difference found is error wording, comments, spacing and one variable.
- The 36 pgcrypto functions on staging are in schema `extensions`, not `public`. `PUBLIC` can run them. Whether the
  Data API exposes that schema was not checked.
- The assignment reports saved workspaces on staging holding a session token. The current code leaves
  `remote_session_token` out of every save (`workspace_snapshot.IDENTITY_KEYS`). Old saves keep theirs until they are
  saved again; removing them is a change to live data and needs approval.

## Safe to do without approval

1. A design, not applied, to narrow `shoir_staging_backup_reader` (now in the runbook).
2. The category A rows of the completion matrix (103), by risk.
3. A real-browser run of the current commit against the local stand-in account service.

`MIGRATION_RECONCILIATION.md` and `EDGE_FUNCTION_RECONCILIATION.md` hold the two comparisons.

## Needs the owner's approval

Push; pull request; merge; deploying the app or the function; applying any migration; changing staging or production
rows, rules, roles, secrets or accounts; anything paid. Before a push, read D-16: the repository may be public and
these records describe fixes that are not deployed.

## Needs someone outside the product

Penetration test or external security review; a licensed engineer for the lifting and gage methods; the NIOSH and AIAG
documents; an Arabic reviewer; pilot customers.
