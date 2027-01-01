# Release and change log

Dated 2026-12-23. All work is on branch `claude/fervent-carson-02vil5`, pushed to origin. `main` (e253c67) is untouched; there is no pull request, merge or deployment. Approvals: the owner approved committing and pushing only this branch. Nothing needs approval to roll back here except a deployment, which has not happened: roll back by not merging.

| Commit | Change | Verification |
|---|---|---|
| d6837cc | Customer SQL, secrets and outbound requests isolated | connector tests |
| 40fe111 | Lifting limit and Gage R&R corrected; two invented results removed | validation tests |
| 416e488 | CLAUDE.md, path rules, 18 agent profiles, 13 skills | none (documents) |
| b8d89cd | Saved workspaces safe across sign-out, failed loads, other devices; edge function revision (not deployed) | durability tests; Deno tests |
| 4b9f35b | Separate record file per customer; records kept across restarts | customer-record tests |
| f33574b | Approvals, snapshots, "Log a run", honest saved messages | tests |
| f025c82 | 17 platform calculations corrected; unusable input refused | calculation tests |
| 1f4a044 | Fifteen review findings; sign-in server side. Committed with one failing older test, corrected in the next commit | independent QA: accept with follow-ups |
| 5b2859b | Safety and monitoring screens report only what the inputs support | tests |
| cc31fa6 | Plan rules, calculations, exports, search, AI client, lineage, merge fixes (QA-N1 to N8), bounded SQL functions, stable table order | full suite 2,248 passed; PostgreSQL files pass; independent review of this commit under way |

The V11.4 portion of 2026-12-24 is on `claude/friendly-ritchie-2x5tdv`, which contains the branch above. Its rows are V11-01 to
V11-09 in the gap register. The second portion, commit 618d4c78, adds V11-07, V11-08 and V11-10 to V11-14; 871e8e9a adds the series chooser and e1f0fc69 corrects it after an independent review that refuted the first records (V11-15 narrowed, still open); 0aebfdfe places the monitoring check on the IoT Telemetry tab (V11-17); V11-16 is open.

| Commit (V11.4, unattended portion) | Change |
|---|---|
| 22a83f60, 5083a0ea, d8f9e858 | Series isolation from the readings themselves; choice and preview of the groups in the Excel studio, control charts and twin alerts |
| 5601fc27 | Plain error messages; `requirements-tested.txt` |
| b7684887, 5e04f5f9, 66d2c7c0 | Corrections after the second, third and fourth independent review; menu on phones |
| 6069951e | ShadowShift: no money without a labor cost, incomplete logs refused; one OEE example for all engines |
| 1f079240 | Design and open panels stay after the first click |
| 2cb89d3c, e628613d | ShadowShift without invented facts; the data panel follows the result of its module |
| d602f6d4 | Imports keep repeated rows and name what could not be read; own site replaces the sample site; worked workflows |
| b664c44f, 326b0ee4, 96438c28 | Every typed change stays in 28 tables; decimal commas are read by column, doubtful columns stay text; Engineering Decision Center opens; four unreachable screens removed |
| 975577d5, 96438c28 | First steps for new users in place of a button that loaded nothing; sample data stays apart from the user's tables and keeps its label in copies |
| faadfde4 | Buttons are never saved with a workspace, also after a field was emptied; no save when only a button changed |
| 2dadd31d, 631c8582, a08ed308 | Files with an empty column or an odd entry are imported; a sign followed by a space is read; sample data cannot go into a tool's own tables |
| b3259393 | A missing role no longer opens the administrator panel; no administrator secret in the shared file |
| 1e300fac | Customers download all their data; restore drill; receipts stay with the service; one OEE and one readiness formula (ARC-05) |
| e244fdc9 | Connector evidence levels C0 to C2 on the screen; list of software components |
| d77697d1 | PDF and slides say what they leave out (V11-39); requirement register for the whole V11.4 text |
| 2fc88479 | Local load check; claims and their evidence |
| 76053b6b | One data dictionary and five prototype industry packs (V11-40); file text kept out of the AI instructions (V11-41) |
| c705e408 | Safety class for each module; SECURITY.md; weekly dependency scan (starts after a merge) |
| a3b378f1 | Connector samples hold every record and say when they are a part (V11-44) |
| 72c0c9a4 | No silent cuts in tables, scans and documents (V11-45) |
| b33cd993 | Fixes after the fifteenth review (V11-46 to V11-54) |
| 510a6ca8 | Failures can be found by a reference; server figures for the administrator (V11-56) |
| da32722d | Fixes after the sixteenth review (V11-57 to V11-59, and more cases of V11-46 to V11-53) |
| 9f321b6e | Fixes after the seventeenth review: what is kept of an address, proof of completeness, references that can be found |
| e13afd52 | Excel import takes half the time; five replaced copies of the import function removed (ARC-05); no false phone numbers (V11-55, V11-60) |
| 447efd35 | Fixes after the eighteenth review: an address that lost a part is marked and never used again; an answer is complete only when every field in it is understood (V11-47, V11-58) |
| 90974211 | Screens that need only the tables of a file no longer wait for the finished workbook (V11-55) |
| 76ed1b52 | Draft implementation method with a rehearsal on made-up data, and questions for entering another country (V11A-12.19, 6.5, 11.3) |
| 2db76ad8 | The notes of the nineteenth review: one decimal no longer hides numbers of people, more complete answers are recognised, clearer server errors |
| c0c41f4c | The twentieth review: the rehearsal really goes back after a wrong save; fewer answers are called complete without proof |
| 0fca3564 | A customer can bring tables and settings back from their own export, and undo it; approvals, logs and records are not taken from a file |
| 11802c44 | Only an unchanged file from the same account can be brought back (a seal on each export); Undo goes back to before the first step |
| 21e3a209 | Every Excel and zip upload is read with limits (V11-61); a data file stays usable after one tab replaces the other |
| d3a433b9 | Excel and CSV files with cells far apart are refused with advice; Excel Studio reads all rows of a sheet whose stated size is wrong (V11-63) |
| db01689f | Exports with many unused columns are read again; merged ranges, repeated texts and repeated sheets of a small file cannot use up the server |
| 0bfcf1d0 | The notes of the twenty-fifth review: shorter repeated texts count, clearer advice for a sparse table |
| e386098d | REST and OData connectors read later pages, try passing failures again and compare totals (V11-64) |
| c370d159 | A connector reading is complete only when stated last pages, page numbers and offsets fit; small answers cannot become huge tables |
| a5d4dbe0 | Complete readings from Laravel, Spring and similar sources are recognised |
| dac82e32 | Workbench tools name assumed values and no longer count missing ones as zero; exact slotting (V11-65, V11-66) |
| bfaceb1b | Findings of the engineering validator: no extra lot from a rounding error, and nine tools name what was not entered (V11-65, V11-67) |
| 6e9a748b | Missing entries are no longer counted as real ones in six other files (V11-68) |
| 4b0ca01f | Notes of the engineering validator |
| 1636084f | pandas and openpyxl stay in the versions that the upload limits were tested with (ARC-09) |
| 85df70d2 | Findings of round 28: no slow search in connector answers (V11-69), totals say what they leave out, vehicles without a position are not drawn, names in the plant drawing are escaped (V11-70) |
| 8a097fc9 | Findings of round 29: long texts no longer hold up any search pattern (V11-71), a new vehicle gets a position, positions stored as text are read |
| 384de886 | Planned connector checks do not repeat a refusal and slow down for a broken source (V11-72); maps of capabilities, sectors and plant-network threats; review dates for open risks |
| 320c7a46 | Data dictionary 1.1.0: times in UTC when the user names the time zone |
| c548f97c | Two reads of a source are compared record by record |
| a6330235 | Findings of round 30: filter texts are no patterns, formulas have limits, two export patterns rewritten (V11-73, V11-74) |
| 5dc5c33c, 283bc887, 509c0c80 | Findings of rounds 31 to 33: formulas do not depend on the order of entry, reads of two addresses are kept apart, texts claim less (V11-75, V11-76) |
| 850734e2 | Contract test between app and account service; rules for service levels, interfaces and ways to run the app |
| 75926a4c | Links between the sheets of a workbook |
| ac7cb338 | Waiting formulas keep less; the contract test refuses unseen ways to add fields |
| 535935c8 | One vocabulary on every screen (V11-77) |
| 5c018620 | Links between sheets: each pair is compared both ways |
| 8ffd023e | Headings written as one word; one rule for columns that name a thing |
| f0123a82 | More words for identifiers; the comparison names columns it did not use |
| aced810d | Freight and warehouse plans checked by a second calculation (tests only) |
| d4ed8865 | An ID is taken before a tag in the comparison; stronger check of the warehouse plan |
| 2fd3e214 | The five safety-related methods without a second calculation, and the facility plan, have one (tests only) |
| d89517bc | Eleven quality, planning and research methods have a second calculation (tests only) |
| 04734e43 | One calculation for comparing groups on every screen; Research page regression works (V11-78) |
| 616da174 | Twelve optimisation, site, simulation and forecast methods have a second calculation; similar variable names solved (V11-79) |
| d4ef5820 | Digital Thread links names by row; wrong entries can be removed and put back (V11-80) |
| 574c6299 | Every test of the statistics screen refuses rounding error; unused rows are counted (V11-81) |
| 8cbd864e | Model registry with versions, states, evidence, review dates and data limits (V11-82) |
| 501a856c | Digital Thread: removals hold across sessions, a trace stays within a row (V11-83) |
| 14b10999 | Rounding in derived columns, rows without a partner, program names (V11-84) |
| d81c23aa | Record exchange: contracts, runs, quarantine, reconciliation (V11-85) |
| c3bdff8a | Results from accepted records, readiness by segment, follow-up prompt V2 in the register (V11-86) |
| e50f9749 | Capacity and bottleneck from routings and demand (V11-86) |
| 642db86b | Record exchange: start of the next extract (V11-85) |
| 05244e9d | Fixes after two reviews: record exchange and results (V11-87); thread, model register, programs, statistics (V11-88) |
| f67cc460 | Fixes after the second review of V11-87 and V11-88; production day, shifts, equipment list, lost time by place (V11-89); line coverage of critical modules |
| fe48950e | Fixes after the third review (V11-87 to V11-89); spread of the lead time in the safety stock (V11-90); Digital Thread checked on PostgreSQL |
| 05e7ab56 | Fixes after the fourth review: which deliveries count for the lead time, the clock of the plant stays between questions, records that a later whole extract lacks stay missing |
| 43047e9d | Messages survive the rerun of the screen; connector IDs and work items of the integration screen (V11-91); notes of the fifth review |

