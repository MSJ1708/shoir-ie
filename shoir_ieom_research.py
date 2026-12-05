"""Evidence-first intake and provenance helpers for university and organisational operations research.

These helpers check supplied data structure. They do not authenticate sources,
certify institutional permission, or validate an operational model.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

import pandas as pd

PROVENANCE_TYPES = ("REAL", "IMPORTED", "MANUAL", "SYNTHETIC", "SIMULATED", "ESTIMATED", "STALE")
CONFIDENTIALITY_LEVELS = ("PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED")
TEMPLATE_DEFINITIONS: dict[str, dict[str, Any]] = {
    "inventory_movements": {
        "label": "Inventory movements", "filename": "inventory_movements_template.csv",
        "required": ["movement_id", "item_id", "event_date", "event_type", "quantity", "unit", "location"],
        "optional": ["item_description", "category", "expiry_date", "supplier_id", "unit_cost", "currency", "source_record_id", "notes"],
        "key": "movement_id", "dates": ["event_date", "expiry_date"],
        "numeric": ["quantity", "unit_cost"], "item": "item_id", "unit": "unit",
        "sample": ["SYN-MOV-001", "SYN-ITEM-A", "2026-09-01", "OPENING_BALANCE", 120, "each", "STORE-A", "Synthetic gloves", "PPE", "", "SYN-SUP-01", 0.45, "SAR", "SYN-SRC-001", "SYNTHETIC demonstration row"],
    },
    "purchase_orders": {
        "label": "Purchase orders and supplier lead times", "filename": "purchase_orders_template.csv",
        "required": ["po_id", "item_id", "supplier_id", "order_date", "order_quantity", "unit", "requested_delivery_date"],
        "optional": ["actual_delivery_date", "received_quantity", "unit_purchase_price", "currency", "minimum_order_quantity", "order_multiple", "purchase_order_status", "source_record_id", "notes"],
        "key": "po_id", "dates": ["order_date", "requested_delivery_date", "actual_delivery_date"],
        "numeric": ["order_quantity", "received_quantity", "unit_purchase_price", "minimum_order_quantity", "order_multiple"], "item": "item_id", "unit": "unit",
        "sample": ["SYN-PO-001", "SYN-ITEM-A", "SYN-SUP-01", "2026-09-02", 40, "each", "2026-09-07", "2026-09-06", 40, 0.45, "SAR", 20, 10, "RECEIVED", "SYN-PO-SRC-001", "SYNTHETIC demonstration row"],
    },
    "stockout_events": {
        "label": "Stockout and backorder events", "filename": "stockout_events_template.csv",
        "required": ["event_id", "item_id", "location", "event_start", "requested_quantity", "fulfilled_quantity", "unit"],
        "optional": ["event_end", "backorder_quantity", "lost_demand_quantity", "source_record_id", "notes"],
        "key": "event_id", "dates": ["event_start", "event_end"],
        "numeric": ["requested_quantity", "fulfilled_quantity", "backorder_quantity", "lost_demand_quantity"], "item": "item_id", "unit": "unit",
        "sample": ["SYN-STK-001", "SYN-ITEM-B", "STORE-B", "2026-09-08T09:00:00", 20, 8, "box", "2026-09-08T17:00:00", 12, 0, "SYN-STK-SRC-001", "SYNTHETIC demonstration row"],
    },
}


def _csv_bytes(rows: Sequence[Sequence[Any]]) -> bytes:
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows(rows)
    return stream.getvalue().encode("utf-8")


def build_supply_chain_template_bundle() -> bytes:
    """Return blank CSV templates and a separate, explicitly synthetic example."""
    readme = [
        "SHOIR-IE — university and organisational operations research data templates", "",
        "These templates do not prove that a university case has been approved or completed.",
        "Obtain permission from the professor/university and data owner before collecting real records.",
        "Do not include patient, student, employee, personal, restricted or commercially sensitive data.",
        "Use anonymised IDs; keep any re-identification key outside SHOIR-IE.",
        "Preserve raw source exports and document transformations and exclusions.",
        "Dates: ISO 8601. Quantities: state units. Leave unavailable optional fields blank.",
        "SYNTHETIC example rows are fabricated and must never be reported as university observations.", "",
    ]
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, spec in TEMPLATE_DEFINITIONS.items():
            headers = spec["required"] + spec["optional"]
            readme.extend([spec["label"], "Essential: " + ", ".join(spec["required"]), "Optional: " + ", ".join(spec["optional"]), ""])
            archive.writestr(spec["filename"], _csv_bytes([headers]))
        readme.extend(["Minimum workflow: permission → preserve source → anonymise → collect → quality check → provenance → baseline → method → validation."])
        archive.writestr("README_DATA_COLLECTION.txt", "\n".join(readme) + "\n")
        inv = TEMPLATE_DEFINITIONS["inventory_movements"]
        archive.writestr("synthetic_example_inventory_movements.csv", _csv_bytes([inv["required"] + inv["optional"], inv["sample"]]))
    return output.getvalue()


def find_duplicate_csv_headers(source_bytes: bytes) -> list[str]:
    """Return repeated first-row CSV headers before pandas can mangle their names."""
    try:
        text = source_bytes.decode("utf-8-sig")
        header = next(csv.reader(io.StringIO(text, newline="")), [])
    except (UnicodeDecodeError, csv.Error, StopIteration):
        return []
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in header:
        label = str(value).strip()
        if label in seen:
            duplicates.add(label)
        seen.add(label)
    return sorted(duplicates)


def _nonblank(series: pd.Series) -> pd.Series:
    return series.notna() & series.astype(str).str.strip().ne("")


def validate_supply_chain_dataset(frame: pd.DataFrame, template_type: str) -> dict[str, Any]:
    """Non-destructively check columns, keys, dates, quantities and unit consistency."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("frame must be a pandas DataFrame")
    if template_type not in TEMPLATE_DEFINITIONS:
        raise ValueError(f"Unsupported template_type: {template_type}")
    spec = TEMPLATE_DEFINITIONS[template_type]
    cols = [str(c) for c in frame.columns]
    missing = [c for c in spec["required"] if c not in cols]
    duplicate_cols = sorted({c for c in cols if cols.count(c) > 1})
    errors: list[str] = []
    warnings: list[str] = []
    if missing: errors.append("Missing required columns: " + ", ".join(missing))
    if duplicate_cols: errors.append("Duplicate column names: " + ", ".join(duplicate_cols))
    if frame.empty: errors.append("Dataset contains no observations.")
    duplicate_rows = int(frame.duplicated().sum()) if not frame.empty else 0
    if duplicate_rows: warnings.append(f"{duplicate_rows} exact duplicate row(s); none removed.")

    key = spec["key"]
    blank_keys = duplicate_keys = 0
    if key in frame.columns and cols.count(key) == 1:
        key_values = frame[key]
        nonblank = _nonblank(key_values)
        blank_keys = int((~nonblank).sum())
        duplicate_keys = int(key_values.loc[nonblank].astype(str).str.strip().duplicated().sum())
        if blank_keys: errors.append(f"{blank_keys} blank {key} value(s).")
        if duplicate_keys: errors.append(f"{duplicate_keys} duplicate {key} value(s).")

    parsed: dict[str, pd.Series] = {}
    invalid_dates: dict[str, int] = {}
    for name in spec["dates"]:
        if name not in frame.columns or cols.count(name) != 1: continue
        values = pd.to_datetime(frame[name], errors="coerce", utc=True)
        bad = int((_nonblank(frame[name]) & values.isna()).sum())
        parsed[name] = values
        if bad:
            invalid_dates[name] = bad
            errors.append(f"{bad} invalid date/time value(s) in {name}.")

    invalid_numeric: dict[str, int] = {}
    negative_values: dict[str, int] = {}
    for name in spec["numeric"]:
        if name not in frame.columns or cols.count(name) != 1: continue
        numeric = pd.to_numeric(frame[name], errors="coerce")
        bad = int((_nonblank(frame[name]) & numeric.isna()).sum())
        neg = int((numeric.dropna() < 0).sum())
        if bad:
            invalid_numeric[name] = bad
            errors.append(f"{bad} non-numeric value(s) in {name}.")
        if neg:
            negative_values[name] = neg
            errors.append(f"{neg} negative value(s) in {name}.")

    date_order: dict[str, int] = {}
    pairs = []
    if template_type == "purchase_orders": pairs = [("order_date", "requested_delivery_date", "requested_delivery_before_order"), ("order_date", "actual_delivery_date", "actual_delivery_before_order")]
    elif template_type == "stockout_events": pairs = [("event_start", "event_end", "event_end_before_start")]
    elif template_type == "inventory_movements": pairs = [("event_date", "expiry_date", "expiry_before_event")]
    for earlier, later, label in pairs:
        if earlier in parsed and later in parsed:
            count = int((parsed[later] < parsed[earlier]).fillna(False).sum())
            if count:
                date_order[label] = count
                (warnings if label == "expiry_before_event" else errors).append(f"{count} date-order issue(s): {label}.")

    fulfillment_issues = 0
    if template_type == "stockout_events" and {"requested_quantity", "fulfilled_quantity"} <= set(frame.columns) and cols.count("requested_quantity") == 1 and cols.count("fulfilled_quantity") == 1:
        req = pd.to_numeric(frame["requested_quantity"], errors="coerce")
        fulfilled = pd.to_numeric(frame["fulfilled_quantity"], errors="coerce")
        fulfillment_issues = int((fulfilled > req).fillna(False).sum())
        if fulfillment_issues: errors.append(f"{fulfillment_issues} fulfilled quantity value(s) exceed requested quantity.")

    unit_mismatches = 0
    item, unit = spec["item"], spec["unit"]
    if item in frame.columns and unit in frame.columns and cols.count(item) == 1 and cols.count(unit) == 1:
        subset = frame.loc[_nonblank(frame[item]) & _nonblank(frame[unit]), [item, unit]].copy()
        if not subset.empty:
            subset["_item"] = subset[item].astype(str).str.strip().str.casefold()
            subset["_unit"] = subset[unit].astype(str).str.strip().str.casefold()
            unit_mismatches = int((subset.groupby("_item")["_unit"].nunique() > 1).sum())
            if unit_mismatches: warnings.append(f"{unit_mismatches} item identifier(s) appear with multiple units.")

    missing_cells = int(frame.isna().sum().sum()) + sum(
        int(frame.iloc[:, i].astype(str).str.strip().eq("").sum())
        for i in range(len(frame.columns))
    )
    if missing_cells: warnings.append(f"{missing_cells} missing cell(s); review required versus optional fields.")
    status = "BLOCKED" if errors else ("REVIEW" if warnings else "IMPORT_READY")
    return {
        "status": status, "template_type": template_type, "row_count": int(len(frame)),
        "column_count": int(len(frame.columns)), "required_columns_missing": missing,
        "duplicate_column_names": duplicate_cols, "duplicate_exact_rows": duplicate_rows,
        "blank_key_rows": blank_keys, "duplicate_key_rows": duplicate_keys,
        "missing_cells": missing_cells, "invalid_dates_by_column": invalid_dates,
        "invalid_numeric_by_column": invalid_numeric, "negative_values_by_column": negative_values,
        "date_order_issues": date_order, "fulfillment_issues": fulfillment_issues,
        "items_with_unit_mismatch": unit_mismatches, "errors": errors, "warnings": warnings,
        "records_modified_or_removed": 0,
        "interpretation": "IMPORT_READY means template checks found no blocking issue. It does not establish provenance, research validity, model validity, or operational effectiveness.",
    }


