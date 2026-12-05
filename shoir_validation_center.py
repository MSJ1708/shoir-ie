"""Independent validation routines for source, project, optimization and statistics evidence."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
from typing import Any, Mapping

import numpy as np
import pandas as pd


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()


def _report(checks: list[dict[str, Any]], *, not_performed: list[str] | None = None) -> dict[str, Any]:
    failures = [item for item in checks if item.get("status") == "FAILED"]
    warnings = [item for item in checks if item.get("status") == "WARNING"]
    passed = [item for item in checks if item.get("status") == "PASSED"]
    pending = list(not_performed or [])
    if failures:
        status = "FAILED"
    elif warnings or pending:
        status = "REQUIRES_REVIEW"
    else:
        status = "PASSED_WITH_LIMITATIONS"
    return {
        "status": status,
        "confirmed_errors": failures,
        "warnings": warnings,
        "passed_checks": passed,
        "not_performed": pending,
        "counts": {
            "failed": len(failures),
            "warnings": len(warnings),
            "passed": len(passed),
            "not_performed": len(pending),
        },
        "interpretation": (
            "Independent structural/integrity checks are not proof of source authenticity, institutional permission, "
            "scientific validity, representative sampling or correct real-world process assumptions."
        ),
    }


def validate_project_evidence_integrity(
    project: Mapping[str, Any],
    *,
    authenticated_owner: str,
    source_files: Mapping[str, bytes],
) -> dict[str, Any]:
    """Verify owner association, immutable version fingerprints and attached file hashes."""
    checks: list[dict[str, Any]] = []
    owner = str(authenticated_owner or "").strip().casefold()
    project_owner = str(project.get("owner_lc") or "").strip().casefold()
    checks.append({
        "check": "project_owner",
        "status": "PASSED" if owner and project_owner == owner else "FAILED",
        "detail": "Project owner matches the current authenticated owner." if owner and project_owner == owner else "Project owner does not match the authenticated account.",
    })
    versions = project.get("versions") or []
    ordered = isinstance(versions, list) and bool(versions)
    if ordered:
        ordered = all(
            isinstance(item, Mapping) and int(item.get("version", 0)) == index
            for index, item in enumerate(versions, start=1)
        )
    checks.append({
        "check": "version_sequence",
        "status": "PASSED" if ordered else "FAILED",
        "detail": "Version sequence is contiguous and starts at 1." if ordered else "Version sequence is missing, malformed or out of order.",
    })
    verified_versions = 0
    if isinstance(versions, list):
        for item in versions:
            if not isinstance(item, Mapping):
                continue
            snapshot = item.get("content_snapshot")
            try:
                actual = _canonical_sha256(snapshot)
            except (TypeError, ValueError, OverflowError):
                actual = ""
            if actual and hmac.compare_digest(actual, str(item.get("sha256") or "")):
                verified_versions += 1
    checks.append({
        "check": "immutable_version_hashes",
        "status": "PASSED" if versions and verified_versions == len(versions) else "FAILED",
        "verified_versions": verified_versions,
        "total_versions": len(versions) if isinstance(versions, list) else 0,
        "detail": "Every immutable project snapshot matches its SHA-256 fingerprint." if versions and verified_versions == len(versions) else "One or more saved version snapshots failed integrity verification.",
    })
    current_content = project.get("content") or {}
    try:
        current_digest = _canonical_sha256(current_content)
    except (TypeError, ValueError, OverflowError):
        current_digest = ""
    latest_matches = bool(
        versions
        and current_digest
        and hmac.compare_digest(current_digest, str(project.get("current_sha256") or ""))
        and current_content == versions[-1].get("content_snapshot")
    )
    checks.append({
        "check": "current_version_matches_latest",
        "status": "PASSED" if latest_matches else "FAILED",
        "detail": "Current project content matches the latest immutable snapshot." if latest_matches else "Current content does not match the latest version record.",
    })

    source_metadata = current_content.get("source_files") or {}
    file_failures = []
    verified_files = 0
    if isinstance(source_metadata, Mapping):
        for file_id, metadata in source_metadata.items():
            raw = source_files.get(str(file_id))
            if not isinstance(raw, bytes):
                file_failures.append({"file_id": str(file_id), "reason": "FILE_NOT_AVAILABLE"})
                continue
            digest = hashlib.sha256(raw).hexdigest()
            if (
                not isinstance(metadata, Mapping)
                or digest != str(metadata.get("source_sha256") or "")
                or len(raw) != int(metadata.get("raw_bytes") or -1)
            ):
                file_failures.append({"file_id": str(file_id), "reason": "FINGERPRINT_OR_SIZE_MISMATCH"})
                continue
            verified_files += 1
    else:
        file_failures.append({"reason": "SOURCE_FILE_MANIFEST_MALFORMED"})
    checks.append({
        "check": "source_and_derived_file_fingerprints",
        "status": "PASSED" if not file_failures else "FAILED",
        "verified_files": verified_files,
        "total_files": len(source_metadata) if isinstance(source_metadata, Mapping) else 0,
        "failures": file_failures,
        "detail": "All attached source/derived bytes match their project manifests." if not file_failures else "One or more attached files are missing or do not match their hashes/byte lengths.",
    })

    missing_references = []
    if isinstance(current_content, Mapping):
        referenced = {
            str(item.get("file_id"))
            for item in current_content.get("datasets", [])
            if isinstance(item, Mapping) and item.get("file_id")
        }
        for item in current_content.get("generated_evidence", []):
            if not isinstance(item, Mapping):
                continue
            for field in ("source_file_id", "derived_file_id", "file_id"):
                if item.get(field):
                    referenced.add(str(item[field]))
        for item in current_content.get("analysis_records", []):
            if not isinstance(item, Mapping):
                continue
            for field in ("source_file_id", "output_file_id"):
                if item.get(field):
                    referenced.add(str(item[field]))
        missing_references = sorted(referenced - set(source_metadata))
    checks.append({
        "check": "evidence_reference_integrity",
        "status": "PASSED" if not missing_references else "FAILED",
        "missing_file_references": missing_references,
        "detail": "All dataset and generated-evidence references resolve to files in the project manifest." if not missing_references else "One or more evidence references do not resolve to a project file.",
    })
    return _report(
        checks,
        not_performed=[
            "Original source authenticity and data-owner permission cannot be verified by a file hash.",
            "Student authorship and contribution declarations are not independently authenticated.",
            "Scientific validity and correctness of the selected research method require qualified human review.",
        ],
    )


def validate_time_phased_network_solution(
    demand: pd.DataFrame,
    supplier_lanes: pd.DataFrame,
    result: Mapping[str, Any],
    *,
    scenario_id: str,
    total_budget: float | None = None,
) -> dict[str, Any]:
    """Independently recompute the critical feasibility checks on an optimizer result."""
    checks: list[dict[str, Any]] = []
    if not isinstance(result, Mapping) or not isinstance(result.get("orders"), pd.DataFrame) or not isinstance(result.get("inventory_plan"), pd.DataFrame):
        return _report([{
            "check": "optimizer_result_structure",
            "status": "FAILED",
            "detail": "Optimizer result does not contain the expected order and inventory tables.",
        }])
    orders = result["orders"].copy()
    inventory = result["inventory_plan"].copy()
    required_demand = {"sku", "location", "period", "scenario_id", "demand_qty", "initial_inventory", "service_level"}
    required_lanes = {"sku", "location", "supplier_id", "lead_time_periods", "supplier_capacity_per_period", "minimum_order_quantity", "order_multiple"}
    if not required_demand.issubset(demand.columns) or not required_lanes.issubset(supplier_lanes.columns):
        return _report([{
            "check": "input_schema",
            "status": "FAILED",
            "detail": "Original demand or supplier-lane input is missing required validation fields.",
        }])
    d = demand.loc[demand["scenario_id"].astype(str) == str(scenario_id)].copy()
    if d.empty:
        return _report([{
            "check": "scenario",
            "status": "FAILED",
            "detail": "Selected scenario has no original demand records.",
        }])
    if orders.empty:
        checks.append({
            "check": "order_rows",
            "status": "WARNING" if not result.get("recommended_decisions") else "PASSED",
            "detail": "No supplier orders are present in the returned solution.",
        })
    required_order_cols = {
        "sku", "location", "supplier_id", "order_period", "arrival_period",
        "lead_time_periods", "order_quantity", "order_multiple",
        "minimum_order_quantity", "supplier_capacity_per_period",
    }
    if not required_order_cols.issubset(orders.columns):
        return _report([{
            "check": "order_schema",
            "status": "FAILED",
            "detail": "Order table is missing fields required for independent verification.",
        }])

    if not orders.empty:
        multiples = pd.to_numeric(orders["order_quantity"], errors="coerce") / pd.to_numeric(orders["order_multiple"], errors="coerce")
        multiple_ok = bool(np.isfinite(multiples.to_numpy(dtype=float)).all() and np.allclose(multiples, np.round(multiples), atol=1e-6))
        minimum_ok = bool((orders["order_quantity"] + 1e-6 >= orders["minimum_order_quantity"]).all())
        lead_ok = bool((orders["arrival_period"] == orders["order_period"] + orders["lead_time_periods"]).all())
    else:
        multiple_ok = minimum_ok = lead_ok = True
    checks.extend([
        {"check": "order_multiples", "status": "PASSED" if multiple_ok else "FAILED", "detail": "Every order is an integer multiple of its lane quantity." if multiple_ok else "One or more orders violate their order multiples."},
        {"check": "minimum_order_quantity", "status": "PASSED" if minimum_ok else "FAILED", "detail": "Every non-zero order meets its minimum." if minimum_ok else "One or more orders are below minimum order quantity."},
        {"check": "lead_time_arrival", "status": "PASSED" if lead_ok else "FAILED", "detail": "Every arrival period equals order period plus supplier lead time." if lead_ok else "One or more order arrival periods are inconsistent with lead time."},
    ])

    capacity_errors = []
    for (supplier, period), group in orders.groupby(["supplier_id", "order_period"], sort=True):
        lane_capacity = supplier_lanes.loc[supplier_lanes["supplier_id"].astype(str) == str(supplier), "supplier_capacity_per_period"]
        if lane_capacity.empty:
            capacity_errors.append({"supplier": supplier, "period": int(period), "reason": "UNKNOWN_SUPPLIER"})
            continue
        capacity = float(pd.to_numeric(lane_capacity.iloc[0], errors="coerce"))
        used = float(pd.to_numeric(group["order_quantity"], errors="coerce").sum())
        if not math.isfinite(capacity) or used > capacity + 1e-6:
            capacity_errors.append({"supplier": supplier, "period": int(period), "used": used, "capacity": capacity})
    checks.append({
        "check": "supplier_capacity_by_period",
        "status": "PASSED" if not capacity_errors else "FAILED",
        "violations": capacity_errors,
        "detail": "Supplier capacity limits are met in every order period." if not capacity_errors else "Supplier capacity was exceeded or supplier records were missing.",
    })

    flow_errors = []
    for pair, group in inventory.groupby(["sku", "location"], sort=True):
        group = group.sort_values("period")
        demand_pair = d.loc[
            (d["sku"].astype(str) == str(pair[0])) &
            (d["location"].astype(str) == str(pair[1]))
        ].sort_values("period")
        if len(group) != len(demand_pair):
            flow_errors.append({"sku": pair[0], "location": pair[1], "reason": "PERIOD_COUNT_MISMATCH"})
            continue
        previous = float(demand_pair.iloc[0]["initial_inventory"])
        for (_, row), (_, input_row) in zip(group.iterrows(), demand_pair.iterrows()):
            incoming = float(orders.loc[
                (orders["sku"].astype(str) == str(pair[0]))
                & (orders["location"].astype(str) == str(pair[1]))
                & (orders["arrival_period"] == row["period"]),
                "order_quantity",
            ].sum()) if not orders.empty else 0.0
            expected = previous + incoming - float(input_row["demand_qty"]) + float(row["unmet_qty"])
            if (
                abs(float(row["arrivals"]) - incoming) > 1e-6
                or abs(float(row["ending_inventory"]) - expected) > 1e-6
                or float(row["ending_inventory"]) < -1e-6
                or float(row["unmet_qty"]) < -1e-6
                or float(row["unmet_qty"]) > float(input_row["demand_qty"]) + 1e-6
            ):
                flow_errors.append({
                    "sku": pair[0], "location": pair[1], "period": int(row["period"]),
                    "expected_arrivals": incoming, "reported_arrivals": float(row["arrivals"]),
                    "expected_ending": expected, "reported_ending": float(row["ending_inventory"]),
                })
            previous = float(row["ending_inventory"])
    checks.append({
        "check": "independent_inventory_flow",
        "status": "PASSED" if not flow_errors else "FAILED",
        "violations": flow_errors,
        "detail": "Inventory balances were independently recomputed period by period." if not flow_errors else "One or more period balances do not reconcile.",
    })

    service_errors = []
    for pair, group in inventory.groupby(["sku", "location"], sort=True):
        demand_pair = d.loc[
            (d["sku"].astype(str) == str(pair[0])) &
            (d["location"].astype(str) == str(pair[1]))
        ]
        total_demand = float(pd.to_numeric(demand_pair["demand_qty"], errors="coerce").sum())
        total_fulfilled = float(pd.to_numeric(group["fulfilled_qty"], errors="coerce").sum())
        target = float(pd.to_numeric(demand_pair["service_level"], errors="coerce").iloc[0])
        actual = total_fulfilled / total_demand if total_demand else 1.0
        if actual + 1e-6 < target:
            service_errors.append({"sku": pair[0], "location": pair[1], "actual": actual, "required": target})
    checks.append({
        "check": "service_level_by_sku_location",
        "status": "PASSED" if not service_errors else "FAILED",
        "violations": service_errors,
        "detail": "Every SKU/location meets its stated horizon service target." if not service_errors else "One or more service targets are not met.",
    })

    if total_budget is not None:
        purchase = float((orders["order_quantity"] * orders.get("unit_cost", 0)).sum()) if not orders.empty else 0.0
        checks.append({
            "check": "total_budget",
            "status": "PASSED" if purchase <= float(total_budget) + 1e-6 else "FAILED",
            "purchase_cost_recomputed": purchase,
            "budget": float(total_budget),
        })
    return _report(
        checks,
        not_performed=[
            "Native solver optimality is not independently proven by these arithmetic checks.",
            "Demand forecasts, source values, supplier promises, unit comparability and operational assumptions require human/source review.",
            "Transportation, transfers, expiry, stochastic demand and supplier disruption are not part of this optimizer's model.",
        ],
    )


def validate_statistical_evidence(record: Mapping[str, Any]) -> dict[str, Any]:
    """Check stored summary completeness and numeric validity without re-running a test."""
    result = record.get("result") if isinstance(record.get("result"), Mapping) else record
    checks = []
    try:
        p_value = float(result.get("p_value"))
        p_valid = math.isfinite(p_value) and 0 <= p_value <= 1
    except (TypeError, ValueError):
        p_valid = False
    checks.append({
        "check": "p_value_range",
        "status": "PASSED" if p_valid else "FAILED",
        "detail": "p-value is finite and in [0,1]." if p_valid else "Stored p-value is missing or outside [0,1].",
    })
    interval = result.get("confidence_interval")
    interval_valid = False
    if isinstance(interval, (list, tuple)) and len(interval) == 2:
        try:
            lower, upper = float(interval[0]), float(interval[1])
            interval_valid = math.isfinite(lower) and math.isfinite(upper) and lower <= upper
        except (TypeError, ValueError):
            interval_valid = False
    checks.append({
        "check": "confidence_interval",
        "status": "PASSED" if interval_valid else "WARNING",
        "detail": "Stored confidence interval is ordered and finite." if interval_valid else "No finite ordered confidence interval was stored; inspect method output.",
    })
    sample_sizes = result.get("sample_sizes")
    sample_valid = isinstance(sample_sizes, Mapping) and all(
        isinstance(value, (int, float)) and int(value) >= 2
        for value in sample_sizes.values()
    )
    checks.append({
        "check": "sample_sizes",
        "status": "PASSED" if sample_valid else "WARNING",
        "detail": "Group sample sizes are at least two." if sample_valid else "Group sample sizes are not fully available or are smaller than two.",
    })
    return _report(
        checks,
        not_performed=[
            "The original observation-level dataset was not re-run by this metadata check.",
            "Independence, sampling representativeness, measurement validity, model assumptions and causal interpretation require substantive review.",
        ],
    )
