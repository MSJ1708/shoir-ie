# SHOIR-IE

Industrial-engineering platform: a Streamlit app (`app.py`, `pages/`) with tested Python engines, and a
Supabase edge function (`supabase/functions/shoir-persistence`) for accounts and saved workspaces.

## Know this before you change anything

- **One process serves every customer.** They share one local SQLite file, `enterprise_full_workspace.db`. A query
  without an owner filter, a module-level variable, or a `st.cache_*` call that is not given the user leaks data
  between customers.
- **The local file is temporary.** It is lost on redeploy. Only the workspace snapshot
  (`workspace_persistence.py`) and records saved through the edge function survive. Never tell a user something is
  saved unless it was.
- **The default backend is production.** `durable_account_store.py` falls back to the live Supabase project. In
  tests, replace `durable_account_store._edge_call`; never sign in or save against the real service.
- `app.py` runs top to bottom on every interaction. Widget keys must be unique, and a button, form-submit,
  file-uploader or data-editor key may not be set through `st.session_state`.

## Commands

```bash
PYTHONPATH=. python -m pytest -q -p no:cacheprovider -n 4 --dist worksteal   # full suite, about 90 s
PYTHONPATH=. python -m pytest -q tests/test_<area>.py                        # focused
python -m streamlit run app.py --server.headless true                       # run the app
```

The virtual environment must be active: the solver tests need its `cbc` on `PATH`. Two migration tests are skipped
unless `SHOIR_TEST_POSTGRES_URL` points at a disposable PostgreSQL.
Delete `enterprise_full_workspace.db*` after test runs; it is created in the working directory.

## Rules that hold everywhere

- **No invented results.** No fixed percentages, KPIs, certificates, "verified" labels, status messages or telemetry.
  Compute it, label it as sample data, or say it is not available.
- **Safety tools fail closed.** Missing input or a method that does not apply gives a message, never a number.
- **Entitlements are cumulative:** Starter < Mid-Tier < Professional < Enterprise < Enterprise Plus. The Research Pack
  is an add-on for research tools only. Do not take away access a customer has already bought.
- **IEOM competition work stays private and admin-only**, and nothing sends competition email.
- Use free, already-installed libraries. Ask before adding a dependency or anything paid.
- Never deploy, merge, apply a migration to a live database, change Supabase settings or touch customer data without
  the owner's approval. New migration files are for review only.
- Do not use `git reset --hard`, `git clean`, force-push, or a new branch or worktree.

## Where to look

- Path rules load automatically from `.claude/rules/`.
- State of the audit: `docs/enterprise/ENTERPRISE_GAP_REGISTER.md`. Pick up from
  `docs/enterprise/SESSION_HANDOFF.md`.
- Behaviour changes need a test that fails without the change.