def build_dataset_manifest(
    frame: pd.DataFrame, *, dataset_name: str, description: str, source: str,
    provenance: str, owner: str = "", observation_period: str = "",
    data_dictionary: Mapping[str, Any] | None = None, preprocessing: str = "None recorded",
    exclusions: str = "None recorded", confidentiality: str = "INTERNAL",
    source_file_name: str = "", source_bytes: bytes | None = None, dataset_version: str = "1.0",
    permission_reference: str = "", collection_method: str = "",
    created_at_utc: str | None = None,
) -> dict[str, Any]:
    """Create a traceable manifest; metadata truth remains the submitter's responsibility."""
    if not isinstance(frame, pd.DataFrame): raise TypeError("frame must be a pandas DataFrame")
    absent = [name for name, value in (("dataset_name", dataset_name), ("description", description), ("source", source)) if not str(value or "").strip()]
    if absent: raise ValueError("Required metadata missing: " + ", ".join(absent))
    provenance = str(provenance or "").strip().upper()
    confidentiality = str(confidentiality or "").strip().upper()
    if provenance not in PROVENANCE_TYPES: raise ValueError("Invalid provenance classification")
    if confidentiality not in CONFIDENTIALITY_LEVELS: raise ValueError("Invalid confidentiality classification")
    canonical = frame.to_csv(index=False, na_rep="<NA>", lineterminator="\n").encode("utf-8")
    raw = source_bytes if source_bytes is not None else canonical
    dictionary = {}
    for col in frame.columns:
        item = (data_dictionary or {}).get(str(col), {})
        dictionary[str(col)] = {"meaning": str(item.get("meaning", "Not documented")) if isinstance(item, Mapping) else str(item or "Not documented"), "unit": str(item.get("unit", "unspecified")) if isinstance(item, Mapping) else "unspecified"}
    manifest = {
        "manifest_schema": "shoir-research-dataset-manifest/v1", "dataset_name": dataset_name.strip(),
        "description": description.strip(), "source": source.strip(), "owner": owner.strip(),
        "provenance": provenance, "observation_period": observation_period.strip(),
        "permission_reference": str(permission_reference or "").strip(),
        "permission_reference_status": "USER_SUPPLIED_REFERENCE_NOT_VERIFIED" if str(permission_reference or "").strip() else "NOT_DOCUMENTED",
        "collection_method": str(collection_method or "").strip(),
        "source_file_name": source_file_name.strip(), "dataset_version": dataset_version.strip() or "1.0",
        "created_at_utc": created_at_utc or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "confidentiality": confidentiality, "row_count": int(len(frame)), "column_count": int(len(frame.columns)),
        "columns": [{"name": str(c), "dtype": str(frame.iloc[:, i].dtype)} for i, c in enumerate(frame.columns)],
        "data_dictionary": dictionary, "missing_values_by_column": {str(c): int(frame.iloc[:, i].isna().sum()) for i, c in enumerate(frame.columns)},
        "duplicate_exact_rows": int(frame.duplicated().sum()) if not frame.empty else 0,
        "preprocessing": preprocessing or "None recorded", "excluded_records": exclusions or "None recorded",
        "source_bytes_sha256": hashlib.sha256(raw).hexdigest(),
        "hash_basis": "original uploaded bytes" if source_bytes is not None else "canonical DataFrame CSV bytes",
        "integrity_note": "SHA-256 identifies these bytes; it does not authenticate the source or prove the data are genuine.",
    }
    packed = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")
    manifest["manifest_sha256"] = hashlib.sha256(packed).hexdigest()
    return manifest


def build_dataset_evidence_bundle(*, source_bytes: bytes, source_file_name: str, manifest: Mapping[str, Any], quality_report: Mapping[str, Any]) -> bytes:
    """Package byte-identical source and JSON evidence; no source rows are changed."""
    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(source_file_name).split("/")[-1].split("\\")[-1]).strip("._") or "source.csv"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("source_original/" + safe_name, source_bytes)
        archive.writestr("evidence/provenance_manifest.json", json.dumps(dict(manifest), indent=2, ensure_ascii=False, default=str) + "\n")
        archive.writestr("evidence/data_quality_report.json", json.dumps(dict(quality_report), indent=2, ensure_ascii=False, default=str) + "\n")
        archive.writestr("evidence/README.txt", "Original source bytes are preserved. Diagnostics are non-destructive and do not certify source authenticity, research validity or model validity. Review permission and confidentiality before sharing.\n")
    return output.getvalue()
