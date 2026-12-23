---
name: shoir-tenant-isolation-check
description: "Prove that one SHOIR-IE customer cannot read, change, delete or infer another customer's data. Use after any change to a query, a table, a cache, a workspace, a connector or a page."
---

# Check tenant isolation

Use two synthetic accounts, `tenant-a` and `tenant-b`, and a temporary database. Never use production.

1. As A, create the record with a recognisable value such as `ALPHA-ONLY-7731`.
2. As B, with the same default names A used (workspace `default`, `WO-001`, `Baseline`):
   - list and search: the marker must not appear, including in counts and drop-downs;
   - read, change and delete by A's exact ID: refused, and A's record is unchanged;
   - save a record with the same natural key: A's record still exists.
3. With no user signed in, open each page in `pages/`: nothing about A or B appears.
4. Sign out as A and sign in as B in the same browser session: none of A's tables remain.
5. Read the SQL. Customer records are opened with `shoir_records.connect_records()`. In a shared or PostgreSQL table,
   every statement has the owner in its `WHERE`, its key and its upsert target; `INSERT OR REPLACE` deletes whatever
   it collides with.
6. Check module globals, `st.cache_*`, background jobs, files on disk and exports for the same gap.

The test must fail on the code before the fix. Examples: `tests/test_customer_records.py`, `tests/test_connector_tenant_isolation.py`.
