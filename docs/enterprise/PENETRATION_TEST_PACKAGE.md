# Package for an independent penetration tester (V11A-5.1, FU-20)

**Status: not sent. No tester is chosen, nothing is agreed, and no outside test has been done.** Everything the product knows
about its own security comes from internal tests and reviews. This file does not authorise anyone to test anything: the owner
does that in writing (section 2). The cases in section 6 are things to try; none has an outcome yet.

## 1. What this is for, and when it counts as done

Give a tester enough to start on day one and to stay inside safe limits. The item is **done only when** an independent tester
has returned a signed report, every finding has a register row (section 9), and each fixed finding has a retest. Until then
the product says "tested internally" and never "penetration tested" (`CUSTOMER_TRUST_AND_LIFECYCLE.md`).

## 2. Decisions that are the owner's before anything starts

| Decision | Why it cannot be made here |
|---|---|
| Who tests, and whether they are independent of whoever wrote the code | Independence is the point |
| A written authorisation, scope and dates, signed for the owner | Legal; the repository holds no such document |
| White box (source and this package) or black box (a staging address and accounts only) | Cost against depth |
| **Which revision runs on staging.** Record the app commit and the account-service version | The eight reviewed fixes (SEC-15, SEC-20, SEC-23, SEC-35, SEC-36, SEC-37, SEC-41, R2-16) are in the repository and **not deployed anywhere** (`EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`, D-02). A test of the old function finds them again. Deploy them to staging first, or tell the tester which are missing |
| The staging target, its test accounts and a contact who can reset it | Only the owner holds them (`scripts/provision_staging_e2e_accounts.py` makes six fixed identities) |
| Data handling, confidentiality, how a finding is reported and when it may be published | Legal |

## 3. Rules of engagement

- **Staging only.** Never `shoir-ie-app.streamlit.app` and never the production project (`scripts/staging_e2e_guard.py` names both and
  refuses production for the repository's own tests; the tester's tools are not bound by it, so this is a rule, not a control).
- **Disposable accounts with synthetic data.** No customer account, no administrator account, no real payment proof or personal data.
- **No denial of service, no volume above an agreed rate, no social engineering of people, no physical access.** A test of the
  attempt limits needs an agreed window: 30 sign-ins in ten minutes from one address block that address for ten minutes
  (`HOSTED_LOAD_TEST_PROCEDURE.md`, section 4). Say before starting one.
- **Stop and call the owner's contact at once** when a request returns another account's data, a token, a key or a secret.
- Report secrets found in the staging environment without using them; they are to be changed by the owner.

## 4. The system in one page

| Part | What it is | Where it holds data |
|---|---|---|
| The app | One Streamlit process (`app.py`, 3 pages) serving every customer | Each account's records in its own SQLite file (`shoir_records.connect_records()`); the shared `enterprise_full_workspace.db` holds only accounts, payments, membership and logs; local files are lost on redeploy |
| The account service | Supabase Edge Function `shoir-persistence` (Deno), `supabase/functions/shoir-persistence/index.ts` | Postgres tables `shoir_accounts`, `shoir_sessions`, `shoir_workspace_states`, `shoir_subscription_requests`, `shoir_login_throttle`, a private storage bucket for payment proofs |
| The browser | Streamlit's page; the app server, not the browser, calls the account service | A publishable key is the only credential in the browser. The service-role key lives only in the function's environment |

Trust boundaries are those in `docs/SHOIR_SECURITY_THREAT_MODEL.md` (browser to app; session to tool; app to account service to
database; uploaded files to parsers; connector settings to outbound requests; repository to deployment).

## 5. Attack surface

### 5.1 The account service: 15 actions

Each request is a POST with a JSON object and an `action`. The body may not exceed 12 MiB and a saved workspace 8 MiB
(`security.ts`). A session token is stored as a SHA-256 hash; a session lasts 30 days, a renewal-only session one hour.

| Action | Who may call | What it does |
|---|---|---|
| `login` | anyone | Checks a password; opens a session. Attempts are counted per account and per calling address |
| `account_exists` | anyone | Always answers `exists: false`, on purpose, so it cannot be used to find names |
| `register_request` | anyone | Creates a pending account request; payment proof up to 512 KiB (PNG, JPEG or PDF, checked by signature) |
| `logout` | token holder | Ends the session whose token hash and username both match |
| `referral_summary_session` | workspace session | Reads the referral summary of the signed-in account |
| `workspace_load` | workspace session | Reads that account's saved workspace |
| `workspace_save` | workspace session | Writes it; with `base_updated_at` it is a conditional update that can answer 409 |
| `change_password` | workspace session | Checks the current password; ends every other session. Counted per account |
| `renew_request` | workspace or renewal session | Creates a renewal request with a payment reference. Counted per account |
| `admin_payment_proof_url_session` | administrator | A signed, short-lived link to a private payment proof |
| `admin_list_requests_session` | administrator | Lists pending requests |
| `admin_approve_session` | administrator | Approves the pending request with the given id |
| `admin_approve_latest_session` | administrator | Approves the newest pending request, whoever made it |
| `admin_approve_target_session` | administrator | Approves the newest pending request of a named account and request type |
| `admin_decline_session` | administrator | Declines a request |

