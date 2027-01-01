# Decisions and inputs only the owner can give

Prepared 2026-12-27 on branch `claude/friendly-ritchie-2x5tdv`. Every fact below was read from the registers, the
code or the git history on that date. Nothing here has been deployed. On 2026-12-29 you wrote, in the task message, "row C you
have my approval make sure it is made nd completed to its best and fullest", and the recommended option of D-04, D-05, D-06, D-07
and D-08 was then applied in the code (commits `816da9bd` and `4de2b265`, pushed to this branch at your "Push them"). Each of those
sections says what is applied and what is still yours. Work that does not depend on these answers continues meanwhile (see
`COMPLETION_MATRIX.md`).

How to answer: reply with the decision number and the option letter, for example "D-04: B". Each brief ends with what
happens next and what happens if you wait.

## Order of urgency

| # | Item | Severity | Why this order |
|---|---|---|---|
| D-01 | SEC-33: the administrator account step | High | Old values are in a public repository's history |
| D-02 | Authorise the edge-function deployment | Critical/High | Three Critical fixes are not active until then |
| D-03 | R2-14: bare Research Pack opens Enterprise | Medium | Pays $30 for Enterprise, today |
| D-04 | ARC-07: the live service is the default | Medium | A local copy can change live data |
| D-05 | QA-N7: accounts with no end date | Medium | Main app and pages disagree |
| D-06 | ARC-09: pin the installed packages | Medium | A rebuild can change behaviour |
| D-07 | R2-25: "Keep what is on this screen" | Medium | Wording against behaviour |
| D-08 | MOD-20: remove four unused files | Low | Needs a CI line changed too |
| D-09 | Four deferred limits (QA-N9, R2-05, R2-29, R2-33) | Low | Accept or reject each |
| D-10 | Write-back and public API (FU-12.A.6, FU-12.A.8) | Scope | Deferred without an owner decision |
| D-11 | Live-service checks only you can authorise | High | Nothing here is verified in production |
| D-12 | Account deletion and data requests | High | Legal; counsel needed |
| D-13 | Scope questions for this release | Scope | Sites, batches, translation, circular measures |
| D-14 | Toolset, pull request and review effort | Process | Keeps the process rules honest |
| D-15 | Other owner decisions already listed | Mixed | One line each, with a recommendation |
| D-16 | Documents about undeployed security fixes sit in a public repository | High | Anyone can read what is not yet fixed |
| D-17 | R2-38: browser roles can run the pgcrypto functions | Low | Found on a local replay; the hosted project is unchecked |

---

## D-01. SEC-33: the administrator account step (High, BLOCKED — USER)

**Decision needed.** What to do about an administrator password hash and the owner's private address that older
versions of `app.py` wrote into the shared file.

**What the evidence shows.** Commit `b3259393` removed both from the code. Nothing reads the hash and the app writes
neither now. A test (`tests/test_sign_in_and_password.py`) checks that the shared file holds no password and no
address. `git show b3259393^:app.py` still contains 13 email-shaped strings and 5 matches for hash or password
settings (counts only; no value is printed here). The repository is public (`gh api` reports `private: false`), and
the old commits are readable by anyone. Which of those strings are the owner's private address or the hash is for the
owner to say; the register keeps those details outside the repository.

| Option | Advantages | Disadvantages |
|---|---|---|
| A. Change the administrator password and treat the old address as public. Leave history alone | Fast, reversible, needs no repository change; makes any leaked hash useless | The address stays readable in history |
| B. A, plus ask GitHub support to purge cached views, and rewrite history | Removes the strings from the repository | `CLAUDE.md` forbids force-push; forks and caches keep copies; breaks every clone and open pull request |
| C. Do nothing | No work | A hash of a guessable password can be cracked offline |

**Implications.** Security: the hash is only as strong as the password. Financial: none. Operational: option A is
done in the account service by the owner. Technical: nothing in the code changes; the register row only closes after
the owner confirms.

**Recommendation: A.** History rewriting does not recall copies and costs more than it protects. Changing the
password makes the old hash worthless.

