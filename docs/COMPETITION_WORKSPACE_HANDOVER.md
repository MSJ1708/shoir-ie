# SHOIR-IE Competition Workspace Handover

This guide covers the existing undergraduate research, student paper, poster,
supply-chain and simulation workflows. Use only data you are authorized to
process. Synthetic examples and test fixtures are not research results.

## Status and scope

- Research Quality Center and project-linked analysis require Research Pack
  (T090).
- Supply Chain & Logistics Workbench requires Mid-Tier Pro (T055). The T060
  advanced planning functions retain their existing higher entitlement.
- Simulation Experiment Companion requires Enterprise (T071).
- Research Poster Studio requires Research Pack (T090).
- Local tests do not prove hosted authentication, cloud persistence or hosted
  exports. An explicit local SQLite fallback is not a cloud backup.
- SHOIR-IE does not create or execute native Simul8 models. Where IEOM requires
  Simul8, build and run the model in Simul8 and use SHOIR-IE for planning,
  documentation and analysis of imported results.

## 1. Windows setup and startup

Open PowerShell. For an existing checkout:

```powershell
Set-Location "$HOME\Documents\GitHub\shoir-ie"
git status --short --branch
```

For a new checkout:

```powershell
git clone https://github.com/MSJ1708/shoir-ie.git "$HOME\Documents\GitHub\shoir-ie"
Set-Location "$HOME\Documents\GitHub\shoir-ie"
```

Create and activate a virtual environment, install the repository's declared
dependencies, and start Streamlit:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the local URL printed by Streamlit. Sign in only with an account
provisioned for that environment. Do not copy production credentials or
secrets into local files, source control, or terminal output. Account setup and
the explicitly local-only storage option are described in
[`DURABLE_ACCOUNTS_SETUP.md`](../DURABLE_ACCOUNTS_SETUP.md). Local SQLite data
can be lost with the local environment and is not a hosted acceptance result.

## 2. Priority 1 — undergraduate research

1. Open **Research Quality Center → Projects & Linked Data**.
2. Create a project and complete the research question, objectives, hypotheses
   where applicable, design/methodology, scope, variables, units, observation
   unit, collection method, status and permission/data-owner reference.
3. Keep the original data outside SHOIR-IE as well. Attach CSV or XLSX source
   tables with provenance, owner, collection and observation-period
   information. Select workbook sheets explicitly and review the imported
   preview and source fingerprints.
4. Confirm column roles and units yourself. Create linked joins by selecting
   keys, join type and expected cardinality; review unmatched rows and lineage.
5. Run the independent validation checks. They report issues; they do not
   silently clean, impute, convert units or certify permission.
6. Select a supported analysis appropriate to the study design. Review
   exclusions, assumptions, diagnostics, units and method limitations.
   Re-run saved analyses through the reproducibility check before using their
   results.
7. Download the complete project archive from **Versions & recovery**. Keep
   it in an institution-approved secure location. Import restores as a new
   project for the signed-in owner.

The archive records source bytes, hashes, prepared data, row lineage, analysis
evidence and project versions. Hashes establish byte integrity, not source
authenticity or research validity. See
[`START_REAL_RESEARCH_PROJECT.md`](START_REAL_RESEARCH_PROJECT.md) and
[`RESEARCH_WORKFLOW_GUIDE.md`](RESEARCH_WORKFLOW_GUIDE.md) for field and method
details.

## 3. Priority 2 — undergraduate student paper

Open the project and choose **Writing & manuscript**. Enter and review the
title, abstract, keywords, background, problem, gap, objectives, literature,
methodology, results, discussion, limitations, conclusion, contributions and
references. Select the actual saved analysis and validation records to link
evidence. Review the completeness and citation audit, then export an editable
DOCX draft.

The exporter does not invent research findings, references or citations.
Verify every source, author, DOI/URL, interpretation and required venue format.
The DOCX is a generic working draft, not an official competition template.

## 4. Priority 3 — Research Poster Studio

Open **Research Poster Studio**, provide the real study and provenance fields,
and select project-linked computed evidence when available. Create the
PowerPoint and PDF exports. The current generic template is 30 × 40 inches,
portrait; it is not guaranteed to match a competition's required template.

Inspect both exported files at presentation and print size. Confirm titles,
author details, units, axis/category labels, references, source notes, clipping,
overlap and chart values. Obtain and use an official template if the event
provides one. Do not fill missing results with synthetic values.

## 5. Priority 4 — Supply Chain & Logistics

Open **Supply Chain & Logistics Workbench**. T055 Mid-Tier Pro is required;
advanced replenishment and network planning require T060 Enterprise. Remove
personal identifiers and use CSV or XLSX uploads. Templates in each tab
document required fields. Select the data provenance and provide
source/permission context for real data. See the focused
[`SUPPLY_CHAIN_COMPETITION_ACCEPTANCE.md`](SUPPLY_CHAIN_COMPETITION_ACCEPTANCE.md)
guide for exact schemas, formulas, units, currencies and optimizer assumptions.

