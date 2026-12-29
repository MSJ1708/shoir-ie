# Readiness by segment, workflow and deployment

Updated 2026-12-26 for the follow-up prompt V2 (14, 18, 19.A, 21, 31 to 34). Everything here is about the development branch. The live app was not examined. A segment that nobody tested is NOT YET VERIFIED; no combined score is given, because it would hide the weakest part.

## Verdicts

| Segment | Verdict | Why |
|---|---|---|
| Small business, one site | **No-Go today, nearest to a pilot** | The workflows below run from a file to a report. Before a pilot: complete the owner's release steps, restore a backup of the live project once, have an engineer check the methods that the pilot uses, name a support contact |
| Mid-market, several sites | NOT YET VERIFIED | Records carry a facility, but there is no organisation, site and line hierarchy and no rights for each site |
| Enterprise, several plants | **No-Go** | No single sign-on, no hierarchy, no outside security test, no agreed service level, one process for all customers |
| ERP or MES interface, each product and edition | NOT YET VERIFIED | No vendor system was reached. CONNECTOR_CONFORMANCE_REGISTER.md |
| Plant and edge connection | NOT YET VERIFIED | Connection tests only. Needs a customer, their network owners and a specialist |
| Private cloud, on premises, without a network | Not supported | Never installed or tested in such a place |

## Pilot gate (32)

| Part | State | Open |
|---|---|---|
| Engineering | Second calculations with planted errors for the main methods | No licensed engineer has read them |
| Security | Two-account tests for files, records, connections and exports; internal reviews | No outside test |
| Persistence | Saved work comes back in a new session and on another machine in tests; restore drill on a disposable database | The live project was never restored |
| Workflows | Four of the six below run in tests from the extract to the saved report | No intended user has tried them |
| Reliability | Measured on one small machine | No load target from a pilot, no alarm |
| Operations | Runbook, incident steps, change log | No named support person |
| Adoption | Value is measured against the customer's own starting point | No pilot, so no claim |

## Whole workflows (18)

The path of A to D is the Record Exchange tab: bring in records, see what is refused, correct, get the result, download it with its records, rule and entered values.

| Workflow | Steps that run | Proof | Not there |
|---|---|---|---|
| A. Losses and OEE | Confirmations and stops, checked, planned time typed or from shifts in the plant's own time, OEE and loss table, lost time by site, area and line, report | `test_record_analysis.py` (figures by hand; ten refusals), `test_record_exchange.py` | Public holidays are typed in. The measured result later is entered under Value evidence |
| B. Bottleneck and capacity | Routing steps and demand; units back through the yields, set-ups, load of each work centre | `test_record_analysis.py` | No order of the work: balancing and scheduling are separate tools |
| C. Stock and replenishment | Items, stock and order lines; free and still open quantities; order decision | `test_record_analysis.py` | Demand is entered. The spread of the lead time can be taken from received orders |
| C2. Supplier delivery | Order lines; complete and on time, accepted share, lead time | `test_record_analysis.py` | One receipt date for each line |
| D. Quality | Inspection results; control chart in time order | `test_record_analysis.py` | Capability and Pareto are separate tools that take the active dataset |
| E. Scheduling | Plan with limits, solver state, unscheduled work | `test_planning_methods_second_calculation.py` | No release to another system, on purpose |
| F. Research project | Protocol, runs, results, reproducibility pack | `test_industrial_experience.py` | Not tried by a researcher |

## Industries (19.A)

No industry was validated by a customer. The table says which workflow could carry a first pilot.

| Segment | First journey | Fits | Needs its own logic |
|---|---|---|---|
| Discrete manufacturing | A | OEE, takt, balancing, control charts | - |
| Process and batch | D | Control charts, energy | Batch genealogy, yield by mass balance |
| Warehousing and logistics | C | Stock, slotting | Pick and dock planning from a WMS |
| Procurement and spare parts | C2, C | Delivery, reorder point, criticality | Intermittent demand of spare parts: the reorder formula does not fit it |
| Quality and inspection | D | Charts, capability, Gage R&R, sampling | - |
| Maintenance | Repair figures from maintenance orders | MTBF, MTTR, Weibull, FMEA | Censored data in MTBF |
| Energy and utilities | None from a contract yet | Carbon and energy comparison | Meter data contract |
| Services | None yet | Queues, time study | Service definitions |

## Deployment profiles and limits (14.A)

| Profile | State | Identity | Backup |
|---|---|---|---|
| Hosted, one shared app process (today) | In use | User name and password | Workspace snapshot in Supabase; restoring the project is the owner's step |
| Dedicated environment for one customer | Possible with the same code, never set up | As above | Not tested |
| Customer's cloud, on premises, edge | Not supported | - | - |

