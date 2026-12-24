# Session handoff

## Execution state: V11.4, unattended portion (2026-12-24). Read this first

- **Branch:** `claude/friendly-ritchie-2x5tdv`. Last code commit `e5737101` (fixes after the second review of the series
  chooser), pushed. Not merged, no pull request, no deployment, no production migration, no change to customer data.
- **Evidence for e5737101:** full suite 2,742 passed, 5 skipped, 0 failed (two parallel halves); PostgreSQL files 3, 1 and 1
  passed on a fresh disposable `shoir_test`; ruff clean; 17 of 17 breaks of the new code caught by a test; of 36 new tests 25
  fail on `fa4cfcf2` and 11 are guards that already passed. No real-browser check of these changes.
- **Independent review of e5737101** (Opus, read-only; its rules did not let it run code): changes required, 11 findings. **All
  11 were then reproduced by running the committed code:**
  - N1 products that change with the calendar (rig A in January, B in February; one rig per year) are forecast as one series.
  - N2 five interleaved rigs over 12 rows are forecast as one, with an untrue note ("nearly every value is different").
  - N3 "Lead Time" and "Downtime" are offered as the time column, and the first becomes the default.
  - N4 the monitoring choice stays empty when a table with several machines arrives: the machines are pooled, no warning.
  - N5 a column set aside for one table stays set aside for the next table, without a word.
  - N6 an older forecast is relabelled with whatever KPI is selected now.
  - N7 numeric codes that alternate, a name that alternates with blanks, and two blocks: forecast with no note.
  - N8 whole-number readings under "Fan" (10 different in 12 rows) are taken as fan names, so the fault is not assessed.
  - N9 "Machine ID", "Site" and "Plant" with one reading each are compared with one another.
  - N10 the Excel note on series too short to check counts rows, not readings.
  - N11 "Pump A" and "pump a" are two series.
- **In progress:** an Opus builder agent is fixing N1 to N11, with tests that fail before the fix, in the working tree. The work
  is **not committed until it has been checked**. If this container is lost, start again from the list above.
- **Exact next actions:** (1) check the builder's work (both halves of the suite, PostgreSQL files, ruff, breaks of the new code,
  new tests failing on `e5737101`), commit, push. (2) Independent review of that commit by an agent that can run code
  (`shoir-13-independent-qa`; AutoMode's reviewer may only run `git diff` and `git status`). (3) V11-15 for the Excel studio: the
  user's own choice of the series column and a preview of the groups, for the outlier review, profile, quality register and field
  table (`shoir_excel_studio.py`: `_quality_review_register`, `_enhanced_profile_dataframe`, `_field_intelligence_rows`,
  `_excel_extended_outlier_findings`, refreshed by `_excel_refresh_governance`; the screen in use is `_excel_render_v2`), then the
  control chart (`shoir_live_visuals.py`, about line 971) and the twin alerts (`shoir_enterprise_services.py`, about line 345).
  (4) V11-16: the import failure still shows an exception name ("Import failed safely: ValueError: ..."). (5) Go through every
  open row of `PROMPT_REQUIREMENTS_TRACEABILITY.csv`. (6) Final acceptance on the final commit.
- **Controlling text not at hand:** the V11.4 master prompt and annex are not in the repository and were lost from this session
  when its context was compacted. Until they are attached again, requirements are worked from the traceability register.
- **AutoMode, checked without extra model calls:** routing is on and its records agree with the session record. The main session is
  configured for Opus 5.6 but served by **Sonnet 5.5** (367 requests at high effort, 2 at medium, 17 at max); worker agents ran on
  Opus 5.6 (62 requests). Cause: AutoMode 0.12.0 has the ids `claude-haiku-5-5`, `claude-sonnet-5-5` and `claude-opus-5-5` written
  into its ladder (`hooks/lib/authority.ts`, line 16), and no setting or environment switch changes them. A lasting fix is a change to
  the plugin's source in the owner's AutoMode marketplace; the synced copy in this container was not edited. The plugin reports that
  the effort actually applied cannot be observed.
- **Needs the owner's authorisation:** merging, deployment, production migrations, admin credentials, and a change to the AutoMode
  plugin in the marketplace.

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
2. Rotate the admin credential (SEC-33); Pillow advisory (DEP-01); the legacy "Research Pack" rule (R2-14, BLOCKED: do not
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
