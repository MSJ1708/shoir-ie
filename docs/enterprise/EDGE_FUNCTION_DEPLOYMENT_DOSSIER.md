# Account service deployment dossier

**Nothing in this file is deployed.** The eight fixes below are in git only. Only the owner deploys, applies a
migration or changes a secret (`CLAUDE.md`, `.claude/rules/release.md`). This dossier gives the owner what is needed to
decide, to deploy to staging first, to check the result and to go back. Written 2026-12-27. No access to the live
service was used.

## 1. What the owner is asked to approve

| Item | Answer |
|---|---|
| What is deployed | The two files `supabase/functions/shoir-persistence/index.ts` and `security.ts` |
| `index.ts` sha256 | `27f4745641aefabac58b072f8db7c6371c56a63f35bfc6eb3037aaf16f8d98e7` |
| `security.ts` sha256 | `735dbf317e1ae10e360a8548b8317572b68060213454605ce8fb55e2e5ea9a2f` |
| Migration needed | None for these eight fixes (section 5) |
| New secret | One, optional: `SHOIR_APP_SERVER_SECRET`, the same value in the function and in the app (section 5) |
| App change needed | None. The app already holds the client side of each fix (commits `b8d89cde`, `1f4a0449`, `2a9e69b4`). Whether the hosted app runs them is not known here |
| First step | Staging only. Production waits for the staging checks in section 8 |

A test (`tests/test_edge_function_deployment_dossier.py`) fails when either file changes without this table being
updated, so the hashes above always describe the files in the repository.

## 2. What is known and not known about the live service

Known, from the October evidence (`docs/release/RELEASE_EVIDENCE_2026-10-26.md`, section 4): on 2026-10-26 production ran
function version 8 (bundle hash `410e22f7af0be8f3ec74bae5a15aec70f8b6a807a540e98a2c5143f4e6b8790d`) and staging ran
version 9 (`0551d88aceeca45ede2b890e874a75f542df670d2f2332a0878f23b5cc0b187e`). Production then lacked the legal and
referral schema.

Not known here: the version and bundle hash that run today, and which application revision the hosted Streamlit app
runs. The owner must read both before deploying. The changes below are measured against commit `993b755b`, the last
commit that changed the function before December. That commit is the nearest repository state to staging version 9; the
repository does not prove they are identical.

## 3. The eight fixes

"Baseline" means the October function (`993b755b`) run against the same test file. Of the 28 handler tests, 18 fail
there and 10 pass. The 10 are guards: they pass on both sides, and the planted faults in section 10 show they can fail.
Test names are quoted exactly as they stand in `handler_test.ts` and `security_test.ts`.

