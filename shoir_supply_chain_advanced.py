"""Advanced supply-chain diagnostics and constrained network replenishment.

All calculations require user-supplied observations and assumptions. This module
does not impute inventory movements, match transfers without a shared reference,
or invent supplier costs/capacities.
"""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd


def _required(frame: pd.DataFrame, columns: Sequence[str], label: str) -> None:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError(f"{label} must be a non-empty dataframe.")
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"{label} is missing required columns: {', '.join(missing)}.")


def _number(series: pd.Series, label: str, *, allow_zero: bool = True) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce")
    if values.isna().any() or not np.isfinite(values.to_numpy(dtype=float)).all():
        raise ValueError(f"{label} contains missing, non-numeric or non-finite values.")
    if allow_zero and (values < 0).any():
        raise ValueError(f"{label} cannot contain negative values.")
    if not allow_zero and (values <= 0).any():
        raise ValueError(f"{label} must contain positive values.")
    return values.astype(float)


def analyze_inventory_ageing(
    frame: pd.DataFrame,
    *,
    as_of_date: Any,
    ageing_warning_days: int = 180,
    expiry_warning_days: int = 30,
) -> dict[str, Any]:
    """Classify on-hand batches by receipt age and expiry proximity."""
    _required(
        frame,
        ["item_id", "location", "batch_id", "quantity", "unit", "received_date"],
        "Inventory ageing",
    )
    if ageing_warning_days < 1 or expiry_warning_days < 1:
        raise ValueError("Ageing and expiry warning thresholds must be positive whole days.")
    as_of = pd.to_datetime(as_of_date, utc=True, errors="coerce")
    if pd.isna(as_of):
        raise ValueError("The as-of date is invalid.")
    d = frame.copy()
    for column in ("item_id", "location", "batch_id", "unit"):
        d[column] = d[column].astype(str).str.strip()
        if d[column].eq("").any():
            raise ValueError(f"{column} contains blank values.")
    if d.duplicated(["item_id", "location", "batch_id", "unit"]).any():
        raise ValueError("Batch rows must be unique by item, location, batch and unit.")
    d["quantity"] = _number(d["quantity"], "quantity")
    d["received_date"] = pd.to_datetime(d["received_date"], utc=True, errors="coerce")
    if d["received_date"].isna().any():
        raise ValueError("received_date contains invalid or missing dates.")
    if (d["received_date"] > as_of).any():
        raise ValueError("A received_date occurs after the selected as-of date.")
    d["age_days"] = (as_of - d["received_date"]).dt.total_seconds() / 86400.0
    if "expiry_date" in d.columns:
        raw_expiry = d["expiry_date"].replace(r"^\s*$", pd.NA, regex=True)
        d["expiry_date"] = pd.to_datetime(raw_expiry, utc=True, errors="coerce")
        invalid = raw_expiry.notna() & d["expiry_date"].isna()
        if invalid.any():
            raise ValueError("expiry_date contains invalid non-empty dates.")
        d["days_to_expiry"] = (d["expiry_date"] - as_of).dt.total_seconds() / 86400.0
    else:
        d["expiry_date"] = pd.NaT
        d["days_to_expiry"] = np.nan
    d["ageing_status"] = np.where(
        d["age_days"] >= ageing_warning_days, "AGED_REVIEW", "CURRENT"
    )
    d["expiry_status"] = np.select(
        [
            d["expiry_date"].isna(),
            d["days_to_expiry"] < 0,
            d["days_to_expiry"] <= expiry_warning_days,
        ],
        ["NO_EXPIRY_DATE", "EXPIRED", "EXPIRING_SOON"],
        default="NOT_NEAR_EXPIRY",
    )
    if "unit_cost" in d.columns:
        d["unit_cost"] = _number(d["unit_cost"], "unit_cost")
        if "currency" not in d.columns or d["currency"].isna().any() or d["currency"].astype(str).str.strip().eq("").any():
            raise ValueError("Currency must be supplied when unit_cost is supplied.")
        d["currency"] = d["currency"].astype(str).str.strip().str.upper()
        if d.groupby(["item_id", "location", "unit"])["currency"].nunique().gt(1).any():
            raise ValueError("Inventory ageing cannot combine different currencies for the same item/location/unit.")
        d["extended_value"] = d["quantity"] * d["unit_cost"]
        summary_groups = ["location", "item_id", "unit", "currency"]
    else:
        summary_groups = ["location", "item_id", "unit"]
    summary = (
        d.groupby(summary_groups, as_index=False)
        .agg(
            batch_count=("batch_id", "count"),
            on_hand_quantity=("quantity", "sum"),
            oldest_age_days=("age_days", "max"),
            aged_quantity=("quantity", lambda values: float(values[d.loc[values.index, "ageing_status"].eq("AGED_REVIEW")].sum())),
            expired_quantity=("quantity", lambda values: float(values[d.loc[values.index, "expiry_status"].eq("EXPIRED")].sum())),
            expiring_soon_quantity=("quantity", lambda values: float(values[d.loc[values.index, "expiry_status"].eq("EXPIRING_SOON")].sum())),
        )
    )
    return {
        "status": "AGEING_AND_EXPIRY_CLASSIFIED",
        "as_of_date": as_of.isoformat(),
        "batches": d,
        "summary": summary,
        "warnings": [
            "Ageing is measured from the supplied receipt date; it does not prove a batch is slow-moving.",
            "Expiry status is only as reliable as the supplied batch expiry dates and on-hand quantities.",
        ],
    }


def identify_slow_moving_inventory(
    frame: pd.DataFrame,
    *,
    as_of_date: Any,
    slow_days: int = 90,
    obsolete_days: int = 180,
) -> dict[str, Any]:
    """Use an explicit last-movement date to screen slow/obsolete stock."""
    _required(frame, ["item_id", "location", "quantity", "unit", "last_movement_date"], "Slow-moving inventory")
    if slow_days < 1 or obsolete_days <= slow_days:
        raise ValueError("Obsolete threshold must be greater than a positive slow-moving threshold.")
    as_of = pd.to_datetime(as_of_date, utc=True, errors="coerce")
    if pd.isna(as_of):
        raise ValueError("The as-of date is invalid.")
    d = frame.copy()
    d["quantity"] = _number(d["quantity"], "quantity")
    d["last_movement_date"] = pd.to_datetime(d["last_movement_date"], utc=True, errors="coerce")
    if d["last_movement_date"].isna().any() or (d["last_movement_date"] > as_of).any():
        raise ValueError("last_movement_date contains invalid dates or occurs after the as-of date.")
    d["days_since_last_movement"] = (
        as_of - d["last_movement_date"]
    ).dt.total_seconds() / 86400.0
    d["movement_status"] = np.select(
        [
            d["days_since_last_movement"] >= obsolete_days,
            d["days_since_last_movement"] >= slow_days,
        ],
        ["OBSOLETE_REVIEW", "SLOW_MOVING_REVIEW"],
        default="RECENT_MOVEMENT",
    )
    return {
        "status": "MOVEMENT_FRESHNESS_SCREENED",
        "as_of_date": as_of.isoformat(),
        "records": d,
        "slow_moving_rows": int(d["movement_status"].eq("SLOW_MOVING_REVIEW").sum()),
        "obsolete_review_rows": int(d["movement_status"].eq("OBSOLETE_REVIEW").sum()),
        "warning": "This is a date-based review screen, not proof that stock is obsolete or should be disposed.",
    }


def reconcile_physical_counts(
    ledger: pd.DataFrame,
    counts: pd.DataFrame,
) -> dict[str, Any]:
    """Compare a reconstructed ledger to an observed physical-count table."""
    keys = ["item_id", "location", "unit"]
    _required(ledger, keys + ["ending_on_hand"], "Inventory ledger")
    _required(counts, keys + ["counted_quantity"], "Physical counts")
    left = ledger[keys + ["ending_on_hand"]].copy()
    right = counts[keys + ["counted_quantity"]].copy()
    for frame, label in ((left, "ledger"), (right, "physical count")):
        for column in keys:
            frame[column] = frame[column].astype(str).str.strip()
            if frame[column].eq("").any():
                raise ValueError(f"{label} {column} contains blanks.")
        if frame.duplicated(keys).any():
            raise ValueError(f"{label} contains duplicate item/location/unit keys.")
    left["ending_on_hand"] = pd.to_numeric(left["ending_on_hand"], errors="coerce")
    if left["ending_on_hand"].isna().any() or not np.isfinite(left["ending_on_hand"].to_numpy(dtype=float)).all():
        raise ValueError("ending_on_hand contains missing, non-numeric or non-finite values.")
    right["counted_quantity"] = _number(right["counted_quantity"], "counted_quantity")
    merged = left.merge(right, on=keys, how="outer", indicator=True, validate="one_to_one")
    merged["variance_quantity"] = merged["counted_quantity"] - merged["ending_on_hand"]
    merged["reconciliation_status"] = np.select(
        [
            merged["_merge"].eq("left_only"),
            merged["_merge"].eq("right_only"),
            merged["variance_quantity"].abs() > 1e-9,
        ],
        ["NO_PHYSICAL_COUNT", "NO_LEDGER_BALANCE", "VARIANCE_REQUIRES_REVIEW"],
        default="RECONCILED",
    )
    return {
        "status": "RECONCILIATION_REVIEW_REQUIRED" if not merged["reconciliation_status"].eq("RECONCILED").all() else "RECONCILED",
        "records": merged,
        "reconciled_rows": int(merged["reconciliation_status"].eq("RECONCILED").sum()),
        "variance_rows": int(merged["reconciliation_status"].eq("VARIANCE_REQUIRES_REVIEW").sum()),
        "unmatched_ledger_rows": int(merged["reconciliation_status"].eq("NO_PHYSICAL_COUNT").sum()),
        "unmatched_count_rows": int(merged["reconciliation_status"].eq("NO_LEDGER_BALANCE").sum()),
        "adjustment_applied": False,
        "warning": "Differences are reported only. No inventory adjustment is applied automatically.",
    }