**What follows.** A: you confirm "done", I record it with the date and no value, and move SEC-33 to CLOSED with your
confirmation as the evidence. The steps are in section 7 of `LIVE_CHECKS_FOR_THE_OWNER.md`. B: I will not rewrite history without your explicit instruction.

**If postponed.** The exposure continues; nothing else is blocked.

---

## D-02. Authorise the edge-function deployment (Critical and High)

**Decision needed.** Permission to deploy the reviewed `shoir-persistence` function to the live project, and who does it.

**What is waiting.** Three Critical rows (SEC-01, SEC-03, HIST-01) say in their own text that they are not fully
effective until the function is deployed. Eight rows are `IMPLEMENTED` and wait for it: SEC-15, SEC-20, SEC-23,
SEC-35, SEC-36, SEC-37, SEC-41, R2-16. R2-14 also needs it. Earlier I told you ten items waited; the correct count
is eight `IMPLEMENTED` rows (ARC-09 and R2-25 are not edge-function items), plus the three Critical rows above.

**Options.** A. Deploy to a staging project first, run the checks in the deployment dossier, then production.
B. Deploy straight to production. C. Wait.

**Recommendation: A.** The dossier (`EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`) lists the exact change, the checks and the
rollback. Production has no restore rehearsal on record (V11A-5.5), so a rollback is the function bundle only.

**What follows.** A: you name a staging project and approve; I do nothing against it myself unless you say so. The
change record in `docs/release/PRODUCTION_CHANGE_PLAN_2026-10-26.md` still applies and needs your approver identity.

**If postponed.** The password-change, conflict-detection and rate-limit fixes stay inactive for customers.

---

## D-03. R2-14: a bare "Research Pack" record opens Enterprise (Medium, BLOCKED — USER)

**Decision needed.** What to do about customers whose stored plan is only "Research Pack".

**What the code does.** `plan_at_sign_in` (`shoir_tier_capabilities.py:287`) maps a stored plan that is exactly
"Research Pack" to Enterprise plus the pack. It exists because, before this release, the pack was stored instead of a
base plan and opened everything up to Enterprise. The deployed edge function still accepts that bare label for new
requests, so a $30 request approved by an administrator gets Enterprise. The new function refuses it (`isPlanOnSale`).

| Option | Advantages | Disadvantages |
|---|---|---|
| A. Deploy the function (D-02) and refuse to approve bare-pack requests until then. Keep the rule for old records until they expire | Nobody loses what they paid for; closes the hole for new requests | The rule stays in the code until the last old record expires |
| B. A, plus limit the rule to records created before a date you give | Closes the hole even if the function is not deployed | Needs the date; needs a code change and tests |
| C. Remove the rule now | Simplest | Takes away access customers already bought, which `CLAUDE.md` forbids |

**Recommendation: A now, B once you give the date** (the date the new rule first reached production).

**What follows.** B: I add the date check with tests and the row closes. A: nothing in the code changes.

**If postponed.** Every new bare-pack request approved by mistake costs the difference between Enterprise and $30.

---

## D-04. ARC-07: the live service is the default (Medium, C APPLIED 2026-12-29; B STILL YOURS)

**Applied 2026-12-29 (option C).** The operations panel now says whether this copy of the app uses the address written in the code,
which is the live service, or an address from the environment or the app's settings (`account_service_source()` in
`durable_account_store.py`, shown by `render_operations_panel` in `shoir_operations.py`). It shows no key and no address. Tests in
`tests/test_sign_in_and_password.py`: `test_the_admin_panel_says_when_the_app_uses_the_address_built_into_the_code` and
`test_a_copy_with_its_own_settings_is_not_reported_as_the_built_in_default`. **Still yours:** option B, refusing to start against the
live service unless told to. It waits until you have read that line on the live app and know that the live app has its own setting;
until then a copy started without settings still signs in and saves against live accounts.

**Decision needed.** Whether the app should refuse to start talking to the live project unless it is told to.

**What the code does.** `durable_account_store.py` reads `SHOIR_ENVIRONMENT` and defaults to "production". With no
settings, `_resolve_supabase_edge_config` returns the built-in production address and its publishable key (a
publishable key is public by design). Staging has no fallback and raises if its settings are missing. So any local or
test copy started without settings signs in and saves against live accounts. Tests avoid this by replacing
`_edge_call`.

