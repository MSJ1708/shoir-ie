# Add, change or retire a module (playbook 17.5)

A module is listed only where it can open, and the plan is checked again when it opens (`.claude/rules/entitlements.md`).

## Add a module

1. Decide the plan with the owner. A plan change that takes something away from a customer is not allowed.
2. Add the entry (plan, category, name, when to use it, one example) to `PLATFORM_CATALOG` in `industrial_platform.py`.
3. Add the same name and plan to `MODULE_REQUIREMENTS` in `shoir_tier_capabilities.py`. Match by the exact name.
4. Add the screen where the other screens of its kind are (an `if mod == "Name":` block in `app.py`, or its renderer module).
   Put no calculation in the screen: use or extend the engine (`shoir_target_engines.py`).
5. Add its search words to `_MODULE_WORDS` in `shoir_search.py` (see `search-synonyms.md`).
6. Add the name to the audited inventory `docs/MODULE_TIER_INVENTORY.csv` and update its count in
   `tests/test_complete_module_entitlement_matrix.py`.
7. If a wrong result could hurt someone, add it to `SAFETY_RELEVANT` in `scripts/build_module_register.py`.
8. Rebuild the register with `PYTHONPATH=. python scripts/build_module_register.py`.
9. Write a test that opens it as a signed-in account and as an account on a lower plan.

## Change a module

1. Keep the name. A renamed module loses saved selections and search history; if a rename is needed, keep the old name as a
   search word and say so in the change log.
2. Change the engine and its tests first, then the screen.
3. Rebuild the register and open the module with `PYTHONPATH=. python scripts/scan_modules_through_search.py --index N --out OUT`.

## Retire a module

1. Ask the owner first. Do not take away access that a customer has already bought.
2. Keep the customer's saved records readable and exportable, or say that they are not.
3. Remove the catalogue, plan and search entries together, rebuild the register, and record it in
   `docs/enterprise/RELEASE_AND_CHANGE_LOG.md`.

## Checks before it ships

- `PYTHONPATH=. python -m pytest -q tests/test_module_register.py tests/test_complete_module_entitlement_matrix.py`
- `PYTHONPATH=. python -m pytest -q tests/test_application_smoke.py`
