# Tenant security and access report

Dated 2026-12-23. Basis: code read and tests run in this repository at commit cc31fa6. Nothing was run against the live service, so the deployed edge function and production grants are unverified. This is not a penetration test and not a certification. The existing threat model is `docs/SHOIR_SECURITY_THREAT_MODEL.md` (dated 2026-10-25, decision NO-GO); this report does not replace it.

## How tenants are separated now

One Streamlit process serves every customer. Before this work, most customer tables lived in one shared SQLite file and many queries had no owner filter.

- Every account has its own SQLite file in `customer_records/`, opened only with `shoir_records.connect_records()`. A query that forgets an owner filter reaches only the signed-in customer's rows.
- The shared file `enterprise_full_workspace.db` holds only accounts, payments, membership, licence codes, audit and security logs (`SHARED_TABLES` in `shoir_records.py`).
- Customer SQL (the Read-Only SQL tool) runs on in-memory copies of the customer's own tables, with no attached databases, a 5-second limit, a 1 MB cell limit and bounded text functions (`shoir_connector_guard.py`).
- Connector secrets are released only to their named owners and approved hosts; outbound requests are pinned to the address that was checked and refuse internal and hosting-network addresses.
- Each file in `pages/` starts with `shoir_page_access.require_sign_in()`; all three pages do, and `test_a_page_shows_nothing_without_sign_in` in `tests/test_customer_records.py` checks it.
- Sign-in values (token, expiry, role, plan, approvals) are never stored in or restored from a saved workspace.

## Table and route coverage

At the start (commit e253c67) the audit listed about 45 groups of tables. Of those, 14 groups had no owner column or no owner filter on reads or writes: platform scenarios, datasets, models; industrial entities and relationships; MES work orders, events, genealogy; telemetry; experience memory and jobs; the OS 160 tables; Control Tower actions; `os_scenarios`. After commit 4b9f35b all of these sit in the customer's own file, so a missing filter no longer crosses customers. The per-customer file also carries the owner column that already existed. The remaining shared tables (`SHARED_TABLES`) are administered by the app itself.

Not changed: 131 record tables have no foreign keys, and about 30 have a single automatic integer key. See QA-N6 for what that means for merging.

Server side (Supabase): 18 migration files; RLS is on for every public table with deny policies or revoked grants; the one SECURITY DEFINER function sets its search path and has execute revoked (read in the earlier audit; not re-run against a live project). Edge actions checked for token, username, scope, active flag and expiry: login, workspace_load and workspace_save, change_password, renew_request, the admin actions. Changes in `supabase/functions/shoir-persistence/` (sign-in limit per account and address, password change, workspace revision check, registration and renewal) are **committed but not deployed**; deploying needs the owner.

## Negative tests (all pass at cc31fa6)

- `tests/test_connector_tenant_isolation.py`: a customer query cannot read the shared file, other tenants, environment secrets or attached files; DSN, URL and DNS-rebinding cases; MQTT and OPC UA address checks; one cell cannot keep the server busy (instr, replace, trim, like, glob compared with SQLite on generated cases).
- `tests/test_customer_records.py`: two customers with the same names keep separate rows; records survive a wiped disk; a deleted record stays deleted; a record from a release this one cannot read is kept.
- `tests/test_workspace_durability.py` and `tests/test_workspace_snapshot.py`: a snapshot never carries sign-in state; the next account in the same browser sees nothing of the last; a failed load never replaces the stored workspace; limits on memory.
- `tests/test_plan_rules.py`, `tests/test_tier_capabilities.py`, `tests/test_complete_module_entitlement_matrix.py`: cumulative tiers, the Research Pack stays scoped.
- `tests/test_safe_exports.py`: spreadsheet formulas are neutralised in exports.

## Threat model summary

