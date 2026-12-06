"""IEOM 2027 competition helpers for evidence-led undergraduate research.

These helpers deliberately separate software preparation from genuine research,
real institutional evidence, scientific validation and competition compliance.
"""
from __future__ import annotations

import csv
import io
import json
import math
import textwrap
import zipfile
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from scipy.stats import norm

from shoir_ieom_research import (
    PROVENANCE_TYPES,
    build_dataset_manifest,
    validate_supply_chain_dataset,
)


_MOVEMENT_EFFECT = {
    "OPENING_BALANCE": 1.0,
    "RECEIPT": 1.0,
    "RETURN": 1.0,
    "TRANSFER_IN": 1.0,
    "ADJUSTMENT_IN": 1.0,
    "ISSUE": -1.0,
    "TRANSFER_OUT": -1.0,
    "ADJUSTMENT_OUT": -1.0,
}


def _require_columns(frame: pd.DataFrame, columns: Sequence[str], label: str) -> None:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"{label} must be a pandas DataFrame.")
    if frame.empty:
        raise ValueError(f"{label} contains no rows.")
    names = [str(c) for c in frame.columns]
    duplicates = sorted({c for c in names if names.count(c) > 1})
    if duplicates:
        raise ValueError(f"{label} contains duplicate columns: {', '.join(duplicates)}.")
    missing = [c for c in columns if c not in names]
    if missing:
        raise ValueError(f"{label} is missing required columns: {', '.join(missing)}.")


def _finite_nonnegative(value: Any, field: str, *, allow_zero: bool = True) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be a finite number.") from exc
    if not math.isfinite(number) or (number < 0 if allow_zero else number <= 0):
        comparison = "non-negative" if allow_zero else "greater than zero"
        raise ValueError(f"{field} must be finite and {comparison}.")
    return number


def _numeric_column(frame: pd.DataFrame, column: str, *, allow_zero: bool = True) -> pd.Series:
    values = pd.to_numeric(frame[column], errors="coerce")
    if values.isna().any() or not np.isfinite(values.to_numpy(dtype=float)).all():
        raise ValueError(f"{column} contains missing or non-numeric values.")
    if allow_zero and (values < 0).any():
        raise ValueError(f"{column} contains negative values.")
    if not allow_zero and (values <= 0).any():
        raise ValueError(f"{column} must contain values greater than zero.")
    return values.astype(float)


def _validate_text_column(frame: pd.DataFrame, column: str) -> None:
    if frame[column].isna().any():
        raise ValueError(f"{column} contains missing values.")
    original = frame[column].astype(str)
    normalized = original.str.strip()
    if normalized.eq("").any():
        raise ValueError(f"{column} contains blank values.")
    if original.ne(normalized).any():
        raise ValueError(f"{column} contains leading or trailing whitespace; correct the source value.")
    frame[column] = normalized


def analyze_inventory_movements(frame: pd.DataFrame) -> dict[str, Any]:
    """Reconstruct item/location on-hand balances from signed movement events.

    Quantity is entered as a positive magnitude; event_type determines the sign.
    An opening-balance event is recommended for each item/location/unit group.
    """
    _require_columns(
        frame,
        ["movement_id", "item_id", "event_date", "event_type", "quantity", "unit", "location"],
        "Inventory movements",
    )
    d = frame.copy()
    for col in ("movement_id", "item_id", "unit", "location", "event_type"):
        _validate_text_column(d, col)
    if d["movement_id"].duplicated().any():
        raise ValueError("movement_id values must be unique.")
    d["event_date"] = pd.to_datetime(d["event_date"], errors="coerce", utc=True)
    if d["event_date"].isna().any():
        raise ValueError("event_date contains invalid or missing dates.")
    d["quantity"] = _numeric_column(d, "quantity", allow_zero=False)
    d["event_type"] = d["event_type"].str.upper()
    unknown = sorted(set(d["event_type"]) - set(_MOVEMENT_EFFECT))
    if unknown:
        raise ValueError(
            "Unsupported event_type(s): " + ", ".join(unknown)
            + ". Use OPENING_BALANCE, RECEIPT, RETURN, TRANSFER_IN, ADJUSTMENT_IN, ISSUE, TRANSFER_OUT or ADJUSTMENT_OUT."
        )

    transfer_validation: dict[str, Any] = {
        "status": "NO_TRANSFERS",
        "records": pd.DataFrame(),
        "matched_count": 0,
        "unmatched_count": 0,
    }
    transfer_mask = d["event_type"].isin(["TRANSFER_OUT", "TRANSFER_IN"])
    if transfer_mask.any():
        if "transfer_id" not in d.columns:
            raise ValueError("Transfer movements require an explicit transfer_id for matching.")
        raw_transfer_ids = d.loc[transfer_mask, "transfer_id"]
        if raw_transfer_ids.isna().any() or raw_transfer_ids.astype(str).str.strip().eq("").any():
            raise ValueError("Every transfer movement must carry an explicit transfer_id.")
        transfer_ids = set(raw_transfer_ids.astype(str).str.strip())
        other_event_ids = d.loc[~transfer_mask, "transfer_id"].dropna().astype(str).str.strip()
        if other_event_ids.isin(transfer_ids).any():
            raise ValueError("A transfer_id cannot also identify a non-transfer receipt or movement.")
        from shoir_supply_chain_advanced import match_inventory_transfers
        transfer_validation = match_inventory_transfers(d)

    key_columns = ["item_id", "location", "unit"]
    warnings: list[str] = []
    if transfer_validation["unmatched_count"]:
        warnings.append(
            f"{transfer_validation['unmatched_count']} transfer reference(s) are unmatched or require review."
        )
    balance_rows: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []
    d["_priority"] = d["event_type"].map({"OPENING_BALANCE": 0}).fillna(1)
    d = d.sort_values(["item_id", "location", "unit", "event_date", "_priority", "movement_id"], kind="stable")

    for key, group in d.groupby(key_columns, sort=True, dropna=False):
        opening_count = int(group["event_type"].eq("OPENING_BALANCE").sum())
        if opening_count > 1:
            raise ValueError(f"Multiple OPENING_BALANCE events found for item/location/unit {key}.")
        if opening_count == 0:
            warnings.append(f"No OPENING_BALANCE event for item/location/unit {key}; balance starts at zero.")
        balance = 0.0
        receipts = issues = 0.0
        for row in group.to_dict("records"):
            movement_type = row["event_type"]
            amount = float(row["quantity"])
            effect = _MOVEMENT_EFFECT[movement_type] * amount
            balance += effect
            if movement_type in {"RECEIPT", "RETURN", "TRANSFER_IN", "ADJUSTMENT_IN", "OPENING_BALANCE"}:
                receipts += amount
            else:
                issues += amount
            balance_rows.append({
                "movement_id": row["movement_id"],
                "item_id": row["item_id"],
                "location": row["location"],
                "event_date": row["event_date"],
                "event_type": movement_type,
                "quantity": amount,
                "unit": row["unit"],
                "signed_movement": effect,
                "on_hand_balance": balance,
                "negative_balance_flag": balance < -1e-9,
            })
        negative_count = sum(
            1 for item in balance_rows
            if (item["item_id"], item["location"], item["unit"]) == key and item["negative_balance_flag"]
        )
        summary_rows.append({
            "item_id": key[0],
            "location": key[1],
            "unit": key[2],
            "movement_count": int(len(group)),
            "inbound_quantity_including_opening": receipts,
            "outbound_quantity": issues,
            "ending_on_hand": balance,
            "minimum_observed_balance": min(
                item["on_hand_balance"] for item in balance_rows
                if (item["item_id"], item["location"], item["unit"]) == key
            ),
            "negative_balance_events": negative_count,
            "opening_balance_present": opening_count == 1,
        })

    movements = pd.DataFrame(balance_rows, dtype=object)
    summary = pd.DataFrame(summary_rows, dtype=object)
    if summary["negative_balance_events"].sum():
        warnings.append("One or more reconstructed balances are negative; review missing movements, opening balances and timing.")
    return {
        "status": "RECONSTRUCTED_WITH_WARNINGS" if warnings else "RECONSTRUCTED",
        "movements_with_balances": movements,
        "item_location_summary": summary,
        "warning": warnings,
        "transfer_validation": transfer_validation,
        "method": "Signed event ledger by item, location and unit; opening balance, inbound and outbound movements are ordered by UTC event time. This is only as complete as the supplied movement history.",
        "data_provenance": "INHERITED_FROM_UPLOADED_DATASET",
    }