Measured limits (FINOPS_AND_PERFORMANCE_REPORT.md; 4 cores): about 5 people clicking at the same moment stay fast, with 20 a click takes 5 to 8 seconds. One record run takes at most 20,000 rows: looking 2.3 s, storing 1.7 s, 0.3 MB in the snapshot. All records of one account: 64 MB unpacked. Not measured: a longer period of load, the real host, several heavy calculations at the same time.

Recovery targets (time to recover, data that may be lost) are proposals in the runbook. They are not promises. There are no quotas for each customer; the limits above hold for all plans.

## Ten defects reported in the past (21)

Re-run on 2026-12-29 at 15:30 UTC, on commit `2aa7fe89` plus the uncommitted changes of that day (the tree of the next commit), with
`PYTHONPATH=. python -m pytest -q -p no:cacheprovider -n 4 --dist worksteal` on the twelve files named below: **1,322 passed, 0 failed,
0 skipped, 109 s** (the numbers are from the run's own JUnit file). That shows the named files pass on this tree. A file also holds cases
that belong to other rows, so each count is for the file, not for the one defect. I did not run any of them on the code from before its
fix today. The gap register says the first five were reproduced before the fix (HIST-01 to HIST-05); for lifting (HIST-06) the exact 71 %
case was never supplied, and for slotting (HIST-07) the fixed 94.2 % was found in the code; cases 8 to 10 have no entry in the register.
The follow-up prompt lists these ten. The register's own HIST-08 (the historical test counts) has no automated test and is not in this table.

| Reported | State on this branch | Proof | Passed on 2026-12-29 (in the order of the files) |
|---|---|---|---|
| 1. Work lost after signing out | Fixed | `test_customer_records.py`, `test_workspace_snapshot.py`, `test_workspace_durability.py` (HIST-01) | 63, 90 and 26 |
| 2. SQL shows another customer's rows | Fixed: only the customer's own tables are given to a query | `test_connector_tenant_isolation.py` | 118 |
| 3. Visitors see private content | Fixed: a visitor has an own, temporary file | `test_customer_records.py` | 63 |
| 4. Customers overwrite shared records | Fixed: one file for each account | `test_customer_records.py`, `test_industrial_experience.py` | 63 and 19 |
| 5. Gage R&R far too low | Fixed: the operator was left out. The method is computed a second way | `test_engineering_calculation_corrections.py`, `test_operating_methods_second_calculation.py`, `test_validation_corrections.py` (HIST-05) | 34, 311 and 55 |
| 6. Lifting limit too high | Fixed: both ends of the lift and the long-shift table count. A safety specialist must still read it | `test_engineering_calculation_corrections.py`, `test_validation_corrections.py` (HIST-06) | 34 and 55 |
| 7. Slotting match always 94.2 % | Fixed: counted from the table | `test_engineering_calculation_corrections.py`, `test_validation_corrections.py` (HIST-07) | 34 and 55 |
| 8. Forecast sees the future or other series | Fixed | `test_shoir_target_engines.py`, `test_series_are_not_pooled.py` | 116 and 365 |
| 9. Excel outliers mix machines | Fixed | `test_excel_outliers_are_per_series.py` | 68 |
| 10. Missing hourly rate becomes a cost | Fixed: no cost is given | `test_value_receipt_claims.py` | 57 |

## Where the documents asked for in 34 are

| Asked for | Kept in |
|---|---|
| Execution report | SESSION_HANDOFF.md, RELEASE_AND_CHANGE_LOG.md |
| Traceability | PROMPT_REQUIREMENTS_TRACEABILITY.csv (rows FU-), ENTERPRISE_GAP_REGISTER.csv |
| Readiness scorecard, workflow acceptance, industry matrix, deployment profiles, pilot gates | This file |
| Calculation register | ENGINEERING_METHODOLOGY_REGISTER.csv |
| Security and isolation report | TENANT_SECURITY_AND_ACCESS_REPORT.md, docs/SHOIR_SECURITY_THREAT_MODEL.md |
| Operations and recovery | OPERATIONS_INCIDENT_AND_RECOVERY_RUNBOOK.md, PERSISTENCE_AND_RECOVERY_REPORT.md |
| Known limits | REMAINING_BLOCKERS_AND_RISKS.md |
| ERP compatibility, integration runbook | CONNECTOR_CONFORMANCE_REGISTER.md, API_ERP_MES_READINESS.md |
| Customer assurance | CUSTOMER_TRUST_AND_LIFECYCLE.md |
