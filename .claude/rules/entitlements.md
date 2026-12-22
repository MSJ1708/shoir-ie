---
paths:
  - "shoir_tool_registry.py"
  - "shoir_tier_capabilities.py"
  - "shoir_application_shell.py"
  - "industrial_platform.py"
  - "app.py"
  - "docs/MODULE_TIER_INVENTORY.csv"
---

# Modules, tiers and search

- A module is listed only where it can open. Check the entitlement again when it opens, not only in the menu.
- Match tiers by exact canonical name. Substring checks ("Pro" in tier) have granted the wrong plan before.
- T055 is a tier-gated workbench, T071 is a companion to a simulation package and not a native SIMUL8 engine, and
  T090 is limited to research.
- Statuses such as "verified" or "implemented" need evidence in the repository.
- Search covers names, abbreviations and common spellings, and says when a result needs a higher plan.
- The matrix tests are `tests/test_complete_module_entitlement_matrix.py` and `tests/test_shoir_100_tool_*.py`.