def analyze_purchase_orders(frame: pd.DataFrame) -> dict[str, Any]:
    """Calculate observed PO lead times and optional quantity fill/spend metrics.

    The input is one aggregate record per PO. Partial receipts are supported
    through received_quantity. If receipt quantities are absent/blank, fill-rate
    metrics are reported as unavailable rather than inferred.
    """
    _require_columns(
        frame,
        [
            "po_id", "item_id", "supplier_id", "order_date", "order_quantity",
            "unit", "requested_delivery_date",
        ],
        "Purchase orders",
    )
    d = frame.copy()
    for col in ("po_id", "item_id", "supplier_id", "unit"):
        _validate_text_column(d, col)
    if d["po_id"].duplicated().any():
        raise ValueError("po_id values must be unique; aggregate all receipts to one PO row before analysis.")
    d["order_quantity"] = _numeric_column(d, "order_quantity", allow_zero=False)
    d["order_date"] = pd.to_datetime(d["order_date"], errors="coerce", utc=True)
    d["requested_delivery_date"] = pd.to_datetime(
        d["requested_delivery_date"], errors="coerce", utc=True
    )
    if d["order_date"].isna().any() or d["requested_delivery_date"].isna().any():
        raise ValueError("order_date and requested_delivery_date must be valid dates.")
    if (d["requested_delivery_date"] < d["order_date"]).any():
        raise ValueError("A requested delivery date occurs before its order date.")
    d["requested_lead_time_days"] = (
        d["requested_delivery_date"] - d["order_date"]
    ).dt.total_seconds() / 86400.0

    actual_present = "actual_delivery_date" in d.columns
    if actual_present:
        raw_actual = d["actual_delivery_date"].replace(r"^\s*$", pd.NA, regex=True)
        d["actual_delivery_date"] = pd.to_datetime(
            raw_actual, errors="coerce", utc=True
        )
        invalid_actual = raw_actual.notna() & d["actual_delivery_date"].isna()
        if invalid_actual.any():
            raise ValueError("actual_delivery_date contains invalid non-empty dates.")
        delivered = d["actual_delivery_date"].notna()
    else:
        d["actual_delivery_date"] = pd.Series(pd.NaT, index=d.index, dtype="datetime64[ns, UTC]")
        delivered = pd.Series(False, index=d.index)
    d["actual_lead_time_days"] = np.where(
        delivered,
        (d["actual_delivery_date"] - d["order_date"]).dt.total_seconds() / 86400.0,
        np.nan,
    )
    if (d.loc[delivered, "actual_lead_time_days"] < 0).any():
        raise ValueError("An actual delivery date occurs before its order date.")
    d["late_days"] = np.where(
        delivered,
        (d["actual_delivery_date"] - d["requested_delivery_date"]).dt.total_seconds() / 86400.0,
        np.nan,
    )
    d["late_flag"] = d["late_days"] > 0

    receipt_available = "received_quantity" in d.columns
    fill_summary = None
    fill_status = "NOT_AVAILABLE_NO_RECEIVED_QUANTITY_FIELD"
    if receipt_available:
        raw_received = d["received_quantity"].replace(r"^\s*$", pd.NA, regex=True)
        received = pd.to_numeric(raw_received, errors="coerce")
        invalid_received = raw_received.notna() & received.isna()
        if invalid_received.any():
            raise ValueError("received_quantity contains invalid non-empty values.")
        known = received.notna()
        if not np.isfinite(received.loc[known].to_numpy(dtype=float)).all():
            raise ValueError("received_quantity contains non-finite values.")
        if (received.loc[known] < 0).any():
            raise ValueError("received_quantity cannot contain negative values.")
        if (received.loc[known] > d.loc[known, "order_quantity"] + 1e-9).any():
            raise ValueError("received_quantity cannot exceed order_quantity on the aggregate PO row.")
        d["received_quantity"] = received.astype(float)
        d["receipt_quantity_recorded"] = known
        d["outstanding_quantity"] = np.where(
            known,
            d["order_quantity"] - d["received_quantity"].fillna(0.0),
            np.nan,
        )
        d["po_fill_rate_pct"] = np.where(
            known,
            100.0 * d["received_quantity"].fillna(0.0) / d["order_quantity"],
            np.nan,
        )
        d["receipt_status"] = np.select(
            [
                ~known,
                known & d["received_quantity"].fillna(0).eq(0),
                known & (d["received_quantity"].fillna(0) < d["order_quantity"] - 1e-9),
            ],
            ["RECEIPT_QUANTITY_UNKNOWN", "NOT_RECEIVED", "PARTIAL"],
            default="COMPLETE",
        )
        known_rows = d.loc[known].copy()
        if len(known_rows):
            fill_summary = (
                known_rows.groupby(["supplier_id", "item_id", "unit"], as_index=False)
                .agg(
                    purchase_orders=("po_id", "count"),
                    receipt_quantity_known_orders=("po_id", "count"),
                    ordered_quantity=("order_quantity", "sum"),
                    received_quantity=("received_quantity", "sum"),
                    outstanding_quantity=("outstanding_quantity", "sum"),
                    mean_po_fill_rate_pct=("po_fill_rate_pct", "mean"),
                    complete_orders=("receipt_status", lambda values: int(values.eq("COMPLETE").sum())),
                    partial_orders=("receipt_status", lambda values: int(values.eq("PARTIAL").sum())),
                    zero_receipt_orders=("receipt_status", lambda values: int(values.eq("NOT_RECEIVED").sum())),
                )
            )
            fill_summary["aggregate_fill_rate_pct"] = np.where(
                fill_summary["ordered_quantity"] > 0,
                100.0 * fill_summary["received_quantity"] / fill_summary["ordered_quantity"],
                np.nan,
            )
            unknown_counts = (
                d.loc[~known]
                .groupby(["supplier_id", "item_id", "unit"])
                .size()
                .to_dict()
            )
            fill_summary["receipt_quantity_unknown_orders"] = [
                int(unknown_counts.get((row.supplier_id, row.item_id, row.unit), 0))
                for row in fill_summary.itertuples()
            ]
            fill_status = "PARTIAL_RECEIPT_METRICS_COMPUTED_WITH_UNKNOWN_ROWS" if (~known).any() else "RECEIPT_METRICS_COMPUTED"
        else:
            d["outstanding_quantity"] = np.nan
            d["po_fill_rate_pct"] = np.nan
            d["receipt_status"] = "RECEIPT_QUANTITY_UNKNOWN"
            fill_status = "NOT_AVAILABLE_RECEIPT_QUANTITIES_ALL_MISSING"
    else:
        d["received_quantity"] = np.nan
        d["receipt_quantity_recorded"] = False
        d["outstanding_quantity"] = np.nan
        d["po_fill_rate_pct"] = np.nan
        d["receipt_status"] = "RECEIPT_QUANTITY_NOT_SUPPLIED"

    supplier_rows = []
    for supplier, group in d.groupby("supplier_id", sort=True):
        delivered_group = group.loc[group["actual_delivery_date"].notna()]
        leads = delivered_group["actual_lead_time_days"].astype(float)
        supplier_rows.append({
            "supplier_id": supplier,
            "orders": int(len(group)),
            "delivered_orders": int(len(delivered_group)),
            "open_or_undated_orders": int(len(group) - len(delivered_group)),
            "delivery_completion_pct": 100.0 * len(delivered_group) / len(group),
            "mean_actual_lead_time_days": float(leads.mean()) if len(leads) else np.nan,
            "median_actual_lead_time_days": float(leads.median()) if len(leads) else np.nan,
            "p90_actual_lead_time_days": float(leads.quantile(0.90)) if len(leads) else np.nan,
            "on_time_delivery_pct_of_delivered": (
                100.0 * float((delivered_group["late_days"] <= 0).mean())
                if len(delivered_group) else np.nan
            ),
        })

    spend_summary = None
    # Support the documented collection-template field and the earlier
    # workbench alias. Normalize once, and refuse conflicting dual fields.
    price_columns = [
        column for column in ("unit_purchase_price", "unit_price")
        if column in d.columns
    ]
    has_price = bool(price_columns)
    has_currency = "currency" in d.columns
    if has_price != has_currency:
        raise ValueError("unit_price and currency must be supplied together to calculate procurement spend; unit_purchase_price is accepted as an alias.")
    if len(price_columns) == 2:
        primary = pd.to_numeric(d["unit_purchase_price"], errors="coerce")
        alias = pd.to_numeric(d["unit_price"], errors="coerce")
        comparable = primary.notna() & alias.notna()
        if (
            (primary.isna() != alias.isna()).any()
            or (
                comparable.any()
                and not np.allclose(primary.loc[comparable], alias.loc[comparable], rtol=1e-9, atol=1e-9)
            )
        ):
            raise ValueError("unit_purchase_price and unit_price contain conflicting values; retain one canonical price field.")
    if has_price:
        d["unit_price"] = _numeric_column(d, price_columns[0])
        d["currency"] = d["currency"].astype(str).str.strip().str.upper()
        if d["currency"].eq("").any() or d["currency"].eq("NAN").any():
            raise ValueError("currency contains blank values; prices cannot be compared without a currency.")
        d["ordered_spend"] = d["order_quantity"] * d["unit_price"]
        d["received_spend"] = np.where(
            d["receipt_quantity_recorded"],
            d["received_quantity"].fillna(0.0) * d["unit_price"],
            np.nan,
        )
        spend_summary = (
            d.groupby(["supplier_id", "item_id", "unit", "currency"], as_index=False)
            .agg(
                purchase_orders=("po_id", "count"),
                ordered_quantity=("order_quantity", "sum"),
                ordered_spend=("ordered_spend", "sum"),
                received_spend_recorded=("received_spend", lambda values: values.sum(min_count=1)),
            )
        )

    completed = d.loc[delivered].copy()
    quantity_by_unit = []
    for quantity_unit, group in d.groupby("unit", sort=True):
        known_group = group.loc[group["receipt_quantity_recorded"]]
        quantity_by_unit.append({
            "unit": str(quantity_unit),
            "purchase_orders": int(len(group)),
            "ordered_quantity": float(group["order_quantity"].sum()),
            "receipt_quantity_known_orders": int(len(known_group)),
            "received_quantity_recorded": (
                float(known_group["received_quantity"].sum()) if len(known_group) else None
            ),
            "outstanding_quantity_known": (
                float(known_group["outstanding_quantity"].sum()) if len(known_group) else None
            ),
        })
    single_quantity_unit = d["unit"].nunique() == 1
    summary = {
        "orders": int(len(d)),
        "delivered_orders": int(len(completed)),
        "open_orders": int(len(d) - len(completed)),
        "mean_actual_lead_time_days": float(completed["actual_lead_time_days"].mean()) if len(completed) else None,
        "median_actual_lead_time_days": float(completed["actual_lead_time_days"].median()) if len(completed) else None,
        "p90_actual_lead_time_days": float(completed["actual_lead_time_days"].quantile(0.90)) if len(completed) else None,
        "on_time_delivery_pct_of_delivered": (
            100.0 * float((completed["late_days"] <= 0).mean()) if len(completed) else None
        ),
        "receipt_quantity_available": receipt_available,
        "receipt_metrics_status": fill_status,
        "receipt_quantity_known_orders": int(d["receipt_quantity_recorded"].sum()),
        "receipt_quantity_unknown_orders": int((~d["receipt_quantity_recorded"]).sum()),
        "ordered_quantity": float(d["order_quantity"].sum()) if single_quantity_unit else None,
        "received_quantity_recorded": (
            float(d.loc[d["receipt_quantity_recorded"], "received_quantity"].sum())
            if single_quantity_unit and receipt_available and d["receipt_quantity_recorded"].any()
            else None
        ),
        "outstanding_quantity_known": (
            float(d["outstanding_quantity"].sum(min_count=1))
            if single_quantity_unit and receipt_available and d["receipt_quantity_recorded"].any()
            else None
        ),
        "quantity_by_unit": quantity_by_unit,
        "mean_po_fill_rate_pct_of_orders_with_recorded_receipts": (
            float(d.loc[d["receipt_quantity_recorded"], "po_fill_rate_pct"].mean())
            if receipt_available and d["receipt_quantity_recorded"].any() else None
        ),
        "spend_available": bool(has_price and has_currency),
        "method": (
            "Actual lead time = actual delivery date minus order date; late days = actual minus requested delivery date. "
            "Open orders are not counted as delivered. Receipt fill is calculated only from explicit received_quantity "
            "records; missing receipt quantities remain unknown, not assumed zero. Spend is separated by supplier/item/unit/currency."
        ),
    }
    known_receipt_rows = int(d["receipt_quantity_recorded"].sum())
    if len(completed) and known_receipt_rows:
        overall_status = "DELIVERY_AND_RECEIPT_METRICS_COMPUTED"
    elif len(completed):
        overall_status = "DELIVERY_METRICS_COMPUTED"
    elif known_receipt_rows:
        overall_status = "RECEIPT_METRICS_COMPUTED"
    elif receipt_available:
        overall_status = "NO_KNOWN_DELIVERY_OR_RECEIPT_METRICS"
    else:
        overall_status = "NO_COMPLETED_DELIVERIES"
    return {
        "status": overall_status,
        "purchase_orders": d,
        "supplier_summary": pd.DataFrame(supplier_rows, dtype=object),
        "supplier_item_fill_summary": fill_summary,
        "supplier_item_spend_summary": spend_summary,
        "summary": summary,
        "data_provenance": "INHERITED_FROM_UPLOADED_DATASET",
    }


