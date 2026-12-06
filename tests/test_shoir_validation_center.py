"""Tests for independent validation of project evidence and optimization outputs."""
from __future__ import annotations

import hashlib

import pandas as pd

from shoir_ieom_project_store import create_project
from shoir_supply_chain_advanced import optimize_multi_period_network
from shoir_validation_center import (
    validate_project_evidence_integrity,
    validate_statistical_evidence,
    validate_time_phased_network_solution,
)


def _network_inputs():
    demand = pd.DataFrame([
        {"sku": "A", "location": "L1", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 5, "initial_inventory": 5, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 20},
        {"sku": "A", "location": "L1", "period": 2, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 8, "initial_inventory": 5, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 20},
        {"sku": "B", "location": "L2", "period": 1, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 2, "initial_inventory": 2, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 10},
        {"sku": "B", "location": "L2", "period": 2, "scenario_id": "base", "cost_currency": "SAR", "unit": "each", "demand_qty": 3, "initial_inventory": 2, "holding_cost_per_unit": 1, "shortage_penalty_per_unit": 100, "service_level": 1.0, "storage_capacity_units": 10},
    ])
    lanes = pd.DataFrame([
        {"sku": "A", "location": "L1", "supplier_id": "S1", "unit": "each", "unit_cost": 2, "currency": "SAR", "lead_time_periods": 1, "supplier_capacity_per_period": 20, "minimum_order_quantity": 4, "order_multiple": 2},
        {"sku": "B", "location": "L2", "supplier_id": "S2", "unit": "each", "unit_cost": 3, "currency": "SAR", "lead_time_periods": 1, "supplier_capacity_per_period": 10, "minimum_order_quantity": 3, "order_multiple": 1},
    ])
    return demand, lanes


def test_independent_optimizer_validation_recalculates_period_balances_and_constraints():
    demand, lanes = _network_inputs()
    result = optimize_multi_period_network(demand, lanes, scenario_id="base", total_budget=100)
    report = validate_time_phased_network_solution(
        demand, lanes, result, scenario_id="base", total_budget=100
    )
    assert report["status"] == "REQUIRES_REVIEW"
    assert report["counts"]["failed"] == 0
    assert report["counts"]["passed"] >= 8
    assert report["not_performed"]


def test_independent_optimizer_validation_detects_tampered_inventory_result():
    demand, lanes = _network_inputs()
    result = optimize_multi_period_network(demand, lanes, scenario_id="base", total_budget=100)
    result["inventory_plan"].loc[0, "ending_inventory"] += 7
    report = validate_time_phased_network_solution(demand, lanes, result, scenario_id="base", total_budget=100)
    assert report["status"] == "FAILED"
    assert any(
        check["check"] == "independent_inventory_flow" and check["status"] == "FAILED"
        for check in report["confirmed_errors"]
    )


def test_project_evidence_validation_checks_owner_versions_and_file_hashes():
    raw = b"synthetic source evidence"
    digest = hashlib.sha256(raw).hexdigest()
    projects, project_id = create_project(
        {}, owner="student-a", title="Evidence check",
        content={
            "source_files": {
                "file-1": {
                    "filename": "source.csv",
                    "source_sha256": digest,
                    "raw_bytes": len(raw),
                }
            },
            "datasets": [{"dataset_id": "dataset-1", "file_id": "file-1"}],
        },
    )
    report = validate_project_evidence_integrity(
        projects[project_id],
        authenticated_owner="student-a",
        source_files={"file-1": raw},
    )
    assert report["status"] == "REQUIRES_REVIEW"
    assert report["counts"]["failed"] == 0
    assert report["counts"]["passed"] >= 5

    tampered = validate_project_evidence_integrity(
        projects[project_id],
        authenticated_owner="student-a",
        source_files={"file-1": b"changed"},
    )
    assert tampered["status"] == "FAILED"
    assert any(
        check["check"] == "source_and_derived_file_fingerprints"
        for check in tampered["confirmed_errors"]
    )


def test_project_evidence_validation_denies_wrong_owner():
    projects, project_id = create_project(
        {}, owner="student-a", title="Owner check", content={}
    )
    report = validate_project_evidence_integrity(
        projects[project_id],
        authenticated_owner="student-b",
        source_files={},
    )
    assert report["status"] == "FAILED"
    assert any(check["check"] == "project_owner" for check in report["confirmed_errors"])


def test_statistical_evidence_validator_flags_invalid_p_value():
    report = validate_statistical_evidence({
        "method": "Welch t-test",
        "result": {
            "p_value": 1.5,
            "confidence_interval": [4, 1],
            "sample_sizes": {"a": 1, "b": 8},
        },
    })
    assert report["status"] == "FAILED"
    assert report["counts"]["failed"] >= 1
    assert report["not_performed"]



def test_independent_optimizer_validator_detects_tampered_supplier_currency():
    demand, lanes = _network_inputs()
    result = optimize_multi_period_network(demand, lanes, scenario_id="base", total_budget=100)
    result["orders"].loc[0, "currency"] = "USD"
    report = validate_time_phased_network_solution(
        demand, lanes, result, scenario_id="base", total_budget=100
    )
    assert report["status"] == "FAILED"
    assert any(
        item["check"] == "supplier_lane_input_consistency"
        for item in report["confirmed_errors"]
    )


def test_independent_optimizer_validator_reconciles_cost_objective():
    demand, lanes = _network_inputs()
    result = optimize_multi_period_network(demand, lanes, scenario_id="base", total_budget=100)
    result["objective_value"] += 1
    report = validate_time_phased_network_solution(
        demand, lanes, result, scenario_id="base", total_budget=100
    )
    assert report["status"] == "FAILED"
    assert any(
        item["check"] == "objective_and_cost_component_reconciliation"
        for item in report["confirmed_errors"]
    )
