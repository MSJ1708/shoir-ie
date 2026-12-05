# Shoir-IE Research and Competition Deliverables Runbook

## Scope

This runbook describes the evidence-first research workflow embedded in the existing **Research AI** module. It does not add a separate competition-branded navigation page. The same saved project brief can support a research abstract, full paper draft, 30 × 40 inch poster, timed oral presentation, panel Q&A guide and readiness report.

The workflow is a drafting and analysis aid. It does not submit entries, authenticate references, grant data permissions, replace supervisor review, or certify a research result.

## Included in the current implementation

- Owner-scoped research brief saved through the existing research protocol store.
- Optional CSV/XLSX dataset profile with row/column counts, missing-value summary, duplicate count, numeric summaries and a SHA-256 fingerprint. Raw dataset rows are deliberately excluded from the generated ZIP.
- Abstract DOCX, structured full-paper DOCX, editable single-slide poster PPTX (30 inches wide × 40 inches high), oral presentation PPTX (12-minute speaking plan plus 3-minute Q&A), panel Q&A practice guide and JSON readiness audit.
- Optional organizer paper/abstract DOCX templates and poster PPTX template. The builder retains the supplied template's page/slide dimensions, styles and theme where supported. The finished file still requires visual and instruction-by-instruction comparison with the organizer's original template.
- Separate readiness checks for Undergraduate Research presentation, Undergraduate Student Paper and (when selected) Supply Chain & Logistics case study.
- Supply Chain Network Planner T060 link from the research deliverables workflow to the existing Workbench. The current planner supports single-period and bounded 2–24-period single-echelon models.

## Research AI provider configuration

The live Research AI chat requires the Anthropic Python SDK dependency and an owner-managed Streamlit secret at `anthropic.api_key`. The key must be configured directly in the deployment's secret manager/settings; never commit it or paste it into the repository, research brief, or chat. The configured call uses Claude Sonnet 5.5. When the provider is missing or unavailable, Shoir-IE displays a warning and falls back to built-in deterministic guidance. The fallback is not a live model response and must not be described as such.

## Standard workflow

1. Open the existing Research AI module using an account with Research Pack access.
2. Create or select a saved research study. Complete the title, research question, problem, measurable objectives, prior-work/gap summary, data source, collection/preprocessing, methodology, result, statistical analysis, validation, limitations and references.
3. For Supply Chain & Logistics, identify an actual case, baseline period, operational boundary, units, data authority/permission, supply and route capacities, demand, inventory assumptions, disruption/availability facts and measurable outcome. Use the T060 Workbench for the optimization only after confirming the inputs and model fit. Synthetic or simulated examples are for method testing, not evidence of a real-life case application.
4. Upload the current organizer templates before generating the deliverables. If an official template is not available yet, generate an editable working draft and replace it after obtaining the current version.
5. Build the ZIP and extract each file. Inspect all pages/slides, every placeholder, chart title/units, font size, reference and table. Confirm the paper follows the template's exact section order, margins, length and references. The default paper structure is a starting structure, not a substitute for organizer instructions.
6. Replace every bracketed placeholder. Trace each quantitative claim to the actual source dataset and a reproducible run. Distinguish observed data, computed model outputs, simulated scenarios and recommendations.
7. Obtain independent methods/domain review and data-use/ethics clearance where applicable. Re-run the readiness audit after corrections. The audit may show field completeness; it will never certify organizer approval or submission.
8. Rehearse the presentation to the assigned time, then rehearse the separate Q&A guide. Do not present an unverified model output as an observed operational outcome.

## Evidence required before calling a project ready

### Undergraduate Research

- Clear and significant research question; defined objectives and contribution.
- Current literature review with individually verified bibliographic details and a specific gap.
- Transparent and defensible method, data provenance, variable definitions, assumptions and limitations.
- Real computed findings, statistical analysis or other appropriate validation, uncertainty and interpretation.
- Editable abstract and presentation, prepared using the latest organizer template and format.
- Author ownership and originality checked; any support or contribution disclosed as required by the organizer.

### Undergraduate Student Paper

