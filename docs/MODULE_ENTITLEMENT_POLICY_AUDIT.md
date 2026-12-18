# Module entitlement policy coverage audit

## Purpose

The shared tier policy in `shoir_tier_capabilities.py` defines explicit minimum tiers for the current 96-name app catalog and subscription feature set. A name discovered outside that set and absent from `MODULE_REQUIREMENTS` remains unresolved; its absence must not be interpreted automatically as proof that the feature is free, permitted, or protected elsewhere.


## Paid-tier inheritance contract

The five standard paid tiers form one cumulative ladder:

1. **Starter** includes its Starter tools.
2. **Mid-Tier Pro** includes every Starter tool plus its own additions.
3. **Professional** includes every Starter and Mid-Tier Pro tool plus its own additions.
4. **Enterprise** includes every lower-tier tool plus its Enterprise additions.
5. **Enterprise Plus** includes every tool from Starter through Enterprise plus its Enterprise Plus additions.

The subscription feature lists in `app.py` follow this progression. The shared `industrial_platform.TIER_FEATURES` catalogue also exposes cumulative lists; its original tier declarations are retained and combined in order, with duplicate display names shown only once. Each module/tool still has one explicit minimum tier, and runtime access is decided by the shared minimum-tier policy rather than by hiding a card alone.

**Research Pack is a separate add-on, not a sixth step in the paid-tier ladder.** It inherits the ordinary base through Enterprise and adds research capabilities, but it does not grant Enterprise Plus-only capabilities; Enterprise Plus likewise does not grant Research Pack-only capabilities. This separation is intentional and covered by regression tests.


The helper `audit_module_entitlement_coverage(catalog_names)` provides a machine-readable report for an observed module catalogue. It deduplicates labels, counts entries with a recognized explicit tier, lists unmapped module names, and separately reports mappings that name an unknown tier.

## Interpretation

- `COMPLETE` means every name in the supplied catalogue has a recognized entry in `MODULE_REQUIREMENTS`.
- `INCOMPLETE` means one or more names are unmapped or have an invalid tier value.
- `EMPTY` means no catalogue names were supplied. It is not a pass.
- `coverage_percent` measures explicit mapping coverage only. It is not a measure of authorization correctness, test coverage, security, or production readiness.
- This is an audit-only helper. It intentionally does not alter runtime access decisions; changing implicit/unmapped behavior before the actual catalogue and intended free-tier rules are reconciled could break existing users.

## Current source finding

The current source inventory is **96 unique module names**, derived by merging the 56 unique entries in the app.py `MODULE_CATALOG` literal with the 42 names in `industrial_platform.PLATFORM_CATALOG` and applying the same de-duplication used by the app. The six cumulative app subscription lists also resolve to exactly 96 unique names. This supersedes the earlier reported count of 85 for the current source revision; it does not claim all 96 workflows are fully implemented or end-to-end verified. Before this branch, 41 app-tier names had no explicit row in the shared `MODULE_REQUIREMENTS` map, and three shared minimum tiers conflicted with the runtime app subscription lists. This branch maps the missing names, aligns those minimum tiers, and adds tests that fail on policy drift or catalog/menu count divergence.

## Required follow-through

1. Continue from the 96-name catalogue/feature set and inventory every independently routed or dynamically registered workflow outside these two catalog sources. A matching source-level name count is not proof that all 96 module renderers work.
2. For any additional or dynamically routed name discovered outside the current 96-name source inventory, record an explicit minimum tier or deliberately declare in the canonical policy model why it is not paid-tier gated.
3. Test allow and deny paths for each mapped capability, including server-side direct-action/route checks. Hiding a module card is not sufficient authorization.
4. Keep Research Pack add-on access separate from Enterprise Plus, and preserve negative tests for both directions.
5. Do not mark the module/tier release matrix complete until the real registry is audited and the relevant tests pass.

The 96 names are confirmed source catalog and subscription-feature declarations, not proof that every renderer, calculation, import/export, persistence path, or protected action works. Inventory any routes outside those declarations, and use the existing release-verification matrix as the source of truth for outstanding end-to-end checks.


## Machine-readable module inventory

See [`MODULE_TIER_INVENTORY.csv`](MODULE_TIER_INVENTORY.csv) for the full 96-name source-level inventory, the currently declared minimum subscription tier, which app tier list first introduces each name, the catalog source(s), and the authenticated-browser status. Every row intentionally remains `UNVERIFIED` for authenticated module walkthroughs until the per-module browser and functional matrix is actually completed. The regression suite checks that this inventory stays synchronized with the source catalog and tier lists.