def match_inventory_transfers(frame: pd.DataFrame, *, tolerance_quantity: float = 1e-6) -> dict[str, Any]:
    """Match transfer-out/in movements only through an explicit shared transfer_id."""
    required = ["movement_id", "transfer_id", "item_id", "location", "event_date", "event_type", "quantity", "unit"]
    _required(frame, required, "Inventory transfers")
    d = frame.copy()
    d["event_type"] = d["event_type"].astype(str).str.upper().str.strip()
    transfers = d.loc[d["event_type"].isin(["TRANSFER_OUT", "TRANSFER_IN"])].copy()
    if transfers.empty:
        return {"status": "NO_TRANSFERS", "records": pd.DataFrame(), "unmatched_count": 0}
    transfers["transfer_id"] = transfers["transfer_id"].astype(str).str.strip()
    if transfers["transfer_id"].eq("").any() or transfers["transfer_id"].eq("nan").any():
        raise ValueError("Every transfer movement must carry an explicit transfer_id.")
    for column in ("movement_id", "item_id", "location", "unit"):
        transfers[column] = transfers[column].astype(str).str.strip()
        if transfers[column].eq("").any():
            raise ValueError(f"Transfer field {column} contains blanks.")
    if transfers["movement_id"].duplicated().any():
        raise ValueError("Transfer movement_id values must be unique.")
    transfers["event_date"] = pd.to_datetime(transfers["event_date"], errors="coerce", utc=True)
    if transfers["event_date"].isna().any():
        raise ValueError("Transfer event_date contains invalid dates.")
    transfers["quantity"] = _number(transfers["quantity"], "transfer quantity", allow_zero=False)
    rows = []
    for key, group in transfers.groupby(["transfer_id", "item_id", "unit"], sort=True):
        outbound = group.loc[group["event_type"].eq("TRANSFER_OUT")]
        inbound = group.loc[group["event_type"].eq("TRANSFER_IN")]
        out_locations = sorted(outbound["location"].unique().tolist())
        in_locations = sorted(inbound["location"].unique().tolist())
        out_qty = float(outbound["quantity"].sum())
        in_qty = float(inbound["quantity"].sum())
        if outbound.empty or inbound.empty or len(out_locations) != 1 or len(in_locations) != 1:
            status = "UNMATCHED_OR_AMBIGUOUS_TRANSFER"
            lag_hours = None
        else:
            lag_hours = float(
                (inbound["event_date"].min() - outbound["event_date"].max()).total_seconds() / 3600.0
            )
            if out_locations[0] == in_locations[0]:
                status = "INVALID_SAME_LOCATION_TRANSFER"
            elif lag_hours < 0:
                status = "INBOUND_PRECEDES_OUTBOUND"
            elif abs(in_qty - out_qty) > tolerance_quantity:
                status = "QUANTITY_VARIANCE_REQUIRES_REVIEW"
            else:
                status = "MATCHED"
        rows.append({
            "transfer_id": key[0],
            "item_id": key[1],
            "unit": key[2],
            "from_location": out_locations[0] if len(out_locations) == 1 else None,
            "to_location": in_locations[0] if len(in_locations) == 1 else None,
            "outbound_events": int(len(outbound)),
            "inbound_events": int(len(inbound)),
            "outbound_quantity": out_qty,
            "inbound_quantity": in_qty,
            "quantity_variance": in_qty - out_qty,
            "transfer_lag_hours": lag_hours,
            "status": status,
        })
    result = pd.DataFrame(rows, dtype=object)
    return {
        "status": "TRANSFERS_MATCHED" if result["status"].eq("MATCHED").all() else "TRANSFER_REVIEW_REQUIRED",
        "records": result,
        "matched_count": int(result["status"].eq("MATCHED").sum()),
        "unmatched_count": int((~result["status"].eq("MATCHED")).sum()),
        "warning": "Transfers are linked only by the supplied transfer_id, item and unit; no inferred pairing is performed.",
    }


def analyze_abc_xyz(
    frame: pd.DataFrame,
    *,
    item_column: str,
    period_column: str,
    quantity_column: str,
    unit_cost_column: str,
    unit_column: str = "unit",
    currency_column: str = "currency",
    a_threshold: float = 0.80,
    b_threshold: float = 0.95,
    x_cv_max: float = 0.50,
    y_cv_max: float = 1.00,
    missing_periods_as_zero: bool = False,
) -> dict[str, Any]:
    """Classify ABC by usage value and XYZ by variability over aligned periods."""
    _required(
        frame,
        [item_column, period_column, quantity_column, unit_cost_column, unit_column, currency_column],
        "ABC/XYZ input",
    )
    if not (0 < a_threshold < b_threshold < 1):
        raise ValueError("ABC thresholds must satisfy 0 < A threshold < B threshold < 1.")
    if not (0 < x_cv_max < y_cv_max):
        raise ValueError("XYZ CV thresholds must be positive and increasing.")
    d = frame[[item_column, period_column, quantity_column, unit_cost_column, unit_column, currency_column]].copy()
    if d[[item_column, period_column]].isna().any().any():
        raise ValueError("Item and period fields cannot be missing.")
    for column in (unit_column, currency_column):
        d[column] = d[column].astype(str).str.strip().str.upper()
        if d[column].eq("").any() or d[column].eq("NAN").any():
            raise ValueError(f"{column} must be supplied for every ABC/XYZ record.")
    if d[currency_column].nunique() != 1:
        raise ValueError("ABC/XYZ usage values must use one common currency; currency conversion is not performed.")
    if d.groupby(item_column)[unit_column].nunique().gt(1).any():
        raise ValueError("Each item must use one consistent measurement unit across selected periods.")
    d[quantity_column] = _number(d[quantity_column], quantity_column)
    d[unit_cost_column] = _number(d[unit_cost_column], unit_cost_column)
    d["_usage_value"] = d[quantity_column] * d[unit_cost_column]
    periods = sorted(d[period_column].astype(str).unique().tolist())
    if len(periods) < 3:
        raise ValueError("XYZ variability requires at least three aligned demand periods.")
    duplicate_item_periods = d.duplicated([item_column, period_column]).any()
    # Duplicate detail lines are summed only when they are explicitly repeated
    # records for the same item/period; the manifest records this aggregation.
    spend = d.groupby(item_column)["_usage_value"].sum()
    demand = d.pivot_table(
        index=item_column, columns=period_column, values=quantity_column,
        aggfunc="sum", dropna=False,
    )
    if not missing_periods_as_zero and demand.isna().any().any():
        missing = int(demand.isna().sum().sum())
        raise ValueError(
            f"{missing} item/period cell(s) are absent. Confirm that missing periods represent zero demand before filling."
        )
    if missing_periods_as_zero:
        demand = demand.fillna(0.0)
    total_value = float(spend.sum())
    if total_value <= 0:
        raise ValueError("ABC classification requires positive total usage value.")
    abc = spend.sort_values(ascending=False).to_frame("annual_usage_value")
    abc["cumulative_value_share"] = abc["annual_usage_value"].cumsum() / total_value
    # Classify a boundary SKU by the cumulative share before its own value is
    # added. This lets the highest-value item enter A even when that single
    # item exceeds the A cutoff, matching the common cumulative-value convention.
    abc["cumulative_share_before_item"] = (
        abc["cumulative_value_share"]
        - abc["annual_usage_value"] / total_value
    )
    abc["ABC"] = np.select(
        [
            abc["cumulative_share_before_item"] < a_threshold,
            abc["cumulative_share_before_item"] < b_threshold,
        ],
        ["A", "B"],
        default="C",
    )
    cv = demand.std(axis=1, ddof=1) / demand.mean(axis=1).replace(0, np.nan)
    xyz = np.select(
        [cv <= x_cv_max, cv <= y_cv_max],
        ["X", "Y"],
        default="Z",
    )
    item_units = d.groupby(item_column)[unit_column].first().rename("unit")
    result = (
        abc.join(pd.Series(cv, name="demand_cv"))
        .join(pd.Series(xyz, index=cv.index, name="XYZ"))
        .join(item_units)
    )
    result["XYZ"] = result["XYZ"].where(result["demand_cv"].notna(), "UNCLASSIFIED_ZERO_MEAN")
    result["ABC_XYZ"] = result["ABC"] + "-" + result["XYZ"]
    result["currency"] = d[currency_column].iloc[0]
    result = result.reset_index().rename(columns={item_column: "item_id"})
    result.attrs["duplicate_item_period_rows_aggregated"] = bool(duplicate_item_periods)
    return {
        "status": "ABC_XYZ_CLASSIFIED",
        "classification": result,
        "period_count": len(periods),
        "periods": periods,
        "currency": str(d[currency_column].iloc[0]),
        "missing_periods_filled_as_zero": bool(missing_periods_as_zero),
        "duplicate_item_period_rows_aggregated": bool(duplicate_item_periods),
        "assumptions": [
            "Usage value is quantity multiplied by the user-supplied unit cost in one consistent currency.",
            "Each item has one declared measurement unit across periods; unit costs must be expressed per that item's unit.",
            "XYZ CV uses sample standard deviation divided by mean across the selected aligned periods.",
            "Missing item/period cells are not treated as zero unless the user explicitly confirms that assumption.",
            "Thresholds are user-configured segmentation rules, not universal standards.",
        ],
    }