- A complete, student-authored paper, with the required author order and advisor/contributor disclosures.
- Problem motivation, objectives, literature review, data source/collection/preprocessing, method, numerical and graphical results, appropriate statistical tests, validation and limitations.
- Correct and verified citations; no AI-generated or unverified bibliography.
- Exact organizer paper format and length checked manually.
- A presentation consistent with the final paper and reproducible from the retained inputs and analysis.

### Supply Chain & Logistics

- A genuine real-life application (industry, course, co-op or approved academic case, consistent with the competition instructions).
- Permission to use data, appropriate anonymization and no confidential or personal information in shared artifacts.
- Source period, collection, cleaning, units and missing data documented.
- A measurable baseline and comparison scenario, supported by equivalent assumptions.
- Numerical/graphical analysis, appropriate statistical tests, model validation and sensitivity/limitations.
- Supply-chain reviewer checks all supplier, route, demand, inventory, shortage, timing and cost assumptions. T060 is a decision-support model, not an ERP/MRP replacement, a purchase order or proof of realized savings.

### Poster and oral presentation

- The official organizer poster size and current poster template verified. For IEOM Malaysia 2027, the posted guidance specifies 30 inches wide × 40 inches high.
- Poster is self-contained, readable at display distance and includes title/authors/contact, overview, objectives, method, results and conclusion.
- The oral presentation follows the current allotted time. The prepared structure targets 12 minutes speaking plus 3 minutes Q&A; confirm the session instructions before finalizing.
- Charts and tables use consistent labels, units, sample counts and results across the paper, poster and presentation.

## Known limitations and human gates

- Reference metadata and source credibility are not automatically authenticated by this tool. Verify every reference from the publisher, DOI registry or other authoritative record.
- The research brief's data-permission and evidence-review checkboxes are owner attestations, not independent verification or legal/ethics clearance.
- The data profile is descriptive. It does not establish representativeness, data validity, absence of bias or fitness for the research question.
- The automatic chart is descriptive only. It is not inferential statistical evidence and must not be labelled as an effect or causal result without a valid design.
- The generated paper, poster and deck are editable drafts. Template preservation is best-effort; visual inspection against the current official template is mandatory.
- The poster is one editable PowerPoint slide at 30 × 40 inches; check readability, print quality, font embedding and the organizer's current file format instructions.
- The oral deck is a nine-section, 12-minute speaking plan plus title slide. Presenter notes, animations and speech timing need rehearsal by the author.
- Supply Chain T060 supports a single-echelon, time-phased LP with 2–24 periods. It does not model lead times, multi-echelon transfer, perishability or stochastic demand. Verify the packaged CBC solver and exact-head tests before relying on it.
- Authenticated staging save/reload, cross-tenant isolation, mobile/Arabic review, managed export round-trip, independent research review and organizer acceptance remain separate release/acceptance gates.

## Official organizer resources (IEOM Malaysia 2027)

Check the latest instructions before use; organizers may update templates and deadlines.

- Conference and deadlines: https://ieomsociety.org/ieom2027/
- Undergraduate Research competition: https://ieomsociety.org/ieom2027/undergraduate-research-competition/
- Undergraduate Student Paper competition: https://ieomsociety.org/ieom2027/undergraduate-student-paper-competition/
- Supply Chain and Logistics competition: https://ieomsociety.org/ieom2027/supply-chain-and-logistics-competition/
- Poster competition: https://ieomsociety.org/ieom2027/poster-competition/
- Paper template: https://docs.google.com/document/d/1-8tOdNTtw1aGXlby6W294OzSSRPTCGQO/edit
- Abstract template: https://docs.google.com/document/d/1CG1z-0RxlLbdTokbetL0rRWM0s9TPu48/edit
- Poster template: https://docs.google.com/presentation/d/1AhZE6OsrcpA39Rd8_2SbgFF7GPN5QSGC/edit

## Release boundary

These changes are source-code additions on the existing feature branch and must pass exact-head CI and independent review. Do not merge PR #232, deploy migrations/Edge code or claim the hosted application is updated based only on repository source. Do not mark this work as approved, submitted or competition-ready until the evidence and human gates above are complete.
