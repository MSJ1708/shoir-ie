# SHOIR-IE research and supply-chain workflow guide

**Scope:** customer-facing Research Pack research workspace, Supply Chain & Logistics Workbench, Enterprise Simulation Experiment Companion, and Research Poster Studio.

This guide explains the current software workflow. It does not establish university permission, data authenticity, research validity, student authorship, competition eligibility, or organiser approval. Use a test project and synthetic records before adding real research data.

## 1. Access and boundaries

| Workspace | Existing entitlement |
|---|---|
| Research Quality Center, including Projects & Linked Data | Research Pack (T090) |
| Supply Chain & Logistics Workbench | Mid-Tier Pro (T055) |
| Advanced multi-period network optimization | Existing Enterprise planning entitlement (T060) |
| Simulation Experiment Companion | Enterprise (T071) |
| Research Poster Studio | Research Pack (T090) |
| IEOM Competition Workspace | Canonical administrator identity and role only; not a customer add-on |

A hidden navigation entry is not authorization. The application routes and specialist renderers perform their own authenticated session/tier checks. IEOM competition records remain behind the Admin Panel and the canonical administrator guard.

Before collecting actual data, make sure the signed-in account has the correct entitlement and the managed workspace backend is configured.

## 2. Persistence and backup

The project workspace reuses SHOIR-IE's authenticated workspace persistence mechanism. When the managed workspace backend is configured, the save_user_workspace operation uses the managed backend. If it is not configured, the existing local SQLite fallback may be used; that local file may not survive an ephemeral hosted restart.

The research workspace stores project metadata and version history in the user's workspace state. Original CSV/XLSX bytes are compressed into the same owner-scoped workspace state, subject to the current application-level limits:

- 20 MiB per source file.
- 50 MiB aggregate raw source bytes per authenticated workspace.
- 2 MiB aggregate compressed source bytes per authenticated workspace. This intentionally leaves headroom below the existing 8 MiB managed workspace JSON request cap after base64 encoding and unrelated workspace records.
- 20 source-file objects per authenticated workspace.

A save result is not proof that a remote database/object store is configured. When local fallback is active or a managed save is not confirmed, download and retain the complete project archive before leaving the session. Keep a second copy in an approved secure location under the institution's data-handling rules.

The archive contains:
- The project JSON envelope and immutable version snapshots.
- Original source files.
- Derived result files.
- Prepared datasets and their row-lineage column.
- A prepared-table hash/row-count manifest.
- Evidence and limitations notes.

Import creates a new project under the currently signed-in owner. It validates the project version history, file fingerprints, byte lengths, prepared-table fingerprints, and source references. Imported student-contribution declarations and source permissions remain declarations; import does not authenticate either.

## 3. Create a research project

Open **Research Quality Center → Projects & Linked Data**. Use this project-linked workflow for actual research; the separate Statistics, Regression and Stress Lab examples in the Research Quality Center are demonstrations and must not be presented as observations from your study.

Create a project and enter the title and description. In **Project protocol**, complete:

- Research question, objectives and hypotheses.
- Methodology and study design.
- Study scope and boundaries.
- Independent, dependent and control variables.
- Measurement units and conventions.
- Study population or observation unit.
- Data collection method and source system.
- Project status.
- Data-owner, ethics or permission reference when applicable.

The project-linked upload form also records a provenance class, confidentiality class, dataset description, source-system reference, data owner, collection method, observation period and dataset version for each source. REAL data require a saved project permission reference plus data owner and collection method. CONFIDENTIAL and RESTRICTED datasets are blocked from attachment; remove personal/restricted content and obtain an approved lower classification before upload. Each selected table stores a provenance manifest with the original-byte SHA-256 and an initial non-destructive structural-quality report. Permission references and metadata remain user declarations; the software does not verify them.

Project actions include rename, duplicate, archive/restore and permanent deletion. Permanent deletion requires entering the exact project title. Export a backup before deletion. Version comparison is read-only; restore creates a new version rather than replacing an older snapshot.

