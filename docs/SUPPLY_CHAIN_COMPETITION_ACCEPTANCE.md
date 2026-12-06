# Supply Chain & Logistics Competition Acceptance Guide

This guide covers the existing Supply Chain & Logistics Workbench. Use only
source data you are authorized to process. The synthetic values in tests are
not research findings, operating recommendations or purchase orders.

## 1. Start on Windows

Open PowerShell and enter the repository:

```powershell
Set-Location "$HOME\Documents\GitHub\shoir-ie"
git status --short --branch
```

For a new checkout:

```powershell
git clone https://github.com/MSJ1708/shoir-ie.git "$HOME\Documents\GitHub\shoir-ie"
Set-Location "$HOME\Documents\GitHub\shoir-ie"
```

Create the Python environment and start the app:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the local URL printed by Streamlit and sign in with an account authorized
for that environment. Keep credentials and research data out of source control,
terminal output and public issue/PR comments.

## 2. Access requirements

- **T055 Mid-Tier Pro** is required to open Supply Chain & Logistics.
- **T060 Enterprise** is required to run advanced replenishment and the
  multi-SKU network optimizer.
- The signed-in account's actual entitlement is determined by the active
  environment. Repository policy does not prove that a particular owner's
  account has either entitlement.
- Do not change the account tier in browser state or remove an entitlement
  check to get access. Ask the environment owner to grant the correct plan.
- Attaching analysis/source evidence to a Research Quality Center project
  separately requires **T090 Research Pack**.

## 3. File and schema rules

Uploads are UTF-8 CSV or XLSX, at most 20 MB. XLSX ingestion reads the first
worksheet and rejects formula cells; calculate and review formulas in a trusted
spreadsheet first, then upload static values. CSV/XLSX identifiers are read as
text, preserving values such as `0010` and literal `NA`. Duplicate or blank
headers, common sensitive-column names, oversized files and unsupported formats
are rejected. Keep the original file: the SHA-256 fingerprint identifies bytes
but does not prove authenticity, permission or correctness.

Keep dates in an unambiguous ISO form such as `2026-01-31`. Quantities must be
finite and non-negative unless a field explicitly represents a signed
calculation. Do not mix units in a column or rely on implicit conversions.

| Workbench area | Required columns | Optional fields / notes |
|---|---|---|
| Inventory movements | `movement_id,item_id,event_date,event_type,quantity,unit,location` | Quantity is a positive magnitude. Event types: `OPENING_BALANCE`, `RECEIPT`, `RETURN`, `TRANSFER_IN`, `ADJUSTMENT_IN`, `ISSUE`, `TRANSFER_OUT`, `ADJUSTMENT_OUT`. One opening-balance event per item/location/unit. `movement_id` must be unique. |
| Transfer matching | `movement_id,transfer_id,item_id,location,event_date,event_type,quantity,unit` | Provide a shared `transfer_id` for both directions. Unmatched, ambiguous, out-of-order or quantity-unequal transfers need review. |
| Purchase orders | `po_id,item_id,supplier_id,order_date,order_quantity,unit,requested_delivery_date` | Optional `actual_delivery_date`, aggregate `received_quantity`, `unit_purchase_price` (or legacy `unit_price`) and `currency`. Use one row per PO; combine receipt lines before import. Blank received quantity is unknown, not zero. |
| Stockout events | `event_id,item_id,location,event_start,requested_quantity,fulfilled_quantity,unit` | Optional `event_end`, `backorder_quantity`, `lost_demand_quantity`. Backorders plus lost demand cannot exceed unfulfilled demand. |
| Batch ageing / expiry | `item_id,location,batch_id,quantity,unit,received_date` | Optional `expiry_date`; optional `unit_cost` requires `currency`. Same item/location/unit cost rows must use one currency. |
| Slow-moving review | `item_id,location,quantity,unit,last_movement_date` | A date-based review flag is not an instruction to dispose of stock. |
| ABC/XYZ | Item, period, demand quantity, unit cost, unit and currency columns (selected in the UI) | At least three periods; each item keeps one unit across periods; selected rows use one currency. Missing item-periods are not zero unless explicitly confirmed. |
| Supplier-price comparison | `item_id,supplier_id,unit,currency,unit_price` | Comparisons are only within the same item, unit and currency. |
| Multi-period network demand | `sku,location,period,scenario_id,cost_currency,unit,demand_qty,initial_inventory,holding_cost_per_unit,shortage_penalty_per_unit,service_level` | Optional `storage_capacity_units`. Enter an explicit zero for each no-demand period. Initial stock, costs and service target are constant within SKU/location. |
| Supplier lanes | `sku,location,supplier_id,unit,currency,unit_cost,lead_time_periods,supplier_capacity_per_period,minimum_order_quantity,order_multiple` | Supplier capacity must be consistent across that supplier's lanes. For shared network capacity the selected scenario and lanes must use one common quantity unit and one common currency. |
| Inventory turnover | `item_id,location,currency,period_id,beginning_inventory_value,ending_inventory_value,cogs_value,period_days` | Values and COGS must be comparable in the same currency. |