def analyze_stockout_events(frame: pd.DataFrame) -> dict[str, Any]:
    """Summarise fill, unfulfilled demand, backorder and event-duration evidence."""
    _require_columns(
        frame,
        ["event_id", "item_id", "location", "event_start", "requested_quantity", "fulfilled_quantity", "unit"],
        "Stockout events",
    )
    d = frame.copy()
    for col in ("event_id", "item_id", "location", "unit"):
        _validate_text_column(d, col)
    if d["event_id"].duplicated().any():
        raise ValueError("event_id values must be unique.")
    for col in ("requested_quantity", "fulfilled_quantity"):
        d[col] = _numeric_column(d, col)
    if (d["fulfilled_quantity"] > d["requested_quantity"]).any():
        raise ValueError("fulfilled_quantity cannot exceed requested_quantity.")
    d["event_start"] = pd.to_datetime(d["event_start"], errors="coerce", utc=True)
    if d["event_start"].isna().any():
        raise ValueError("event_start contains invalid dates.")
    if "event_end" in d.columns:
        raw_end = d["event_end"].replace(r"^\s*$", pd.NA, regex=True)
        d["event_end"] = pd.to_datetime(raw_end, errors="coerce", utc=True)
        bad = raw_end.notna() & d["event_end"].isna()
        if bad.any():
            raise ValueError("event_end contains invalid non-empty dates.")
        if (d.loc[d["event_end"].notna(), "event_end"] < d.loc[d["event_end"].notna(), "event_start"]).any():
            raise ValueError("event_end cannot occur before event_start.")
        d["duration_hours"] = (
            d["event_end"] - d["event_start"]
        ).dt.total_seconds() / 3600.0
    else:
        d["duration_hours"] = np.nan
    missing = d["requested_quantity"] - d["fulfilled_quantity"]
    d["unfulfilled_quantity"] = missing
    if "backorder_quantity" in d.columns:
        d["backorder_quantity"] = _numeric_column(d, "backorder_quantity")
    if "lost_demand_quantity" in d.columns:
        d["lost_demand_quantity"] = _numeric_column(d, "lost_demand_quantity")
    recorded_unfulfilled = pd.Series(0.0, index=d.index)
    if "backorder_quantity" in d.columns:
        recorded_unfulfilled = recorded_unfulfilled + d["backorder_quantity"]
    if "lost_demand_quantity" in d.columns:
        recorded_unfulfilled = recorded_unfulfilled + d["lost_demand_quantity"]
    if (recorded_unfulfilled > missing + 1e-9).any():
        raise ValueError(
            "Recorded backorder and lost-demand quantities cannot exceed unfulfilled_quantity."
        )
    requested = float(d["requested_quantity"].sum())
    fulfilled = float(d["fulfilled_quantity"].sum())
    quantity_by_unit = []
    for quantity_unit, group in d.groupby("unit", sort=True):
        unit_requested = float(group["requested_quantity"].sum())
        unit_fulfilled = float(group["fulfilled_quantity"].sum())
        quantity_by_unit.append({
            "unit": str(quantity_unit),
            "requested_quantity": unit_requested,
            "fulfilled_quantity": unit_fulfilled,
            "unfulfilled_quantity": float(group["unfulfilled_quantity"].sum()),
            "fill_rate_pct": 100.0 * unit_fulfilled / unit_requested if unit_requested else 100.0,
            "backorder_quantity_recorded": (
                float(group["backorder_quantity"].sum()) if "backorder_quantity" in group else None
            ),
            "lost_demand_quantity_recorded": (
                float(group["lost_demand_quantity"].sum()) if "lost_demand_quantity" in group else None
            ),
        })
    single_quantity_unit = d["unit"].nunique() == 1
    summary = {
        "events": int(len(d)),
        "requested_quantity": requested if single_quantity_unit else None,
        "fulfilled_quantity": fulfilled if single_quantity_unit else None,
        "unfulfilled_quantity": float(missing.sum()) if single_quantity_unit else None,
        "fill_rate_pct": 100.0 * fulfilled / requested if single_quantity_unit and requested else (100.0 if single_quantity_unit else None),
        "backorder_quantity_recorded": float(d["backorder_quantity"].sum()) if "backorder_quantity" in d.columns and single_quantity_unit else None,
        "lost_demand_quantity_recorded": float(d["lost_demand_quantity"].sum()) if "lost_demand_quantity" in d.columns and single_quantity_unit else None,
        "quantity_by_unit": quantity_by_unit,
        "mean_event_duration_hours": float(d["duration_hours"].mean()) if d["duration_hours"].notna().any() else None,
        "method": "Line-level fulfilled/requested quantity and event duration where event_end is supplied. Quantity metrics are reported by unit; recorded backorders and lost demand are separate parts of unfulfilled quantity and are not added to it.",
    }
    return {"status": "STOCKOUT_METRICS_COMPUTED", "events": d, "summary": summary, "data_provenance": "INHERITED_FROM_UPLOADED_DATASET"}


