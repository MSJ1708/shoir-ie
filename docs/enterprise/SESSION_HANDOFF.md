# Session handoff

## Checkpoint 2026-12-27: follow-up directive to finish every accessible requirement. Read this first

This is the checkpoint the directive asks for. `PROMPT_REQUIREMENTS_TRACEABILITY.csv` is the requirements register and `ENTERPRISE_GAP_REGISTER.csv` the defect register;
no second register was made. Where the two disagree, the CSV files win.

- **Branch:** `claude/friendly-ritchie-2x5tdv`, pushed. Not merged, no pull request, no deployment, no migration applied, no customer data touched.
- **Full suite:** e9c64408: 5,519 passed, 15 skipped, 0 failed (two halves); 90.5 % of the critical lines were run (TEST_EVIDENCE_INDEX.md). Only commits after e9c64408 (documents) are not covered by a full run.
- **This portion:** V11-91 messages that survive the rerun; V11-92 (review fixes: work items picked by what they are, registration is closed without the account service (the owner's choice; local development opts in and the screen then says it is kept only on this server), a missing table is not a read failure, connector IDs); V11-42 test; the load check keeps the compiled script like a hosted server (V11-43 measured again: 20 people 2.0 s per rerun instead of 3.5 s on the same machine).
- **Independent review:** three read-only rounds on 43047e9d to a3502261. All said APPROVE WITH NOTES, ran no tests and read only part of the diffs; the findings were checked by reading the code and fixed with tests that fail without the fix (V11-92; the third round's in a262602c).
- **Counts in the registers:** requirements: 235 in progress, 41 process rules, 27 implemented, 14 blocked, 9 not started, 2 deferred, 1 verified. Gaps: all 21 critical and 109 of 111 high are TEST_PASSED; the other two high ones are SEC-33 (blocked, details kept outside this public repository) and SEC-15 (implemented, active only after the edge function is deployed).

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