| Option | Advantages | Disadvantages |
|---|---|---|
| A. Leave as is | No risk to the live app | A developer copy can change live data |
| B. Require an explicit setting; with none, registration and sign-in stay closed unless the local opt-in is on | Safe by default | If the live app has no setting, it stops working until one is added |
| C. First show you, on an administrator screen, whether the live app is using the built-in default; flip to B once it is not | No outage risk | Two steps |

**Recommendation: C, then B.** I cannot see the live app's secrets, so I cannot know whether B would stop it.

**What follows.** C: a small code change and test, then you read the line. B: change the resolver, update
`DURABLE_ACCOUNTS_SETUP.md`, add tests. Closes V11A-9.1 too.

**If postponed.** Live data stays reachable from any unconfigured copy.

---

## D-05. QA-N7: accounts with no end date (Medium, B APPLIED 2026-12-29; RUN THE COUNT BEFORE YOU DEPLOY)

**Applied 2026-12-29 (option B).** One rule, `subscription_state()` in `durable_account_store.py`, decides for the main screen (`app.py`,
at sign-in and on every page view) and for every page (`shoir_page_access.require_sign_in`): no end date means no access, with the
message "The end date of your subscription is not known, so access is closed. Please contact support." The owner account (`sho`) needs
none. The local copy of the date may end a session early and never extends one. Tests in `tests/test_sign_in_and_password.py`:
`test_one_rule_decides_what_an_end_date_allows`, `test_an_account_with_no_end_date_is_not_signed_in_and_its_session_is_ended`,
`test_the_owner_account_needs_no_end_date`, `test_a_signed_in_session_that_loses_its_end_date_is_sent_back_with_the_reason` and
`test_a_page_says_the_same_thing_as_the_main_screen`. **Before you deploy this version,** run the read-only count of live accounts that
have no end date (`LIVE_CHECKS_FOR_THE_OWNER.md`, section 4). My recommendation was to count first; I have not run it, and each account
it finds would be locked until you set a date.

**Decision needed.** What an account without a subscription end date may do.

**What the code does.** `account_is_expired()` (`durable_account_store.py:1258`) returns `False` for an empty end
date, so the main app lets such an account in. `require_sign_in()` (`shoir_page_access.py:23`) refuses every page for
a non-owner account with an empty end date and says "The end date of your subscription is not known". The two
disagree. The local database backfills a missing date with 30 days after creation (`app.py:508`); the account service
has no such rule that I can see.

| Option | Advantages | Disadvantages |
|---|---|---|
| A. Open: no date means no expiry | Matches the main app | A lost or never-set date gives permanent free access; not fail-closed |
| B. Closed everywhere: no date means locked, with the clear message | Fail-closed; one rule | Anyone with a missing date is locked until you set it |
| C. B, plus the account service sets a date when it finds none | No lock-out going forward | Needs an edge-function change and your rule for the length |

**Recommendation: B, with a read-only count of live accounts that have no end date first.** Safety rule 2 in
`CLAUDE.md` says fail closed. The count tells you how many people B would lock.

**What follows.** B: change the main-app gate, add tests for both screens. A: remove the page check and test it.

**If postponed.** The two screens keep disagreeing.

---

## D-06. ARC-09: pin the installed packages (Medium, B APPLIED 2026-12-29; C NEEDS THE LIVE PYTHON VERSION)

**Applied 2026-12-29 (option B).** `requirements.txt` gives each package an upper bound at the next major version, taken from
`requirements-tested.txt`, and holds Streamlit to the tested minor (`streamlit<1.70`). `pyarrow<27` is declared as well, because the app
and a test import it directly and Streamlit already requires it, so nothing new is installed. Run: the full suite on Python 3.13
(6091 passed, 56 skipped, 0 failed). **Not run:** Python 3.11 and 3.12. This changes how the live app builds. It is on the branch
`claude/friendly-ritchie-2x5tdv` (pushed at your "Push them" on 2026-12-29); nothing was deployed. **Still yours:** option C, exact pins,
which needs the Python version of the live app.

