# Pilot package (V11A-7.3, V11A-7.4, V11A-7.5, FU-29)

**Status: not sent. No organisation has been contacted, none has agreed, no price is proposed and no proposal is issued.**
Written 2026-12-27. This is a template and an index of evidence. It holds no result. Contacting a partner, naming a price
and signing anything need the owner (`OWNER_DECISIONS.md`, D-13 and D-15). A pilot is not an enterprise production
approval: a customer still needs its own security, legal, infrastructure, operational and engineering acceptance.

## 1. Where the product stands today

The verdict is the one in `READINESS_BY_SEGMENT.md` and is not changed here: **No-Go today** for a small business with one
site, which is the segment nearest to a pilot. Every other segment is No-Go or NOT YET VERIFIED there. The open items that
stand between the product and a first pilot are in `REMAINING_BLOCKERS_AND_RISKS.md`. The ones this package depends on:

- The eight account-service fixes are not deployed (`EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`).
- No outside security test has been done (`PENETRATION_TEST_PACKAGE.md`, not sent).
- No load has been measured on the hosted service (`HOSTED_LOAD_TEST_PROCEDURE.md`, not run).
- The live project was never restored from a backup (`PERSISTENCE_AND_RECOVERY_REPORT.md`).
- No named support person exists (`OPERATIONS_INCIDENT_AND_RECOVERY_RUNBOOK.md`).

## 2. What every pilot record must state (Annex 7.4)

One record is written for each pilot, with the customer, before the pilot starts. "Filled by" says who writes it. A cell that
is not filled stays "—".

| # | Item | Filled by | What the record must say | Draft statement in the repository |
|---|---|---|---|---|
| 1 | Objective | Joint | One question, in one sentence, that the pilot answers | — |
| 2 | Customer problem | Customer | The problem, in the customer's words | — |
| 3 | Participants | Customer | Named people and their roles | — |
| 4 | Business sponsor | Customer | One named person who accepts the result | — |
| 5 | Technical owner | Customer | One named person for data and systems | — |
| 6 | Module or workflow being evaluated | Joint | One workflow from the workflows in `READINESS_BY_SEGMENT.md` | — |
| 7 | Scope and exclusions | Joint | What is in; what is not, including any safety decision | The three stop conditions in section 5 |
| 8 | Duration | Owner | Dates | A six-week outline in `CUSTOMER_TRUST_AND_LIFECYCLE.md` (a draft; the owner decides) |
| 9 | Customer data ownership | Owner and customer | The customer owns its data and can download it at the end | `CUSTOMER_TRUST_AND_LIFECYCLE.md`, "Export and deletion" |
| 10 | Data handling | Owner and customer | What is stored, where, and who can read it | `CUSTOMER_TRUST_AND_LIFECYCLE.md`, "Data inventory" |
| 11 | Security responsibilities | Owner and customer | Who does what, with the limits that are open today | `TENANT_SECURITY_AND_ACCESS_REPORT.md` |
| 12 | Confidentiality | Owner and customer, with a lawyer | The agreement | — |
| 13 | Support responsibilities | Owner | A named person and hours | — (the owner decides support hours) |
| 14 | Deliverables | Joint | What the customer receives, in files | — |
| 15 | Price and payment conditions | Owner | **Not proposed here.** The owner decides; no one is charged without approval | — |
| 16 | Success metrics | Joint | The measures of section 4, agreed in writing before the start | — |
| 17 | Acceptance criteria | Joint | The values at which the sponsor accepts | — |
| 18 | Failure criteria | Joint | The values at which the pilot is called failed | — |
| 19 | Change control | Joint | How a change of scope, data or dates is agreed in writing | — |
| 20 | Completion and termination | Joint | How it ends, what is handed back, what is deleted and when | — |
| 21 | Permission for case studies or public claims | Customer | Written permission, or "none" | — |

## 3. Evidence a pilot needs, and where it is (FU-29)

"Exists" means the file is in this repository and says what it says. It does not mean the thing was shown to work for a customer.

