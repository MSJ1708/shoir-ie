---
paths:
  - "supabase/**"
  - "migrations/**"
  - "durable_account_store.py"
  - "workspace_persistence.py"
  - "database.py"
  - "**/*persistence*.py"
---

# Database and saved work

- Migrations are additive and get a new timestamped file. Never edit an applied one. Never apply one to a live project.
- Every new public table: row level security on, no grants to `anon` or `authenticated`, owner column, index on owner.
- `SECURITY DEFINER` functions set `search_path` and revoke `EXECUTE` from `public`.
- Test migrations with `tests/test_full_migration_history_postgres.py` on a disposable PostgreSQL.
- Saving: "no record", "load failed" and "partly restored" are three different outcomes. Never save over a workspace
  that failed to load. Never report a save the server did not confirm.
- Sign-in state, tokens, roles, tiers and expiry dates never go into a workspace snapshot, and are never restored
  from one.
- Local SQLite: every table holding customer records has an owner column, and every read, write and delete filters on
  it. Uniqueness is per owner. Do not use `INSERT OR REPLACE`; it deletes the other row.
