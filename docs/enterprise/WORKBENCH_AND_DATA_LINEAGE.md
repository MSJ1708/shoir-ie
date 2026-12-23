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
