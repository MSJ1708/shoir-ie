# Hosted load test procedure (V11-43)

**Status: not run. No measurement of the hosted app exists.** This file is the procedure and a blank result sheet. Nothing
in it is a result. The only figures are the local ones that already stand in the register (V11-43), and they describe one
four-core machine, one run per size.

## 1. What this answers, and what it does not

It answers: on the **staging** copy of the app, how long does one rerun take when 1, 5, 10 and 20 people use it at once, does
memory keep growing, and does any person ever see text that belongs to another account.

A pass does **not** show capacity of the production app, of the account service, or of the database. It does not replace a
test with the people and the plant data of a real customer (V11A-7.5, FU-28).

## 2. Hard rules

- **Staging only.** The target must pass `scripts/staging_e2e_guard.py` (`validate_app_from_env()`): HTTPS, the staging host
  named by the owner, and not `shoir-ie-app.streamlit.app`. A run that does not pass is not started. Do not weaken the guard.
- **Disposable accounts only** (`shoir-e2e-` names). Never the administrator, never a customer account.
- **Stop at the first page that shows another account's name or data.** That is a tenant-separation defect, not a slow
  result. Record it as a new defect and keep the evidence.
- **Do not publish a figure from a run that tripped the sign-in limit** (section 4) or ran while someone else used the
  staging app.

## 3. Before the run: what only the owner can give

| Need | Why |
|---|---|
| Approval to run on staging, and the staging app host | The guard needs it; it is a shared environment |
| The size of the hosted instance (cores, memory) and where its CPU and memory can be read | The figures mean nothing without it |
| Accounts: one per person for the 10 and 20 level | `scripts/provision_staging_e2e_accounts.py` creates six fixed identities, so it cannot serve 20 distinct people. **A load set of accounts does not exist yet** (see section 9) |
| The limits in section 6, confirmed or changed | The proposals below come from the local figures, not from a requirement |
| A quiet window | Other users on the same instance change the figures |

## 4. The sign-in limit sets how fast people may arrive

Every sign-in from the app server reaches the account service from one address. Without the SEC-15 secret the service allows
**30 sign-ins per ten minutes per calling address**, and 8 per account; a limit that is reached blocks for ten minutes
(`security.ts`, `attemptLimits`; the October function had the same 30). With SEC-15 deployed and the secret set on both
sides the address limit for visitors it can tell apart is 600.

So: **no more than 25 sign-ins in any ten minutes** unless the dossier's SEC-15 check has passed on staging. Stagger arrivals
by at least 25 seconds (20 people take about 8 minutes to arrive), or sign in first and wait. Any "Too many sign-in
attempts" answer voids the run.

## 5. The run

Same shape as `scripts/local_load_check.py`, so the figures can be compared: each person opens the app, signs in, and the
first visit is **not** counted; then 4 reruns with 1 to 3 seconds between them. The time is from the click to the end of
the run (the busy indicator gone). Do each level **three times**, with a pause of five minutes in between, and report all
three; the local figures were one run each and vary.

| Step | People | Purpose |
|---|---|---|
| B | 1 | Baseline of this instance, three times. Every later figure is read against it |
| L1 to L3 | 5, 10, 20 | The three levels measured locally |
| L4 | The owner's expected peak, if above 20 | Only if the owner names it |
| S | 10 for 30 minutes | Memory over time: one reading each minute |

Read the instance's CPU and memory from the host's own dashboard at the start and end of every level, and each minute during S.

## 6. Limits (proposals; the owner sets them before the run)

| Check | Proposed limit | Basis |
|---|---|---|
| Another account's text on a page | **0**, at every level | Tenant separation; no tolerance |
| Error pages (uncaught exception shown), server errors, refused sign-ins | 0 at 1, 5 and 10 people; the owner sets 20 | A rerun that fails is a failure whatever the load |
| Median rerun at 5 and 10 people | 1.0 s | Local: 0.17 s and 0.27 s, plus network and a smaller instance |
| Median rerun at 20 people | 2.5 s | Local: 2.0 s on four cores |
| 95th percentile at any level | 2 times the median limit of that level | Local: 0.53 s at 10 and 2.6 s at 20 |
| Memory at the end of S against the reading after the first ten minutes | Not above 1.25 times, and not still rising in the last ten minutes | A trend, not a size |

If the limits are changed, write the changed value on the result sheet before the first level runs.

## 7. Result sheet (blank)

**This file stays blank.** Copy the table into the record of the run and fill one row per repeat there. Leave a cell as "—"
when it was not measured. Do not estimate. `tests/test_hosted_load_procedure.py` fails if a result is written into this file.

| Date | Commit of the app under test | Instance (cores / memory) | People | Repeat | Median (s) | 95th pct (s) | Slowest (s) | Errors | Other-account text | Memory start / end | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| — | — | — | 1 | 1 | — | — | — | — | — | — | — |
| — | — | — | 1 | 2 | — | — | — | — | — | — | — |
| — | — | — | 1 | 3 | — | — | — | — | — | — | — |
| — | — | — | 5 | 1 | — | — | — | — | — | — | — |
| — | — | — | 10 | 1 | — | — | — | — | — | — | — |
| — | — | — | 20 | 1 | — | — | — | — | — | — | — |
| — | — | — | 10 (30 min) | S | — | — | — | — | — | — | — |

## 8. After the run

1. Keep the filled sheet and the host's CPU and memory readings in the record of the run, with the commit and the date.
2. Add a row to `TEST_EVIDENCE_INDEX.md` labelled as measured on **staging**, with the instance size. Update V11-43's evidence and
   residual risk from the sheet. Do not write "production capacity".
3. A limit that was missed is a finding with its own register row. The register's remedy for V11-43 (split `app.py`, more than
   one server process) is ARC-08 and a hosting decision; neither is done.

## 9. What is still missing before this can be run

1. **A driver for the hosted app.** `local_load_check.py` talks to a server on this machine with seeded sessions. A hosted run
   must sign in through the real form (selectors are in `scripts/authenticated_browser_matrix.py`), start from the guard, pace
   its sign-ins as in section 4, and write the sheet in section 7. It does not exist.
2. **A load set of accounts**, created on staging through the registration and approval path, never by direct writes, and removed
   afterwards. The approval step needs the staging administrator, so it is the owner's.
3. **The owner's approvals** in section 3.

Until these exist, V11-43 stays open and its label stays `MEASURED_LOCALLY`.