def calculate_reorder_policy(
    *,
    mean_daily_demand: float,
    std_daily_demand: float,
    mean_lead_time_days: float,
    quantity_unit: str,
    std_lead_time_days: float = 0.0,
    review_period_days: float = 0.0,
    service_level: float = 0.95,
) -> dict[str, Any]:
    """Normal-approximation ROP/safety stock for a stated protection period.

    Demand and lead-time uncertainty are assumed independent. Review period is
    deterministic. The output is a planning estimate, not a validated policy.
    """
    mu_d = _finite_nonnegative(mean_daily_demand, "mean_daily_demand")
    sd_d = _finite_nonnegative(std_daily_demand, "std_daily_demand")
    mu_l = _finite_nonnegative(mean_lead_time_days, "mean_lead_time_days", allow_zero=False)
    sd_l = _finite_nonnegative(std_lead_time_days, "std_lead_time_days")
    review = _finite_nonnegative(review_period_days, "review_period_days")
    level = float(service_level)
    unit = str(quantity_unit)
    if not unit or unit != unit.strip():
        raise ValueError("quantity_unit must be explicitly supplied without surrounding whitespace.")
    if not 0.50 < level < 1.0:
        raise ValueError("service_level must be strictly between 0.50 and 1.00.")
    protection = mu_l + review
    z = float(norm.ppf(level))
    variance = protection * sd_d**2 + mu_d**2 * sd_l**2
    safety_stock = z * math.sqrt(max(0.0, variance))
    expected_demand = mu_d * protection
    return {
        "status": "CALCULATED_NORMAL_APPROXIMATION",
        "service_level": level,
        "quantity_unit": unit,
        "z_value": z,
        "protection_period_days": protection,
        "expected_protection_period_demand": expected_demand,
        "demand_during_protection_period_std": math.sqrt(max(0.0, variance)),
        "safety_stock_units": safety_stock,
        "reorder_point_units": expected_demand + safety_stock,
        "assumptions": [
            "Daily demand is represented by a stable mean and standard deviation.",
            "Demand variation across days and lead-time variation are independent.",
            "The normal approximation is suitable for the demand/lead-time distribution.",
            "No minimum order quantity, pack multiple, review stock position or supplier constraint is included.",
        ],
        "warning": "Confirm the protection period, demand aggregation, lead-time definition, service-level meaning and distribution assumptions before use.",
    }


