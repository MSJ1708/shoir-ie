# Remaining blockers and risks

Dated 2026-12-23. Open gap count and statuses come from `ENTERPRISE_GAP_REGISTER.md`; this file lists what stops a full enterprise-ready declaration and who must act.

## Needs the owner

| Item | Why it is the owner's | Next action |
|---|---|---|
| Deploy the edge function and apply migrations | Production change | Review the diff; test on a disposable project; approve |
| SEC-33: owner contact and admin rows in public source | Credential rotation | Rotate the admin credential; decide on removing the rows |
| ARC-07: default backend is the live project | Changes how production starts | Approve an explicit setting |
| QA-N7: accounts with no end date | Business rule | Decide: open, closed or fixed end date |
| Legacy Research Pack accounts keep Enterprise until expiry; which dependencies the pack may open | Commercial | Decide |
| Mid-Tier users lose six Workbench modules | Customer-visible | Confirm |
| Reworded catalogue, plan and approval-email text; modules named "Real-Time" or "Live" | Public claims | Review wording |
| Licence and trial codes are never redeemed | Product decision | Decide: build or remove |
| Turning on the AI service | Paid key and a new dependency | Approve or decline |
| Removing prototype and dead files (MOD-20) | Deletion | Approve a list |
| Alarm limits 7.1 mm/s and 80 °C are starting values | Safety-relevant default | Supply customer limits |
| Account deletion and data-subject requests | Legal | Counsel and owner |

## Open engineering items

- DEP-01 Pillow advisory with no fixed release; uploaded payment proofs are shown to the administrator.
- ARC-05, 08, 09, 10: duplicated engines, file size, unpinned requirements, invented value receipts.
- Bandit findings not triaged (46 SQL-string, 45 hash without `usedforsecurity=False`).
- `detect_twin_anomalies` pools assets; three panels imported but never called; the multi-objective tab does not say how many incomplete rows were left out; `FEATURES_60` marks 58 of 60 "Implemented" by self-declared labels; LaTeX Formatter pre-fills a real person's name; MTM values need the official card.
- Streamlit's own table CSV download does not neutralise formulas.
- Payment proofs are saved locally with no reader and no deletion.

## Not done at all

Real-browser tests, accessibility audit, load and capacity tests, restore drill, live smoke tests, vendor-sandbox integrations, evaluation of the AI service, external penetration test, legal review. No item is production verified.

## Overlapping open pull requests (evidence only)

#216, #226, #220, #213, #214, #236, #217, #248, #235, #240, #238 in msj1708/shoir-ie. Expect conflicts with #216. Nothing was merged, closed or changed on them.
