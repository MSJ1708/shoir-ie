# Migrations: repository against staging (2026-12-30)

Staging was read, not changed. Production was not read. Comparison ignores comments, spacing, `BEGIN` and `COMMIT`.

| Group | Count | Which |
|---|---|---|
| Applied on staging and the same as a file in this branch | 17 | Applied versions up to `20261025164602`; the last is this branch's `20261023130000` under another version number |
| Applied on staging, matching a file only on the November feature branch | 4 | `20261104192857`, `20261105101231`, `20261105111832`, `20261107120637` |
| Applied on staging, text differs from the feature branch's file | 3 | `20261104183132`, `20261104184453`, `20261104192112` |
| In this branch and not applied on staging | 1 | `20261215182750_registration_approval_workflow_parity.sql` |

**One difference is a fault:** `20261104192857` recreates a storage rule without `AS RESTRICTIVE`, undoing the point
of this branch's `20261018204857` (R2-43). Review-only fix: `proposed_migrations/REVIEW_ONLY_restrictive_storage_policy.sql`.

**Before any migration is applied**

- `20261215182750` against the seven staging-only migrations, which this branch does not hold: an internal review
  replayed the 24 saved staging migrations on a local PostgreSQL 16, applied this branch's two newest files twice and
  found no function, setting or grant that differed from staging's, comments aside. That used a saved copy, not staging.
- A rebuild from this branch alone does not make staging's database: the dataset, record-API and organisation objects
  would be missing.
- The `20261023130000` version difference would make a tool that compares version numbers apply it again.

**Behaviour of `20261023130000` and `20261215182750` to know first** (seen by that review on the local database):

- A pending "New" request that accepted refund policy v1 can no longer be approved. Count these before applying.
- The database accepts a request for "Research Pack ($30 add-on)" alone, and approving it as a renewal replaced an
  Enterprise plan. Only the account service refuses it.
- Approving a renewal switches a switched-off account back on.
- A request inserted already marked Approved skips the consent check. Only `service_role` can insert one.

**Decision needed:** with D-02 and dossier section 12, which line is the source of truth. Until then apply nothing.

## Indexes the staging performance advisor asks for (read 2027-01-01)

Six foreign keys of the organisation tables have no covering index (information level). A review-only script and its
rollback are in `proposed_migrations/REVIEW_ONLY_foreign_key_indexes*.sql`. Both ran on a local PostgreSQL 16 with empty
stand-in tables: six indexes made, a second run changed nothing, the rollback removed all six. Neither ran on staging.
The 24 indexes it calls unused stay: staging has too little traffic to judge that.
