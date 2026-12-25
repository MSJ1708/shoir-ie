# Operations, incident and recovery runbook (proposal)

Dated 2026-12-23. This is a proposal for the owner. **It describes no measured service level.** No alerting exists and nothing outside the server watches it. The app counts failures and service calls itself (see "Finding a failure"). A restore drill exists for a disposable server (below). No recovery point or time was measured for the live project, so none is stated.

## Service level objectives

None are set. Before promising any to customers (which needs the owner's approval), measure: sign-in success rate, workspace save success rate, and time to first screen. The save status line already records saved or failed per session; it is not collected centrally.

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
  The same failure is logged once a minute at most; "(repeated)" after a reference means that its line is an earlier one with the same place.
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