def analyze_supplier_price_variance(
    frame: pd.DataFrame,
    *,
    item_column: str = "item_id",
    supplier_column: str = "supplier_id",
    unit_column: str = "unit",
    currency_column: str = "currency",
    price_column: str = "unit_price",
) -> dict[str, Any]:
    """Compare observed supplier prices only within identical item/unit/currency."""
    _required(
        frame,
        [item_column, supplier_column, unit_column, currency_column, price_column],
        "Supplier price analysis",
    )
    d = frame.copy()
    for column in (item_column, supplier_column, unit_column, currency_column):
        d[column] = d[column].astype(str).str.strip()
        if d[column].eq("").any():
            raise ValueError(f"{column} contains blanks.")
    d[price_column] = _number(d[price_column], price_column)
    group_columns = [item_column, unit_column, currency_column]
    reference = d.groupby(group_columns)[price_column].median().rename("observed_group_median")
    supplier = (
        d.groupby(group_columns + [supplier_column], as_index=False)
        .agg(
            observed_price_mean=(price_column, "mean"),
            observed_price_median=(price_column, "median"),
            records=(price_column, "count"),
        )
    )
    supplier_count = (
        d.groupby(group_columns)[supplier_column]
        .nunique()
        .rename("observed_supplier_count")
    )
    supplier = supplier.join(reference, on=group_columns).join(supplier_count, on=group_columns)
    # A single observed supplier is not a benchmark. Do not report a zero
    # variance against its own price when no peer supplier exists.
    supplier.loc[supplier["observed_supplier_count"] < 2, "observed_group_median"] = np.nan
    supplier["variance_from_observed_median"] = (
        supplier["observed_price_mean"] - supplier["observed_group_median"]
    )
    supplier["variance_pct_from_observed_median"] = np.where(
        supplier["observed_group_median"] > 0,
        100.0 * supplier["variance_from_observed_median"] / supplier["observed_group_median"],
        np.nan,
    )
    return {
        "status": "OBSERVED_PRICE_VARIANCE_COMPUTED",
        "supplier_summary": supplier,
        "method": "Supplier mean/median prices compared with the observed median for the same item, unit and currency.",
        "warning": "The observed median is a sample reference, not a contract price, market benchmark or purchasing recommendation.",
    }


