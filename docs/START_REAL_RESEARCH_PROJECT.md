# Start a Real SHOIR-IE Research Project

This is the customer workflow for an actual study. Use your own approved observations and source records; demo sample rows are not research evidence.

## 1. Sign in and create a project

Sign in with an account that has the existing **Research Pack (T090)** entitlement. Open **Research Quality Center → Projects & Linked Data**, then create a new project with a clear working title.

In **Project protocol**, record the research question, objectives, hypotheses (if applicable), design/methodology, scope, independent/dependent/control variables, measurement units, study population or observation unit, collection method and status. Add the data-owner, ethics or permission reference supplied by the responsible institution. Entering a reference records your declaration; SHOIR-IE does not verify that permission.

## 2. Prepare and attach source data

Use CSV or XLSX files. Current source-vault constraints are:

- Maximum 20 MiB per source file.
- Maximum 50 MiB aggregate raw source bytes per authenticated workspace.
- Maximum 2 MiB aggregate compressed source bytes per authenticated workspace.
- Maximum 20 retained original/derived evidence files across the authenticated workspace.
- Maximum 500,000 rows and 250 columns per selected table/sheet.

Keep the original files unchanged and retain the original outside SHOIR-IE as well. Remove direct identifiers and restricted columns before upload. CSV/XLSX upload preserves text identifiers such as 00123 and literal codes such as NA; numeric/date detection is a suggestion, not an automatic rewrite. XLSX formulas are retained as formula text and are never executed by the research intake; replace formula cells with reviewed static values before analysing them.

For workbooks, select the worksheet(s) explicitly. Give each source table a meaningful, unique heading row. Blank or duplicate headings are rejected.

## 3. Join related tables without losing lineage

In **Datasets & joins**, select two original sources or an existing prepared table and another source/prepared table. Choose the left/right key fields, join type and expected cardinality. Many-to-many joins require explicit confirmation because they may multiply rows.

Blank/null keys never match one another. Mixed types are not silently coerced into a match. Each prepared output row retains the source-file, sheet and original row references from every contributing record. Prepared tables can be joined again, so a project can build a three-or-more-file join in stages. Each saved recipe and result fingerprint is used to rebuild and verify the prepared table; a modified in-memory table is not accepted as the saved result.

## 4. Validate before analysing

In **Validation & analysis**, run structural checks and select the relevant key, required, date/time, numeric, non-negative and unit/currency fields. Review every warning and failure against the actual data owner/source. The validator does not remove records, impute values, convert units or certify source permission.

Choose analysis methods that fit the study design:

- Descriptive summaries: numeric summaries after explicit column selection.
- Two independent groups: Welch t-test or Mann–Whitney U.
- Matched before/after observations: paired t-test or Wilcoxon signed-rank.
- Correlation: Pearson or Spearman.
- Linear regression: random, group-aware or chronological holdout.

For regression, use group-aware splits when repeated observations belong to the same subject/group, and chronological splits for time-ordered data. The selected group/time field is excluded from predictors. The regression tool is a single holdout workflow, not rolling-origin validation or nested cross-validation. Confirm complete-case exclusion before missing/non-numeric model rows are excluded.

Every saved analysis is linked to its selected source/prepared dataset, stores a dataset fingerprint, references the original source-file hashes and creates a separate derived CSV evidence file.

## 5. Reproduce saved results and review evidence

Use **Reproducibility check for saved analysis results** to re-run a saved calculation against the fingerprint-matched dataset. A changed source or a result that does not recalculate is a failure. A matching result still requires research review: the validator uses the same analysis implementation and does not establish the validity of assumptions, sampling, measurement, causality, institutional permission or authorship.

In **Versions & recovery**, review immutable project snapshots, compare versions, restore a prior version as a new save, and export the complete project archive. The archive contains the project, source files, prepared tables, evidence metadata, analysis records, validation reports and version history. Import verifies the manifest and file fingerprints and reassigns the project to the signed-in owner. Download backups regularly.

The workspace UI reports whether the save was confirmed by the configured managed backend. If it reports local SQLite fallback or that persistence could not be confirmed, do not treat that as a durable cloud backup; download the complete archive before closing the session.

## 6. Draft a paper and poster from your records

In **Writing & manuscript**, enter the actual study content, references and contributions. Select the analysis and validation records to include. The completeness/audit report identifies missing sections and invalid or incomplete reference metadata. Generate an editable DOCX draft only after reviewing the content. APA 7 reference formatting is an aid: verify each cited publication, author, DOI/URL and target venue requirements yourself.

In **Research Poster Studio**, select a project-linked computed result and chart fields. The current generic export is a 30 × 40 inch portrait PowerPoint/PDF. It is not an organiser-specific template. Review every text box, chart label, source and reference in PowerPoint and in the PDF at print size before submission.

## 7. Supply-chain and simulation modules

The Supply Chain & Logistics Workbench has inventory movement, procurement/delivery, receipt quantity/fill, stockout, reorder, ageing/slow-moving, count/transfer, ABC/XYZ and supplier-price analysis. Its multi-SKU/multi-location optimizer uses explicit demand, supplier lanes, lead times, capacity, MOQ/multiples, service targets, a common declared currency and optional budget; inspect independent validation before treating any output as a planning candidate. EOQ/turnover are assumption-based calculations, not purchase orders or verified operational recommendations.

The Simulation Experiment Companion supports model documentation, experiment plans, a native SHOIR-IE serial-route simulation and analysis of imported replication output. It does **not** execute Simul8, create Simul8 model files or attest that output came from Simul8. For any competition or course that mandates Simul8, use Simul8 and preserve its native model/output files. Do not present SHOIR-IE as an approved substitute unless the organiser confirms that in writing.

## Evidence boundary

SHA-256 hashes establish byte integrity, not who created a file, the accuracy of the data, ethics approval, source permission, authorship, model validity or scientific conclusions. Use only information you are authorised to process, keep a secure original backup, and have the responsible academic/data owner review the final analysis and outputs.