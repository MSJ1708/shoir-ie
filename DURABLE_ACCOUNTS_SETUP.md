# Durable Shoir-IE accounts

Shoir-IE now uses the provisioned Supabase project **shoir-ie-production** through its managed Edge Function. The Streamlit app does not require a database password or a Streamlit Cloud PostgreSQL secret for account/workspace persistence.

The Edge Function is the authoritative backend for authentication, account approval, 30-day subscriptions, renewal requests, and per-user workspace snapshots.
The application then migrates local-only accounts, hydrates durable accounts after restarts, preserves passwords/profiles/workspaces, records an explicit subscription expiry timestamp, blocks paid accounts after 30 days, preserves expired accounts rather than deleting them, and supports renewal requests that add another 30 days after administrator approval.

The master admin sho is exempt from the paid subscription expiry rule.

Accounts that were already lost from a previous non-persistent deployment cannot be reconstructed by code alone unless a backup exists.

## What happens when the account service is not connected

Registration is not blocked. The request is stored only in this server's own file, which is lost when the server restarts or is deployed again. The registration screen says so ("kept only on this server"). Sign-in, approval and saved workspaces then also depend on that local file.

The configuration key `allow_ephemeral_local_storage` and the environment variable `SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE` are read by `ephemeral_local_storage_allowed()` in `durable_account_store.py`, but nothing in the app calls that function, so setting them changes nothing today. Blocking registration without the account service would change how sign-up works; it is recorded as an owner decision in `docs/enterprise/ENTERPRISE_GAP_REGISTER.csv` (V11-92).

For the production deployment, connect the account service (the Edge Function above) before accepting any request.