**Decision needed.** Whether `requirements.txt` may be tightened, and the Python version of the live app.

**Facts.** `requirements.txt` pins `pulp` and caps pandas, openpyxl and a few others; `streamlit`, `numpy`, `plotly`,
`scipy`, `scikit-learn`, `requests` and others have no limit. `requirements-tested.txt` has 74 exact versions from
Python 3.13. CI uses 3.11, 3.12 and 3.13. No `runtime.txt` or `.python-version` file says which one the live app uses.

| Option | Advantages | Disadvantages |
|---|---|---|
| A. Leave | No change | A rebuild can pull a new major version and change behaviour |
| B. Add an upper bound (next major) to every package, from the tested versions | Prevents surprise majors; installs on every CI Python | A bound is not a pin; minor releases still move |
| C. Exact pins for one Python version | Reproducible | Needs the live Python version; may not install on the other two |

**Recommendation: B now; C after you tell me the live Python version.**

**What follows.** B: I change `requirements.txt`, run the full suite on 3.13 here and say that 3.11 and 3.12 were not
run. This changes how the live app builds, so I will not push it to anything you deploy from without your word.

**If postponed.** The risk stays; the app has run this way so far.

---

## D-07. R2-25: "Keep what is on this screen" (Medium, C APPLIED 2026-12-29)

**Applied 2026-12-29 (option C).** The button now reads "Save this screen; keep stored records in use" (`workspace_recovery.py`). Its
help text and behaviour are unchanged. The two screen tests in `tests/test_data_import.py` that click it find it by that label.

**Decision needed.** Whether the button should make the screen's records the version in use.

**Facts.** When a conflict is detected the screen's records have already been replaced by the stored ones (the
row's root cause). The button saves the screen's other values over the newer version, takes records the server no
longer held from the saved version, and keeps the customer's records under "Earlier versions of records". Nothing is
lost. The help text now says so.

| Option | Advantages | Disadvantages |
|---|---|---|
| A. Keep the behaviour; change nothing else | Safe; nothing is lost | The label promises more than it does |
| B. Make the screen's records the version in use | Matches the label | When the server's file was lost, the screen holds few records and this would put the small set in use |
| C. A, with a clearer button label ("Save this screen; keep stored records in use") | Honest label, no risk | Wording is the owner's |

**Recommendation: C.** B can make a redeploy look like data loss.

**If postponed.** The label and the behaviour keep differing; the help text explains it.

---

## D-08. MOD-20: remove four unused files (Low, A APPLIED 2026-12-29)

**Applied 2026-12-29 (option A).** The four files are removed. `platform-tests.yml` now compiles `app.py`, `industrial_platform.py` and
`shoir_upgrade.py` only, and `.claude/rules/api.md` and `database.md` no longer list them. Nothing imported them, and the full suite
passes without them (6091 passed, 56 skipped, 0 failed). Git history keeps them; the last commit that holds them is `2aa7fe89`.

**Evidence.** A search of every tracked Python file found four top-level modules that nothing imports, in or outside
the tests, and no dynamic loading of them: `aegis_opt.py` (37 lines), `aegis_sim.py` (57), `database.py` (45),
`enterprise_engine.py` (194). CI only compiles them (`.github/workflows/platform-tests.yml:24`), so removing them
also means editing that line. `.claude/rules/api.md` names `enterprise_engine`. The register also mentions panels and
second branches that nothing uses; those are not in this list.

**Options.** A. Approve removal of these four, with the CI line and the rule text updated and the suite re-run.
B. Keep them. **Recommendation: A** (deletion is easy to undo with git). **If postponed.** 333 lines to maintain.

---

## D-09. Four deferred limits (Low; DEFERRED — AWAITING SCOPE DECISION)

None has an owner decision recorded. Each is "accept" or "fix".

| ID | Limit | Fix would be | Recommendation |
|---|---|---|---|
| QA-N9 | Rows written by an older release on the same disk are not copied after a rollback | Rollback always to a fresh deployment (already documented) | Accept |
| R2-05 | A value set back by another server within one hour is overwritten (needs two servers) | Change how a server recognises its own content | Accept while there is one server |
| R2-29 | An undefined ROI is stored as 0.0 because the column is NOT NULL; the safe reader returns None | A nullable column: a migration for your approval | Approve the migration when migrations are next applied |
| R2-33 | A hand-made table of 19,000 columns takes up to 12 s to open | A tighter column limit; needs the largest real workspace | Accept; set the limit when a real workspace is known |

