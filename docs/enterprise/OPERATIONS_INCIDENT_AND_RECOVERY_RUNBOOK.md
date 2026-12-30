# Operations, incident and recovery runbook (proposal)

Dated 2026-12-23. This is a proposal for the owner. **It describes no measured service level.** No alerting exists and nothing outside the server watches it. The app counts failures and service calls itself (see "Finding a failure"). A restore drill exists for a disposable server (below). No recovery point or time was measured for the live project, so none is stated.

## Service level objectives

None are set and none may be promised. Four things are kept apart: what was measured, what is proposed, what is in a contract, and what is only a wish. Today the first three are empty for the live service. The timings in [the performance report](FINOPS_AND_PERFORMANCE_REPORT.md) come from a test machine and are not a baseline.

| What to measure | Where the number is today | Missing |
|---|---|---|
| Sign-ins that work | Admin Panel: calls to `login` that were answered, refused or failed, since the last restart | A store that outlives a restart |
| Saves and loads that work | Admin Panel: `workspace_save` and `workspace_load`, counts, median and 95% time | The same; also a check that a saved workspace can be read |
| Failures on screens | Admin Panel and server log, with a reference | A count per day |
| Is the app up | `/_stcore/health` answers | Someone outside who asks |
| Time to the first screen | Test machine only | A measurement at the live address |
| Failed connection checks | Per customer in the Connectivity Hub, with the time of each run | None for the operator; the age of the data itself is not measured |
| Support: time to the first answer and to the solution | Nowhere | A list of requests with times |
| Time and age of data after a restore | Drill on a disposable server | A drill with the live plan, by the owner |

**How a target gets set:** 28 days of measurement at the live address; then the owner sets a target that the worst week met; the target gets a window, a source, planned maintenance that does not count, an owner and a review each quarter. The part that may fail (1 minus the target) is the budget: when it is used up, only fixes are released until the next window. An outside promise comes after two quarters in which the target was met, and after a lawyer read the text.

OpenTelemetry fits the counters in `shoir_operations.py`, but it needs a place that stores the numbers. That is a new service and a decision of the owner.

## Who owns the service (Annex 12.28)

One person, the owner, has all roles today. That is a risk (no deputy, no hours outside theirs) and must be said to a pilot customer.

| Task | How it works today | Needed before a paid contract |
|---|---|---|
| Requests and incidents | E-mail to the owner; the customer names the reference on the screen | A list with date, customer, severity, answer and end |
| Severity | 1: data of another customer visible, data lost, or a safety tool gives a wrong number. 2: nobody can sign in or save. 3: a tool fails. 4: a question or a wish. For 1 the app is taken down first | Hours in which someone answers |
| Known errors and ways around them | [Gap register](ENTERPRISE_GAP_REGISTER.md) and [open risks](REMAINING_BLOCKERS_AND_RISKS.md) | A short version for customers |
| Changes and releases | Branch, tests, independent review, [release log](RELEASE_AND_CHANGE_LOG.md); the owner merges and deploys | A second person who can deploy and go back |
| After an incident | A test that fails without the fix, and an entry in the gap register | A written answer to the customer |
| Capacity | [Performance report](FINOPS_AND_PERFORMANCE_REPORT.md): slow with more than about five clicks at once | A limit for the number of customers until ARC-08 is solved |

## Incident process

1. **Detect:** a customer report, a failed health check, or a spike of "failed" save statuses. Nothing detects these automatically today.
2. **Contain:** if tenant isolation is in doubt, take the app down first; do not edit customer data. Rotate the admin credential and any session tokens (edge function sessions can be ended by the owner in Supabase).
3. **Assess:** which accounts, which tables, what time. The security log (`security_events`) and audit table hold sign-in and admin actions.
4. **Recover:** see below.
5. **Tell:** the privacy policy and local law decide who must be told and when. Counsel decides; this document does not.
6. **Review:** add a test that fails without the fix, record it in the gap register.

## Finding a failure