def optimize_multi_period_inventory(
    demand: Sequence[float],
    *,
    initial_inventory: float,
    purchase_cost_per_unit: float | Sequence[float],
    holding_cost_per_unit_period: float | Sequence[float],
    shortage_cost_per_unit_period: float | Sequence[float],
    supplier_capacity_per_period: float | Sequence[float],
    lead_time_periods: int = 0,
    minimum_order_quantity: float = 0.0,
    order_multiple: float = 1.0,
    total_budget: float | None = None,
    allow_backorders: bool = True,
    time_limit_seconds: float = 10.0,
) -> dict[str, Any]:
    """Solve a single-SKU/single-location deterministic multi-period lot-sizing MILP.

    Orders placed in period t arrive in t + lead_time_periods. Demand, costs and
    capacity are user-supplied. Pack multiples are integer; shortages may be
    backordered or prohibited. This does not model multiple suppliers or sites.
    """
    if isinstance(demand, (str, bytes)) or not isinstance(demand, Sequence) or not demand:
        raise ValueError("demand must be a non-empty sequence.")
    d = np.asarray([_finite_nonnegative(v, f"demand[{i}]") for i, v in enumerate(demand)], dtype=float)
    periods = len(d)

    def expand(value: float | Sequence[float], field: str) -> np.ndarray:
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            arr = np.asarray([_finite_nonnegative(v, f"{field}[{i}]") for i, v in enumerate(value)], dtype=float)
            if len(arr) != periods:
                raise ValueError(f"{field} must have {periods} values.")
            return arr
        return np.full(periods, _finite_nonnegative(value, field), dtype=float)

    inv0 = _finite_nonnegative(initial_inventory, "initial_inventory")
    purchase = expand(purchase_cost_per_unit, "purchase_cost_per_unit")
    holding = expand(holding_cost_per_unit_period, "holding_cost_per_unit_period")
    shortage = expand(shortage_cost_per_unit_period, "shortage_cost_per_unit_period")
    capacity = expand(supplier_capacity_per_period, "supplier_capacity_per_period")
    moq = _finite_nonnegative(minimum_order_quantity, "minimum_order_quantity")
    multiple = _finite_nonnegative(order_multiple, "order_multiple", allow_zero=False)
    if isinstance(lead_time_periods, bool) or not isinstance(lead_time_periods, int) or lead_time_periods < 0:
        raise ValueError("lead_time_periods must be a non-negative whole number.")
    limit = _finite_nonnegative(time_limit_seconds, "time_limit_seconds", allow_zero=False)
    budget = None if total_budget is None else _finite_nonnegative(total_budget, "total_budget")

    # Decision vector: order quantity, end inventory, backlog, order binary, pack count.
    n = periods * 5
    q0, inv0_idx, back0, y0, pack0 = (0, periods, 2 * periods, 3 * periods, 4 * periods)
    objective = np.zeros(n, dtype=float)
    objective[q0:q0 + periods] = purchase
    objective[inv0_idx:inv0_idx + periods] = holding
    objective[back0:back0 + periods] = shortage
    objective[y0:y0 + periods] = 1e-8  # deterministic tie-break only; excluded from reported economic cost

    lower_bounds = np.zeros(n, dtype=float)
    upper_bounds = np.full(n, np.inf, dtype=float)
    integrality = np.zeros(n, dtype=int)
    integrality[y0:y0 + periods] = 1
    integrality[pack0:pack0 + periods] = 1
    upper_bounds[y0:y0 + periods] = 1.0
    upper_bounds[pack0:pack0 + periods] = np.floor(capacity / multiple + 1e-9)
    if not allow_backorders:
        upper_bounds[back0:back0 + periods] = 0.0

    rows: list[dict[int, float]] = []
    lbs: list[float] = []
    ubs: list[float] = []

    # Net inventory balance for each period.
    for t in range(periods):
        row = {inv0_idx + t: 1.0, back0 + t: -1.0}
        if t > 0:
            row[inv0_idx + t - 1] = -1.0
            row[back0 + t - 1] = 1.0
            rhs = -d[t]
        else:
            rhs = inv0 - d[t]
        order_period = t - lead_time_periods
        if order_period >= 0:
            row[q0 + order_period] = -1.0
        rows.append(row); lbs.append(rhs); ubs.append(rhs)

    for t in range(periods):
        # Order quantity must be an integer pack multiple.
        rows.append({q0 + t: 1.0, pack0 + t: -multiple}); lbs.append(0.0); ubs.append(0.0)
        # Activate order quantity only when binary order indicator is one.
        rows.append({q0 + t: 1.0, y0 + t: -capacity[t]}); lbs.append(-np.inf); ubs.append(0.0)
        # Enforce the minimum order quantity whenever an order is placed.
        rows.append({q0 + t: 1.0, y0 + t: -moq}); lbs.append(0.0); ubs.append(np.inf)

    if budget is not None:
        rows.append({q0 + t: purchase[t] for t in range(periods)})
        lbs.append(-np.inf); ubs.append(budget)

    row_idx: list[int] = []
    col_idx: list[int] = []
    values: list[float] = []
    for r, entries in enumerate(rows):
        for c, value in entries.items():
            if value:
                row_idx.append(r); col_idx.append(c); values.append(float(value))
    matrix = coo_matrix((values, (row_idx, col_idx)), shape=(len(rows), n)).tocsr()
    result = milp(
        c=objective,
        integrality=integrality,
        bounds=Bounds(lower_bounds, upper_bounds),
        constraints=LinearConstraint(matrix, np.asarray(lbs, dtype=float), np.asarray(ubs, dtype=float)),
        options={"time_limit": float(limit), "presolve": True},
    )
    status_map = {0: "OPTIMAL", 1: "LIMIT_REACHED", 2: "INFEASIBLE", 3: "UNBOUNDED", 4: "SOLVER_ERROR"}
    solver_status = status_map.get(int(result.status), "SOLVER_ERROR")
    if result.x is None:
        return {
            "status": solver_status,
            "solver_status": solver_status,
            "solver_message": str(result.message),
            "plan": None,
            "objective_cost": None,
            "optimality_proven": False,
            "warning": "No feasible incumbent was returned; do not use an order plan.",
        }

    x = np.asarray(result.x, dtype=float)
    order_qty = np.maximum(0.0, x[q0:q0 + periods])
    ending_inventory = np.maximum(0.0, x[inv0_idx:inv0_idx + periods])
    backlog = np.maximum(0.0, x[back0:back0 + periods])
    orders = np.zeros(periods, dtype=float)
    orders[:] = order_qty
    receipts = np.zeros(periods, dtype=float)
    for t in range(periods):
        order_period = t - lead_time_periods
        if order_period >= 0:
            receipts[t] = order_qty[order_period]
    purchase_cost = float(np.dot(purchase, order_qty))
    holding_cost = float(np.dot(holding, ending_inventory))
    shortage_cost = float(np.dot(shortage, backlog))
    total_cost = purchase_cost + holding_cost + shortage_cost
    row_activity = matrix @ x
    violations = np.maximum(np.asarray(lbs) - row_activity, 0.0) + np.maximum(row_activity - np.asarray(ubs), 0.0)
    constraint_violation = float(np.max(violations)) if len(violations) else 0.0
    bound_violation = float(max(
        np.max(np.maximum(lower_bounds - x, 0.0)),
        np.max(np.maximum(x - upper_bounds, 0.0)),
    ))
    max_violation = max(constraint_violation, bound_violation)
    integer_deviation = float(max(
        np.max(np.abs(x[y0:y0 + periods] - np.round(x[y0:y0 + periods]))),
        np.max(np.abs(x[pack0:pack0 + periods] - np.round(x[pack0:pack0 + periods]))),
    ))
    feasible = max_violation <= 1e-6 and integer_deviation <= 1e-6
    plan = pd.DataFrame({
        "Period": np.arange(1, periods + 1),
        "Demand": d,
        "Orders placed": orders,
        "Receipts available": receipts,
        "Ending inventory": ending_inventory,
        "Backorder": backlog,
        "Supplier capacity": capacity,
        "Purchase cost": purchase * orders,
        "Holding cost": holding * ending_inventory,
        "Shortage cost": shortage * backlog,
    })
    is_optimal = solver_status == "OPTIMAL" and bool(result.success) and feasible
    return {
        "status": "OPTIMAL" if is_optimal else ("FEASIBLE_NOT_PROVEN_OPTIMAL" if feasible else "SOLUTION_RECONCILIATION_FAILED"),
        "solver_status": solver_status,
        "solver_message": str(result.message),
        "optimality_proven": is_optimal,
        "independent_feasibility_check": feasible,
        "max_constraint_violation": constraint_violation,
        "max_variable_bound_violation": bound_violation,
        "max_integer_deviation": integer_deviation,
        "periods": periods,
        "lead_time_periods": lead_time_periods,
        "orders_total": float(orders.sum()),
        "demand_total": float(d.sum()),
        "receipts_within_horizon": float(receipts.sum()),
        "ending_inventory": float(ending_inventory[-1]),
        "ending_backorder": float(backlog[-1]),
        "purchase_cost": purchase_cost,
        "holding_cost": holding_cost,
        "shortage_cost": shortage_cost,
        "objective_cost": total_cost,
        "plan": plan,
        "method": "Single-SKU, single-location deterministic multi-period lot-sizing MILP with fixed lead-time offset, supplier capacity, integer pack multiples, minimum order quantity, inventory holding, optional backorders and optional total purchase budget.",
        "limitations": [
            "One item and one stocking location only; no multi-supplier allocation, multi-echelon network, transport lanes or supplier selection.",
            "Demand and lead times are deterministic inputs; no forecast error, stochastic lead time, safety-stock distribution or service-level guarantee.",
            "Orders placed near the end of the horizon with receipts beyond the horizon are not shown as on-hand inventory; they are still charged in the purchase-cost total.",
            "The result is a mathematical plan for the supplied assumptions, not a purchase order or operational instruction.",
        ],
        "data_provenance": "USER_ENTERED_UNVERIFIED",
    }


