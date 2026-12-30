# Remaining blockers and risks

**Decisions with options and a recommendation are in `OWNER_DECISIONS.md` (2026-12-27); this file stays the list of risks.** Dated 2026-12-23. Open gap count and statuses come from `ENTERPRISE_GAP_REGISTER.md`; this file lists what stops a full enterprise-ready declaration and who must act.

## Needs the owner

| Item | Why it is the owner's | Next action |
|---|---|---|
| R2-14 (BLOCKED, not implemented): a bare "Research Pack" record opens Enterprise, and the deployed edge function still accepts that label | Commercial rule and a deployment | Decide the rule for old records; deploy the edge function with or before the app |
| R2-29 (MITIGATED, NOT RESOLVED): an undefined ROI is still stored as 0.0 in `shoir_value_financial_bridges` (column is NOT NULL); `financial_bridge_roi()` is the only safe reader | A schema change is a migration | Review and approve a nullable-column migration, or decide no reader will ever show the stored value |
| R2-25: whether "Keep what is on this screen" should replace the version in use after a conflict | Changes what a customer's save does | Decide; only the help text was corrected |
| R2-19: PostgreSQL connectors now check the server certificate by default | Customer-visible behaviour | Confirm; customers with a mismatched certificate must write `sslmode=require` |
| Load the AutoMode mod; decide whether to keep the plugin | Tool and usage choice | Restart Claude Code; `claude plugin disable automode@automode` removes it |
| Deploy the edge function and apply migrations | Production change | Review the diff; test on a disposable project; approve |
| SEC-33 | Account step | With the owner; details are kept outside this repository |
| ARC-07: default backend is the live project | Changes how production starts | Approve an explicit setting |
| QA-N7: accounts with no end date | Business rule | Decide: open, closed or fixed end date |
| Legacy Research Pack accounts keep Enterprise until expiry; which dependencies the pack may open | Commercial | Decide |
| Mid-Tier users lose six Workbench modules | Customer-visible | Confirm |
| Reworded catalogue, plan and approval-email text; modules named "Real-Time" or "Live" (D-18) | Public claims | Review wording; choose A or B in D-18 |
| Licence and trial codes are never redeemed | Product decision | Decide: build or remove |
| Turning on the AI service | Paid key and a new dependency | Approve or decline |
| Removing prototype and dead files (MOD-20) | Deletion | Approve a list |
| Alarm limits 7.1 mm/s and 80 °C are starting values | Safety-relevant default | Supply customer limits |
| Account deletion and data-subject requests | Legal | Counsel and owner |

## Open engineering items

- Known and not fixed, from the review rounds on the third portion: R2-05 (late arrival can bring back a reverted value; low), R2-33 (a hand-made 19,000-column table takes up to 12 s to open; low), R2-35 (payback slack when flows differ by 1e9 times; low), R2-20 (the reviews ran at medium effort, below the v7 floor).
- Final review notes: writing a multi-index workspace does not charge the 20,000-column allowance that reading does, so a workspace very near the limit could save and come back partly unread (set aside, not lost); old-format frames with a MultiIndex row index are refused and kept aside (not checked against pandas).
- R2-28: the IRR is now checked against exact arithmetic for series of up to 8 flows (0 wrong of 1,200); roots below -99% or above 100,000% are reported as outside the range by design.
- DEP-01 Pillow advisory with no fixed release; uploaded payment proofs are shown to the administrator.
- ARC-05, 08, 09, 10: duplicated engines, file size, unpinned requirements, invented value receipts.
- Bandit findings not triaged (46 SQL-string, 45 hash without `usedforsecurity=False`).
- `detect_twin_anomalies` pools assets; three panels imported but never called; the multi-objective tab does not say how many incomplete rows were left out; `FEATURES_60` marks 57 of 60 "Implemented" by self-declared labels (58 until 2026-12-27, when item 20, Arabic / RTL, was corrected to "Not available"; the other 3 are 2 integration-ready and that one); LaTeX Formatter pre-fills a real person's name; MTM values need the official card.
- Streamlit's table download and copy: `st.dataframe`, `st.table` and the built-in charts are made safe (`shoir_table_view.py`); `st.data_editor` (87 calls) is not, so a cell filled from an imported file reaches that table's download unchanged (REQ-040).
- The module scan (`scripts/scan_modules_through_search.py`) reads each module once after opening and once after a rerun. A claim that appears only after a button press is covered by that screen's own tests, not by the scan.
- Payment proofs are saved locally with no reader and no deletion.