| ID | Problem and change | Where | Proving tests | At baseline |
|---|---|---|---|---|
| SEC-15 (High) | Sign-in limits counted the app server's own address, so about 30 sign-ins in ten minutes could lock out every customer. Limits now count the account and, when the secret is set on both sides, the visitor. A limiter that is down answers 503 `temporarily unavailable`, never `Invalid username or password`. | `security.ts:130` `attemptLimits`, `:165` `namedVisitor`; `index.ts:320`, `:343` | "SEC-15: a visitor named by the application server is counted on its own"; "SEC-15: a busy protection service is reported as busy and nothing is checked"; "SEC-15: a reached limit is reported as too many attempts and nothing is checked"; security_test "one visitor cannot lock an account for its owner"; "customers behind one application server do not use up a shared limit"; "a visitor is accepted only from the application server" | The visitor test fails; the other two handler tests pass (guards) |
| SEC-20 (Medium) | Two devices overwrote each other's workspace. `workspace_save` takes an optional `base_updated_at`. When it is present the save is a conditional update and a lost race answers 409 `WORKSPACE_CONFLICT`; nothing is written. The answer now also carries `updated_at`. Clients that send no revision keep last-save-wins. | `index.ts:792` to `:805` | "SEC-20: a save of the revision the client read replaces it"; "SEC-20: a save of an older revision is refused and writes nothing else"; "SEC-20: a client that names no revision keeps the earlier last-save-wins rule"; "SEC-20: a revision that is not a date is refused before anything is written"; "SEC-20: a session of another customer cannot save to this workspace"; security_test "workspace revision is optional but must be a date" | Four fail; the other-customer test passes (guard) |
| SEC-23 (Medium) | No limit on registrations, and any plan text was accepted for a renewal. Registration and renewal are limited; a renewal needs a plan on sale and the payment method `STC Pay (QR)`; the Research Pack is not a plan on its own and is not offered at registration. | `index.ts:577`, `:864` to `:880`; `security.ts:109` `isPlanOnSale` | "SEC-23: the Research Pack alone cannot be registered as a plan"; "SEC-23: a base plan with the Research Pack is not offered at registration"; "SEC-23: a registration is limited and stores nothing when the limit is reached"; "SEC-23: a renewal is limited and stores nothing when the limit is reached"; "SEC-23: a base plan with the Research Pack is accepted for renewal"; four renewal refusals (plan not on sale, pack alone, payment method not offered, reference too long); security_test "only plans on sale can be requested"; "registration and renewal requests are limited" | Seven fail; the registration-with-pack and accepted-renewal tests pass (guards) |
| SEC-35 (Low) | The time taken showed whether a user name exists. The same password work is done for a name that does not exist. | `index.ts:21`, `:356` to `:360` | "SEC-35: an unknown name costs the same password work and gets the same answer"; "SEC-35: a switched-off account is refused with the same answer and no session" | The first fails; the second passes (guard) |
| SEC-36 (Low) | Any web site could call the service from a browser. The cross-origin headers are no longer sent. | `index.ts:132` | "SEC-36: no answer carries a cross-origin permission" | Fails |
| SEC-37 (Low) | The clean-up function was never called. A customer's ended sessions are removed when that customer signs in; a failure there never stops the sign-in. | `index.ts:229`, `:377` | "SEC-37: signing in removes that customer's ended sessions and no one else's"; "SEC-37: a failed clean-up does not stop the sign-in"; "SEC-37: a refused sign-in removes nothing" | The first fails; the other two pass (guards) |
| SEC-41 (Medium) | There was no way to change a password. The action `change_password` is new: it checks the current password, stores a fresh salted hash and ends every other session of that customer. | `index.ts:813` to `:841` | "SEC-41: a wrong current password changes nothing and ends no session"; "SEC-41: a new password is stored as a fresh hash and the other sessions end"; "SEC-41: a new password that is too short is refused before anything is written" | All three fail |
| R2-16 (Low) | A review found the per-address limit had risen from 30 to 600 for direct callers. Callers that do not prove a visitor keep 30. | `security.ts:149` | "R2-16: a caller that does not prove who it is keeps the small address limit"; "R2-16: a visitor named with the wrong secret is not accepted" | Both pass (guards: the October limit was already 30) |

Two limits of these tests are stated here so nobody reads more into them. The SEC-35 test counts the password
derivations and compares the answers; it does not measure time. All handler tests run the real `index.ts` against an
in-memory stand-in for the database service that records the requests it receives. It checks the shape of each request
(table, filters, body), not how PostgREST executes it. Section 8 closes that gap on staging.

## 4. Compatibility: the app and the function deploy separately

| Pair | What happens | Evidence |
|---|---|---|
| New function, app that sends no revision | Saves work as before (last save wins); the answer also carries `updated_at`, which older apps ignore | "SEC-20: a client that names no revision keeps the earlier last-save-wins rule" |
| New function, app without the secret, or a secret of fewer than 32 characters | The visitor headers are ignored; limits are 8 per account and 30 per calling address in ten minutes, an address all customers share | "R2-16: a caller that does not prove who it is keeps the small address limit"; security_test "a visitor is accepted only from the application server" |
| New function, app whose secret differs | Same as the row above; no error | "R2-16: a visitor named with the wrong secret is not accepted" |
| New function, renewal from the app | Accepted. The app sends the plan and the payment method `STC Pay (QR)` (`app.py:1501`, `:2675`), and the plan labels equal the function's (`tests/test_plan_rules.py`, `test_the_account_service_sells_the_same_plans`) | the same tests |
| Old function (what runs today), new app | `base_updated_at` is ignored, so there is no conflict check and the last save wins (SEC-20 stays inactive). `change_password` answers "Unknown action.", which the app shows as a message. The visitor headers are ignored | `tests/test_sign_in_and_password.py:162` |
| New function, browser callers | None in this repository. The only callers are `durable_account_store.py` and the staging scripts, which are servers. The Excel add-in calls another host (`excel_addin/taskpane.js:37`). The owner should confirm nothing outside the repository calls the function from a browser | `grep` over the repository, 2026-12-27 |

