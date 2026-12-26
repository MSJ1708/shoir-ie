"""Safe file intake adapters for data-driven specialist engineering tools.

Uploaded files are parsed in the Streamlit runtime, previewed, mapped to an
existing tool input field, and then subjected to that tool's own validation.
This module does not execute calculations or bypass entitlement checks.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from shoir_safe_archive import UnsafeArchive, UnsafeTable
from shoir_table_view import show_first
import streamlit as st
from shoir_numbers import comma_notes, comma_styles, plain_numbers

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_UPLOAD_ROWS = 10_000
MAX_UPLOAD_COLUMNS = 100
SUPPORTED_UPLOAD_TYPES = ("csv", "xlsx", "xls", "json")


def _field(
    name: str,
    label: str,
    aliases: Sequence[str] = (),
    *,
    required: bool = False,
    value_type: str = "string",
) -> dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "aliases": tuple(aliases),
        "required": required,
        "value_type": value_type,
    }


def _target(
    target_id: str,
    label: str,
    widget_key: str,
    *,
    file_format: str = "records",
    fields: Sequence[Mapping[str, Any]] = (),
    description: str = "",
) -> dict[str, Any]:
    return {
        "id": target_id,
        "label": label,
        "widget_key": widget_key,
        "format": file_format,
        "fields": tuple(fields),
        "description": description,
    }


ADDITIONAL_JSON_OBJECT_TOOL_IDS = {"T006", "T020", "T060", "T074", "T080", "T094", "T096", "T097", "T098", "T099"}


def _scalar_field(
    name: str,
    label: str,
    widget_key: str,
    aliases: Sequence[str] = (),
    *,
    aggregation: str = "sum",
) -> dict[str, Any]:
    return {
        **_field(name, label, aliases, required=True, value_type="number"),
        "widget_key": widget_key,
        "aggregation": aggregation,
    }


TOOL_FILE_TARGETS: dict[str, tuple[dict[str, Any], ...]] = {
    "T017": (
        _target("left", "Left table records", "tool017_left"),
        _target("right", "Right table records", "tool017_right"),
    ),
    "T018": (_target("records", "Timestamped records", "tool018_records"),),
    "T021": (_target("observations", "Observed cycle times", "tool021_observations", file_format="csv_numbers"),),
    "T023": (_target(
        "takt_inputs", "Takt-time and capacity inputs", "tool023_takt_inputs",
        file_format="scalar_fields",
        fields=(
            _scalar_field("available_time", "Available time per period", "tool023_available", ("available_time", "available_time_per_period", "available_minutes", "planned_time")),
            _scalar_field("demand_units", "Demand units per period", "tool023_demand", ("demand", "demand_units", "required_units", "required_demand")),
            _scalar_field("cycle_time", "Observed cycle time", "tool023_cycle", ("cycle_time", "observed_cycle_time", "ct"), aggregation="mean"),
        ),
        description="Available time and demand are summed across rows; cycle time is averaged. Use comparable period and unit definitions.",
    ),),
    "T040": (_target(
        "quality_cost_inputs", "Quality-cost and defect records", "tool040_quality_cost_inputs",
        file_format="scalar_fields",
        fields=(
            _scalar_field("total_units", "Total produced units", "tool040_total", ("total_units", "produced_units", "production", "total_output")),
            _scalar_field("defective_units", "Defective units", "tool040_defects", ("defective_units", "defects", "defect_count")),
            _scalar_field("scrap_units", "Scrap units", "tool040_scrap_units", ("scrap_units", "scrap_quantity")),
            _scalar_field("rework_units", "Reworked units", "tool040_rework_units", ("rework_units", "reworked_units")),
            _scalar_field("scrap_cost_per_unit", "Scrap cost per unit", "tool040_scrap_cost", ("scrap_cost_per_unit", "scrap_unit_cost"), aggregation="mean"),
            _scalar_field("rework_cost_per_unit", "Rework cost per unit", "tool040_rework_cost", ("rework_cost_per_unit", "rework_unit_cost"), aggregation="mean"),
            _scalar_field("inspection_cost", "Inspection cost for period", "tool040_inspection_cost", ("inspection_cost", "inspection_cost_total")),
        ),
        description="Production counts and period inspection cost are summed; per-unit scrap/rework costs are averaged. Confirm a consistent reporting period.",
    ),),
    "T070": (_target(
        "queue_rates", "Queue arrival and service-rate inputs", "tool070_queue_rates",
        file_format="scalar_fields",
        fields=(
            _scalar_field("arrival_rate", "Average arrival rate", "tool070_arrival", ("arrival_rate", "arrival_rate_per_hour", "arrivals_per_hour", "arrival"), aggregation="mean"),
            _scalar_field("service_rate", "Average service rate", "tool070_service", ("service_rate", "service_rate_per_hour", "services_per_hour", "service"), aggregation="mean"),
        ),
        description="Rate values are averaged across the uploaded rows. Confirm both rates use the same time unit and server definition.",
    ),),
    "T082": (_target(
        "cost_variance_inputs", "Direct-material cost-variance inputs", "tool082_cost_variance_inputs",
        file_format="scalar_fields",
        fields=(
            _scalar_field("standard_qty_per_unit", "Standard input quantity per output unit", "tool082_std_qty", ("standard_qty_per_unit", "standard_quantity_per_unit", "standard_input_per_unit"), aggregation="mean"),
            _scalar_field("actual_output_units", "Actual output quantity", "tool082_output", ("actual_output_units", "actual_output", "output_units")),
            _scalar_field("actual_input_quantity", "Actual input quantity", "tool082_actual_qty", ("actual_input_quantity", "actual_input", "input_quantity")),
            _scalar_field("standard_unit_cost", "Standard unit cost", "tool082_std_price", ("standard_unit_cost", "standard_price"), aggregation="mean"),
            _scalar_field("actual_unit_cost", "Actual unit cost", "tool082_actual_price", ("actual_unit_cost", "actual_price"), aggregation="mean"),
        ),
        description="Output/input quantities are summed; per-unit standards and prices are averaged. Currency and reporting period remain editable.",
    ),),
    "T083": (_target(
        "roi_inputs", "ROI and savings comparison inputs", "tool083_roi_inputs",
        file_format="scalar_fields",
        fields=(
            _scalar_field("baseline_cost", "Comparable baseline cost", "tool083_baseline", ("baseline_cost", "before_cost", "current_cost"), aggregation="first"),
            _scalar_field("post_change_cost", "Comparable post-change cost", "tool083_post", ("post_change_cost", "after_cost", "new_cost"), aggregation="first"),
            _scalar_field("implementation_cost", "Implementation cost", "tool083_implementation", ("implementation_cost", "project_cost"), aggregation="first"),
        ),
        description="The first nonblank project-level value is used for each field. Currency, measurement window and evidence references remain editable.",
    ),),
    "T024": (_target(
        "tasks", "Production tasks", "tool024_tasks",
        fields=(
            _field("task_id", "Task ID", ("task_id", "task", "operation", "activity", "id"), required=True),
            _field("duration", "Duration", ("duration", "cycle_time", "processing_time", "time"), required=True, value_type="number"),
            _field("predecessors", "Predecessors (optional)", ("predecessors", "predecessor", "depends_on"), value_type="list"),
        ),
    ),),
    "T026": (_target(
        "oee_metrics", "OEE production totals", "tool026_oee_metrics",
        file_format="scalar_fields",
        fields=(
            _scalar_field("planned_time", "Planned production time", "tool026_planned", ("planned_time", "planned_production_time", "planned_minutes", "planned_duration", "planned")),
            _scalar_field("downtime", "Recorded downtime", "tool026_downtime", ("downtime", "downtime_minutes", "stop_time", "unplanned_downtime")),
            _scalar_field("ideal_cycle", "Ideal cycle time per unit", "tool026_cycle", ("ideal_cycle", "ideal_cycle_time", "cycle_time", "ideal_ct"), aggregation="mean"),
            _scalar_field("total_output", "Total output", "tool026_total", ("total_output", "total_count", "total_units", "produced")),
            _scalar_field("good_output", "Good output", "tool026_good", ("good_output", "good_count", "good_units", "accepted")),
        ),
        description="Time and output totals are summed across rows; ideal cycle time is averaged. Confirm consistent time units and row scope.",
    ),),
    "T025": (_target(
        "processes", "Process capacity table", "tool025_processes",
        fields=(
            _field("process", "Process / operation", ("process", "operation", "station", "work_center", "workcentre", "name"), required=True),
            _field("capacity", "Capacity per period", ("capacity", "rate", "output", "units_per_period", "units_per_shift", "capacity_per_shift"), required=True, value_type="number"),
        ),
        description="Map the process-name and capacity columns. Demand and the capacity period remain editable in the tool.",
    ),),
    "T027": (_target(
        "steps", "Value-stream process steps", "tool027_steps",
        fields=(
            _field("step", "Process step", ("step", "process", "operation", "station", "name"), required=True),
            _field("cycle_time", "Cycle time", ("cycle_time", "cycle time", "ct", "processing_time"), required=True, value_type="number"),
            _field("changeover_time", "Changeover time (optional)", ("changeover_time", "changeover", "setup_time"), value_type="number"),
            _field("batch_size", "Batch size (optional)", ("batch_size", "lot_size"), value_type="number"),
            _field("uptime_pct", "Uptime % (optional)", ("uptime_pct", "uptime", "availability_pct"), value_type="number"),
            _field("wip_units", "WIP units (optional)", ("wip_units", "wip", "queue_units"), value_type="number"),
            _field("value_added", "Value-added flag (optional)", ("value_added", "value added", "is_value_added"), value_type="boolean"),
        ),
    ),),
    "T031": (_target("measurements", "Chronological measurements", "tool031_measurements", file_format="csv_numbers"),),
    "T032": (_target("measurements", "Capability measurements", "tool032_measurements", file_format="csv_numbers"),),
    "T038": (_target(
        "failure_modes", "FMEA failure-mode records", "tool038_fmea",
        fields=(
            _field("failure_mode", "Failure mode", ("failure_mode", "failure mode", "mode", "failure"), required=True),
            _field("severity", "Severity", ("severity", "sev"), required=True, value_type="number"),
            _field("occurrence", "Occurrence", ("occurrence", "frequency", "occ"), required=True, value_type="number"),
            _field("detection", "Detection", ("detection", "detectability", "det"), required=True, value_type="number"),
            _field("effect", "Effect (optional)", ("effect", "failure_effect")),
            _field("cause", "Cause (optional)", ("cause", "failure_cause")),
            _field("controls", "Existing controls (optional)", ("controls", "existing_controls", "control")),
            _field("action", "Recommended action (optional)", ("action", "recommended_action")),
            _field("owner", "Owner (optional)", ("owner",)),
            _field("due_date", "Due date (optional)", ("due_date", "target_date")),
        ),
    ),),
    "T039": (_target("records", "CAPA / 8D records", "tool039_records"),),
    "T041": (_target("failure_times", "Failure-time observations", "tool041_times", file_format="json_numbers"),),
    "T042": (_target("repairs", "Repair durations (hours)", "tool042_repairs", file_format="csv_numbers"),),
    "T043": (_target("tasks", "Preventive-maintenance tasks", "tool043_tasks"),),
    "T044": (_target("modes", "RCM failure-mode records", "tool044_modes"),),
    "T045": (_target(
        "parts", "Spare-parts records", "tool045_parts",
        fields=(
            _field("part", "Part / SKU", ("part", "part_number", "sku", "item", "item_id"), required=True),
            _field("average_daily_demand", "Average daily demand", ("average_daily_demand", "daily_demand", "avg_daily_demand"), required=True, value_type="number"),
            _field("lead_time_days", "Lead time (days)", ("lead_time_days", "lead_time", "lead time"), required=True, value_type="number"),
            _field("safety_stock", "Safety stock", ("safety_stock", "buffer_stock"), value_type="number"),
            _field("on_hand", "On-hand inventory", ("on_hand", "on_hand_qty", "stock_on_hand"), required=True, value_type="number"),
            _field("scheduled_receipts", "Scheduled receipts", ("scheduled_receipts", "open_orders", "inbound"), value_type="number"),
            _field("unit_cost", "Unit cost", ("unit_cost", "cost_per_unit", "price"), value_type="number"),
            _field("criticality_score", "Criticality score", ("criticality_score", "criticality", "criticality_rating"), value_type="number"),
        ),
    ),),
    "T048": (_target(
        "observations", "Equipment time-series observations", "tool048_observations",
        fields=(
            _field("timestamp", "Timestamp", ("timestamp", "time", "datetime", "date_time", "date"), required=True),
            _field("value", "Measured value", ("value", "measurement", "reading", "actual", "measurement_value"), required=True, value_type="number"),
        ),
    ),),
    "T049": (_target("orders", "Maintenance work orders", "tool049_orders"),),
    "T051": (_target("demand_history", "Chronological demand history", "tool051_history", file_format="csv_numbers"),),
    "T052": (_target("periods", "S&OP planning periods", "tool052_periods"),),
    "T055": (_target(
        "demand_history", "Daily demand history", "tool055_demand_history",
        file_format="scalar_fields",
        fields=(
            _scalar_field("mean_daily_demand", "Mean daily demand", "tool055_demand", ("demand", "daily_demand", "units_sold", "quantity"), aggregation="mean"),
            _scalar_field("daily_demand_sd", "Daily demand standard deviation", "tool055_sd", ("demand", "daily_demand", "units_sold", "quantity"), aggregation="std"),
        ),
        description="Upload one chronological demand column. The adapter calculates the sample mean and standard deviation; check that each row represents one comparable day.",
    ),),
    "T056": (_target("items", "SKU inventory records", "tool056_items"),),
    "T058": (_target("suppliers", "Supplier performance records", "tool058_suppliers"),),
    "T059": (
        _target("items", "Warehouse item / SKU records", "tool059_items"),
        _target("slots", "Warehouse slot records", "tool059_slots"),
    ),
    "T066": (_target("parts", "Cutting-stock part demand", "tool066_parts"),),
    "T069": (
        _target("facilities", "Candidate facilities", "tool069_facilities"),
        _target("customers", "Customer demand", "tool069_customers"),
        _target("routes", "Facility-to-customer routes", "tool069_routes"),
    ),
    "T071": (_target("stations", "Ordered simulation stations", "tool071_steps"),),
    "T072": (_target("components", "Monte Carlo cost / benefit components", "tool072_components"),),
    "T078": (_target(
        "activity_amount", "Activity quantities", "tool078_activity_amount",
        file_format="scalar_fields",
        fields=(
            _scalar_field("activity_amount", "Total activity amount", "tool078_amount", ("activity_amount", "activity", "quantity", "amount", "consumption", "usage"), aggregation="sum"),
        ),
        description="Activity quantities are summed. Keep the activity unit and emission-factor boundary consistent with the uploaded records.",
    ),),
    "T081": (_target("cash_flows", "Cash flows by period (CF0 first)", "tool081_cashflows", file_format="csv_numbers"),),
    "T075": (
        _target("predictions", "Forecast predictions", "tool075_predictions", file_format="csv_numbers"),
        _target("actuals", "Observed actuals", "tool075_actuals", file_format="csv_numbers"),
    ),
}


def get_tool_file_targets(tool_id: str) -> tuple[dict[str, Any], ...]:
    """Return explicit file destinations supported by the selected specialist method."""
    normalized = str(tool_id or "").strip().upper()
    if normalized in ADDITIONAL_JSON_OBJECT_TOOL_IDS:
        return (
            _target(
                "payload",
                "Structured JSON payload",
                f"additional_tool_payload_{normalized}",
                file_format="json_object",
                description="Upload a JSON object matching this tool's documented payload contract.",
            ),
        )
    return TOOL_FILE_TARGETS.get(normalized, ())


def load_uploaded_json_object(file_name: str, file_bytes: bytes) -> dict[str, Any]:
    """Read a JSON-object payload for tools whose existing input contract is an object."""
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("File exceeds the 25 MB upload limit.")
    if str(file_name or "").lower().rsplit(".", 1)[-1] != "json":
        raise ValueError("This tool accepts a JSON object file for this input; CSV and Excel tables are not interchangeable with its payload contract.")
    try:
        document = json.loads(file_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("JSON file is not valid UTF-8 JSON.") from exc
    if not isinstance(document, dict):
        raise ValueError("The uploaded JSON payload must have an object at its root.")
    return document


def _safe_json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    return str(value)


def _records_from_json_document(document: Any) -> pd.DataFrame:
    if isinstance(document, list):
        if not document:
            return pd.DataFrame()
        if all(isinstance(item, Mapping) for item in document):
            return pd.DataFrame(document)
        return pd.DataFrame({"value": document})
    if isinstance(document, Mapping):
        for key in ("records", "data", "rows", "items", "observations", "values"):
            nested = document.get(key)
            if isinstance(nested, list):
                if not nested or all(isinstance(item, Mapping) for item in nested):
                    return pd.DataFrame(nested)
                return pd.DataFrame({"value": nested})
        if document and all(isinstance(value, (list, tuple)) for value in document.values()):
            try:
                return pd.DataFrame(document)
            except ValueError:
                pass
        return pd.DataFrame([dict(document)])
    raise ValueError("JSON upload must contain an object, a list, or a records/data array.")


def get_excel_sheet_names(file_name: str, file_bytes: bytes) -> tuple[str, ...]:
    """List workbook worksheets without changing or persisting the source file."""
    suffix = str(file_name or "").lower().rsplit(".", 1)[-1]
    if suffix not in {"xlsx", "xls"}:
        return ()
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("File exceeds the 25 MB upload limit.")
    try:
        workbook = pd.ExcelFile(io.BytesIO(file_bytes))
        return tuple(str(name) for name in workbook.sheet_names)
    except (UnsafeArchive, UnsafeTable) as exc:
        raise ValueError(str(exc)) from exc
    except Exception as exc:
        raise ValueError(f"Could not inspect workbook sheets: {type(exc).__name__}. Check that the file is a valid Excel workbook.") from exc


def load_uploaded_table(
    file_name: str,
    file_bytes: bytes,
    *,
    sheet_name: str | None = None,
) -> pd.DataFrame:
    """Read a CSV, Excel or JSON table with explicit size and shape limits."""
    if not file_bytes:
        raise ValueError("The uploaded file is empty.")
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("File exceeds the 25 MB upload limit.")
    suffix = str(file_name or "").lower().rsplit(".", 1)[-1]
    if suffix not in SUPPORTED_UPLOAD_TYPES:
        raise ValueError("Supported formats are CSV, XLSX, XLS and JSON.")
    try:
        if suffix == "csv":
            try:
                frame = pd.read_csv(io.BytesIO(file_bytes), encoding="utf-8-sig")
            except UnicodeDecodeError:
                frame = pd.read_csv(io.BytesIO(file_bytes), encoding="cp1252")
        elif suffix in {"xlsx", "xls"}:
            frame = pd.read_excel(
                io.BytesIO(file_bytes),
                sheet_name=sheet_name if sheet_name else 0,
            )
        else:
            try:
                document = json.loads(file_bytes.decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("JSON file is not valid UTF-8 JSON.") from exc
            frame = _records_from_json_document(document)
    except ValueError:
        raise
    except (UnsafeArchive, UnsafeTable) as exc:
        raise ValueError(str(exc)) from exc
    except Exception as exc:
        raise ValueError(f"Could not read uploaded file: {type(exc).__name__}. Check the file format and column headers.") from exc

    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("The uploaded file contains no data rows.")
    if len(frame) > MAX_UPLOAD_ROWS:
        raise ValueError(f"File contains {len(frame):,} rows; the current per-tool limit is {MAX_UPLOAD_ROWS:,}. Filter the source file and retry.")
    if len(frame.columns) > MAX_UPLOAD_COLUMNS:
        raise ValueError(f"File contains {len(frame.columns):,} columns; the current per-tool limit is {MAX_UPLOAD_COLUMNS}. Remove unused columns and retry.")

    columns = []
    seen: dict[str, int] = {}
    for index, column in enumerate(frame.columns):
        name = str(column).strip() or f"column_{index + 1}"
        count = seen.get(name.casefold(), 0) + 1
        seen[name.casefold()] = count
        columns.append(name if count == 1 else f"{name}_{count}")
    frame = frame.copy()
    frame.columns = columns
    return frame


def _normalise_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").casefold()).strip("_")


def suggest_column(columns: Sequence[Any], aliases: Sequence[str]) -> str | None:
    """Suggest a source column when its name matches a canonical field or alias."""
    lookup = {_normalise_name(column): str(column) for column in columns}
    for alias in aliases:
        normalized = _normalise_name(alias)
        if normalized in lookup:
            return lookup[normalized]
    for alias in aliases:
        normalized = _normalise_name(alias)
        for key, original in lookup.items():
            if normalized and (normalized in key or key in normalized):
                return original
    return None


def _convert_field_value(value: Any, value_type: str, field_name: str, row_number: int) -> Any:
    cleaned = _safe_json_value(value)
    if cleaned is None or (isinstance(cleaned, str) and not cleaned.strip()):
        return None
    if value_type == "number":
        try:
            number = float(str(cleaned).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Row {row_number}: '{field_name}' must be numeric; received {cleaned!r}.") from exc
        if not math.isfinite(number):
            raise ValueError(f"Row {row_number}: '{field_name}' must be a finite number.")
        return int(number) if number.is_integer() else number
    if value_type == "integer":
        number = _convert_field_value(cleaned, "number", field_name, row_number)
        if not float(number).is_integer():
            raise ValueError(f"Row {row_number}: '{field_name}' must be a whole number.")
        return int(number)
    if value_type == "list":
        if isinstance(cleaned, (list, tuple)):
            return list(cleaned)
        return [part.strip() for part in re.split(r"[,;|]", str(cleaned)) if part.strip()]
    if value_type == "boolean":
        if isinstance(cleaned, bool):
            return cleaned
        token = str(cleaned).strip().casefold()
        if token in {"true", "yes", "y", "1", "value added"}:
            return True
        if token in {"false", "no", "n", "0", "not value added"}:
            return False
        raise ValueError(f"Row {row_number}: '{field_name}' must be yes/no or true/false.")
    return str(cleaned).strip() if not isinstance(cleaned, (int, float, bool)) else cleaned


def _number_column(frame: pd.DataFrame, column: str) -> pd.Series:
    """A column with its numbers written as 1250.5. An entry that can be read in two ways is refused."""
    position = [str(name) for name in frame.columns].index(str(column))
    given = frame.iloc[:, position]
    ready = plain_numbers(given, comma_styles(frame)[position])
    unread = (given.notna() & ready.isna()).tolist()
    if any(unread):
        row = unread.index(True)
        raise ValueError(f"Row {row + 1}: {given.iloc[row]!r} in '{column}' can be read in two ways. Write the numbers of this file without thousands separators and with a decimal point.")
    return ready


def map_uploaded_table(
    frame: pd.DataFrame,
    target: Mapping[str, Any],
    column_mapping: Mapping[str, str | None] | None = None,
) -> str | dict[str, float | int]:
    """Convert uploaded rows into the exact widget payload selected by the user."""
    if frame is None or frame.empty:
        raise ValueError("There are no rows to import.")
    file_format = str(target.get("format", "records"))
    if file_format == "scalar_fields":
        mapping = column_mapping or {}
        scalar_values: dict[str, float | int] = {}
        for field in target.get("fields", ()):
            field_name = str(field["name"])
            source_column = mapping.get(field_name)
            if not source_column or source_column not in frame.columns:
                if field.get("required"):
                    raise ValueError(f"Map a source column to required field '{field['label']}'.")
                continue
            source = _number_column(frame, source_column)
            nonblank = source.notna() & source.astype(str).str.strip().ne("")
            numeric = pd.to_numeric(source[nonblank], errors="coerce")
            if numeric.isna().any():
                bad_index = int(numeric[numeric.isna()].index[0]) + 1
                raise ValueError(f"Source column '{source_column}' contains a non-numeric value at row {bad_index}.")
            if numeric.empty:
                raise ValueError(f"Source column '{source_column}' has no numeric values.")
            aggregation = str(field.get("aggregation", "sum"))
            if aggregation == "mean":
                value = float(numeric.mean())
            elif aggregation == "std":
                value = float(numeric.std(ddof=1)) if len(numeric) > 1 else 0.0
            elif aggregation == "min":
                value = float(numeric.min())
            elif aggregation == "max":
                value = float(numeric.max())
            elif aggregation == "first":
                value = float(numeric.iloc[0])
            else:
                value = float(numeric.sum())
            widget_key = str(field.get("widget_key") or "")
            if not widget_key:
                raise ValueError(f"Scalar import field '{field_name}' has no destination widget.")
            scalar_values[widget_key] = int(value) if value.is_integer() else value
        return scalar_values

    if file_format in {"csv_numbers", "json_numbers"}:
        column = (column_mapping or {}).get("value")
        if not column or column not in frame.columns:
            raise ValueError("Select the numeric source column to import.")
        values: list[float | int] = []
        for index, raw_value in enumerate(_number_column(frame, column).tolist(), start=1):
            cleaned = _safe_json_value(raw_value)
            if cleaned is None or (isinstance(cleaned, str) and not cleaned.strip()):
                continue
            converted = _convert_field_value(cleaned, "number", "measurement", index)
            values.append(converted)
        if not values:
            raise ValueError("The selected column contains no numeric values.")
        return json.dumps(values, ensure_ascii=False) if file_format == "json_numbers" else ", ".join(str(value) for value in values)

    fields = tuple(target.get("fields", ()))
    if fields:
        mapping = column_mapping or {}
        records: list[dict[str, Any]] = []
        numbers = {column: _number_column(frame, column) for field in fields
                   if field.get("value_type") in {"number", "integer"} and (column := mapping.get(str(field["name"]))) in frame.columns}
        for row_index, (_, row) in enumerate(frame.iterrows(), start=1):
            record: dict[str, Any] = {}
            for field in fields:
                field_name = str(field["name"])
                source_column = mapping.get(field_name)
                if not source_column:
                    if field.get("required"):
                        raise ValueError(f"Map a source column to required field '{field['label']}'.")
                    continue
                if source_column not in frame.columns:
                    raise ValueError(f"Mapped source column '{source_column}' is not in the uploaded table.")
                converted = _convert_field_value(
                    numbers[source_column].iloc[row_index - 1] if field.get("value_type") in {"number", "integer"} else row[source_column],
                    str(field.get("value_type", "string")),
                    field_name,
                    row_index,
                )
                if converted is None:
                    if field.get("required"):
                        raise ValueError(f"Row {row_index}: required field '{field_name}' is blank.")
                    continue
                record[field_name] = converted
            if record:
                records.append(record)
        if not records:
            raise ValueError("No valid rows remain after mapping the required columns.")
    else:
        records = [
            {
                str(column): _safe_json_value(value)
                for column, value in row.items()
            }
            for row in frame.to_dict(orient="records")
        ]
    return json.dumps(records, ensure_ascii=False, indent=2, allow_nan=False)


def render_tool_file_intake(tool_id: str) -> None:
    """Render the upload, preview, mapping and apply flow for a supported tool."""
    targets = get_tool_file_targets(tool_id)
    if not targets:
        return

    tool_id = str(tool_id).strip().upper()
    with st.container(border=True):
        st.markdown("#### Import data into this tool")
        st.caption(
            "Upload CSV, Excel or JSON, preview the rows, choose the exact input field, "
            "and map columns before transferring data into the tool's editable inputs. "
            "The tool's normal validation still runs when you submit the analysis."
        )
        upload_types = (
            ["json"]
            if all(item.get("format") == "json_object" for item in targets)
            else list(SUPPORTED_UPLOAD_TYPES)
        )
        uploaded = st.file_uploader(
            "Drop a data file here or browse",
            type=upload_types,
            key=f"shoir_tool_file_{tool_id}",
            help="Maximum 25 MB and 10,000 data rows per tool import.",
        )
        if uploaded is None:
            st.caption("Supported: .csv, .xlsx, .xls, .json · Maximum 25 MB · First 10,000 rows")
            return

        file_bytes = uploaded.getvalue()
        suffix = uploaded.name.lower().rsplit(".", 1)[-1]
        sheet_name = None
        if suffix in {"xlsx", "xls"}:
            try:
                sheets = get_excel_sheet_names(uploaded.name, file_bytes)
            except ValueError as exc:
                st.error(str(exc))
                return
            if not sheets:
                st.error("No worksheets were found in this workbook.")
                return
            sheet_name = st.selectbox(
                "Worksheet to import",
                list(sheets),
                key=f"shoir_tool_file_sheet_{tool_id}",
            )

        try:
            frame = load_uploaded_table(uploaded.name, file_bytes, sheet_name=sheet_name)
        except ValueError as exc:
            st.error(str(exc))
            return

        st.caption(
            f"**{uploaded.name}** · {len(frame):,} rows · {len(frame.columns):,} columns · "
            f"{len(file_bytes) / 1024:,.1f} KB"
        )
        with st.expander("Preview uploaded data", expanded=True):
            show_first(frame, 8, use_container_width=True, hide_index=True)
            for note in comma_notes(frame, comma_styles(frame)):
                st.info(note)
            st.caption("Imported rows are not yet treated as validated operational evidence.")

        target_labels = [str(item["label"]) for item in targets]
        target_by_label = {str(item["label"]): item for item in targets}
        destination_label = st.selectbox(
            "Send these rows to",
            target_labels,
            key=f"shoir_tool_file_target_{tool_id}",
        )
        destination = target_by_label[destination_label]
        column_mapping: dict[str, str | None] = {}

        if destination.get("format") in {"csv_numbers", "json_numbers"}:
            numeric_columns = [
                str(column) for column in frame.columns
                if pd.api.types.is_numeric_dtype(frame[column])
            ]
            candidates = numeric_columns or [str(column) for column in frame.columns]
            suggested = candidates[0] if candidates else None
            if candidates:
                chosen_column = st.selectbox(
                    "Numeric source column",
                    candidates,
                    index=candidates.index(suggested),
                    key=f"shoir_tool_file_map_{tool_id}_{destination['id']}_value",
                )
                column_mapping["value"] = chosen_column
            else:
                st.warning("No source columns are available for numeric import.")
        elif destination.get("fields"):
            with st.expander("Map source columns to tool fields", expanded=True):
                for field in destination["fields"]:
                    field_name = str(field["name"])
                    guessed = suggest_column(frame.columns, field.get("aliases", ()))
                    options = ["— Skip this field —", *[str(column) for column in frame.columns]]
                    default = guessed if guessed in frame.columns else "— Skip this field —"
                    default_index = options.index(default)
                    selection = st.selectbox(
                        str(field["label"]) + (" · required" if field.get("required") else " · optional"),
                        options,
                        index=default_index,
                        key=f"shoir_tool_file_map_{tool_id}_{destination['id']}_{field_name}",
                    )
                    column_mapping[field_name] = None if selection.startswith("—") else selection
        else:
            st.info(
                "Source column names will be preserved in the imported JSON rows. "
                "Review the generated input and edit column names if the tool contract requires it."
            )

        apply_col, detail_col = st.columns([1, 2])
        with apply_col:
            apply = st.button(
                "Apply rows to tool input",
                type="primary",
                use_container_width=True,
                key=f"shoir_tool_file_apply_{tool_id}",
            )
        with detail_col:
            st.caption(f"Destination: **{destination_label}**")

        if apply:
            try:
                if destination.get("format") == "json_object":
                    payload = json.dumps(
                        load_uploaded_json_object(uploaded.name, file_bytes),
                        ensure_ascii=False,
                        indent=2,
                        allow_nan=False,
                    )
                else:
                    payload = map_uploaded_table(frame, destination, column_mapping)
                if isinstance(payload, Mapping):
                    for widget_key, widget_value in payload.items():
                        st.session_state[str(widget_key)] = widget_value
                else:
                    st.session_state[str(destination["widget_key"])] = payload
                st.session_state[f"shoir_tool_file_meta_{tool_id}"] = {
                    "file_name": uploaded.name,
                    "row_count": int(len(frame)),
                    "column_count": int(len(frame.columns)),
                    "destination": destination_label,
                    "sheet": sheet_name or "",
                    "file_size_bytes": int(len(file_bytes)),
                    "sha256": hashlib.sha256(file_bytes).hexdigest(),
                    "import_status": "MAPPED_TO_TOOL_INPUT",
                }
                st.success(
                    f"Imported {len(frame):,} rows into {destination_label}. "
                    "Review the populated input below before running the tool."
                )
            except ValueError as exc:
                st.error(str(exc))

        metadata = st.session_state.get(f"shoir_tool_file_meta_{tool_id}")
        if isinstance(metadata, Mapping) and metadata.get("import_status") == "MAPPED_TO_TOOL_INPUT":
            st.caption(
                f"Last import: {metadata.get('file_name')} · "
                f"{metadata.get('row_count', 0):,} rows → {metadata.get('destination')} · "
                f"SHA-256: {str(metadata.get('sha256') or '')[:12]}…"
            )
            st.caption("The source has been mapped into the editable tool input; review the values below and rerun to calculate. The fingerprint identifies the uploaded source file; it does not independently verify its contents.")