def optimize_multi_sku_multi_location(
    demand: pd.DataFrame,
    supplier_lanes: pd.DataFrame,
    *,
    scenario_id: str,
    budget: float | None = None,
    time_limit_seconds: float = 10.0,
) -> dict[str, Any]:
    """Solve a single-replenishment-cycle MILP across SKUs, locations and suppliers.

    Decision variables select supplier/order multiples, closing inventory and
    unmet demand. Supplier lead times must fit the user-supplied delivery window.
    The model uses explicit demand, initial stock, holding/shortage costs, unit
    costs, capacities, minimum order quantities and service targets.
    """
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import coo_matrix

    _required(
        demand,
        [
            "sku", "location", "scenario_id", "cost_currency", "unit", "demand_qty", "initial_inventory",
            "holding_cost_per_unit", "shortage_penalty_per_unit",
            "service_level", "delivery_window_periods",
        ],
        "Network demand",
    )
    _required(
        supplier_lanes,
        [
            "sku", "location", "supplier_id", "unit", "currency", "unit_cost", "lead_time_periods",
            "supplier_capacity_per_period", "minimum_order_quantity", "order_multiple",
        ],
        "Supplier lanes",
    )
    if time_limit_seconds <= 0:
        raise ValueError("Solver time limit must be positive.")
    if budget is not None and (not math.isfinite(float(budget)) or float(budget) < 0):
        raise ValueError("Budget must be a finite non-negative amount.")
    d = demand.loc[demand["scenario_id"].astype(str) == str(scenario_id)].copy()
    if d.empty:
        raise ValueError(f"Demand scenario {scenario_id!r} has no rows.")
    d["cost_currency"] = d["cost_currency"].astype(str).str.strip().str.upper()
    if d["cost_currency"].eq("").any() or d["cost_currency"].eq("NAN").any():
        raise ValueError("Demand cost_currency must be supplied on every selected scenario row.")
    demand_currencies = sorted(d["cost_currency"].unique().tolist())
    if len(demand_currencies) != 1:
        raise ValueError("All holding and shortage costs in a scenario must use one common currency.")
    scenario_currency = demand_currencies[0]
    d["unit"] = d["unit"].astype(str).str.strip()
    if d["unit"].eq("").any() or d["unit"].eq("NAN").any() or d["unit"].nunique() != 1:
        raise ValueError("All selected SKUs must use one explicit quantity unit for shared network capacity.")
    quantity_unit = str(d["unit"].iloc[0])
    keys = ["sku", "location"]
    for column in ("sku", "location"):
        d[column] = d[column].astype(str).str.strip()
        if d[column].eq("").any():
            raise ValueError(f"Demand {column} contains blanks.")
    if d.duplicated(keys).any():
        raise ValueError("Demand input must have one row per SKU/location/scenario for this single replenishment cycle.")
    for column in ("demand_qty", "initial_inventory", "holding_cost_per_unit", "shortage_penalty_per_unit", "delivery_window_periods"):
        d[column] = _number(d[column], column)
    d["service_level"] = pd.to_numeric(d["service_level"], errors="coerce")
    if d["service_level"].isna().any() or ((d["service_level"] < 0.5) | (d["service_level"] > 1)).any():
        raise ValueError("Service level must be between 0.50 and 1.00.")
    if (d["delivery_window_periods"] % 1 != 0).any():
        raise ValueError("delivery_window_periods must be whole periods.")
    if "storage_capacity_units" in d.columns:
        d["storage_capacity_units"] = pd.to_numeric(d["storage_capacity_units"], errors="coerce")
        if d["storage_capacity_units"].notna().any() and (
            (d.loc[d["storage_capacity_units"].notna(), "storage_capacity_units"] < 0).any()
            or not np.isfinite(d.loc[d["storage_capacity_units"].notna(), "storage_capacity_units"].to_numpy(dtype=float)).all()
        ):
            raise ValueError("storage_capacity_units must be finite and non-negative where supplied.")

    lanes = supplier_lanes.copy()
    for column in ("sku", "location", "supplier_id"):
        lanes[column] = lanes[column].astype(str).str.strip()
        if lanes[column].eq("").any():
            raise ValueError(f"Supplier lane {column} contains blanks.")
    lanes["unit"] = lanes["unit"].astype(str).str.strip()
    if lanes["unit"].eq("").any() or lanes["unit"].eq("NAN").any() or set(lanes["unit"]) != {quantity_unit}:
        raise ValueError("Supplier lanes and selected demand must use the same explicit quantity unit.")
    lanes["currency"] = lanes["currency"].astype(str).str.strip().str.upper()
    if lanes["currency"].eq("").any() or lanes["currency"].eq("NAN").any():
        raise ValueError("Supplier lane currency must be supplied for every lane.")
    lane_currencies = sorted(lanes["currency"].unique().tolist())
    if len(lane_currencies) != 1 or lane_currencies[0] != scenario_currency:
        raise ValueError(
            "Supplier unit costs, holding/shortage costs and the scenario must use the same single currency. "
            f"Demand currency={scenario_currency}; supplier lane currencies={lane_currencies}."
        )
    if lanes.duplicated(["sku", "location", "supplier_id"]).any():
        raise ValueError("Each SKU/location/supplier lane must be unique.")
    for column in ("unit_cost", "supplier_capacity_per_period", "minimum_order_quantity", "order_multiple", "lead_time_periods"):
        lanes[column] = _number(lanes[column], column)
    if (lanes["order_multiple"] <= 0).any():
        raise ValueError("order_multiple must be positive.")
    if (lanes["lead_time_periods"] % 1 != 0).any():
        raise ValueError("lead_time_periods must be whole periods.")
    if (lanes["supplier_capacity_per_period"] <= 0).any():
        raise ValueError("supplier_capacity_per_period must be positive.")
    if (lanes["order_multiple"] <= 0).any():
        raise ValueError("order_multiple must be positive.")

    capacity_values = lanes.groupby("supplier_id")["supplier_capacity_per_period"].nunique()
    if (capacity_values > 1).any():
        raise ValueError("Supplier capacity must be consistent across all lanes for the same supplier.")
    demand_keys = set(zip(d["sku"], d["location"]))
    lane_keys = set(zip(lanes["sku"], lanes["location"]))
    extra_lanes = lane_keys - demand_keys
    if extra_lanes:
        raise ValueError(f"Supplier lanes reference SKU/location pairs absent from demand: {sorted(extra_lanes)[:10]}.")

    supplier_caps = lanes.groupby("supplier_id")["supplier_capacity_per_period"].first().to_dict()
    keys_list = list(zip(d["sku"], d["location"]))
    demand_records = d.set_index(keys).to_dict(orient="index")
    eligible = []
    for row in lanes.to_dict("records"):
        pair = (row["sku"], row["location"])
        if float(row["lead_time_periods"]) <= float(demand_records[pair]["delivery_window_periods"]):
            eligible.append(row)
    n_lane = len(eligible)
    n_pair = len(keys_list)
    q_start = 0
    y_start = n_lane
    inventory_start = 2 * n_lane
    unmet_start = inventory_start + n_pair
    n_variables = unmet_start + n_pair
    if n_variables == 0:
        raise ValueError("There are no feasible decision variables for this scenario.")

    objective = np.zeros(n_variables, dtype=float)
    lower = np.zeros(n_variables, dtype=float)
    upper = np.full(n_variables, np.inf, dtype=float)
    integrality = np.zeros(n_variables, dtype=int)
    for index, lane in enumerate(eligible):
        multiple = float(lane["order_multiple"])
        cap = float(lane["supplier_capacity_per_period"])
        packs_upper = math.floor(cap / multiple + 1e-9)
        objective[q_start + index] = float(lane["unit_cost"]) * multiple
        upper[q_start + index] = packs_upper
        upper[y_start + index] = 1.0
        integrality[q_start + index] = 1
        integrality[y_start + index] = 1
        min_packs = math.ceil(float(lane["minimum_order_quantity"]) / multiple - 1e-9)
        # q <= U*y and q >= ceil(MOQ/multiple)*y
    for index, row in enumerate(d.to_dict("records")):
        objective[inventory_start + index] = float(row["holding_cost_per_unit"])
        objective[unmet_start + index] = float(row["shortage_penalty_per_unit"])

    constraint_rows: list[dict[int, float]] = []
    lower_bounds: list[float] = []
    upper_bounds: list[float] = []
    labels: list[str] = []

    def add_constraint(coefficients: Mapping[int, float], lower_value: float, upper_value: float, label: str) -> None:
        constraint_rows.append({int(k): float(v) for k, v in coefficients.items() if abs(float(v)) > 1e-12})
        lower_bounds.append(float(lower_value))
        upper_bounds.append(float(upper_value))
        labels.append(label)

    for lane_index, lane in enumerate(eligible):
        multiple = float(lane["order_multiple"])
        packs_upper = math.floor(float(lane["supplier_capacity_per_period"]) / multiple + 1e-9)
        min_packs = math.ceil(float(lane["minimum_order_quantity"]) / multiple - 1e-9)
        add_constraint(
            {q_start + lane_index: 1, y_start + lane_index: -packs_upper},
            -np.inf, 0, f"lane_upper:{lane['sku']}:{lane['location']}:{lane['supplier_id']}",
        )
        add_constraint(
            {q_start + lane_index: 1, y_start + lane_index: -min_packs},
            0, np.inf, f"lane_minimum:{lane['sku']}:{lane['location']}:{lane['supplier_id']}",
        )

    for pair_index, pair in enumerate(keys_list):
        row = demand_records[pair]
        coefficients = {
            inventory_start + pair_index: 1.0,
            unmet_start + pair_index: -1.0,
        }
        for lane_index, lane in enumerate(eligible):
            if (lane["sku"], lane["location"]) == pair:
                coefficients[q_start + lane_index] = -float(lane["order_multiple"])
        rhs = float(row["initial_inventory"]) - float(row["demand_qty"])
        add_constraint(coefficients, rhs, rhs, f"balance:{pair[0]}:{pair[1]}")
        service = float(row["service_level"])
        add_constraint(
            {unmet_start + pair_index: 1.0},
            -np.inf,
            (1.0 - service) * float(row["demand_qty"]),
            f"service:{pair[0]}:{pair[1]}",
        )

    for supplier, cap in supplier_caps.items():
        coefficients = {}
        for lane_index, lane in enumerate(eligible):
            if lane["supplier_id"] == supplier:
                coefficients[q_start + lane_index] = float(lane["order_multiple"])
        if coefficients:
            add_constraint(coefficients, -np.inf, float(cap), f"supplier_capacity:{supplier}")

    if "storage_capacity_units" in d.columns:
        for location, group in d.groupby("location", sort=True):
            caps = group["storage_capacity_units"].dropna().unique()
            if len(caps) > 1:
                raise ValueError(f"Storage capacity must be consistent for location {location}.")
            if len(caps) == 1:
                coefficients = {
                    inventory_start + keys_list.index((row["sku"], row["location"])): 1.0
                    for row in group.to_dict("records")
                }
                add_constraint(coefficients, -np.inf, float(caps[0]), f"storage_capacity:{location}")

    if budget is not None:
        coefficients = {
            q_start + index: float(lane["unit_cost"]) * float(lane["order_multiple"])
            for index, lane in enumerate(eligible)
        }
        add_constraint(coefficients, -np.inf, float(budget), "budget")

    row_idx, col_idx, data_values = [], [], []
    for row_number, coefficients in enumerate(constraint_rows):
        for column, value in coefficients.items():
            row_idx.append(row_number)
            col_idx.append(column)
            data_values.append(value)
    matrix = coo_matrix(
        (data_values, (row_idx, col_idx)),
        shape=(len(constraint_rows), n_variables),
    ).tocsc()
    constraints = LinearConstraint(matrix, np.asarray(lower_bounds), np.asarray(upper_bounds))
    result = milp(
        c=objective,
        integrality=integrality,
        bounds=Bounds(lower, upper),
        constraints=constraints,
        options={"time_limit": float(time_limit_seconds)},
    )
    if result.status != 0 or result.x is None:
        return {
            "status": "NOT_OPTIMAL",
            "solver_status": int(result.status),
            "solver_message": str(result.message),
            "scenario_id": str(scenario_id),
            "recommended_decisions": False,
            "feasibility_checks": [
                {"check": "solver_optimality", "status": "FAILED", "detail": str(result.message)}
            ],
        }

    solution = result.x
    order_rows = []
    for index, lane in enumerate(eligible):
        packs = int(round(solution[q_start + index]))
        if packs <= 0:
            continue
        units = packs * float(lane["order_multiple"])
        order_rows.append({
            "sku": lane["sku"],
            "location": lane["location"],
            "supplier_id": lane["supplier_id"],
            "unit": lane["unit"],
            "order_packs": packs,
            "order_multiple": float(lane["order_multiple"]),
            "order_quantity": units,
            "lead_time_periods": int(lane["lead_time_periods"]),
            "unit_cost": float(lane["unit_cost"]),
            "purchase_cost": units * float(lane["unit_cost"]),
            "minimum_order_quantity": float(lane["minimum_order_quantity"]),
            "supplier_capacity_per_period": float(lane["supplier_capacity_per_period"]),
            "delivery_window_periods": float(demand_records[(lane["sku"], lane["location"])]["delivery_window_periods"]),
        })
    inventory_rows = []
    for index, pair in enumerate(keys_list):
        row = demand_records[pair]
        orders = [
            order["order_quantity"] for order in order_rows
            if order["sku"] == pair[0] and order["location"] == pair[1]
        ]
        ending = float(solution[inventory_start + index])
        unmet = float(solution[unmet_start + index])
        fulfilled = max(0.0, float(row["demand_qty"]) - unmet)
        inventory_rows.append({
            "sku": pair[0],
            "location": pair[1],
            "initial_inventory": float(row["initial_inventory"]),
            "demand_qty": float(row["demand_qty"]),
            "order_qty": float(sum(orders)),
            "fulfilled_qty": fulfilled,
            "unmet_qty": unmet,
            "ending_inventory": ending,
            "realised_service_level": fulfilled / float(row["demand_qty"]) if float(row["demand_qty"]) else 1.0,
            "service_level_required": float(row["service_level"]),
        })
    order_plan = pd.DataFrame(order_rows)
    inventory_plan = pd.DataFrame(inventory_rows)
    for column in ("sku", "location"):
        if not inventory_plan.empty:
            inventory_plan[column] = pd.Series(
                [str(row[column]) for row in inventory_rows], dtype=object
            )
    for column in ("sku", "location", "supplier_id", "unit"):
        if not order_plan.empty:
            order_plan[column] = pd.Series(
                [str(row[column]) for row in order_rows], dtype=object
            )
    purchase_cost = float(order_plan["purchase_cost"].sum()) if not order_plan.empty else 0.0
    holding_cost = float(sum(
        inventory_plan.loc[index, "ending_inventory"] * float(demand_records[pair]["holding_cost_per_unit"])
        for index, pair in enumerate(keys_list)
    ))
    shortage_cost = float(sum(
        inventory_plan.loc[index, "unmet_qty"] * float(demand_records[pair]["shortage_penalty_per_unit"])
        for index, pair in enumerate(keys_list)
    ))
    total_cost = purchase_cost + holding_cost + shortage_cost
    total_demand = float(d["demand_qty"].sum())
    total_fulfilled = float(inventory_plan["fulfilled_qty"].sum())
    service_level = total_fulfilled / total_demand if total_demand else 1.0

    checks = []
    for supplier, cap in supplier_caps.items():
        used = float(order_plan.loc[order_plan["supplier_id"] == supplier, "order_quantity"].sum()) if not order_plan.empty else 0.0
        checks.append({
            "check": f"supplier_capacity:{supplier}",
            "status": "PASSED" if used <= float(cap) + 1e-6 else "FAILED",
            "used": used, "capacity": float(cap),
        })
    if budget is not None:
        checks.append({
            "check": "budget",
            "status": "PASSED" if purchase_cost <= float(budget) + 1e-6 else "FAILED",
            "purchase_cost": purchase_cost, "budget": float(budget),
        })
    if "storage_capacity_units" in d.columns:
        for location, group in d.groupby("location", sort=True):
            caps = group["storage_capacity_units"].dropna().unique()
            if len(caps) == 1:
                used = float(inventory_plan.loc[inventory_plan["location"] == location, "ending_inventory"].sum())
                checks.append({
                    "check": f"storage_capacity:{location}",
                    "status": "PASSED" if used <= float(caps[0]) + 1e-6 else "FAILED",
                    "used": used, "capacity": float(caps[0]),
                })
    checks.append({
        "check": "service_level",
        "status": "PASSED" if (inventory_plan["realised_service_level"] + 1e-6 >= inventory_plan["service_level_required"]).all() else "FAILED",
        "overall_service_level": service_level,
    })
    balance_residuals = (
        inventory_plan["ending_inventory"]
        - (
            inventory_plan["initial_inventory"]
            + inventory_plan["order_qty"]
            - inventory_plan["demand_qty"]
            + inventory_plan["unmet_qty"]
        )
    ).abs()
    checks.append({
        "check": "inventory_balance",
        "status": "PASSED" if (balance_residuals <= 1e-6).all() else "FAILED",
        "maximum_absolute_residual": float(balance_residuals.max()) if len(balance_residuals) else 0.0,
    })
    if not order_plan.empty:
        multiple_ok = np.allclose(
            order_plan["order_quantity"] / order_plan["order_multiple"],
            np.round(order_plan["order_quantity"] / order_plan["order_multiple"]),
            atol=1e-6,
        )
        min_ok = bool((order_plan["order_quantity"] + 1e-6 >= order_plan["minimum_order_quantity"]).all())
        lead_ok = bool((order_plan["lead_time_periods"] <= order_plan["delivery_window_periods"]).all())
    else:
        multiple_ok = min_ok = lead_ok = True
    checks.extend([
        {"check": "order_multiples", "status": "PASSED" if multiple_ok else "FAILED"},
        {"check": "minimum_order_quantities", "status": "PASSED" if min_ok else "FAILED"},
        {"check": "supplier_lead_time_window", "status": "PASSED" if lead_ok else "FAILED"},
    ])
    checks.append({
        "check": "solver_optimality",
        "status": "PASSED" if result.status == 0 else "FAILED",
        "solver_message": str(result.message),
    })
    baseline_fulfilled = float(sum(
        min(float(row["initial_inventory"]), float(row["demand_qty"]))
        for row in demand_records.values()
    ))
    baseline_service = baseline_fulfilled / total_demand if total_demand else 1.0
    baseline_cost = float(sum(
        max(0.0, float(row["initial_inventory"]) - float(row["demand_qty"])) * float(row["holding_cost_per_unit"])
        + max(0.0, float(row["demand_qty"]) - float(row["initial_inventory"])) * float(row["shortage_penalty_per_unit"])
        for row in demand_records.values()
    ))
    feasible = all(item["status"] == "PASSED" for item in checks)
    return {
        "status": "OPTIMAL" if feasible else "OPTIMAL_WITH_FEASIBILITY_FAILURE",
        "solver_status": int(result.status),
        "solver_message": str(result.message),
        "scenario_id": str(scenario_id),
        "cost_currency": scenario_currency,
        "quantity_unit": quantity_unit,
        "recommended_decisions": bool(feasible),
        "objective_value": float(result.fun),
        "cost_components": {
            "purchase_cost": purchase_cost,
            "holding_cost": holding_cost,
            "shortage_penalty": shortage_cost,
            "total_cost": total_cost,
        },
        "baseline": {
            "unfulfilled_qty_no_order": total_demand - baseline_fulfilled,
            "service_level_no_order": baseline_service,
            "holding_and_shortage_cost_no_order": baseline_cost,
        },
        "optimized": {
            "unfulfilled_qty": total_demand - total_fulfilled,
            "service_level": service_level,
            "total_cost": total_cost,
        },
        "orders": order_plan,
        "inventory_plan": inventory_plan,
        "feasibility_checks": checks,
        "decision_variables": {
            "order_packs": "Integer supplier-order multiples by SKU/location/supplier",
            "supplier_selected": "Binary activation implied by MOQ/link constraints",
            "ending_inventory": "Non-negative continuous closing inventory",
            "unmet_demand": "Non-negative continuous unmet demand constrained by service level",
        },
        "constraints": [
            "SKU/location inventory balance",
            "supplier capacity per replenishment cycle",
            "minimum order quantity and order multiple",
            "location storage capacity where supplied",
            "total purchase budget where supplied",
            "per-SKU/location service level",
            "supplier lead time must fit the user-entered delivery window",
        ],
        "assumptions_and_limitations": [
            "Single replenishment decision cycle; it is not a multi-period time-phased network model.",
            "Supplier unit cost is treated as a landed comparable cost in one currency per unit for each SKU lane.",
            "Transfers between locations, transport-routing costs, supplier disruption, stochastic demand and expiry constraints are not modelled.",
            "Demand scenarios are solved separately and are not probabilistically weighted.",
            "The optimizer uses only supplied costs, capacities, demand, lead times, service targets and initial stock.",
        ],
    }



