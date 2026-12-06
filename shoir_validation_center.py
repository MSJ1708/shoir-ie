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
    latest_version = versions[-1] if isinstance(versions, list) and versions and isinstance(versions[-1], Mapping) else {}
    latest_matches = bool(
        latest_version
        and current_digest
        and hmac.compare_digest(current_digest, str(project.get("current_sha256") or ""))
        and current_content == latest_version.get("content_snapshot")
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
    if not isinstance(result, Mapping):
        return _report([{
            "check": "optimizer_result_structure",
            "status": "FAILED",
            "detail": "Optimizer result is not a mapping.",
        }])
    checks.append({
        "check": "solver_optimality",
        "status": "PASSED" if result.get("solver_status") == 0 and result.get("status") == "OPTIMAL" else "FAILED",
        "detail": "Solver reported an optimal solution." if result.get("solver_status") == 0 and result.get("status") == "OPTIMAL" else "Solver did not report a verified optimal status.",
    })
    if (
        not isinstance(result.get("orders"), pd.DataFrame)
        or not isinstance(result.get("inventory_plan"), pd.DataFrame)
    ):
        checks.append({
            "check": "optimizer_result_tables",
            "status": "FAILED",
            "detail": "Optimizer result does not contain the expected order and inventory tables.",
        })
        return _report(checks)
    orders = result["orders"].copy()
    inventory = result["inventory_plan"].copy()
    required_demand = {
        "sku", "location", "period", "scenario_id", "cost_currency",
        "unit", "demand_qty", "initial_inventory", "service_level",
    }
    required_lanes = {
        "sku", "location", "supplier_id", "unit", "currency", "unit_cost",
        "lead_time_periods", "supplier_capacity_per_period",
        "minimum_order_quantity", "order_multiple",
    }
    if not required_demand.issubset(demand.columns) or not required_lanes.issubset(supplier_lanes.columns):
        return _report(checks + [{
            "check": "input_schema",
            "status": "FAILED",
            "detail": "Original demand or supplier-lane input is missing required validation fields.",
        }])
    d = demand.loc[demand["scenario_id"].astype(str) == str(scenario_id)].copy()
    if d.empty:
        return _report(checks + [{
            "check": "scenario",
            "status": "FAILED",
            "detail": "Selected scenario has no original demand records.",
        }])
    demand_currencies = sorted(
        d["cost_currency"].astype(str).str.strip().str.upper().unique().tolist()
    )
    lane_currencies = sorted(
        supplier_lanes["currency"].astype(str).str.strip().str.upper().unique().tolist()
    )
    currency_ok = (
        len(demand_currencies) == 1
        and demand_currencies == lane_currencies
        and bool(demand_currencies[0])
        and "NAN" not in demand_currencies
    )
    checks.append({
        "check": "cost_currency_consistency",
        "status": "PASSED" if currency_ok else "FAILED",
        "demand_currency": demand_currencies,
        "supplier_lane_currencies": lane_currencies,
        "detail": "Demand carrying/shortage costs and supplier costs share one declared currency." if currency_ok else "Selected scenario and supplier costs do not use one common declared currency.",
    })
    demand_units = sorted(d["unit"].astype(str).str.strip().unique().tolist())
    lane_units = sorted(supplier_lanes["unit"].astype(str).str.strip().unique().tolist())
    unit_ok = (
        len(demand_units) == 1
        and demand_units == lane_units
        and bool(demand_units[0])
        and "NAN" not in demand_units
    )
    checks.append({
        "check": "quantity_unit_consistency",
        "status": "PASSED" if unit_ok else "FAILED",
        "demand_unit": demand_units,
        "supplier_lane_units": lane_units,
        "detail": "Selected demand and shared capacity use one explicit quantity unit." if unit_ok else "Demand and supplier capacity do not use one common declared quantity unit.",
    })
    required_order_cols = {
        "sku", "location", "supplier_id", "order_period", "arrival_period",
        "lead_time_periods", "order_quantity", "order_multiple",
        "minimum_order_quantity", "supplier_capacity_per_period", "unit_cost", "currency", "unit",
    }
    if not required_order_cols.issubset(orders.columns):
        return _report(checks + [{
            "check": "order_schema",
            "status": "FAILED",
            "detail": "Order table is missing fields required for independent verification.",
        }])
    required_inventory_cols = {
        "sku", "location", "period", "opening_inventory", "arrivals", "demand_qty",
        "fulfilled_qty", "unmet_qty", "ending_inventory", "service_level",
    }
    if not required_inventory_cols.issubset(inventory.columns):
        return _report(checks + [{
            "check": "inventory_schema",
            "status": "FAILED",
            "detail": "Inventory plan is missing fields required for independent verification.",
        }])

    demand_pair_periods = {
        (str(row["sku"]), str(row["location"]), int(row["period"]))
        for row in d.to_dict("records")
    }
    inventory_pair_periods = {
        (str(row["sku"]), str(row["location"]), int(row["period"]))
        for row in inventory.to_dict("records")
    }
    checks.append({
        "check": "demand_inventory_panel",
        "status": "PASSED" if demand_pair_periods == inventory_pair_periods else "FAILED",
        "detail": "Inventory output covers exactly the selected demand SKU/location/period panel." if demand_pair_periods == inventory_pair_periods else "Inventory output does not match the selected demand panel.",
    })

    lane_lookup = {
        (str(row["sku"]), str(row["location"]), str(row["supplier_id"])): row
        for row in supplier_lanes.to_dict("records")
    }
    lane_errors = []
    for row in orders.to_dict("records"):
        key = (str(row["sku"]), str(row["location"]), str(row["supplier_id"]))
        lane = lane_lookup.get(key)
        if lane is None:
            lane_errors.append({"order": key, "reason": "UNKNOWN_SUPPLIER_LANE"})
            continue
        for output_key, source_key in (
            ("unit", "unit"),
            ("currency", "currency"),
            ("unit_cost", "unit_cost"),
            ("lead_time_periods", "lead_time_periods"),
            ("minimum_order_quantity", "minimum_order_quantity"),
            ("order_multiple", "order_multiple"),
            ("supplier_capacity_per_period", "supplier_capacity_per_period"),
        ):
            try:
                if source_key in {"currency", "unit"}:
                    matches = (
                        str(row[output_key]).strip().upper()
                        == str(lane[source_key]).strip().upper()
                    )
                else:
                    matches = abs(float(row[output_key]) - float(lane[source_key])) <= 1e-6
                if not matches:
                    lane_errors.append({
                        "order": key,
                        "field": output_key,
                        "reported": row[output_key],
                        "input": lane[source_key],
                    })
            except (TypeError, ValueError):
                lane_errors.append({"order": key, "field": output_key, "reason": "INVALID_VALUE"})
    checks.append({
        "check": "supplier_lane_input_consistency",
        "status": "PASSED" if not lane_errors else "FAILED",
        "violations": lane_errors,
        "detail": "Every chosen lane exists and its costs, lead time, capacity and order rules match the input." if not lane_errors else "One or more order decisions do not match the supplied supplier lane.",
    })

    if not orders.empty:
        quantities = pd.to_numeric(orders["order_quantity"], errors="coerce")
        multiples = quantities / pd.to_numeric(orders["order_multiple"], errors="coerce")
        multiple_ok = bool(
            np.isfinite(multiples.to_numpy(dtype=float)).all()
            and np.allclose(multiples, np.round(multiples), atol=1e-6)
        )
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
    suppliers = sorted(supplier_lanes["supplier_id"].astype(str).unique().tolist())
    periods = sorted(pd.to_numeric(d["period"], errors="raise").astype(int).unique().tolist())
    for supplier in suppliers:
        supplier_lanes_for_id = supplier_lanes.loc[
            supplier_lanes["supplier_id"].astype(str) == supplier
        ]
        caps = pd.to_numeric(supplier_lanes_for_id["supplier_capacity_per_period"], errors="coerce").dropna().unique()
        if len(caps) != 1:
            capacity_errors.append({"supplier": supplier, "reason": "INCONSISTENT_OR_MISSING_CAPACITY"})
            continue
        cap = float(caps[0])
        for period in periods:
            used = float(pd.to_numeric(
                orders.loc[
                    (orders["supplier_id"].astype(str) == supplier)
                    & (orders["order_period"] == period),
                    "order_quantity",
                ],
                errors="coerce",
            ).sum()) if not orders.empty else 0.0
            if used > cap + 1e-6:
                capacity_errors.append({
                    "supplier": supplier, "period": int(period),
                    "used": used, "capacity": cap,
                })
    checks.append({
        "check": "supplier_capacity_by_period",
        "status": "PASSED" if not capacity_errors else "FAILED",
        "violations": capacity_errors,
        "detail": "Supplier capacity limits are met in every order period." if not capacity_errors else "Supplier capacity was exceeded or supplier capacity data was inconsistent.",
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
                abs(float(row["opening_inventory"]) - previous) > 1e-6
                or abs(float(row["arrivals"]) - incoming) > 1e-6
                or abs(float(row["demand_qty"]) - float(input_row["demand_qty"])) > 1e-6
                or abs(float(row["ending_inventory"]) - expected) > 1e-6
                or abs(float(row["fulfilled_qty"]) - (float(input_row["demand_qty"]) - float(row["unmet_qty"]))) > 1e-6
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

    if "storage_capacity_units" in d.columns:
        storage_errors = []
        for location, group in d.groupby("location", sort=True):
            capacities = pd.to_numeric(group["storage_capacity_units"], errors="coerce").dropna().unique()
            if len(capacities) > 1:
                storage_errors.append({"location": str(location), "reason": "INCONSISTENT_STORAGE_CAPACITY"})
                continue
            if len(capacities) == 1:
                for period in periods:
                    used = float(inventory.loc[
                        (inventory["location"].astype(str) == str(location))
                        & (inventory["period"] == period),
                        "ending_inventory",
                    ].sum())
                    if used > float(capacities[0]) + 1e-6:
                        storage_errors.append({
                            "location": str(location), "period": int(period),
                            "used": used, "capacity": float(capacities[0]),
                        })
        checks.append({
            "check": "storage_capacity_by_location_period",
            "status": "PASSED" if not storage_errors else "FAILED",
            "violations": storage_errors,
        })

    purchase_cost = float((orders["order_quantity"] * orders["unit_cost"]).sum()) if not orders.empty else 0.0
    if total_budget is not None:
        checks.append({
            "check": "total_budget",
            "status": "PASSED" if purchase_cost <= float(total_budget) + 1e-6 else "FAILED",
            "purchase_cost_recomputed": purchase_cost,
            "budget": float(total_budget),
        })
    reported_purchase = float((result.get("cost_components") or {}).get("purchase_cost") or 0.0)
    checks.append({
        "check": "purchase_cost_reconciliation",
        "status": "PASSED" if abs(reported_purchase - purchase_cost) <= 1e-6 else "FAILED",
        "recomputed": purchase_cost,
        "reported": reported_purchase,
    })
    inventory_lookup = {
        (str(row["sku"]), str(row["location"]), int(row["period"])): row
        for row in d.to_dict("records")
    }
    holding_cost_recomputed = 0.0
    shortage_cost_recomputed = 0.0
    for row in inventory.to_dict("records"):
        input_row = inventory_lookup.get(
            (str(row["sku"]), str(row["location"]), int(row["period"]))
        )
        if input_row is None:
            continue
        holding_cost_recomputed += (
            float(row["ending_inventory"]) * float(input_row["holding_cost_per_unit"])
        )
        shortage_cost_recomputed += (
            float(row["unmet_qty"]) * float(input_row["shortage_penalty_per_unit"])
        )
    recomputed_objective = purchase_cost + holding_cost_recomputed + shortage_cost_recomputed
    cost_components = result.get("cost_components") or {}
    reported_total = float(cost_components.get("total_cost") or 0.0)
    reported_holding = float(cost_components.get("holding_cost") or 0.0)
    reported_shortage = float(cost_components.get("shortage_penalty") or 0.0)
    reported_objective = float(result.get("objective_value") or 0.0)
    objective_ok = all(
        abs(left - right) <= 1e-6
        for left, right in (
            (holding_cost_recomputed, reported_holding),
            (shortage_cost_recomputed, reported_shortage),
            (recomputed_objective, reported_total),
            (recomputed_objective, reported_objective),
        )
    )
    checks.append({
        "check": "objective_and_cost_component_reconciliation",
        "status": "PASSED" if objective_ok else "FAILED",
        "purchase_cost": purchase_cost,
        "holding_cost_recomputed": holding_cost_recomputed,
        "shortage_cost_recomputed": shortage_cost_recomputed,
        "total_cost_recomputed": recomputed_objective,
        "objective_value_reported": reported_objective,
        "detail": "Purchase, holding and shortage costs reconcile independently with the reported MILP objective." if objective_ok else "Reported cost components or solver objective do not reconcile with the output tables.",
    })

    return _report(
        checks,
        not_performed=[
            "Native solver optimality is not independently proven by arithmetic checks.",
            "Demand forecasts, source values, supplier promises, unit comparability and operational assumptions require source/human review.",
            "Transportation, inter-location transfers, expiry, stochastic demand and supplier disruption are not included in this optimizer's model.",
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



def _numbers_match(left: Any, right: Any, *, tolerance: float = 1e-8) -> bool:
    try:
        left_number = float(left)
        right_number = float(right)
        if math.isnan(left_number) and math.isnan(right_number):
            return True
        return math.isfinite(left_number) and math.isfinite(right_number) and math.isclose(
            left_number, right_number, rel_tol=tolerance, abs_tol=tolerance
        )
    except (TypeError, ValueError):
        return left == right


def validate_analysis_reproducibility(
    frame: pd.DataFrame,
    record: Mapping[str, Any],
) -> dict[str, Any]:
    """Re-run a saved supported analysis against its exact dataset and compare results.

    This verifies that the recorded calculation is reproducible from the current
    project dataset. It does not independently validate the mathematical method,
    study design, sampling, units, research assumptions or scientific conclusion.
    """
    from shoir_research_data import (
        run_before_after_analysis,
        run_correlation_analysis,
        run_holdout_regression,
        run_two_group_analysis,
        safe_csv_bytes,
        summarize_numeric_columns,
    )

    checks: list[dict[str, Any]] = []
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return _report([{
            "check": "source_dataset_available",
            "status": "FAILED",
            "detail": "The original project dataset is missing or empty.",
        }])
    if not isinstance(record, Mapping):
        return _report([{
            "check": "analysis_record_structure",
            "status": "FAILED",
            "detail": "Saved analysis record is not a mapping.",
        }])

    saved_source_hash = str(record.get("data_sha256") or "")
    current_source_hash = hashlib.sha256(safe_csv_bytes(frame)).hexdigest()
    source_ok = bool(
        saved_source_hash
        and hmac.compare_digest(saved_source_hash, current_source_hash)
    )
    checks.append({
        "check": "source_dataset_fingerprint",
        "status": "PASSED" if source_ok else "FAILED",
        "saved_sha256": saved_source_hash,
        "current_sha256": current_source_hash,
        "detail": "The selected project dataset matches the saved analysis fingerprint." if source_ok else "The selected dataset differs from the source fingerprint; recalculation was refused.",
    })
    if not source_ok:
        return _report(
            checks,
            not_performed=["Analysis calculation comparison was not run because the source fingerprint did not match."],
        )

    result = record.get("result")
    if not result:
        return _report(checks + [{
            "check": "saved_result_present",
            "status": "FAILED",
            "detail": "The analysis record contains no result payload.",
        }])

    method = str(record.get("method") or "")
    try:
        if method == "Descriptive statistics":
            if not isinstance(result, list) or not result:
                raise ValueError("Descriptive result must contain one or more variable records.")
            columns = [str(item.get("variable") or "") for item in result if isinstance(item, Mapping)]
            if not columns or any(not column for column in columns):
                raise ValueError("Descriptive result has missing variable names.")
            recomputed_frame = summarize_numeric_columns(frame, columns)
            recomputed = recomputed_frame.to_dict(orient="records")
            if len(result) != len(recomputed):
                raise ValueError("Recomputed descriptive result has a different number of variables.")
            fields = [
                "variable", "n_valid", "n_missing", "n_non_numeric", "n_non_finite",
                "mean", "standard_deviation", "median", "q1", "q3", "minimum", "maximum",
            ]
            equal = all(
                _numbers_match(saved.get(field), calculated.get(field))
                for saved, calculated in zip(result, recomputed)
                for field in fields
            )
            method_name = "Descriptive statistics"
        elif isinstance(result, Mapping) and method in {
            "Welch independent-samples t-test", "Mann-Whitney U",
        }:
            recomputed = run_two_group_analysis(
                frame,
                value_column=str(result["value_column"]),
                group_column=str(result["group_column"]),
                group_a=result["group_a"],
                group_b=result["group_b"],
                method="welch_t" if method.startswith("Welch") else "mann_whitney",
                alpha=float(result.get("alpha", 0.05)),
                confidence=float(result.get("confidence_level", 0.95)),
            )
            fields = [
                "method", "sample_sizes", "excluded_rows", "estimate_a_minus_b",
                "confidence_interval", "test_statistic", "p_value",
                "effect_size_name", "effect_size", "data_fingerprint",
            ]
            equal = all(
                _numbers_match(result.get(field), recomputed.get(field))
                if isinstance(result.get(field), (int, float)) or isinstance(recomputed.get(field), (int, float))
                else result.get(field) == recomputed.get(field)
                for field in fields
            )
            method_name = method
        elif isinstance(result, Mapping) and method in {
            "Paired-samples t-test", "Wilcoxon signed-rank test",
        }:
            recomputed = run_before_after_analysis(
                frame,
                subject_column=str(result["subject_column"]),
                before_column=str(result["before_column"]),
                after_column=str(result["after_column"]),
                method="paired_t" if method.startswith("Paired") else "wilcoxon",
                confidence=float(result.get("confidence_level", 0.95)),
            )
            fields = [
                "method", "sample_size", "excluded_pairs",
                "mean_paired_difference_after_minus_before",
                "median_paired_difference_after_minus_before",
                "confidence_interval", "test_statistic", "p_value",
                "effect_size", "data_fingerprint",
            ]
            equal = all(
                _numbers_match(result.get(field), recomputed.get(field))
                if isinstance(result.get(field), (int, float)) or isinstance(recomputed.get(field), (int, float))
                else result.get(field) == recomputed.get(field)
                for field in fields
            )
            method_name = method
        elif isinstance(result, Mapping) and method in {
            "Pearson correlation", "Spearman rank correlation",
        }:
            recomputed = run_correlation_analysis(
                frame,
                x_column=str(result["x_variable"]),
                y_column=str(result["y_variable"]),
                method="pearson" if method.startswith("Pearson") else "spearman",
                confidence=float(result.get("confidence_level", 0.95)),
            )
            fields = [
                "method", "sample_size", "excluded_rows",
                "correlation_coefficient", "p_value", "confidence_interval",
                "data_fingerprint",
            ]
            equal = all(
                _numbers_match(result.get(field), recomputed.get(field))
                if isinstance(result.get(field), (int, float)) or isinstance(recomputed.get(field), (int, float))
                else result.get(field) == recomputed.get(field)
                for field in fields
            )
            method_name = method
        elif isinstance(result, Mapping) and method.startswith("Ordinary least squares"):
            saved_seed = result.get("random_seed")
            recomputed = run_holdout_regression(
                frame,
                feature_columns=list(result["predictors"]),
                target_column=str(result["dependent_variable"]),
                test_fraction=float(result.get("holdout_fraction", 0.2)),
                random_seed=int(saved_seed) if saved_seed is not None else 2026,
                allow_complete_case_exclusion=int(result.get("excluded_rows") or 0) > 0,
                split_strategy=str(result.get("split_strategy") or "random"),
                group_column=result.get("group_column"),
                time_column=result.get("time_column"),
            )
            fields = [
                "method", "sample_size", "excluded_rows", "train_rows", "holdout_rows",
                "train_r_squared", "holdout_r_squared", "holdout_mae", "holdout_rmse",
                "intercept", "coefficients", "split_strategy", "group_column",
                "time_column", "group_overlap", "train_group_count", "holdout_group_count",
                "chronological_order_verified", "holdout_time_cutoff_utc",
                "random_seed", "holdout_fraction",
                "fit_scope", "partition_overlap",
            ]
            equal = all(
                _numbers_match(result.get(field), recomputed.get(field))
                if isinstance(result.get(field), (int, float)) or isinstance(recomputed.get(field), (int, float))
                else result.get(field) == recomputed.get(field)
                for field in fields
            )
            method_name = method
        else:
            raise ValueError(f"Unsupported or unrecognised saved analysis method: {method!r}")

        checks.append({
            "check": "analysis_recalculation",
            "status": "PASSED" if equal else "FAILED",
            "method": method_name,
            "detail": "The saved result matches a fresh calculation from the fingerprint-matched project dataset." if equal else "The saved result differs from a fresh calculation; do not rely on the stored result.",
        })
    except Exception as exc:
        checks.append({
            "check": "analysis_recalculation",
            "status": "FAILED",
            "method": method,
            "detail": f"Recalculation failed safely: {type(exc).__name__}: {exc}",
        })

    return _report(
        checks,
        not_performed=[
            "This checks reproducibility using the same method implementation; it is not an independent implementation or external statistical audit.",
            "Sampling representativeness, independence, measurement validity, missing-data mechanism, distributional assumptions and causal interpretation require researcher review.",
            "Permission, source authenticity and authorship are not established by recomputation.",
        ],
    )
