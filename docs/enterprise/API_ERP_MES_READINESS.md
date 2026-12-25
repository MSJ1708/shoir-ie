# API, ERP, MES and industrial interoperability readiness

Updated 2026-12-25 at e244fdc9. No vendor system, vendor sandbox or industrial endpoint was ever contacted. **No connector is above C2, so none may be called connected or ready for production.**

## Levels

C0 named only. C1 written with its safety rules. C2 tested against a stand-in. C3 tested in the provider's own test environment. C4 accepted in a customer's live environment. The app shows the level in the connection wizard (`CONNECTOR_EVIDENCE` in `shoir_enterprise_layer.py`).

| Transport | Level | Evidence | Needed for the next level |
|---|---|---|---|
| REST, HTTPS | C2 | `test_connector_stand_in_server.py`: a real HTTPS server on this machine with its own certificate, paging header, redirect, failure, wrong name and unknown issuer. `test_shoir_rest_connector.py`, `test_connector_tenant_isolation.py`: replaced network, pinned address, redirects, size and time limits | A sandbox account from the owner |
| SQL (PostgreSQL, read-only) | C2 | `test_sql_connector_postgres.py` on a disposable server: bounded sample, a deleting function is refused, a slow query is stopped | A customer-like test database with TLS |
| OData | C2 | The same server with OData answers, with and without a next page. Later pages are not read and `$metadata` is not used | A sandbox account from the owner |
| MQTT | C1 | Address rules and refusal are tested; no message was exchanged | A disposable broker |
| OPC UA | C1 | Read-only code; its library is not installed | The library (new dependency, needs approval) and a simulator |
| JDBC | C0 | A name in the list | A decision to build or remove it |

SAP, Oracle, WMS, MES and ERP are names for a profile. There is no vendor-specific contract for any of them.

## Safety rules that hold for all

HTTPS or TLS only; the address that was checked is the one that is used; internal and hosting networks are refused; secrets are released only to named owners and approved hosts; a sample has a row and time limit. Nothing writes to an external system, and write-back is not authorised.

## Missing

- Idempotency keys, reconciliation and a common conformance suite for all connectors. Scheduled reads retry, with a limit.
- A public API, API keys, rate limits, versioned contracts and webhooks.

## Next, if the owner wants it

(1) A sandbox for one ERP or MES that a real customer uses, to reach C3 read-only. (2) A read-only export API with hashed keys per account. (3) Write-back only after a separate risk review and approval.
