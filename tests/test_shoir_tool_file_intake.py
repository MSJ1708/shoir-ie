"""Tests for safe file intake and field mapping into specialist tool inputs."""
import json
from io import BytesIO

import pandas as pd
import pytest

from shoir_tool_file_intake import (
    MAX_UPLOAD_BYTES,
    get_excel_sheet_names,
    get_tool_file_targets,
    load_uploaded_table,
    map_uploaded_table,
    load_uploaded_json_object,
)


def _target(tool_id, target_id=None):
    targets = get_tool_file_targets(tool_id)
    assert targets
    if target_id is None:
        return targets[0]
    return next(item for item in targets if item["id"] == target_id)


def test_csv_upload_is_parsed_with_headers_and_rows():
    frame = load_uploaded_table(
        "capacity.csv",
        b"process,capacity\nCutting,110\nWelding,80\nPacking,95\n",
    )
    assert list(frame.columns) == ["process", "capacity"]
    assert len(frame) == 3
    assert frame.iloc[1]["process"] == "Welding"


def test_json_records_upload_is_parsed_as_a_table():
    frame = load_uploaded_table(
        "records.json",
        b'[{"process":"Cutting","capacity":110},{"process":"Welding","capacity":80}]',
    )
    assert list(frame.columns) == ["process", "capacity"]
    assert frame.to_dict(orient="records") == [
        {"process": "Cutting", "capacity": 110},
        {"process": "Welding", "capacity": 80},
    ]


def test_json_values_array_is_parsed_as_single_value_column():
    frame = load_uploaded_table("observations.json", b"[10, 11, 9, 12]")
    assert frame["value"].tolist() == [10, 11, 9, 12]


def test_excel_upload_sheet_listing_and_parse():
    stream = BytesIO()
    with pd.ExcelWriter(stream, engine="openpyxl") as writer:
        pd.DataFrame({"process": ["Cutting", "Welding"], "capacity": [110, 80]}).to_excel(
            writer, index=False, sheet_name="Capacities"
        )
        pd.DataFrame({"note": ["reviewed"]}).to_excel(writer, index=False, sheet_name="Notes")
    payload = stream.getvalue()

    assert get_excel_sheet_names("capacity.xlsx", payload) == ("Capacities", "Notes")
    frame = load_uploaded_table("capacity.xlsx", payload, sheet_name="Capacities")
    assert frame.to_dict(orient="records") == [
        {"process": "Cutting", "capacity": 110},
        {"process": "Welding", "capacity": 80},
    ]


def test_t025_capacity_file_maps_to_the_existing_process_capacity_input():
    frame = pd.DataFrame({
        "Operation": ["Cutting", "Welding", "Packing"],
        "Units per shift": [110, 80, 95],
    })
    target = _target("T025", "processes")
    payload = map_uploaded_table(
        frame,
        target,
        {"process": "Operation", "capacity": "Units per shift"},
    )
    assert json.loads(payload) == [
        {"process": "Cutting", "capacity": 110},
        {"process": "Welding", "capacity": 80},
        {"process": "Packing", "capacity": 95},
    ]


def test_t025_rejects_non_numeric_capacity_instead_of_silently_coercing():
    frame = pd.DataFrame({"process": ["Cutting", "Welding"], "capacity": ["110", "unknown"]})
    target = _target("T025", "processes")
    with pytest.raises(ValueError, match="must be numeric"):
        map_uploaded_table(frame, target, {"process": "process", "capacity": "capacity"})


def test_required_t025_column_mapping_cannot_be_skipped():
    frame = pd.DataFrame({"process": ["Cutting"]})
    target = _target("T025", "processes")
    with pytest.raises(ValueError, match="required field 'Capacity per period'"):
        map_uploaded_table(frame, target, {"process": "process", "capacity": None})


def test_numeric_series_import_preserves_chronological_order():
    frame = pd.DataFrame({"time": ["08:00", "08:10", "08:20"], "cycle_time": [4.2, 4.5, 4.1]})
    target = _target("T021", "observations")
    payload = map_uploaded_table(frame, target, {"value": "cycle_time"})
    assert payload == "4.2, 4.5, 4.1"


def test_numeric_json_series_import_returns_a_json_array():
    frame = pd.DataFrame({"failure_hours": [120, 240, 360]})
    target = _target("T041", "failure_times")
    payload = map_uploaded_table(frame, target, {"value": "failure_hours"})
    assert json.loads(payload) == [120, 240, 360]