## Not done at all

Live smoke tests, a restore of the live database, load tests on the live server, a full accessibility audit by a person, vendor-sandbox integrations, evaluation of the AI service, external penetration test, legal review. No item is production verified. Done on this
machine only, with a fake account service or a disposable database: browser journeys with automatic accessibility checks, up to 20 people at once, and a restore drill (TEST_EVIDENCE_INDEX.md).

## Overlapping open pull requests (evidence only)

#216, #226, #220, #213, #214, #236, #217, #248, #235, #240, #238 in msj1708/shoir-ie. Expect conflicts with #216. Nothing was merged, closed or changed on them.

## Added in the V11.4 second portion

- **Series are found by the words in a heading** (V11-15). The forecasting studio and the monitoring screen let the user choose the series
  column (e1f0fc69), and forecasts refuse an unrecognised text column whose values take turns in time. Still open: the Excel report and quality
  register go by headings; two items one after the other (rig A, then rig B) are forecast as one series; Yes/No or Weekday/Weekend text columns that
  alternate are refused until set aside; monitoring compares names by exact case and spacing.
- **The monitoring screen** (V11-17) is now on the IoT Telemetry tab of Digital Twin & DES (0aebfdfe). A table entered there has one reading per sensor,
  so it says "Insufficient data" until several readings per sensor are entered or stored. The branch for Advanced ML Demand Forecasting in
  `industrial_platform.py` near line 2063 still cannot run; the owner decides whether to remove it.
- **Fail-closed refusals the owner should confirm:** a forecast table with an alternating item-like text column, or three
  versions one after another, is refused with a message that says what to remove.
- **Fixes after the last review were not reviewed:** commits `e1f0fc69` (the series chooser corrected after the fourth review) and `0aebfdfe` (the monitoring screen placed). `4b9f62dc` and `871e8e9a` were reviewed in that round.
- **Over-splitting and silent skips (V11-15):** Shift, Operator and Batch columns split one machine into small series; the quality
  register does not say so. Whole-number readings under Motor, Tank, Pump or Line headings are taken as codes without a note.
- **Browser checks used a fake account service in an isolated copy**, in Chromium only; the live service and a phone size were
  not checked this time.
- **Deployment requirements:** none for this portion. It changes the app only; no migration and no edge-function change. Merge and
  any deployment still need the owner.

## Limits of the newer work (uploads, connectors, missing values)

- **Uploads (V11-61):** files whose cells lie very far apart, that repeat a long text very often, or that list the same sheet twice are refused with
  advice. Large dense files still cost time and memory in line with their size, up to 250 MB unpacked. Old `.xls` files have only the upload limit.
- **Connectors (V11-64):** pages are followed through next addresses on the same server. Page tokens are not followed; such a reading is labelled
  as a part. No real vendor system was tested.
- **Missing values (V11-65, V11-68):** the calculation tools refuse, leave out or name what was not entered. Vehicles that an earlier version saved
  can still hold a battery of 100 % and the place 50, 45 that nobody entered. They cannot be told from entered values.

## Open risks and their next review (Annex 15)

The dates are proposals. Nobody has accepted a risk; that is for the owner.

| Risk | Rating | Who decides | Next review | Review earlier when |
|---|---|---|---|---|
| Server fixes and migrations wait for deployment (SEC-15/20/23/35/36/37/41, R2-16) | High | Owner | 2027-01-09 | A deployment is planned |
| A backup of the live project was never restored | High | Owner | 2027-01-09 | Before the first paying customer |
| One process for all customers: slow with more than about five simultaneous clicks (ARC-08, V11-43) | High | Owner and engineering | 2027-01-23 | A pilot with more than five people |
| Calculations were checked by software agents, not by a licensed engineer | High | Owner | 2027-01-23 | A customer wants to rely on a result |
| No outside security test | High | Owner | 2027-01-23 | Before the first paying customer |
| Legal texts were not read by a lawyer | High | Owner | 2027-01-23 | Before a contract or personal data of a customer |
| Most packages have no version limit (ARC-09) | Medium | Engineering | 2027-01-23 | A deployment is planned |
| No two-step sign-in, no account deletion | Medium | Owner | 2027-02-06 | A customer asks, or a law requires it |
| No connector has met a vendor's system | Medium | Owner | 2027-02-06 | A test account is available |
