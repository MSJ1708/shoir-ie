# Playbook inventory (V7-170 to V7-174)

The v7 prompt, section 17, names 22 playbooks. This file says, for each one, whether a written step-by-step procedure for it exists in
this repository, and lists the ones that do not. It was made on 2026-12-29 and updated on 2026-12-30 by reading the repository; nothing in it was checked by
anyone outside the repository. `tests/test_playbook_inventory.py` keeps it honest: the 22 names come from the requirements register,
every file named below must exist, and the counts must match the table.

What the verdicts mean:

- **Written**: a procedure for this area exists and covers it.
- **Partly**: a procedure covers only a part of the area, or covers it only in general terms.
- **Missing**: no procedure. There are rules, reports, tests or a specialist role, but no steps to follow.

**Written 11, Partly 11, Missing 0 of 22.**

| # | Playbook (v7 section) | Verdict | Written procedure | Related parts (rules, reports, tests, roles) | What is missing |
|---|---|---|---|---|---|
| 1 | Identity and account lifecycle (17.1) | Written | `docs/enterprise/playbooks/account-lifecycle.md`, `docs/enterprise/DATA_REQUESTS_PROCEDURE.md`, `docs/enterprise/LIVE_CHECKS_FOR_THE_OWNER.md` | `docs/enterprise/CUSTOMER_TRUST_AND_LIFECYCLE.md`, `tests/test_sign_in_and_password.py`, `tests/test_subscription_renewal_contract.py`, `scripts/provision_staging_e2e_accounts.py` (staging only) | Not run against the live service. The app has no suspend, delete or forgotten-password screen; the procedure says so. |
| 2 | Tenant data access and RLS (17.2) | Written | `.claude/skills/shoir-tenant-isolation-check/SKILL.md` | `docs/enterprise/TENANT_SECURITY_AND_ACCESS_REPORT.md`, `tests/test_workspace_two_accounts.py`, `tests/test_rls_adversarial_postgres.py`, `tests/test_connector_tenant_isolation.py` | Nothing was checked on the live project; the steps for that are in `LIVE_CHECKS_FOR_THE_OWNER.md` and need the owner. |
| 3 | Persistence and conflicts (17.3) | Written | `docs/enterprise/playbooks/persistence-support.md`, `docs/enterprise/OPERATIONS_INCIDENT_AND_RECOVERY_RUNBOOK.md` | `docs/enterprise/PERSISTENCE_AND_RECOVERY_REPORT.md`, `.claude/agents/shoir-04-persistence-workspace.md`, `tests/test_workspace_durability.py`, `tests/test_workspace_persistence.py` | The runbook's backup and restore section is a proposal and was never run on the live service. |
| 4 | Engineering method governance (17.4) | Written | `.claude/skills/shoir-engineering-validation/SKILL.md` | `docs/enterprise/ENGINEERING_METHODOLOGY_REGISTER.csv`, `.claude/rules/engineering.md`, `.claude/agents/shoir-05-ie-math-validation.md` | The register lacks some fields (V7-080), and no licensed engineer has read it. |
| 5 | Module lifecycle and registry (17.5) | Written | `docs/enterprise/playbooks/module-lifecycle.md` | `docs/enterprise/MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv`, `scripts/build_module_register.py`, `.claude/rules/entitlements.md`, `tests/test_module_register.py`, `.claude/agents/shoir-07-module-functionality.md` | Not yet used for a real module change. |
| 6 | Natural-language search (17.6) | Written | `docs/enterprise/playbooks/search-synonyms.md` | `tests/test_shoir_tool_search.py`, `tests/test_search_and_recommendations.py`, `tests/test_search_patterns.py`, `.claude/agents/shoir-09-taxonomy-search.md` | Not yet used by a person who did not write it. |
| 7 | Uploads and validation (17.7) | Written | `docs/enterprise/playbooks/uploads-and-validation.md` | `docs/enterprise/WORKBENCH_AND_DATA_LINEAGE.md`, `tests/test_data_import.py`, `tests/test_shoir_tool_file_intake.py`, `.claude/agents/shoir-11-data-workflow.md` | The content check is not a virus scan. |
| 8 | Statistics and reporting (17.8) | Partly | `.claude/skills/shoir-engineering-validation/SKILL.md` | `tests/test_research_statistics.py`, `tests/test_safe_exports.py`, `.claude/agents/shoir-12-reporting-exports.md` | The skill covers checking a calculation. It does not cover how a report or an export is built and checked. |
| 9 | Simulation (17.9) | Partly | `.claude/skills/solution-validation-testing/SKILL.md` | `.claude/agents/shoir-10-data-science-optimisation.md`, `docs/MODULE_WORKSPACE_CUSTOMIZATION.md` | The skill is about checking optimisation code. Nothing covers checking a simulation model (warm-up, replications, confidence intervals), and simulation methods have no independent golden case (V7-080). |
| 10 | Inventory and spares (17.10) | Partly | `.claude/skills/shoir-engineering-validation/SKILL.md` | `docs/enterprise/ENGINEERING_METHODOLOGY_REGISTER.csv`, `tests/test_shoir_target_engines.py` | The skill is general. Spare-parts criticality has no independent golden case (V7-080). |
| 11 | Warehouse (17.11) | Partly | `.claude/skills/shoir-engineering-validation/SKILL.md` | `tests/test_freight_second_calculation.py`, `tests/test_engineering_calculation_corrections.py`, `tests/test_shoir_target_engines.py` | The skill is general. No steps specific to slotting or warehouse plans, and slotting has no independent golden case (V7-080). |
| 12 | Production and OEE (17.12) | Partly | `.claude/skills/shoir-engineering-validation/SKILL.md` | `tests/test_shoir_target_engines.py`, `.claude/agents/shoir-05-ie-math-validation.md` | The skill is general. No steps specific to OEE or to a production plan. |
| 13 | Quality, SPC and MSA (17.13) | Partly | `.claude/skills/shoir-engineering-validation/SKILL.md` | `tests/test_operating_methods_second_calculation.py`, `tests/test_engineering_calculation_corrections.py`, `tests/test_validation_corrections.py` | The skill is general. The AIAG and NIST documents were not available to compare against (REQ-012, REQ-015). |
| 14 | Safety calculations (17.14) | Partly | `.claude/skills/shoir-engineering-validation/SKILL.md` | `.claude/agents/shoir-06-safety-engineering.md`, `tests/test_safety_methods_second_calculation.py`, `tests/test_safety_and_monitoring_outputs.py` | The skill is general. No licensed engineer has checked the lifting and gage methods, and the NIOSH frequency table is a typed lookup that was not compared with the NIOSH document (REQ-012). |
| 15 | AI agent safety (17.15) | Written | `docs/enterprise/playbooks/ai-safety.md` | `docs/enterprise/AI_GOVERNANCE_AND_EVALUATION.md`, `.claude/rules/security.md`, `tests/test_ai_client.py` | No case was run against a real model (V7-107); the service is off. |
| 16 | API and connectors (17.16) | Partly | `.claude/skills/api-design/SKILL.md`, `docs/enterprise/API_ERP_MES_READINESS.md` (rules for changing an interface) | `.claude/rules/api.md`, `docs/enterprise/CONNECTOR_CONFORMANCE_REGISTER.md`, `tests/test_connector_profile_claims.py` | Running a connector (key rotation, incremental reads) is not written (V11F-I7). |
| 17 | Export provenance (17.17) | Written | `docs/enterprise/playbooks/export-provenance.md` | `docs/enterprise/WORKBENCH_AND_DATA_LINEAGE.md`, `tests/test_csv_release_name.py`, `tests/test_safe_exports.py`, `.claude/agents/shoir-12-reporting-exports.md` | Older exports were not all re-checked against it. |
| 18 | Performance (17.18) | Written | `docs/enterprise/HOSTED_LOAD_TEST_PROCEDURE.md` | `docs/enterprise/FINOPS_AND_PERFORMANCE_REPORT.md`, `scripts/local_load_check.py`, `.claude/agents/shoir-14-performance-reliability.md` | The procedure was never run on the hosted service; it needs facts only the owner can give (its section 3). |
| 19 | Accessibility and RTL (17.19) | Partly | `.claude/skills/accessibility-review/SKILL.md` | `docs/enterprise/INTERNATIONALISATION_ACCESSIBILITY_REPORT.md`, `.claude/rules/ui.md`, `tests/test_accessible_colours.py`, `.claude/agents/shoir-08-ui-ux.md` | Nothing covers right-to-left layout. There is no Arabic interface. |
| 20 | Support (17.20) | Partly | `docs/enterprise/OPERATIONS_INCIDENT_AND_RECOVERY_RUNBOOK.md` | `docs/enterprise/DATA_REQUESTS_PROCEDURE.md`, `docs/enterprise/PILOT_PACKAGE.md` | The incident process is a proposal. No named support person, hours or severity levels: the owner must supply them (V11A-8.8). |
| 21 | Commercial (17.21) | Written | `docs/enterprise/playbooks/commercial.md` | `.claude/rules/entitlements.md`, `docs/enterprise/CUSTOMER_TRUST_AND_LIFECYCLE.md`, `.claude/agents/shoir-16-subscription-commercial.md`, `tests/test_complete_module_entitlement_matrix.py` | Prices and terms are the owner's (V11A-10.3). No retention rule for receipts (V11A-12.23). |
| 22 | Demonstrations (17.22) | Partly | `docs/enterprise/PILOT_PACKAGE.md` | `docs/enterprise/READINESS_BY_SEGMENT.md`, `.claude/agents/shoir-18-product-readiness.md`, `tests/test_first_steps.py` | The pilot package is for a pilot, not a demonstration. There is no demonstration script, and every segment verdict is No-Go or not yet verified. |

## What this does not show

- It shows that a procedure file exists, not that the procedure is good or that anyone followed it.
- The "named playbooks" in `docs/MODULE_WORKSPACE_CUSTOMIZATION.md` are a different thing: analysis families inside the app. They are
  not counted here.

## What is left

The eleven partly written playbooks are the engineering ones (8 to 14), connectors (16), accessibility (19), support (20) and
demonstrations (22). The engineering ones need a licensed engineer to read them; support needs a named person, hours and
severity levels from the owner.
