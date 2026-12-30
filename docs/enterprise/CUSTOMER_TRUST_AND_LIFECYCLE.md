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

- **Export:** Edit Account > Your data makes one .zip with every table, record, setting and result, and a manifest with row counts and SHA-256 values (`shoir_data_export.py`). It names what is not in it: the password, sessions and the app's own tokens, the state of buttons and form fields, the original uploaded files, payment receipt files, what the account service keeps, what this server held before it last restarted, and the names of other accounts. What the server's shared file holds about the account is in `account/`: its own activity log, security log, sign-in attempts, team roles, referrals made with its code and its subscription requests. Only named columns are read, filtered to the account; never a password or a receipt path, and nothing about another account. The administrator's own export leaves these out, because the administrator's entries name other accounts. The rest comes from the administrator, by the manual procedure in `DATA_REQUESTS_PROCEDURE.md` (owner decision D-12, option A). Every table of the account's own record file is in the file (`records/`), the log and approval tables of a module among them. The app's own counters are not: module run events with their duration, the last module opened, health checks and the lists of tools that the app builds from its code. The app does not save them with the workspace either, so a new deployment of the server removes them, and the page does not name them (it names the five groups above). `tests/test_data_export.py` shows what is in and what is out, and that no other account's rows are in the file.
- **Projects (V7-125):** the app has one saved workspace for each account, not separate projects. It offers saving and opening the workspace, restoring records that were changed in two places, listing, downloading and removing those earlier versions on the account page, and the export above. It does not offer duplicating, archiving or deleting a project, or more than one workspace in an account, because the account service keeps one workspace state per account. Building that would change the stored state and the service, so it needs the owner's approval first. Receipts are read by the administrator only: from the private store through a link that ends after five minutes, or, on a server without the account service, from `payment_proofs/` and no other folder; neither has an automatic deletion, which `DATA_REQUESTS_PROCEDURE.md` covers by hand.
- **Deletion:** there is no account-deletion feature, by choice (owner decision D-12, option A). A written manual procedure now exists: `DATA_REQUESTS_PROCEDURE.md` (2026-12-29). It has not been run, and its retention and reply-time values are for the owner and counsel to set. This is still a gap for any privacy law (PDPL or other) until counsel has advised.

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

## Paid pilot: draft outline (Annex 7.3 and 7.4)

A draft for the owner. No customer has been contacted, and no price is proposed.

- **Who:** 3 to 5 organisations, each with one engineer who has a real problem and a table of data for it.
- **Length:** 6 weeks. Week 1: agree the question, the baseline and how it was measured. Weeks 2 to 5: one workflow with the customer's own data. Week 6: compare and decide.
- **Success is agreed in writing before the start:** the measure, its baseline, the target, and who confirms it.
- **Data:** no patient data and no personal data beyond the user's account. The customer can download everything at the end.
- **Stop at once if:** a result is used for a safety decision, data of another customer appears, or saved work is lost.
- **Before the first pilot:** deploy the reviewed version, confirm a backup of the live service, approve terms and a data processing agreement, name a support contact.
- **Owner decides:** price, contract, customers, support hours.

## Implementation method (Annex 12.19)

A draft. No customer has been through it. "Lead" is the person who delivers; today that can only be the owner of Shoir-IE, so delivery
without the founder is **not** possible yet. "Customer" always means a named person. A stage starts when the one before it is approved.

| # | Stage | Needs | Gives | Does it | Approves it | Done when |
|---|---|---|---|---|---|---|
| 1 | Qualification | One real problem | One-page problem statement | Lead | Customer sponsor | Both agree that the app can help, or stop here |
| 2 | Baseline | Data of the present way of working | The measure, its value and how it was measured | Process owner | Sponsor | A second person gets the same value |
| 3 | People and decisions | Organisation chart | Who decides, uses, supplies data, runs IT | Lead | Sponsor | Every role below has a name |
| 4 | Present systems and data | Access to a sample | List of files, systems and owners | Data owner | IT owner | Each needed field has a source |
| 5 | Way of running it | Stages 1 and 4 | The hosted app, or a stop | Lead | IT owner | The limits in "Procurement answers" are accepted in writing |
| 6 | Data mapping | A sample file | Column mapping, units, industry pack | Lead | Process owner | No required field is missing |
| 7 | Security, privacy, purchasing | The procurement answers | Signed terms, list of personal data | Lead | Customer legal and IT | No open question. Needs a lawyer on both sides |
| 8 | Plan and changes | Stages 1 to 7 | Dates, owners, how a change is agreed | Lead | Sponsor | Written down and accepted |
| 9 | Data check and trial import | A full copy of the data | Cleaned table, list of repeats and gaps | Data owner | Process owner | Every notice of the import is decided |
| 10 | Accounts | List of users | One account each, right plan | Lead | IT owner | Each user signed in. The app has member lists with roles, but they do not decide who sees which data: each account sees only its own |
| 11 | Set-up | Mapping from stage 6 | Working tables and saved workspace | Lead | Process owner | It is there again after signing in anew |
| 12 | Check of the calculation | An example worked out by hand | Comparison | Customer engineer | Process owner | The results agree, or the difference is explained |
| 13 | Acceptance test | Agreed list of tasks | Signed list | Users | Sponsor | Each task done by a user, not by the lead |
| 14 | Training | Stage 13 | Who can do what | Lead | Process owner | Each user does one task alone |
| 15 | Rehearsal and go-live | Export of the present state | Go or no-go | Lead | **Sponsor, in writing** | The way back was tried and took a known time |
| 16 | Close support | Named contact | List of faults | Lead | Process owner | Two weeks without a serious fault |
| 17 | Benefits | Same measure as stage 2 | Before and after | Process owner | Sponsor | Same method, same kind of period, other causes named |
| 18 | Go on, extend or leave | Stage 17 | Decision | Sponsor | Sponsor | If leaving: the full export is checked and deletion is agreed |

