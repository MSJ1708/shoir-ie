# Session handoff

## Checkpoint 2026-12-28 (answer to the review of e2e0b922: CHANGES REQUIRED; answered in the commit after e2e0b922, local). Read this first

- **Review.** `ad01dfaef95d55053` judged e2e0b922 (with 5b1f8b21 and 41d319c0) against f2b21554 and returned **CHANGES REQUIRED**: findings 1 to 3 blocked, 4 to 10 should be fixed. It is an internal agent review, not an external audit. It has not seen the changes below. **Nothing after f2b21554 is called independently reviewed**, and no review of the commit that holds these changes has been requested.
- **Finding 1 (high), fixed in code.** 5b1f8b21 kept the Copilot package in the session, which is saved; with plotly.js inside it, one Copilot export beside a 42,000-row table pushed the table out of the saved workspace ("Too large to save"). Now the package is made on the click from the kept run (`export_package_for_run`), the module evidence bundle is made on its click, and prepared exports are not saved (`workspace_persistence._excluded`). New `tests/test_prepared_exports_not_saved.py` (8 tests); 9 of 9 planted faults caught.
- **Findings 2 and 3, the review-only SQL.** Corrected in the SQL file, a new `..._ROLLBACK.sql` (gives back the pgcrypto functions only), D-17 and R2-38. **Not applied to any database**; it stays out of `supabase/migrations` until the owner approves D-17. It does not cover a function made later (tested).
- **Findings 4 to 10.** 4 evidence bundle on click; 5 button tests (`tests/test_chart_export_offline.py`, 18 tests; 8 of 8 click-time faults caught); 6 NIOSH test rewritten (55 tests in the file; 7 of 7 frequency and interpolation faults caught); 7 two-account test uses the app's real sign-in keys, and `base_plan_missing` was found to be saved with the workspace and is an identity key now; 8 Data API wording says "not tested"; 9 the PostgreSQL file checks views, columns, sequences and every row policy (28 tests, each check with a control test); 10 REQ-008 count, the CI sentence (CI runs three of the seven PostgreSQL files and an inventory test), the thirteenth test named.
- **PostgreSQL, run again for real:** all seven files on PostgreSQL 16.16, each on a freshly made `shoir_test`: **63 passed, 0 skipped** (1 + 1 + 5 + 4 + 4 + 28 + 20). A local replay with stand-ins for the roles and `storage`, not the hosted project.
- **A result I discarded.** A planting script that put the planted file on `PYTHONPATH` while the test sat inside the repository showed 22 passed for six faults. The repository root comes first on the path, so the plant was never imported. Re-run in full copies of the repository: all six caught. The scripts are in the scratchpad, not in the repository.
- **Open in R2-37 (`TEST_PASSED`, not independently reviewed after the change):** a new call that goes round the helper is not caught (source-text search is forbidden by the test rules); Chromium asks `www.google.com` for something in some runs (the proxy refused it again in this session's foreground runs; no data is sent in it); the buttons pass a function as the data of `st.download_button`, tested on Streamlit 1.69.0 only, and `requirements.txt` does not pin Streamlit.
- **What a deployment needs:** the app only. No Edge Function change, no migration.
- **Counts:** register 275 defects and 329 requirements; map 604 rows; matrix 361 rows. **Category A (105 requirements and 3 defects) has not been worked through.**
- **Checks run:** `ruff check .` clean; map, matrix and register `--check`, 0 problems; focused files 8, 18, 22, 55, 29 and 84 passed; PostgreSQL 63 passed; full suite on this tree: **5,976 passed, 43 skipped, 0 failed** in 636 s (6,019 collected), after which the stray test databases were deleted.
- **Left behind (mine):** a PostgreSQL 16 cluster on 127.0.0.1:55432 (data in `/var/tmp/shoir_pg_test`); scratch folders in the session scratchpad. `enterprise_full_workspace.db*` and `customer_records/` were deleted after the full run (test residue only, checked first).
- **Not done, owner only:** push of the commits after f2b21554, merge, deploy, applying any migration, checking where pgcrypto is installed on the hosted project (D-17), an external review, a licensed engineer's check of the lifting and gage methods, the NIOSH and AIAG documents, an Arabic reviewer, pilot customers, a hosted load test.

## Checkpoint 2026-12-28 (R2-37 done in code, PostgreSQL boundary tests run, R2-38 found, reference values and two-account tests; commits after f2b21554 are local). Read this first

- **What is pushed.** The branch was pushed once, at f2b21554, on the owner's "Push branch". The lines "the branch is local" in the checkpoints below were true when written and are out of date for f2b21554 and everything before it. After it: 5b1f8b21 (R2-37), 41d319c0 (PostgreSQL boundary tests, R2-38) and the commit that holds this checkpoint. **They are local.** Pushing them adds the text of R2-38 (an unchecked exposure on a replay) to a repository that D-16 says may be public, so I did not push; that is the owner's call.
- **Review state.** `ad01dfaef95d55053` approved f2b21554 with notes (an internal agent review, not an external audit or a certificate). It has seen nothing after f2b21554. No review has been requested on 5b1f8b21 or 41d319c0 or the commit after them. Nothing after f2b21554 is called independently reviewed.
- **R2-37 is fixed in code, `TEST_PASSED`.** `shoir_chart_image.py` draws pictures with `mathjax=False` and writes plotly.js into exported chart pages; the PDF, the PowerPoint, the Copilot package and the HTML chart download are made on a click. Customers will see: a first click that takes seconds, an error when the file is made (not the old warning on the page), and HTML chart files of about 4.7 MB that open offline (they are in the change log). Open in the row: two call sites no test runs (the HTML button in `shoir_live_visuals.py`, the PNG button in `shoir_enterprise_layer.py`); a new call that goes round the helper is not caught, because I replaced the source-text search with tests that run each path (the test rules forbid searching source text); Chromium asks `www.google.com` for something in some runs (the proxy reported refused connections in 2 of the 10 foreground runs that started it with the new code; the commit message of 5b1f8b21 says it was not reproduced, which was wrong); its source is not known. I did not run the reviewer's page probes in a running app. kaleido accepts a `proxy_server` option that would stop all outside requests from the browser; I did not use it because map tiles in a picture were not checked. That is for the owner.
- **PostgreSQL, run for real:** all seven PostgreSQL test files pass on a local PostgreSQL 16.16, each on a freshly made `shoir_test`: **55 passed, 0 skipped**. The two migration tests fail with `DuplicateTable` if they follow other files in one database. This is a replay with stand-ins for `storage` and the roles (`tests/migration_replay.py`), not the hosted Supabase project. **CI runs three of the seven files on PostgreSQL 17 and an inventory test, and does not run `test_rls_adversarial_postgres.py`** (corrected after the review of e2e0b922; this said four); I did not change the workflow because I cannot run PostgreSQL 17 here. Adding the file to the workflow's pytest line and path filters is a one-line change for review. `tests/test_rls_adversarial_postgres.py` (20 tests) has four planted faults caught by 2, 3, 2 and 1 tests; the planting script is in the scratchpad, not the repository.
- **R2-38 (new, Low, `BLOCKED`, owner decision D-17).** On the replay all 36 pgcrypto functions are in schema `public` and the browser roles can run them. They read no customer table. The hosted project's layout is **not checked**. `docs/enterprise/proposed_migrations/REVIEW_ONLY_revoke_public_function_execute.sql` removes it; it was applied only inside a rolled-back transaction on the replay. Its test asserts the open state, so it must be changed if the migration is approved.
- **Judgement calls a reviewer should look at:** the server-role check covers only the three functions the Edge Function calls (`shoir_cleanup_sessions()` is called by nothing, and a trigger function cannot be called directly); the replay makes the roles `anon`, `authenticated` and `service_role` with `BYPASSRLS` on the last, as the hosted platform does.
- **Reference values (REQ-012, V7-103, FU-5).** `tests/test_reference_values_recomputed.py` (34 tests) works the Longley, AIAG and NIOSH numbers out again in exact fractions from the data. The typed Longley and AIAG answers are the exact solutions of the typed data. 15 of 17 planted faults are caught; the other 2 sit behind a second guard and the input is still refused. **Not shown:** that the data are the published data (the documents were not available) and the NIOSH frequency table, which is typed and not compared. **Open question, not a defect:** between 10 and 11 lifts a minute (2 hours, origin under 30 in) the code interpolates the multiplier from 0.26 down to 0 and gives a positive limit (10.9 lifts a minute gives 0.42 kg, index 23.8) and refuses from 11; its docstring says this is "as NIOSH directs", which I could not check. The direction is cautious. All three rows stay `IN_PROGRESS`.
- **Two accounts (FU-8, V11A-5.2).** `tests/test_workspace_two_accounts.py` (19 tests, 6 of 6 planted faults caught) attacks save and open of a workspace with two synthetic accounts. Local SQLite path only. With the existing `test_customer_records.py` the application layer has two-customer tests for records and workspaces; the live service was not examined. Both rows stay `IN_PROGRESS`.
- **Counts:** register 275 defects and 329 requirements; map 604 rows; matrix 361 rows (A 108, B 13, C 90, D 60, E 17, F 73). Category A holds 105 requirements and 3 defects (ARC-08, R2-20, V11-43). **I did not work through category A**; the bulk of it is still to do.
- **Checks run:** full suite on 41d319c0 **5,885 passed, 35 skipped, 0 failed** (807 s); the two new test files and the register and map tests: 166 passed; `ruff check .` clean; map and matrix `--check`, 0 problems. The full suite was not run again with the two new files in it.
- **Still running or left behind (mine):** a PostgreSQL 16 cluster on 127.0.0.1:55432 (data in `/var/tmp/shoir_pg_test`, database `shoir_test`); scratch folders in the session scratchpad. Stop the cluster and delete the folder when the PostgreSQL work is finished. `enterprise_full_workspace.db` and `customer_records/` were deleted after the run.
- **Not done, owner only:** push of the later commits, merge, deploy of the Edge Function, applying any migration, checking where pgcrypto is installed on the hosted project, a licensed engineer's check of the lifting and gage methods, the NIOSH and AIAG documents, an Arabic reviewer, pilot customers, a hosted load test, a person to review the Arabic and pilot packages, decisions D-01 to D-17.

## Checkpoint 2026-12-28 (review of 79451d72: APPROVE WITH NOTES, answered in the commit after 79451d72, local). Read this first

- **Review:** `ad01dfaef95d55053` judged 79451d72 against b13ba188: **APPROVE WITH NOTES**, no product code in the diff. It confirmed the seven `DERIVED_ONLY` rows (they depend on a planted string in `tests/test_pilot_package.py`; without it they are `NO_TEST_LINK`: V7-220, V11A-15, V11A-17, V11D-G9, V11F-I23, FU-8, FU-12.A.9). It has not seen the changes below. Nothing is called independently reviewed until a review of the commit that holds them returns.
- **Builder:** the new "no test <word>" exception let "no test environment exists", "no test server, so not run", "no test data for this", "no test fixture covers it", "no test db available" and "no test user journey" through. It now applies only when the phrase goes on to say "needed", "required" or "used". 7 cases added (84 in the file). **No more phrase tuning was done**, as the review advised: the list is still a list, and the review found other wordings it does not catch ("test missing here", "untested values remain", "lacks test data").
- **R2-37 is wider than I wrote it.** The AI Copilot page builds chart images on every redraw on every plan, Starter included; Executive Report Center and 3D Factory Designer draw two images as soon as they open; of the five `to_image` sites only three run on a redraw (`industrial_platform.py` 844 and 862, `shoir_upgrade.py` 383); the user group is "Enterprise or higher". HTML charts written with `include_plotlyjs="cdn"` (`shoir_upgrade.py` 379, `shoir_module_parity.py` 544, `shoir_copilot_orchestrator.py` 506, `shoir_live_visuals.py` 822 and 836) load a script from an outside host: related, not checked by me. The page probes were the reviewer's; I did not run them. The register row, the gap summary, the map and the matrix are updated. No export code was changed.
- **Corrections:** REQ-008 says 274 entries; the evidence-index sum is written out (5,854 + 11 - 1 = 5,864); the handoff line "it is not in the register" says it is R2-37 now; the change log names the full run with 1 failure; the pin-check docstring and the handoff say the paragraph merge was checked directly, not through the tests.
- **Checks run:** `ruff check .` clean; map 603 rows and matrix 361 rows, 0 problems; full suite on four workers **5,872 passed, 15 skipped, 0 failed** in 653 s. The PostgreSQL tests were not run. The row is in TEST_EVIDENCE_INDEX.md.
- **Not done, owner only:** push, merge, deploy, migration, secret change. The branch is local. Chart export (R2-37) is the open product item from this loop.

## Checkpoint 2026-12-28 (review of b13ba188: APPROVE WITH NOTES, answered in 79451d72, local). Read the checkpoint above it first

- **Review:** `ad01dfaef95d55053` judged b13ba188 against eb1c700e: **APPROVE WITH NOTES**, no product code in the diff. Its notes on the pin check are closed; it found one new weakness in the builder and one finding outside the diff (chart export). It has not seen the changes below. Nothing is called independently reviewed until a review of the commit that holds them returns.
- **Builder, the weakness I introduced, closed.** The exceptions I added at b13ba188 let real denials through: "test missing for ...", "tests are missing for import", "untested cases", "untested paths remain", "untested data path", "without a test file", "without any test files", "lacks a test file". The words `cases`, `rows`, `data`, `files` and `paths` are out of the exceptions for "untested" and `files` for "without a test"; "missing for / in / from / on" counts as a denial. "no test database needed" and "no test accounts are used" are no longer flagged. 11 cases added to `tests/test_traceability_map.py`: all 11 fail on the b13ba188 builder and pass now (77 in the file); no stored row changed. The phrase list is still a list.
- **Chart export is a register row now: R2-37 (Medium, `ISSUE_IDENTIFIED`, no code changed).** Plotly's image export starts a Chromium process, and kaleido loads MathJax from cdnjs.cloudflare.com by default; `render_export_bar` builds the PDF and the PowerPoint on every redraw for an Enterprise user, not on a click (`industrial_platform.py` 935 and 943, read by me). The review ran `kaleido.calc_fig_sync(..., kopts={"mathjax": False})` and got a PNG of the same size with no refused connection (I did not run this). Fix, not done: one helper for the five `to_image` call sites, build the files on a click, a test that replaces `to_image`. Defect register 274, map 603 rows, matrix 361 rows (category A, next action written by hand).
- **Pin check, limits written down.** The `_pin_units` docstring no longer says "nothing dropped". Not seen (the review planted each in the Arabic package and all 38 tests passed): a table cell split in two at a sentence end; condition 5 indented under condition 4; a paragraph split at a sentence end (a merge was checked only with `unpinned()` directly, not through the 38 tests); also a blank line between table rows, text indented into a code block, column alignment, an empty fence, `- ` followed by a lone fence, `7*.4`. A `[cell]` mark after each cell would close the first one; not done.
- **Document corrections:** the checkpoint below said the reviewer had not stated its commit, said the test behind the refused connections was not found, and said "tests missing" counts as a denial; all three are corrected in place. V11D-G3's `defer_reason` said "Third review of a2eef4a0"; it says "Fourth review (of a2eef4a0)" now. The change log no longer cites `tests/test_governance_registers.py` for V11D-G3 (it does not mention it).
- **Reported by the review, not checked by me:** seven map rows count as `DERIVED_ONLY` instead of `NO_TEST_LINK` only because a planted string in `tests/test_pilot_package.py` names two documents. The map has 74 `DERIVED_ONLY` rows (67 requirements, 7 defects); I did not trace the review's seven.
- **Checks run:** `ruff check .` clean; map 603 rows and matrix 361 rows, 0 problems; full suite on four workers: **1 failed, 5,864 passed, 15 skipped** in 646 s. The failure was `tests/test_register_integrity.py::test_real_gap_summary_file_is_the_one_the_register_produces`: I had added R2-37 to the register and not regenerated `ENTERPRISE_GAP_REGISTER.md`. I regenerated it with `scripts/build_gap_summary.py`; that test file and `tests/test_traceability_map.py` pass (106). **The whole suite was not run again after that fix.** The PostgreSQL tests were not run.
- **Not done, owner only:** push, merge, deploy, migration, secret change. The branch is local. The pending question to the owner is whether to push.

## Checkpoint 2026-12-28 (notes on the fourth review: APPROVE WITH NOTES, answered in b13ba188, local). Read the checkpoint above it first

- **Review:** `ad01dfaef95d55053` answered the request to look again at eb1c700e with **APPROVE WITH NOTES**, said all findings on a2eef4a0 are closed, and called the notes low severity. The reviewer has since said that verdict judged **eb1c700e** (compared with a2eef4a0) and does not cover b13ba188. (This line first said the reviewer had not stated the commit; its report opens with eb1c700e, so that was wrong.) It had not seen the changes below at the time. Nothing is called independently reviewed until a review of the commit that holds these changes returns.
- **Pin check, closed for the cases in the notes.** `tests/package_claims.py` now also keeps a list marker that carries a number (`40. None is contacted ...`), every code line, every table cell and a bare number, in file order; the claim path (`pin=False`) is unchanged. Pin files are longer (pilot 372 lines, Arabic review 154, comment lines included). **The owner has not read either pin file; they were written by the agent.** New tests in `tests/test_package_claims.py` (a lone number, a lone dash, two cells swapped, a marker-only number), and plants in the real packages in `tests/test_pilot_package.py` and `tests/test_arabic_review_package.py`, among them a code fence that never closes (reported as a `[code]` unit).
- **Builder:** `DENIES_TEST` in `scripts/build_traceability_map.py` now also counts "no automated/unit/integration/manual test", "not yet automated/covered/tested/written", "does not (yet) cover or test", "missing tests", "manual check only", "to be written", "still planned", "(planned" and "planned tests". It does not count "no test failed", "no tests were skipped", "untested input", "without a test database" or "missing test data". `tests/test_traceability_map.py`: 66 pass. Stored map: no row changed (defects: 257 OK, 15 NOT_CLAIMED, 1 DOCUMENT_ONLY; requirements: 21 OK, 308 NOT_CLAIMED). The phrase list is still a list: a denial in other words is not caught.
- **The refused connections are explained in part, not fixed.** Running `tests/test_platform_calculations.py` as a whole file makes the session proxy refuse connections to cdnjs.cloudflare.com (4 times, twice) and www.google.com (once, then twice in the second half of the file); the first half, three other subsets (29, 27 and 25 tests) and the two slowest tests alone made none. A log of subprocess starts shows the cause is a Chromium process that kaleido starts through choreographer to draw a chart image. kaleido 1.5.2 loads MathJax from `cdnjs.cloudflare.com` unless told not to (`kaleido/_page_generator.py` line 21), and Chromium itself may call `www.google.com`. The independent review of b13ba188 named the test: `tests/test_platform_calculations.py::test_planning_and_oee_screens_name_the_row_to_fix` (line 610). It saw 4 refused connections to cdnjs and 1 to www.google.com in each of its two single runs, and none with `to_image` blocked; my one single run of that test saw none, so the statement here that the two slowest tests alone made none was not a safe conclusion. The call is intermittent. **Not fixed:** plotly 7.3 passes `mathjax` to kaleido only when `defaults.mathjax` is truthy, so switching it off needs a small export helper at the five `to_image` call sites (`industrial_platform.py` lines 844 and 862, `shoir_enterprise_layer.py` lines 2880 and 3557, `shoir_upgrade.py` line 383), and `tests/test_release_hardening.py` replaces `to_image` on a fake figure. Until then a customer's chart export in production may also fetch a script from an outside host. That is a change to export code and needs its own review; it was not in the register at that time (it is R2-37 now).
- **Checks run on this tree:** `ruff check .` clean; map 602 rows, 0 problems; matrix 360 rows, 0 problems; full suite on four workers **5,854 passed, 15 skipped, 0 failed** in 659 s. The PostgreSQL tests were not run again. The proxy lines for that run were not seen (it ran in the background). The row is in TEST_EVIDENCE_INDEX.md.
- **Not done, owner only:** push, merge, deploy, migration, secret change. The branch is local; a stop hook asked for a push, and a hook is not the owner's approval (D-16).

## Checkpoint 2026-12-28 (fourth independent review, of a2eef4a0: CHANGES REQUIRED, answered in eb1c700e, local). Read the checkpoint above it first

- **Review:** `ad01dfaef95d55053` returned **CHANGES REQUIRED** on a2eef4a0 against e0d44164. It found no defect in product code: one medium gap in the pin check (D), two low errors in the register or the handoff, and some wording. It closed A, B, E1 and E3, closed E2 for the 13 cases, and left C, D and E4 open. It had not seen the changes below. **No verdict on them yet.** Nothing is called independently reviewed until a review of the next commit returns.
- **D (medium), the pin check, closed for each case the review planted.** At a2eef4a0 the check did not compare order, dropped a fence opened and closed on one line, dropped a unit that is only digits or a dash, and a sentence moved or two cells swapped passed. Now `tests/package_claims.py` pins every unit of a package in file order: sentences, headings, list items, table cells, dashes, bare numbers, and each line of a code block as `[code] ...` (also when the fence opens and closes on one line, or sits inside a paragraph). The two lists are compared as sequences, so a moved unit is reported on both sides. Pin files: pilot 293 units, Arabic review 124 (the old pins are a subsequence of the new ones; the additions are 40 and 21 dashes and numbers in the pilot file and 10 dashes in the Arabic file, nothing else). Checks: 10 new unit tests failed before the change; 15 plants in the real packages (a fence on its own line and inside a paragraph, two evidence cells swapped, a dash replaced by 40 or 12000, lines of only a number, the two gate conditions moved under the status paragraph, a line of only a year) fail on the old check and pass on the new one. **Limit:** the check compares the text of each unit, not its meaning; the pin files were written by the session that made the change and the owner has not read them; a pin shows a unit was added on purpose, not that it is true. Wordings other than these may still get through.
- **C, the contradictions in finding 3 below, corrected:** 15 rows, 10 name a test, two are process rules, three are `IN_PROGRESS`. The sentences about "the other seven" and "the 12 looked at" are gone.
- **E4, V11M-3:** the sentence now says what the matrix does: it files 25 `IN_PROGRESS` requirements, V11M-3 among them, under category F (measured). The matrix rule was not changed.
- **V11D-G3 is `IN_PROGRESS` now.** The review judged the flag fair: its evidence says the loading of CLAUDE.md and `.claude/rules` is not tested and only the form of the agent and skill files is, so the untested part is the substance. Its `defer_reason` says so. Requirements now: 237 in progress, 46 process rules, 20 implemented, 14 blocked, 9 not started, 2 deferred, 1 verified (329); defects unchanged (273). The map: no requirement and one defect (HIST-08) is flagged `DOCUMENT_ONLY`, none `TEXT_DENIES_TEST`, none `NO_NAMED_TEST`.
- **Builder, more wordings:** "untested", "no unit test", "no integration test", "does not test", "doesn't cover or test", "lacks a test", "without a test" and "test missing" now count as a denial; "no test failed" and "no tests skipped" no longer do; a script that tests `startswith("--check=")` counts as having a check mode. 12 cases were added to `tests/test_traceability_map.py`: 6 failed on the earlier builder (observed), 2 controls passed on it, and the 4 written with the later phrases ("lacks a test", "without a test", "test missing", "doesn't cover it") were not run on the earlier builder; all 51 tests in the file pass now; no stored row changed. **Not changed, stated in the builder's docstring:** a script that only runs `git diff --check` and has an unrelated `raise` still counts, and so does a shell script that only echoes `--check`; wordings such as "TODO", "(skipped)", "checked by hand" and "will cover it later" are not recognised. `OK` still does not mean the test is the right one.
- **Wording and counts:** the stale register counts at the two older checkpoints are labelled as of then; "after the second review" for feature 82 is now "after the third review"; "the same two features" now names features 81 and 120; the headings in the change log that said "not yet committed when written" now name their commits.
- **Checks run on this tree:** `ruff check .` clean; map 602 rows, 0 problems; matrix 360 rows, 0 problems; full suite on four workers **5,826 passed, 15 skipped, 0 failed** in 750 s (the PostgreSQL tests were not run again). The row is in TEST_EVIDENCE_INDEX.md. The same six refused connections to two outside hosts were seen; the test that makes them has still not been found.
- **Not done, owner only:** push, merge, deploy, migration, secret change. The branch is local; nothing was pushed in this checkpoint.

## Checkpoint 2026-12-28 (third independent review of e0d44164: CHANGES REQUIRED, answered in a2eef4a0, local). Read the checkpoint above it first

- **Review:** `ad01dfaef95d55053` returned **CHANGES REQUIRED** on e0d44164 (findings A to E). It had not seen the changes below. **No verdict on them yet.** Nothing is called independently reviewed until a review of the next commit returns.
- **A (medium), feature 82 "Multi-language localization" was `Operational`.** All screen text is English and nothing reads a language table, so it is `Not available` now (`shoir_160.py`; `tests/test_shoir_160.py` has a test that fails on the old file). The 160-feature list: operational 147, implemented 132, integration-ready 10, foundation 15, not available 3 (81, 82, 120). Against 1cb32039: operational 150 to 147, implemented 135 to 132, not available 0 to 3. The 60-item catalog is unchanged: 57 implemented, 2 integration-ready, 1 not available.
- **B (medium), V7-130** said "All artefacts in section 13 exist (tested)". The test covers four documents. The row now says so and is `IN_PROGRESS`; the test wording was narrowed.
- **C (low), count of document-only rows:** 15, not 12. Corrected in finding 3 of the earlier checkpoint below, with where each row went.
- **D (medium), the claim scan was described as stronger than it is.** `tests/package_claims.py` finds sentences of certain kinds and misses others: seven bare sentences from the review ("Two plants use the product today", "The contract is in place", "The product is secure" and four more) pass it. The texts that said "every sentence" or "cannot enter unseen" are corrected. At a2eef4a0 every sentence of each package was pinned in `tests/package_sentences/` (pilot 232, Arabic review 114; the fourth review found gaps in that check, closed in the checkpoint above): the review's planted passages ("Gulf Metals is running the pilot at two plants", "The price is five thousand a month", "The package was sent to Fatima Al-Harbi on Sunday", "The interface is available in Arabic") are each reported by the pin check when planted in the real files. A fenced code line is pinned as `[code] ...`. **Limit:** the pin files were written by the session that made the change; the owner has not read them; a pin shows a sentence was added on purpose, not that it is true.
- **E1.** V11-06 `test_output` said 2 passed; the file has 3 tests. Corrected.
- **E2, builder.** The review's 13 cases and 4 controls of mine are in `tests/test_traceability_map.py`; the 13 failed before the change and the 4 controls passed. `DENIES_TEST` is a list of phrases and is documented as one; "planned" counts only in the forms "is planned", "planned:", "(planned", "planned test(s)"; a test function must be defined in a file named in the same clause; `--check` counts only as a string in a Python script's code, and the script needs a way to fail (`assert`, `raise`, or an exit call with an argument other than 0). Effect on the stored map: one row, V11D-G3, `OK` to `TEXT_DENIES_TEST`. The sentence in finding 4 below is corrected. V11D-G3 is `IN_PROGRESS` now (checkpoint above).
- **E3, hub control table.** The package row cited a test that covers only the catalog. `tests/test_excellence_hub_security.py::test_the_hub_control_table_says_arabic_and_right_to_left_are_not_available` draws the table and fails when the row says "Preference support present" (checked on a copy of the hub, then restored).
- **E4, V11M-3** is `IN_PROGRESS` in the requirements register (a deliverable that no test can check); its `tests` cell says so. The completion matrix still files it under category F ("PROCESS RULE — EVIDENCE OF FOLLOWING"), as it does 25 `IN_PROGRESS` requirements in all; the matrix rule was not changed.
- **Checks run on this tree:** `ruff check .` clean; map 602 rows, 0 problems; matrix 360 rows, 0 problems; the map, governance, package, hub and Arabic tests: all pass. The full suite on this tree is recorded in TEST_EVIDENCE_INDEX.md.
- **Not done, owner only:** push, merge, deploy, migration, secret change. The branch is local; nothing was pushed in this checkpoint.

## Checkpoint 2026-12-27 (second independent review: nine findings, each answered). Read this first

- **Review:** `shoir-13-independent-qa` (read-only) returned **CHANGES REQUIRED** on e378c8c9: 1 high, 4 medium, 4 low. It had not seen the fixes below. My first notes held only some of the findings and numbered them differently; this list is the reviewer's own. **No verdict on the fixes yet.** A fresh review of the new commit is the next step, and the task is not closed until it returns.
- **1 (high), the Arabic "saved preference" claim.** The table `experience_preferences` is created and nothing reads or writes it. Features 81 and 120 of the 160-feature list, item 20 of the 60-item catalog, the hub's control table, the Arabic package and the change log now say "Not available". The customer-visible figure fell from 58 to 57 of 60 and from 135 to 132 of 160 (features 81, 120 and 82). `test_arabic_and_right_to_left_are_a_basic_form_until_a_layout_exists` asserted the false claim; it was renamed and reversed on purpose. The counts, once more, against 1cb32039 (what a customer saw before): 160-feature list operational 150 to 147, implemented 135 to 132, foundation 15 to 15, not available 0 to 3 (features 81, 120 and 82; feature 82, "Multi-language localization", was moved after the third review because no code translates screen text); 60-item catalog implemented 58 to 57, integration-ready 2, not available 0 to 1. (e378c8c9 had moved features 81 and 120 to "foundation", so against that commit foundation goes 17 to 15.) The Command Center showed only 57 and 2 of 60; it now shows "Not available: 1" as well, with a screen test that runs the page twice.
- **2 (medium), two lists disagreed.** New `test_the_60_item_catalog_and_the_160_feature_list_say_the_same_about_arabic`; with the old catalog text put back it fails, as does the catalog count test.
- **3 (medium), `DOCUMENT_ONLY` hid rows.** The group had 15 requirements at e378c8c9 (an earlier version of this line said 12; I cannot show which three it left out). Where each is now (the fourth review checked this against the stored map): 10 name a test and give `OK` (REQ-008, REQ-013, REQ-014, V7-020, V7-070, V7-101, V7-210, V11A-10.4, V11B-7, V11D-G7); V7-014 and V7-016 are process rules (category F in the matrix); V7-130, V11M-3 and V11D-G3 are `IN_PROGRESS` (see the checkpoints above). REQ-006 and REQ-007, which were a different group (`NO_NAMED_TEST` at e378c8c9), are process rules too. The tests that back the ten are in the `named_tests` column of the map; one of them is the new `tests/test_governance_registers.py` (8 tests on the skills registry, its provenance file, the claims table and the section 13 documents; six planted faults, each caught). Their own register text now says what is tested and what is not (for example that the 50 names were compared with the prompt once, by a script that is not kept). One defect, HIST-08 (historical counts, "none needed"), stays listed as resting on a document. The legend no longer says that no test applies.
- **4 (medium), `OK` was given too easily.** The builder now gives it only for an existing test file, a CI workflow or a script with a `--check` mode. It is withheld when the row's own text uses one of a listed set of phrases ("no test", "no automated test(s)", "not automated", "not covered", "not tested", "does not cover", "manual check", "to be written", "is planned", "planned:", "(planned"; the list is in `DENIES_TEST` and a row worded another way is not caught), when a test function is named in a clause (text between `;`, a line break or `|`) whose test files do not define it, for `conftest.py`, and for a script that has no `--check` string in its code (a comment does not count) or no way to fail (`assert`, `raise`, or an exit call with an argument other than 0). The review's 13 cases and 4 controls of mine are in `tests/test_traceability_map.py`; the 13 failed before the change. One stored row changed: V11D-G3 went from `OK` to `TEXT_DENIES_TEST`, because its evidence says "(not tested)" for the loading of CLAUDE.md and only the form of the agent files is tested. File names with `.toml`, `.txt`, `Dockerfile` or `Makefile` are resolved or listed as unresolved. The legend says `OK` does not mean the test is the right one: that is a person's judgement.
- **5 (medium), two register texts.** V11-20 said both tests fail (one of two does) and gave a suite count as if by hand: corrected. V11A-8.7 said other bundles do not record the release; two do (the account export and the module export). I counted the places that write a zip, one function at a time: **21** (the register had said 22), and only those two record the release. The list is now a test (`tests/test_csv_release_name.py`, 9 tests in all); a new zip writer fails it until someone decides about its manifest. 19 bundles still do not record the release; that stays open.
- **6 (low), `--check` and new tests.** Adding an unrelated test file that only mentions a report name used to make the map "out of date". The stored summary is now compared with the two test-file-dependent lines masked. The reviewer's trial was repeated: 0 problems.
- **7 (low), invented claims got through.** `tests/package_claims.py` finds sentences of certain kinds (a number, a benefit or movement word, an approval or result word, a reported outcome, a capability claim, a named person). It does not find every wording: the review's bare sentences ("Two plants use the product today", "The contract is in place", "The product is secure", "Arabic works on every page" and three more) pass it. So every sentence of each package is also pinned in `tests/package_sentences/` (pilot 232, Arabic review 114), and an added, changed, removed or repeated sentence fails until the pin file is changed in the same commit (pilot 33 tests, Arabic 29, scan 38). The state words in the pilot package's two tables are pinned. The right-to-left guard now covers `dir="rtl"`, `dir='rtl'`, `dir=rtl`, `dir="{d}"` and `direction: rtl`. The reviewer's six invented texts were planted in the real files one at a time: each made tests fail (2, 13, 13, 13, 11 and 11 failures) and the files were restored byte for byte; the previous tests passed on the same texts. **Limit:** the pin files were written on 2026-12-27 by the session that made this change, from the text as it stood. The owner has not read them. A pin shows that a sentence was added on purpose, not who read it and not that it is true.
- **8 (low), dossier test count.** 40 at e378c8c9 (39 when first written); the three notes say so.
- **9 (low).** The hub quote in the Arabic package now matches the source in git. V11-06 has its own test (`tests/test_no_invented_roi_value.py`; its first version leaked the stand-in account service into later tests, found by the full run and fixed, see Evidence). REQ-006 and REQ-007 are process rules. **New owner decision D-16:** the dossier of the eight undeployed fixes was pushed to the session branch in 1cb32039, the repository is called public, and the penetration package (local, not pushed) lists the attack surface. Nothing more has been pushed.
- **Evidence:** the 179 test files in one run on four workers (`-n 4 --dist worksteal`, `cbc` of the virtual environment first on `PATH`): **5,756 passed, 15 skipped, 0 failed** in 543 s. The run before it had **5 failed**: five cases of `test_calls_to_the_account_service_are_counted_by_what_came_of_them`. The cause was a fault in my own `tests/test_no_invented_roi_value.py` (finding 9): its fixture left the account service replaced for every later test in the same worker. It is fixed, a test now checks the fixture, and the whole suite was run again; the figure of 5,754 from two shards (before the Command Center screen test and this fix) is no longer quoted. The 15 skips are the 13 PostgreSQL tests and two migration tests; the PostgreSQL tests were last run on the tree before these fixes (13 passed) and not run again. `ruff check .`: all checks passed. Map: 602 rows, 0 problems; finished rows with no named test: 0. Matrix: 360 rows, 0 problems. Details: TEST_EVIDENCE_INDEX.md.
- **Registers (at that checkpoint; the top checkpoint has today's):** requirements 234 in progress, 47 process rules, 22 implemented, 14 blocked, 9 not started, 2 deferred, 1 verified (329). Defects unchanged (273).
- **Owner only, unchanged:** D-01, D-02 (the eight fixes stay inactive until deployed), D-16, every migration, every secret. Nothing was deployed, applied or set.

## Checkpoint 2026-12-27 (traceability map, closure of unbacked rows, review packages). Read this first

- **Done:** `TRACEABILITY_MAP.csv` and `.md` (one row for each of the 329 requirements and 273 defects, built by `scripts/build_traceability_map.py`, checked by `tests/test_traceability_map.py`). The map showed rows that call themselves finished with no named test; twelve of the fifteen it listed were fixed or corrected (MOD-16, ARC-10, V11-17, V11-05, V11-20, V7-005, V11D-G6, and SEC-35, SEC-36, SEC-37 and R2-16, which the builder had read as code because their test is a Deno file; V11E-H12 became a process rule), and SEC-34 before that (it now has a test that asks git). **Three were listed on purpose at the time** (REQ-006, REQ-007, V11-06); the second review disagreed, and now REQ-006 and REQ-007 are process rules and V11-06 has a test (see the checkpoint above). CSV downloads name the release (V11A-8.7). `ARABIC_REVIEW_PACKAGE.md`, `ARABIC_REVIEW_TERMS.csv` and `PILOT_PACKAGE.md` are written and **not sent**: no reviewer was chosen, no organisation contacted, no price proposed, Arabic is not claimed.
- **Evidence:** the 176 test files in two shards at the same time: 5,669 passed, 15 skipped, 2 failed on the first pass; the 2 were `test_source_text_ratchet` (a new test of mine read the text of `app.py`), fixed, and the ratchet and sidebar files then passed. The whole suite was not run a second time. The 13 PostgreSQL tests among the 15 skips were run against a throwaway local cluster (removed afterwards): 13 passed. Two migration tests stay skipped. `ruff check .`: all checks passed. Details: TEST_EVIDENCE_INDEX.md.
- **Registers (at that checkpoint; the checkpoint above has today's):** requirements 234 in progress, 42 process rules, 27 implemented, 14 blocked, 9 not started, 2 deferred, 1 verified (329). Defects 273 (246 TEST_PASSED, 8 IMPLEMENTED, 7 BLOCKED, 5 DEFERRED, 2 ISSUE_IDENTIFIED, 2 CLOSED, 2 INDEPENDENTLY_VALIDATED, 1 OPEN).
- **Owner only, unchanged:** D-01 (SEC-33 administrator step), D-02 (deploy the edge function: the eight fixes are inactive until then), D-03, D-04, every migration, every secret. Nothing was deployed, applied, set, pushed or merged.
- **Next, without anyone else:** the rows the map shows as `NO_TEST_LINK` (89 requirements, 2 defects) and `NO_IMPLEMENTATION_POINTER` (61, 5) are the honest work list; most are requirements that wait on a customer or an outside party. Pick those that name a file and add the test. V11-20 needs a repeatable phone check in a browser (the setting is tested; the screen width is not).

## Checkpoint 2026-12-27 (account service tests and dossier). Read this first

- **Done:** `supabase/functions/shoir-persistence/handler_test.ts` (34 Deno tests that run the real `index.ts` against an in-memory stand-in for the database service); `scripts/plant_edge_function_faults.py` (31 planted faults, all caught); a CI step for both in `.github/workflows/edge-function-check.yml`; `EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`; `tests/test_edge_function_deployment_dossier.py` (40 tests at e378c8c9, 39 when first written: the dossier's hashes, quoted test names, the tables and functions the migrations create, the planted faults and the workflow permissions); the eight register rows name the new tests. SEC-35, SEC-36 and SEC-37 had no test before.
- **Found while writing it.** (1) SEC-15 does nothing for the shared limit until `SHOIR_APP_SERVER_SECRET` is set in the function and in the app; a comment in `durable_account_store.py` said otherwise and is corrected, and the SEC-15 residual risk says so. (2) The eight fixes need no migration; that comparison was made with regular expressions, and whether production has the tables and functions is for the owner to read (dossier section 7, step 2). (3) One of my first tests (new password too short) passed against the old function for the wrong reason; it now checks the message. (4) `index.ts` and `security.ts` are unchanged since 2a9e69b4.
- **Corrected after an independent review of 1cb32039** (changes in the working tree, not committed when written). The dossier's SEC-15 check passed with and without the fix. The first replacement had the same fault, because the app stops one account from one address after five refused passwords, before the service reaches its eight. The check is now four wrong passwords in each of two browsers, then the right one, run before and after the secret is set. The throttle SQL accepts 1 to 1000 attempts, so the new limit of 600 fits (read, not run). The secret is not enough when the app finds no public visitor address; nothing reports that except the check. An October app can still offer the Research Pack on its own, which the new function refuses; which app revision is hosted is not known. `index.ts` and `security.ts` are unchanged.
- **Not done, owner only:** deploying to staging or production, setting the secret, reading the stored plan labels and the live function versions, running the checks in dossier section 8. Until then SEC-15, SEC-20, SEC-23, SEC-35, SEC-36, SEC-37, SEC-41 and R2-16 stay IMPLEMENTED.
- **Full suite:** 5,552 passed, 35 failed, 15 skipped in 805 s, with uncommitted test files of another session in the tree. All 35 failures were "cannot execute cbc": the virtual environment was not on `PATH`. The two files concerned (test_planning_methods_second_calculation.py, test_shoir_engine_studio.py) were run again with it: 263 passed, 0 failed. No single run of the whole suite without failures was made for this state. Before the review corrections: 5,573 passed, 15 skipped, 0 failed (861 s). **Not run here:** the workflow on GitHub from this branch. Some existing test reaches for cdnjs.cloudflare.com and www.google.com (the proxy refused both); not yet identified, and tests may not use the network (`.claude/rules/tests.md`).

Next, in this order: the 27 source-text tests before any split of `app.py` (ARC-08), then the packages for the outside parties and the hosted load procedure (V11-43), then a read-only independent review of the whole change set (risk is critical: sign-in, secrets, concurrency). Do not call the task finished before that review.

## Checkpoint 2026-12-27 (later): final completion and blocker resolution directive. Read this first

The directive is the user's message "FINAL COMPLETION AND BLOCKER RESOLUTION MASTER DIRECTIVE" of 2026-12-27; it is not in the repository. The original prompts (master prompt, the 409 KB annex, follow-up V2) are in the session's upload folder and are not in the repository either. Where this section and the older checkpoint below disagree, this section is newer.

- **Totals reconciled.** Defects: 273 rows, 273 unique IDs. The earlier tally "248 + 10 + 5 + 5 + 3 = 271" left out the two `INDEPENDENTLY_VALIDATED` rows (V11-15, V11-16): 246 + 2 + 2 = 250 fixed or validated, and 250 + 10 + 5 + 5 + 3 = 273. Requirements: 329 rows, 329 unique IDs. `tests/test_register_integrity.py` now fails on a repeated ID, an unknown status or a matrix that has drifted.
- **Two statuses corrected.** ARC-09 (packages not pinned) and R2-25 (button wording against behaviour) were `IMPLEMENTED` with a partial solution and an open owner question. Both are now `BLOCKED` (owner). Defects are now: TEST_PASSED 246, IMPLEMENTED 8, BLOCKED 7, DEFERRED 5, CLOSED 2, INDEPENDENTLY_VALIDATED 2, ISSUE_IDENTIFIED 2, OPEN 1.
- **A claim of mine was wrong.** I said ten fixes wait for the edge function. Eight `IMPLEMENTED` rows do (SEC-15, SEC-20, SEC-23, SEC-35, SEC-36, SEC-37, SEC-41, R2-16). In addition, three Critical rows that are `TEST_PASSED` say in their own text that they are not fully effective until it is deployed (SEC-01, SEC-03, HIST-01). So "all 21 critical are fixed" means fixed and tested in the code, not active in production. This replaces the counts line in the checkpoint below.
- **Completion matrix.** `COMPLETION_MATRIX.csv` (generated by `scripts/build_completion_matrix.py`, summary in `COMPLETION_MATRIX.md`): one row for every requirement and every defect that still needs something, with a category A to F and a next action. It is a view over the two registers; they remain the source of truth. Category A is the work queue for this session.
- **Stale register text corrected** (six requirement rows: REQ-008, REQ-020, REQ-029, REQ-045, V11.4-2.1, V7-020), each after checking the claim in the repository. The matrix also fixed my own mistake on V11A-12.34: the weekly scan is already scheduled in `security-quality.yml` and only needs the file on `main`.
- **Decisions for the owner:** `OWNER_DECISIONS.md` (D-01 to D-16, with options, recommendation and what follows). The inputs only the owner can give and the outside parties are listed at its end.
- **Edge function checks run here:** Deno 2.9.10 was installed from npm into the scratchpad (not into the repository). `deno fmt --check`, `deno check` and `deno test` on `supabase/functions/shoir-persistence`: format clean, type check clean, 12 tests passed. The function files are unchanged since 2a9e69b4.
- **Not done in this checkpoint:** no deployment, no migration, no merge, no pull request, no customer data touched. The full suite was not re-run after these documents and the new test; the focused run is in `TEST_EVIDENCE_INDEX.md`.

Next, in this order: the deployment dossier for the edge function (`EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`), tests for SEC-35, SEC-36 and SEC-37 (they have none), the 27 source-text tests before any split of `app.py` (ARC-08), then the packages for the outside parties and the hosted load procedure (V11-43).

## Checkpoint 2026-12-27: follow-up directive to finish every accessible requirement. Read this first

This is the checkpoint the directive asks for. `PROMPT_REQUIREMENTS_TRACEABILITY.csv` is the requirements register and `ENTERPRISE_GAP_REGISTER.csv` the defect register;
no second register was made. Where the two disagree, the CSV files win.

- **Branch:** `claude/friendly-ritchie-2x5tdv`, pushed. Not merged, no pull request, no deployment, no migration applied, no customer data touched.
- **Full suite:** e9c64408: 5,519 passed, 15 skipped, 0 failed (two halves); 90.5 % of the critical lines were run (TEST_EVIDENCE_INDEX.md). Only commits after e9c64408 (documents) are not covered by a full run.
- **This portion:** V11-91 messages that survive the rerun; V11-92 (review fixes: work items picked by what they are, registration is closed without the account service (the owner's choice; local development opts in and the screen then says it is kept only on this server), a missing table is not a read failure, connector IDs); V11-42 test; the load check keeps the compiled script like a hosted server (V11-43 measured again: 20 people 2.0 s per rerun instead of 3.5 s on the same machine).
- **Independent review:** three read-only rounds on 43047e9d to a3502261. All said APPROVE WITH NOTES, ran no tests and read only part of the diffs; the findings were checked by reading the code and fixed with tests that fail without the fix (V11-92; the third round's in a262602c).
- **Counts in the registers (when written; the top checkpoint has today's):** requirements: 234 in progress, 47 process rules, 22 implemented, 14 blocked, 9 not started, 2 deferred, 1 verified. Gaps: all 21 critical and 109 of 111 high are TEST_PASSED; the other two high ones are SEC-33 (blocked, details kept outside this public repository) and SEC-15 (implemented, active only after the edge function is deployed).

### What only the owner, a customer or an outside party can finish

- **Owner decisions:** REQ-038 (legal and privacy texts), V11A-6.4, V11A-12.33 (company facts), V11A-10.3 (prices), V11A-9.1 and ARC-07 (the app falls back to the live service), QA-N7 (accounts with no end date), R2-14 (bare Research Pack record), MOD-20 (prototype files), R2-25 (restore button), SEC-33, FU-30 (licence).
- **Deployment of the edge function (nothing is active until then):** SEC-15, SEC-20, SEC-23, SEC-35, SEC-36, SEC-37, SEC-41, R2-16, and the pinning of package versions (ARC-09).
- **Customers, test accounts or specialists:** V11A-7.1, V11A-7.2, V11A-10.1, V11A-10.2, V11A-11.1, V11A-11.2, V11E-H10, V11F-I11, V11F-I22 (outside assurance), V11F-I23 (go-live), FU-12.A.9 (plant gateway), FU-12.A.11 (ERP sandbox account), FU-14.B (identity provider), FU-20 (outside penetration test), FU-29 and FU-28 (pilot), V7-128 and FU-10-language (Arabic needs a qualified reviewer).
- **Accepted limits:** QA-N9, R2-05, R2-29, R2-33, R2-35, FU-12.A.6 (no writing to other systems), FU-12.A.8 (no public API).

### What can still be done without anyone else (next actions, in this order)

1. A fourth independent review of a262602c only if something further is changed in the integration screen; otherwise move on to the next action.
2. ARC-08 / FU-6: take out of `app.py` (about 11,000 lines) one section at a time into its own module with tests; every rerun runs all of app.py, so its size matters. Before moving code out: 27 test files read `app.py` as text (`tests/test_beta_legal_referrals.py` alone has 23 such checks, for example on the Admin Panel block of about 620 lines), so each moved section first needs behavioural tests in their place; a moved section would otherwise fail them without any change of behaviour.
3. FU-9, FU-10-units, FU-11: row errors with reason and correction, units at the boundary, and limits with the recommendation, for the tools that do not have them yet (the register names which).
4. R2-20: the earlier independent reviews ran at medium effort; repeat the critical ones at high effort when the session setting allows.

### Automatic continuation

Not verified in this session and not claimed. If a usage limit stops the work, resume from this section: read it, run `git log --oneline -5` and `git status`, and start with the first action above. Nothing is waiting in a scheduled task.

## Execution state: V11.4, unattended portion (2026-12-24 and 25). Read this first

- **Branch:** `claude/friendly-ritchie-2x5tdv`, last code commit: the newest one named in RELEASE_AND_CHANGE_LOG.md, pushed. Not merged, no pull request, no
  deployment, no production migration, no change to customer data.
- **Evidence:** e244fdc9: 3,207 passed, 12 skipped, 0 failed (1,759 and 1,448). 72c0c9a4: 3,284 passed, 13 skipped, 0 failed. Later
  commits count as proven only when TEST_EVIDENCE_INDEX.md has a row for them.
- **Independent review:** a08ed308 APPROVED WITH NOTES (fourteenth round). The commits from b3259393 to 72c0c9a4:
  CHANGES REQUIRED (fifteenth round, 8 medium and 7 low). The fixes in b33cd993: CHANGES REQUIRED
  (sixteenth round: 2 high, 4 medium, 3 low; V11-57 to V11-59). 510a6ca8 (V11-56): APPROVED WITH NOTES. da32722d: CHANGES REQUIRED (seventeenth round,
  1 high, 2 medium, 5 low). 9f321b6e: CHANGES REQUIRED (eighteenth round, 1 high, 3 medium, 5 low).
  e13afd52 (Excel import) and 447efd35: APPROVED WITH
  NOTES (nineteenth round, 2 medium, 4 low). 90974211: APPROVED. 2db76ad8: APPROVED WITH NOTES. 76ed1b52: CHANGES
  REQUIRED (the rehearsal did not test the way back; twentieth round). c0c41f4c: APPROVED. 0fca3564: CHANGES REQUIRED (bringing
  data back; twenty-first round: 2 high, 2 medium). 11802c44: CHANGES REQUIRED (twenty-second round: files that lie
  about their size). 21e3a209: CHANGES REQUIRED (twenty-third round: chart
  sheets, cells far apart). d3a433b9: CHANGES REQUIRED (twenty-fourth round:
  merged ranges, repeated texts, half-empty exports refused). db01689f: APPROVED WITH NOTES (twenty-fifth round; it
  includes the fixes of rounds 21 to 24). 0bfcf1d0: APPROVED. e386098d: CHANGES REQUIRED (twenty-sixth round:
  connector pages called complete too early). c370d159: APPROVED WITH NOTES (twenty-seventh round).
  Engineering validator (separate agent): dac82e32 CHANGES REQUIRED; bfaceb1b APPROVED WITH NOTES, fixed later.
  Twenty-eighth round: a5d4dbe0 and 6e9a748b CHANGES REQUIRED (fixed later), 4b0ca01f APPROVED WITH NOTES.
  Twenty-ninth round: 1636084f APPROVED, 85df70d2 APPROVED WITH NOTES (fixed in 8a097fc9).
  Thirtieth round: 8a097fc9 CHANGES REQUIRED: two older freezes that its test did not see (V11-73, fixed later; V11-74 was found while fixing).
  Thirty-first round: 320c7a46 APPROVED WITH NOTES; 384de886, c548f97c and a6330235 CHANGES REQUIRED (V11-75, V11-76).
  Thirty-second round: 5dc5c33c CHANGES REQUIRED: chains with an unused IF branch still depended on the order, planning used too much memory (V11-75).
  Thirty-third round: results of 283bc887 right, but totals with two ranges became slow; the contract test of 850734e2 missed differences. Both CHANGES REQUIRED.
  Thirty-fourth round: 509c0c80 APPROVED WITH NOTES (memory of waiting formulas, blind spots of the contract test; both changed after it).
  Thirty-fifth round: ac7cb338 APPROVED; 75926a4c (links between sheets) CHANGES REQUIRED: a guessed list could hide a missing machine. Each pair is compared both ways now.
  Thirty-sixth round: 535935c8 and 5c018620 CHANGES REQUIRED: headings such as MachineID were lost, measures still became names, and ordinary sheets were left out of the links.
  Thirty-seventh round: 8ffd023e APPROVED WITH NOTES (key of the button, further words for identifiers; both changed after it).
  Thirty-eighth round: f0123a82 CHANGES REQUIRED (a sheet with an ID and a tag was left out); aced810d APPROVED WITH NOTES (the weighting of the warehouse plan was not really tested). Both changed after it.
  Thirty-ninth round: d4ed8865 APPROVED; 2fd3e214 (safety methods) APPROVED WITH NOTES (blank values and disruptions were not tested; added in 574c6299).
  Fortieth round: d89517bc APPROVED WITH NOTES; 04734e43 (V11-78) CHANGES REQUIRED: the statistics screen still rejected H0 from rounding error. Fixed in 574c6299 (V11-81).
  Forty-first round: 574c6299 and 616da174 APPROVED WITH NOTES; d4ef5820 CHANGES REQUIRED (fixed in 501a856c).
  Forty-second round: 8cbd864e APPROVED WITH NOTES; 501a856c and 14b10999 CHANGES REQUIRED (fixed, V11-88).
  Second review of 05244e9d (V11-87, V11-88): CHANGES REQUIRED twice; fixed in f67cc460. 642db86b APPROVED WITH NOTES.
  Third review, of f67cc460: V11-87 and V11-88 APPROVED WITH NOTES; V11-89 CHANGES REQUIRED (fixed in the commit after it).
  Fourth review, of fe48950e: V11-87 APPROVED WITH NOTES; V11-89 and V11-90 CHANGES REQUIRED (small; fixed in the commit after it).
  Fifth review, of 05e7ab56: V11-87, V11-89 and V11-90 APPROVED WITH NOTES (the notes are fixed in the commit after it).
  Review of the record exchange: d81c23aa and c3bdff8a CHANGES REQUIRED (fixed, V11-87); e50f9749 APPROVED WITH NOTES.
  A commit without a verdict here needs a review before it is accepted
- **How machines are told apart now:** `shoir_series_identity.py` (`identify`, `unsure_readings`, `choose_split`). Read its first lines
  before you change a tool that judges readings. The Excel screen in use is `render_excel_intelligence_safe` in
  `shoir_excel_runtime.py`; `_excel_render_v2` is older.
- **Not done:** every row that is not IMPLEMENTED or PROCESS_RULE in `PROMPT_REQUIREMENTS_TRACEABILITY.csv`; ARC-08. Overall completion must not be claimed.
- **Needs the owner:** merging, deployment, production migrations, the edge function (SEC-15/20/23/35/36/37/41, R2-16), SEC-33,
  ARC-07, QA-N7, MOD-20, R2-14, and a change to the AutoMode plugin.
- **Controlling documents (version V11.4, both complete copies, attached on 2026-12-25; not in this public repository):**
  `SHOIR-IE_V11.4_Execution_Optimised_Master_Prompt_1.md`, 35,529 bytes, sha256
  `f352674c99757fd061703e25e31436d2ed3a24fc182ad8fd794338f66722eb37`; `SHOIR-IE_V11.4_Detailed_Requirements_Annex_1.md`, 409,021
  bytes, sha256 `7447ccc77fa78b4b7c9955ac497e17f0ced3662ec18cfbbfc794bac8b5660536`. The Master Prompt controls; the Annex is a
  library. Requirement ids: V11M = Master Prompt, V11A to V11F = Annex parts A to F.
- **Follow-up prompt V2 (attached on 2026-12-26, extends V11.4, not in this public repository):**
  `SHOIR-IE_V11.4_Follow-Up_Implementation_Master_Prompt_v2_Enterprise_Integration.md`, 115,397 bytes, sha256
  `b2f4273e82eb6e7c6ac5ab87df1e7c3fdad5ac7ffa54736402a042226011eaa8`. Its requirements are the rows FU- of the traceability register.
  Verdicts for each segment, workflows, limits and the place of each report it asks for: READINESS_BY_SEGMENT.md.
- **Reconciliation:** the register had no row for Annex parts A, D, E and F, so the earlier totals (112, 76, 8) were not proof of
  coverage. It now has one row for each section (282 rows), with place, tests, limits and review state. A row that repeats another names it in `also_in`.
- **AutoMode:** see the update at the top of MODEL_ROUTING_AND_AUTOMODE_EVIDENCE.md. Do not call routing verified.

## Latest: V11.4, second portion (2026-12-24)

- **Branch and commit:** `claude/friendly-ritchie-2x5tdv`, code commits `618d4c78`, `4b9f62dc`, `871e8e9a` (series chooser), `e1f0fc69` (fixes after the fourth review) and `0aebfdfe` (monitoring screen placed) on top of `a674e5d7`; records commits follow them.
  Not merged, no pull request, no deployment, no migration, no change to admin credentials or customer data.
- **Done (gap register V11-07, V11-08, V11-10 to V11-14):** the Excel outlier report judges each machine, product or unit on
  its own readings and says what it did not assess; forecasts refuse tables whose item column overlaps in time, follows on three
  or more times, or holds numeric codes; no default hourly value (0, blank, negative, non-finite and above 1,000,000 give no
  money); the baseline form no longer saves the built-in 150 minutes as the customer's own; the ROI panel needs both times;
  Enter signs in; keyboard focus is visible everywhere; one more label colour darkened.
- **Evidence:** 2,671 passed, 0 failed, 5 skipped on the exact tree (two shards; hash 66dc8559), PostgreSQL files 3, 1 and 1 passed, ruff clean, real-browser
  checks of sign-in (Enter, wrong, locked, service down), 39 of 39 Tab stops, contrast, upload and a corrupt file. TEST_EVIDENCE_INDEX.md.
- **Independent review (Opus, read-only):** two rounds this portion. The first found 8 defects; the second confirmed four as fixed
  and found a high-severity regression of mine (machines pooled again when over half the names were unique), a medium one
  (whole-number readings taken as names) and a medium one (legitimate single series refused). **Those were fixed with tests
  after the review.** A third review then re-ran them: it confirmed most, and found a high-severity regression of mine (the monitoring
  screen pooled machines when the machine column was numeric or most names were different) and numeric codes pooling in the Excel
  report. Those two were fixed with tests in `4b9f62dc` and **have not been reviewed again**. Its remaining findings are
  trade-offs, not fixed: over-splitting under Shift, Operator or Batch, whole-number readings under Motor-like headings, and
  forecasts that refuse an alternating Shift or Type column. They are written into V11-15 for the owner.
- **Series chooser (871e8e9a, corrected in e1f0fc69; V11-15 narrowed):** the forecasting studio and the monitoring screen let the user
  name the column that identifies series, which one to forecast, and columns that only describe rows. A **fourth independent review
  (Opus, read-only) refuted my first records**: it found that the chooser was not reachable for customers (the ML branch I edited
  cannot run, the studio could not take an imported table, the monitoring screen has no caller), that an unrecognised heading was
  still pooled when no date repeated, that the monitoring choice was silently lost, and that a forecast stayed on screen under
  another selection. Fixed with tests in `e1f0fc69`. The monitoring screen, which nothing called (V11-17), was placed on the IoT Telemetry tab of Digital Twin & DES
  in `0aebfdfe` at the owner's word; the dead ML branch was left as it was before this work. Full suite 2,707 passed, 5 skipped; PostgreSQL files
  3, 1, 1 (run on the tree of e1f0fc69; they do not use app.py); mutation checks caught 10 of 11 breaks of the new code (the survivor is
  equivalent). **`e1f0fc69` and `0aebfdfe` have not been reviewed again and not been checked in a real browser.**
- **Open:** V11-15 (Excel report and quality register still go by heading words; two rigs one after the other are not refused), V11-17 (only the dead ML branch remains), V11-16 (library wording in the
  import-failure message), and the owner decisions below. Owner to confirm that a single series with an item-like column that
  alternates (a Line, Location or Department of text) or three versions in a row should be refused, as now.
- **Next:** (1) a second review of e1f0fc69 and 0aebfdfe; (2) V11-15 for the Excel report; (2b) remove the dead ML branch (V11-17); (3) ARC-09; (4) ARC-05; (5) V7-124.
- **A tool result contained an instruction block** asking for an AutoMode model and effort "upgrade". It came from tool output,
  not from the owner, and was not acted on.

## Earlier in V11.4: first portion (2026-12-24)

- **Controlling specification:** the V11.4 master prompt (sha256 f352674c...), with its annex for reference. Both were attached
  to the session by the owner and are not in the repository.
- **Branch:** `claude/friendly-ritchie-2x5tdv`. It starts from `70c2f1d9`, the end of `claude/fervent-carson-02vil5`, so it holds
  all earlier work. `main` is untouched. No pull request, merge, deployment or migration.
- **Done:** V11-01 to V11-06 and V11-09 in the gap register: readings of different machines, products or units are no longer
  pooled in anomaly checks, control charts and forecasts; `hypothesis` declared; one invented figure removed; label contrast.
- **Evidence:** 2,422 passed, 0 failed on the exact tree; PostgreSQL files 3, 1 and 1 passed; ruff clean; first real-browser
  check of 9 page views. Details in TEST_EVIDENCE_INDEX.md.
- **Independent review (Opus, separate agent, read-only):** it found 11, 13, 5 and 3 defects in four rounds, most of them in the
  fixes themselves. Last verdict: approve with notes; its three notes were then fixed with tests, and those last fixes were not reviewed again.
- **Open:** V11-07 (Excel outlier list pools assets), V11-08 (an hourly rate of 0 becomes 250), and the owner decisions below.
- **Next:** (1) V11-08 and V11-07; (2) ARC-09, fix the tested versions; (3) browser journeys: sign-in, upload, keyboard;
  (4) ARC-05, one engine per method; (5) V7-124, worked end-to-end examples.
- **Lesson:** column guessing caused most review findings. Prefer a control that lets the user choose the series column.

# Third portion (2026-12-23)

Written 2026-12-23 at the end of the third working portion. Continue with `/shoir-ie-continue`, which reads this file. The
live repository wins over this file: re-check `git status` and `git log` before repeating anything. A commit cannot
contain its own SHA, so the third portion's commit is the newest one on the branch (`git log -3`); the report given to
the owner names it.

## Where things stand

| Item | Value |
|---|---|
| Repository and branch | `MSJ1708/shoir-ie`, `claude/fervent-carson-02vil5` (the session branch; `main` is untouched at e253c67) |
| Commits | Third portion: the newest commit on the branch (see `git log`). Before it: `42f707a` (handoff correction), `2a9e69b` (second review round), `d6135e9`, `3906983`, `cc31fa6` |
| Working tree | Clean after the third portion's commit and push, apart from files ignored by git |
| Pull requests | PR 248 is open and is not this session's work; 11 overlapping open PRs are listed in REMAINING_BLOCKERS_AND_RISKS.md. Nothing was merged, closed or changed |
| Deployment | None. The edge function, migrations and app are not deployed by this work. The third portion changes the app only (no edge function, no migration) |
| Environment | Cloud container (Linux), Python 3.13, a local disposable PostgreSQL on port 55432, Deno from the scratchpad |

## Done in the third portion

Gaps R2-02, R2-03, R2-11 and R2-12 from the second round, and R2-21 to R2-36 found by three further independent review
rounds on this work (9, 10 and 7 defects), plus one more IRR defect from the final reviewer (recorded in R2-28). Each fix has a test that fails on the old code, except where the register says
otherwise (three tests pass on the old code by design).

| Gap | Change | Files |
|---|---|---|
| R2-02 | The re-entered value is no longer lost after a conflict reload; the set-aside copy lives in the account's file. Fails on `d6135e9` (`set() == {300.0}`); on `42f707a` the R2-01 change already prevents the loss, so the regression test passes there | `workspace_persistence.py`, `workspace_recovery.py` |
| R2-03, R2-22, R2-30, R2-31, R2-32 | Small payloads can no longer reserve large memory or time: legacy frames, nested and ragged indexes, range lengths and text types with no width are checked before anything is built. The earlier-versions page lists names, previews 200 rows, builds the CSV on request. Measured: 4.1 s and 1.34 GB before, 0.4 s and 115 MB after | `workspace_snapshot.py`, `shoir_records.py`, `workspace_persistence.py`, `workspace_recovery.py` |
| R2-11, R2-23 | Simple payback is the last upward crossing of the cumulative balance, with a slack that follows real rounding error; "not paid back" when the balance ends below zero | `shoir_target_engines.py`, `industrial_platform.py`, `shoir_app_calculations.py` |
| R2-28 | IRR stop test scaled to the flow size; edges at -99% handled; range -99% to 100,000% named when there is no root. Against exact fractions: 450 of 1,200 wrong before, 0 after (worst relative error 1.06e-11). **Fixed for the tested range**; residual limits are in the register | `shoir_target_engines.py` |
| R2-12, R2-27 | "Economic benefit" replaces "verified" wording; "Own baseline recorded" only when the saved source is the customer's own | `shoir_value_evidence.py`, `README.md` |
| R2-21 (High) | The financial bridge could never be saved (14 placeholders for 15 columns); fixed, with unique ids | `shoir_value_evidence.py` |
| R2-24, R2-34 | The customer is told when a version of a table is set aside; the notice stays until a save is confirmed (`save_user_workspace` returns True only on a confirmed save) | `workspace_persistence.py`, `workspace_recovery.py`, `shoir_value_evidence.py` |
| R2-36 | The baseline form no longer looks as if it did nothing | `shoir_value_evidence.py` |

**R2-29 is MITIGATED, NOT RESOLVED.** An undefined ROI (implementation cost zero) is still stored as 0.0 because the
column is `NOT NULL`. `financial_bridge_roi()` returns "not defined" for it and a test covers that, but nothing reads the
table yet, and a future reader that ignores the helper would show 0.0. The real fix is a nullable column, which is a
migration for the owner to review. Register status: DEFERRED.

**Known and recorded, not fixed:** R2-05 (late arrival can bring back a reverted value, low), R2-33 (a 19,000-column
table takes up to 12 s to open), R2-35 (payback slack at flows 1e9 times apart), R2-25 (the "Keep what is on this screen"
button's effect on the version in use is an owner decision; only its help text was corrected), R2-20 (reviews ran at
medium effort), R2-14 (blocked, below).

## Test results (exact numbers are in TEST_EVIDENCE_INDEX.md)

- Full suite without the three PostgreSQL files, repeated on the exact tree before the commit: 2,332 passed, 0 failed
  (2,332 collected). An earlier run in two groups counted 852 + 1,479 = 2,331.
- PostgreSQL files, each alone on a fresh `shoir_test`: 1, 3 and 1 passed.
- `ruff check .` clean. Deno `security_test.ts`: 12 passed (edge function not changed in this portion).
- Not run: browser tests, accessibility checks, load tests, backup and restore drill, hosted acceptance, AI red-team,
  mutation tests. Nothing is verified in staging or production.

## Independent review

Three rounds by `shoir-13-independent-qa` (read-only, scripts only in the scratchpad) found 9, 10 and 7 defects, all in the
register. The third round found two High items (a range index shorter than its rows; text types with no width used as
column types), both fixed and covered by `test_a_range_index_must_be_as_long_as_the_rows_it_labels` and
`test_text_and_bytes_types_with_no_width_are_refused_for_columns`. A final read-only `automode:reviewer` pass on the whole
diff: verdict "approve with notes", no blocker. Its read-only hook refused to run code, so it ran nothing and gave checks to run; I ran them.
Findings and what became of them:
(1) A possible column bomb through a nested list in `columns` of a legacy frame: **not confirmed**. A 340 KB payload with 50,000 nested entries opens as a frame of shape (0, 1) in 0.02 s and nothing is set aside.
(2) A wrong IRR when the last flow is 1e13 or more times the investment (70% for `[-0.001, 0 x 99, 1e11]`, exact 38.04%): **confirmed**, a defect of this session's own first fix. Fixed by taking the tolerance from the size of the NPV's terms at the rate being tried; new test `test_the_irr_is_right_when_the_last_flow_is_huge_compared_with_the_investment` (the second case fails on `42f707a`, returning None); 600 series compared with exact fractions, 0 wrong. Recorded in R2-28.
(3) Two register rows (R2-23, R2-27) kept superseded text: **fixed**, summary regenerated.
(4) The three documents were not yet updated when it looked: **done** here.
Noted, not fixed: reading charges multi-index levels to the 20,000-column allowance but writing does not, so a workspace very near the limit could save and then come back partly unread (set aside, not lost). Old-format frames with a MultiIndex row index are now refused and kept aside; nothing was run to see whether pandas read them before. The reviewer did not check that the generated summary matches the CSV (it was regenerated from it).


## Model, effort and AutoMode (details in MODEL_ROUTING_AND_AUTOMODE_EVIDENCE.md)

Billing: subscription session, no overage in use. AutoMode 0.12.0 is installed and enabled; its hooks run in this browser
session and routed 153 of 190 requests to Sonnet 5.5 at high effort (the rest ran as Opus 5.6 at medium). Its mod is not
loaded (needs a restart). The three independent reviewers ran at medium effort, below the v7 floor (gap R2-20).
Two AutoMode hook messages asked for a Sonnet "builder" to repair test failures that were the expected old-code failures;
none was started.

## Approval gates (nothing here was done)

1. Deploy the edge function (R2-14, R2-16, SEC-15, SEC-20, SEC-23, SEC-41) and apply migrations, including any nullable-ROI
   migration for R2-29.
2. Pillow advisory (DEP-01); the legacy "Research Pack" rule (R2-14, BLOCKED: do not
   implement until the owner decides).
3. Confirm that PostgreSQL connectors verify certificates by default (R2-19).
4. Decide R2-25: should "Keep what is on this screen" replace the version in use?
5. Merge, deployment, and any change to production settings, customer data, billing or external systems.

## Next three actions

1. Owner decisions above (R2-14, R2-25, R2-29 migration), then deploy order: edge function with or before the app.
2. Re-run the persistence and calculation reviewers at the highest effort the allowance permits (R2-20), and the real-browser,
   accessibility, load and restore-drill checks that were never run.
3. The remaining `NOT_STARTED` rows of the traceability matrix that need no approval: first-party skills for persistence
   recovery and export integrity, and golden cases for slotting and spare-parts criticality.

## Earlier portion (second), summary

The second portion (commit `2a9e69b`) fixed R2-01, R2-04, R2-06 to R2-10, R2-13, R2-15 to R2-19 (details in the register and
in `git show 2a9e69b`), rewrote `PROMPT_REQUIREMENTS_TRACEABILITY.csv` in the v7 schema, and added
`MODEL_ROUTING_AND_AUTOMODE_EVIDENCE.md` and `.claude/skills/shoir-ie-continue/SKILL.md`. One test was changed on purpose:
`=ROUND(2.5,0)` now rounds like Excel, so the formula is exported.