def optimize_multi_period_network(
    demand: pd.DataFrame,
    supplier_lanes: pd.DataFrame,
    *,
    scenario_id: str,
    total_budget: float | None = None,
    time_limit_seconds: float = 15.0,
) -> dict[str, Any]:
    """Time-phased MILP for multiple SKUs, locations, suppliers and demand periods.

    Periods are positive integers and the demand table must be a complete SKU /
    location / period panel for the chosen scenario. Each pair's initial stock,
    service target and cost parameters must be constant across its periods.
    Supplier orders use integer multiples, arrive after the declared lead time,
    and consume supplier capacity in the order period.
    """
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import coo_matrix

    demand_required = [
        "sku", "location", "period", "scenario_id", "cost_currency", "unit", "demand_qty",
        "initial_inventory", "holding_cost_per_unit",
        "shortage_penalty_per_unit", "service_level",
    ]
    lane_required = [
        "sku", "location", "supplier_id", "unit", "currency", "unit_cost",
        "lead_time_periods", "supplier_capacity_per_period",
        "minimum_order_quantity", "order_multiple",
    ]
    _required(demand, demand_required, "Multi-period demand")
    _required(supplier_lanes, lane_required, "Multi-period supplier lanes")
    if time_limit_seconds <= 0 or not math.isfinite(float(time_limit_seconds)):
        raise ValueError("Solver time limit must be finite and positive.")
    if total_budget is not None and (
        not math.isfinite(float(total_budget)) or float(total_budget) < 0
    ):
        raise ValueError("Total budget must be finite and non-negative.")

    d = demand.loc[demand["scenario_id"].astype(str) == str(scenario_id)].copy()
    if d.empty:
        raise ValueError(f"Demand scenario {scenario_id!r} has no records.")
    d["cost_currency"] = d["cost_currency"].astype(str).str.strip().str.upper()
    if d["cost_currency"].eq("").any() or d["cost_currency"].eq("NAN").any():
        raise ValueError("Demand cost_currency must be supplied on every selected scenario row.")
    demand_currencies = sorted(d["cost_currency"].unique().tolist())
    if len(demand_currencies) != 1:
        raise ValueError("All holding and shortage costs in a scenario must use one common currency.")
    scenario_currency = demand_currencies[0]
    d["unit"] = d["unit"].astype(str).str.strip()
    if d["unit"].eq("").any() or d["unit"].eq("NAN").any() or d["unit"].nunique() != 1:
        raise ValueError("All selected SKUs must use one explicit quantity unit for shared network capacity.")
    quantity_unit = str(d["unit"].iloc[0])
    for column in ("sku", "location"):
        d[column] = d[column].astype(str).str.strip()
        if d[column].eq("").any():
            raise ValueError(f"Demand {column} contains blanks.")
    d["period"] = pd.to_numeric(d["period"], errors="coerce")
    if d["period"].isna().any() or (d["period"] < 1).any() or (d["period"] % 1 != 0).any():
        raise ValueError("Demand period must contain positive whole numbers.")
    d["period"] = d["period"].astype(int)
    pair_keys = ["sku", "location"]
    if d.duplicated(pair_keys + ["period"]).any():
        raise ValueError("Demand has duplicate SKU/location/period records.")
    numeric_fields = [
        "demand_qty", "initial_inventory", "holding_cost_per_unit",
        "shortage_penalty_per_unit",
    ]
    for column in numeric_fields:
        d[column] = _number(d[column], column)
    d["service_level"] = pd.to_numeric(d["service_level"], errors="coerce")
    if d["service_level"].isna().any() or not np.isfinite(d["service_level"].to_numpy(dtype=float)).all():
        raise ValueError("service_level must be finite.")
    if ((d["service_level"] < 0.5) | (d["service_level"] > 1.0)).any():
        raise ValueError("service_level must be between 0.50 and 1.00.")

    periods = sorted(d["period"].unique().tolist())
    if periods != list(range(periods[0], periods[-1] + 1)):
        raise ValueError("Selected scenario periods must be contiguous whole numbers.")
    pair_list = sorted(set(zip(d["sku"], d["location"])))
    expected_periods = set(periods)
    for pair in pair_list:
        group = d.loc[(d["sku"] == pair[0]) & (d["location"] == pair[1])]
        if set(group["period"]) != expected_periods:
            raise ValueError(
                f"Demand for SKU/location {pair} must include every period. "
                "Enter an explicit zero for periods with no demand."
            )
        for column in ("initial_inventory", "holding_cost_per_unit", "shortage_penalty_per_unit", "service_level"):
            if group[column].nunique(dropna=False) != 1:
                raise ValueError(f"{column} must remain consistent within SKU/location {pair}.")

    if "storage_capacity_units" in d.columns:
        d["storage_capacity_units"] = pd.to_numeric(d["storage_capacity_units"], errors="coerce")
        supplied_storage = d["storage_capacity_units"].dropna()
        if len(supplied_storage) and (
            not np.isfinite(supplied_storage.to_numpy(dtype=float)).all()
            or (supplied_storage < 0).any()
        ):
            raise ValueError("storage_capacity_units must be finite and non-negative.")
        for location, group in d.groupby("location", sort=True):
            values = group["storage_capacity_units"].dropna().unique()
            if len(values) > 1:
                raise ValueError(f"Storage capacity must be consistent across all SKU/period records for location {location}.")

    lanes = supplier_lanes.copy()
    for column in ("sku", "location", "supplier_id"):
        lanes[column] = lanes[column].astype(str).str.strip()
        if lanes[column].eq("").any():
            raise ValueError(f"Supplier lane {column} contains blanks.")
    lanes["currency"] = lanes["currency"].astype(str).str.strip().str.upper()
    if lanes["currency"].eq("").any() or lanes["currency"].eq("NAN").any():
        raise ValueError("Supplier lane currency must be supplied for every lane.")
    lane_currencies = sorted(lanes["currency"].unique().tolist())
    if len(lane_currencies) != 1 or lane_currencies[0] != scenario_currency:
        raise ValueError(
            "Supplier unit costs, holding/shortage costs and the scenario must use the same single currency. "
            f"Demand currency={scenario_currency}; supplier lane currencies={lane_currencies}."
        )
    lanes["unit"] = lanes["unit"].astype(str).str.strip()
    if lanes["unit"].eq("").any() or lanes["unit"].eq("NAN").any() or set(lanes["unit"]) != {quantity_unit}:
        raise ValueError("Supplier lanes and selected demand must use the same explicit quantity unit.")
    if lanes.duplicated(["sku", "location", "supplier_id"]).any():
        raise ValueError("Each SKU/location/supplier lane must be unique.")
    for column in ("unit_cost", "lead_time_periods", "supplier_capacity_per_period", "minimum_order_quantity", "order_multiple"):
        lanes[column] = _number(lanes[column], column)
    if (lanes["supplier_capacity_per_period"] <= 0).any():
        raise ValueError("Supplier capacity per period must be positive.")
    if (lanes["order_multiple"] <= 0).any():
        raise ValueError("Order multiple must be positive.")
    if (lanes["lead_time_periods"] % 1 != 0).any():
        raise ValueError("Supplier lead times must be whole periods.")
    if lanes.groupby("supplier_id")["supplier_capacity_per_period"].nunique().gt(1).any():
        raise ValueError("Supplier capacity must be consistent across SKU/location lanes for each supplier.")

    demand_pairs = set(pair_list)
    lane_pairs = set(zip(lanes["sku"], lanes["location"]))
    if lane_pairs - demand_pairs:
        raise ValueError(f"Supplier lanes reference absent SKU/location pairs: {sorted(lane_pairs - demand_pairs)[:10]}.")

    last_period = int(periods[-1])
    pair_count = len(pair_list)
    period_count = len(periods)
    demand_index = {
        (str(row["sku"]), str(row["location"]), int(row["period"])): row
        for row in d.to_dict("records")
    }
    pair_index = {pair: index for index, pair in enumerate(pair_list)}
    time_index = {period: index for index, period in enumerate(periods)}

    # Decision lanes are lane-period combinations whose receipt arrives inside the horizon.
    decision_lanes = []
    for lane in lanes.to_dict("records"):
        lead = int(lane["lead_time_periods"])
        for order_period in periods:
            arrival_period = int(order_period) + lead
            if arrival_period <= last_period:
                decision_lanes.append({
                    **lane,
                    "order_period": int(order_period),
                    "arrival_period": arrival_period,
                })

    n_orders = len(decision_lanes)
    y_start = n_orders
    n_binary = n_orders
    inventory_start = n_orders + n_binary
    n_pair_periods = pair_count * period_count
    unmet_start = inventory_start + n_pair_periods
    n_variables = unmet_start + n_pair_periods
    if n_variables == 0:
        raise ValueError("No model decision variables could be created.")

    def inventory_var(pair: tuple[str, str], period: int) -> int:
        return inventory_start + pair_index[pair] * period_count + time_index[period]

    def unmet_var(pair: tuple[str, str], period: int) -> int:
        return unmet_start + pair_index[pair] * period_count + time_index[period]

    objective = np.zeros(n_variables, dtype=float)
    lower = np.zeros(n_variables, dtype=float)
    upper = np.full(n_variables, np.inf, dtype=float)
    integrality = np.zeros(n_variables, dtype=int)
    for index, lane in enumerate(decision_lanes):
        multiple = float(lane["order_multiple"])
        capacity = float(lane["supplier_capacity_per_period"])
        upper[index] = math.floor(capacity / multiple + 1e-9)
        upper[y_start + index] = 1.0
        integrality[index] = 1
        integrality[y_start + index] = 1
        objective[index] = float(lane["unit_cost"]) * multiple
    for pair in pair_list:
        for period in periods:
            row = demand_index[(pair[0], pair[1], period)]
            i_var = inventory_var(pair, period)
            u_var = unmet_var(pair, period)
            objective[i_var] = float(row["holding_cost_per_unit"])
            objective[u_var] = float(row["shortage_penalty_per_unit"])

    constraint_rows: list[dict[int, float]] = []
    constraint_lbs: list[float] = []
    constraint_ubs: list[float] = []
    constraint_names: list[str] = []

    def add(coefficients: Mapping[int, float], lb: float, ub: float, label: str) -> None:
        constraint_rows.append({int(k): float(v) for k, v in coefficients.items() if abs(float(v)) > 1e-12})
        constraint_lbs.append(float(lb))
        constraint_ubs.append(float(ub))
        constraint_names.append(label)

    # Order activation, MOQ and pack multiple constraints.
    for index, lane in enumerate(decision_lanes):
        multiple = float(lane["order_multiple"])
        cap_packs = math.floor(float(lane["supplier_capacity_per_period"]) / multiple + 1e-9)
        minimum_packs = math.ceil(float(lane["minimum_order_quantity"]) / multiple - 1e-9)
        add({index: 1.0, y_start + index: -float(cap_packs)}, -np.inf, 0.0, f"order_upper:{index}")
        add({index: 1.0, y_start + index: -float(minimum_packs)}, 0.0, np.inf, f"order_moq:{index}")

    # SKU/location/period stock-flow balance: closing = opening + arrivals - demand + unmet.
    for pair in pair_list:
        for position, period in enumerate(periods):
            row = demand_index[(pair[0], pair[1], period)]
            coefficients: dict[int, float] = {
                inventory_var(pair, period): 1.0,
                unmet_var(pair, period): -1.0,
            }
            for order_index, lane in enumerate(decision_lanes):
                if (
                    lane["sku"] == pair[0]
                    and lane["location"] == pair[1]
                    and lane["arrival_period"] == period
                ):
                    coefficients[order_index] = -float(lane["order_multiple"])
            if position == 0:
                rhs = float(row["initial_inventory"]) - float(row["demand_qty"])
            else:
                previous_period = periods[position - 1]
                coefficients[inventory_var(pair, previous_period)] = -1.0
                rhs = -float(row["demand_qty"])
            add(coefficients, rhs, rhs, f"balance:{pair[0]}:{pair[1]}:{period}")

        pair_rows = [demand_index[(pair[0], pair[1], period)] for period in periods]
        total_demand = float(sum(float(row["demand_qty"]) for row in pair_rows))
        service = float(pair_rows[0]["service_level"])
        unmet_coefficients = {
            unmet_var(pair, period): 1.0
            for period in periods
        }
        add(
            unmet_coefficients,
            -np.inf,
            (1.0 - service) * total_demand,
            f"service:{pair[0]}:{pair[1]}",
        )

    # Supplier capacity applies to all of that supplier's orders placed in the same period.
    suppliers = sorted(lanes["supplier_id"].unique().tolist())
    for supplier in suppliers:
        cap = float(lanes.loc[lanes["supplier_id"] == supplier, "supplier_capacity_per_period"].iloc[0])
        for period in periods:
            coefficients = {
                index: float(lane["order_multiple"])
                for index, lane in enumerate(decision_lanes)
                if lane["supplier_id"] == supplier and lane["order_period"] == period
            }
            if coefficients:
                add(coefficients, -np.inf, cap, f"supplier_capacity:{supplier}:{period}")

    # Location storage capacity is checked on closing on-hand stock for every period.
    if "storage_capacity_units" in d.columns:
        for location, group in d.groupby("location", sort=True):
            capacities = group["storage_capacity_units"].dropna().unique()
            if len(capacities) == 1:
                capacity = float(capacities[0])
                for period in periods:
                    coefficients = {
                        inventory_var((str(row["sku"]), str(location)), period): 1.0
                        for row in group.drop_duplicates("sku").to_dict("records")
                    }
                    add(coefficients, -np.inf, capacity, f"storage_capacity:{location}:{period}")

    if total_budget is not None:
        coefficients = {
            index: float(lane["unit_cost"]) * float(lane["order_multiple"])
            for index, lane in enumerate(decision_lanes)
        }
        add(coefficients, -np.inf, float(total_budget), "total_budget")

    row_idx, col_idx, values = [], [], []
    for row_number, coefficients in enumerate(constraint_rows):
        for column, value in coefficients.items():
            row_idx.append(row_number)
            col_idx.append(column)
            values.append(value)
    matrix = coo_matrix(
        (values, (row_idx, col_idx)),
        shape=(len(constraint_rows), n_variables),
    ).tocsc()
    solver = milp(
        c=objective,
        integrality=integrality,
        bounds=Bounds(lower, upper),
        constraints=LinearConstraint(
            matrix,
            np.asarray(constraint_lbs, dtype=float),
            np.asarray(constraint_ubs, dtype=float),
        ),
        options={"time_limit": float(time_limit_seconds)},
    )
    if solver.status != 0 or solver.x is None:
        return {
            "status": "NOT_OPTIMAL",
            "solver_status": int(solver.status),
            "solver_message": str(solver.message),
            "scenario_id": str(scenario_id),
            "recommended_decisions": False,
            "feasibility_checks": [{
                "check": "solver_optimality",
                "status": "FAILED",
                "detail": str(solver.message),
            }],
        }

    solution = solver.x
    orders = []
    for index, lane in enumerate(decision_lanes):
        packs = int(round(solution[index]))
        if packs <= 0:
            continue
        quantity = packs * float(lane["order_multiple"])
        orders.append({
            "sku": lane["sku"],
            "location": lane["location"],
            "supplier_id": lane["supplier_id"],
            "unit": lane["unit"],
            "currency": lane["currency"],
            "order_period": int(lane["order_period"]),
            "arrival_period": int(lane["arrival_period"]),
            "lead_time_periods": int(lane["lead_time_periods"]),
            "order_packs": packs,
            "order_multiple": float(lane["order_multiple"]),
            "order_quantity": quantity,
            "minimum_order_quantity": float(lane["minimum_order_quantity"]),
            "unit_cost": float(lane["unit_cost"]),
            "purchase_cost": quantity * float(lane["unit_cost"]),
            "supplier_capacity_per_period": float(lane["supplier_capacity_per_period"]),
        })
    order_frame = pd.DataFrame(
        orders,
        columns=[
            "sku", "location", "supplier_id", "unit", "currency", "order_period", "arrival_period",
            "lead_time_periods", "order_packs", "order_multiple",
            "order_quantity", "minimum_order_quantity", "unit_cost",
            "purchase_cost", "supplier_capacity_per_period",
        ],
    )
    for column in ("sku", "location", "supplier_id", "unit", "currency"):
        order_frame[column] = pd.Series(
            [str(row[column]) for row in orders], dtype=object
        )
    inventory_rows = []
    for pair in pair_list:
        opening = float(demand_index[(pair[0], pair[1], periods[0])]["initial_inventory"])
        total_demand_pair = 0.0
        total_fulfilled_pair = 0.0
        for period in periods:
            row = demand_index[(pair[0], pair[1], period)]
            arrivals = float(sum(
                order["order_quantity"]
                for order in orders
                if order["sku"] == pair[0]
                and order["location"] == pair[1]
                and order["arrival_period"] == period
            ))
            demand_qty = float(row["demand_qty"])
            ending = float(solution[inventory_var(pair, period)])
            unmet = float(solution[unmet_var(pair, period)])
            fulfilled = max(0.0, demand_qty - unmet)
            inventory_rows.append({
                "sku": pair[0],
                "location": pair[1],
                "period": period,
                "opening_inventory": opening,
                "arrivals": arrivals,
                "demand_qty": demand_qty,
                "fulfilled_qty": fulfilled,
                "unmet_qty": unmet,
                "ending_inventory": ending,
                "service_level": fulfilled / demand_qty if demand_qty else 1.0,
                "service_level_target": float(row["service_level"]),
            })
            opening = ending
            total_demand_pair += demand_qty
            total_fulfilled_pair += fulfilled
    inventory_frame = pd.DataFrame(inventory_rows)
    for column in ("sku", "location"):
        inventory_frame[column] = pd.Series(
            [str(row[column]) for row in inventory_rows], dtype=object
        )

    purchase_cost = float(order_frame["purchase_cost"].sum()) if not order_frame.empty else 0.0
    holding_cost = float(sum(
        inventory_frame.iloc[index]["ending_inventory"]
        * float(demand_index[(inventory_frame.iloc[index]["sku"], inventory_frame.iloc[index]["location"], int(inventory_frame.iloc[index]["period"]))]["holding_cost_per_unit"])
        for index in range(len(inventory_frame))
    ))
    shortage_cost = float(sum(
        inventory_frame.iloc[index]["unmet_qty"]
        * float(demand_index[(inventory_frame.iloc[index]["sku"], inventory_frame.iloc[index]["location"], int(inventory_frame.iloc[index]["period"]))]["shortage_penalty_per_unit"])
        for index in range(len(inventory_frame))
    ))
    total_cost = purchase_cost + holding_cost + shortage_cost
    total_demand_all = float(d["demand_qty"].sum())
    total_fulfilled_all = float(inventory_frame["fulfilled_qty"].sum())
    service_all = total_fulfilled_all / total_demand_all if total_demand_all else 1.0

    baseline_inventory: dict[tuple[str, str], float] = {}
    baseline_fulfilled = 0.0
    baseline_holding = 0.0
    baseline_shortage = 0.0
    for pair in pair_list:
        stock = float(demand_index[(pair[0], pair[1], periods[0])]["initial_inventory"])
        for period in periods:
            row = demand_index[(pair[0], pair[1], period)]
            demand_qty = float(row["demand_qty"])
            fulfilled = min(stock, demand_qty)
            unmet = demand_qty - fulfilled
            stock = stock - fulfilled
            baseline_fulfilled += fulfilled
            baseline_holding += stock * float(row["holding_cost_per_unit"])
            baseline_shortage += unmet * float(row["shortage_penalty_per_unit"])
        baseline_inventory[pair] = stock
    baseline_service = baseline_fulfilled / total_demand_all if total_demand_all else 1.0
    baseline_cost = baseline_holding + baseline_shortage

    checks: list[dict[str, Any]] = []
    if not order_frame.empty:
        for supplier in suppliers:
            for period in periods:
                used = float(order_frame.loc[
                    (order_frame["supplier_id"] == supplier)
                    & (order_frame["order_period"] == period),
                    "order_quantity",
                ].sum())
                cap = float(lanes.loc[lanes["supplier_id"] == supplier, "supplier_capacity_per_period"].iloc[0])
                checks.append({
                    "check": f"supplier_capacity:{supplier}:{period}",
                    "status": "PASSED" if used <= cap + 1e-6 else "FAILED",
                    "used": used, "capacity": cap,
                })
        multiples_ok = np.allclose(
            order_frame["order_quantity"] / order_frame["order_multiple"],
            np.round(order_frame["order_quantity"] / order_frame["order_multiple"]),
            atol=1e-6,
        )
        checks.append({"check": "order_multiples", "status": "PASSED" if multiples_ok else "FAILED"})
        checks.append({
            "check": "minimum_order_quantities",
            "status": "PASSED" if (order_frame["order_quantity"] + 1e-6 >= order_frame["minimum_order_quantity"]).all() else "FAILED",
        })
        checks.append({
            "check": "lead_time_arrivals",
            "status": "PASSED" if (order_frame["arrival_period"] == order_frame["order_period"] + order_frame["lead_time_periods"]).all() else "FAILED",
        })
    else:
        checks.append({"check": "supplier_capacity", "status": "PASSED", "detail": "No supplier order decisions were made."})

    residuals = []
    for pair in pair_list:
        previous = float(demand_index[(pair[0], pair[1], periods[0])]["initial_inventory"])
        for period in periods:
            row = demand_index[(pair[0], pair[1], period)]
            inv = inventory_frame.loc[
                (inventory_frame["sku"] == pair[0])
                & (inventory_frame["location"] == pair[1])
                & (inventory_frame["period"] == period)
            ].iloc[0]
            expected_end = (
                previous + float(inv["arrivals"]) - float(row["demand_qty"]) + float(inv["unmet_qty"])
            )
            residuals.append(abs(float(inv["ending_inventory"]) - expected_end))
            previous = float(inv["ending_inventory"])
    max_residual = max(residuals) if residuals else 0.0
    checks.append({
        "check": "inventory_balance",
        "status": "PASSED" if max_residual <= 1e-6 else "FAILED",
        "maximum_absolute_residual": float(max_residual),
    })

    service_failures = []
    for pair in pair_list:
        group = inventory_frame.loc[
            (inventory_frame["sku"] == pair[0]) & (inventory_frame["location"] == pair[1])
        ]
        demand_pair = float(group["demand_qty"].sum())
        fulfilled_pair = float(group["fulfilled_qty"].sum())
        target = float(demand_index[(pair[0], pair[1], periods[0])]["service_level"])
        realised = fulfilled_pair / demand_pair if demand_pair else 1.0
        if realised + 1e-6 < target:
            service_failures.append({"sku": pair[0], "location": pair[1], "realised": realised, "required": target})
    checks.append({
        "check": "per_sku_location_service",
        "status": "FAILED" if service_failures else "PASSED",
        "failures": service_failures,
    })

    if total_budget is not None:
        checks.append({
            "check": "total_budget",
            "status": "PASSED" if purchase_cost <= float(total_budget) + 1e-6 else "FAILED",
            "purchase_cost": purchase_cost,
            "budget": float(total_budget),
        })
    if "storage_capacity_units" in d.columns:
        for location, group in d.groupby("location", sort=True):
            capacities = group["storage_capacity_units"].dropna().unique()
            if len(capacities) == 1:
                for period in periods:
                    used = float(inventory_frame.loc[
                        (inventory_frame["location"] == location)
                        & (inventory_frame["period"] == period),
                        "ending_inventory",
                    ].sum())
                    checks.append({
                        "check": f"storage_capacity:{location}:{period}",
                        "status": "PASSED" if used <= float(capacities[0]) + 1e-6 else "FAILED",
                        "used": used, "capacity": float(capacities[0]),
                    })
    feasible = all(item["status"] == "PASSED" for item in checks)
    return {
        "status": "OPTIMAL" if feasible else "OPTIMAL_WITH_FEASIBILITY_FAILURE",
        "solver_status": int(solver.status),
        "solver_message": str(solver.message),
        "scenario_id": str(scenario_id),
        "cost_currency": scenario_currency,
        "quantity_unit": quantity_unit,
        "periods": periods,
        "recommended_decisions": bool(feasible),
        "objective_value": float(solver.fun),
        "cost_components": {
            "purchase_cost": purchase_cost,
            "holding_cost": holding_cost,
            "shortage_penalty": shortage_cost,
            "total_cost": total_cost,
        },
        "baseline": {
            "unfulfilled_qty_no_order": total_demand_all - baseline_fulfilled,
            "service_level_no_order": baseline_service,
            "holding_and_shortage_cost_no_order": baseline_cost,
        },
        "optimized": {
            "unfulfilled_qty": total_demand_all - total_fulfilled_all,
            "service_level": service_all,
            "total_cost": total_cost,
        },
        "orders": order_frame,
        "inventory_plan": inventory_frame,
        "feasibility_checks": checks,
        "decision_variables": {
            "order_packs": "Integer order multiples by SKU/location/supplier/order period",
            "supplier_selected": "Binary order activation by supplier lane and order period",
            "ending_inventory": "Non-negative continuous closing inventory by SKU/location/period",
            "unmet_demand": "Non-negative continuous unmet demand by SKU/location/period",
        },
        "constraints": [
            "Period-by-period SKU/location inventory balance with supplier lead-time arrivals",
            "Supplier capacity in each order period across all SKUs and locations",
            "Minimum order quantity and order multiple per supplier lane and period",
            "Location storage capacity per period where supplied",
            "Total purchase budget where supplied",
            "Per-SKU/location service-level target across the demand horizon",
        ],
        "assumptions_and_limitations": [
            "All demand periods are explicitly present for every SKU/location; absent demand must be entered as zero, not silently inferred.",
            "One declared scenario is solved at a time; scenarios are not probabilistically weighted.",
            "Supplier unit cost is comparable within one declared currency per SKU lane; the optimiser does not perform FX conversion.",
            "Supplier capacity is a constant per-period capacity across the lanes supplied for that supplier.",
            "The model does not yet include transfer/transport routing, supplier disruption, stochastic demand, expiry-aware stock, or fixed order/setup costs.",
            "Calibrate inputs and compare model outputs with observed operations before implementing a decision.",
        ],
    }