Use explicit unit labels (for example `each`, `kg`, `litre`) and currency codes
(for example `SAR`, `USD`). No tool performs unit conversion or foreign
exchange. Procurement quantities and stockout rates are reported by unit when
the upload contains multiple units; combined quantity totals are withheld.

## 4. Inventory, procurement and stockout calculations

**Inventory ledger:** for each item/location/unit, the signed balance is the
sum of the opening balance and movements through event date:

`ending on hand = opening balance + receipts + returns + transfer in + adjustment in - issues - transfer out - adjustment out`.

The tool orders movements by UTC event date, places a same-day opening balance
first and reports negative balances. It does not infer a missing receipt or
adjustment. A balanced internal transfer has one outbound and one inbound
record with the same transfer ID, item, unit and quantity. The transfer matcher
checks those records; do not enter a transfer receipt again as an additional
external receipt.

**Procurement:** requested lead time is requested delivery date minus order
date; actual lead time and lateness use actual delivery date. Open or undated
orders are not deliveries. Delivery on-time percentage is calculated only from
orders with actual delivery dates. Receipt status is `COMPLETE`, `PARTIAL`,
`NOT_RECEIVED` or `RECEIPT_QUANTITY_UNKNOWN`. Explicit receipt quantities
cannot exceed order quantity. Ordered and received spend are calculated from
unit price times quantity and reported separately by supplier, item, unit and
currency. Missing receipt quantity is never imputed as zero.

**Stockouts:** `unfulfilled = requested - fulfilled`; fill rate is
`100 * fulfilled / requested`. Backorders and lost demand are recorded
separately as parts of the unfulfilled total, not added to it. When units
differ, each quantity and fill rate is shown by unit.

## 5. Inventory control and replenishment formulas

| Method | Formula / inputs | Units and assumptions |
|---|---|---|
| ABC | Usage value per item is `sum(period demand * unit cost)`; items are ranked by usage value and assigned A/B/C by cumulative-value thresholds (defaults 80% and 95%). | Currency must be common. Each item must keep the same declared unit across periods. Thresholds are configurable classification rules, not universal facts. |
| XYZ | `CV = sample standard deviation of period demand / mean period demand`; defaults classify X at CV ≤ 0.50, Y at CV ≤ 1.00, otherwise Z. | Requires at least 3 aligned periods. Missing periods stay missing unless the researcher confirms zero demand. A zero mean is not assigned a normal XYZ class. |
| Inventory turnover | `turnover = period COGS / ((beginning inventory value + ending inventory value) / 2)`; `days on hand = period days / turnover`. | Opening and ending values and COGS share a currency. This is a two-point arithmetic average, not a time-weighted inventory average. Zero denominator is reported as undefined. |
| EOQ | `EOQ = sqrt(2 * annual demand * order cost / annual holding cost per unit)`. Scenario order quantity rounds upward to the smallest declared order multiple at or above EOQ and MOQ. | Annual demand and order quantity use the declared quantity unit. Ordering and holding costs use compatible annual currency units. Excludes purchase spend, discounts, fixed setup complications and stochastic demand. |
| Reorder point / safety stock | `protection period = mean lead time + review period`; `variance = protection period * daily-demand SD^2 + mean daily demand^2 * lead-time SD^2`; `safety stock = z(service level) * sqrt(variance)`; `ROP = mean daily demand * protection period + safety stock`. | Demand is units/day, lead and review are days, and standard deviations are in matching units. Assumes independent demand and lead-time variation and a suitable normal approximation. This is an estimate, not a validated operating policy. |
| Ageing | Age is `as-of date - receipt date`; expiry distance is `expiry date - as-of date`. | Based on supplied dates and quantity. Aged, expired or soon-to-expire statuses are review signals, not automatic write-offs. |

## 6. Multi-SKU network optimizer

The time-phased optimizer solves one selected scenario with a deterministic
mixed-integer linear model. It uses:

- Integer order multiples by SKU/location/supplier/order period.
- Supplier lead times: an order placed in period `t` arrives in `t + lead`.
- Period-by-period inventory balance:
  `ending = prior ending + arrivals - demand + unmet demand`.
- Per-SKU/location horizon service targets, supplier capacity per period,
  MOQ/order multiples, optional location storage capacity and optional total
  purchase budget.