Typical workflow:

1. Import movement, purchase-order, fulfilment or planning inputs.
2. Review row counts, source SHA-256, identifiers, dates, units and warnings.
3. Calculate movement balances, supplier delivery/receipt/spend, stockout,
   reorder, ageing, turnover, ABC/XYZ or supported replenishment outputs.
4. Check formulas, solver status, constraints, currency and units against the
   source records. Do not treat a mathematical plan as a purchase order or
   operational approval.
5. Download the source-and-result evidence ZIP for upload-backed analyses. It
   contains the original source, result CSV, Excel workbook and manifest.
   Optimization order and service plans also have direct CSV and XLSX
   downloads.
6. For durable project evidence, attach source and results to a Research Pack
   project. Analysis tables and metadata are saved in the signed-in user's
   application workspace, but source uploads are not retained there. Keep the
   original input files and download the source-backed evidence ZIP before
   leaving the active upload screen. Confirm the save state. In hosted use,
   verify that managed persistence is configured; a local SQLite fallback is
   not cloud persistence or backup.

Excel exports contain values rather than executable formulas; formula-like
source text is preserved as text. Use
[`RESEARCH_WORKFLOW_GUIDE.md`](RESEARCH_WORKFLOW_GUIDE.md) for input schemas,
assumptions and limitations.

## 6. Priority 5 — simulation planning and Simul8

Open **Simulation Experiment Companion**. Record the problem and system
boundary, entities, arrivals, activities, queues, resources, routing,
assumptions, units, intended software/version, run duration, warm-up,
replications, seed and scenario changes. Download the model/experiment
specification ZIP; it is documentation, not executable simulation code.

For a Simul8-required competition, implement and execute the model in Simul8.
Retain the native model, run settings and original software exports. Export
replication-level output as CSV with these required columns:

`run_id, scenario_id, replication, metric_name, metric_value, unit, software_name, software_version`

Import that CSV in **Imported outputs & analysis**. Check separate run IDs,
scenarios, software/version, units and replication identifiers before using
the summaries and confidence intervals. Download the evidence bundle and keep
the original Simul8 model and export alongside it. SHOIR-IE's native T071
serial-process simulation is a separate practice engine, not Simul8 and not a
replacement for it.

## 7. Persistence, backup and recovery

The research workspace reports whether managed persistence was confirmed. If
the UI reports local fallback or an unconfirmed save, download the project
archive immediately and keep an approved second copy. Supply-chain source
evidence and research project archives are not encrypted by the application;
protect them according to institutional data-handling rules. A project import
creates a new owner-scoped project and verifies archive integrity; it is not a
hosted Supabase restore.

Never use production credentials, upload restricted data, or attempt
production recovery as a local troubleshooting step. Hosted staging
backup/restore is a separate release operation; it is not performed by this
local project-archive workflow and has not been demonstrated by the
project-file export.

## 8. Troubleshooting and verification

- **Missing package:** activate `.venv`, then run
  `python -m pip install -r requirements.txt`.
- **Sign-in or entitlement denied:** use an account provisioned for the
  current environment and verify its existing T090, T055 or T071 entitlement;
  do not bypass the access gate.
- **Upload rejected:** check UTF-8 CSV/XLSX type, file size, duplicate/blank
  headers, required columns, formula cells, units and sensitive fields.
- **No durable save confirmation:** export the project archive and verify the
  managed backend configuration with the environment owner.
- **Unexpected calculation:** check source rows, selected columns, units,
  missing values, assumptions and solver status; compare against an
  independently calculated example before interpreting real data.
- **Poster layout issue:** inspect the actual PPTX and PDF, shorten or
  re-layout user content, and verify the official physical size.
- **Simulation import rejected:** check required columns, finite metric
  values, positive unique replication keys and consistent run/software/unit
  metadata.

From the repository root, run relevant regression tests:

```powershell
python -m pytest -q tests/test_shoir_ieom_project_store.py tests/test_shoir_research_data.py tests/test_shoir_research_statistics.py tests/test_shoir_analysis_reproducibility.py tests/test_shoir_research_workspace_isolation.py tests/test_shoir_research_writing.py tests/test_shoir_research_poster_studio.py tests/test_shoir_supply_chain_workbench.py tests/test_shoir_supply_chain_uploads.py tests/test_shoir_supply_chain_advanced.py tests/test_shoir_simulation_companion.py tests/test_research_quality_center_access.py tests/test_workspace_persistence.py
python -m pytest -q tests
```

The first command validates local code and synthetic fixtures; it does not
prove authenticated hosted acceptance, managed persistence, real-data
methodological validity, print quality or organizer approval.
