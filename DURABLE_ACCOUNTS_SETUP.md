# Durable Shoir-IE accounts

Shoir-IE now uses the provisioned Supabase project **shoir-ie-production** through its managed Edge Function. The Streamlit app does not require a database password or a Streamlit Cloud PostgreSQL secret for account/workspace persistence.

The Edge Function is the authoritative backend for authentication, account approval, 30-day subscriptions, renewal requests, and per-user workspace snapshots.
The application then migrates local-only accounts, hydrates durable accounts after restarts, preserves passwords/profiles/workspaces, records an explicit subscription expiry timestamp, blocks paid accounts after 30 days, preserves expired accounts rather than deleting them, and supports renewal requests that add another 30 days after administrator approval.

The master admin sho is exempt from the paid subscription expiry rule.

Accounts that were already lost from a previous non-persistent deployment cannot be reconstructed by code alone unless a backup exists.

## When the account service is not connected

Registration is closed. The registration screen says that the account service is not connected and that nothing was stored. A request kept only in this server's own file would be lost when the server restarts, and nobody would know.

For local development only, switch the local file on explicitly, with the environment variable `SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE=1` or this setting in the Streamlit secrets:

```toml
allow_ephemeral_local_storage = true
```

Registration then works, and the screen warns that the request is kept only on this server and can be lost when it restarts. Do not enable that setting for the production deployment.

Renewal requests always go to the account service and are not stored locally.