## 4. Attach and prepare multiple datasets

Supported table sources are CSV (UTF-8 or UTF-8 with BOM) and XLSX. Legacy XLS, macro-enabled workbooks and executable file types are not accepted by the research intake workflow.

The current limits are 20 MiB per file and 500,000 rows per selected source table, with a 250-column limit. Excel workbook ZIP expansion is bounded to reduce decompression abuse. Formula cells are never executed; formula text is retained with a warning. Replace formulas with reviewed values before analysis.

When uploading multiple files:
1. Set provenance and confidentiality metadata, and complete the source/owner/collection fields.
2. Select all files to attach.
3. Select the worksheet(s) for each XLSX workbook. Multi-sheet workbooks require explicit selection.
4. Attach the selected source tables. A sheet is parsed before its source bytes are retained.
5. Review the stored provenance manifest, initial quality report, row counts, columns, file hashes and source-row ranges.
6. Inspect the role suggestions. Suggestions are not applied automatically.
7. Explicitly map the roles you need: identifier, date, quantity, cost, category, location, supplier, product and unit.
8. Save the confirmed mapping.

Blank and duplicate headers are rejected. Source values are not modified during intake.

### Linked joins

Select the left and right datasets, choose both key columns, choose the join type, and declare the expected relationship:

- one-to-one
- one-to-many
- many-to-one
- many-to-many

Many-to-many must be explicitly confirmed because it can multiply rows. Duplicate non-blank keys that contradict the declared relationship are refused. Blank/null keys never match each other, even when both sides contain blanks. Unmatched source rows remain visible in outer/left/right joins; an inner join can exclude unmatched rows, and the report states the unmatched source counts. No key is guessed. A prepared join can be selected as the input to another join, so multiple original files can be linked in stages; each stage stores its recipe/report and every output row retains the full original source lineage.

The __source_lineage_json column carries the originating file, worksheet, source row number and source SHA-256 for each contributing row. Use the row-lineage inspector to trace a prepared row back to its source record(s).

A joined dataset is a prepared table, not a replacement for its source tables. The join recipe, result fingerprint and lineage are recorded in the project.

## 5. Independent data validation

In **Validation & analysis**, select a source or prepared dataset. Structural checks include:

- Required fields.
- Empty table and exact duplicate rows.
- Selected key fields for blanks and duplicates.
- Missing values.
- Selected date parsing.
- Selected numeric values and non-finite numbers.
- User-selected non-negative constraints.
- IQR outlier screening (review flag only).
- Mixed or unexpected units.
- Source-lineage presence and structure.

The validator never fills missing values or removes rows. A missing date, invalid numeric field or broken source lineage blocks the report; outliers and mixed units create warnings. An IQR outlier is not automatically an error. Units are not converted. Supply expected units explicitly where applicable.

The project integrity check separately verifies:
- Owner association.
- Snapshot ordering.
- Every project snapshot hash.
- Current content against the latest snapshot.
- Attached source/derived-file fingerprints and byte counts.
- Dataset and generated-evidence references.

These checks cannot authenticate a source owner, institutional permission, authorship, representativeness or scientific conclusions. Those require external records and human review.

## 6. Research statistics

The research workspace currently supports:

### Descriptive statistics
For selected numeric columns, the software reports valid count, missing count, non-numeric count, non-finite count, mean, sample standard deviation, median, quartiles, minimum and maximum. Invalid cells are not silently treated as valid numeric observations.

### Two-group hypothesis testing
Choose a measurement, categorical grouping field, two groups, and one method:
- Welch independent-samples t-test, which does not require equal group variances.
- Mann–Whitney U, with a deterministic bootstrap percentile interval for the median difference.

Outputs include sample sizes, excluded invalid/missing rows, test statistic, p-value, alpha, confidence interval where calculated, effect size and diagnostics. Independence is a research-design assumption and cannot be established merely from the table. Distribution screening is not a substitute for study-design review. Do not interpret significance as causality or practical importance.

