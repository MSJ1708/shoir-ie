# Architecture assessment

Dated 2026-12-23. Based on reading the code at the start (e253c67) by the architecture agent, and on the changes made since. This is an assessment, not a redesign; no module was split.

## Shape of the system

- **App:** one Streamlit process. `app.py` (11,012 lines) runs top to bottom on every interaction and holds most screens; 73 other Python modules at the top level, three files in `pages/`, each with its own address.
- **State:** Streamlit session state per browser tab. Durable state is a JSON workspace snapshot per account, stored through the Supabase edge function `supabase/functions/shoir-persistence/` (accounts, sessions, workspaces, renewals, admin approvals).
- **Data:** one SQLite file per customer (`shoir_records.connect_records()`), plus a shared file for accounts, payments, membership and logs. Local files are temporary.
- **Entitlements:** `shoir_tier_capabilities.py` (base plan plus optional Research Pack); the module list is in `MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv`.
- **Optional services:** a hosted language model (off unless the owner adds a key and the `anthropic` package), PostgreSQL by direct URL (research studies and enterprise tables), connectors to customer systems (read-only checks).

```
Browser -> Streamlit (app.py, pages/*) -> shoir_page_access / tier checks
                                       -> customer SQLite file (own records)
                                       -> workspace_persistence -> edge function -> Supabase Postgres
```

## Findings

| Topic | Finding | Register ID |
|---|---|---|
| Tenancy | Shared SQLite file and module-level caches were the main leak risk. Customer records now sit in per-customer files; caches checked in the earlier audit were keyed on full content. | SEC-04 to SEC-10 |
| Duplicated engines | Several modules carry their own copy of the same calculation (IRR and the shared dataset are unified; others are not). | ARC-05 |
| File size | `app.py` has about 11,000 lines and one function of about 1,000. Changes are slow and risky. | ARC-08 |
| Default backend | `durable_account_store.py` falls back to the live Supabase project when nothing is configured. A mis-set test environment would reach production. Tests replace `_edge_call`. | ARC-07 (owner decision) |
| Dependencies | `requirements.txt` is unpinned except PuLP; one known advisory (Pillow). | ARC-09, DEP-01 |
| Dead code | Prototype files and three panels imported but never called. Removal is an owner decision. | MOD-20 |
| Value receipts | `shoir_value_evidence.py` shows "100% less time" and "SAR 500" for trivial clicks. | ARC-10 |
| Configuration | Environment keys read by the code: `SHOIR_SUPABASE_EDGE_URL`, `SHOIR_SUPABASE_PUBLISHABLE_KEY`, `SHOIR_DATABASE_URL`, `DATABASE_URL`, `SUPABASE_DB_URL`, `SHOIR_ADMIN_PASSWORD`, `SHOIR_APP_SERVER_SECRET` (optional), `SHOIR_ENVIRONMENT`, `SHOIR_RELEASE`, `SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE`, `SHOIR_ALLOW_LOCAL_POSTGRES`, plot and cache size limits. Values were not read or printed. | |

## Suggested order for the structural work (not done)

1. Make the default backend explicit and fail closed (ARC-07; owner approval).
2. Pin requirements and add an SBOM step to CI (ARC-09).
3. Move one module at a time out of `app.py` behind its existing tests, starting with the largest function.
4. Merge duplicated engines onto the validated ones in `shoir_app_calculations.py`.
5. Remove dead prototype files after the owner agrees.

## Decision records

- **ADR-1 (made):** customer records are separated by file, not by an owner filter alone. Reason: one missed filter must not cross customers. Cost: records must travel in the snapshot to survive a redeploy.
- **ADR-2 (made):** an unresolved merge keeps both sides (earlier versions) rather than choosing silently.
- **ADR-3 (proposed, needs owner):** replace the production-default backend with an explicit setting.
- **ADR-4 (proposed):** move durable records into the existing `shoir_platform_records` tables behind the edge function, so the snapshot no longer carries them. Not started.