def calculate_inventory_turnover(
    frame: pd.DataFrame,
    *,
    item_column: str = "item_id",
    location_column: str = "location",
    currency_column: str = "currency",
    opening_value_column: str = "beginning_inventory_value",
    closing_value_column: str = "ending_inventory_value",
    cogs_column: str = "cogs_value",
    period_days_column: str = "period_days",
    period_column: str = "period_id",
) -> dict[str, Any]:
    """Calculate inventory turnover using the arithmetic mean of opening/closing value.

    This uses user-supplied inventory values and COGS in the same currency. It
    does not infer COGS from sales, convert currencies, or claim a time-weighted
    average when only beginning/end balances are supplied.
    """
    required = [
        item_column, location_column, currency_column, period_column,
        opening_value_column, closing_value_column, cogs_column,
        period_days_column,
    ]
    _required(frame, required, "Inventory turnover")
    d = frame.copy()
    for column in (item_column, location_column, currency_column):
        d[column] = d[column].astype(str).str.strip()
        if d[column].eq("").any():
            raise ValueError(f"{column} contains blank values.")
    if d[period_column].isna().any() or d[period_column].astype(str).str.strip().eq("").any():
        raise ValueError("period_id contains missing values.")
    if d.duplicated([item_column, location_column, currency_column, period_column]).any():
        raise ValueError("Inventory turnover input contains duplicate item/location/currency/period rows.")
    for column in (opening_value_column, closing_value_column, cogs_column, period_days_column):
        d[column] = _number(d[column], column, allow_zero=True)
    if (d[period_days_column] <= 0).any():
        raise ValueError("period_days must be positive.")
    d["average_inventory_value"] = (
        d[opening_value_column] + d[closing_value_column]
    ) / 2.0
    d["inventory_turnover_ratio"] = np.where(
        d["average_inventory_value"] > 0,
        d[cogs_column] / d["average_inventory_value"],
        np.nan,
    )
    d["days_inventory_on_hand"] = np.where(
        d["inventory_turnover_ratio"] > 0,
        d[period_days_column] / d["inventory_turnover_ratio"],
        np.nan,
    )
    d["turnover_status"] = np.select(
        [
            d["average_inventory_value"].eq(0) & d[cogs_column].gt(0),
            d["average_inventory_value"].eq(0) & d[cogs_column].eq(0),
            d["inventory_turnover_ratio"].eq(0),
        ],
        [
            "UNDEFINED_ZERO_AVERAGE_INVENTORY",
            "UNDEFINED_ZERO_COGS_AND_INVENTORY",
            "ZERO_TURNOVER_NO_DOH",
        ],
        default="CALCULATED",
    )
    return {
        "status": "TURNOVER_CALCULATED_WITH_UNDEFINED_ROWS" if not d["turnover_status"].eq("CALCULATED").all() else "TURNOVER_CALCULATED",
        "records": d,
        "calculated_rows": int(d["turnover_status"].eq("CALCULATED").sum()),
        "undefined_rows": int((~d["turnover_status"].eq("CALCULATED")).sum()),
        "method": "Inventory turnover = supplied period COGS / arithmetic average of beginning and ending inventory value. Days inventory on hand = period_days / turnover.",
        "assumptions": [
            "Beginning and ending inventory values and COGS are in the same currency for each row.",
            "Opening/closing arithmetic mean is used; it is not a time-weighted average when inventory fluctuates materially within the period.",
            "COGS is supplied by the user and is not inferred from revenue or sales.",
            "Zero/undefined average inventory is not replaced with a fabricated denominator.",
        ],
    }


