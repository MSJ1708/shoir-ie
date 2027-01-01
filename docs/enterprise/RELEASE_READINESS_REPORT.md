# Release readiness report

The position at the end of the "remaining work" assignment. It links to the registers and does not replace them.
`docs/RELEASE_READINESS_REPORT_2026-10-19.md` describes an older tree and is kept as history.

## A. Status

**The owner asked for the branch to be merged into `main` (2027-01-01).** That request covers the push, a pull request and
the merge. It does not cover the account service, the database or any secret, and none of them was changed. The product
is not ready to be called complete: the items in section H are open, and no person outside it has reviewed it.

## B. Repository

| Item | State |
|---|---|
| Branch | `claude/friendly-ritchie-2x5tdv`, merged into `main` by pull request; the pull request records the checks of the merged commit |
| `main` before the merge | `e253c678` |
| What the merge changes in the app | The screens and calculations listed in section C. An account with no end date gets no access (D-05). `streamlit` is held to 1.69 and other packages have upper bounds. The account service and database keep their versions |

**What is not live after the merge.** The account service is not redeployed, so its December fixes stay inactive
(`EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`, section 4): there is no save-conflict check, password change answers "Unknown
action.", and the visitor limits for sign-in are not applied. No migration was applied. If the live app is configured with
a direct database address, tables that it creates are closed to the public database roles. Tables that were already there
keep their permissions until `SHOIR_LOCK_DIRECT_TABLES=1` (or `lock_tables = true` under `[database]` in the secrets) is
set. That setting also removes all rights of `anon` and `authenticated` on those tables.

**To roll back**, revert the merge commit on `main`. A revert does not undo row security or removed rights in a database.

**Accepted for this release.** Pillow CVE-2026-137940 has no fixed release. The owner accepted it on 2027-01-01, and the
dependency audit ignores it until the exception is removed, which should be done when Pillow releases a fix.

## C. What was implemented

The change log lists each change and its test. In short: the screen, study, dataset, upload and navigation fixes of
2026-12-30 to 2027-01-01 (V11-103 to V11-127), review-only SQL and a review-only patch for the staging account function,
the migration and account-function comparisons, the user guide and the outside-party kits.

## D. Security and privacy

`TENANT_SECURITY_AND_ACCESS_REPORT.md` holds the separation rules and the negative tests. Open items that matter before
release, each in `OWNER_DECISIONS.md` or the register:

- SEC-33: the administrator account step (D-01).
- The account-function fixes are in `main` as source and are not active (D-02).
- R2-14: a bare Research Pack record opens Enterprise (D-03).
- R2-42, R2-43, R2-44: three findings on staging, read and not changed.
- The repository is public, so `main` now shows documents about fixes that are not deployed (D-16).
- V11-125: example rows are no longer recognised once a template column is removed or renamed to a different word, and an
  example row with a changed value counts as the user's own. Uploaded files are not checked. The owner has to accept
  this or ask for another rule.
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
| Full Python suite on `d1f044d7` | 6,370 passed, 59 skipped, 0 failed |
| Full Python suite and the repository's checks on the merged commit | recorded in the pull request |
| `ruff check .` | passed |
| Browser journey (Chromium, stand-in account service, 127.0.0.1), on an earlier commit of 2026-12-31 | no page error or exception |

The skipped tests include those that need a disposable PostgreSQL. Not run: a call to the live account service, a hosted
load test, and a browser run of the merged commit.

Reviews were by agents of the same toolchain. They are not external reviews. The reviews of `d1f044d7` and of the fixes
after it read the code and ran nothing.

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

1. Open the live app after it rebuilds: sign in, open a saved workspace, open one tool. If its secrets give a direct
   database address, check that nothing else reads the app's tables with a public key, then set
   `SHOIR_LOCK_DIRECT_TABLES=1`. Until then, older tables keep their permissions, including `shoir_accounts`.
2. D-16: decide whether the repository should be private.
3. D-01 and D-02: the administrator password and the account-function deployment. Choose which line of the account
   function to keep first (deployment dossier, section 12).
4. D-03, D-11, D-12: the Research Pack record, the live-service checks, and data requests with counsel.
5. The other decisions up to D-18.

## J. What needs someone outside the product

An external security review or penetration test, a licensed engineer for the lifting and gage methods, the NIOSH and AIAG
documents, an Arabic reviewer and pilot customers. The kits are prepared and none has been sent.

## K. Go or no-go

The owner decided to merge the application code. **No-go** for calling the release complete or independently verified: a
pilot can be considered when the account function is reconciled and tested on staging, D-01 to D-03 are answered, and the
checks in the deployment dossier pass on the deployed service.
