# Process rules: rule-by-rule check against CLAUDE.md

Checked on 2026-12-30 on `0fc9f44c` (branch `claude/friendly-ritchie-2x5tdv`). This is the check that the Category F rows ask for
at the final review ("Keep the evidence that this rule was followed ... and check it at the final review"). It lists what a
command or a test shows, and what only a person can confirm. It does not replace the review, and a rule that is marked "not
checkable by a command" is not claimed as followed here.

| Rule (CLAUDE.md) | How it was checked | Result |
|---|---|---|
| Never call `sqlite3.connect` for customer data; the shared file holds only accounts, payments, membership and logs | `tests/test_customer_records.py::test_no_customer_module_opens_the_shared_file_directly` (reads every top-level `.py` file and every file of `pages/`; a file outside its allow list that calls `sqlite3.connect` fails it; it does not read other folders). Run in the full suite of 2026-12-30 | 6,155 passed, 56 skipped, 0 failed. The allow list is `app.py`, `durable_account_store.py`, `shoir_connector_guard.py`, `shoir_records.py`, `shoir_workspace_rbac.py` and `workspace_persistence.py`. This check did not read why each of them opens a file; the per-account opener is `shoir_records.connect_records()` |
| Every file in `pages/` starts with `shoir_page_access.require_sign_in()` | `for f in pages/*.py; do grep -q require_sign_in $f; done`, and `tests/test_customer_records.py::test_a_page_shows_nothing_without_sign_in` | 4 of 4 page files name it; the test passes |
| In tests, replace `durable_account_store._edge_call`; never sign in or save against the real service | The module scan replaces it and refuses to run if it is the real function (`tests/test_scan_modules_through_search.py`, 23 tests). 28 test files use `_edge_call` or a fake edge. No request to the account service was made by this session's runs | Holds for the runs of this batch. A test file that forgot to replace it would not be found by this check |
| A button, form-submit, file-uploader or data-editor key is not set through `st.session_state` | The module scan opens all 96 modules twice and shows no exception (`StreamlitAPIException` would be one) | 96 of 96 modules, 0 exceptions. Only the states reached by opening and one rerun |
| No invented results: no fixed percentages, KPIs, certificates, "verified" labels or telemetry | `tests/test_no_fixed_time_saving_claims.py` (text and fixed-number scans of every screen file), the module scan's claim patterns, and this batch's changes (investor demo holds no time saving; twin screens claim no live feed) | Passes. The scans find a claim only when it matches a pattern; they do not read meaning |
| Safety tools fail closed | Not changed by this batch. Covered by `tests/test_safety_and_monitoring_outputs.py` | 77 passed in the run of 2026-12-30 |
| Entitlements are cumulative; the Research Pack is an add-on for research tools only | Not changed by this batch (no file of the plan table was edited: `git diff --name-only 1e7b4189 HEAD`) | Not re-verified beyond the full suite |
| IEOM work stays private and admin-only; nothing sends competition email | `grep -rli ieom --include=*.py .` outside `tests/` | No file outside the tests names it. `tests/test_no_fixed_time_saving_claims.py::test_no_python_file_outside_the_tests_names_the_competition` holds this |
| Free, already-installed libraries; ask before adding a dependency | `git diff --name-only 1e7b4189 HEAD` | No `requirements*.txt`, `pyproject.toml` or lock file changed in this batch |
| Never deploy, merge, apply a migration to a live database, change Supabase settings or touch customer data without the owner's approval; new migration files are for review only | `git diff --name-only 1e7b4189 HEAD` lists no file under `supabase/` and no migration file. The module scan and the tests use local temporary files and a stand-in for the account service | No migration or edge-function file changed in this batch. No deployment was run. That no other action reached a live service cannot be shown by a command; it rests on this session's record |
| No `git reset --hard`, `git clean`, force-push, or a new branch or worktree | `git reflog` and `git branch` | One reflog line, `4cff2ad9 HEAD@{2026-12-27 12:56:21}: reset: moving to HEAD`, from an earlier session. That wording is written both by a mixed reset and by `git stash` and `git reset --hard`, so it does not show which command ran. No stash is left. Whether work was lost then cannot be told from here. The batch since `1e7b4189` made one commit on the existing branch, with a plain push |
| Behaviour changes need a test that fails without the change | Mutation of this batch's newest fixes, 2026-12-30: ranking of sample readings removed, then the investor demo's own twin workspace removed | Both tests failed with the change removed and passed with it restored. The twin screen test and the table test were reversed in the same way on 2026-12-30 (see `TEST_EVIDENCE_INDEX.md`) |
| Delete `enterprise_full_workspace.db*` and `customer_records/` after test runs | `ls` after each run | Removed after each run in this batch; none was present at the end |

## Not checkable by a command

- Who approved what, and when: the owner's instruction of this programme is recorded in `OWNER_DECISIONS.md` and the handoff.
- That no outside message was sent: nothing in this batch sends one, but a command cannot prove a negative across a session.
- The go-live verdict: stays **No-Go until the gates have evidence** (`REMAINING_BLOCKERS_AND_RISKS.md`).
