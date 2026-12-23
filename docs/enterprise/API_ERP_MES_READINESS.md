# API, ERP, MES and industrial interoperability readiness

Dated 2026-12-23. **Assessment only.** No connector, API or write-back was built, and no vendor system, sandbox or industrial endpoint was contacted. Nothing here is a claim that an integration works.

## What exists

- A connector profile screen and `test_connector_profile` that checks an endpoint address, with the safety rules in `shoir_connector_guard.py`: HTTPS only, address pinned to the one that was checked, internal and hosting-network ranges refused, secrets released only to named owners and approved hosts. MQTT connection tests use the checked address; OPC UA is read only and its library is not installed.
- An API page that shows command examples. It sends no request and says so on screen.
- File import and export (Excel, CSV). Exports neutralise spreadsheet formulas.

## What does not exist

- A public or customer API, API keys, rate limits, versioned contracts or webhooks.
- ERP or MES read or write connectors; vendor sandboxes were not available.
- Write-back to any external system (not attempted and not authorised).
- Idempotency, retry or reconciliation for external calls.

## If the owner wants this next

Order: (1) a read-only export API with per-account keys stored hashed, using the edge function pattern; (2) one ERP or MES read connector against a vendor sandbox the owner supplies; (3) only then, write-back with approval and an audit entry. Each step needs approval for any paid service.
