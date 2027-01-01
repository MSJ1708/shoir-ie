# API, ERP, MES and industrial interoperability readiness

Updated 2026-12-26 after 0bfcf1d0. No vendor system, vendor sandbox or industrial endpoint was ever contacted. **No connector is above C2, so none may be called connected or ready for production.**

## Levels

C0 named only. C1 written with its safety rules. C2 tested against a stand-in. C3 tested in the provider's own test environment. C4 accepted in a customer's live environment. The app shows the level in the connection wizard (`CONNECTOR_EVIDENCE` in `shoir_enterprise_layer.py`).

| Transport | Level | Evidence | Needed for the next level |
|---|---|---|---|
| REST, HTTPS | C2 | `test_connector_pages.py`: later pages, passing failures, duplicates, stated totals. `test_connector_stand_in_server.py`: a real HTTPS server on this machine with its own certificate, paging header, redirect, failure, wrong name and unknown issuer. `test_shoir_rest_connector.py`, `test_connector_tenant_isolation.py`: replaced network, pinned address, redirects, size and time limits | A sandbox account from the owner |
| SQL (PostgreSQL, read-only) | C2 | `test_sql_connector_postgres.py` on a disposable server: bounded sample, a deleting function is refused, a slow query is stopped | A customer-like test database with TLS |
| OData | C2 | The same server with OData answers, with and without a next page. `$metadata` is not used | A sandbox account from the owner |
| MQTT | C1 | Address rules and refusal are tested; no message was exchanged | A disposable broker |
| OPC UA | C1 | Read-only code; its library is not installed | The library (new dependency, needs approval) and a simulator |
| JDBC | C0 | A name in the list | A decision to build or remove it |

SAP, Oracle, WMS, MES and ERP are names for a profile. There is no vendor-specific contract for any of them.

## Safety rules that hold for all

HTTPS or TLS only; the address that was checked is the one that is used; internal and hosting networks are refused; secrets are released only to named owners and approved hosts; a sample has a row and time limit. Nothing writes to an external system, and write-back is not authorised.

## Missing

- Incremental reads and deletion marks. Two reads in one session are compared record by record; a read of an earlier session is not. Page tokens that are not an address. See [the conformance register](CONNECTOR_CONFORMANCE_REGISTER.md) for each check.
- Scheduled runs test the connection only. They do not read records.
- A public API, API keys, rate limits, versioned contracts and webhooks.

## Rules for changing an interface (Annex I8 and I18)

There are two interfaces today. Neither is public.

| Interface | Who uses it | Contract | What protects it |
|---|---|---|---|
| Account service (edge function) | This app only | Actions and fields in `supabase/functions/shoir-persistence/index.ts` | `test_account_service_contract.py`: for each action the app sends the fields that the service reads, and both sides have the same policy versions. The answers of the service and its own database are not compared |
| Files that a customer takes away and brings back | The customer | Version in the data file and the snapshot; data dictionary 1.2.0 | Older snapshots are read in tests. A data file that was edited, or has another version, is refused. Only one snapshot version is in use; a later one needs a check that older apps refuse it |

The app and the service are deployed apart, so one is always older for a time. The rules:

1. Add first: a new field is optional, and the service reads requests of the older app. Deploy the service before the app.
2. Remove last: a field or action goes only after no deployed app uses it. A changed meaning gets a new name.
3. A change of stored data goes in three steps: add, move, remove. After the second step the way back is a new fix, not the old version.
4. Every change comes with a test that reads the older form.
5. The policy versions are the exception: they must change on both sides in one release. Between the two deployments registration is refused.

**Not built:** a public API, keys for it, rate limits per key, webhooks, events between systems, extensions of third parties. Before any of them is offered it needs: a written schema with a version, a stated time for old versions, a key per account that is stored as a hash and can be withdrawn, limits for rate, size and pages, a key against repeated writes, and a record of each call. A webhook also needs a signature with a time, a delivery number and a limit on tries. Delivery is then at least once; "exactly once" is not claimed. Extensions would need a review and an allowlist. Code of others does not run in this process, because it could read the data of all customers.

## Next, if the owner wants it

(1) A sandbox for one ERP or MES that a real customer uses, to reach C3 read-only. (2) A read-only export API with hashed keys per account. (3) Write-back only after a separate risk review and approval.