def calculate_economic_order_quantity(
    *,
    annual_demand_units: float,
    order_cost_per_order: float,
    annual_holding_cost_per_unit: float,
    cost_currency: str,
    quantity_unit: str,
    working_days_per_year: float,
    supplier_lead_time_days: float,
    safety_stock_units: float = 0.0,
    minimum_order_quantity: float = 0.0,
    order_multiple: float = 1.0,
) -> dict[str, Any]:
    """Calculate deterministic EOQ and a rounded order scenario under explicit inputs."""
    demand = _number(pd.Series([annual_demand_units]), "annual_demand_units", allow_zero=False).iloc[0]
    order_cost = _number(pd.Series([order_cost_per_order]), "order_cost_per_order", allow_zero=False).iloc[0]
    holding = _number(pd.Series([annual_holding_cost_per_unit]), "annual_holding_cost_per_unit", allow_zero=False).iloc[0]
    working_days = _number(pd.Series([working_days_per_year]), "working_days_per_year", allow_zero=False).iloc[0]
    lead = _number(pd.Series([supplier_lead_time_days]), "supplier_lead_time_days", allow_zero=True).iloc[0]
    safety = _number(pd.Series([safety_stock_units]), "safety_stock_units", allow_zero=True).iloc[0]
    moq = _number(pd.Series([minimum_order_quantity]), "minimum_order_quantity", allow_zero=True).iloc[0]
    multiple = _number(pd.Series([order_multiple]), "order_multiple", allow_zero=False).iloc[0]
    currency = str(cost_currency or "").strip().upper()
    if not currency or len(currency) > 12 or not re.fullmatch(r"[A-Z0-9_-]+", currency):
        raise ValueError("cost_currency must be an explicit short currency code.")
    unit = str(quantity_unit)
    if not unit or unit != unit.strip():
        raise ValueError("quantity_unit must be explicitly supplied without surrounding whitespace.")
    
    raw_eoq = math.sqrt((2.0 * demand * order_cost) / holding)
    rounded_base = max(raw_eoq, moq)
    rounded_quantity = math.ceil(rounded_base / multiple - 1e-12) * multiple
    if rounded_quantity <= 0:
        raise ValueError("EOQ rounded order quantity is not positive.")
    annual_orders = demand / rounded_quantity
    annual_ordering_cost = annual_orders * order_cost
    annual_cycle_stock_holding_cost = (rounded_quantity / 2.0) * holding
    annual_safety_stock_holding_cost = safety * holding
    annual_holding_cost = annual_cycle_stock_holding_cost + annual_safety_stock_holding_cost
    annual_relevant_cost = annual_ordering_cost + annual_holding_cost
    average_daily_demand = demand / working_days
    lead_time_demand = average_daily_demand * lead
    reorder_point = lead_time_demand + safety
    return {
        "status": "CALCULATED_DETERMINISTIC_EOQ_ESTIMATE",
        "cost_currency": currency,
        "quantity_unit": unit,
        "annual_demand_units": float(demand),
        "order_cost_per_order": float(order_cost),
        "annual_holding_cost_per_unit": float(holding),
        "eoq_unrounded_units": float(raw_eoq),
        "minimum_order_quantity": float(moq),
        "order_multiple": float(multiple),
        "recommended_order_quantity_scenario": float(rounded_quantity),
        "annual_orders_at_scenario_quantity": float(annual_orders),
        "annual_ordering_cost_at_scenario_quantity": float(annual_ordering_cost),
        "annual_cycle_stock_holding_cost": float(annual_cycle_stock_holding_cost),
        "annual_safety_stock_holding_cost": float(annual_safety_stock_holding_cost),
        "annual_holding_cost_at_scenario_quantity": float(annual_holding_cost),
        "annual_relevant_cost_excluding_purchase_spend": float(annual_relevant_cost),
        "working_days_per_year": float(working_days),
        "supplier_lead_time_days": float(lead),
        "average_daily_demand_units": float(average_daily_demand),
        "lead_time_demand_units": float(lead_time_demand),
        "safety_stock_units": float(safety),
        "reorder_point_units": float(reorder_point),
        "assumptions": [
            "Demand is stable and known over the year.",
            "Order cost and holding cost are constant and expressed in compatible annual cost units.",
            "No quantity discounts, price breaks, stockout penalties, variable supplier capacity or stochastic demand are modelled.",
            "Lead-time demand uses the annual average daily demand and a deterministic supplier lead time.",
            "Safety stock is supplied separately; it is not inferred by EOQ.",
            "The rounded order quantity is the smallest order multiple not below the EOQ/MOQ scenario.",
        ],
        "warning": "Planning estimate only. Validate demand, holding cost, ordering cost, working days, lead time, units and supplier terms before use.",
    }