- Objective: purchase cost + holding cost on ending inventory + shortage
  penalty on unmet demand, all in the declared common currency.

The optimizer requires a complete period panel for every selected
SKU/location. Enter explicit zero demand for no-demand periods. Every selected
SKU and supplier lane uses one common quantity unit because shared supplier and
storage capacities aggregate quantities. Costs use one currency; no FX
conversion is applied. Supplier capacity is a constant per-period value across
that supplier's supplied lanes.

Only a solver-optimal solution that passes feasibility checks is labeled
`OPTIMAL` and recommended. A time limit, infeasible model or other non-optimal
solver status is not a recommendation. The app independently recomputes
supplier lanes/capacity, lead arrivals, pack/MOQ limits, balances, service,
storage, budget, cost components and objective consistency. Even a clean
arithmetic validation does not independently prove solver optimality or validate
source forecasts, supplier promises or operational assumptions.

The model does not include routing/transfers, expiry, stochastic demand,
supplier disruptions, fixed setup/order costs or probabilistic scenario
weights. Run scenarios separately using the same inputs and compare the saved
scenario results, costs and service levels. It generates an analysis plan only:
it does **not** create or submit purchase orders.

## 7. A complete synthetic-to-research workflow

1. Retain the original authorized files unchanged. Start with the tab's CSV
   template or a documented CSV/XLSX table.
2. Upload movements, POs, stockouts, demand, supplier lanes and any analytics
   inputs. Check row count, headers, identifiers, dates, units, currencies and
   the displayed source SHA-256. Correct source errors; do not silently infer
   zeroes, conversions, missing receipts or transfers.
3. Run inventory reconstruction. Reconcile each item/location/unit and review
   negative balances and transfer-match exceptions.
4. Run procurement and stockout analyses. Inspect each supplier/item/unit/
   currency subtotal and distinguish completed deliveries from open orders.
5. Calculate ABC/XYZ, turnover, EOQ or reorder policy from explicit inputs;
   record assumptions and independently verify expected values.
6. Upload the complete demand panel and lane table. Solve `base`, then each
   alternative scenario. Review solver status, cost components, service levels,
   all feasibility checks and independent validation. Do not operationalize an
   infeasible or non-optimal result.
7. Download CSV/XLSX results and the source-backed evidence ZIP while the
   matching source is available. The ZIP contains original uploaded bytes,
   result CSV/XLSX and a metadata manifest. Formula-like text is neutralized in
   CSV and written as string values in XLSX; uploaded spreadsheet formulas are
   rejected.
8. Use **Saved analyses & exports** to download a restored/current result as
   CSV, XLSX or a metadata bundle. Confirm the result table and assumptions
   after a reload; compare a re-run from the retained original inputs.
9. For managed project evidence, attach source and results to a Research
   Quality Center project (T090). Keep institutional originals and exports in
   an approved location.

## 8. Persistence, privacy and limitations

The app's workspace saver stores the derived analysis table and metadata in
the signed-in owner's workspace. Save/reload tests use a per-user local SQLite
database and verify that another owner does not load that workspace. Those
tests do not prove a hosted Supabase write/read.

Current workbench analysis artifacts contain the source filename and SHA-256,
but do **not** retain the original uploaded source bytes in the workspace.
Keep the original file and download the source-backed evidence ZIP before
leaving the active upload screen. Attaching evidence to a Research Pack project
stores the source bytes with the project when that attachment succeeds.

The application selects managed persistence when its backend is configured;
otherwise local SQLite is only a local development fallback and is not cloud
persistence or backup. Confirm the save status shown by the actual environment.
Hosted authenticated save/reload, account isolation, logout, and file-download
acceptance require an authorized staging account and staging app; do not infer
them from local tests.

All calculations depend on the input records and stated assumptions. They do
not prove source permission, forecast accuracy, supplier reliability, inventory
existence, research validity or an operational decision. Review every source,
unit, currency, exception, formula, solver status and exported file before
using results in research or competition materials.

## 9. Local verification commands

From the repository root in the active virtual environment:

```powershell
python -m pytest -q tests/test_shoir_supply_chain_workbench.py tests/test_shoir_supply_chain_uploads.py tests/test_shoir_supply_chain_advanced.py tests/test_shoir_supply_chain_acceptance.py tests/test_shoir_validation_center.py tests/test_shoir_customer_module_access.py tests/test_workspace_persistence.py tests/test_shoir_ieom_competition.py
python -m pytest -q tests
```

The focused suite uses synthetic data. A local pass does not prove the owner's
live entitlement, authenticated hosted workflow, managed-backend operation or
production acceptance.
