# Skill to gap implementation matrix

Dated 2026-12-23. "Read" means the skill's instruction file was opened and its checklist used while doing the work. It does not mean the skill made the result better; effectiveness was not measured. Installed means the folder is in `.claude/skills/`. Skills not listed here had no recorded use.

| Skill | Source | Installed | Read during | Gap areas it informed |
|---|---|---|---|---|
| shoir-tenant-isolation-check | first-party | yes | main session | SEC-04 to SEC-10; table map |
| shoir-engineering-validation | first-party | yes | main session; three implementers | ENG entries; methodology register |
| shoir-app-check | first-party | yes | main session; implementers; search agent | MOD entries; AppTest checks of pages |
| shoir-streamlit | first-party | yes | main session; implementers | widget-key and rerun issues |
| code-review-security | OWASP/secure-agent-playbook (CC BY 4.0) | yes | main session | SEC review of connector, sign-in, exports |
| open-source-solvers | hajibabaie/combinatorial-optimization-skills (MIT) | yes | main session; implementers | MILP and cutting-stock checks (ENG) |
| solution-validation-testing | same | yes | main session; implementers | independent checks of optimiser results |
| supabase-postgres-best-practices, data-migration, api-design, accessibility-review, markdown-docs, verification-before-completion | various (MIT) | yes | not recorded | none yet |

Rejected or deferred repositories and reasons are in `SKILLS_AND_RESOURCES_REGISTRY.csv`.