def test_multiple_table_tools_offer_separate_import_destinations():
    assert {item["id"] for item in get_tool_file_targets("T017")} == {"left", "right"}
    assert {item["id"] for item in get_tool_file_targets("T059")} == {"items", "slots"}
    assert {item["id"] for item in get_tool_file_targets("T069")} == {"facilities", "customers", "routes"}


def test_scalar_only_tool_does_not_advertise_a_fake_table_input():
    assert get_tool_file_targets("T070")  # arrival and service rate columns have an explicit import contract
    assert get_tool_file_targets("T100") == ()


def test_unsupported_and_oversized_files_are_rejected():
    with pytest.raises(ValueError, match="Supported formats"):
        load_uploaded_table("notes.txt", b"hello")
    with pytest.raises(ValueError, match="25 MB"):
        load_uploaded_table("oversized.csv", b"x" * (MAX_UPLOAD_BYTES + 1))


def test_blank_required_t025_values_are_rejected():
    frame = pd.DataFrame({"process": ["Cutting", ""], "capacity": [10, 8]})
    target = _target("T025", "processes")
    with pytest.raises(ValueError, match="required field 'process' is blank"):
        map_uploaded_table(frame, target, {"process": "process", "capacity": "capacity"})



def test_additional_json_payload_tools_accept_json_object_uploads():
    targets = get_tool_file_targets("T096")
    assert len(targets) == 1
    assert targets[0]["widget_key"] == "additional_tool_payload_T096"
    payload = load_uploaded_json_object(
        "connector_config.json",
        b'{"action":"inspect_config","timeout_seconds":5}',
    )
    assert payload == {"action": "inspect_config", "timeout_seconds": 5}


def test_additional_json_payload_rejects_list_root_and_non_json_files():
    with pytest.raises(ValueError, match="object at its root"):
        load_uploaded_json_object("payload.json", b'[{"action":"inspect"}]')
    with pytest.raises(ValueError, match="JSON object file"):
        load_uploaded_json_object("payload.csv", b'{"action":"inspect"}')


def test_workbench_exposes_file_intake_and_improved_result_presentation():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "pages" / "Industrial_Engineering_Workbench.py").read_text(encoding="utf-8")
    assert "render_tool_file_intake(selected_tool[\"tool_id\"])" in source
    assert "Import data into this tool" in (Path(__file__).resolve().parents[1] / "shoir_tool_file_intake.py").read_text(encoding="utf-8")
    assert "Customize visualization" in source
    assert "Tool specification, input contract and implementation notes" in source
    assert 'current_tool_inputs["_file_import"]' in source



def test_t026_oee_import_aggregates_period_totals_and_mean_cycle_time():
    frame = pd.DataFrame({
        "planned_time": [480, 480],
        "downtime": [60, 30],
        "ideal_cycle_time": [2.0, 2.2],
        "total_output": [100, 120],
        "good_output": [95, 115],
    })
    target = _target("T026", "oee_metrics")
    mapped = map_uploaded_table(
        frame,
        target,
        {
            "planned_time": "planned_time",
            "downtime": "downtime",
            "ideal_cycle": "ideal_cycle_time",
            "total_output": "total_output",
            "good_output": "good_output",
        },
    )
    assert mapped == {
        "tool026_planned": 960,
        "tool026_downtime": 90,
        "tool026_cycle": 2.1,
        "tool026_total": 220,
        "tool026_good": 210,
    }


def test_t055_inventory_policy_import_calculates_demand_mean_and_sample_sd():
    frame = pd.DataFrame({"Daily demand": [10, 12, 13, 15]})
    target = _target("T055", "demand_history")
    mapped = map_uploaded_table(
        frame,
        target,
        {
            "mean_daily_demand": "Daily demand",
            "daily_demand_sd": "Daily demand",
        },
    )
    assert mapped["tool055_demand"] == pytest.approx(12.5)
    assert mapped["tool055_sd"] == pytest.approx(2.0816659994661326)


def test_t078_emissions_import_sums_activity_quantities():
    frame = pd.DataFrame({"electricity_kwh": [100, 125.5, 75]})
    target = _target("T078", "activity_amount")
    mapped = map_uploaded_table(frame, target, {"activity_amount": "electricity_kwh"})
    assert mapped == {"tool078_amount": 300.5}


