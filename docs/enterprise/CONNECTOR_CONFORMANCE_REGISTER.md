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

| FILE | CSV and Excel through the active dataset, then a record contract | INTERNAL TESTED | Read only | Not needed | SFTP, EDI, XML; schedules |

SAP, Oracle, WMS, MES and ERP are names of a profile, not connectors.

## Compatibility with named products

| Product | Editions tested | Way in today | State |
|---|---|---|---|
| SAP S/4HANA (cloud, private), SAP ECC | None | Extract as a file; an OData address of a released service through the ODATA reader, untested | NOT YET VERIFIED |
| Oracle Fusion, E-Business Suite, NetSuite | None | Extract as a file; REST reader, untested | NOT YET VERIFIED |
| Microsoft Dynamics 365 Finance and Supply Chain, Business Central, Dataverse | None | Extract as a file; ODATA reader without OAuth sign-in, untested | NOT YET VERIFIED |
| Infor, Odoo, ERPNext | None | Extract as a file | NOT YET VERIFIED |

A vendor name moves out of this state only after a run in a sandbox of that exact edition. The first one should be the system of the first pilot customer.

## Record contracts and runs (`shoir_record_exchange.py`, contracts 1.0)

Purchase order lines, stock balances, production confirmations, downtime events, inspection results, maintenance orders, items, routing steps, demand, equipment. The screen offers the field list (CSV), an empty table and a JSON schema for each.

| Question | Rule |
|---|---|
| Which system is right? | Each system keeps its own records. The customer names one that leads for each kind. Differences are listed |
| The same extract twice | Nothing changes; the run is recorded |
| An older extract arrives late | With a time of change, the stored newer record stays. A time of change more than a day in the future is refused |
| Two rows with one key | The newest counts. Without a time of change both are kept aside |
| A record is no longer in the extract | Marked as missing if the user said that the extract is whole. Never deleted. If more than half would be missing, the user must confirm |
| Units, time zones, decimal signs, date order, codes | Chosen by a person; the decimal sign and the time zone are asked for only when the table leaves them open, and again for each table. An unclear value is kept aside, not guessed |
| Error in the middle | Nothing of the run is stored; the failure is recorded; the run can be repeated |
| Refused rows | Kept with their original values. Correct and send again, or close with a reason. The new run names the first one |
| Proof | Read = created + updated + unchanged + same row twice + replaced + older + rejected; sums of the table against sums accepted |

**Runbook.** *Late:* ask the person named as answering for the data for the next extract. *Rows are waiting:* open them, correct or close. *Last run failed:* repeat it; if it fails again, send the diagnostics file (it holds counts, states and the newest time of change, no records). *Wrong mapping:* repeat the extract with the right one; former values stay in `exchange_changes`. *Suspect system:* pause it; nothing is deleted.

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

- In a plain read, time zones and units of source fields are kept as text and nothing is converted. A record run converts them as chosen.
- Incremental reads by a connector itself: the screen names the column and time from which to ask, and the user puts them into the address or the extract. Order, deletion marks and replay exist for record runs (above).
- Rotation of keys and a named owner for each connector.
- Any vendor sandbox (C3) or customer system (C4). Both need the owner.