An administrator session is a session of the account named `sho` that holds the role `Enterprise Admin`. A session names its
account in the request; the service checks that the token belongs to that name.

### 5.2 The app

Sign-in, registration and renewal forms; the administrator queue and payment-proof viewer; the files and pages under `pages/`
(each starts with a sign-in check, so a direct address should show the sign-in screen); file upload and import (CSV, XLSX,
JSON, text); exports (CSV and XLSX must not turn a cell into a formula); connectors (outbound HTTP and SQL, all through
`shoir_connector_guard.py`); the saved workspace and its restore; the app's own limit of five refused passwords per account
in ten minutes (`is_login_rate_limited`; it lets a sign-in through when its own database cannot be read, and the account
service keeps its separate limits).

## 6. Starting cases (hypotheses to try; none has been tried by an outsider)

| Theme | Try | Internal evidence to compare with |
|---|---|---|
| Tenant separation | Read or write another account's workspace with your own token and the other account's name; reuse a token after logout; use a renewal-only token on a workspace action | `handler_test.ts` (SEC-20, SEC-41), `tests/test_connector_tenant_isolation.py`, `tests/test_customer_records.py`, register SEC rows |
| Administrator | Call any `admin_*` action with a normal session, with a renewal session, with an expired one; try to become `sho` through registration | `index.ts` `adminSession`; register SEC rows |
| Sign-in | Tell known and unknown names apart by answer or by time; get round the attempt limits with forged `X-Forwarded-For`, `X-Shoir-Visitor` or a guessed `X-Shoir-App-Secret`; lock another person's account | SEC-15, SEC-35, R2-16 (the reviewed function; not deployed) |
| Sessions | Predict or reuse tokens; keep a session after a password change; find sessions that outlive their end time | SEC-37, SEC-41 |
| Input limits | Bodies over 12 MiB, workspaces over 8 MiB, wrong JSON types, odd Unicode in names, very long references | `security_test.ts` |
| Cross-origin | Call the function from a web page of another origin | SEC-36 (the reviewed function sends no `access-control-allow-origin`) |
| Plans and payment | Request a plan that is not on sale, the Research Pack alone, a made-up payment method | SEC-23, R2-14 |
| Payment proofs | A file that lies about its type; an oversized file; a link that opens another account's proof; a link that does not expire | `index.ts` `storePaymentProof` |
| Uploads and parsers | Zip bombs, huge sheets, XML entities in XLSX, formulas, very long text | `tests/test_data_import.py`, `tests/test_safe_archive.py`, V11-61 |
| Exports | Cells that start with `=`, `+`, `-`, `@` in every export | `shoir_safe_export.py`, `tests/test_safe_exports.py` |
| Connectors | Addresses that reach private ranges, redirects, rebinding, credentials in a URL; a write through a read-only connector | `shoir_connector_guard.py`, `tests/test_rest_connector_refusals.py`, `tests/test_connector_tenant_isolation.py` |
| Streamlit | Direct page addresses without a session; widget keys or query parameters that set `session_state` | `shoir_page_access.py` |
| Secrets and logs | Tokens, passwords or keys in responses, errors, logs or exports | register SEC rows |
| Dependencies | Known vulnerable packages | `pip-audit` in CI; DEP-01 (a Pillow advisory with no fixed release) |

## 7. What to give the tester, and what never

Give: this file, `docs/SHOIR_SECURITY_THREAT_MODEL.md`, the security rows of `ENTERPRISE_GAP_REGISTER.csv`, the staging address, the
disposable accounts and the contact. Source access only for a white-box test.

Never give: the service-role key, any production address or key, any customer data, the administrator password.

## 8. Known and open, so it is not reported as news

SEC-33 (an account step, kept outside the repository), ARC-07 (the app starts against the live project unless told otherwise),
R2-14 (a bare Research Pack record opens Enterprise), QA-N7 (accounts with no end date), the eight reviewed fixes above that are
not deployed, and everything with status `OPEN` or `ISSUE_IDENTIFIED` in the register. The tester may re-test any of these.

## 9. What comes back, and how it is closed

A signed report with, for each finding: where, how to reproduce, what was seen, the effect, a severity (state the scale), and a
suggested fix. Each finding becomes a register row `PT-nn` with the report's reference as evidence. A fix is checked by a test
that fails without it and by the tester's retest, recorded with its date. Critical and High findings reopen the release gate.
A finding the owner accepts is written down as an accepted risk with a review date; Claude does not accept risks.

The matrix rows that stay open until then: V11A-5.1 and FU-20 (the outside test), FU-19.B (the procurement papers: no
certificate or service agreement exists either).