| Threat | Control | Evidence | Gap |
|---|---|---|---|
| One customer reads or changes another's records | Per-customer files; owner checks; page gate | tests above | Not tested against many simultaneous sessions |
| Customer SQL reaches platform data or secrets | Copies of own tables; no attach; authorizer; bounded functions | connector tests | Authorizer allow-list not independently pen-tested |
| Server-side request forgery through connectors | Address pinning, internal and metadata ranges refused | connector tests | Independent security review under way |
| Lost work or stale overwrite | Revision check; merge rules; earlier versions kept | persistence tests | Live edge function not deployed |
| Plan or price tampering | Plan comes from the server at sign-in; browser values ignored | plan tests | Owner decisions open (MOD entries) |
| Formula injection in exports | `shoir_safe_export` | export tests | Streamlit's own table download does not neutralise formulas |
| Credential stuffing | Per-account and per-address limit in edge function | Deno tests | Not deployed |
| Set-up data in the source | Removed from the code (b3259393) | SEC-33 | One step with the owner |
| Uploaded payment proof image | none yet | DEP-01 | Pillow advisory has no fixed release |

## Industrial networks: threat model (Annex 12.18)

Written from the code by the engineering agent; no industrial network and no specialist was involved. A specialist and the customer's own network team must check it before any connection to a plant.

```
Plant: machines, PLC, SCADA -> historian or broker -> industrial DMZ (run by the customer) -> firewall -> internet
                                                                                                          |
SHOIR-IE server (hosted): shoir_connector_guard -> HTTPS, TLS PostgreSQL: outbound, reading only; MQTT, OPC UA: outbound, connection test only
```

- **There is no edge gateway, agent or device of ours in a plant.** Nothing is installed there, so updates, rollback and buffering of an edge part do not exist either. A lost connection means that no new data is read.
- **The way in.** SHOIR-IE asks; it opens no port for plants. The customer should publish a read-only copy (historian, broker or report server) in the DMZ, never a controller. Internal addresses are refused, so a controller on a plant network cannot be reached from the hosted app.
- **Reading only.** The code has no call that publishes, writes a value, calls a method or changes a setting on another system. `test_reading_only.py` looks through all files for the usual calls of this kind and fails when one is added. A call under another name can escape it, so new connectors are also read by a reviewer.

| Threat | What limits it now | What is open |
|---|---|---|
| Stolen connector password or key | Kept in the settings of the server, given out only to a named owner and an approved host, never stored with the connection | Rotation has no schedule; the customer should use a user who may only read |
| Compromised gateway or broker | Its answers are data: never run, bounded in size, time and number of values | False values look like true ones |
| Replayed or forged readings | None. The time stamp of the source is believed | Signed messages or a check in the DMZ, by the customer |
| Malformed messages | Size and value limits; no search pattern slows down with long texts (V11-71) | The MQTT and OPC UA libraries read their own messages; not tested with broken ones |
| Moving on from the app into the plant | Internal, link-local and hosting addresses are refused; the checked address is the one used | An address that the customer opens to the internet can be reached by everyone, not only by us |
| Misuse of remote access | None is offered | - |
| Expired or wrong certificate | HTTPS refuses it, and so does PostgreSQL unless the customer writes `sslmode=require` in the address | No warning before the date |
| Wrong clock at the source | Times that cannot be read are refused or reported | A clock that is wrong but readable is not noticed; the user names the time zone, and a wrong choice is not noticed |
| Too many messages or answers | One read at a time with a time limit; planned checks slow down for a source that keeps failing | No queue exists |
| Poisoned data | Outliers are shown per machine, and a customer sees only their own data | A slow, plausible change is not detected |
| Loss of the network | The error is shown. Nothing is filled in | No buffering |
| Failed update of an edge part | Not applicable: there is none | - |

**Who does what:** the customer owns the plant network, the DMZ, the accounts at the source and every action on a machine. SHOIR-IE owns the app, the stored secrets and the error messages. After a suspected incident the customer blocks the account at the source first; that works without us. Then the secret is removed here (runbook, incident process).

**Never part of this programme:** writing to a controller, set points, commands, interlocks. That would be a product of its own with a hazard analysis and the owner's and customer's written approval.

## Entries from the gap register