| Pilot-readiness item | State | Where |
|---|---|---|
| Target use-case definition | Partly | `READINESS_BY_SEGMENT.md` (segments and workflows); no named customer |
| Named personas and workflow | Partly | `DESIGN_PARTNER_KIT.md`, section 1: drafts to test in interviews, not research |
| Synthetic demonstration environment | Partly | Labelled sample data and guided examples (`tests/test_first_steps.py`, `tests/test_worked_workflows.py`); a reset of a demonstration account is not assessed |
| Data onboarding checklist and mapping templates | Partly | `CUSTOMER_TRUST_AND_LIFECYCLE.md` ("Implementation method"); `WORKBENCH_AND_DATA_LINEAGE.md` |
| Security and tenant-isolation evidence | Exists | `TENANT_SECURITY_AND_ACCESS_REPORT.md`; internal reviews only, no outside test |
| Engineering calculation validation evidence | Partly | `ENGINEERING_METHODOLOGY_REGISTER.csv`; no licensed engineer has read the second calculations |
| User guide and training path | Exists | `USER_GUIDE.md`, with three tutorial scripts; no video |
| Support and incident contact process | Partly | `OPERATIONS_INCIDENT_AND_RECOVERY_RUNBOOK.md`; no named support person |
| Pilot success metrics and exit criteria | Partly | `PILOT_PACKAGE.md`, section 4; the values are agreed per pilot |
| Known limitations and excluded use cases | Exists | `REMAINING_BLOCKERS_AND_RISKS.md`; `READINESS_BY_SEGMENT.md` |
| Backup and restore evidence | Partly | `PERSISTENCE_AND_RECOVERY_REPORT.md`: a restore drill on a disposable database; the live project was never restored |
| Release, version and change log | Exists | `RELEASE_AND_CHANGE_LOG.md` |
| Customer feedback and defect triage process | Partly | `DESIGN_PARTNER_KIT.md`, section 7; response times are not set |

## 4. How value is measured (Annex 7.5 and FU 28)

The baseline is the customer's own way of working, measured **before** the pilot, including every step: data cleaning, data
preparation, upload, configuration, validation, engineering review, analysis, interpretation, export and rework. The product
is never compared with only the last step of the old way.

| Measurement | Required evidence |
|---|---|
| Traditional task time | The actual traditional workflow, including data preparation |
| SHOIR-IE task time | Actual time from data preparation through review and export |
| Calculation accuracy | Comparison against independent reference results |
| Repeatability | Whether the results can be reproduced |
| User adoption | Actual usage and repeated activity |
| Customer outcomes | Documented operational or business results |
| Errors | Defects, incorrect results and failed workflows |
| Support burden | Support time and customer-reported issues |
| Customer satisfaction | Structured feedback |
| Commercial interest | Actual willingness-to-pay evidence |

A time saving is reported only with the sample size, the median, the range, the method and the limits. Four kinds of claim are
kept apart: **modelled benefit** (a calculation or a simulation), **pilot-observed benefit** (measured during the pilot),
**customer-confirmed benefit** (confirmed by an authorised customer representative) and **published case-study claim**
(approved for public use). No figure of any kind is in this package, and none may be quoted until it has been measured.

## 5. Stop at once if

- a result is used for a safety decision;
- data of another customer appears;
- saved work is lost.

## 6. Before the first pilot

Deploy the reviewed version; confirm a backup of the live service and restore it once; approve terms and a data processing
agreement with a lawyer; name a support contact. The owner approves each of these (`OWNER_DECISIONS.md`, D-02, D-11, D-12).

## 7. Pilot close-out report (template)

| Section | Content |
|---|---|
| Question and result | The objective of section 2 and whether the sponsor accepted |
| Measured values | Each measurement of section 4 with its sample size, median, range, method and limits |
| Defects and incidents | Each one, with its reference |
| What the customer decided | In the customer's words, confirmed by the sponsor |
| What may be said in public | Only what item 21 allows |

## 8. Pilot register (empty until the owner approves a first contact)

| Pilot | Customer | Sponsor | Start | End | Decision |
|---|---|---|---|---|---|
| — | — | — | — | — | — |
| — | — | — | — | — | — |
| — | — | — | — | — | — |

## 9. The design-partner documents of Annex 7.3

The planning aim is three to five organisations. None is contacted and none has agreed. "Not written" means no draft exists yet.
"Exists as a template" means a draft that nobody outside has read. Sending one needs the owner.

| Document | State | Where |
|---|---|---|
| Ideal customer profile | Exists as a template | `DESIGN_PARTNER_KIT.md`, section 2 |
| Customer qualification scorecard | Exists as a template | `DESIGN_PARTNER_KIT.md`, section 3 |
| Design-partner invitation | Exists as a template | `DESIGN_PARTNER_KIT.md`, section 4 |
| Discovery interview guide | Exists as a template | `DESIGN_PARTNER_KIT.md`, section 5 |
| Problem-validation questionnaire | Exists as a template | `DESIGN_PARTNER_KIT.md`, section 6 |
| Data-readiness checklist | Partly | `CUSTOMER_TRUST_AND_LIFECYCLE.md`, "Implementation method", stages 4, 6 and 9 |
| Security-readiness pack | Partly | `TENANT_SECURITY_AND_ACCESS_REPORT.md`; `PENETRATION_TEST_PACKAGE.md` (not sent) |
| Pilot proposal | Not issued | Section 2 is its skeleton; a proposal needs the owner's approval |
| Evaluation agreement | Not written | Needs a lawyer on both sides |
| Success measurement framework | Exists | Section 4 |
| Pilot close-out report | Exists as a template | Section 7 |