def test_t024_predecessor_cells_are_converted_to_lists():
    frame = pd.DataFrame({
        "activity": ["Cut", "Weld"],
        "duration": [2.5, 3.0],
        "depends_on": ["", "Cut;Deburr"],
    })
    target = _target("T024", "tasks")
    payload = json.loads(map_uploaded_table(
        frame,
        target,
        {
            "task_id": "activity",
            "duration": "duration",
            "predecessors": "depends_on",
        },
    ))
    assert payload == [
        {"task_id": "Cut", "duration": 2.5},
        {"task_id": "Weld", "duration": 3.0, "predecessors": ["Cut", "Deburr"]},
    ]



def test_t023_takt_import_sums_available_time_and_demand_and_averages_cycle():
    frame = pd.DataFrame({
        "available_minutes": [480, 450],
        "required_demand": [200, 180],
        "cycle_time": [2.0, 2.4],
    })
    mapped = map_uploaded_table(
        frame,
        _target("T023", "takt_inputs"),
        {
            "available_time": "available_minutes",
            "demand_units": "required_demand",
            "cycle_time": "cycle_time",
        },
    )
    assert mapped == {
        "tool023_available": 930,
        "tool023_demand": 380,
        "tool023_cycle": 2.2,
    }


def test_t040_quality_cost_import_maps_counts_and_cost_rates():
    frame = pd.DataFrame({
        "produced_units": [500, 500],
        "defects": [15, 25],
        "scrap_quantity": [4, 6],
        "rework_units": [8, 12],
        "scrap_unit_cost": [20, 24],
        "rework_unit_cost": [8, 10],
        "inspection_cost_total": [150, 250],
    })
    mapped = map_uploaded_table(
        frame,
        _target("T040", "quality_cost_inputs"),
        {
            "total_units": "produced_units",
            "defective_units": "defects",
            "scrap_units": "scrap_quantity",
            "rework_units": "rework_units",
            "scrap_cost_per_unit": "scrap_unit_cost",
            "rework_cost_per_unit": "rework_unit_cost",
            "inspection_cost": "inspection_cost_total",
        },
    )
    assert mapped == {
        "tool040_total": 1000,
        "tool040_defects": 40,
        "tool040_scrap_units": 10,
        "tool040_rework_units": 20,
        "tool040_scrap_cost": 22,
        "tool040_rework_cost": 9,
        "tool040_inspection_cost": 400,
    }


def test_t070_queue_import_averages_rates():
    frame = pd.DataFrame({
        "arrivals_per_hour": [4, 6, 5],
        "services_per_hour": [7, 8, 9],
    })
    mapped = map_uploaded_table(
        frame,
        _target("T070", "queue_rates"),
        {"arrival_rate": "arrivals_per_hour", "service_rate": "services_per_hour"},
    )
    assert mapped == {"tool070_arrival": 5, "tool070_service": 8}


def test_t082_cost_variance_import_aggregates_quantity_and_average_price():
    frame = pd.DataFrame({
        "standard_input_per_unit": [2.0, 2.0],
        "output_units": [50, 60],
        "input_quantity": [102, 122],
        "standard_price": [5, 5],
        "actual_price": [6, 6.5],
    })
    mapped = map_uploaded_table(
        frame,
        _target("T082", "cost_variance_inputs"),
        {
            "standard_qty_per_unit": "standard_input_per_unit",
            "actual_output_units": "output_units",
            "actual_input_quantity": "input_quantity",
            "standard_unit_cost": "standard_price",
            "actual_unit_cost": "actual_price",
        },
    )
    assert mapped == {
        "tool082_std_qty": 2,
        "tool082_output": 110,
        "tool082_actual_qty": 224,
        "tool082_std_price": 5,
        "tool082_actual_price": 6.25,
    }


def test_t083_roi_import_uses_first_project_level_values():
    frame = pd.DataFrame({
        "before_cost": [1000, 2000],
        "after_cost": [700, 1500],
        "project_cost": [100, 250],
    })
    mapped = map_uploaded_table(
        frame,
        _target("T083", "roi_inputs"),
        {
            "baseline_cost": "before_cost",
            "post_change_cost": "after_cost",
            "implementation_cost": "project_cost",
        },
    )
    assert mapped == {
        "tool083_baseline": 1000,
        "tool083_post": 700,
        "tool083_implementation": 100,
    }