One consequence worth knowing. **SEC-15 does not take effect until the secret is set on both sides.** The comment in
`durable_account_store.py` used to say that without it the service limits sign-ins per account only; the function also
keeps the shared address limit of 30. The comment now says so.

## 5. Database and secrets

**No migration is needed for these eight fixes.** A comparison of the October and current `index.ts` (regular
expressions over `.from()`, `.rpc()`, `.eq()`, `.select()` and the RPC argument names, so a check of the text, not a
parse) finds no new table, RPC, column or RPC argument. The only additions are the action `change_password` and
writes to the existing column `shoir_accounts.password_hash`. The function needs the five tables
`shoir_accounts`, `shoir_referrals`, `shoir_sessions`, `shoir_subscription_requests`, `shoir_workspace_states`, the three
functions `shoir_check_login_throttle`, `shoir_create_registration_request`, `shoir_finalize_subscription_request`, and
the column `shoir_sessions.scope`. A test checks that the repository's migrations create them. Whether production has
all of them is a separate question: the October parity notes (`docs/release/STAGING_PARITY_2026-10-26.md`) list gaps
there, and `20261215182750_registration_approval_workflow_parity.sql` is not applied anywhere this session can see.
Run the read-only checks in section 7, step 2, before deploying.

**Secrets.** The function already needs `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`. This change adds one
optional value, `SHOIR_APP_SERVER_SECRET`, and the app's matching `shoir.app_server_secret` (or the environment variable
of the same name as the function's). It must be at least 32 characters, chosen by the owner, and never put in the
repository, in chat or in a log. Without it everything works as in section 4, only without the SEC-15 benefit. With
it, the cap per calling address rises from 30 to 600 for callers that proved a visitor; that cap is then shared by all
customers, so it bounds load and does not name a culprit.

**Cost.** An unknown name now costs one password derivation (200,000 rounds), as a known name does. The limits in
section 3 bound how many a caller can cause.

## 6. Plan labels stored on accounts