## Changes customers will see (owner to confirm before release)

- Control charts show limits for each machine, from the moving range, in time order. Limits differ from before.
- Outliers, anomalies and control limits are not shown while a column holds the readings apart and nobody has said whether it names machines. The user chooses the column or confirms one series. Results saved earlier are checked again.
- ShadowShift shows "n/a" and not "SAR 0" without a labor cost, and refuses an event log with missing minutes or people.
- On a phone the menu starts closed.
- Imports keep repeated rows, name entries that could not be read, and read 1,5 as one and a half. Files with decimal commas that were
  imported before must be imported again: their numbers may be ten or a hundred times too high.
- What is typed into a table stays, also the second and later changes.
- New users see two first steps, which they can skip.
- The digital-twin check needs 10 readings of a series before it judges it, and says when it cannot judge.
- Chart pictures in the PDF, the PowerPoint, the research bundle and the Copilot package no longer ask cdnjs.cloudflare.com for MathJax (R2-37).
- The PDF and PowerPoint buttons, the Copilot "Workbook + Chart Package" and the HTML chart download now prepare the file when the button is clicked, so the first click takes a few seconds; the page itself draws without making any chart picture. An error in making the file shows when it is made, not as the old warning.
- Exported HTML charts carry plotly.js inside the file (about 4.7 MB each) and open with no connection; before, they loaded plotly.js from a CDN and were small.
- A forecast table that holds several products, sites or assets over the same dates is refused with an explanation.
- A forecast table with an unrecognised text column whose values take turns in time (rigs A and B on alternate days) is refused unless the user chooses one value or sets the column aside. A text column that follows from the date (a season) or is free text is not refused.
- The forecasting studio asks which column names the series and which one to forecast, names the series in the result and its download, removes a forecast when its inputs change, and takes an imported table.
- The IoT Telemetry tab of Digital Twin & DES now shows an anomaly check of the entered readings, with a choice of the columns that name the machine or sensor. With one reading per sensor it says "Insufficient data".
- A table of machines with one reading each gives "Insufficient data" for each machine, where it used to compare the machines with one another.
- Every CSV download is named with the release of the app that wrote it, for example `emissions_table_release-<release>.csv`. The file itself is unchanged and reads back as the same table. CSV files inside a zip keep their own names. The whole-account export already records the release in its manifest.
- Arabic and right-to-left are listed as "Not available" everywhere: features 81 and 120 of the 160-feature list (a new status, shown as "Not in the app"; they no longer count as Implemented; with feature 82, "Multi-language localization", moved after the third review because all screen text is English, 135 to 132), item 20 of the 60-item catalog ("Platform capabilities" goes from 58/60 to 57/60) and the control table of the excellence hub. They said "first-class support", "Implemented" and "Preference support present". No code reads or writes the language and direction table, so no preference can be saved. Found while checking the counts: the Command Center showed 57 implemented and 2 integration-ready of 60, so one item was left out of the figures. `feature_stats()` now also returns `not_available` and the page shows it as a fourth figure (57 + 2 + 1 = 60); `tests/test_industrial_experience.py` checks the sum, and a screen test runs the page twice. The open-risk list said 58 of 60 and now says 57.

