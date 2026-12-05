# Shoir-IE competition workflow readiness

This document describes the reusable authoring and analysis workflow implemented inside the existing Research AI module and Industrial Engineering Workbench. It is not an IEOM submission, an eligibility decision or a release approval.

## Priority research outputs

- Undergraduate Research: abstract-first workflow, presentation deck paced to the published 12-minute talk plus 3-minute Q&A, evidence checklist and Q&A practice.
- Undergraduate Student Paper: full IEOM paper draft using the uploaded official DOCX template, with author-order and author-led-work attestations.
- Both priority entries share one research brief and dataset/analysis record. The official rules pages are separate and do not clearly state whether the same work may be entered in both categories. The studio requires the owner to record organizer confirmation before the completeness audit can reach final human review.
- The paper and abstract builders preserve an uploaded template's structure/theme where possible; this is not proof that the file is the latest organizer version. The owner must confirm the current version and visually inspect the result.

## Supply Chain & Logistics

- Requires a real-life case, authorized data, traceable baseline, proposed scenario, method, measured/modelled results, appropriate statistical analysis, validation, limitations and references.
- T060 supports single-period and bounded 2–24-period single-echelon supply-to-site optimization. It reports shortages, inventory balances, supplier/route capacities, transport/holding costs and validation residuals.
- T060 does not model transit lead times, multi-echelon transfer, stochastic demand, perishability, supplier qualification, contracts or emissions. It is not an ERP/MRP substitute. Validate the solver/runtime and every result independently before using a result in the paper.
- Synthetic data is suitable only for software/model-path testing; it does not establish the competition's required real-life application.

## Research Quality Center data handling

- The Quality Center accepts CSV/XLSX tables (25 MB limit) into its current Streamlit session only. The upload helper rejects empty tables, duplicate/blank column names and unsupported formats, and returns a source-file SHA-256 fingerprint.
- The Statistics and Regression tabs use the same imported Quality Center table. They do not silently overwrite a dataset in a saved Research AI study; the Research AI upload remains scoped to the selected study.
- Statistical results, regression metrics and surrogate metrics are associated with a fingerprint of the displayed table and exact analysis specification. If the table or settings change, the old result is flagged as stale and must be rerun.
- Default regression values and default shock baselines are explicitly marked illustrative/demo values. They are not evidence and must not appear as measured results in any competition output.
- The research-quality ZIP exports only a profile/hash, not raw dataset rows. Treat all uploaded files as confidential session data, and only process them where their owner permits it.

## Poster and oral presentation

- The poster builder outputs one editable portrait slide at 30 inches wide × 40 inches high (the official published size is 40 inches high × 30 inches wide).
- The oral deck is paced for 12 minutes and is accompanied by a Q&A practice guide for the separate 3-minute question period.
- Upload the official IEOM templates from the organizer homepage. Verify fonts, layout, diagrams, figures, references, readable text and exported file integrity manually.

## Simulation Competition boundary

- The current rules specify Simul8 for all modelling and analysis. Shoir-IE supports data preparation, experiment planning, statistical analysis, validation evidence and reporting only; it does not produce or replace the required native Simul8 model.
- Published timeline: team registration closes 13 December 2026; case and final rules release 21 December 2026; submission deadline 1 February 2027. Required outputs include native Simul8 and supporting files, a report no longer than 10 pages, and an English video no longer than 5 minutes. Confirm the final case package when released.
- The bundle includes a checklist and five-minute video outline, not a fabricated model, case solution or video.

## Evidence, privacy and status

- The dataset profile includes an aggregate profile and SHA-256 fingerprint, not raw rows. Keep protected operational records in their authorized environment and do not upload data without permission.
- Citation pattern checks only check format hints. The reference-verification checkbox is an owner attestation, not automated authentication. Independently open every source and verify its claim, author, year, title, DOI/URL and bibliographic details.
- Owner attestations do not prove authorship, ethics approval, data permission or organizer consent. Keep written evidence.
- READY_FOR_FINAL_HUMAN_REVIEW means content fields, required files and owner attestations are present. submission_ready intentionally remains false. Supervisor/domain, research-integrity, data-governance and organizer reviews remain mandatory.

## Current official links

- Conference homepage, submission portal and templates: https://ieomsociety.org/malaysia2027/
- Undergraduate Research: https://ieomsociety.org/malaysia2027/undergraduate-research-competition/
- Undergraduate Student Paper: https://ieomsociety.org/malaysia2027/undergraduate-paper-competition/
- Supply Chain & Logistics: https://ieomsociety.org/malaysia2027/supply-chain-competition/
- Poster: https://ieomsociety.org/malaysia2027/poster-competition/
- Simulation: https://ieomsociety.org/malaysia2027/simulation-competition/

## Release boundary

All changes belong on the staging/release-hardening candidate branch under PR #232. Do not merge this PR, apply migrations, deploy Supabase Edge Functions, change production secrets, or deploy production. Exact-head CI, independent review and authorized staging acceptance are separate release gates.
