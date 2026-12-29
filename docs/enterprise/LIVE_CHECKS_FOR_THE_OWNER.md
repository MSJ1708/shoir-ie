# Live-service checks that only the owner can run (owner decision D-11)

Written 2026-12-29. **Every statement below only reads.** None of it has been run: the assistant has no access to the
live or staging project. Run it in the Supabase SQL editor of the project you want to check (a staging project first),
and send back **counts and settings only**: no account names, e-mail addresses, tokens or payment data.

The answers decide: D-02 (deploy the account service), D-03 (the bare Research Pack label), D-05 (accounts with no end
date), D-17 (browser roles and pgcrypto), and the rows SEC-01, SEC-04, SEC-14, SEC-42, MOD-11, V7-101, V11-36, V11A-5.2,
V11A-5.5 and FU-8 in the gap register. Until the answers exist those rows keep their status (`IMPLEMENTED` or open).

## 1. Row level security and grants (V7-101, FU-8, V11A-5.2)

Expected from the local replay of the 18 migrations (`tests/test_rls_adversarial_postgres.py`): row level security on for
every table in `public` and `shoir_internal`, and no grant on them to `anon` or `authenticated`. The hosted project may
differ; that is what this finds.

```sql
select n.nspname as schema, c.relname as table_name, c.relrowsecurity as rls_on, c.relforcerowsecurity as rls_forced
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where c.relkind in ('r', 'p') and n.nspname in ('public', 'shoir_internal')
order by 1, 2;

select table_schema, table_name, grantee, privilege_type
from information_schema.role_table_grants
where grantee in ('anon', 'authenticated', 'PUBLIC') and table_schema in ('public', 'shoir_internal')
order by 1, 2, 3, 4;

select schemaname, tablename, policyname, roles, cmd
from pg_policies where schemaname in ('public', 'shoir_internal', 'storage')
order by 1, 2, 3;
```

Read the result like this: any row of the second query is a table a browser role can reach. Any table with `rls_on =
false` in the first query is open to every role that holds a grant on it. Send both lists, not the data.

## 2. Storage buckets (SEC-42, payment proofs)

```sql
select id, name, public, file_size_limit, allowed_mime_types from storage.buckets order by name;
```

Expected: the bucket `subscription-payment-proofs` exists and `public = false` (the function refuses to run if it is
public). Any bucket with `public = true` is readable by anyone who knows a path.

## 3. Functions that browser roles can run (D-17, R2-38)

```sql
select extnamespace::regnamespace as pgcrypto_schema from pg_extension where extname = 'pgcrypto';

select distinct p.proowner::regrole as owner
from pg_proc p join pg_depend d on d.objid = p.oid and d.deptype = 'e'
join pg_extension e on e.oid = d.refobjid where e.extname = 'pgcrypto';

select n.nspname, count(*) filter (where has_function_privilege('anon', p.oid, 'EXECUTE')) as anon_can_run,
       count(*) filter (where has_function_privilege('authenticated', p.oid, 'EXECUTE')) as authenticated_can_run,
       count(*) as functions
from pg_proc p join pg_namespace n on n.oid = p.pronamespace
where n.nspname in ('public', 'shoir_internal') group by n.nspname;
```

If `pgcrypto_schema` is `public`, D-17 option B applies; read that item before you run anything.

## 4. Stored plan labels, accounts without an end date, old sessions (D-02 step 2, D-03, D-05, MOD-11, SEC-37)

```sql
select tier, count(*) as accounts from shoir_accounts group by tier order by accounts desc;

select tier, request_type, status, count(*) as requests
from shoir_subscription_requests where status = 'Pending'
group by tier, request_type, status order by requests desc;

-- D-05: how many accounts the new rule "no end date means no access" would lock (the owner account is excluded).
select count(*) as accounts_without_end_date
from shoir_accounts where subscription_expires_at is null and username_lc <> 'sho' and active is not false;

-- SEC-37: sessions that ended and are still stored.
select count(*) as ended_sessions_still_stored from shoir_sessions where expires_at < now();

-- SEC-01, SEC-14: saved workspaces that still hold a sign-in token (counts only).
select count(*) as workspaces_with_a_token from shoir_workspace_states where state_json::text like '%remote_session_token%';
```

**Stop before D-05 B goes live** if `accounts_without_end_date` is above zero: those customers would be locked until you
set a date. Set the date first (a decision about each account), then deploy. **D-03:** a `tier` of exactly
`Research Pack ($30 add-on)` means a bare-pack record exists; read D-03.

## 5. Backups and restore (V11-36, V11A-5.5)

Not SQL. In the dashboard of the project, read and write down: the plan; whether daily backups are on; how many days are
kept; whether point-in-time recovery is on; the region. Then restore **one backup into a disposable project** and run
section 4 there. Record the date and who did it. Until a restore has been done the register keeps V11A-5.5 open.

## 6. What to send back

A short list: the three result sets of section 1 (names of tables and policies, no row data), the bucket row of section
2, the three results of section 3, the counts of section 4 and the answers of section 5. The assistant then updates the
register rows and says what stays open. Nothing found here is changed by this document.

## 7. The administrator account (D-01, SEC-33)

Option A of D-01, done by the owner in the account service: change the administrator password to a new, long, unique
one kept in a password manager; end the administrator's other sessions (`delete from shoir_sessions where username_lc =
'sho';` is a write: run it only if you decide so); then tell the assistant "done" with the date, and no value. The row
SEC-33 closes on that confirmation. Do not rewrite the repository history (option B) without a separate decision.