R2-35 (payback with flows 1e9 times the investment) is not here: it is cheap to make fail closed, so I will do that.

**Applied 2026-12-29.** R2-35: a payback is a number only when rounding cannot change it; otherwise it is not calculated and the
screen says why (`tests/test_payback_precision_limit.py`). R2-29: the column is nullable. It lives in each account's own record file,
not in the Supabase project, so no Supabase migration is involved. The first time the app prepares an account's record file after this
version is deployed, that one table is rebuilt inside a savepoint, the row counts are compared, and the rebuild is rolled back on any
difference (`make_bridge_roi_nullable` in `shoir_value_evidence.py`, tested in `tests/test_value_receipt_claims.py`). That is a change
to customer files that happens at the first open, so deploying it is your decision. **Not changed:** QA-N9, R2-05 and R2-33 stay open.

---

## D-10. Write-back and a public API (deferred requirements)

**FU-12.A.6, writing to other systems.** The follow-up prompt (section 12.A.6) says to default new integrations to
read-only until the use case, data ownership, vendor-supported API and risk controls are approved, and never to
submit orders or change setpoints from a calculation alone. Deferral is consistent with it. Cost if built: an
allowlist per entity, dry-run preview, role approval, idempotency, kill switch and external-ID history. **Keep
deferred** until a customer names a system and a use case.

**FU-12.A.8, public API and webhooks.** Section 12.A.8 treats a public API as a stable product, with versioned paths,
OpenAPI, scoped service credentials, per-tenant enforcement, signed webhooks and contract tests. The register's reason
holds: no customer needs one, and it needs a second service beside Streamlit. **Keep deferred.**

**What follows either way.** I write nothing for these until you decide. If you decide to build, I need the first
customer system and the one workflow to start from.

---

## D-11. Live-service checks only you can authorise or perform

| Row | What is missing | What I prepare |
|---|---|---|
| SEC-04, SEC-42 | Not probed on the live site | A list of requests to try, in the dossier |
| MOD-11 | Plan names stored in the live database | A read-only query |
| V11-36, V11A-5.5 | Live backups confirmed on; one restored into a disposable project | A checklist; the restore drill ran on a disposable PostgreSQL only |
| SEC-14, SEC-01 | Old rows still hold values; clearing them changes live data | The query, for your review |
| V7-101, FU-8 | Live row-level security and storage policies not inspected | A read-only inspection script |

**Recommendation.** Approve a staging project for the same checks, then decide about production. **Prepared 2026-12-29:** every read-only statement and dashboard check is in `LIVE_CHECKS_FOR_THE_OWNER.md`; none has been run.

---

## D-12. Account deletion and data-subject requests (High)

The app exports all data of an account. It has no deletion. Counsel and you must decide retention, what is deleted,
what is kept for audit, and the reply time. **Options.** A. Support deletes by hand on request. B. A self-service
button. C. Neither yet. **Recommendation: A until counsel advises**, with a written procedure. I will not build B
before then, because a deletion path that is wrong cannot be undone. **Done 2026-12-29 (owner approved the recommendations):** the written procedure is `DATA_REQUESTS_PROCEDURE.md`. Its retention periods, reply time and backup facts are marked OWNER TO SET.

---

## D-13. Scope questions for this release

For each, "not in this release" is the recommendation unless you say otherwise. Rows stay open until you answer.

| Question | Rows | Recommendation |
|---|---|---|
| Organisations, roles and rights per site | V11A-12.9, FU-14.A.1, V11E-H4 | Not now; one account per customer |
| Batch and event semantics | V11E-H5 | Not now |
| Circular and sustainability measures | V11E-H8 | Not now |
| A translation layer, and Arabic | V11A-12.30, V7-128, FU-10-language | Review package only; no Arabic claim until a qualified reviewer approves |
| SFTP, SOAP, EDI, XML connectors | FU-12.A.2 | Only when a customer names a system |
| A second host | V11A-12.23 | Decide with the first paying customer |
| A standards watch | V11F-I16 | Decide when a standard is bought |
| An e-mail service for registration and forgotten passwords | V11A-8.4 | Needs a sending service (cost unknown); decide with D-12 |

