# SHOIR-IE pitch evidence capture guide

## Purpose

Capture genuine screens from the running SHOIR-IE beta for the incubator pitch deck. Screenshots must show the actual interface and must not imply a feature is production-verified merely because source code exists.

## Approved demonstration setup

- Use a dedicated, least-privilege SHOIR-IE demo account created by the owner.
- Use only synthetic, non-sensitive sample data in that account.
- The owner signs in manually and handles MFA or other identity checks.
- Keep browser authentication state on the owner's local machine. Never commit it, upload it, paste it into prompts, or save passwords in the repository.
- Do not use the master administrator account or any customer account.
- Do not connect to production ERP/MES systems or import live customer files for a pitch recording.
- Do not automate CAPTCHA, MFA, rate-limit, access-control or login-protection bypasses.

## Recommended screenshot sequence

1. **Industrial Control Center landing** — show the explicit synthetic-demo banner and operating-risk view.
2. **Data validation / Workbench** — import a deliberately synthetic CSV/XLSX file and show real validation findings.
3. **Scenario comparison** — show actual deterministic calculation outputs, constraints, units and the baseline/alternative distinction.
4. **Engineering Decision Center** — show a real demo decision record and its current status. Do not label a proposal as approved.
5. **Outcome review** — show the synthetic outcome review with its demo-only label. Do not call it a verified factory outcome.
6. **Pitch Evidence panel** — show the architecture, JSON evidence export and pilot measurement protocol.
7. **Venture Studio** — show the pilot and evidence workflow using synthetic records only.
8. **Trust Center** — show current readiness labels, limitations and any configuration required. Do not imply a security certification.

## Capture protocol

- Capture at a consistent desktop viewport (for example, 1440 × 900) with browser zoom at 100%.
- Use a fresh app session for the capture run. Record the deployed build/commit if it can be established; otherwise label it unknown.
- Capture the interface directly. Do not add simulated graphs, fake dialogs, generated customer records or overlaid metrics.
- Crop only browser chrome and irrelevant empty margins; never crop away provenance labels, warnings, units, assumptions, or status.
- Give each image a filename identifying the module, demo account class, capture date and sequence.
- Maintain a screenshot manifest with: file, route/module, app URL, build/commit, account class, data provenance, capture timestamp, and what the image proves / does not prove.
- Do not include emails, phone numbers, account identifiers, billing data, tokens, passwords or customer names.

## Evidence-state vocabulary

Use these labels consistently:

- **Source implemented** — code exists.
- **Automated tests passed** — automated tests passed on the exact reviewed commit.
- **Browser verified** — the described workflow was completed in the hosted app with an authorised test account; record date and app revision.
- **Externally configured** — a connector/provider must be configured before it can work.
- **Customer measured** — real customer baseline and post-change evidence exist and the customer has approved use of the result.
- **Synthetic demo only** — generated sample values; not customer evidence.

Never infer browser verification, durable persistence, production security, live integration or customer savings from a source-code review or a local unit test.

## Human approval and customer outcomes

An AI agent may collect screenshots and prepare draft materials, but it must not approve its own recommendation, mark a pilot complete, or promote a synthetic result into a customer case study. A responsible human must review any decision, the underlying evidence, and the final presentation claims.

## Output checklist

- Original screenshots, unmodified except for safe cropping.
- Screenshot manifest.
- Source/claim ledger linking every statistic and technical claim to its evidence.
- Final editable PowerPoint and PDF.
- Logo exports, with the original logo retained.
- Speaker notes and a timed rehearsal script.
- A list of unsupported claims, missing evidence, and remaining pilot-readiness gaps.
