# Connector conformance register

Updated 2026-12-26 after 0bfcf1d0. Contract version 1. This is the list that V11.4 Annex I7 asks for. The proof level of each transport is in [API_ERP_MES_READINESS.md](API_ERP_MES_READINESS.md). **No connector is SUPPORTED: none was tested with a real vendor system.**

## Connectors

| ID | Product and version | State | Direction | Sign-in | Not supported |
|---|---|---|---|---|---|
| REST | Any HTTPS service that answers with JSON | CONFORMANCE_TESTED (stand-in) | Read only | Bearer key from a named server variable | Writing, page tokens, XML, OAuth sign-in |
| ODATA | JSON answers of version 2 and 4 | CONFORMANCE_TESTED (stand-in) | Read only | As REST | `$metadata`, `$batch`, delta links |
| SQL | PostgreSQL | CONFORMANCE_TESTED (disposable server) | Read only | User and password in the address, never stored | Other databases |
| MQTT | - | IMPLEMENTED | Connection test only | User name and key over TLS | Reading messages |
| OPC-UA | - | IMPLEMENTED | Connection test only | None | Everything else; the library is not installed |
| JDBC | - | PROPOSED | Read only | As SQL | A name in the list. A `postgresql://` address under it is read by the SQL connector; no JDBC driver is used |

SAP, Oracle, WMS, MES and ERP are names of a profile, not connectors.

## Checks

| Check | REST and OData | SQL | Test |
|---|---|---|---|
| Key goes only to its own server, also on later pages | Yes | Yes | `test_connector_pages.py`, `test_connector_tenant_isolation.py` |
| Internal addresses, redirects, wrong certificates refused | Yes | Address and TLS mode | `test_connector_stand_in_server.py`, `test_connector_tenant_isolation.py` |
| One customer cannot use or see another's connection | Yes | Yes | `test_connector_tenant_isolation.py` |
| Mapping to the shared data dictionary | Suggested, nothing renamed | Same | `test_data_dictionary.py` |
| Paging | Next addresses in the Link header, OData and common JSON fields. At most 50 pages, 25 MB (looked at after each page) and 60 seconds. At most 1.5 million values, and 5 million cells in the table. A stated last page, page number or offset that does not fit makes the result incomplete | Not needed; one bounded query | `test_connector_pages.py`, `test_sql_connector_postgres.py` |
| Passing failures (429, 502, 503, 504, lost connection) | Two more tries with a growing random pause; `Retry-After` up to 10 seconds | No second try | `test_connector_pages.py` |
| Planned checks of a source that keeps failing | The wait grows with the time of failure, at most a day; one good answer brings the interval back. Checks do not run by themselves: a due check runs when the user presses the button. A refused password is not tried again at once | Same | `test_connector_schedule.py` |
| Failure on a later page | Earlier pages stay, marked as incomplete | - | `test_connector_pages.py` |
| Comparison with the total of the source | Yes, if the source states one | One row more than the limit is asked for | `test_connector_pages.py`, `test_connector_sample_completeness.py` |
| Comparison with the read before, record by record | New, missing and changed records by a column that names each row; an incomplete read is said | Same | `test_changes_between_reads.py` |
| Same record on two pages | Counted and told, not removed | - | `test_connector_pages.py` |
| Reading twice | The same content is stored once | Same code, tested with REST only | `test_connector_pages.py` |
| Error texts without the address or password | Yes | Yes | `test_sql_connector_postgres.py`, `test_connector_tenant_isolation.py` |

## Not done

- Time zones and units of source fields are kept as text; nothing is converted.
- Incremental reads, deletion marks, ordering, replay and version checks of a source.
- Rotation of keys and a named owner for each connector.
- Any vendor sandbox (C3) or customer system (C4). Both need the owner.
