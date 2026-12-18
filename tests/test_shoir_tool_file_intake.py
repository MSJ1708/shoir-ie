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
    assert get_tool_file_targets("T070") == ()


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
