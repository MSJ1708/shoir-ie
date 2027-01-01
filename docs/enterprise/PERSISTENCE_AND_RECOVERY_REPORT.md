# Persistence and recovery report

Dated 2026-12-23. Basis: code and tests at commit cc31fa6, using an in-memory stand-in for the storage service (`tests/fake_edge.py`) and a disposable local PostgreSQL for the migration tests. **Nothing was tested against the live Supabase project**, and the edge function changes described here are **not deployed**. Until they are, the live service keeps one version only and the last save wins.

## What is saved, and where

- **Durable:** the workspace snapshot (session values and the customer's record tables) stored through the edge function in `shoir_workspace_states`, and accounts in `shoir_accounts`.
- **Temporary:** every local file. Each customer's records live in `customer_records/<account>.db` and are lost on redeploy. They are rebuilt from the snapshot at the next sign-in (`records:<table>` entries).
- **Not saved:** sign-in values, secrets (names that suggest a password or key), pressed buttons, pending table edits, and values the app cannot store. The save status line names what was left out.
- Payment proofs are also written to local `payment_proofs/`, which is never deleted and has no reader (open).

## Defects found and what changed

| Defect (register ID) | Effect | Fix | Test |
|---|---|---|---|
| Restored snapshot overwrote the new session token and expiry (SEC-01, 02) | All work after the first sign-out lost; renewed customers locked out | Sign-in keys left out on save and load | `test_work_is_kept_across_repeated_sign_outs` |
| Failed load followed by autosave of defaults (SEC-03) | One network error replaced a good workspace | Load reports loaded, empty or failed; saving stops after a failure; the screen offers retry | `test_a_failed_load_never_replaces_the_stored_workspace` |
| Failed saves shown as saved (SEC-11, 12) | Customer unaware | Status line shows saved or failed with the reason; sign-out is blocked after a failed save | `test_a_failed_save_is_shown_and_blocks_a_silent_sign_out` |
| Two devices overwrote each other (SEC-20) | Silent loss | Revision check; conflict shown | `test_two_devices_do_not_overwrite_each_other_silently` |
| Records existed only in a local file (SEC-10) | Lost on restart | Record tables travel in the snapshot | `test_records_survive_a_wiped_disk` |
| Records changed in two places (QA-N1, N2, N5, N6) | Rows lost or deleted rows back | Merge rules below | `tests/test_customer_records.py`, `test_workspace_durability.py` |

## Merge rules for record tables

1. If the stored version is one this server sent, the local file is as new or newer and stays as it is.
2. A local table is replaced only when the storage service confirmed exactly those rows.
3. Otherwise rows of both sets are combined. If the same record has two versions, the stored one is used and the local one is kept as an **earlier version** that the customer can download or remove on the account page. Rows with the same automatic number but a different creation time are both kept.
4. A stored table that cannot be read, or that this release has no table for, changes nothing and is kept aside.
5. Sent versions are remembered for an hour, so a save that arrives late or whose answer was lost is recognised.

Results of the merge are reported to the customer (the warning names the tables). A customer can see rows they had deleted come back; that is intended and said in the message.

## Limits

- The snapshot is limited to 7,900,000 bytes; the unpacked records to 64 MB; at most 20,000 columns per workspace. When over the limit the largest items are left out, earlier versions first, and named on screen.
- Known limit (QA-N9, deferred): rows entered while an older release runs against the same disk stay in the shared file. After a rollback, use a fresh deployment.
- Four tables with an automatic key have no creation time; there, two different rows with one number cannot be told apart by time and one is kept aside.

## Recovery and backup: what exists and what does not

- A customer's records can be rebuilt from their workspace snapshot on a new disk (tested with a wiped disk).
- **Not done:** there is no backup or restore of the server store, no restore drill, and no measured recovery point or time. Any RPO or RTO figure would be invented; none is given. See `OPERATIONS_INCIDENT_AND_RECOVERY_RUNBOOK.md` for what the owner needs to arrange.
- The storage service keeps only the latest version of a workspace. Earlier versions are not available to restore.

## Test evidence

Full suite on a clean copy of cc31fa6: 2,248 passed, 0 failed. The three PostgreSQL test files pass on freshly created disposable databases (`test_atomic_subscription_migration_postgres` needs a fresh database each run). An independent reviewer found nine problems in the follow-up work (N1 to N9); these are fixed and a second review of the fixes was requested (result recorded in `SESSION_HANDOFF.md`). A random-sequence run by the reviewer (180 sequences) lost no rows before the follow-up fixes.