---

## D-14. Toolset, pull request and review effort

- **Hooks, permission policy, extra skills or plugins (REQ-003, REQ-044, V7-060, V11D-G4, REQ-047).** You chose the
  smallest toolset and to keep ECC. Recommendation: no change.
- **A pull request (V7-002).** No CI runs on this branch. I read the trigger block of all ten workflows: pushes
  trigger only on `main`, `feature/**` and two named branches, none of which matches `claude/**`; pull requests
  trigger on `main` (and a few named branches). I open none unless you ask. Recommendation: open a draft pull
  request once the first batch is reviewed, so CI runs for the first time. The weekly security scan in
  `security-quality.yml` is already scheduled; it runs once that file is on `main`.
- **Reviews at high effort (R2-20, V7-013).** I will run this directive's reviews at `high` effort, because the
  policy floor in the register is "high or higher". `max` costs more and I will not use it unless you ask.
- **Measuring AutoMode's effect (V7-015, NOT_STARTED).** Not worth the allowance; recommendation: leave it.

## D-15. Other owner decisions already listed

These are in `REMAINING_BLOCKERS_AND_RISKS.md`. Recommendation in the last column.

| Decision | Recommendation |
|---|---|
| Legacy Research Pack accounts keep Enterprise until expiry; which dependencies the pack may open | Keep until expiry (see D-03); list pack dependencies for your review |
| Mid-Tier users lose six Workbench modules | Tell affected customers before release; do not restore silently |
| Reworded catalogue, plan and approval-email text; modules named "Real-Time" or "Live" | You review the list I produce; I change no public wording myself |
| Licence and trial codes are never redeemed | Remove the codes or build redemption; decide before any trial |
| Turning on the AI service | Keep off; it needs a paid key and a live evaluation |
| Alarm limits 7.1 mm/s and 80 °C are starting values | Supply the customer's limits before any customer relies on them |
| PostgreSQL connectors check the server certificate by default (R2-19) | Confirm; customers with a mismatched certificate write `sslmode=require` |
| The status name `INDEPENDENTLY_VALIDATED` (V11-15, V11-16) | The register defines it as a check by another agent that did not write the fix, and not as an external audit; the checks were made by internal agents. Keep the name with that definition, or rename it (for example `AGENT_CHECKED`); a rename touches the register, `scripts/build_gap_summary.py`, `scripts/build_completion_matrix.py`, `scripts/build_traceability_map.py` and the summary tables. I changed nothing, and I do not call these rows independently reviewed; the register's prose also says 'independent review' in many rows (the handoff counted 144 mentions), made by agents of the same toolchain, and the same question applies to that wording |
| Industrial Workbook page after the workbook was left out of a saved workspace (R2-37 limit 3) | When a saved workspace is over its limit and only the sheet comes back, opening the page replaces it with the demo sheet. Recommendation: start the page from the saved sheet when its workbook is missing; it is a change to the page, so I made none |
| Browser started by kaleido contacts www.google.com (R2-37) | When a real chart picture is drawn, the Chrome that kaleido starts makes its own background request to www.google.com (the proxy refuses it). The chart page names no outside host. Recommendation: accept as a recorded limit, or approve a change to how the browser is started (a new dependency decision); I made none |


## D-16. Documents about undeployed security fixes sit in a public repository (High)

The repository is public: `gh api repos/MSJ1708/shoir-ie` on 2026-12-29 returned `private: false`. Three kinds of file
in it describe weaknesses that are not fixed on the live service: `EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md` (the exact change for
eight fixes that are **not deployed**, SEC-15, SEC-20, SEC-23, SEC-35, SEC-36, SEC-37, SEC-41 and R2-16),
`PENETRATION_TEST_PACKAGE.md` (the attack surface and the cases to try, sections 5 and 6, which names the same eight as
undeployed) and the rows of the two registers. Nothing here is a secret. Together they tell a reader what to try and which
of it is still open.