- A customer who sees an error on a screen that failed also sees "Reference for support". Search the server log for that reference. The line
  (`shoir.operations`) names the release, the place, the kind of error and the lines of code. It never holds the error text, a user name or a value.
  The same failure is logged once a minute at most. Everyone who sees it in that minute gets the same reference.
- Admin Panel, "Server health since the last restart": calls to the account service (answered, refused, failed, median and 95% time) and failures.
  Many refused `login` calls can be password guessing; failed calls mean that the service is down or slow.
- Not covered: time when the app is down, the database behind the account service, backups, memory, and errors that a screen handles with its own
  message. There is no alarm. An outside check of the address `/_stcore/health` needs a place to run, which the owner chooses.

## Backup and restore

- **Drill:** `tests/test_restore_drill_postgres.py` backs up the account database with `pg_dump`, loses it, restores it and compares every row, access rule and restored workspace. On 2026-12-25 it passed on PostgreSQL 16 with 60 synthetic accounts (backup 0.17 s, restore and check 0.25 s). Work saved after the backup is lost: the time between backups is the recovery point. These times say nothing about the live project.

- **Supabase:** the owner should confirm whether point-in-time recovery is on for the project and test a restore into a disposable project. Not done here (no access, and no change to settings without approval).
- **Customer records:** rebuilt from each customer's last saved workspace at their next sign-in. If the workspace itself is lost, the records are lost.
- **Local files:** temporary. Never restore from them.

## Deploying and rolling back

- Deploy only with the owner's approval. The edge function and the new migration files are not deployed; apply migrations to a disposable project first.
- After a rollback to an older app release use a fresh deployment, not the old disk (QA-N9).
- Check the stored plan labels before deploying: unknown labels become Starter.

## Routine checks the owner can run

```bash
PYTHONPATH=. python -m pytest -q -p no:cacheprovider -n 4 --dist worksteal
pip-audit -r requirements.txt
```

## Criticality and safe failure (Annex I2)

The class of each module is in the column `criticality` of `MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv`.

| Part | Class | If it fails | May it lag? | Can it act on a plant? |
|---|---|---|---|---|
| Modules marked "Safety-relevant advice" (18) | A person could be hurt if a wrong result is followed | They give a message and no number when input is missing | No: check the time of the reading before use | No |
| Other modules | Advice for planning, quality or cost | The user keeps the source file | Yes | No |
| Sign-in and saved workspaces | Business-critical | No sign-in, no saving; the app says so | No | No |
| Connectors | Workflow | Read-only. The last imported table stays, with its time | Yes, shown as imported data | No |
| AI replies | Advice, optional | Built-in replies | Yes | No |

A plant must keep its own alarms, interlocks and safety systems. They must never depend on this app. How long an outage or a data loss is tolerable is a business decision that the owner has not made.

## Backup reader account on staging (read on 2026-12-30; nothing was changed)

`shoir_staging_backup_reader` is a sign-in role with no expiry date and at most two connections. It owns nothing, is in
no other role and cannot change a row. It can read every one of the 29 application tables in `public` and
`shoir_internal`, so anyone with its password reads all accounts, password hashes, session token hashes, pending
registrations and saved workspaces. It has a table grant on `storage.objects` and `storage.buckets` but no storage rule
names it, so it sees no stored file and no file listing.

Proposal, for the owner. None of it is applied, and whether a backup job uses the role today is not known.

1. Ask whether a backup job still signs in with it. If none does, remove its sign-in (`ALTER ROLE ... NOLOGIN`).
2. If one does, give the password an end date (`VALID UNTIL`) and change it on a schedule. Record who holds it.
3. Take away reading of `shoir_sessions` and `shoir_login_throttle`. A restore must not bring sign-ins back. A full
   `pg_dump` then needs `--exclude-table-data` for both, or it stops with "permission denied".
4. Keep the dump encrypted, and write down where it is kept and when it is deleted.
5. A table dump does not hold stored files. Payment proofs and datasets need their own copy through the storage service.

Check after any change: sign in as the role, run the backup, and restore it into an empty database (see "Backup and
restore" above).

