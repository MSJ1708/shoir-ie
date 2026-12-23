# Test evidence index

Dated 2026-12-23. Environment: Python 3.13.18, Streamlit 1.69.0, pandas 3.1.2, PuLP 3.3.2 with its bundled CBC, pytest 9.2.0, ruff 0.17.8; four cores; PostgreSQL 16 on a local disposable server; Deno for the edge function checks.

| Check | Command | Commit / state | Result |
|---|---|---|---|
| Full suite (without 3 PostgreSQL files) | `PYTHONPATH=. python -m pytest -q -p no:cacheprovider -n 4 --dist worksteal --ignore=...` on `git checkout-index` of cc31fa6 | cc31fa6 | 2,248 passed, 0 failed, 543 warnings, 6 min 27 s |
| PostgreSQL files | each file on a freshly created disposable database | cc31fa6 | test_atomic_subscription_migration_postgres 1 passed; test_full_migration_history_postgres 1 passed; test_direct_postgres_tables 3 passed |
| Earlier full run (before the follow-up fixes) | same, working copy | uncommitted state before cc31fa6 | 2,183 passed; the 5 other tests needed PostgreSQL that was off, then passed on their own |
| Lint | `ruff check .` | cc31fa6 | clean |
| Security scan | `bandit` medium and up | earlier state | 46 B608, 45 B324, 1 B310, 1 B102; not triaged |
| Dependency scan | `pip-audit -r requirements.txt` | cc31fa6 | 1 advisory: pillow 13.0.0, CVE-2026-137940, no fixed version listed |
| Secret pattern scan over changed and new files | pattern grep | cc31fa6 | no matches |
| Edge function | `deno fmt --check`, `deno test security_test.ts`, `deno check index.ts` | b8d89cd and later edge changes | passed when last run; not re-run after the last commit |
| Independent reviews | shoir-13 (twice), shoir-02, shoir-05 | see AGENT_RESPONSIBILITY_MATRIX.md | first review: accept with follow-ups; second round recorded in SESSION_HANDOFF.md |

Notes: the Gage R&R, NIOSH and Longley reference values were typed from memory and not compared with the documents. Two durability tests that load after a failure failed once earlier and passed on rerun (cause unknown). One test (`test_viewing_a_page_again_saves_nothing`) failed under heavy load; the cause was a random order of session values, fixed and covered by `test_the_table_that_a_page_uses_does_not_depend_on_chance`. Not run: a real browser, load tests, live smoke tests, the live service.
