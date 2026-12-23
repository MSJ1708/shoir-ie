---
paths:
  - "supabase/**"
  - "migrations/**"
  - "durable_account_store.py"
  - "workspace_persistence.py"
  - "workspace_snapshot.py"
  - "shoir_records.py"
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
- Customer records: open them with `shoir_records.connect_records()`, which picks the signed-in account's own file.
  A new table needs a schema function that `create_record_tables()` calls, or a restore cannot fill it. Background
  jobs are wrapped in `keep_account()`.
- A shared table (`SHARED_TABLES`) or a PostgreSQL table has an owner column, and every read, write and delete filters
  on it. Uniqueness is per owner. Do not use `INSERT OR REPLACE` there; it deletes the other row.
- Do not write to a customer's file on a page view where nothing changed: every change is saved to the service.