- Saved workbooks with NPV, CAPEX_NPV, CPK or OEE formulas, `-x^2`, `a^b^c`, and AVERAGE, COUNT or MIN over blanks now evaluate differently.
- Maintenance scores stay blank until limits are entered; Cp/Cpk and Pp/Ppk are named correctly; IRR is omitted when the signs change several times; footprint, FMEA, MRP and currency tables refuse blanks.
- Disruption capacity formula changed; stale results are dropped when inputs change; Operating System scenario figures are demand and capacity based; Gage R&R shows an extra pooled figure.
- "N/A"-type text in Excel files is blanked by the cleaning step and logged.
- Mid-Tier users lose six Professional modules in the Workbench. The Research Pack no longer opens Enterprise modules.
- Reworded catalogue, plan and approval-email text (needs owner review).
- Rows changed in two places are combined; deleted rows can come back; earlier versions are listed on the account page.
- Finishing a work item on the integration screen finishes only that item, also when older items have no ID. A connector saved under another ID than the suggested one says which. Registration is closed while the account service is not connected (the owner's decision of 2026-12-27), because a request kept only on the server is lost at a restart; local development can switch the local file on with SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE, and the screen then says where the request is kept.

## Not deployed (needs the owner)

Edge function `supabase/functions/shoir-persistence/` changes, and the new migration files (for review only). Check stored plan labels before deploying (unknown labels become Starter).

## Register reconciliation and completion matrix (2026-12-27, commit 76de6603)

| Change | Verification |
|---|---|
| `scripts/build_completion_matrix.py`, `COMPLETION_MATRIX.csv` and `.md`: a generated view of every outstanding requirement and defect with a category A to F and a next action | `tests/test_register_integrity.py` (29 tests, with planted errors) |
| ARC-09 and R2-25 changed from IMPLEMENTED to BLOCKED (partial solution, owner decision open) | the same tests; the consistency rule rejects the old combination |
| Six requirement rows corrected after checking each claim; `OWNER_DECISIONS.md` written | documents only |

No application code, edge function or migration changed. Nothing was deployed.

## Account service tests and deployment dossier (2026-12-27, commit 1cb32039, corrected after an independent review)

| Change | Verification |
|---|---|
| `supabase/functions/shoir-persistence/handler_test.ts`: 34 Deno tests that run the real `index.ts` against an in-memory stand-in for the database service. They cover eight fixes (SEC-15, SEC-20, SEC-23, SEC-35, SEC-36, SEC-37, SEC-41, R2-16); SEC-35, SEC-36 and SEC-37 had no test before | 34 passed; 20 of them fail against the October function (`993b755b`); `scripts/plant_edge_function_faults.py` plants 31 faults and every one is caught |
| `.github/workflows/edge-function-check.yml`: formats and type-checks the new file and runs it with `--allow-env` limited to three names. No action added, no existing step weakened | the four commands were run locally with the same flags; the workflow has not run on GitHub from this branch |
| `docs/enterprise/EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`: the exact change, proving tests, compatibility, secrets, a read-only check of stored plan labels, staging steps, expected results and rollback | `tests/test_edge_function_deployment_dossier.py` (39 tests at 1cb32039, 40 since e378c8c9; five faults planted in copies at 1cb32039, each caught) |
| Corrections after an independent review: the SEC-15 check in the dossier could pass without the fix and is replaced; the new tests cover the password-change limit, the limit keys, the saved workspace itself and ended sessions; the dossier says what the throttle SQL accepts, when the secret is not enough, and what an older app sends | the numbers above; the new SEC-15 check was played through against `index.ts` in the scratchpad, not on a live service |
| `durable_account_store.py`: a comment corrected. Without `SHOIR_APP_SERVER_SECRET` the service also applies a limit of 30 sign-ins per calling address, shared by every customer. Behaviour unchanged | comment only |
| Eight register rows (SEC-15, SEC-20, SEC-23, SEC-35, SEC-36, SEC-37, SEC-41, R2-16) name the new tests. SEC-15's residual risk now says that it needs the secret on both sides | `tests/test_register_integrity.py`; the status stays IMPLEMENTED |

The function files `index.ts` and `security.ts` are unchanged. Nothing was deployed, no migration was applied and no
secret was set. The eight fixes stay inactive in production until the owner deploys them; the dossier says how.

## Closure work: traceability map, release names, review packages (2026-12-27, commits e378c8c9 and e0d44164)

| Change | Verification |
|---|---|
| `docs/enterprise/TRACEABILITY_MAP.csv` and `.md`, built by `scripts/build_traceability_map.py`: one row for each of the 329 requirements and 273 defects, with the code, documents, tests and scripts that the row names and that exist on disk. A test that only imports a module is shown and never counted. The builder reads a Deno `*_test.ts` file as a test and a CI workflow as an executable check | `tests/test_traceability_map.py` (15 tests; three faults planted in the builder, each caught); `--check`: 602 rows, 0 problems |
| Rows that finished on paper with no named test were fixed or explained: SEC-34 (new `tests/test_customer_files_ignored.py`, asks git itself), MOD-16 (the CI lint step, run with the pinned ruff: all checks passed), ARC-10, V11-17 (the test had been renamed), V11-05 (new `tests/test_requirements_declared.py`), V11-20 (new `tests/test_sidebar_start_state.py`; the browser run was by hand and is not repeatable from the repository), V7-005, V11D-G6 (new `tests/test_project_agents_and_skills.py`). V11E-H12 is now a process rule: overlays 19 to 24 are not agent files and none was launched. Three rows stay listed: REQ-006, REQ-007 and V11-06 | `tests/test_register_integrity.py`; `build_completion_matrix.py --check`: 360 rows, 0 problems |
| `shoir_safe_export.release_file_name` and 50 CSV download buttons | `tests/test_csv_release_name.py` (7 tests), `tests/test_safe_exports.py` |
| `docs/enterprise/ARABIC_REVIEW_PACKAGE.md`, `ARABIC_REVIEW_TERMS.csv` (196 terms, reviewer columns empty) and `PILOT_PACKAGE.md`. Both packages say "not sent". No reviewer was chosen, no organisation was contacted, no price is proposed and Arabic is not claimed | `tests/test_arabic_review_package.py` (12), `tests/test_pilot_package.py` (12); `build_arabic_review_terms.py --check`: 196 rows, 0 problems |
| `tests/test_no_invented_roi_value.py` (V11-06): a fault in the test, not in the product. Its fixture left `durable_account_store._edge_call` replaced by the stand-in of the app-check script, so five cases of `tests/test_operations.py` failed whenever one worker ran the two in that order. The first full run on four workers showed it (5 failed, 5,750 passed); the same cases passed on their own and in the earlier two-shard run. The fixture now restores the original, as `test_platform_calculations.py` and `test_app_calculations.py` already did, and a new test runs the fixture's set-up and tear-down by hand and checks what is left | the restore line taken out of a copy: the new test and the five cases fail (6 failed, 2 passed); with the line: 8 passed. Each of the other 178 test files was run before the failing test: only this file made it fail. Second full run: 5,756 passed, 15 skipped, 0 failed |


### Answers to the third review (2026-12-28, commit a2eef4a0)

| Change | Verification |
|---|---|
| Feature 82 "Multi-language localization" is `Not available` in the 160-feature list (all screen text is English). Operational 148 to 147, implemented 133 to 132, not available 2 to 3 | `tests/test_shoir_160.py` (the count test and a new test; both fail on the earlier `shoir_160.py`) |
| V7-130 and V11M-3 no longer claim to be finished; the section 13 test says it covers four documents | `tests/test_governance_registers.py`, `tests/test_traceability_map.py` |
| Every sentence of `PILOT_PACKAGE.md` (232) and `ARABIC_REVIEW_PACKAGE.md` (114) was pinned in `tests/package_sentences/` (the fourth review found gaps, answered below); texts that said the scan finds every sentence are corrected | `tests/test_pilot_package.py`, `tests/test_arabic_review_package.py`, `tests/test_package_claims.py`; the review's planted passages are each reported |
| `scripts/build_traceability_map.py`: phrases that deny a test are a documented list, "planned" counts only in set forms, a test function must be defined in a file named in its clause, `--check` must be code and the script must be able to fail. One stored row changed (V11D-G3, `OK` to `TEXT_DENIES_TEST`) | 17 cases in `tests/test_traceability_map.py`; 13 failed before the change |
| The hub's control table row "Arabic / RTL" has its own test; V11-06 says 3 passed; V11M-3 `tests` cell says a deliverable | `tests/test_excellence_hub_security.py` (fails when the row says "Preference support present"), map and matrix `--check` |


### Answers to the fourth review (2026-12-28, commit eb1c700e)

| Change | Verification |
|---|---|
| `tests/package_claims.py` pins every unit of a package in file order, including dashes, bare numbers and each code line (also a fence opened and closed on one line or inside a paragraph), and compares the two lists as sequences. Pins: pilot 293, Arabic review 124 | 10 new unit tests in `tests/test_package_claims.py` (failed before); 9 plants in the real pilot package and 6 in the Arabic package (failed on the old check, 15 in all) |
| V11D-G3 is `IN_PROGRESS` (the loading of CLAUDE.md is not tested). Requirements: 237 in progress, 46 process rules, 20 implemented | map and matrix `--check` (the review of b13ba188 found that `tests/test_governance_registers.py`, which this row used to cite, does not mention V11D-G3) |
| `scripts/build_traceability_map.py`: more denial wordings ("untested", "no unit test", "does not test", "lacks a test", "without a test", "test missing", "doesn't cover"), "no test failed" and "no tests skipped" are not denials, `startswith("--check=")` counts; known limits written in the docstring | 12 new cases in `tests/test_traceability_map.py`: 6 failed on the earlier builder, 2 controls passed, 4 were not run on it; no stored row changed |

Nothing was deployed, no migration was applied, no secret was changed and nothing was pushed or merged.

### Answers to the notes on the fourth review (2026-12-28, commit b13ba188)

| Change | Verification |
|---|---|
| `tests/package_claims.py` keeps a list marker with a number, every code line, every table cell and a bare number; pin files re-written (pilot 372 lines, Arabic review 154). The owner has not read them | new unit tests in `tests/test_package_claims.py`, plants in the real pilot and Arabic packages (a fence that never closes, a lone number, two cells swapped); 204 tests in the four affected files pass |
| `scripts/build_traceability_map.py`: `DENIES_TEST` widened and its exceptions listed ("no test failed", "untested input", "without a test database") | `tests/test_traceability_map.py`: 66 pass; no stored row changed |
| The refused connections to cdnjs.cloudflare.com and www.google.com traced to a Chromium process started by kaleido for chart images (not to the screens under test); **no code changed**, the fix is described in the handoff (the test that makes the call was named by the next review) | whole-file run of `tests/test_platform_calculations.py` refused 5 and 4 connections on two runs; none in any subset; a log of subprocess starts shows the Chromium launch |

Nothing was deployed, no migration was applied, no secret was changed and nothing was pushed or merged.

### Answers to the review of b13ba188 (2026-12-28, the commit after b13ba188)

| Change | Verification |
|---|---|
| `scripts/build_traceability_map.py`: the exceptions added at b13ba188 let denials through ("test missing for ...", "untested cases", "without a test file" and others); they are narrowed, and "no test database" and "no test accounts" are not denials | 11 new cases in `tests/test_traceability_map.py`: all 11 fail on the b13ba188 builder and pass now (77 in the file); no stored row changed |
| New defect row R2-37 (Medium, `ISSUE_IDENTIFIED`): chart export fetches MathJax from cdnjs.cloudflare.com through kaleido, and builds the PDF and PowerPoint on every redraw. No export code changed | register 274 defects, map 603 rows and matrix 361 rows, `--check` 0 problems; counts in `tests/test_traceability_map.py` updated |
| `_pin_units` docstring lists what the pin check does not see; V11D-G3 `defer_reason` and the citation in the fourth-review table corrected; three wrong statements in the handoff corrected | documents only |

Full suite on that tree: **1 failed**, 5,864 passed, 15 skipped (646 s). The failure was the generated `ENTERPRISE_GAP_REGISTER.md` not being regenerated after R2-37 was added; it was regenerated and the register and map tests pass (106), but the whole suite was not run again. PostgreSQL tests not run.

Nothing was deployed, no migration was applied, no secret was changed and nothing was pushed or merged.

### Answers to the review of 79451d72 (2026-12-28, the commit after 79451d72)

| Change | Verification |
|---|---|
| `scripts/build_traceability_map.py`: "no test <database, data, fixture, account, user, environment, server>" is ordinary only when it goes on to say nothing is "needed", "required" or "used"; "no test environment exists", "no test data for this" and the like are denials again. The review advises no more phrase tuning; none was done | 7 new cases in `tests/test_traceability_map.py` (84 pass); no stored row changed |
| R2-37 widened: the AI Copilot page builds chart images on every redraw on every plan, Executive Report Center and 3D Factory Designer draw two on opening, only three of the five call sites run on a redraw, "Enterprise or higher", and the HTML charts that load plotly.js from a CDN are named as a related item. The page probes were run by the review, not by me | register, map and matrix `--check`, 0 problems |
| REQ-008 says the register has 274 entries; the evidence index sum is written out; the handoff and the pin-check docstring say a paragraph merge was checked directly, not through the tests | documents only |

Nothing was deployed, no migration was applied, no secret was changed and nothing was pushed or merged.

### Chart export without an outside request (R2-37, 2026-12-28, the commit after f2b21554)

| Change | Verification |
|---|---|
| New `shoir_chart_image.py`: `chart_png` draws with kaleido and `mathjax=False`, `chart_png_later` gives `st.download_button` a function so the picture is made on a click, `chart_html` writes plotly.js into the file. All 5 `to_image` sites and all 5 `include_plotlyjs="cdn"` sites in `industrial_platform.py`, `shoir_upgrade.py`, `shoir_enterprise_layer.py`, `shoir_copilot_orchestrator.py`, `shoir_module_parity.py`, `shoir_live_visuals.py` and `app.py` use it. The PDF, the PowerPoint and the Copilot package are made on a click | `tests/test_chart_export_offline.py`: 12 pass; 8 of the 12 fail on the committed product files of f2b21554 (scratch copy from `git archive`, observed); the 4 that pass there test the helper only. The 74 existing test files that touch these modules: 3,428 passed, 9 skipped, 0 failed (run before the tests were rewritten) |
| The first version of the test searched every module for `.to_image(`; it was replaced by tests that run each export path, because the test rules say tests do not search source text. The HTML button in `shoir_live_visuals.py` and the PNG button in `shoir_enterprise_layer.py` have no test that runs them, and a new call that goes round the helper is not caught | R2-37 `residual_risk` |
| R2-37 is `TEST_PASSED`, not independently reviewed. Chromium asks `www.google.com` for something in some runs (the proxy reported refused connections in 2 of the 10 foreground runs that started it with the new code), and its source is not known. The commit message of 5b1f8b21 says it was not reproduced; that was wrong. kaleido accepts a `proxy_server` option that would stop every outside request from the browser; it is not used (map tiles in a picture were not checked), so it is for the owner | register, map and matrix `--check`, 0 problems (map 603 rows, matrix 360 rows) |

Nothing was deployed, no migration was applied, no secret was changed and nothing was merged. The branch was pushed once, at f2b21554, on the owner's "Push branch"; this commit is local.

### PostgreSQL boundary tests and finding R2-38 (2026-12-28, the commit after 5b1f8b21)

| Change | Verification |
|---|---|
| New `tests/migration_replay.py`: replays the 18 tracked migrations into an empty throwaway database on the disposable local server, with stand-ins for `storage` and the roles `anon`, `authenticated` and `service_role`. New `tests/test_rls_adversarial_postgres.py` (20 tests): as `anon` and `authenticated`, with a forged token claim, try to read, change, add and delete another customer's rows; row level security checked alone with the grants put back by hand inside a rolled-back transaction; the private payment-proof bucket; every Shoir-IE database function; the registration function. The test drops its database afterwards | 20 pass on PostgreSQL 16; skipped without `SHOIR_TEST_POSTGRES_URL`; four planted faults caught by 2, 3, 2 and 1 tests. The server-role check covers only the three functions the Edge Function calls: `shoir_cleanup_sessions()` is called by nothing, and a trigger function cannot be called directly (a judgement; the owner or a reviewer may want it stricter) |
| New defect row R2-38 (Low, `BLOCKED`, owner decision D-17): on the replay all 36 pgcrypto functions sit in schema `public` and can be run by the browser roles. Review-only SQL in `docs/enterprise/proposed_migrations/` removes that; it was applied only inside a rolled-back transaction on the replay. The hosted project was not looked at | register 275 defects, map 604 rows, matrix 361 rows, 0 problems; counts in `tests/test_traceability_map.py`, REQ-008 and the map builder docstring updated |

No migration was applied to any database, nothing was deployed or merged, and no secret was changed. These files are local; pushing them puts a description of an unchecked exposure into a repository that D-16 says may be public, so that is the owner's call.

### Reference values recomputed and two-account workspace tests (2026-12-28, the commit after 41d319c0)

| Change | Verification |
|---|---|
| New `tests/test_reference_values_recomputed.py` (34 tests): the Longley, AIAG and NIOSH reference values are worked out again from the data in exact arithmetic and compared with the typed values and the product. No product code changed | 34 pass; 15 of 17 planted faults caught, the other 2 sit behind a second guard; a typing change in the data or in a typed value is seen. The NIST and AIAG documents were not available, and the NIOSH frequency table is still typed and not compared |
| New `tests/test_workspace_two_accounts.py` (19 tests): saving and opening a workspace with two synthetic accounts, names that look like SQL or wildcards, guest and blank names | 19 pass; 6 of 6 planted faults caught; local SQLite path only |
| REQ-012, V7-103, FU-5, V11A-5.2 and FU-8: the gap text and the `tests` column say what the new tests show and what they do not. All five stay `IN_PROGRESS` | map 604 rows and matrix 361 rows, 0 problems |

Full suite on 41d319c0 (before these two files): **5,885 passed, 35 skipped, 0 failed**. PostgreSQL files: 55 passed on a local PostgreSQL 16. Nothing was deployed, no migration was applied, no secret was changed and nothing was merged or pushed after f2b21554.

### Answer to the review of e2e0b922 (2026-12-28, the commit after e2e0b922)

The independent review of e2e0b922 (an internal agent review, not an external audit) returned **CHANGES REQUIRED**: findings 1 to 3 blocked, 4 to 10 should be fixed. This is what was done for each. The review has not seen these changes.

| Finding | Change | Verification |
|---|---|---|
| 1 (high): the larger chart files kept in the session could push a customer's own table out of the saved workspace | Prepared exports are not saved: `workspace_persistence._excluded` also rejects `copilot_orchestrator_export` and the `liveviz_html_bytes_` and `liveviz_csv_bytes_` keys (the module-parity CSV and zip keys were already excluded). The Copilot page keeps the run and its graph as JSON (`remember_run`) and makes the package when its button is clicked (`export_package_for_run`); `run_orchestration` no longer builds it | New `tests/test_prepared_exports_not_saved.py`, 8 tests: a 21,000-row table fits alone and not beside a package the old page kept; a finished Copilot run leaves the table in the saved workspace; an older saved package is dropped; the package is made from the kept run, also by a thread with no page behind it; chart files made for a table of 50,000 rows or more are not saved. 9 of 9 planted faults caught |
| 2 and 3 (medium): the review-only SQL claimed to cover later functions, and its rollback line opened the five Shoir-IE functions | Not applied to any database. The SQL file says it does not cover a later function; a second file, `REVIEW_ONLY_revoke_public_function_execute_ROLLBACK.sql`, gives EXECUTE back on the pgcrypto functions only; D-17 and R2-38 say so | `tests/test_rls_adversarial_postgres.py` (28 tests, run on PostgreSQL 16.16, inside rolled-back transactions on the replay): a function made after the proposal can still be run by `anon` even with a schema default privilege; the rollback gives back the pgcrypto functions and leaves the Shoir-IE functions closed; the old rollback line does open them |
| 4 (medium): the evidence bundle of every module page was built at each redraw | `shoir_module_parity.py` binds the bundle's values and builds it when the button is clicked | Test: no bundle until the click, and the click hands over a zip. Fault "module bundle made at each redraw" caught |
| 5 (medium): no test of what the new buttons hand over | Tests capture the data given to each button and call it: the PDF and PowerPoint buttons, the live chart button, the chart page prepared for a big table, the enterprise PNG button, the module bundle and the Copilot package | `tests/test_chart_export_offline.py` 18 tests (12 before). Planted: 8 of 8 caught. The two call sites that R2-37 listed as not run by any test (the live chart HTML button and the enterprise PNG button) are now run |
| 6 (low): a NIOSH test's name promised more than it checked | Rewritten: it checks the 30 in / 76.2 cm boundary of the frequency column and the coupling multiplier (0.95 against 1.0) | `tests/test_reference_values_recomputed.py` 55 tests; 7 of 7 faults in the frequency column and the interpolation caught; the 17 reference-value faults: 15 caught, the same 2 behind a second guard |
| 7 (low): "the first account's token and tier are not stored" was wrong | `tests/test_workspace_two_accounts.py` (22 tests) uses the keys `app.py` sets at sign-in and checks the stored row; `base_plan_missing` was found to be saved with the workspace and is now an identity key (`workspace_snapshot.IDENTITY_KEYS`). A test checks the keys are the ones `app.py` sets | `base_plan_missing` out of the identity keys: caught (2 tests). `user_tier` out of one of its two lists: not caught, because the other list still holds it; out of both: caught (2 tests). 6 of 6 faults in `workspace_persistence.py` caught. The evidence-index line is corrected |
| 8 (low): R2-38 and D-17 said a browser role can call the functions through the Data API | Both say it was not tested (29 of the 36 take two or more unnamed parameters) | wording only |
| 9 (low): PostgreSQL test gaps | Added: no privilege held by `anon` or `authenticated` on any table, view, materialized view, foreign table, column or sequence of `public`; every row policy of every table refuses the browser roles; for each a control test makes a view, a column grant, a sequence grant or an open policy and checks that the check sees it | 28 pass on PostgreSQL 16.16. The first run of a control test failed because `::regclass::text` leaves off `public.` for names on the search path; the helper now writes `schema.name` |
| 10 (low): record errors | REQ-008 says 275 entries in all places (it said 146, 275 and 274); the evidence index says CI runs three of the seven PostgreSQL files and the inventory test, and names the thirteenth new test (`tests/test_notices.py::test_no_screen_wipes_its_own_message[shoir_chart_image.py]`); R2-37 and R2-38, V11A-5.2 and FU-8 carry the current test counts | map 604 rows and matrix 361 rows, 0 problems |

**Checks run:** `ruff check .` clean; full suite on four workers **5,976 passed, 43 skipped, 0 failed** in 636 s (6,019 collected); PostgreSQL files 63 passed on a local PostgreSQL 16.16 (run apart, each on a fresh database); map 604 rows and matrix 361 rows, 0 problems.

**What this needs to deploy:** the app only (a Streamlit redeploy). No Edge Function change and no migration. The two review-only SQL files are **not** in `supabase/migrations`. A deployment that installs an older Streamlit than the tested 1.69.0 may not accept a function as the data of `st.download_button`; `requirements.txt` does not pin it (R2-37 residual risk).

**Not done, owner only:** push, merge, deploy, applying any migration, checking where pgcrypto is installed on the hosted project (D-17). A discarded run is described in TEST_EVIDENCE_INDEX.md: a planting script that put the planted file on `PYTHONPATH` while the test sat inside the repository tested the unplanted file; those results were not used.


### Answer to the review of e7f6da92 (2026-12-28, 9a528b48 and the commit after it)

The independent review of e7f6da92 (an internal agent review, not an external audit) returned **CHANGES REQUIRED**: one high finding (M1), two medium (S1, S2), three low (S3 to S5), and one key it named as open. This is what was done for each. The review has not seen these changes.

| Finding | Change | Verification |
|---|---|---|
| M1 (high): the graph of the last Copilot run, as JSON, was saved with the workspace; with a 42,000-row source table it is 1.155 MB and the table was dropped ("Too large to save") | `copilot_orchestrator_figure_json` is not saved (`workspace_persistence._EXACT_EXCLUDE`). The run it belongs to holds plotly figures and is never saved (probed: a run with a figure is reported as unsupported), so a restored copy was never used. Commit 9a528b48 | New test: a Copilot run on a large table leaves that table in the saved workspace; it failed before the change (the table was missing from the restored workspace) and passes after. The earlier claim "a finished Copilot run leaves the table in the saved workspace" rested on a 6-row table and was not shown for a large one |
| S2 (medium, older than this work): tool T087 keeps the ZIP of its reproducibility pack (about 606 KB) in the session, and it was saved | Prefix `shoir_tool_bundle_bytes_` is not saved. When the result is shown and the ZIP is not there, the page says "The ZIP file is not kept between visits. Run the tool again to make it and download it." and no longer leaves out the button without a word. Commit 9a528b48 | Two new tests (the pack made by the real `build_reproducibility_pack` for a 42,000-row result is not saved and the table stays; the page says so when the pack was not kept); each failed before the change |
| Named by the review as open: `liveviz_last_figure_json_*` | Prefix `liveviz_last_figure_json_` is not saved. The live visual studio sets it again each time it draws a chart, and the module page reads it a few lines later in the same run (the only reader), so a saved copy is not needed. The review of 1ee3361c noted that "never used" was too strong: where the studio raises, a saved copy would be read as the chart of that run and belongs to an earlier table; the page handles a missing key, and not saving it is the safer behaviour | New test: 12 modules' last charts (117 KB each, made by the real studio) beside a table that fits alone; it failed before (the table was missing) and passes after, with a control that pushes the table out under a name the workspace keeps |
| S1 (medium): the review-only SQL ended without an error and left 36 of 36 pgcrypto functions open to `anon` when it was run by a role that does not own them (pgcrypto is a trusted extension, so a role without superuser rights can make it, and the functions then belong to the bootstrap superuser) | Shown first on the local replay: REVOKE and GRANT only print a warning. Both SQL files now say who must run them and end with a check that raises an error, and rolls the block back, if a function can still be run by `anon` or `authenticated` (forward file: or cannot be run by `service_role`). D-17 and R2-38 say so. **Still not applied to any database** | Two new PostgreSQL tests (a role without superuser rights makes the extension inside a rolled-back transaction): the forward file raises and changes nothing, the owner path still works; the rollback file is refused by PostgreSQL when the role has no right on the functions, and raises when it can run them without owning them. Four faults planted in full copies (the earlier forward file, the earlier rollback file, a policy check that compares names only, a migration that grants CREATE on `public` to `anon`), four caught by the test meant for each; control 34 passed. A first version of the rollback test expected a warning where PostgreSQL gives an error ("permission denied") once the forward file has run; the test and the comment in the file now say what happens |
| S3 (low): the comment "The closure holds this run only" was wrong | `app.py` binds the run and the graph with `functools.partial`, as the module page does, and the comment says what is true. **No change in what the button does**: each Streamlit run has its own namespace, so the earlier lambda held the right run. No test can tell the two apart | `tests/test_chart_export_offline.py` and `tests/test_prepared_exports_not_saved.py`, which click this button and call what it hands over: 28 passed |
| S4 (low): PostgreSQL checks missed `CREATE` on the schema `public` and a policy given to a group role that a browser role belongs to | `has_schema_privilege` for both browser roles; the policy check asks `pg_has_role(browser, role, 'USAGE')` for each role a policy names | Three new tests with their controls (a grant of CREATE lets `anon` make a function; a group that `anon` belongs to reads the accounts through an open policy; a group that nobody belongs to is not reported). 34 tests in the file |
| S5 (low): records | The handoff said the test databases were deleted after the full run; a later run of the document tests made `enterprise_full_workspace.db` again (18:17 UTC). It held test visitors only and was deleted. Every run of this round was followed by a look at `git status --short --ignored` and the deletion of what that run made (`tmp4mxr_oc0/`, dated 24 December, is older, ignored by git, and was left). The review also reported that the tests of the PDF, PowerPoint, live chart and enterprise PNG buttons pass on the code before e7f6da92 too, because 5b1f8b21 had already made those buttons click-time: they guard that behaviour and are not evidence of a change in e7f6da92 (reported by the review; I did not run it again). The tests that fail on the code before e7f6da92 are those of the Copilot package, the module bundle and the saved workspace | `git status --short --ignored` after each run |

**Other results of this round.** The two survivors of the 17 reference-value faults (the vertical limit at 175 cm in the main check of `calculate_rnle_lifting_index`, and the frequency limit of 15 lifts/minute) are each caught by `tests/test_shoir_ergonomics.py` (1 failed, 8 passed); the first sits behind a second guard in `_vertical_multiplier`, and the reference-values file reaches the second only by the kind of error. The fault "package takes the first figure of the session" of an earlier planting script changed only a comment, so it changed nothing and is not a gap. The defect register has 275 rows: the 273 that the earlier records quote plus R2-37 and R2-38, which this work added.

**Checks run:** `ruff check .` clean; full suite on four workers **5,980 passed, 49 skipped, 0 failed in 593 s** (the six skips more than before are the six new PostgreSQL tests, which skip without a database URL and are in the next line); PostgreSQL files, each on a freshly made database on PostgreSQL 16.16: **69 passed, 0 skipped** (1 + 5 + 1 + 4 + 34 + 4 + 20); map 604 rows and matrix 361 rows, 0 problems.

**What this needs to deploy:** the app only (a Streamlit redeploy). No Edge Function change and no migration. The two review-only SQL files are **not** in `supabase/migrations`.

**Not done, owner only:** push, merge, deploy, applying any migration, checking where pgcrypto is installed and which role owns its functions on the hosted project (D-17). No review has seen these changes: a new review of the exact commit is the next step and **nothing here is called independently reviewed**.


### Answer to the review of 1ee3361c (2026-12-28, the commit after 1ee3361c)

The independent review of 1ee3361c (an internal agent review, not an external audit) returned **CHANGES REQUIRED** on seven findings: one should-fix (high), one should-fix or register row, and five notes. The changes it checked work and it found no regression; the first finding says the defect M1 was meant to close still happens through another button. This is what was done for each. The review has not seen these changes.

| Finding | Change | Verification |
|---|---|---|
| 1 (should-fix, high): the prepared Excel workbook and evidence package were kept inside `excel_studio_safe_result` and saved; one click pushed a 38,000-row table out | The page keeps the files under `excel_studio_safe_files` (left out of the workspace), tagged with the signature and revision of the result; `set_series` raises the revision; files that an older version saved inside the result are dropped when the page opens it. `prepare_exports(result)` keeps its old behaviour for other callers; the page uses `build_export_files` | Reproduced here on 1ee3361c first (7,099,509 bytes and the table restored before the click; the table left out after it). Four new tests; on 1ee3361c three fail and one passes (a guard); three planted faults, three caught |
| 2 (should-fix, or a register row): copies of one table push the table itself out of the saved workspace | Over the limit, a copy goes first: a large value whose stored text equals that of an earlier name, and `industrial_workbook_current_df` while `industrial_workbook` is kept (`workspace_snapshot._copies`). A workspace that fits is saved as before. Recorded under R2-37, not as a new row | Both cases reproduced here on 1ee3361c (the workbook left out and its copy kept; a 4.2 MB table pushed out by an import held under five names). `tests/test_saved_copies_are_left_out_first.py`, 8 tests, four fail on 1ee3361c; five planted faults, five caught (one test had to be made stronger first) |
| 3 (note): the forward SQL takes EXECUTE from every other role that had it through PUBLIC | The header of the forward file and D-17 say so, and that nothing in `supabase/` calls these functions in SQL (read) | `test_the_proposal_takes_the_right_from_every_other_role_that_had_it_through_public`; fails when the REVOKE from PUBLIC is removed |
| 4 (note): D-17 option B may be impossible on the hosted project | D-17 and the file header say what happens then (the file stops at its check and changes nothing) and what is left to decide. Marked not verified | Not testable here; no claim about the platform beyond "not verified" |
| 5 (note): two parts of the SQL check had no test that could fail | A group that holds EXECUTE for only one browser role (both roles), and an event trigger that takes the grant from `service_role` back | Three new tests; each fails when its part of the check is removed |
| 6 (note): the policy check missed a member that does not inherit its group | The policy check asks `pg_has_role(browser, role, 'MEMBER')` | New test with `GRANT ... TO anon WITH INHERIT FALSE, SET TRUE`; fails with `'USAGE'` |
| 7 (note): wording | "Independent review" now says "internal agent" in R2-37, R2-38 and D-17; the liveviz comment and the line above say "not needed" and why; both SQL files print a notice and do nothing when pgcrypto is not installed | Two new tests (both files) |

**A first full run found two failures in my own new tests, and they were corrected.** The first run of all files on four workers (`-n 4 --dist worksteal`, 590 s) gave 5,990 passed, 56 skipped and 2 failed. Both failures were controls in `tests/test_prepared_exports_not_saved.py` that the second fix had made unrealistic, not faults in the product: one stored the same chart text under twelve names (the new rule treats that as copies and keeps the table; twelve modules draw twelve different charts, so the control now uses twelve different texts), and one expected the table to be left out of an over-limit session, where the new rule now leaves out the copies of the import first and keeps the table (the control now expects that something is left out, and the assertion after the click is stricter: nothing at all is left out). Nothing was skipped or deleted, and the corrected tests can still fail: the two test files for this answer (`test_prepared_exports_not_saved.py` and `test_saved_copies_are_left_out_first.py`), run after the correction on a clean `git archive` export of 1ee3361c, fail seven tests (three and four) and pass 16; on the fixed tree all 23 pass. The whole suite was then run again.

**Checks run:** `ruff check .` clean; full suite **5,992 passed, 56 skipped, 0 failed (185 test files in three parts run at the same time, 861 s)**; PostgreSQL files, each on a freshly made database on PostgreSQL 16.16: **76 passed** (1 + 5 + 20 + 1 + 4 + 41 + 4); the test files that read the documents, run after the records were written: 973 passed, 0 skipped; map and matrix `--check`, 0 problems.

**What this needs to deploy:** the app only (a Streamlit redeploy). No Edge Function change and no migration. The two review-only SQL files are **not** in `supabase/migrations`.

**Not done, owner only:** push, merge, deploy, applying any migration, checking where pgcrypto is installed and which role owns its functions on the hosted project, and which roles there use it (D-17). No review has seen these changes: a new review of the exact commit is the next step and **nothing here is called independently reviewed**.


### Answer to the review of 886b5035 (2026-12-28, the commit after 886b5035)

The review of 886b5035 was made by an internal agent (not an external or independent audit). Verdict: **APPROVED WITH NOTES (provisional)**, with two should-fix defects, one note on wording and one on evidence. Its tools allowed only `git diff` and `git status`, so it ran no test and opened no run log: it confirmed none of the counts in this log, which are mine. I did not set an effort level for it, so it ran at the agent's default effort (R2-20 stays open). It has not seen the changes below.

| Finding | Change | Verification |
|---|---|---|
| 1 (should-fix): `_copies` marked `industrial_workbook_current_df` a copy of `industrial_workbook` whenever both names were present; an import writes its table under the first name and leaves the second as it was | The sheet is a copy only when its stored text is inside the stored text of the workbook (`workspace_snapshot._copies`) | Reproduced here on 886b5035 first (a sheet that the workbook does not hold was left out). New test `test_a_sheet_the_workbook_does_not_hold_is_not_a_copy_of_it` fails on a clean export of 886b5035; its first version passed there (the put-back hid the difference) and was changed |
| 2 (should-fix): which of the five names stayed depended on which page ran first; the main name could be left out, and the next sign-in said "No shared dataset" with the table in the workspace | Of the names that hold one text, the first of `shoir_lineage.SHARED_TABLE_KEYS` stays, then the first in the session | Reproduced here on 886b5035 first. `test_the_main_shared_name_is_the_one_that_stays_whatever_order_the_session_was_built_in` (three orders) and `test_an_import_after_the_workbook_page_was_opened_keeps_the_shared_dataset_over_the_limit` (through the real save, then `data_context`). The three new tests fail on 886b5035 (3 failed, 8 passed), the file passes here (11); two planted faults, two caught. No code reads the other four names by subscript, so a missing name cannot raise `KeyError` (`shoir_first_steps` and `shoir_live_visuals` read them with `.get` behind a type check; this was added in the answer to the verification of 71906e32) |
| 3 (note): D-17 still said "the independent review of e2e0b922" although the table above said the lines were qualified | The word "independent" is dropped for the internal agent reviews in R2-37, R2-38 and D-17, which now say "internal agent review". The line about an outside penetration tester is unchanged: that one is an outside party | The wording claim in row 7 of the table above was not fully true when I wrote it: one D-17 line was missed. Checked by reading the three places |
| 4 (note): the tag of a prepared file is a counter | No change. Where could a result be replaced while the files stay? Sign-out deletes every session key (`app.py` line 10); "Open the newer version" clears everything except the sign-in keys (`workspace_recovery.clear_workspace_values`); a new or a failed upload removes the files (`_clear_previous_upload`, `_record_upload_failure`). I found no path that keeps the files and changes the result | Read, not tested: no test would fail without a change. The counter is safe only while those three hold; a random token per result would not depend on them. Recorded as a limit in R2-37 |

**Checks run:** `ruff check .` clean; full suite **5,995 passed, 56 skipped, 0 failed (185 test files, 4 workers, 615 s)**; PostgreSQL files, each on a freshly made database on PostgreSQL 16.16: **76 passed** (1 + 5 + 20 + 1 + 4 + 41 + 4); the test files that read the documents, run after the records were written: 973 passed, 0 skipped; map and matrix `--check`, 0 problems.

**What this needs to deploy:** the app only (a Streamlit redeploy). No Edge Function change and no migration. The two review-only SQL files are **not** in `supabase/migrations`.

**Not done, owner only:** push, merge, deploy, applying any migration, checking where pgcrypto is installed and which role owns its functions on the hosted project (D-17), and any external review. No review has seen these changes, and nothing here is called independently reviewed.


### Answer to the QA verification of 71906e32 (2026-12-28, the commit after 71906e32)

The check of 71906e32 was made by an internal QA agent (not an external or independent audit). Verdict: **CONFIRMED WITH NOTES**: no must-fix, one should-fix, six notes. Unlike the earlier review of 886b5035, it ran the tests itself: it confirmed that the three new tests of that round fail on the parent and the eleven pass on 71906e32, that a workspace that fits is saved byte for byte as before, that 200 existing tests still pass, and the figures in this log. I did not set an effort level for it, so it ran at the agent's default effort (R2-20 stays open). It has not seen the changes below.

| Finding | Change | Verification |
|---|---|---|
| 1 (should-fix): when the workbook had to go as well, the put-back restored copies smallest first, so a sheet that was the only place its table was saved stayed out while redundant copies of the import were saved | `workspace_snapshot.build_snapshot`: a copy that no kept name holds any more comes back first, before the copies whose table is still saved and before earlier versions; the rest come back smallest first (new helper `_holders`) | Reproduced here on 71906e32 first, with the QA agent's script at the real limit of 7,900,000 bytes: 6,556,437 bytes saved and the sheet lost. After the change the same input saves 7,735,038 bytes and keeps the sheet. Two new tests, `test_a_sheet_that_nothing_else_holds_comes_back_before_a_copy_of_a_table_that_is_still_saved` (plain values, sizes worked out in the test) and `test_a_sheet_the_workbook_page_shows_is_saved_when_the_workbook_has_to_go` (through the real save and sign-in), fail on a clean export of 71906e32 (2 failed, 11 deselected) and pass here (the file: 13 passed) |
| 2 (note): the main shared name can still be the one that goes: below 50,000 bytes (a table is then never a copy), and in a window of 12 bytes of limit | No change. Recorded as a limit in R2-37 | Reproduced on the fixed tree with the QA agent's script: five names of a 49,900-byte table with room for two lose `universal_active_dataset`; for a 60,000-byte table the window is the limits 60,082 to 60,093. The next sign-in then says "No shared dataset" while the table is in the workspace under another name |
| 3 (note): a sheet that differs from the workbook's by one cell is not a copy, so over the limit the whole workbook goes and the changed sheet stays | No change. Recorded as a limit in R2-37 | Reproduced on the fixed tree with the QA agent's script at the real limit: left out `industrial_workbook` |
| 4 (note): R2-37 said that `shoir_first_steps` reads only the main name | Corrected in R2-37 and in the row for finding 2 of the answer to 886b5035 above: it reads all five names with `.get` behind a type check, and `shoir_live_visuals` reads one of them with `.get`. No code outside the tests reads one of the other four by subscript | Read: `shoir_first_steps.py` lines 39, 45 and 54, and a search of the `.py` files for subscript reads of the four names (none outside the tests; the one hit is a list of names in `shoir_live_visuals.py`) |
| 5 to 7 (notes): the agent marked them as needing no action or as limits already recorded | No change | Not repeated here |

**Checks run:** `ruff check .` clean; full suite **5,997 passed, 56 skipped, 0 failed (185 test files, 3 workers beside the PostgreSQL files, 744 s)**; PostgreSQL files, each on a freshly made database on PostgreSQL 16.16: **76 passed** (1 + 5 + 20 + 1 + 4 + 41 + 4); the test files that read the documents, run after the records were written: 973 passed, 0 skipped; map and matrix `--check`, 0 problems.

**What this needs to deploy:** the app only (a Streamlit redeploy). No Edge Function change and no migration. The two review-only SQL files are **not** in `supabase/migrations`.

**Not done, owner only:** push, merge, deploy, applying any migration, checking where pgcrypto is installed and which role owns its functions on the hosted project (D-17), and any external review. No review has seen these changes, and nothing here is called independently reviewed.


### Answer to the review of d96ae3e8 (2026-12-29, the commit after d96ae3e8)

The review of d96ae3e8 was made by an internal agent (not an external or independent audit), started at high effort. Verdict: **APPROVED WITH NOTES (provisional)**: no must-fix, one should-fix, six notes. It could run no code (its rules allowed only `git diff` and `git status`, and the harness cut its last searches), so every count in this log is mine, and the randomized comparison, the neighbouring tests and the page check that it asked for were done here. R2-20 stays open. It has not seen the changes below.

| Finding | Change | Verification |
|---|---|---|
| S1 (should-fix): the rescued sheet is replaced by the demo sheet when the workbook page is opened, and the records did not say so | No change to the page. Recorded as limit 3 in R2-37 and as a row in D-15 (owner decision) | Observed here, not only read: a session that holds only `industrial_workbook_current_df` (3 x 2), page drawn with AppTest from a scratch folder: afterwards the sheet is the 4 x 4 demo sheet |
| N1: two earlier versions with the same large text counted as holders of each other, so one of them could come back before a sheet that nothing else holds | `build_snapshot`: earlier versions are left out of the holders | New test `test_an_earlier_version_that_looks_like_another_never_comes_back_before_a_sheet_that_nothing_else_holds` fails on d96ae3e8 (1 failed, 13 deselected; my first version of it, with a limit of 200,000, passed there and was changed) and passes here (the file: 14 passed) |
| N2, N3 (notes): the new order can leave out an earlier version that the old order kept, and can save fewer bytes in total | No change; intended. Recorded as limit 4 in R2-37 | The random comparison: a table lost that 71906e32 kept in 38 of 1,500 workspaces, all earlier versions; the sheet is never lost where 71906e32 kept it |
| N4 (note): a case where working out the order again differs from working it out once | Went away with N1 | I could not build another; no test covers the difference (said so in R2-37) |
| N5 (note): the size allowance is 64, an empty snapshot is 66 | No change; recorded as limit 5 in R2-37 | Seen in the random run: 4 empty workspaces with a limit under 66 bytes, in 71906e32 as well |
| N6 (notes): the records said "five names" for four; the older register rows say "independent review" | Wording corrected in R2-37. The older rows are part of the D-15 question about `INDEPENDENTLY_VALIDATED` (row extended) | Read |

The random comparison, in numbers: a random comparison of 71906e32 and the fixed tree over 1,500 workspaces (a script outside the repository, fixed seed): the same result in 1443; the sheet kept where 71906e32 lost it in 57 and never the other way round; a table lost that 71906e32 kept in 38, all of them earlier versions; every name either kept or listed as left out, in all 1,500; the saved text more than 2 bytes over the limit in 4 (empty workspaces with a limit under 66 bytes), as in 71906e32.

**Checks run:** `ruff check .` clean; full suite **5,998 passed, 56 skipped, 0 failed (185 test files, 3 workers beside the PostgreSQL files, 770 s)**; PostgreSQL files, each on a freshly made database on PostgreSQL 16.16: **76 passed** (1 + 5 + 20 + 1 + 4 + 41 + 4); the test files that read the documents, run after the records were written: 973 passed, 0 skipped; map and matrix `--check`, 0 problems.

**What this needs to deploy:** the app only (a Streamlit redeploy). No Edge Function change and no migration.

**Not done, owner only:** push, merge, deploy, applying any migration, D-17 checks on the hosted project, and any external review. No review has seen these changes, and nothing here is called independently reviewed.

## 2026-12-29: the `www.google.com` connection seen during the full suite (R2-37)

Cause found, not fixed. The tests in `tests/test_chart_export_offline.py` that draw a real picture start `/usr/bin/google-chrome` through kaleido, and the session proxy refuses two connections to `www.google.com`. A bare headless Chrome or Chromium driven by Playwright makes none. kaleido (through choreographer) starts the browser without `--disable-background-networking` and has no option to add a flag, so this is the browser's own background traffic. The chart page itself names no outside host (the tests check that). Recorded in the residual risk of R2-37. A fix needs a change to how the browser is started; the owner decides (D-15).

## Claim scan, digital twin, investor demo and static tables (2026-12-30, working tree on 1e7b4189; owner to confirm before release)

| Change | Verification |
|---|---|
| **Customer-visible.** Digital twin block (Live Industrial Digital Twin, Digital Twin & Discrete-Event Simulation, Predictive Maintenance Digital Twin, Industrial Simulation Lab): "Connected Digital Twin" / "Live State" / "Synchronize current state" are now "Stored twin state" / "Stored State" / "Update twin state from stored readings". The state is the newest stored reading of each metric for each asset, each with its time and its source. A reading whose source says simulated or sample never replaces a reading from another source, so the three sample rows of the screen cannot cover a real reading (found by the independent review). A time must be written year-month-day (`2026-01-05 08:00`; no offset means UTC); other forms are named and left out. Nothing is stored when no reading can be used, and a second press with nothing new adds no snapshot. The export sheet is "Digital Twin Stored State". Before: the table could only be filled by the button itself, and the button said "synchronized" and stored an empty snapshot | `tests/test_enterprise_layer.py` (9 new), `tests/test_screen_claims_are_backed.py` (1 new, fails on the old code) |
| **Customer-visible.** Investor demo: no time saving is held. The visitor types two times and sees the difference worked from them; with no cost the ROI shows "n/a" and not a ratio on an invented 1 | `tests/test_no_fixed_time_saving_claims.py`, `tests/test_safety_and_monitoring_outputs.py` (4 new) |
| **Customer-visible.** Live Industrial Digital Twin readings: "Store these readings" stores each complete reading once and names each row it could not store; the Dispatch tab lists only a schedule that was built | `tests/test_platform_calculations.py` |
| `st.table` is made safe to download and copy like `st.dataframe`. `st.data_editor` stays as the person typed it | `tests/test_safe_table_display.py` (1 new, fails without the change) |
| `scripts/scan_modules_through_search.py` and its tests; the claim test also checks that no file in `scripts/` names the competitor product (V7-030) | `tests/test_scan_modules_through_search.py` (23; the scan also refuses to run when a database address or a secrets file is present), `tests/test_no_fixed_time_saving_claims.py` |
| REQ-040 and V7-030 rows reworded to what was done and what is left; matrix and traceability map regenerated | `scripts/build_completion_matrix.py --check`, `scripts/build_traceability_map.py --check` |

Module names were not changed (D-18). Nothing was deployed and no migration was applied.

## Process-rule check and outside-party kits (2026-12-30, after 0fc9f44c; documents only, no code)

| Change | Verification |
|---|---|
| `PROCESS_RULES_CHECK.md`: the rules of CLAUDE.md checked one by one, with the command or test for each and the rules a command cannot check | The commands were run on `0fc9f44c`; two fixes of the previous commit were removed and restored to show that their tests fail without them |
| `OUTSIDE_PARTY_KITS.md`: usability session script, assistive-technology review kit, SSO/SCIM/MFA test plan, questions and missing facts for counsel, vendor sandbox access list. Prepared, not used; no result in any of them | File references checked to exist; the product facts quoted (SSO and MFA are a configuration surface, no SAML or SCIM code, the accessibility gaps, the connector levels) were read from the repository |
| 12 Category D rows now name the kit that serves them instead of "Usability script." or "Test plan." | `build_completion_matrix.py --check`, `build_traceability_map.py --check`: 0 problems |

No status was changed. Each of these rows still waits for a person outside the product.

## Studies, the study workspace and the account screens (2026-12-30, after fae7cf1d)

| Change | Verification |
|---|---|
| **Customer-visible.** "Your studies" on the New study page: open, duplicate, archive, bring back and delete (delete after a ticked box; a study with a research protocol is archived, not deleted). Opening a study brings back its title, objective and scenario table (V7-125) | `tests/test_studies.py` |
| **Customer-visible.** Unified Study Center: sample figures are labelled next to the numbers, no data check is shown without a dataset, the downloads hold only what the user brought; a run is recorded once per change, not on every redraw; saving an empty table says nothing was saved (V11-100 to V11-102) | `tests/test_unified_workspace.py` |
| **Customer-visible.** Sign-up has a payment-reference field, refuses nothing silently and keeps both fields inside the account service's limit (V11-93, V11-99) | `tests/test_sign_in_and_password.py` |
| **Customer-visible.** Plant-floor drawing, header dataset name, file names recorded on import, plan-only page links, a line chart without an unnamed empty layer and wrapping code boxes (V11-94 to V11-98) | `tests/test_app_calculations.py`, `tests/test_application_shell.py`, `tests/test_page_links.py`, `tests/test_screen_accessibility.py`; a browser run with axe-core on the five rechecked pages showed no finding |
| **Customer-visible.** A module screen with no imported file says that a tool's starting values are examples, and so are results calculated from them | `tests/test_application_shell.py`; one module opened through the app's search shows the line |
| Documents: `docs/USER_GUIDE.md` with three tutorial scripts, `DESIGN_PARTNER_KIT.md` (drafts, nothing sent) | `tests/test_user_guide.py`, `tests/test_pilot_package.py`, `tests/test_package_claims.py` |

**What this needs to deploy:** the app only. No Edge Function change and no migration.

## Staging account-service candidate and records (2026-12-30; nothing pushed, deployed or applied)

Staging was read, not changed. Production was not read.

- `docs/enterprise/proposed_functions/REVIEW_ONLY_staging_96029ce3_security_fixes.patch`: the eight account-service
  fixes put onto the code staging runs, with three defects fixed (R2-39 record-key check, R2-40 refusals answered as
  500, R2-42 a label with the Research Pack read as the pack alone). Staging's function is from an unmerged branch (R2-41); dossier section 12 asks the owner which
  function to keep.
- Register R2-39 to R2-42 added, R2-38 updated with where pgcrypto is on staging. Map 618 rows, matrix 364.
- Checks: patch applies cleanly to `96029ce3`; `deno check` and 69 Deno tests pass on the result (in-memory stand-in,
  no live service). Full Python suite 6,274 passed, 56 skipped, 0 failed. The 56 were then run on a temporary local
  PostgreSQL 16: 56 passed. The document tests run again after the records: see the evidence index. `ruff check .` clean.
- Two more staging findings: R2-43, a storage rule that lost `AS RESTRICTIVE` (review-only SQL and rollback in
  `proposed_migrations/`, three new tests; 44 tests of the file pass on a local PostgreSQL 16), and R2-44, the backup
  reader's read access to every table (proposal in the runbook). An earlier line of the dossier said that role could
  list stored files; it cannot. Map 620 rows, matrix 366.

## Fixes from the review of the study screens (2026-12-30, after 0da3c42a; nothing pushed, deployed or applied)

An internal agent review of the two commits before this one returned "changes required" with seven findings. It is not an
external review.

| Change | Verification |
|---|---|
| **Customer-visible.** "Save Scenario Set" keeps the whole table (V11-103); a button saves into the open study, a second one saves a new study (V11-107); a copy of a research study can be deleted (V11-108) | `tests/test_studies.py`, `tests/test_unified_workspace.py` |
| **Customer-visible.** Sample data is told from the customer's own by how it was loaded (V11-104); opening a study shows no other study's dataset (V11-106) | `tests/test_unified_workspace.py`, `tests/test_studies.py` |
| **Customer-visible.** Uploads in the Data Platform and the study workspace are recorded; the header note claims no more than that (V11-105) | `tests/test_application_shell.py` |
| Test gaps: the study list is now checked for another account inside the owner's file; a guide name must be a whole label of the app; a "Studies" part was added to the user guide | `tests/test_studies.py`, `tests/test_user_guide.py` |

A browser run of `0c8badb4` then showed V11-105 half fixed: the header is drawn before the tool, so it named the upload only
after the next click. Both uploaders now record the file in the uploader's own callback, after the same content check.
Chromium, a fake account service, 127.0.0.1 only: sign-in, create a study, open it, save, upload, save scenarios, then a
390 px wide screen. No page error or exception, no sideways scroll, and the header named the upload at once.

Two edits of the earlier commit in `shoir_excel_studio.py` are in a screen that the application does not call: the live
Excel screen is `shoir_excel_runtime.py`, which already recorded its imports. They change nothing that a customer sees.

**What this needs to deploy:** the app only. It adds one table to each account's record file.

## Fixes from the second review of the study screens (2026-12-30, after 2cd1d005; nothing pushed, deployed or applied)

A second internal agent review, of `0c8badb4`, returned "changes required". It is not an external review. It refuted two
claims of that commit: sample figures could still be taken for the customer's, and a study could take another study's title.

| Change | Verification |
|---|---|
| **Customer-visible.** A study keeps its own title and objective (V11-109); removing the sample keeps the starter rows marked as sample (V11-110); a workspace saved by the earlier release takes the source recorded for its shared table (V11-111) | `tests/test_study_and_dataset_provenance.py` |
| **Customer-visible.** Opening Home never replaces the shared dataset; **Use this sheet in the tools** does it on request, and the built-in workbook rows are recorded as sample data (V11-112); an empty first sheet is passed over (V11-113) | the same file |
| **Customer-visible.** Two stored versions of a scenario table are not mixed and values keep their type (V11-114); the save buttons are right at once (V11-115) | the same file |
| **Customer-visible, found by a browser run after the review.** The study just created is the one chosen in the list (V11-116); after a change of section the module list no longer sends the old module back, which lost an upload on Home (V11-117) | the same file, and a Chromium run |
| **Customer-visible.** A file uploaded in the Operating System is the shared dataset (V11-118) | the same file |

The browser run used Chromium, a fake account service and 127.0.0.1 only: two studies, an upload in each place, Home before
and after. No page error or exception. The table of saved scenarios now has its own row number; it exists only in commits that
were never deployed, so no migration is needed.

## Fixes from the third review, of the working tree (2026-12-31, same commit as the section above; not re-reviewed)

A third internal agent review read the uncommitted change and returned "changes required". It ran nothing and it is not an
external review. The fixes below are in the same commit as the section above. **No review has seen them.**

| Change | Verification |
|---|---|
| **Customer-visible.** The rule for a workspace of the earlier release now also applies to an export made before the Study Center was opened, and unchanged built-in workbook rows that that release recorded as imported are corrected to sample data on every page (V11-111, V11-112) | `tests/test_study_and_dataset_provenance.py` |
| **Customer-visible.** A file's name and SHA-256 are used only for a sheet that still holds what the file gave (V11-119); unchanged built-in templates are recorded as sample data, and **Remove sample data** also takes built-in rows out (V11-112) | the same file |
| **Customer-visible.** A title or objective typed and not saved stays after the next sign-in (V11-109); a file without data rows is no longer reported as loaded (V11-122); a new study takes no dataset or decision of the study that was open (V11-121) | the same file |
| **Customer-visible.** Picking a module in **Recent modules** opens it (V11-120). It did nothing before this change and also in `0da3c42a` | the same file |
| A record file made by `0c8badb4` to `2cd1d005` has no row number in the table of saved scenarios and could not be read; it is now ordered by SQLite's own row number (V11-114) | the same file |
| **Customer-visible.** A module opened from the Workbench section, such as the workbook from Home's **Open Industrial Workbook** button, stays open at the next click (V11-123). It left for the tool directory before this change and also in `0da3c42a` | the same file |

Found while fixing, **not fixed**: the command dock (`render_global_product_dock`) is imported by `app.py` and never drawn,
and its **Open** button would not register a click.

## Fixes from the fourth review, of dec02cc1 (2026-12-31; nothing pushed, deployed or applied)

A fourth internal agent review, of `dec02cc1`, returned "changes required". It could run no test, only read the code. It is
not an external review. The full suite on a copy of `dec02cc1` ended with exit code 0.

| Change | Verification |
|---|---|
| **Customer-visible.** A sheet of the workbook that still holds an example row, after sorting, deleting rows or adding columns, is shared as sample data; the workbook screen, the XLSX and the ZIP say how many it holds (V11-125) | `tests/test_study_and_dataset_provenance.py` |
| **Customer-visible.** Save as a new study starts with no decision; a chosen scenario and its reason do not move to another study; after the open study is deleted the next one takes nothing of it (V11-126) | the same file |
| **Customer-visible.** The exact starter and sample tables saved by an earlier commit with no mark are read back as sample data (V11-110) | the same file |
| **Customer-visible.** A module opened by search or Recent modules from another section stays open at the next click (V11-124). The reviewer foresaw it; a browser run showed it on `2cd1d005` too | the same file, and a Chromium run |

The sentence above that a new study takes no dataset of the open one is about the **New study** page. **Save as a new study**
keeps the dataset on screen and records it for the new study.

**Known and not changed:** text typed and not saved is cleared when another module is opened in the same session.

### The same review, second look, at 19a327d8 (answered in the next commit)

"Changes required": one blocker and four smaller points.

| Change | Verification |
|---|---|
| **Customer-visible.** A workspace of the earlier release that shared a sorted or extended template as imported data is corrected to sample data (V11-125) | `tests/test_study_and_dataset_provenance.py` |
| **Customer-visible.** A column renamed only in case, spaces or punctuation still matches; the workbook warning is about the sheet shown; Save as a new study takes no decision text; a deletion that fails leaves the screen as it was (V11-125, V11-126) | the same file |

**Known limit, not fixed:** a sheet counts as the user's own once a template column is removed or renamed to a different
word. An origin mark on the sheet would have to be removed again when the user types their own data over the examples, and
there is no reliable sign of that. The section menu was checked in Chromium across a page change and stayed where it was.

The re-check of `201455e0` returned "approve with notes" (read only, no test run). Its two code notes are answered in the
next commit, which **no review has seen**: template rows that an earlier commit put under a file name are sample data, and a
file of the user that holds an example row is no longer relabelled after a study is opened (V11-125). The current code now
marks each dataset record it makes; a record without the mark is checked for example rows.

## Review of c738a114 and d1f044d7 (2027-01-01; nothing pushed, deployed or applied)

An internal agent returned "approve with notes" for `d1f044d7`. It read the code and ran nothing. This also corrects the
paragraph above, which said no review had seen `c738a114`, and narrows what it said about relabelling: that holds for
records written by the current code.

| Change | Verification |
|---|---|
| **Customer-visible.** A file in a workspace saved by an earlier commit that still holds an example row keeps its file name in the sample-data label, so the customer can load it again (V11-125) | `tests/test_study_and_dataset_provenance.py` (failed before the change) |
| The mark on a dataset record holds the record's version, so a mark left behind after a rollback does not cover a later record (V11-125) | the same file (failed before the change) |
| The code comment no longer says the record went through the example-row check | none (comment) |

The reviewer did not open seven places that publish a dataset and asked for them to be checked. They were read here: the
module import, module file loading, the two Excel studio hand-offs, the safe Excel studio and the enterprise publish step
all publish a file the customer uploaded. The two others mark their table as demo data or as contract-checked records.

A second look at this fix returned "approve with notes" (read only) and found one older, major defect, fixed with it:

| Change | Verification |
|---|---|
| **Customer-visible.** A module copy of shared template, starter or demo rows is labelled sample data in the panel and in its export, and cannot be applied to the tool's own input tables (V11-127) | `tests/test_module_parity.py`, `tests/test_first_steps.py` (failed before the change) |
| **Customer-visible.** The fallback module screen warns that template or demo rows are sample data (V11-127) | `tests/test_first_steps.py` (failed before the change) |
| **Customer-visible.** The file name is also kept for an older record that has no file hash (V11-125) | `tests/test_study_and_dataset_provenance.py` |

Two limits of V11-125 are now written down: uploaded files are not checked for example rows, and a mark does not notice
rows that an older release puts under the same file version after a rollback.

**Still true:** such an older record loses the file's hash and is not exported as the customer's data until the file is
loaded again.

## Two GitHub checks on the pull request into main (2027-01-01)

The two PostgreSQL jobs install no app packages and had not run on this branch. `tests/conftest.py` loaded Streamlit
before every test, so both failed before the first assertion.

| Change | Verification |
|---|---|
| `tests/conftest.py` puts page replacements back only where Streamlit is installed | the replay job's test on a local PostgreSQL 16 with only `pytest` and `psycopg2-binary`: 1 passed |
| The transaction job installs `requirements.txt`, because `test_direct_postgres_tables.py` runs the app's own modules. No check was removed or skipped | the job's four files on a local PostgreSQL 16: 12 passed |

## Before the merge: existing tables keep their permissions (2027-01-01)

The direct PostgreSQL route closed its six tables to Supabase's public roles at every start, including tables that were
already there. A merge into `main` must not change who may use live tables.

| Change | Verification |
|---|---|
| `durable_account_store.py` closes the tables it has just created. Older tables are closed only with `SHOIR_LOCK_DIRECT_TABLES=1` or `lock_tables = true` | `tests/test_direct_postgres_tables.py` on a local PostgreSQL 16, with and without the switch |
| The blank studio labels its own example rows as sample data, also unchanged rows that an earlier release saved without a source | `tests/test_first_steps.py`, which failed before the change |
| A change to `tests/conftest.py` or `tests/disposable_postgres.py` now starts both PostgreSQL workflows. A change to `tests/migration_replay.py` starts the migration replay | the workflow files |

## The full suite outgrew the GitHub time limit (2027-01-01)

Two jobs with a 15 minute limit were cancelled after 30 % of the tests, which ran on one process.

| Change | Verification |
|---|---|
| The four workflows that run the whole suite run it on four workers with `pytest-xdist` 3.9.0, as `requirements-tested.txt` pins it. Six files with time limits run afterwards on one process, because a limit failed on GitHub when workers shared a core. The two 15 minute limits are 60 | `tests/test_ci_runs_every_test.py`: a file left out of the parallel step is run in the other. Locally the two steps collect 6,149 and 294 tests, together all 6,443 |

## One dependency advisory accepted (2027-01-01)

CVE-2026-137940 in Pillow was published with no fixed release. An `ImageMath` divide or modulo on a crafted image can
crash the process. The owner chose to accept it for this release.

| Change | Verification |
|---|---|
| The dependency audit ignores this advisory and no other. Remove the exception when Pillow releases a fix | `tests/test_accepted_advisory.py` fails if the app's code names `ImageMath` or the audit ignores anything else. No installed library other than Pillow referred to `ImageMath` in the local environment |
