# Customer trust and lifecycle

Updated 2026-12-25. Legal texts (`docs/PRIVACY_POLICY.md`, terms, refund and cookie policies) were **not changed** and need counsel for any change. This file records facts from the code.

## Data inventory (what the app stores)

| Data | Where | Retention in code |
|---|---|---|
| Account: username, hashed password, e-mail, plan, end date, profile text, referral code | Supabase `shoir_accounts` | Kept until removed by hand; no deletion feature |
| Sessions | Supabase `shoir_sessions` | Expire after their time limit; removed when that customer next signs in |
| Workspace snapshot (inputs, results, record tables) | Supabase `shoir_workspace_states` | Latest version only; overwritten on save |
| Subscription requests and payment proofs | Supabase, private storage | Kept until removed by hand. Since 1e300fac the app server keeps no copy; copies from older releases must be deleted by the owner |
| Local record files | `customer_records/` on the app server | Temporary; lost on redeploy; visitor files removed after 24 hours |
| Security and audit log | Shared SQLite file | No retention rule |
| Model questions | Sent to the AI provider only when the service is turned on | Not logged by the app |

Providers named in the privacy policy: Streamlit, Supabase, Anthropic, an e-mail provider.

## Export and deletion

- **Export:** Edit Account > Your data makes one .zip with every table, record, setting and result, and a manifest with row counts and SHA-256 values (`shoir_data_export.py`). It names what is not in it: the password, sessions, receipts and original uploaded files.
- **Deletion:** there is no account-deletion feature and no data-subject request process. A request has to be handled by the owner directly in Supabase. This is a gap for any privacy law (PDPL or other) and needs the owner and counsel.

## Onboarding and renewal

New users see two first steps (import a table, open a second tool). Both are read from the workspace. They can load a small sample that is labelled as invented and can be removed, and they can skip the steps for good (`shoir_first_steps.py`). Not tried by real new users.

Plans: Starter $29, Mid-Tier Pro $79, Professional $129, Enterprise $199, Enterprise Plus $399; Research Pack +$30 as an add-on. Sign-up and renewal go through manual payment approval. Licence and trial codes are created but never redeemed (open owner decision). A forgotten password needs support (the edge function can change a password only with the current one).

## Claims and their evidence (Annex 10.4)

Use a claim in sales or marketing only when its status allows it. Everything here is about the development branch, not the live app.

| Claim | Evidence we have | Status |
|---|---|---|
| A workflow is faster | None. The app shows a saving only from the customer's own saved baseline | Do not claim |
| Calculations are accurate | Worked references in the tests; checks by software agents. No licensed engineer has reviewed them | Say "tested against worked examples", not "certified" |
| A module is available | Every listed module opens in the tests | Allowed per module, with its stated limits |
| It works with SAP, Oracle or an MES | None. The highest connector level is C2 (tested against a stand-in) | Do not claim |
| Customers can take their data out | `tests/test_data_export.py` | Allowed after deployment |
| One customer cannot see another's data | Isolation tests and internal reviews. No external penetration test | Say "tested internally" |
| Backups can be restored | A drill on a disposable database. The live project's backups are not confirmed | Do not claim for the live service |
| Uptime, response time or support hours | None measured in production | Do not claim |
| It meets a standard or a law (ISO, PDPL, WCAG) | No audit | Do not claim |
| Customers want it and will pay | None in the repository | Do not claim |
| It covers every industry | General methods and nine keyword profiles | Do not claim |
