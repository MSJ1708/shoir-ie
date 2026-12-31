# Release readiness report

The position at the end of the "remaining work" assignment. It links to the registers and does not replace them.
`docs/RELEASE_READINESS_REPORT_2026-10-19.md` describes an older tree and is kept as history.

## A. Status

**Not ready for release.** The code on the branch passes its tests here. It is not pushed, merged or deployed, parts of the
account service are different on staging, and no person outside the product has reviewed it.

## B. Repository

| Item | State |
|---|---|
| Branch | `claude/friendly-ritchie-2x5tdv`; the commits after `fae7cf1d` are local only |
| Remote branch | `fae7cf1d` |
| `main` | `e253c678`, unchanged |
| Pull request | None was asked for, and none was opened in this assignment |

## C. What was implemented

The change log lists each change and its test. In short: the screen, study, dataset, upload and navigation fixes of
2026-12-30 and 2026-12-31 (V11-103 to V11-126), review-only SQL and a review-only patch for the staging account function,
the migration and account-function comparisons, the user guide and the outside-party kits.

## D. Security and privacy

`TENANT_SECURITY_AND_ACCESS_REPORT.md` holds the separation rules and the negative tests. Open items that matter before
release, each in `OWNER_DECISIONS.md` or the register:

- SEC-33: the administrator account step (D-01).
- The account-function fixes are in the repository and are not active (D-02).
- R2-14: a bare Research Pack record opens Enterprise (D-03).
- R2-42, R2-43, R2-44: three findings on staging, read and not changed.
- Documents about fixes that are not deployed are in a repository that may be public (D-16).
- V11-125: example rows are no longer recognised once a template column is removed or renamed to a different word, and an
  example row with a changed value counts as the user's own. The owner has to accept this or ask for another rule.
- Text typed and not saved is cleared when another module is opened.

## E. Calculations

`ENGINEERING_METHODOLOGY_REGISTER.csv` holds the method, inputs, limits and tests of each calculation. The lifting and gage
methods have not been checked by a licensed engineer or against the primary NIOSH and AIAG documents.

## F. Database migrations

Nothing was applied. `MIGRATION_RECONCILIATION.md` compares staging with the branch. The SQL in `proposed_migrations/` is
for review only. Production was not read.

## G. Tests

| Check | Result |
|---|---|
| Full Python suite on `c738a114` | 6,369 passed, 59 skipped, 1 failed: a test that pins the number of register rows |
| That test and the document tests, after the pinned numbers were updated | passed; no product code changed after `c738a114` |
| Full Python suite on `dec02cc1` | 6,342 passed, 59 skipped, 0 failed |
| `ruff check .` | passed |
| Browser journey (Chromium, stand-in account service, 127.0.0.1) | no page error or exception |

The skipped tests include those that need a disposable PostgreSQL. Not run for these commits: the PostgreSQL files, the
account-function tests, a call to any hosted service, a hosted load test. None of these commits changes SQL or the
account function.

Reviews were by agents of the same toolchain. They are not external reviews, and they read the code without running it. The
last one, of `201455e0`, returned "approve with notes". **No review has seen the changes after `201455e0`.**

## H. Open items

`COMPLETION_MATRIX.csv` has 366 open items:

| Status | Items |
|---|---|
| Blocked, needs the owner | 99 |
| In progress (can be done in the repository) | 75 |
| Process rule, needs evidence of following | 73 |
| Blocked, needs an outside party | 61 |
| Implemented | 28 |
| Deferred, awaiting a scope decision | 17 |
| Implemented, awaiting deployment | 13 |

The assignment's aim of finishing everything that can be done in the repository is **not met**: the items marked in progress
remain.

## I. What the owner has to do

In the order of `OWNER_DECISIONS.md`:

1. D-16: decide the repository's visibility before anything is pushed.
2. Approve the push, then choose which line of the account function to keep (deployment dossier, section 12).
3. D-01 and D-02: the administrator step and the function deployment.
4. D-03, D-11, D-12: the Research Pack record, the live-service checks, and data requests with counsel.
5. The other decisions up to D-18.

## J. What needs someone outside the product

An external security review or penetration test, a licensed engineer for the lifting and gage methods, the NIOSH and AIAG
documents, an Arabic reviewer and pilot customers. The kits are prepared and none has been sent.

## K. Go or no-go

**No-go** for a production release today. A pilot can be reconsidered when the branch is pushed and reviewed, the account
function is reconciled and tested on staging, D-01 to D-03 are answered, and the checks in the deployment dossier pass on
the deployed service.
