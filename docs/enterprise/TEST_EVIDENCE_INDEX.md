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
| Full suite, working tree, second portion (without 3 PostgreSQL files) | two groups at the same time, each `PYTHONPATH=.:tests python -m pytest -q -p no:cacheprovider -n 2 --dist worksteal <files>` | d6135e9 + uncommitted changes | group 1: 851 passed, 1 failed, 426 warnings, 470.7 s; group 2: 1,443 passed, 117 warnings, 571.0 s. The one failure was `tests/test_safe_exports.py` expecting `=ROUND(2.5,0)` to be exported as a value, which was true only while the workbook rounded half to even. The expectation was changed on purpose and a positive test added; `tests/test_safe_exports.py` was then run again alone: 33 passed. The final tree was not run as one single suite. |
| PostgreSQL files, second portion | each file alone, `shoir_test` dropped and created before each (the tests refuse any other database name) | d6135e9 + uncommitted changes | test_atomic_subscription_migration_postgres 1 passed; test_direct_postgres_tables 3 passed; test_full_migration_history_postgres 1 passed |
| Lint | `ruff check .` | d6135e9 + uncommitted changes | clean |
| Edge function | `deno test --allow-all security_test.ts` (binary from the scratchpad) | d6135e9 + uncommitted changes (security.ts and its test changed) | ok, 12 passed, 0 failed. `deno fmt --check` and `deno check index.ts` were not re-run in this portion |
| New tests against the old source | each new test file copied next to `git show HEAD:` source, or into a `git checkout-index` copy of HEAD | d6135e9 | fail on the old code as intended: test_safe_exports 7 of 10 selected, customer records 1, connector isolation 1 (earlier portion); workbook 11, value receipt 3, persistence 1, snapshot size 1 (this portion). The connector profile, MRP and total-time-limit tests were not run against the old code (their old behaviour is a plain constant or a missing feature) |
| Second independent review round | shoir-13 (persistence), shoir-02 (security), shoir-05 (calculations), read-only, at effort medium | cc31fa6 | findings recorded as R2-01 to R2-20 in the gap register; see MODEL_ROUTING_AND_AUTOMODE_EVIDENCE.md for the effort they ran at |

Notes: the Gage R&R, NIOSH and Longley reference values were typed from memory and not compared with the documents. Two durability tests that load after a failure failed once earlier and passed on rerun (cause unknown). One test (`test_viewing_a_page_again_saves_nothing`) failed under heavy load; the cause was a random order of session values, fixed and covered by `test_the_table_that_a_page_uses_does_not_depend_on_chance`. Not run: a real browser, load tests, live smoke tests, the live service.