**No go-live** without the sponsor's written yes, a signed stage 13, a tried way back and a named person who runs it afterwards.
**Go back** when saved work is lost, another customer's data appears, or a checked result is wrong.

**People to name:** sponsor, process owner, engineering champion, IT and security owner, data owner, purchasing or legal, user groups.
**Change plan:** what changes for each group and when they hear it, one task-based training for each role, a weekly question to users, and a
list of worries with an owner. **Use is measured by** how many named users finished the agreed task in the week; the app has no such report.

**Rehearsal:** `tests/test_implementation_rehearsal.py` runs the software part of stages 6, 9, 11, 12, 15, 17 and 18 with a made-up customer and a local
file. It does not rehearse people, contracts, training, the acceptance test by users (13), sign-in, the account service or connectors.

**The way back.** A save replaces the one before it, so take the full export (Edit Account > Your data) before every go-live. The same page
takes that file again: the customer picks the tables and settings to bring back, can undo it, and saves. Only an unchanged file from the
same account is taken; the app checks a seal that it put on the file. The value behind the seal is part of the saved workspace, so save after
making the file. If the workspace itself is lost, or for a file from another account, the tables are imported from their CSV files.
Records, logs, histories and approvals are not brought back.

## Entering another country (Annex 6.5, 11.2 and 11.3)

The same questions for each country, answered one country at a time. Compliance in one country says nothing about another. The Saudi list in
`docs/LEGAL_RISK_REGISTER.md` is the first use of the legal rows and is itself open.

| Question | Evidence that counts | Stops entry when |
|---|---|---|
| Do industrial customers want it? | Talks or signed interest from three organisations there | None |
| How do they buy? | A real purchasing form or tender | It asks for a certificate we lack |
| Privacy, transfer abroad, where data must be kept | The law, read by a local lawyer | Data must stay in the country and the host cannot do that |
| Cybersecurity and rules of the sector | The framework and whether it binds this customer | It binds, and there is no assessment |
| Contract, buyer protection, intellectual property | A local lawyer's review of the terms | Not reviewed |
| Tax and invoices | A local adviser | Registration is needed and missing |
| Language and accessibility | What customers and the law ask for | A language is required and no qualified person checked it |
| Support | Hours and a named person | Nobody can answer in their working day |
| Competitors | Products they use now, with a source | Not a stop, but it sets the price and the offer |
| Cost of running it | Hosting, support, adviser fees | More than the expected income |

Result for each country: enter, wait or no, with the date and the names of those who answered. **No country is recommended now, and no order
of the Gulf states is given, because none of these questions has customer evidence.** The owner decides.

## Procurement answers (Annex 12.24)

| Question | Answer that the evidence supports |
|---|---|
| Certifications | None |
| External penetration test | None. Internal tests and reviews only |
| Where is data kept | Supabase, and temporary files on the Streamlit host. The region must be confirmed by the owner |
| Encryption in transit | HTTPS to the hosted app and to Supabase |
| Separation of customers | One record file for each account, with isolation tests |
| Single sign-on, two-step sign-in | Not available |
| Data export and deletion | Export: yes, after deployment. Deletion by the customer: not available |
| Software components | `SBOM.cdx.json` |
| Service level, support hours | None promised |
| AI | Optional. Without a key no data leaves for an AI provider. With a key: the question, the saved study, column names and row counts, no cell values |
| Company, insurance, references, tax details | Owner |

## Continuity and suppliers (Annex 12.23)

| Supplier | If it stops | Way out | Not done |
|---|---|---|---|
| Streamlit Community Cloud | The app is not reachable | `streamlit run app.py` works on any Python host | No second host was tried |
| Supabase | No sign-in and no saving; open work stays only in the session | Standard PostgreSQL; restore drill in the runbook | The sign-in function has not been run on another host |
| AI provider (optional) | Built-in replies are used | None needed | |
| GitHub | No new releases | Any full clone holds the history | No scheduled copy elsewhere |

The largest single risk is that one person holds every account. The owner should name a second person.