| ID | Severity | Status | Component | Evidence |
|---|---|---|---|---|
| SEC-01 | Critical | TEST_PASSED | workspace_persistence.py; app.py sign-in | The restored snapshot wrote the revoked session token over the new one (`_EXACT_EXCLUDE` did not list the sign-in keys). |
| SEC-02 | Critical | TEST_PASSED | app.py subscription countdown | A snapshot restored the old expiry date, so a renewed customer was signed out at every sign-in. |
| SEC-03 | Critical | TEST_PASSED | workspace_persistence.py load and autosave | A failed load was followed by an autosave of default values. |
| SEC-04 | Critical | TEST_PASSED | pages/Industrial_Platform_Command_Center.py | The page had no sign-in check and ran `SELECT * FROM platform_scenarios`. |
| SEC-05 | Critical | TEST_PASSED | platform_scenarios | `INSERT OR REPLACE` with a unique name deleted another customer's scenario of the same name. |
| SEC-06 | Critical | TEST_PASSED | MES, entity, dataset, telemetry tables | Core tables had no owner column; `UPDATE mes_work_orders ... WHERE work_order=?` changed another customer's order. |
| SEC-07 | Critical | TEST_PASSED | shoir_160.py; shoir_application_shell.py | Operating System and shell screens listed and controlled every customer's runs, decisions and connectors, on every plan. |
| SEC-08 | Critical | TEST_PASSED | experience_memory; experience_jobs | Lessons and job history were read without an owner filter. |
| SEC-09 | Critical | TEST_PASSED | control_tower_actions | Actions were keyed by a workspace name that is "default" for most customers. |
| SEC-10 | Critical | TEST_PASSED | All record tables | Records existed only in a local file that is lost on redeploy, while the screen said "saved". |
| SEC-11 | High | TEST_PASSED | Save status in the header | The return value of a save was ignored; the header showed "Autosave active". |
| SEC-12 | High | TEST_PASSED | durable_account_store.save_remote_workspace | A save refused for an expired subscription returned True. |
| SEC-13 | High | TEST_PASSED | workspace_persistence._pack | One infinite number or one bad table cancelled the whole save. |
| SEC-14 | High | TEST_PASSED | Snapshot contents | Connector tokens and session tokens were stored as plain text in the snapshot. |
| SEC-15 | High | IMPLEMENTED | Edge function sign-in limit | The limit counted the app server's own address, so about 30 sign-ins in 10 minutes could lock out everyone. |
| SEC-16 | High | TEST_PASSED | Restored widget values | Button, upload and editor values were restored and Streamlit refused them. |
| SEC-17 | High | TEST_PASSED | app.py plan lists | The $30 Research Pack opened the $199 Enterprise modules. |
| SEC-18 | High | TEST_PASSED | durable_account_store direct PostgreSQL tables | Tables that the app creates in PostgreSQL had no row level security. |
| SEC-19 | Medium | TEST_PASSED | app.py account change | A second user on the same tab inherited the first user's tables. |
| SEC-20 | Medium | IMPLEMENTED | Workspace save | Two devices overwrote each other's workspace. |
| SEC-21 | Medium | TEST_PASSED | Change detection | Edits after character 1,000 were not saved. |
| SEC-22 | Medium | TEST_PASSED | Value types in the snapshot | Arrays, dates and some keys changed type or became None. |
| SEC-23 | Medium | IMPLEMENTED | Edge function registration and renewal | No limit on registrations, and any plan text was accepted for a renewal. |
| SEC-24 | Medium | TEST_PASSED | os_scenarios; improvement projects; approvals | More reads and updates without an owner. |
| SEC-25 | Medium | TEST_PASSED | industrial_relationships | Two modules created the table with different columns. |
| SEC-26 | Medium | TEST_PASSED | Workbench approvals | Approve, Needs Revision and Reject did nothing and showed no message. |
| SEC-27 | Medium | TEST_PASSED | Research Quality Center; Workbench page | Both pages opened without sign-in. |
| SEC-28 | Medium | TEST_PASSED | Excel and CSV exports | An imported cell that starts with = became a live formula in the export. |
| SEC-29 | Medium | TEST_PASSED | Commercial study autosave | "Autosave snapshot" always failed. |
| SEC-30 | Medium | TEST_PASSED | Sign-in limit per account | Anyone could lock a named account by entering wrong passwords. |
| SEC-31 | Medium | TEST_PASSED | Mapping and engine save messages | "Mappings saved" ignored the save result. |
| SEC-32 | Low | TEST_PASSED | app.py admin approval | The expiry date was written into the e-mail column. |
| SEC-33 | High | BLOCKED | app.py start-up rows | See ENTERPRISE_GAP_REGISTER.csv |
| SEC-34 | Low | TEST_PASSED | payment_proofs/ | Receipts stayed on disk and the folder was not ignored by git. |
| SEC-35 | Low | IMPLEMENTED | Edge function sign-in timing | The time taken showed whether a user name exists. |
| SEC-36 | Low | IMPLEMENTED | Edge function CORS | Any website could call the service from a browser. |
| SEC-37 | Low | IMPLEMENTED | Expired sessions | The clean-up function was never called. |
| SEC-38 | Low | TEST_PASSED | Referral and licence codes | Codes were made with a predictable generator. |
| SEC-39 | Low | TEST_PASSED | Free mode | A dormant switch gave every visitor a shared Enterprise account. |
| SEC-40 | Low | TEST_PASSED | MQTT and OPC UA tests | The address was checked and then resolved again when connecting. |
| SEC-41 | Medium | IMPLEMENTED | Password change | There was no way to change or reset a password. |
| SEC-42 | Critical | TEST_PASSED | SQL workspace (d6837cc) | The read-only SQL tool ran against the shared database, and `sqlite:///` connector addresses opened local files. |
| SEC-43 | Critical | TEST_PASSED | Connector addresses and secrets (d6837cc) | Connector tests could reach internal addresses and could name any environment variable as a secret. |
| QA-N1 | High | TEST_PASSED | shoir_records.py merge of changed tables | Independent review: an older kept copy of a table could replace local rows at the next sign-in; tables over the limit were ignored by the 'c |
| QA-N2 | High | TEST_PASSED | durable_account_store.py; shoir_records.py sent versions | After 21 failed saves the version that actually arrived was forgotten, so newer edits were reverted. |
| QA-N3 | High | TEST_PASSED | workspace_snapshot.py reading | A text array with one 1,000-character text and 300,000 empty used 1,252 MB; 300,000 empty columns used 964 MB. |
| QA-N4 | Low | TEST_PASSED | tests/test_customer_records.py | One older test failed after commit 1f4a044. |
| QA-N5 | Medium | TEST_PASSED | shoir_records.py late saves | With an edge function without revisions, a timed-out save processed after a newer confirmed one replaced newer rows. |
| QA-N6 | Medium | TEST_PASSED | shoir_records.py automatic keys | Rows with the same automatic number but different content replaced each other; kept copies could not be opened. |
| QA-N7 | Medium | BLOCKED | shoir_page_access.py | An account with an empty end date signs in but the pages stay closed. |
| QA-N8 | Low | TEST_PASSED | shoir_connector_guard.py | Three instr() calls on 1 MB values ran 17 s against a 5 s limit. |
| QA-N9 | Low | DEFERRED | shoir_records.py rollback | Rows entered while an older release runs on the same disk stay in the shared file and are not copied later. |
| DEP-01 | Medium | ISSUE_IDENTIFIED | requirements.txt (pillow 13.0.0) | pip-audit reported CVE-2026-137940 for pillow 13.0.0 and lists no fixed version; 13.0.0 is the newest release on the package index. app.py s |

Open items needing the owner: deploy the edge function and migrations (not done); SEC-33; QA-N7; ARC-07 (the default backend is the live project). Full detail is in `ENTERPRISE_GAP_REGISTER.csv`.
