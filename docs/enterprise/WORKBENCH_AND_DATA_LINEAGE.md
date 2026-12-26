# Workbench and data lineage

Dated 2026-12-23. Code: `shoir_lineage.py`, `shoir_excel_runtime.py`, `shoir_excel_studio.py`, `shoir_module_parity.py`, the Run Center. Tests: `tests/test_lineage.py`.

## What is recorded now

- **One source per table.** Every import goes through `activate_dataset`, so the source shown beside a table always belongs to that table. Before, the label and the table could come from different imports.
- **Fingerprint.** `table_fingerprint` gives a content hash of the table that was used.
- **Release.** `release()` names the app release that produced a result (`SHOIR_RELEASE`, else the git commit, else "Not recorded").
- **Context for results.** Run records and the module bundle and Excel evidence exports carry `data_context`, written once when the run happens. Values that are not known show `Not recorded`; nothing is filled in.
- **Stale results.** When inputs change, earlier results are dropped instead of staying beside the new inputs.

## What is not done

- Other exports (CSV, PDF, PowerPoint) do not name the release. The main Excel export shows a date but no method, inputs or review status.
- Not every module goes through `activate_dataset`; the shared keys are listed in `SHARED_TABLE_KEYS`. Modules that keep their own tables have no lineage record.
- There is no lineage graph or search over lineage, and no cross-module hand-off record beyond the shared keys.
- A saved workbook template reloads with its title row as headings; `=B1/0` gives `inf` and `IFERROR` misses it; a value typed over a registered formula cell is exported as the formula.

## Workbench entitlement

Mid-Tier users lose six Professional modules in the Workbench (they had been shown them by mistake). This is a visible change for customers and an owner decision to confirm (see `REMAINING_BLOCKERS_AND_RISKS.md`).

## Shared data dictionary and industry packs (Annex H2, H6, H13)

`shoir_data_dictionary.py`, version 1.2.0. The app had three word lists that disagreed: "Downtime (min)" was a time stamp, "Department" a product and "Item Cost" an item number. Whole words are compared now, and all three screens use one list.

- The source columns stay as they are. Normalised columns are added with the prefix `canonical.`; each has its rule and the dictionary version.
- A value is converted only when the column name states a unit that fits. Otherwise the field is left out with the reason.
- Times stay as they are until the user names the time zone of the table; then the normalised column is in UTC. Dates without a time, 03/04/2026 and the unclear hour of a clock change stay blank and are counted.
- Several columns for one field: nothing is guessed, the user chooses.
- Five packs (discrete, batch, warehouse, utilities, healthcare operations) are data in the same file. All are **PROTOTYPE**: tested with made-up tables, not checked by an expert or a customer.

- The Excel Studio, the Industrial Workbook, the Commercial workspace and the Digital Thread take their matches from this dictionary too (`entity_of`), with a few further words of their own. Before, they searched for parts of words: "Department" and "Partner" were products, "Work Center" an order. Headings written as one word, such as `MachineID` or `orderno`, are taken apart first. The thread takes names only from a column whose last word names a thing or is an ID, number, code or name, so "Order Qty" and "Machine Speed" give no orders or machines. Connector samples keep their older role names (`asset_id` and others), filled from the same dictionary.
- Links between the sheets of a workbook: `links_between` compares the sheets that name the same machines, products, orders, suppliers, customers, sites, materials or persons. Each pair is compared both ways, because the sheets do not say which one is the complete list. A column with an ID or number is taken before one with a name; if it is still not clear which column to take, the screen says so. The result names the rows to look at and changes nothing.

Not done: links between tables of different modules, one identifier for a thing across customers' systems, customer-specific packs, roles and approval paths for each pack. The Commercial workspace still shows labels of its own for the fields of the dictionary; the facility layout and ShadowShift imports have their own column lists.

## Sector matrix (Annex 12.6 and 12.26)

States of the Annex: assessed, discovery required, pack in development, pilot-ready, production-ready, restricted, not supported. **No sector is ready for a pilot or for production:** no expert of any sector and no customer has checked a pack. The standards are the ones that Annex 12.26 names, or a kind of rule; their current editions were not checked, and naming them claims no conformity.

| Sector | State | Pack in the code | What it lacks first | Rules to check with an expert | Never decided here |
|---|---|---|---|---|---|
| Manufacturing | Pack in development | Discrete manufacturing | A customer's data; automotive traceability | IATF 16949 for automotive | Release of parts |
| Oil, gas, petrochemicals, chemicals | Restricted | Process and batch manufacturing (batches only) | Turnaround planning, an expert | Process safety, asset integrity | Process safety, operation of plant |
| Energy and utilities | Pack in development | Utilities and energy | An expert; demand data | Rules of the utility | Grid control, protection |
| Supply chain and logistics | Pack in development | Warehouse and logistics | Load building, returns | Customs and transport law | Bookings, customs |
| Ports and maritime | Discovery required | - | Berth and yard model | Port and maritime rules | Vessel safety |
| Aviation and aerospace | Restricted | - | Traceability, an expert | AS9100, airworthiness rules | Airworthiness |
| Construction and infrastructure | Discovery required | - | Project network, cost structure | Local building rules | Structural safety |
| Mining and minerals | Restricted | - | Haulage model, an expert | Mine safety | Ground and gas safety |
| Food, beverage, agriculture | Discovery required | - | Lot tracing, cold chain | Food safety rules | Release of food |
| Pharmaceuticals and life sciences | Restricted | Process and batch manufacturing (batches only) | Electronic records and signatures, validation | GxP, electronic records | Batch release |
| Healthcare operations | Restricted | Healthcare operations (waiting and rooms only) | An expert; privacy review | Privacy, clinical boundaries | Diagnosis, treatment, triage |
| Rail and transportation | Discovery required | - | Timetable model | Railway RAMS | Signalling, fitness to run |
| Water and wastewater | Discovery required | - | Network and quality data | Water quality rules | Drinking-water safety |
| Telecommunications and data centres | Discovery required | - | Load and cooling model | Rules of the operator | Network control |
| Recycling and environmental services | Discovery required | - | Material balance with grades | Waste rules | Hazardous waste |
| Retail distribution, public infrastructure | Discovery required | - | Demand evidence | - | - |
| Defence supply chains | Not supported | - | Decision of the owner | Export control, security clearance | Everything |

"Restricted" means that the general tools can be used for planning, never for the decisions in the last column. The next step for every sector is the same: one customer or expert with a real data set, a list of the terms and limits, and a benchmark case.