**What is already out.** The dossier has been on the branch `claude/friendly-ritchie-2x5tdv` on GitHub since the push of commit
`1cb32039` (2026-12-27 15:40 UTC). The penetration package went out with your "Push branch" on 2026-12-28 (15:39 UTC, commit
`f2b21554`; `SESSION_HANDOFF.md` records it). Three more pushes followed on 2026-12-29: 08:40 and 08:58 UTC, and 16:50 UTC at your
"Push them", which moved the branch from `2aa7fe89` to `4de2b265` (`git ls-remote` showed that head afterwards). Later pushes appear in
the reflog; `git ls-remote` gives the head now. The first version of this paragraph said that the package and every later commit were
local and that I would push nothing more without your word. That was out of date from 2026-12-28, and I did not correct it then. These
dates come from git's own record of the branch (the reflog and `git merge-base --is-ancestor`); I changed no repository setting.

**Options.** A. Deploy the eight fixes first (D-02); the files then describe weaknesses that are closed. B. Make the repository
private until they are deployed (the dossier is already on the branch, and git history keeps it, so only a private repository
hides it). C. Keep it as it is and accept that the open items can be read. **Recommendation: A**, because it also closes the
weakness, and B in the meantime. The penetration package does not need to be in the repository: it can be sent to a tester as
a file once you choose one. It is in the branch's history already, so taking it out of the newest commit would not hide it; only B would.


## D-17. R2-38: browser roles can run the pgcrypto functions (Low, BLOCKED — USER)

On a local replay of the 18 tracked migrations, `CREATE EXTENSION pgcrypto` (migration `20260925093546`) puts the extension in schema `public`, and
all 36 of its functions can be run in SQL by the browser roles `anon` and `authenticated` (tested). They read no customer table. Some cost server
time on purpose. **Whether a browser role can reach them through the Data API was not tested**: 29 of the 36 take two or more unnamed parameters, and
I believe a call by name needs parameter names, so that route may reach few of them (not verified). In the same replay no Shoir-IE table row and none
of its own functions can be reached by those roles (`tests/test_rls_adversarial_postgres.py`). **I have not looked at the hosted project**, so I do
not know whether it has the same layout.

**Options.** A. Someone with access runs `select extnamespace::regnamespace from pg_extension where extname='pgcrypto'` on the hosted project and
tells me the answer; nothing changes. B. Approve `docs/enterprise/proposed_migrations/REVIEW_ONLY_revoke_public_function_execute.sql`: it removes
EXECUTE on the functions of the pgcrypto extension, and on no other function, from `PUBLIC`, `anon` and `authenticated`, and gives it to
`service_role`. Its rollback is the other file, `REVIEW_ONLY_revoke_public_function_execute_ROLLBACK.sql`, which gives EXECUTE back to `PUBLIC` for
those functions only. (The first version of this file offered `GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO PUBLIC` as a one-line rollback.
That line also opens the five Shoir-IE functions, which are closed on purpose; the internal agent review of `e2e0b922` found it.) Both files were
applied only to the local replay, inside a transaction that was rolled back. **B does not cover a function made later**: a new function in `public`
can be run by `PUBLIC` until its own migration revokes that, and a schema default privilege cannot change it (tested). C. Leave it.
**Whoever runs B must be the role that owns the functions, or a superuser.** pgcrypto is a trusted extension: if a role without superuser rights made it, its functions belong to the bootstrap superuser, and a REVOKE by that role prints a warning and changes nothing. The first version of the file ended without an error in that case and left all 36 open (found by the internal agent review of `e7f6da92`; shown on the replay with a role that is not a superuser). The file now raises an error, and rolls the block back, if a function can still be run by a browser role, and so does the rollback file. **What B takes away.** PUBLIC is every role, so B removes the right from every role that had it only through PUBLIC, not only from the browser roles. Only `service_role` gets it back. A migrator, a reporting role or a platform role that calls `crypt`, `gen_salt`, `digest`, `hmac` or a `pgp_` function in SQL gets "permission denied" afterwards unless it is granted EXECUTE first. Nothing in `supabase/` of this repository calls them in SQL (read), but I do not know the roles of the hosted project: list them before the run (found by the internal agent review of `1ee3361c`; shown on the replay with a role that is not a browser role). **B may not be possible on the hosted project** (not verified): a hosted project does not usually give its customer a superuser, and the platform may own the extension's functions. If so, the file stops at its own check, changes nothing and names the role that owns the functions. That is safe. The choice is then C (accept it: the functions read no customer table) or to ask the platform how to restrict them; I do not know what it allows and have not asked. If pgcrypto is not installed in the database, both files print a notice and change nothing. With A, also ask who owns them: `select distinct p.proowner::regrole from pg_proc p join pg_depend d on d.objid = p.oid and d.deptype = 'e' join pg_extension e on e.oid = d.refobjid where e.extname = 'pgcrypto'`.