### Holdout regression
Choose the dependent variable, one or more independent variables and a holdout strategy:
- **Random row split:** random partition with a fixed seed; use only where observations can reasonably be treated as independently sampled.
- **Group-aware split:** choose a subject/group ID; all observations from one group are kept wholly in either training or holdout, never both.
- **Chronological split:** choose a date/time field; training uses earlier timestamps and the latest distinct periods are held out. Observations with the same timestamp are kept together.

The selected group/time identifier is excluded from predictors. The code checks train/test overlap, group overlap or time ordering, and requires more training rows than predictors. Missing/non-numeric observations or missing split IDs are not excluded until the researcher explicitly confirms complete-case exclusion. The chosen strategy, fields, seed/cutoff, partition sizes and data fingerprint are saved with the result.

This is a single holdout split, not rolling-origin time-series validation or nested cross-validation. Group-aware splitting does not prevent every kind of target leakage; review feature construction and temporal availability. Linear-model assumptions and residual diagnostics still require researcher review.

### Reproducibility validation
The Validation & Analysis tab can re-run a saved supported calculation on the currently selected source or prepared dataset. It first checks the dataset fingerprint, then repeats the same method with the same selected inputs/seed and compares key statistics, intervals, effect sizes and fingerprints. The report distinguishes a changed source, a mismatched calculation and a matching calculation. A result that reproduces is still marked as requiring review because the validator uses the same method implementation; it is not an independent mathematical audit or proof of valid assumptions, sampling, permission or authorship.

Analysis records are linked to the project and carry a dataset fingerprint and a separate derived evidence CSV. They are evidence of a software calculation, not an independently verified research finding.

## 7. Supply Chain & Logistics Workbench

The general-purpose Supply Chain Workbench is available at Mid-Tier Pro (T055). It includes:

### Inventory movements
Required fields: movement_id, item_id, event_date, event_type, quantity, unit, location. The event type determines direction; source quantity is a positive magnitude. Review negative balance and reconciliation warnings.

### Procurement and suppliers
Required fields: po_id, item_id, supplier_id, order_date, order_quantity, unit, requested_delivery_date. actual_delivery_date is optional; open orders are not counted as completed deliveries. When supplied, received_quantity is the aggregate quantity received on that PO row: it supports complete/partial/zero-receipt statuses, outstanding quantity and fill-rate calculations. Blank receipt quantities remain unknown, not zero. unit_price and currency must be supplied together to calculate spend; spend is grouped by supplier/item/unit/currency. On-time delivery is calculated only for orders with an actual delivery date.

### Stockout and fulfilment
Required fields: event_id, item_id, location, event_start, requested_quantity, fulfilled_quantity, unit. Optional event end, backorder and lost-demand values are separately recorded; estimates are not inferred from unobserved lost sales.

### Reorder policy
The normal-approximation safety-stock/reorder-point tool documents its demand/lead-time assumptions. It does not validate the assumptions against the real demand process.

### Procurement receipt quantities and spend
The purchase-order analyzer accepts one aggregate row per PO. When an explicit `received_quantity` is supplied, it reports complete, partial, zero-receipt and unknown-receipt orders, outstanding quantities, PO fill rates and supplier/item aggregate fill rates. Blank receipt quantities remain unknown and are never treated as zero. When actual delivery dates are absent, the PO is not counted as delivered for lead-time or on-time metrics. `unit_price` and `currency` must be supplied together; spend is separated by item, supplier, unit and currency.

### Inventory turnover
The turnover workflow requires `period_id`, `item_id`, `location`, `currency`, beginning inventory value, ending inventory value, COGS value and period days. Turnover is calculated as supplied COGS divided by the arithmetic mean of beginning and ending inventory value. Days on hand is period days divided by turnover. The arithmetic mean is not a time-weighted average. Values must use the same currency; zero/undefined average inventory remains explicitly undefined.