def build_simul8_companion_bundle() -> bytes:
    """Create neutral CSV/JSON handoff templates; these are not native Simul8 models."""
    tables = {
        "arrivals.csv": ["entity_type", "arrival_pattern", "distribution", "parameter_1", "parameter_2", "time_unit", "source_reference"],
        "activities.csv": ["activity_id", "activity_name", "processing_distribution", "parameter_1", "parameter_2", "time_unit", "notes"],
        "queues.csv": ["queue_id", "queue_name", "capacity", "queue_discipline", "overflow_rule", "notes"],
        "resources.csv": ["resource_id", "resource_name", "capacity", "shift_calendar_reference", "skills_or_constraints", "notes"],
        "routing.csv": ["from_activity_id", "to_activity_id", "routing_probability", "branch_condition", "notes"],
        "experiment_plan.csv": ["scenario_id", "scenario_name", "run_length", "warm_up", "replications", "seed", "time_unit", "changed_inputs"],
        "simul8_outputs_import_template.csv": ["run_id", "scenario_id", "replication", "metric_name", "metric_value", "unit", "observation_period", "simul8_version", "notes"],
    }
    spec = {
        "schema_version": "shoir-ieom-simul8-companion/v1",
        "purpose": "Model specification and evidence exchange companion for the IEOM-Minitab Student Simulation Competition 2027.",
        "competition_software_rule": "The detailed published competition rules specify Simul8 for all simulation modelling and analysis.",
        "native_shoir_simulation_approval_status": "NOT_REQUESTED",
        "native_shoir_simulation_may_replace_simul8": False,
        "approval_note": "No organiser approval request has been made and no written permission is recorded.",
        "file_format_note": "This package contains CSV/JSON specification templates only. It is not a native Simul8 project file and does not integrate with the Simul8 application.",
        "required_evidence": [
            "Model description and conceptual process map",
            "Input data sources, distributions, parameters, units and assumptions",
            "Entity, queue, activity, resource and routing specification",
            "Run length, warm-up, replication and random seed settings",
            "Verification checks and validation against measured or otherwise justified data",
            "Scenario comparisons, output tables, uncertainty and limitations",
            "Simul8 version and evidence that the official case was modelled in Simul8",
        ],
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("model_specification.json", json.dumps(spec, indent=2) + "\n")
        for filename, headers in tables.items():
            stream = io.StringIO(newline="")
            csv.writer(stream, lineterminator="\n").writerow(headers)
            archive.writestr("templates/" + filename, stream.getvalue())
        archive.writestr(
            "README.txt",
            "SHOIR-IE IEOM 2027 SIMULATION COMPANION\n\n"
            "Use Simul8 for the official competition modelling and analysis unless the organisers provide written approval for an alternative. "
            "This package is a documentation and data-exchange aid only. It does not create, edit, or run a native Simul8 model.\n\n"
            "Do not copy SHOIR-IE native simulator outputs into the Simul8 output template and label them as Simul8 results. "
            "Only import output records actually exported from the official Simul8 runs. Keep native model files and raw run outputs separately.\n\n"
            "Native SHOIR-IE approval status: NOT_REQUESTED. No organiser contact or approval request has been made.\n"
        )
    return output.getvalue()


def validate_simul8_output_import(frame: pd.DataFrame) -> dict[str, Any]:
    """Check structure of externally exported Simul8 result rows; not software attestation."""
    _require_columns(
        frame,
        ["run_id", "scenario_id", "replication", "metric_name", "metric_value", "unit", "simul8_version"],
        "Simulation output import",
    )
    d = frame.copy()
    for col in ("run_id", "scenario_id", "metric_name", "unit", "simul8_version"):
        d[col] = d[col].astype(str).str.strip()
        if d[col].eq("").any():
            raise ValueError(f"{col} contains blank values.")
    d["replication"] = pd.to_numeric(d["replication"], errors="coerce")
    d["metric_value"] = pd.to_numeric(d["metric_value"], errors="coerce")
    if d[["replication", "metric_value"]].isna().any().any():
        raise ValueError("replication and metric_value must be numeric.")
    if (d["replication"] < 1).any() or (d["replication"] % 1 != 0).any():
        raise ValueError("replication must contain positive whole numbers.")
    if not np.isfinite(d["metric_value"].to_numpy(dtype=float)).all():
        raise ValueError("metric_value must be finite.")
    duplicate_key = ["run_id", "scenario_id", "replication", "metric_name"]
    if d.duplicated(duplicate_key).any():
        raise ValueError("Duplicate run/scenario/replication/metric records found.")
    return {
        "status": "STRUCTURE_VALIDATED_ONLY",
        "rows": int(len(d)),
        "run_count": int(d["run_id"].nunique()),
        "scenario_count": int(d["scenario_id"].nunique()),
        "replication_count": int(d["replication"].nunique()),
        "software": sorted(d["simul8_version"].unique().tolist()),
        "provenance": "EXTERNAL_SIMUL8_OUTPUT_USER_SUPPLIED",
        "warning": "CSV structure does not authenticate that Simul8 generated these values. Preserve the native .s8 file and original Simul8 run exports as supporting evidence.",
    }


def assess_competition_readiness(project: Mapping[str, Any]) -> dict[str, Any]:
    """Return explicit research/competition gaps; never a fabricated readiness score."""
    p = dict(project or {})
    has = lambda key: bool(str(p.get(key, "") or "").strip())
    provenance = str(p.get("data_provenance", "NONE")).strip().upper()
    if provenance not in PROVENANCE_TYPES and provenance != "NONE":
        provenance = "UNRECOGNIZED"
    real_data = provenance == "REAL"
    real_permission_recorded = has("permission_reference")
    first_author = bool(p.get("student_first_author"))
    primary_student = bool(p.get("student_primary_researcher"))
    validated = bool(p.get("validation_completed")) and has("validation_evidence")
    common_gaps = []
    for key, label in (
        ("title", "Research title"),
        ("background", "Background and motivation"),
        ("problem_statement", "Research problem statement"),
        ("research_question", "Research question"),
        ("objectives", "Measurable research objectives"),
        ("methodology", "Methodology and justification"),
        ("literature", "Verified literature records"),
        ("limitations", "Limitations and boundary conditions"),
    ):
        if not has(key):
            common_gaps.append(label)
    if not first_author:
        common_gaps.append("Student first-author declaration")
    if not primary_student:
        common_gaps.append("Student primary-researcher declaration")

    daikin_gaps = list(common_gaps)
    if not real_data:
        daikin_gaps.append("Genuine research dataset (current provenance: " + provenance + ")")
    if not has("results_summary"):
        daikin_gaps.append("Quantitative or documented research findings")
    if not validated:
        daikin_gaps.append("Documented model/result validation evidence")
    daikin_status = "GAPS_REMAIN" if daikin_gaps else "FOUNDATION_READY_FOR_SUPERVISOR_REVIEW"

    siemens_gaps = list(daikin_gaps)
    if not bool(p.get("full_paper_complete")):
        siemens_gaps.append("Complete student-authored technical paper")
    if not has("mathematical_or_method_detail"):
        siemens_gaps.append("Detailed mathematical formulation or method specification")
    if not has("statistical_analysis"):
        siemens_gaps.append("Appropriate statistical analysis and interpretation")
    siemens_status = "GAPS_REMAIN" if siemens_gaps else "FOUNDATION_READY_FOR_SUPERVISOR_REVIEW"

    supply_gaps = []
    if not real_data:
        supply_gaps.append("Real-life institutional or industry operations data; synthetic data are not sufficient")
    if not real_permission_recorded:
        supply_gaps.append("Permission reference from the relevant institution/data owner")
    if not has("data_collection_period"):
        supply_gaps.append("Documented observation period and data collection method")
    if not has("baseline_analysis"):
        supply_gaps.append("Baseline supply-chain performance analysis")
    if not has("proposed_policy_or_optimisation"):
        supply_gaps.append("Proposed inventory/procurement/logistics improvement method")
    if not has("results_summary"):
        supply_gaps.append("Measured or computed case-study findings from the approved data")
    if not validated:
        supply_gaps.append("Validation against source records or independent checks")
    supply_status = "GAPS_REMAIN" if supply_gaps else "FOUNDATION_READY_FOR_SUPERVISOR_REVIEW"

    poster_gaps = []
    for key, label in (
        ("title", "Title"),
        ("authors_affiliation", "Authors and affiliation"),
        ("overview", "Overview"),
        ("objectives", "Objectives"),
        ("methodology", "Methods"),
        ("results_summary", "Results"),
        ("conclusion", "Conclusion"),
        ("limitations", "Limitations"),
        ("references", "References"),
    ):
        if not has(key):
            poster_gaps.append(label)
    if not validated:
        poster_gaps.append("Validated results and supporting evidence")
    poster_status = "DRAFT_ONLY" if poster_gaps else "READY_FOR_HUMAN_REVIEW"

    return {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_provenance": provenance,
        "daikin": {"status": daikin_status, "gaps": daikin_gaps},
        "siemens": {"status": siemens_status, "gaps": siemens_gaps},
        "supply_chain": {"status": supply_status, "gaps": supply_gaps},
        "poster": {"status": poster_status, "gaps": poster_gaps},
        "simulation": {
            "competition_software_status": "SIMUL8_REQUIRED_UNLESS_WRITTEN_APPROVAL",
            "native_shoir_approval_status": "NOT_REQUESTED",
            "companion_pack_available": True,
            "native_simulator_scope": "Existing T071 fixed serial FCFS model; no alternate routing, priorities, setups, breakdowns, rework or shared labour pools.",
            "warning": "Do not use native SHOIR-IE as the official competition replacement without actual written organiser authorisation. This software does not contact the organiser.",
        },
        "integrity_note": "These are completeness checks based on user-supplied declarations. They do not authenticate data, prove authorship, establish scientific validity, confirm eligibility or predict competition outcomes.",
    }


def poster_readiness(project: Mapping[str, Any]) -> dict[str, Any]:
    p = dict(project or {})
    required = {
        "title": "Title",
        "authors_affiliation": "Authors and affiliation",
        "overview": "Overview",
        "objectives": "Objectives",
        "methodology": "Methods",
        "results_summary": "Results",
        "conclusion": "Conclusion",
        "limitations": "Limitations",
        "references": "References",
    }
    missing = [label for key, label in required.items() if not str(p.get(key, "") or "").strip()]
    if not bool(p.get("validation_completed")) or not str(p.get("validation_evidence", "") or "").strip():
        missing.append("Documented validation evidence")
    labels = p.get("chart_labels") or []
    values = p.get("chart_values") or []
    if not labels or not values or len(labels) != len(values) or not str(p.get("chart_title", "") or "").strip() or not str(p.get("chart_source", "") or "").strip():
        missing.append("A quantitative chart with matching values, units and source label")
    dimensions = (30, 40)
    return {
        "status": "READY_FOR_HUMAN_REVIEW" if not missing else "DRAFT_ONLY",
        "missing": missing,
        "width_inches": dimensions[0],
        "height_inches": dimensions[1],
        "orientation": "portrait",
        "warning": "Exported drafts are not an accepted submission. A human researcher must verify all content, values, provenance, citations, layout, and competition requirements.",
    }


def build_poster_exports(project: Mapping[str, Any]) -> dict[str, bytes]:
    """Build an editable 30x40-inch portrait PPTX and same-size PDF poster."""
    p = dict(project or {})
    readiness = poster_readiness(p)
    draft = readiness["status"] != "READY_FOR_HUMAN_REVIEW"
    sections = [
        ("OVERVIEW", str(p.get("overview", "") or "Overview not supplied.")),
        ("OBJECTIVES", str(p.get("objectives", "") or "Objectives not supplied.")),
        ("METHODOLOGY", str(p.get("methodology", "") or "Methodology not supplied.")),
        ("RESULTS", str(p.get("results_summary", "") or "No findings supplied. Do not insert illustrative or synthetic outputs as real research results.")),
        ("CONCLUSION", str(p.get("conclusion", "") or "Conclusion pending verified results.")),
        ("LIMITATIONS", str(p.get("limitations", "") or "Limitations not supplied.")),
        ("VALIDATION & DATA", str(p.get("validation_evidence", "") or "Validation evidence has not been supplied.")),
        ("REFERENCES", str(p.get("references", "") or "References not supplied.")),
    ]
    for key, _ in sections:
        if len(dict(sections)[key]) > 1800:
            raise ValueError(f"{key} text exceeds 1,800 characters; shorten it to preserve poster legibility.")
    title = str(p.get("title", "") or "Research title pending")
    authors = str(p.get("authors_affiliation", "") or "Authors and affiliation pending")
    data_label = str(p.get("data_provenance", "NONE") or "NONE").upper()
    poster_context = str(p.get("poster_context") or "SHOIR-IE Research Poster").strip()[:120] or "SHOIR-IE Research Poster"
    banner = "DRAFT - NOT VALIDATED FOR SUBMISSION" if draft else "READY FOR HUMAN REVIEW - NOT SUBMITTED"
    chart_labels = list(p.get("chart_labels") or [])
    chart_values = list(p.get("chart_values") or [])
    chart = None
    if chart_labels or chart_values:
        if len(chart_labels) != len(chart_values) or not 2 <= len(chart_labels) <= 10:
            raise ValueError("Poster chart needs 2 to 10 matching category labels and values.")
        if not str(p.get("chart_title", "") or "").strip() or not str(p.get("chart_source", "") or "").strip():
            raise ValueError("Poster chart needs a title and a source/evidence reference.")
        numeric_chart_values = []
        for index, value in enumerate(chart_values):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError(f"Poster chart value {index + 1} must be finite.")
            numeric_chart_values.append(number)
        if any(not str(label).strip() for label in chart_labels):
            raise ValueError("Poster chart categories cannot be blank.")
        chart = {
            "labels": [str(label).strip()[:40] for label in chart_labels],
            "values": numeric_chart_values,
            "title": str(p["chart_title"]).strip(),
            "series": str(p.get("chart_series_label") or "Value").strip()[:80],
            "source": str(p["chart_source"]).strip()[:180],
            "unit": str(p.get("chart_unit") or "").strip()[:60],
        }

    # Editable PowerPoint
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE

    presentation = Presentation()
    presentation.slide_width = Inches(30)
    presentation.slide_height = Inches(40)
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = RGBColor(250, 248, 244)

    def add_box(x: float, y: float, width: float, height: float, fill: tuple[int, int, int], line: tuple[int, int, int] = (225, 220, 212)):
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(width), Inches(height))
        shape.fill.solid(); shape.fill.fore_color.rgb = RGBColor(*fill)
        shape.line.color.rgb = RGBColor(*line)
        return shape

    def add_text(x: float, y: float, width: float, height: float, value: str, size: int, color: tuple[int, int, int], bold: bool = False, align=None):
        shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
        frame = shape.text_frame
        frame.clear(); frame.word_wrap = True
        # Keep every text box inside its editable shape. PowerPoint may shrink
        # long user-entered text to fit rather than silently clipping it.
        frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
        frame.margin_left = Inches(0.12); frame.margin_right = Inches(0.12)
        frame.margin_top = Inches(0.08); frame.margin_bottom = Inches(0.06)
        frame.vertical_anchor = MSO_ANCHOR.TOP
        paragraph = frame.paragraphs[0]
        paragraph.text = value
        paragraph.font.name = "Aptos"
        paragraph.font.size = Pt(size)
        paragraph.font.bold = bold
        paragraph.font.color.rgb = RGBColor(*color)
        if align is not None:
            paragraph.alignment = align
        return shape

    add_box(0.45, 0.4, 29.1, 4.7, (255, 255, 255), (194, 51, 61))
    add_box(0.45, 0.4, 0.18, 4.7, (166, 36, 50), (166, 36, 50))
    add_text(0.85, 0.68, 28.0, 1.75, title, 48, (45, 38, 35), True)
    add_text(0.88, 2.42, 27.8, 0.9, authors, 22, (95, 84, 77))
    add_text(0.88, 3.55, 27.8, 0.55, f"{poster_context} | Data provenance: {data_label}", 16, (116, 45, 52), True)
    add_text(0.88, 4.18, 27.8, 0.55, banner, 16, (166, 36, 50) if draft else (56, 98, 74), True)

    positions = [
        (0.55, 5.45, 14.15, 5.25),
        (15.3, 5.45, 14.15, 5.25),
        (0.55, 11.0, 14.15, 9.0),
        (15.3, 11.0, 14.15, 9.0),
        (0.55, 20.3, 14.15, 5.35),
        (15.3, 20.3, 14.15, 5.35),
        (0.55, 26.0, 14.15, 5.35),
        (15.3, 26.0, 14.15, 5.35),
    ]
    for (heading, body), (x, y, width, height) in zip(sections, positions):
        add_box(x, y, width, height, (255, 255, 255))
        add_text(x + 0.22, y + 0.16, width - 0.44, 0.55, heading, 22, (166, 36, 50), True)
        if heading == "RESULTS" and chart:
            add_text(x + 0.22, y + 0.86, width - 0.44, 2.0, body, 13, (48, 48, 48))
            chart_data = CategoryChartData()
            chart_data.categories = chart["labels"]
            chart_data.add_series(chart["series"], chart["values"])
            chart_frame = slide.shapes.add_chart(
                XL_CHART_TYPE.COLUMN_CLUSTERED,
                Inches(x + 0.28), Inches(y + 3.05), Inches(width - 0.56), Inches(5.1),
                chart_data,
            )
            chart_obj = chart_frame.chart
            chart_obj.has_title = True
            chart_obj.chart_title.text_frame.text = chart["title"]
            chart_obj.has_legend = False
            chart_obj.value_axis.has_major_gridlines = True
            add_text(x + 0.28, y + 8.35, width - 0.56, 0.4, f"Unit: {chart['unit'] or 'as reported'} | Source: {chart['source']}", 11, (90, 82, 75))
        else:
            add_text(x + 0.22, y + 0.86, width - 0.44, height - 1.0, body, 15, (48, 48, 48))

    add_box(0.55, 31.65, 28.9, 7.5, (245, 239, 231))
    add_text(0.82, 31.9, 28.2, 0.55, "RESEARCH INTEGRITY & EVIDENCE", 20, (166, 36, 50), True)
    note = str(p.get("validation_evidence", "") or "No independent validation evidence supplied.")
    source = str(p.get("data_source", "") or "Data source not documented.")
    disclaimer = (
        f"Data source: {source}\n"
        f"Provenance: {data_label}\n"
        "Synthetic, simulated, estimated or illustrative values must not be presented as real observations. "
        "A software calculation is not proof of operational effectiveness or causal impact."
    )
    add_text(0.82, 32.65, 13.7, 5.8, note, 14, (57, 57, 57))
    add_text(15.05, 32.65, 13.9, 5.8, disclaimer, 14, (57, 57, 57))
    pptx_buffer = io.BytesIO()
    presentation.save(pptx_buffer)

    # Print-ready PDF at exact 30 x 40 inches (2160 x 2880 points).
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_CENTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph

    width_pt, height_pt = 30 * inch, 40 * inch
    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=(width_pt, height_pt), pageCompression=0)
    pdf.setTitle(title[:200])
    pdf.setAuthor(authors[:200])
    pdf.setSubject(f"{poster_context} poster draft")
    pdf.setFillColor(colors.HexColor("#FAF8F4"))
    pdf.rect(0, 0, width_pt, height_pt, stroke=0, fill=1)

    def pdf_card(x_in: float, top_in: float, w_in: float, h_in: float, heading: str, body: str, body_size: int = 13):
        x = x_in * inch
        y = height_pt - (top_in + h_in) * inch
        w = w_in * inch
        h = h_in * inch
        pdf.setFillColor(colors.white)
        pdf.setStrokeColor(colors.HexColor("#E1DCD4"))
        pdf.roundRect(x, y, w, h, 10, stroke=1, fill=1)
        pdf.setFillColor(colors.HexColor("#A62432"))
        pdf.setFont("Helvetica-Bold", 17)
        pdf.drawString(x + 0.2 * inch, y + h - 0.42 * inch, heading)
        style = ParagraphStyle(
            "poster-body", fontName="Helvetica", fontSize=body_size,
            leading=body_size * 1.35, textColor=colors.HexColor("#303030"),
            alignment=TA_LEFT, spaceAfter=4,
        )
        paragraph = Paragraph(body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>"), style)
        avail_w = w - 0.4 * inch
        avail_h = h - 0.75 * inch
        p_w, p_h = paragraph.wrap(avail_w, avail_h)
        if p_h > avail_h:
            style.fontSize = max(9, body_size - 2)
            style.leading = style.fontSize * 1.28
            paragraph = Paragraph(body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>"), style)
            p_w, p_h = paragraph.wrap(avail_w, avail_h)
        if p_h > avail_h:
            raise ValueError(
                f"{heading} text does not fit the poster section at a readable minimum font size. "
                "Shorten the content before exporting; no text was clipped silently."
            )
        paragraph.drawOn(pdf, x + 0.2 * inch, y + h - 0.72 * inch - p_h)

    pdf.setFillColor(colors.white)
    pdf.setStrokeColor(colors.HexColor("#C2333D"))
    pdf.roundRect(0.45 * inch, height_pt - 5.1 * inch, 29.1 * inch, 4.7 * inch, 12, stroke=1, fill=1)
    pdf.setFillColor(colors.HexColor("#A62432"))
    pdf.rect(0.45 * inch, height_pt - 5.1 * inch, 0.18 * inch, 4.7 * inch, stroke=0, fill=1)
    title_style = ParagraphStyle(
        "poster-title", fontName="Helvetica-Bold", fontSize=30,
        leading=34, textColor=colors.HexColor("#2D2623"),
    )
    title_paragraph = Paragraph(
        title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
        title_style,
    )
    title_width, title_height = title_paragraph.wrap(28.0 * inch, 1.35 * inch)
    if title_height > 1.45 * inch:
        title_style.fontSize = 24
        title_style.leading = 27
        title_paragraph = Paragraph(
            title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
            title_style,
        )
        title_width, title_height = title_paragraph.wrap(28.0 * inch, 1.45 * inch)
    if title_height > 1.45 * inch:
        raise ValueError("Poster title is too long for the header. Shorten it before exporting to avoid clipping.")
    title_paragraph.drawOn(
        pdf, 0.88 * inch, height_pt - 0.7 * inch - title_height
    )

    author_style = ParagraphStyle(
        "poster-authors", fontName="Helvetica", fontSize=16,
        leading=20, textColor=colors.HexColor("#5F544D"),
    )
    author_paragraph = Paragraph(
        authors.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
        author_style,
    )
    _, author_height = author_paragraph.wrap(27.8 * inch, 0.68 * inch)
    if author_height > 0.72 * inch:
        author_style.fontSize = 12
        author_style.leading = 15
        author_paragraph = Paragraph(
            authors.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
            author_style,
        )
        _, author_height = author_paragraph.wrap(27.8 * inch, 0.72 * inch)
    if author_height > 0.72 * inch:
        raise ValueError("Author/affiliation text is too long for the poster header.")
    author_paragraph.drawOn(
        pdf, 0.9 * inch, height_pt - 2.52 * inch - author_height
    )

    pdf.setFont("Helvetica-Bold", 13)
    pdf.setFillColor(colors.HexColor("#742D34"))
    context_line = f"{poster_context} | Research poster | Data provenance: {data_label}"
    if pdf.stringWidth(context_line, "Helvetica-Bold", 13) > 27.5 * inch:
        raise ValueError("Poster context/provenance label is too long for the header.")
    pdf.drawString(0.9 * inch, height_pt - 3.45 * inch, context_line)
    pdf.setFillColor(colors.HexColor("#A62432" if draft else "#38624A"))
    if pdf.stringWidth(banner, "Helvetica-Bold", 13) > 27.5 * inch:
        raise ValueError("Poster readiness banner exceeds the header width.")
    pdf.drawString(0.9 * inch, height_pt - 4.35 * inch, banner)
    for (heading, body), (x, top, w, h) in zip(sections, positions):
        if heading == "RESULTS" and chart:
            pdf_card(x, top, w, 3.0, heading, body, 11)
            chart_left = x * inch + 0.65 * inch
            chart_bottom = height_pt - (top + 8.0) * inch
            chart_height = 4.25 * inch
            chart_width = (w - 1.3) * inch
            pdf.setStrokeColor(colors.HexColor("#9B9289"))
            minimum_value = min(0.0, min(chart["values"]))
            maximum_value = max(0.0, max(chart["values"]))
            value_range = maximum_value - minimum_value
            if value_range <= 0:
                value_range = 1.0
            zero_axis_y = chart_bottom + chart_height * (0.0 - minimum_value) / value_range
            pdf.line(chart_left, zero_axis_y, chart_left + chart_width, zero_axis_y)
            slot = chart_width / len(chart["values"])
            bar_width = slot * 0.52
            for index, (label, value) in enumerate(zip(chart["labels"], chart["values"])):
                value_y = chart_bottom + chart_height * (value - minimum_value) / value_range
                if value >= 0:
                    bar_y = zero_axis_y
                    bar_height = max(0.0, value_y - zero_axis_y)
                    value_label_y = min(chart_bottom + chart_height - 8, value_y + 5)
                else:
                    bar_y = value_y
                    bar_height = max(0.0, zero_axis_y - value_y)
                    value_label_y = max(chart_bottom + 4, value_y - 12)
                bar_x = chart_left + index * slot + (slot - bar_width) / 2
                pdf.setFillColor(colors.HexColor("#A62432"))
                pdf.rect(bar_x, bar_y, bar_width, bar_height, stroke=0, fill=1)
                pdf.setFillColor(colors.HexColor("#303030"))
                pdf.setFont("Helvetica", 9)
                pdf.drawCentredString(bar_x + bar_width / 2, value_label_y, f"{value:,.3g}")
                label_lines = textwrap.wrap(label, width=13)[:2]
                pdf.setFont("Helvetica", 8)
                for line_index, line in enumerate(label_lines):
                    pdf.drawCentredString(bar_x + bar_width / 2, chart_bottom - (0.18 + 0.13 * line_index) * inch, line[:24])
            pdf.setFont("Helvetica-Bold", 12)
            pdf.setFillColor(colors.HexColor("#A62432"))
            chart_title = chart["title"][:100] + (f" ({chart['unit']})" if chart["unit"] else "")
            chart_title_width = pdf.stringWidth(chart_title, "Helvetica-Bold", 12)
            if chart_title_width > chart_width:
                raise ValueError("Chart title is too wide for the results panel. Shorten it before exporting.")
            pdf.drawString(chart_left, chart_bottom + chart_height + 0.18 * inch, chart_title)
            pdf.setFont("Helvetica", 9)
            pdf.setFillColor(colors.HexColor("#5A524B"))
            pdf.drawString(chart_left, chart_bottom - 0.55 * inch, f"Source: {chart['source'][:160]}")
        else:
            pdf_card(x, top, w, h, heading, body, 12)
    # Integrity panel.
    px, ptop, pw, ph = 0.55, 31.65, 28.9, 7.5
    py = height_pt - (ptop + ph) * inch
    pdf.setFillColor(colors.HexColor("#F5EFE7"))
    pdf.roundRect(px * inch, py, pw * inch, ph * inch, 10, stroke=0, fill=1)
    pdf.setFillColor(colors.HexColor("#A62432"))
    pdf.setFont("Helvetica-Bold", 17)
    pdf.drawString((px + 0.27) * inch, height_pt - (ptop + 0.6) * inch, "RESEARCH INTEGRITY & EVIDENCE")
    pdf_card(px + 0.15, ptop + 0.85, 14.0, 6.2, "VALIDATION EVIDENCE", note, 11)
    pdf_card(px + 14.75, ptop + 0.85, 14.0, 6.2, "SOURCE & PROVENANCE", disclaimer, 11)
    pdf.showPage()
    pdf.save()

    return {"pptx": pptx_buffer.getvalue(), "pdf": pdf_buffer.getvalue(), "readiness": readiness}