**Recommendation: A first**; if pgcrypto is in `public`, B. I applied nothing to any database and will not.

## D-18. Module names that say "Live" or "Real-Time" when no live feed exists (Low, C NEEDS THE OWNER)

Four module names say it. Two say "Live": Live Industrial Digital Twin and Live Reproducible Paper Canvas. Two say "Real-Time": Real-Time Quantum-Classical Hybrid Optimization Router and Real-Time Urban Mobility & Smart Infrastructure Grid. None of them reads a live source. Each screen was read in Streamlit's AppTest (not a browser) by the module scan of 2026-12-30 on the final tree: the twin screen says "No sensor feed is connected" and "No live source is connected" (`tests/test_screen_claims_are_backed.py` for the second sentence, `tests/test_platform_calculations.py` for the first); the Urban Mobility screen says it "is not connected to live traffic signals"; the Quantum router says "No quantum computer or emulator is connected". The Paper Canvas heading says "Live" for recalculation on sample data, and the shared panel under every module says "live graphs" for interactive graphs. I did not rename anything: the names are the keys of the plan table (`shoir_tier_capabilities.py`), of search and of saved workspaces, and a rename could take away a module that a customer already bought.

**Options.** A. Keep the names; the screens already say what is and is not connected (what is in place). B. Change what a customer sees (menu, heading, search result) to names without "Live" or "Real-Time", keep the old names as search words and keep the keys, with a test that every old name still finds its module and opens it at the same plan. C. Rename the keys too (needs a migration of saved workspaces; not recommended).

**Recommendation: A for now; B before a public launch**, because an investor or buyer reads a name before a screen. Nothing changes until you choose.

---

# Facts and documents only you can supply

I invent none of these.

| Needed | For rows |
|---|---|
| Contracting entity, invoicing, termination terms, company registration | V11A-6.4, V11A-12.33, V11A-12.24 |
| Prices and what a plan change does | V11A-10.3, V11A-8.3 |
| Support hours, response targets, ticket severity | V11A-8.8, V7-129 |
| Hosting plan limits and backup schedule, retention, encryption, alerts | V11F-I15, V11A-9.3 |
| The original lifting and Gage R&R data behind the historical figures (the figures stay labelled unverified) | REQ-009, V7-091 |
| The earlier prompts (v6, v2, v4) | V7-005 |
| Approval to contact customers | V11A-7.2, V11A-7.3, V11E-H10 |
| The licence for the project | FU-30 |
| The live app's Python version | D-06 |
| The date the Research Pack rule first reached production | D-03 |

# Outside parties to engage

| Party | For | What I prepare |
|---|---|---|
| An independent penetration tester | V11A-5.1, FU-20 | Scope, data-flow and test-case package |
| Counsel (privacy, contracts, a Saudi lawyer) | V11A-6.1 to 6.3, D-12 | A list of facts and documents they need |
| A licensed engineer | V11A-5.3, FU-5 | Calculation list with benchmark cases |
| A qualified Arabic reviewer | V7-128, V11A-11.4 | Review package |
| Assistive-technology users | V11A-5.7 | Task list and checklist |
| Customers for a pilot | V11A-7.3 to 7.5 | Pilot programme |
| A vendor sandbox and an identity provider | REQ-018, FU-12.A.11, FU-14.B | Access list and test plan |
