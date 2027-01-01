# Procedure for data export and deletion requests

Status: written 2026-12-29 for owner decision D-12, option A ("support deletes by hand on request, with a written
procedure, until counsel advises"). **This is an operating procedure, not legal advice.** Nothing in it has been run
against the live service. Every value marked **OWNER TO SET** is a decision for the owner and counsel; none was guessed.

The app has no account-deletion feature on purpose: a deletion path that is wrong cannot be undone. Until counsel
advises, a person does it by hand, with a second look before the delete.

## 1. Decide before the first request (owner and counsel)

| Question | Answer | Why it matters |
|---|---|---|
| Reply time to a customer | **OWNER TO SET** | The customer is told this in step 3 |
| What must be kept after a deletion (payment records, invoices, audit lines) and for how long | **OWNER TO SET** | Decides whether step 5c deletes or only blanks the payment rows |
| Whether the account row is deleted or kept switched off with the e-mail removed | **OWNER TO SET** | A kept row stops the same name being taken by someone else |
| How long Supabase keeps backups of deleted rows | **OWNER TO SET** (read the project's backup page; see V11A-5.5) | A deletion does not reach old backups |

## 2. Receive the request

1. Accept it only from the e-mail address stored on the account (`shoir_accounts.email`). A request from another address
   gets no data and no confirmation that the account exists. Ask the customer to write from the registered address or to
   sign in and use the in-app export.
2. Never ask for or accept a password by e-mail.
3. Write one line in the request log (section 8): date received, type (export or deletion), account name, who handled it.
   Keep no customer data in the log.

## 3. Export request

The customer can do this alone: **Download my data (.zip)** in the app (module `shoir_data_export`). Each table is a CSV
file. Tables too large for the export are named in the file with the module to download them from. The `account/`
folder holds only what the app server has noted since it last restarted: the account's activity log, security log,
sign-in attempts, team roles, referrals and subscription requests. It does not hold what Supabase keeps (section 4) or
receipt files, so for a full answer also send those. Reply with these
steps. If the customer cannot sign in, the owner reads the account's rows in Supabase (section 5b) and sends them from
the registered address only after the check in section 2.

Tell the customer the reply time from section 1.

## 4. What holds an account's data

| Place | What | Key | Written by the current app |
|---|---|---|---|
| Supabase `shoir_accounts` | Name, password hash, e-mail, plan, end date, profile text, affiliate code | `username_lc` | Yes |
| Supabase `shoir_pending_credentials` | A password waiting for approval | `username_lc` | Yes |
| Supabase `shoir_sessions` | Hashed sign-in tokens | `username_lc` | Yes |
| Supabase `shoir_workspace_states` | The saved workspace (session values and the customer's record tables) | `username_lc` | Yes |
| Supabase `shoir_subscription_requests` | Registrations and renewals, payment reference, path of the payment proof | `username_lc` | Yes |
| Supabase storage bucket `subscription-payment-proofs` (private) | The payment proof image or PDF | path in `screenshot_path` | Yes |
| Supabase `shoir_referrals` | Referrer and referred account | `referrer_username_lc`, `referred_username_lc` | Yes |
| App server `customer_records/<40 hex>.db` | The account's record tables while the server runs; **lost at a redeploy** | file name, section 5d | Yes |
| Supabase `shoir_login_throttle` | Counts by a hash of a name and an address | `key_hash` | Yes; holds no name |
| Supabase `shoir_platform_*`, schema `shoir_internal` | Tables made by migrations. **The current app does not write them** (searched on 2026-12-29); check that they hold no rows for the account | `workspace_key` or none | No |

Local copies made by older releases on an app server (`payment_proofs/`, the shared `enterprise_full_workspace.db`) hold
what the older release wrote; delete them on that server if they hold the account (section 5d).

## 5. Deletion request

Do the steps in order. Use a staging project first if you have never done this before.

**a. Check.** The request passed section 2. Nothing in section 1 forbids the deletion (a dispute, a refund still open).
If something must be kept, write what and why in the log.

**b. Read first (read-only).** In the Supabase SQL editor, with the account name in lower case in place of `<name>`:

```sql
select 'shoir_accounts' as t, count(*) from shoir_accounts where username_lc = '<name>'
union all select 'shoir_pending_credentials', count(*) from shoir_pending_credentials where username_lc = '<name>'
union all select 'shoir_sessions', count(*) from shoir_sessions where username_lc = '<name>'
union all select 'shoir_workspace_states', count(*) from shoir_workspace_states where username_lc = '<name>'
union all select 'shoir_subscription_requests', count(*) from shoir_subscription_requests where username_lc = '<name>'
union all select 'shoir_referrals', count(*) from shoir_referrals
  where referrer_username_lc = '<name>' or referred_username_lc = '<name>';
select id, request_type, status, screenshot_path from shoir_subscription_requests where username_lc = '<name>';
```

Write the counts in the log. A second person (or you, an hour later) reads the query and the counts before step c.

**c. Delete, in one transaction.** Replace the lines you must keep by a blanking `update` that follows section 1.

```sql
begin;
delete from shoir_sessions where username_lc = '<name>';
delete from shoir_workspace_states where username_lc = '<name>';
delete from shoir_pending_credentials where username_lc = '<name>';
delete from shoir_referrals where referrer_username_lc = '<name>' or referred_username_lc = '<name>';
delete from shoir_subscription_requests where username_lc = '<name>';   -- or blank the e-mail and the proof path instead
delete from shoir_accounts where username_lc = '<name>';                -- or: update ... set active = false, email = ''
-- Run the counts of step b again here. Every count must be 0 (or the rows you decided to keep). Then:
commit;   -- or rollback; if any count is not what you expect
```

Delete the payment proof objects named by `screenshot_path` (path after `storage://subscription-payment-proofs/`) in the
Storage page of the dashboard, **before** you delete the request rows in the statement above, because the row holds the
path. Read the paths in step b.

**d. App server.** The file name is the first 40 hex characters of the SHA-256 of the lower-case account name:

```bash
python -c "import hashlib; print(hashlib.sha256(b'<name>').hexdigest()[:40])"
```

If `customer_records/<that>.db` exists on the running server, delete that one file. The next redeploy would lose it
anyway. Delete `payment_proofs/<name>_*` if the folder exists on that server.

**e. Check.** Run the counts of step b again (all 0 or as decided). Try to sign in as the account on staging or with the
app: it must be refused. Confirm in the log that the customer's browser session is gone (`shoir_sessions` count 0).

**f. Reply.** Tell the customer what was deleted, what was kept and why, and that **backups are not changed** (say how
long they last, from section 1). Do not describe more than was done.

## 6. What this procedure does not do

- It does not reach Supabase backups, e-mail already sent, or copies the customer made.
- It does not delete a customer's data on a customer's own PostgreSQL or REST system the app connected to; the app only reads those.
- It is not run against the live project by the assistant. Only the owner runs it.

## 7. Questions for counsel

1. Which payment and audit records must be kept, and for how long, in the owner's jurisdiction.
2. The legal reply time and the content of the reply.
3. Whether a switched-off account row may stay for name reservation.
4. Whether backups that cannot be edited are acceptable until they roll off.

## 8. Request log (copy one line per request)

| Received | Type | Account | Checked by | Counts before | Done on | Kept and why | Reply sent |
|---|---|---|---|---|---|---|---|
| | | | | | | | |