### Economic order quantity
The EOQ scenario requires user-entered annual demand, cost per order, annual holding cost per unit, an explicit cost currency, working days, supplier lead time, safety stock, MOQ and order multiple. It displays the classical deterministic EOQ, then the smallest MOQ/order-multiple quantity not below that EOQ. It estimates lead-time demand and a reorder point using the separately supplied safety stock. Annual holding cost includes both cycle-stock holding and the supplied safety-stock holding cost. Assumptions include known stable demand, constant costs and no quantity discounts or stochastic supply/demand. This is a planning scenario, not a purchase order or a validated recommendation.

### Network analytics and validation
The additional tab provides:
- Batch ageing and expiry classification from supplied receipt/expiry dates.
- Slow-moving and obsolete review flags based on last movement date.
- Physical-count reconciliation; no adjustment is posted automatically.
- Transfer-out/in matching only by explicit transfer_id, item and unit.
- ABC/XYZ classification using selected periodic demand and comparable unit costs; absent periods are not zero unless explicitly confirmed.
- Supplier price variance only within matching item, unit and currency.
- A time-phased multi-SKU, multi-location, multi-supplier replenishment MILP.

The T060 network optimizer needs two tables:

**Demand panel**
- sku
- location
- period (positive, contiguous whole periods)
- scenario_id
- demand_qty
- initial_inventory (constant within a SKU/location)
- holding_cost_per_unit
- shortage_penalty_per_unit
- service_level (0.50–1.00, constant within a SKU/location)
- cost_currency (one common currency for holding/shortage costs in the selected scenario)
- Optional storage_capacity_units (consistent across records for a location)

Every SKU/location must have every period. Enter an explicit zero for no demand; do not omit a period.

**Supplier lanes**
- sku
- location
- supplier_id
- currency (must match the demand cost_currency; mixed currencies are refused)
- unit_cost
- lead_time_periods (whole periods)
- supplier_capacity_per_period
- minimum_order_quantity
- order_multiple

The model decides supplier order multiples by SKU/location/supplier/order period, order activation, closing inventory and unmet demand. Supplier orders arrive only after the declared lead time. It enforces per-period SKU/location stock balance, supplier capacity by order period, MOQ, multiples, optional location storage, optional total purchase budget and service targets. All demand holding/shortage costs and supplier purchase costs must use one explicitly declared matching currency; mixed or mismatched currencies are refused.

The UI displays solver status and independent post-solver checks. If solver status is not optimal, or an independent feasibility check fails, there is no recommended decision. Independent checks recalculate arrivals, inventory balance, supplier capacity, minimum orders, multiples, service levels, storage and purchase cost.

The current model is a finite-horizon deterministic MILP. It does not yet model transfers between locations, transportation-routing costs, stochastic demand, expiry-aware replenishment, supplier disruption or fixed order/setup costs. Each demand scenario is solved separately and is not probabilistically weighted. Use observed and permissioned inputs; compare results with operational records before decisions.

When a Supply Chain result is attached to a research project, the original input (or original input bundle) and derived table are stored separately with their own hashes and evidence types. Project attachment additionally requires the same authenticated user to hold the Research Pack (T090) entitlement; Supply Chain T055 alone does not grant access to Research Pack project records. Simulation experiment/output attachments use the same project access requirement.

The **Saved analyses & exports** tab provides CSV, formula-safe XLSX and a results/metadata ZIP for session workspace calculations. This ZIP intentionally does not contain original source bytes; retain original inputs separately or attach the source and derived result to an authorized Research Pack project. The movement, procurement and stockout tabs also provide source-and-result evidence ZIPs.

## 8. Simulation Experiment Companion

The general-purpose Simulation Experiment Companion requires Enterprise (T071).

The model definition tab captures:
- Problem definition and system boundary.
- Entities and attributes.
- Arrivals and distributions.
- Activities and processing assumptions.
- Queues and queue discipline.
- Resources and schedules.
- Routing.
- Assumptions, units and calibration source.
- Intended simulation software/version.
- Run length, warm-up, replication count and random seed.
- User-defined scenario matrix.