The function accepts these ten labels for a new request: the five base plans, with or without
` + Research Pack ($30 add-on)`. The base plans are `Starter Tier ($29)`, `Mid-Tier Pro ($79)`,
`Professional Tier ($129)`, `Enterprise Tier ($199)` and `Enterprise Plus Tier ($399)`. The app turns a label it does
not know into Starter at sign-in (`docs/enterprise/OPERATIONS_INCIDENT_AND_RECOVERY_RUNBOOK.md`, "Deploying and rolling
back"), and a renewal that names no plan uses the stored one. A stored label outside the list therefore costs the
customer access silently, or blocks a renewal.

## 7. Steps for the owner

1. **Read what is live.** Note the production and staging function versions and bundle hashes, and the JWT-verification
   setting of the function. This dossier changes no setting; deploy with the same ones. Save the live source outside the
   repository as the rollback copy (`supabase functions download shoir-persistence`, or copy it from the dashboard).
2. **Check the stored plan labels and the schema (read-only, counts only, no names or addresses).** In the SQL editor of
   the project:

   ```sql
   select tier, count(*) as accounts from shoir_accounts group by tier order by accounts desc;
   select tier, request_type, status, count(*) as requests
   from shoir_subscription_requests where status = 'Pending'
   group by tier, request_type, status order by requests desc;
   select proname from pg_proc where proname in
     ('shoir_check_login_throttle', 'shoir_create_registration_request', 'shoir_finalize_subscription_request');
   select column_name from information_schema.columns
   where table_schema = 'public' and table_name = 'shoir_sessions' and column_name = 'scope';
   ```

   Stop if a label is outside the ten above, or if a function or the column is missing. A bare `Research Pack ($30 add-on)`
   label is the open decision D-03 in `OWNER_DECISIONS.md`; resolve it first.
3. **Deploy to staging** the two files with the hashes in section 1. Confirm the new version's source hash.
4. **Run section 8 on staging**, with disposable test accounts only (the `shoir-e2e-*` accounts the staging scripts
   create). Never a customer or the administrator account.
5. **Deploy to production** only after every staging check passes and you approve. Repeat section 8 with test accounts.
6. **Set the secret** on both sides, last. Either side first is safe (section 4). Check the SEC-15 row of section 8.

## 8. Checks after deploying (not run: they need the owner and the live service)

| Fix | Check, with test accounts | Expected |
|---|---|---|
| SEC-36 | Send an `OPTIONS` request to the function address | The answer has no `access-control-allow-origin` header |
| SEC-35 | Sign in ten times with an unknown name and ten times with a wrong password; compare the medians | Close to each other (informational; the automated test proves equal work, not equal time) |
| SEC-37 | Sign in with a test account that holds a session past its end time (a renewal-only session lasts one hour). Then count: `select count(*) from shoir_sessions where username_lc = '<test account>' and expires_at < now();` | 0 after the sign-in |
| SEC-20 | Open one test account in two browsers, load, then save in both from the same starting point | The second save shows the conflict message; the first save's work is still there |
| SEC-41 | Change the password in browser A while browser B is signed in | B is refused on its next request; A continues; the old password no longer signs in |
| SEC-23 | Through the staging helper the release gate uses, send a renewal with a plan that is not on sale | 400 with "Select a base plan, with or without the Research Pack." and no new row in `shoir_subscription_requests` |
| SEC-15, R2-16 | With the secret set on both sides: nine wrong passwords for one test account from one browser; then a second test account from a second address | The ninth answers 429 "Too many sign-in attempts"; the second account signs in |

Record each result with the date and the function version. Until then the register keeps these rows at IMPLEMENTED.

## 9. Rollback

- **To go back:** deploy the saved copy from step 1. The deploy changes no data and the data formats do not change: the
  password hash is still `salt$pbkdf2-sha256` with 200,000 rounds, and session tokens are still stored as SHA-256 hex.
  A password changed through `change_password` keeps working after a rollback, and a session created by either version is
  valid for the other. No migration has to be undone.
- **To undo only the secret:** remove it on either side. The limits fall back to section 4, second row.
- **Time to go back:** one deploy. Taking the backup of `shoir_accounts` and `shoir_sessions` first is still wise, because
  customers will change passwords while the new version runs.
- **What stays after a rollback:** passwords that customers changed, the workspace saves made while the new version ran,
  and the ended sessions it removed. All of these are valid for the older function.

## 10. Evidence from this session

| What ran | Result |
|---|---|
| `deno fmt --check` on the four function files | Clean (4 files) |
| `deno check` on `index.ts`, `security_test.ts`, `handler_test.ts` | Clean |
| `deno test security_test.ts` | 12 passed, 0 failed |
| `deno test --allow-env=... handler_test.ts` | 28 passed, 0 failed |
| The same handler tests against `993b755b` | 10 passed, 18 failed (section 3) |
| `python scripts/plant_edge_function_faults.py` | 17 planted faults, 17 caught by the test named for each; the unchanged copy passes |
| Python tests that read the workflow or the function text | 115 passed |

Deno 2.9.10, installed outside the repository. The workflow `.github/workflows/edge-function-check.yml` now runs the same
four commands on every push and pull request that touches `supabase/functions/**`; it has not run on GitHub from this
branch yet. Passing here is not verification in staging or production.

## 11. What this does not prove

- Nothing ran against a real Supabase project, so PostgREST's own behaviour, the edge runtime's CPU limit for a
  200,000-round derivation and the real `cf-connecting-ip` header are untested.
- SEC-35 removes the difference in password work. It does not remove the registration message that says a name is taken.
- The stored plan labels, the live function versions and the production schema are unread. Section 7 reads them.
- The register rows stay IMPLEMENTED, not TEST_PASSED, until section 8 is done.