The companion exports a model/experiment specification ZIP and can attach it to a project. It is a documented preparation artifact, not a native simulation model.

The output tab imports replication-level CSV with:
- run_id
- scenario_id
- replication
- metric_name
- metric_value
- unit
- software_name
- software_version

The optional metric_definition, observation period, source filename and notes should also be included. The tool checks finite numeric values, positive whole replication IDs, unique run/scenario/replication/metric keys and complete software fields. It reports means, standard deviations, ranges and Student-t confidence intervals where at least two replications are present.

Structural checks do not authenticate the source software, native model or actual run environment. Retain the native simulation model and the original unmodified outputs.

**Competition boundary:** the IEOM 2027 Simulation page's detailed rules specify Simul8 for all simulation modelling and analysis. SHOIR-IE does not generate a native Simul8 model, execute Simul8 or replace it. Do not claim organiser approval without a retained written response.

## 9. Research writing and posters

### Manuscript
The manuscript editor is part of the project workspace. It uses only student-entered text and explicitly selected saved analysis/validation records. Sections include title, authors/affiliation, abstract, keywords, introduction, problem statement, research gap, objectives, literature review, methodology, data/variables, results, statistical analysis, discussion, limitations, conclusion and references.

The DOCX is editable. Missing sections are marked rather than fabricated. The document includes selected stored evidence and its fingerprints, and records limitations. References are not generated or verified by the exporter; verify every citation and apply the required style manually. The default document is a generic working draft, not an official organiser or journal template.

### Poster Studio
Poster Studio accepts a computed analysis chart from the Supply Chain session or project evidence, as well as a manually supplied chart source reference. The poster exports editable PowerPoint and PDF and can attach both to the selected project.

The current generic template uses 30 inches wide by 40 inches high, portrait. This is a default export size, not a universal poster specification. Geometry alone does not prove content compliance or layout quality; confirm the target event or institution's required dimensions. Review all text, chart labels, citations, image rights, overflow, clipping, readability and print output before use.

## 10. Backups and recovery

Download a complete project archive from **Versions & recovery**. Keep it outside the application. To recover, choose a ZIP archive and import it as a new project. The importer checks the project envelope, version hashes, source-file hashes/byte counts, prepared-table hashes/row counts and row-lineage presence.

An archive is not encrypted. Store it only in an institution-approved secure location. Never email confidential or personal source data to an unauthorised recipient.

## 11. Limitations and external prerequisites

Before actual research use, the researcher must still:
- Obtain and retain data-owner/university/ethics approval where required.
- Confirm that the dataset is appropriate and de-identified for its intended use.
- Verify source definitions, units, measurement procedures and sampling design.
- Review model and statistical assumptions and validate conclusions independently.
- Retain original source records and backup archives in an approved secure location.
- For official IEOM Simulation modelling and analysis, use Simul8 unless the organiser provides written clarification approving another process.
- Confirm current event rules, templates, deadlines and category eligibility directly with the organiser.

This platform records user-declared permissions and provenance; it does not independently verify them. No synthetic fixture or example is evidence of a real institutional/industry case.

## 12. Developer verification

Run from the repository root:

~~~bash
python -m pip install -r requirements.txt
python -m py_compile app.py shoir_research_data.py shoir_research_workspace_ui.py shoir_research_writing.py shoir_supply_chain_advanced.py shoir_validation_center.py shoir_simulation_companion.py
python -m pytest -q tests/test_shoir_research_data.py tests/test_shoir_research_statistics.py tests/test_shoir_research_writing.py tests/test_shoir_supply_chain_advanced.py tests/test_shoir_validation_center.py tests/test_shoir_simulation_companion.py tests/test_shoir_ieom_project_store.py
python -m pytest -q tests
~~~

The hosted CI additionally runs the repository platform, security/quality and validation workflows. Treat test runs as evidence only for the exact commit SHA that the workflow reports. Authenticated browser verification and managed backend persistence checks must be completed in the intended staging environment before production use.
