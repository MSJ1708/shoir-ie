"""Safe multi-file research data intake, relational joins and source-row lineage.

This module is deliberately independent of Streamlit. It never mutates source
files, silently drops records, guesses join keys, or evaluates spreadsheet
formulas. Every prepared row carries a JSON list of its contributing source
file/sheet/row references.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import zipfile
from collections import Counter
from pathlib import PurePath
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_TOTAL_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ROWS = 500_000
MAX_COLUMNS = 250
MAX_JOIN_ROWS = 1_000_000
LINEAGE_COLUMN = "__source_lineage_json"
JOIN_STATUS_COLUMN = "__join_status"

_ROLE_PATTERNS = {
    "identifier": (r"\bid\b", r"_id$", r"code$", r"number$"),
    "date": (r"date", r"datetime", r"timestamp", r"\btime\b"),
    "quantity": (r"qty", r"quantity", r"units?", r"count", r"volume"),
    "cost": (r"cost", r"price", r"amount", r"spend", r"value"),
    "category": (r"category", r"type", r"class", r"group", r"segment"),
    "location": (r"location", r"site", r"warehouse", r"plant", r"store", r"facility"),
    "supplier": (r"supplier", r"vendor", r"provider"),
    "product": (r"product", r"sku", r"item", r"material", r"part"),
    "unit": (r"\bunit\b", r"uom", r"measure"),
}


def _safe_filename(filename: str) -> str:
    raw = str(filename or "").replace("\\", "/").split("/")[-1].strip()
    raw = re.sub(r"[^A-Za-z0-9._ -]+", "_", raw).strip(" .")
    if not raw or raw in {".", ".."}:
        raise ValueError("A safe, non-empty source filename is required.")
    return raw[:180]


def _check_xlsx_container(raw: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f"Excel workbook contains a corrupt ZIP member: {bad[:80]}")
            infos = archive.infolist()
            total_uncompressed = sum(item.file_size for item in infos)
            if len(infos) > 2_000 or total_uncompressed > 150 * 1024 * 1024:
                raise ValueError("Excel workbook expands beyond the safe 150 MiB processing limit.")
            for item in infos:
                if item.compress_size and item.file_size / item.compress_size > 200:
                    raise ValueError("Excel workbook contains an unusually high compression ratio.")
                if item.file_size > 80 * 1024 * 1024:
                    raise ValueError("Excel workbook contains an oversized embedded member.")
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise ValueError("The uploaded XLSX file is not a valid Excel workbook.")
    except zipfile.BadZipFile as exc:
        raise ValueError("The uploaded XLSX file is not a valid workbook container.") from exc


def list_workbook_sheets(raw: bytes, filename: str) -> list[str]:
    """List sheets without evaluating formulas or modifying the workbook."""
    safe_name = _safe_filename(filename)
    if not safe_name.lower().endswith(".xlsx"):
        raise ValueError("Sheet selection is available only for XLSX workbooks.")
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Workbook is empty or exceeds the 20 MiB per-file limit.")
    _check_xlsx_container(raw)
    try:
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
        try:
            return [str(name) for name in book.sheetnames]
        finally:
            book.close()
    except Exception as exc:
        raise ValueError(f"Workbook sheet listing failed safely: {type(exc).__name__}.") from exc


def _validate_headers(headers: Sequence[Any]) -> list[str]:
    names = [str(value).strip() if value is not None else "" for value in headers]
    if not names or all(not name for name in names):
        raise ValueError("The selected table has no header row.")
    if any(not name for name in names):
        raise ValueError("Blank column headings are not accepted. Name every source column explicitly.")
    normalized = [re.sub(r"\s+", " ", name).casefold() for name in names]
    duplicates = sorted(name for name, count in Counter(normalized).items() if count > 1)
    if duplicates:
        raise ValueError("Duplicate column headings must be corrected in the source file: " + ", ".join(duplicates))
    if len(names) > MAX_COLUMNS:
        raise ValueError(f"The source has more than the {MAX_COLUMNS}-column safe limit.")
    return names


def read_research_source(
    raw: bytes,
    filename: str,
    *,
    sheet_name: str | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Read one CSV/XLSX table and attach immutable source-row references."""
    safe_name = _safe_filename(filename)
    if not raw:
        raise ValueError("The uploaded file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Each source file is limited to 20 MiB.")
    suffix = PurePath(safe_name).suffix.casefold()
    warnings: list[str] = []
    selected_sheet = ""

    if suffix == ".csv":
        if sheet_name not in (None, ""):
            raise ValueError("CSV files do not have sheets.")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV must be UTF-8 or UTF-8 with BOM; re-save it in that encoding.") from exc
        try:
            first_row = next(csv.reader(io.StringIO(text, newline="")))
        except (StopIteration, csv.Error) as exc:
            raise ValueError("CSV does not contain a readable header row.") from exc
        headers = _validate_headers(first_row)
        try:
            # Preserve identifiers/codes and literal strings exactly. Numeric/date
            # inference is presented as a suggestion; analysis coercion occurs
            # only after the researcher selects a measurement column.
            frame = pd.read_csv(
                io.BytesIO(raw),
                encoding="utf-8-sig",
                dtype=str,
                keep_default_na=False,
                na_filter=False,
                low_memory=False,
                skip_blank_lines=False,
            )
        except Exception as exc:
            raise ValueError(f"CSV parsing failed safely: {type(exc).__name__}: {exc}") from exc
        if list(map(str, frame.columns)) != headers:
            raise ValueError("CSV parser changed the supplied header row; correct the source before analysis.")
        selected_sheet = "CSV"
        first_data_row = 2
    elif suffix == ".xlsx":
        _check_xlsx_container(raw)
        sheets = list_workbook_sheets(raw, safe_name)
        if not sheets:
            raise ValueError("The workbook contains no worksheets.")
        if sheet_name is None:
            if len(sheets) != 1:
                raise ValueError("Select a worksheet explicitly; the workbook contains multiple sheets.")
            sheet_name = sheets[0]
        if sheet_name not in sheets:
            raise ValueError("Selected worksheet does not exist in the uploaded workbook.")
        selected_sheet = str(sheet_name)
        try:
            from openpyxl import load_workbook
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
            try:
                sheet = book[selected_sheet]
                if (sheet.max_row or 0) > MAX_ROWS + 1:
                    raise ValueError(f"Worksheet exceeds the {MAX_ROWS:,}-row processing limit.")
                raw_headers = list(next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ()))
                while raw_headers and (raw_headers[-1] is None or str(raw_headers[-1]).strip() == ""):
                    raw_headers.pop()
                headers = _validate_headers(raw_headers)
                if len(headers) > MAX_COLUMNS:
                    raise ValueError(f"Worksheet exceeds the {MAX_COLUMNS}-column processing limit.")
                formula_count = 0
                data_rows = []
                for row_number, values in enumerate(
                    sheet.iter_rows(min_row=2, max_row=sheet.max_row or 1, max_col=len(headers), values_only=False),
                    start=2,
                ):
                    row_values = []
                    for cell in values:
                        value = cell.value
                        if isinstance(value, str) and value.startswith("="):
                            formula_count += 1
                        row_values.append(value)
                    if len(row_values) < len(headers):
                        row_values.extend([None] * (len(headers) - len(row_values)))
                    data_rows.append(row_values[:len(headers)])
                if formula_count:
                    warnings.append(
                        f"{formula_count} formula cell(s) were found. Formula text was retained and never executed; "
                        "replace formulas with reviewed values before analysis."
                    )
                frame = pd.DataFrame(data_rows, columns=headers)
            finally:
                book.close()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Excel parsing failed safely: {type(exc).__name__}: {exc}") from exc
        first_data_row = 2
    else:
        raise ValueError("Supported source formats are CSV and XLSX. Legacy XLS, macro-enabled and executable formats are rejected.")

    if frame.empty:
        raise ValueError("The selected source table contains no data rows.")
    if len(frame) > MAX_ROWS:
        raise ValueError(f"The selected table exceeds the {MAX_ROWS:,}-row processing limit.")
    if len(frame.columns) > MAX_COLUMNS:
        raise ValueError(f"The selected table exceeds the {MAX_COLUMNS}-column processing limit.")
    frame = frame.copy()
    source_sha256 = hashlib.sha256(raw).hexdigest()
    file_id = hashlib.sha256((safe_name + "\0" + source_sha256).encode("utf-8")).hexdigest()[:24]
    lineage = [
        [{
            "file_id": file_id,
            "filename": safe_name,
            "sheet": selected_sheet,
            "source_row": int(first_data_row + position),
            "source_sha256": source_sha256,
        }]
        for position in range(len(frame))
    ]
    frame[LINEAGE_COLUMN] = [json.dumps(refs, ensure_ascii=False, separators=(",", ":")) for refs in lineage]
    manifest = {
        "file_id": file_id,
        "filename": safe_name,
        "sheet": selected_sheet,
        "source_sha256": source_sha256,
        "source_bytes": len(raw),
        "row_count": int(len(frame)),
        "column_count": int(len(frame.columns) - 1),
        "columns": [str(column) for column in frame.columns if column != LINEAGE_COLUMN],
        "source_row_numbers": {"first": first_data_row, "last": first_data_row + len(frame) - 1},
        "warnings": warnings,
        "formula_execution": "NEVER_EXECUTED",
    }
    return frame, manifest


def infer_column_roles(frame: pd.DataFrame) -> dict[str, Any]:
    """Suggest semantic roles and physical types; caller must confirm mapping."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("A dataframe is required.")
    roles: dict[str, list[dict[str, Any]]] = {}
    for role, patterns in _ROLE_PATTERNS.items():
        candidates = []
        for column in frame.columns:
            name = str(column)
            if name.startswith("__"):
                continue
            normalized = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")
            score = 0
            for pattern in patterns:
                if re.search(pattern, normalized):
                    score += 1
            if score:
                candidates.append({"column": name, "confidence": min(0.95, 0.55 + 0.2 * score)})
        roles[role] = sorted(candidates, key=lambda item: (-item["confidence"], item["column"]))
    column_types = {}
    for column in frame.columns:
        if str(column).startswith("__"):
            continue
        series = frame[column]
        sample = series.dropna().astype(str).str.strip()
        sample = sample[sample.ne("")].head(100)
        if pd.api.types.is_numeric_dtype(series):
            kind = "numeric"
        elif pd.api.types.is_datetime64_any_dtype(series):
            kind = "datetime"
        elif len(sample) and pd.to_numeric(sample, errors="coerce").notna().mean() >= 0.9:
            kind = "numeric-like text (preserved as text)"
        elif len(sample) and pd.to_datetime(sample, errors="coerce", utc=True).notna().mean() >= 0.9:
            kind = "date-like text (preserved as text)"
        else:
            kind = "categorical/text"
        column_types[str(column)] = kind
    return {"suggested_roles": roles, "column_types": column_types, "automatic_mapping": False}


def validate_research_dataset(
    frame: pd.DataFrame,
    *,
    key_columns: Sequence[str] = (),
    required_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
    numeric_columns: Sequence[str] = (),
    nonnegative_columns: Sequence[str] = (),
    unit_columns: Sequence[str] = (),
    expected_units: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run structural, date, numeric, unit, outlier and lineage checks without mutation."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("A dataframe is required.")
    issues: list[dict[str, Any]] = []
    columns = [str(column) for column in frame.columns if str(column) not in {LINEAGE_COLUMN, JOIN_STATUS_COLUMN}]
    expected_units = dict(expected_units or {})

    def add(check: str, status: str, detail: str, **extra: Any) -> None:
        severity = "ERROR" if status == "FAILED" else ("WARNING" if status == "WARNING" else "INFO")
        issues.append({
            "check": check, "severity": severity, "status": status,
            "detail": detail, **extra,
        })

    for column in required_columns:
        if column not in columns:
            add("required_column", "FAILED", f"Required column missing: {column}")
    if frame.empty:
        add("empty_dataset", "FAILED", "Dataset contains no rows.")
    duplicate_rows = int(frame.drop(columns=[LINEAGE_COLUMN, JOIN_STATUS_COLUMN], errors="ignore").duplicated().sum())
    add(
        "duplicate_rows",
        "WARNING" if duplicate_rows else "PASSED",
        "Exact duplicate data rows were detected." if duplicate_rows else "No exact duplicate data rows found.",
        count=duplicate_rows,
    )

    for column in key_columns:
        if column not in frame.columns:
            add(f"key:{column}", "FAILED", f"Selected key column does not exist: {column}")
            continue
        series = frame[column]
        blank = series.isna() | series.astype(str).str.strip().eq("")
        missing = int(blank.sum())
        duplicate = int(series.loc[~blank].astype(str).duplicated().sum())
        status = "FAILED" if missing else ("WARNING" if duplicate else "PASSED")
        add(
            f"key:{column}", status,
            f"Key {column}: {missing} missing/blank value(s), {duplicate} duplicate value(s).",
            missing=missing, duplicate=duplicate,
        )

    missing_by_column = {}
    for column in columns:
        series = frame[column]
        missing_mask = series.isna()
        if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
            missing_mask = missing_mask | series.astype(str).str.strip().eq("")
        count = int(missing_mask.sum())
        if count:
            missing_by_column[column] = count
    add(
        "missing_values", "WARNING" if missing_by_column else "PASSED",
        "Missing values are reported and retained; no values were imputed or rows removed.",
        counts=missing_by_column,
    )

    date_errors = {}
    for column in date_columns:
        if column not in columns:
            date_errors[column] = {"missing_column": True, "invalid_nonempty": 0}
            continue
        raw = frame[column]
        parsed = pd.to_datetime(raw, errors="coerce", utc=True)
        invalid = raw.notna() & raw.astype(str).str.strip().ne("") & parsed.isna()
        count = int(invalid.sum())
        if count:
            date_errors[column] = {"missing_column": False, "invalid_nonempty": count}
    add(
        "date_validity",
        "FAILED" if any(item.get("missing_column") or item["invalid_nonempty"] for item in date_errors.values()) else "PASSED",
        "Selected date fields must parse as dates. Values were checked but not rewritten.",
        counts=date_errors,
    )

    selected_numeric = list(dict.fromkeys([
        *[column for column in numeric_columns if column in columns],
        *[str(column) for column in frame.columns if str(column) in columns and pd.api.types.is_numeric_dtype(frame[column])],
    ]))
    missing_numeric_columns = [column for column in numeric_columns if column not in columns]
    invalid_numeric: dict[str, Any] = {}
    finite_numeric: dict[str, int] = {}
    for column in selected_numeric:
        raw = frame[column]
        numeric = pd.to_numeric(raw, errors="coerce")
        non_numeric = int((raw.notna() & raw.astype(str).str.strip().ne("") & numeric.isna()).sum())
        nonfinite = int((numeric.notna() & ~np.isfinite(numeric.to_numpy(dtype=float, na_value=np.nan))).sum())
        if non_numeric or nonfinite:
            invalid_numeric[column] = {"non_numeric": non_numeric, "non_finite": nonfinite}
        finite_numeric[column] = int((numeric.notna() & np.isfinite(numeric.to_numpy(dtype=float, na_value=np.nan))).sum())
    for column in missing_numeric_columns:
        invalid_numeric[column] = {"missing_column": True}
    add(
        "numeric_validity",
        "FAILED" if invalid_numeric else "PASSED",
        "Selected numeric fields must contain finite numeric values. Source values are not coerced in place.",
        counts=invalid_numeric,
        valid_numeric_counts=finite_numeric,
    )

    negative_counts = {}
    for column in nonnegative_columns:
        if column not in columns:
            negative_counts[column] = {"missing_column": True}
            continue
        numeric = pd.to_numeric(frame[column], errors="coerce")
        negative_counts[column] = int((numeric < 0).sum())
    add(
        "nonnegative_values",
        "FAILED" if any(value if isinstance(value, int) else value.get("missing_column") for value in negative_counts.values()) else "PASSED",
        "Selected non-negative fields are checked for negative values; no values are changed.",
        counts=negative_counts,
    )

    outlier_counts = {}
    for column in selected_numeric:
        numeric = pd.to_numeric(frame[column], errors="coerce")
        values = numeric[np.isfinite(numeric.to_numpy(dtype=float, na_value=np.nan))]
        if len(values) < 4:
            outlier_counts[column] = {"evaluated": False, "count": 0, "reason": "Fewer than four finite observations."}
            continue
        q1, q3 = float(values.quantile(0.25)), float(values.quantile(0.75))
        spread = q3 - q1
        if spread <= 0:
            count = int(((values < q1) | (values > q3)).sum())
        else:
            count = int(((values < q1 - 1.5 * spread) | (values > q3 + 1.5 * spread)).sum())
        outlier_counts[column] = {"evaluated": True, "count": count}
    add(
        "outlier_screen",
        "WARNING" if any(item.get("count", 0) for item in outlier_counts.values()) else "PASSED",
        "IQR outlier flags are review prompts, not automatic errors or row exclusions.",
        counts=outlier_counts,
        method="1.5 × IQR rule; no observations removed.",
    )

    unit_counts = {}
    unit_errors = {}
    for column in unit_columns:
        if column not in columns:
            unit_errors[column] = "MISSING_COLUMN"
            continue
        values = frame[column].dropna().astype(str).str.strip()
        values = values[values.ne("")]
        unique = sorted(values.unique().tolist())
        unit_counts[column] = unique
        if len(unique) > 1:
            unit_errors[column] = {"inconsistent_units": unique}
        expected = str(expected_units.get(column) or "").strip()
        if expected:
            unexpected = sorted(value for value in unique if value.casefold() != expected.casefold())
            if unexpected:
                unit_errors[column] = {
                    **(unit_errors.get(column, {}) if isinstance(unit_errors.get(column), dict) else {}),
                    "expected": expected,
                    "unexpected": unexpected,
                }
    add(
        "unit_consistency",
        "WARNING" if unit_errors else "PASSED",
        "Units are not converted automatically. Mixed or unexpected units require explicit review.",
        observed_units=unit_counts,
        issues=unit_errors,
    )

    lineage_missing = 0
    lineage_invalid = 0
    if LINEAGE_COLUMN in frame.columns:
        for value in frame[LINEAGE_COLUMN].tolist():
            try:
                refs = json.loads(str(value))
                if not isinstance(refs, list) or not refs:
                    lineage_missing += 1
                    continue
                for ref in refs:
                    if (
                        not isinstance(ref, dict)
                        or not str(ref.get("file_id") or "")
                        or not str(ref.get("filename") or "")
                        or not isinstance(ref.get("source_row"), int)
                        or int(ref.get("source_row")) < 1
                        or not str(ref.get("source_sha256") or "")
                    ):
                        lineage_invalid += 1
            except (TypeError, ValueError):
                lineage_invalid += 1
    else:
        lineage_missing = len(frame)
    lineage_status = "FAILED" if lineage_missing or lineage_invalid else "PASSED"
    add(
        "source_lineage", lineage_status,
        "Every prepared row must carry complete file/sheet/row/hash references." if lineage_missing or lineage_invalid else "Every prepared row has source references.",
        missing=lineage_missing,
        invalid=lineage_invalid,
    )

    errors = [item for item in issues if item["status"] == "FAILED"]
    warnings = [item for item in issues if item["status"] == "WARNING"]
    status = "BLOCKED" if errors else ("REVIEW" if warnings else "PASSED")
    return {
        "status": status,
        "row_count": int(len(frame)),
        "column_count": len(columns),
        "checks": issues,
        "errors": errors,
        "warnings": warnings,
        "checks_performed": len(issues),
        "records_modified_or_removed": 0,
        "interpretation": (
            "Structural validation only. It does not authenticate the source, prove permission, "
            "establish measurement validity, or validate a research conclusion. Human review remains required "
            "for all warnings and any model-specific or scientific assumption."
        ),
    }


def join_research_datasets(
    left: pd.DataFrame,
    right: pd.DataFrame,
    *,
    left_key: str,
    right_key: str,
    how: str = "left",
    relationship: str = "many_to_one",
    confirm_many_to_many: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Join user-selected tables, never match blank keys, and preserve row lineage."""
    if how not in {"left", "right", "inner", "outer"}:
        raise ValueError("Join type must be left, right, inner or outer.")
    if relationship not in {"one_to_one", "one_to_many", "many_to_one", "many_to_many"}:
        raise ValueError("Select a supported relationship/cardinality.")
    if not isinstance(left, pd.DataFrame) or not isinstance(right, pd.DataFrame):
        raise TypeError("Both join inputs must be dataframes.")
    if left_key not in left.columns or right_key not in right.columns:
        raise ValueError("Both selected join-key columns must exist.")
    if LINEAGE_COLUMN not in left.columns or LINEAGE_COLUMN not in right.columns:
        raise ValueError("Both source tables must carry row-level source lineage.")
    if len(left) + len(right) > MAX_ROWS * 2:
        raise ValueError("Join inputs exceed the safe combined source-row limit.")

    reserved = {
        "__shoir_join_key_internal",
        "__shoir_left_key_original",
        "__shoir_right_key_original",
        "__shoir_left_position",
        "__shoir_right_position",
        "__shoir_merge_indicator",
    }
    collisions = reserved.intersection(set(map(str, left.columns)) | set(map(str, right.columns)))
    if collisions:
        raise ValueError("Rename source fields that use reserved join metadata names: " + ", ".join(sorted(collisions)))

    def blank_mask(series: pd.Series) -> pd.Series:
        return series.isna() | series.astype(str).str.strip().eq("")

    def key_token(value: Any, side: str, position: int) -> tuple[Any, ...]:
        try:
            if pd.isna(value) or str(value).strip() == "":
                return ("__MISSING__", side, int(position))
        except (TypeError, ValueError):
            pass
        if isinstance(value, (bool, np.bool_)):
            return ("boolean", bool(value))
        if isinstance(value, (int, float, np.integer, np.floating)):
            number = float(value)
            if not math.isfinite(number):
                return ("__MISSING__", side, int(position))
            return ("number", format(number, ".15g"))
        if isinstance(value, (pd.Timestamp,)):
            return ("datetime", value.isoformat())
        return ("value", type(value).__name__, str(value))

    # Remove the prior stage's indicator only. Its transformation report and
    # the complete source-lineage list are retained elsewhere in the project.
    l = left.drop(columns=[JOIN_STATUS_COLUMN], errors="ignore").copy().reset_index(drop=True)
    r = right.drop(columns=[JOIN_STATUS_COLUMN], errors="ignore").copy().reset_index(drop=True)
    left_blank = blank_mask(l[left_key])
    right_blank = blank_mask(r[right_key])
    l_missing = int(left_blank.sum())
    r_missing = int(right_blank.sum())

    left_tokens = [
        key_token(value, "left", position)
        for position, value in enumerate(l[left_key].tolist())
    ]
    right_tokens = [
        key_token(value, "right", position)
        for position, value in enumerate(r[right_key].tolist())
    ]
    left_counts = Counter(token for token, blank in zip(left_tokens, left_blank.tolist()) if not blank)
    right_counts = Counter(token for token, blank in zip(right_tokens, right_blank.tolist()) if not blank)
    l_dup = int(sum(max(0, count - 1) for count in left_counts.values()))
    r_dup = int(sum(max(0, count - 1) for count in right_counts.values()))

    if relationship == "one_to_one" and (l_dup or r_dup):
        raise ValueError("The selected one-to-one relationship is violated by duplicate non-blank key values.")
    if relationship == "one_to_many" and l_dup:
        raise ValueError("The selected one-to-many relationship requires unique keys in the left table (blank keys are excluded).")
    if relationship == "many_to_one" and r_dup:
        raise ValueError("The selected many-to-one relationship requires unique non-blank keys in the right table.")
    if relationship == "many_to_many" and not confirm_many_to_many:
        raise ValueError("Many-to-many joins can multiply records. Explicitly confirm this relationship before joining.")

    expected_matches = int(sum(
        int(count) * int(right_counts.get(token, 0))
        for token, count in left_counts.items()
    ))
    if expected_matches > MAX_JOIN_ROWS:
        raise ValueError(f"Join would produce at least {expected_matches:,} matched rows, above the {MAX_JOIN_ROWS:,}-row limit.")

    # Internal typed tokens avoid unsafe coercion, and a distinct missing token
    # for each side/row prevents pandas' NA-equals-NA merge behaviour.
    l["__shoir_join_key_internal"] = left_tokens
    r["__shoir_join_key_internal"] = right_tokens
    l["__shoir_left_position"] = np.arange(len(l), dtype=np.int64)
    r["__shoir_right_position"] = np.arange(len(r), dtype=np.int64)
    l_lineage = l.pop(LINEAGE_COLUMN)
    r_lineage = r.pop(LINEAGE_COLUMN)

    same_key = left_key == right_key
    if same_key:
        l.rename(columns={left_key: "__shoir_left_key_original"}, inplace=True)
        r.rename(columns={right_key: "__shoir_right_key_original"}, inplace=True)

    try:
        merged = l.merge(
            r,
            on="__shoir_join_key_internal",
            how=how,
            suffixes=("_left", "_right"),
            indicator="__shoir_merge_indicator",
            validate=relationship,
            sort=False,
        )
    except pd.errors.MergeError as exc:
        raise ValueError(f"Join cardinality validation failed: {exc}") from exc
    if len(merged) > MAX_JOIN_ROWS:
        raise ValueError(f"Joined dataset exceeds the {MAX_JOIN_ROWS:,}-row safety limit.")

    if same_key:
        merged[left_key] = merged["__shoir_left_key_original"].combine_first(
            merged["__shoir_right_key_original"]
        )
        merged.drop(
            columns=["__shoir_left_key_original", "__shoir_right_key_original"],
            inplace=True,
        )

    combined_refs: list[str] = []
    for _, row in merged.iterrows():
        refs: list[dict[str, Any]] = []
        left_position = row.get("__shoir_left_position")
        right_position = row.get("__shoir_right_position")
        if pd.notna(left_position):
            refs.extend(json.loads(str(l_lineage.iloc[int(left_position)])))
        if pd.notna(right_position):
            refs.extend(json.loads(str(r_lineage.iloc[int(right_position)])))
        combined_refs.append(json.dumps(refs, ensure_ascii=False, separators=(",", ":")))

    indicator = merged.pop("__shoir_merge_indicator").astype(str)
    merged.drop(
        columns=[
            "__shoir_join_key_internal",
            "__shoir_left_position",
            "__shoir_right_position",
        ],
        inplace=True,
        errors="ignore",
    )
    merged[LINEAGE_COLUMN] = combined_refs
    merged[JOIN_STATUS_COLUMN] = indicator.tolist()

    counts = indicator.value_counts().to_dict()
    left_unmatched_source_rows = int(sum(
        1 for token in left_tokens if token not in right_counts
    ))
    right_unmatched_source_rows = int(sum(
        1 for token in right_tokens if token not in left_counts
    ))
    warnings = []
    if l_missing or r_missing:
        warnings.append(
            "Blank join keys were preserved as unmatched records; blank keys on opposite sides were never paired."
        )
    if counts.get("left_only", 0) or counts.get("right_only", 0):
        warnings.append("Unmatched source rows remain visible in the prepared dataset where permitted by the selected join type.")
    if relationship == "many_to_many":
        warnings.append("Many-to-many joins can multiply records; verify row multiplication before interpreting totals.")
    report = {
        "status": "REVIEW" if warnings else "JOINED",
        "join_type": how,
        "relationship": relationship,
        "left_key": left_key,
        "right_key": right_key,
        "left_rows": int(len(left)),
        "right_rows": int(len(right)),
        "output_rows": int(len(merged)),
        "matched_rows": int(counts.get("both", 0)),
        "left_only_rows": int(counts.get("left_only", 0)),
        "right_only_rows": int(counts.get("right_only", 0)),
        "left_missing_keys": l_missing,
        "right_missing_keys": r_missing,
        "left_duplicate_key_values": l_dup,
        "right_duplicate_key_values": r_dup,
        "warnings": warnings,
        "unmatched_left_source_rows": left_unmatched_source_rows,
        "unmatched_right_source_rows": right_unmatched_source_rows,
        "rows_removed_by_inner_join": (
            left_unmatched_source_rows + right_unmatched_source_rows if how == "inner" else 0
        ),
        "source_lineage": "PRESERVED_PER_OUTPUT_ROW",
        "blank_key_semantics": "NEVER_MATCH_BLANK_KEYS",
    }
    return merged, report


def lineage_for_row(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    try:
        refs = json.loads(str(row.get(LINEAGE_COLUMN) or "[]"))
    except (TypeError, ValueError):
        return []
    return refs if isinstance(refs, list) else []


def _neutralize_formula(value: Any) -> Any:
    if isinstance(value, str):
        # Spreadsheet applications may ignore or trim leading whitespace and
        # control characters before formula evaluation. Neutralize based on
        # the first meaningful character, but preserve the original text after
        # the protective apostrophe so exported values remain reviewable.
        candidate = value.lstrip(" \t\r\n\v\f")
        if candidate[:1] in {"=", "+", "-", "@"}:
            return "'" + value
    return value


def safe_csv_bytes(frame: pd.DataFrame) -> bytes:
    """Export text safely for spreadsheet consumers; numeric values stay numeric."""
    output = frame.copy()
    for column in output.columns:
        if pd.api.types.is_object_dtype(output[column]) or pd.api.types.is_string_dtype(output[column]):
            output[column] = output[column].map(_neutralize_formula)
    return output.to_csv(index=False, lineterminator="\n").encode("utf-8-sig")


def build_research_evidence_bundle(
    *,
    project: Mapping[str, Any],
    source_files: Mapping[str, bytes],
    prepared: pd.DataFrame | None = None,
    validation: Mapping[str, Any] | None = None,
    transformations: Sequence[Mapping[str, Any]] = (),
    analyses: Sequence[Mapping[str, Any]] = (),
) -> bytes:
    """Build a portable, checksum-verified ZIP without modifying source files."""
    files_manifest = []
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file_id, raw in source_files.items():
            if not raw:
                raise ValueError("Evidence bundle contains an empty source file.")
            digest = hashlib.sha256(raw).hexdigest()
            safe_name = _safe_filename(str(file_id) + "_" + str(project.get("title") or "project"))
            # Use the actual source filename recorded in the project manifest.
            metadata = (project.get("source_files") or {}).get(file_id, {})
            filename = _safe_filename(str(metadata.get("filename") or safe_name))
            archive.writestr("source_files/" + str(file_id) + "_" + filename, raw)
            files_manifest.append({"file_id": file_id, "filename": filename, "bytes": len(raw), "sha256": digest})
        if prepared is not None:
            archive.writestr("prepared/prepared_dataset.csv", safe_csv_bytes(prepared))
            archive.writestr("prepared/row_lineage.json", json.dumps([
                {"prepared_row": int(index) + 1, "source_references": lineage_for_row(row)}
                for index, row in prepared.iterrows()
            ], ensure_ascii=False, indent=2))
        manifest = {
            "format": "shoir-research-evidence",
            "schema_version": 1,
            "project": dict(project),
            "source_files": files_manifest,
            "prepared_rows": int(len(prepared)) if prepared is not None else 0,
            "validation": dict(validation or {}),
            "transformations": [dict(item) for item in transformations],
            "analyses": [dict(item) for item in analyses],
            "generated_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
            "limitations": [
                "File hashes establish integrity only; they do not authenticate source ownership or permission.",
                "Structural validation does not establish scientific or operational validity.",
                "Analysis outputs require researcher review and method-appropriate assumptions.",
            ],
        }
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2, default=str))
        archive.writestr("README.txt", (
            "SHOIR-IE research evidence package\n"
            "Original source files are retained without transformation. Prepared datasets and row lineage are separate.\n"
            "Check manifest.json for hashes, validation, transformation history, and limitations.\n"
        ))
    return archive_buffer.getvalue()



def summarize_numeric_columns(
    frame: pd.DataFrame,
    columns: Sequence[str],
) -> pd.DataFrame:
    """Return descriptive statistics without silently coercing invalid cells."""
    rows = []
    for column in columns:
        if column not in frame.columns:
            raise ValueError(f"Selected measurement column does not exist: {column}")
        raw = frame[column]
        blank_mask = raw.isna()
        if pd.api.types.is_object_dtype(raw) or pd.api.types.is_string_dtype(raw):
            blank_mask = blank_mask | raw.astype(str).str.strip().eq("")
        numeric = pd.to_numeric(raw, errors="coerce")
        finite_mask = numeric.notna() & np.isfinite(numeric.astype(float))
        valid = numeric[finite_mask].astype(float)
        invalid = int((~blank_mask & numeric.isna()).sum())
        nonfinite = int((numeric.notna() & ~np.isfinite(numeric.astype(float))).sum())
        rows.append({
            "variable": str(column),
            "n_valid": int(len(valid)),
            "n_missing": int(blank_mask.sum()),
            "n_non_numeric": invalid,
            "n_non_finite": nonfinite,
            "mean": float(valid.mean()) if len(valid) else None,
            "standard_deviation": float(valid.std(ddof=1)) if len(valid) > 1 else None,
            "median": float(valid.median()) if len(valid) else None,
            "q1": float(valid.quantile(0.25)) if len(valid) else None,
            "q3": float(valid.quantile(0.75)) if len(valid) else None,
            "minimum": float(valid.min()) if len(valid) else None,
            "maximum": float(valid.max()) if len(valid) else None,
        })
    return pd.DataFrame(rows)


def run_two_group_analysis(
    frame: pd.DataFrame,
    *,
    value_column: str,
    group_column: str,
    group_a: Any,
    group_b: Any,
    method: str = "welch_t",
    alpha: float = 0.05,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Run a declared two-group method with assumptions, effect and CI diagnostics."""
    from scipy import stats

    if method not in {"welch_t", "mann_whitney"}:
        raise ValueError("Choose Welch independent-samples t-test or Mann-Whitney U.")
    if value_column not in frame.columns or group_column not in frame.columns:
        raise ValueError("Choose existing measurement and group columns.")
    if str(group_a) == str(group_b):
        raise ValueError("Select two different groups.")
    observed_group_values = frame[group_column].dropna()
    group_types = {type(value).__name__ for value in observed_group_values.tolist()}
    if len(group_types) > 1:
        raise ValueError(
            "Grouping field contains mixed underlying value types. Normalize the group column explicitly before testing."
        )
    if not (0.001 <= alpha <= 0.2):
        raise ValueError("Alpha must be between 0.001 and 0.2.")
    if not (0.8 <= confidence <= 0.999):
        raise ValueError("Confidence level must be between 0.80 and 0.999.")

    group_tokens = frame[group_column].map(
        lambda value: "" if pd.isna(value) else str(value)
    )
    selected_mask = group_tokens.isin([str(group_a), str(group_b)])
    selected = frame.loc[selected_mask, [group_column, value_column]].copy()
    selected_tokens = group_tokens.loc[selected_mask]
    numeric = pd.to_numeric(selected[value_column], errors="coerce")
    finite_mask = numeric.notna() & np.isfinite(numeric.astype(float))
    valid = selected.loc[finite_mask].copy()
    valid_tokens = selected_tokens.loc[finite_mask]
    valid[value_column] = numeric.loc[finite_mask].astype(float)
    excluded = int(len(selected) - len(valid))
    x = valid.loc[valid_tokens == str(group_a), value_column].to_numpy(dtype=float)
    y = valid.loc[valid_tokens == str(group_b), value_column].to_numpy(dtype=float)
    if len(x) < 2 or len(y) < 2:
        raise ValueError("Each selected group must contain at least two finite numeric observations.")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ValueError("Non-finite group values are not suitable for analysis.")

    diff = float(np.mean(x) - np.mean(y))
    assumptions: dict[str, Any] = {
        "independence": "Requires researcher confirmation from the study design; it cannot be verified from column values.",
        "missing_or_invalid_observations_excluded": excluded,
        "group_a_n": int(len(x)),
        "group_b_n": int(len(y)),
    }
    if 3 <= len(x) <= 5000:
        assumptions["group_a_shapiro_p"] = float(stats.shapiro(x).pvalue)
    else:
        assumptions["group_a_normality_check"] = "NOT_RUN_OUTSIDE_SHAPIRO_SAMPLE_RANGE"
    if 3 <= len(y) <= 5000:
        assumptions["group_b_shapiro_p"] = float(stats.shapiro(y).pvalue)
    else:
        assumptions["group_b_normality_check"] = "NOT_RUN_OUTSIDE_SHAPIRO_SAMPLE_RANGE"

    if method == "welch_t":
        test = stats.ttest_ind(x, y, equal_var=False, alternative="two-sided")
        vx, vy = float(np.var(x, ddof=1)), float(np.var(y, ddof=1))
        se2 = vx / len(x) + vy / len(y)
        if se2 <= 0:
            raise ValueError("Both groups have zero within-group variance; a t statistic is undefined.")
        degrees = (se2 ** 2) / (
            ((vx / len(x)) ** 2 / (len(x) - 1))
            + ((vy / len(y)) ** 2 / (len(y) - 1))
        )
        critical = float(stats.t.ppf(1 - (1 - confidence) / 2, degrees))
        standard_error = math.sqrt(se2)
        ci = [diff - critical * standard_error, diff + critical * standard_error]
        pooled_sd = math.sqrt(
            (((len(x) - 1) * vx) + ((len(y) - 1) * vy))
            / (len(x) + len(y) - 2)
        )
        cohen_d = diff / pooled_sd if pooled_sd > 0 else None
        correction = 1 - (3 / (4 * (len(x) + len(y)) - 9))
        effect = correction * cohen_d if cohen_d is not None else None
        statistic = float(test.statistic)
        p_value = float(test.pvalue)
        assumptions.update({
            "variance_equality": "NOT_REQUIRED_WELCH",
            "group_a_variance": vx,
            "group_b_variance": vy,
            "welch_degrees_of_freedom": float(degrees),
        })
        effect_name = "Hedges g (small-sample corrected Cohen d)"
    else:
        test = stats.mannwhitneyu(x, y, alternative="two-sided", method="auto")
        statistic = float(test.statistic)
        p_value = float(test.pvalue)
        rank_biserial = float((2 * test.statistic) / (len(x) * len(y)) - 1)
        rng = np.random.default_rng(2026)
        resamples = 3000
        sampled_differences = np.empty(resamples, dtype=float)
        for index in range(resamples):
            sampled_x = rng.choice(x, size=len(x), replace=True)
            sampled_y = rng.choice(y, size=len(y), replace=True)
            sampled_differences[index] = np.median(sampled_x) - np.median(sampled_y)
        tail = (1 - confidence) / 2
        ci = [
            float(np.quantile(sampled_differences, tail)),
            float(np.quantile(sampled_differences, 1 - tail)),
        ]
        diff = float(np.median(x) - np.median(y))
        effect = rank_biserial
        effect_name = "Rank-biserial correlation"
        assumptions["bootstrap"] = {"resamples": resamples, "seed": 2026, "interval": "percentile CI for median difference"}
    return {
        "method": "Welch independent-samples t-test" if method == "welch_t" else "Mann-Whitney U",
        "group_column": group_column,
        "value_column": value_column,
        "group_a": str(group_a),
        "group_b": str(group_b),
        "sample_sizes": {"a": int(len(x)), "b": int(len(y))},
        "excluded_rows": excluded,
        "estimate_a_minus_b": diff,
        "confidence_level": confidence,
        "confidence_interval": ci,
        "test_statistic": statistic,
        "p_value": p_value,
        "alpha": alpha,
        "significant_at_alpha": bool(p_value < alpha),
        "effect_size_name": effect_name,
        "effect_size": float(effect) if effect is not None else None,
        "assumptions_and_checks": assumptions,
        "data_fingerprint": hashlib.sha256(
            pd.util.hash_pandas_object(valid, index=True).to_numpy().tobytes()
        ).hexdigest(),
        "interpretation": (
            "Association/difference in the supplied sample only. Statistical significance does not establish causation, "
            "measurement validity, sampling representativeness or practical importance."
        ),
    }


def run_holdout_regression(
    frame: pd.DataFrame,
    *,
    feature_columns: Sequence[str],
    target_column: str,
    test_fraction: float = 0.2,
    random_seed: int = 2026,
    allow_complete_case_exclusion: bool = False,
    split_strategy: str = "random",
    group_column: str | None = None,
    time_column: str | None = None,
) -> dict[str, Any]:
    """Fit on training data only; support random, group-aware and chronological holdouts."""
    from sklearn.linear_model import LinearRegression
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    from sklearn.model_selection import GroupShuffleSplit, train_test_split

    features = [str(column) for column in feature_columns]
    if not features or len(features) != len(set(features)):
        raise ValueError("Select one or more unique predictor columns.")
    if target_column not in frame.columns or any(column not in frame.columns for column in features):
        raise ValueError("Selected target and predictor columns must exist.")
    if target_column in features:
        raise ValueError("The dependent variable cannot also be a predictor.")
    if split_strategy not in {"random", "group", "chronological"}:
        raise ValueError("Choose random, group-aware or chronological holdout.")
    if not (0.1 <= test_fraction <= 0.4):
        raise ValueError("Holdout fraction must be between 10% and 40%.")
    if split_strategy == "group":
        if not group_column or group_column not in frame.columns:
            raise ValueError("Select an existing group/subject column for group-aware validation.")
        if group_column in features or group_column == target_column:
            raise ValueError("Group identifiers cannot also be predictors or the target.")
        if time_column:
            raise ValueError("Choose only one split strategy field; group split does not use a time column.")
    if split_strategy == "chronological":
        if not time_column or time_column not in frame.columns:
            raise ValueError("Select an existing date/time column for chronological validation.")
        if time_column in features or time_column == target_column:
            raise ValueError("Time split fields cannot also be predictors or the target.")
        if group_column:
            raise ValueError("Choose only one split strategy field; chronological split does not use a group column.")
    if split_strategy == "random" and (group_column or time_column):
        raise ValueError("Random row split does not accept a group/time partition field. Select the relevant strategy.")

    columns = features + [target_column]
    numeric = frame[columns].apply(pd.to_numeric, errors="coerce")
    finite_mask = pd.Series(
        np.isfinite(numeric.to_numpy(dtype=float)).all(axis=1),
        index=frame.index,
    )
    split_metadata = frame.index.to_series().map(lambda _value: True)
    parsed_times = None
    normalized_groups = None
    if split_strategy == "group":
        raw_groups = frame[group_column]
        group_valid = raw_groups.notna() & raw_groups.astype(str).str.strip().ne("")
        split_metadata &= group_valid
        normalized_groups = raw_groups.astype(str)
    elif split_strategy == "chronological":
        parsed_times = pd.to_datetime(frame[time_column], errors="coerce", utc=True)
        split_metadata &= parsed_times.notna()

    valid_mask = finite_mask & split_metadata
    excluded = int((~valid_mask).sum())
    if excluded and not allow_complete_case_exclusion:
        raise ValueError(
            f"{excluded} row(s) contain missing/invalid model inputs or split identifiers. "
            "Review them and explicitly confirm complete-case exclusion before fitting."
        )
    # Use a unique positional index for partition membership. Imported frames
    # can contain duplicate pandas index labels; splitting by labels and then
    # selecting with .loc could silently duplicate or misassign observations.
    prepared = numeric.loc[valid_mask].reset_index(drop=True)
    selected_groups = (
        normalized_groups.loc[valid_mask].reset_index(drop=True)
        if split_strategy == "group" else None
    )
    selected_times = (
        parsed_times.loc[valid_mask].reset_index(drop=True)
        if split_strategy == "chronological" else None
    )
    if len(prepared) < 10:
        raise ValueError("At least 10 complete observations are required for a holdout regression.")
    selected_indices = np.arange(len(prepared), dtype=np.int64)

    group_overlap = None
    train_group_count = None
    holdout_group_count = None
    chronological_order = None
    cutoff = None
    if split_strategy == "random":
        train_idx, test_idx = train_test_split(
            selected_indices,
            test_size=test_fraction,
            random_state=int(random_seed),
            shuffle=True,
        )
    elif split_strategy == "group":
        groups = selected_groups.astype(str).to_numpy()
        if len(set(groups)) < 2:
            raise ValueError("Group-aware validation requires at least two distinct groups.")
        splitter = GroupShuffleSplit(
            n_splits=1,
            test_size=test_fraction,
            random_state=int(random_seed),
        )
        train_positions, test_positions = next(
            splitter.split(prepared, groups=groups)
        )
        train_idx = selected_indices[train_positions]
        test_idx = selected_indices[test_positions]
        train_groups = set(groups[train_positions])
        test_groups = set(groups[test_positions])
        train_group_count = len(train_groups)
        holdout_group_count = len(test_groups)
        group_overlap = bool(train_groups.intersection(test_groups))
        if group_overlap:
            raise RuntimeError("Group-aware train and holdout partitions overlap.")
    else:
        time_values = selected_times
        unique_times = sorted(time_values.unique())
        if len(unique_times) < 2:
            raise ValueError("Chronological holdout requires at least two distinct time periods.")
        test_periods = max(1, int(math.ceil(len(unique_times) * test_fraction)))
        test_times = set(unique_times[-test_periods:])
        train_mask = ~time_values.isin(test_times)
        test_mask = time_values.isin(test_times)
        train_idx = prepared.index[train_mask].to_numpy()
        test_idx = prepared.index[test_mask].to_numpy()
        if len(train_idx) == 0:
            raise ValueError("Chronological split left no earlier training observations.")
        cutoff = pd.Timestamp(min(test_times)).isoformat() if test_times else None
        chronological_order = bool(
            time_values.loc[train_idx].max() < time_values.loc[test_idx].min()
        )
        if not chronological_order:
            raise RuntimeError("Chronological training observations must precede every holdout observation.")

    if set(train_idx) & set(test_idx):
        raise RuntimeError("Train and holdout partitions overlap.")
    if len(test_idx) < 2:
        raise ValueError(
            "The selected holdout strategy produces fewer than two holdout rows. "
            "Provide more observations/groups/periods or adjust the test fraction."
        )
    if len(train_idx) <= len(features):
        raise ValueError(
            "Training rows must exceed the number of predictors to leave residual degrees of freedom."
        )

    model = LinearRegression()
    model.fit(prepared.loc[train_idx, features], prepared.loc[train_idx, target_column])
    predicted = model.predict(prepared.loc[test_idx, features])
    observed = prepared.loc[test_idx, target_column].to_numpy(dtype=float)
    train_predicted = model.predict(prepared.loc[train_idx, features])
    train_observed = prepared.loc[train_idx, target_column].to_numpy(dtype=float)
    return {
        "method": "Ordinary least squares linear regression with " + split_strategy + " holdout",
        "predictors": features,
        "dependent_variable": target_column,
        "sample_size": int(len(prepared)),
        "excluded_rows": excluded,
        "train_rows": int(len(train_idx)),
        "holdout_rows": int(len(test_idx)),
        "train_r_squared": float(r2_score(train_observed, train_predicted)),
        "holdout_r_squared": float(r2_score(observed, predicted)),
        "holdout_mae": float(mean_absolute_error(observed, predicted)),
        "holdout_rmse": float(math.sqrt(mean_squared_error(observed, predicted))),
        "intercept": float(model.intercept_),
        "coefficients": {name: float(value) for name, value in zip(features, model.coef_)},
        "split_strategy": split_strategy,
        "group_column": group_column if split_strategy == "group" else None,
        "time_column": time_column if split_strategy == "chronological" else None,
        "group_overlap": group_overlap,
        "train_group_count": train_group_count,
        "holdout_group_count": holdout_group_count,
        "chronological_order_verified": chronological_order,
        "holdout_time_cutoff_utc": cutoff,
        "random_seed": int(random_seed) if split_strategy in {"random", "group"} else None,
        "holdout_fraction": float(test_fraction),
        "partition_overlap": False,
        "fit_scope": "TRAINING_ROWS_ONLY",
        "assumptions_and_limitations": [
            "Linearity and residual assumptions require separate diagnostics and researcher review.",
            "Random row splits can leak repeated-subject or time-ordered information; choose a group or chronological strategy when the study design requires it.",
            "Group split prevents the same declared group from entering both partitions, but does not prevent all forms of feature/target leakage.",
            "Chronological split trains only on earlier dates and holds out the latest periods; it does not simulate rolling-origin validation.",
            "Holdout metrics estimate performance only for the sampled partition and do not prove generalisation to a new institution or period.",
        ],
        "data_fingerprint": hashlib.sha256(
            pd.util.hash_pandas_object(prepared, index=True).to_numpy().tobytes()
        ).hexdigest(),
    }


def run_before_after_analysis(
    frame: pd.DataFrame,
    *,
    subject_column: str,
    before_column: str,
    after_column: str,
    method: str = "paired_t",
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Analyse matched before/after observations using one row per subject."""
    from scipy import stats

    if method not in {"paired_t", "wilcoxon"}:
        raise ValueError("Choose paired t-test or Wilcoxon signed-rank.")
    for column in (subject_column, before_column, after_column):
        if column not in frame.columns:
            raise ValueError(f"Selected field does not exist: {column}")
    if len({subject_column, before_column, after_column}) != 3:
        raise ValueError("Choose three different subject, before and after columns.")
    if not (0.8 <= confidence <= 0.999):
        raise ValueError("Confidence level must be between 0.80 and 0.999.")
    selected = frame[[subject_column, before_column, after_column]].copy()
    if selected[subject_column].isna().any() or selected[subject_column].astype(str).str.strip().eq("").any():
        raise ValueError("Matched subject identifiers must be present.")
    if selected[subject_column].astype(str).duplicated().any():
        raise ValueError("Each subject must appear once; aggregate repeated measures or select a repeated-measures method.")
    before = pd.to_numeric(selected[before_column], errors="coerce")
    after = pd.to_numeric(selected[after_column], errors="coerce")
    valid = before.notna() & after.notna() & np.isfinite(before.to_numpy(dtype=float, na_value=np.nan)) & np.isfinite(after.to_numpy(dtype=float, na_value=np.nan))
    excluded = int((~valid).sum())
    before_values = before.loc[valid].to_numpy(dtype=float)
    after_values = after.loc[valid].to_numpy(dtype=float)
    if len(before_values) < 3:
        raise ValueError("At least three complete matched pairs are required.")
    differences = after_values - before_values
    if not np.isfinite(differences).all():
        raise ValueError("Paired differences contain non-finite values.")
    mean_difference = float(np.mean(differences))
    median_difference = float(np.median(differences))
    sd_difference = float(np.std(differences, ddof=1))
    assumptions = {
        "matched_pairs": True,
        "unique_subjects": True,
        "complete_pairs": int(len(differences)),
        "excluded_incomplete_or_invalid_pairs": excluded,
        "difference_normality_shapiro_p": (
            float(stats.shapiro(differences).pvalue)
            if 3 <= len(differences) <= 5000 else None
        ),
        "independence_between_subjects": "Requires confirmation from the study design; not inferable from the data table.",
    }
    analysis_status = "COMPUTED"
    if method == "paired_t":
        estimate = mean_difference
        if sd_difference <= 0:
            # The mean change is estimable, but the paired t statistic,
            # inferential confidence interval and Cohen dz are undefined when
            # all observed differences are identical. Preserve the data audit
            # and report inferential quantities as unavailable.
            interval = None
            effect = None
            effect_name = "Undefined (zero variance in paired differences)"
            statistic = None
            p_value = None
            analysis_status = "INDETERMINATE_ZERO_VARIANCE"
            assumptions["paired_t_test_estimable"] = False
            assumptions["zero_variance_in_paired_differences"] = True
        else:
            test = stats.ttest_rel(after_values, before_values, alternative="two-sided")
            se = sd_difference / math.sqrt(len(differences))
            critical = float(stats.t.ppf(1 - (1 - confidence) / 2, len(differences) - 1))
            interval = [mean_difference - critical * se, mean_difference + critical * se]
            effect = mean_difference / sd_difference
            effect_name = "Cohen dz (mean paired difference / SD of differences)"
            statistic = float(test.statistic)
            p_value = float(test.pvalue)
            assumptions["paired_t_test_estimable"] = True
    else:
        if np.allclose(differences, 0):
            raise ValueError("All paired differences are zero; Wilcoxon statistic is undefined.")
        test = stats.wilcoxon(after_values, before_values, alternative="two-sided", method="auto")
        rng = np.random.default_rng(2026)
        samples = rng.choice(differences, size=(3000, len(differences)), replace=True)
        boot_medians = np.median(samples, axis=1)
        tail = (1 - confidence) / 2
        interval = [
            float(np.quantile(boot_medians, tail)),
            float(np.quantile(boot_medians, 1 - tail)),
        ]
        absolute_ranks = stats.rankdata(np.abs(differences))
        positive_rank_sum = float(absolute_ranks[differences > 0].sum())
        negative_rank_sum = float(absolute_ranks[differences < 0].sum())
        rank_total = positive_rank_sum + negative_rank_sum
        rank_biserial = (
            (positive_rank_sum - negative_rank_sum) / rank_total
            if rank_total > 0 else 0.0
        )
        effect = rank_biserial
        effect_name = "Wilcoxon rank statistic scaled effect (exploratory)"
        estimate = median_difference
        statistic = float(test.statistic)
        p_value = float(test.pvalue)
        assumptions["bootstrap"] = {"resamples": 3000, "seed": 2026, "interval": "percentile CI for median paired difference"}
    return {
        "status": analysis_status,
        "method": "Paired-samples t-test" if method == "paired_t" else "Wilcoxon signed-rank test",
        "subject_column": subject_column,
        "before_column": before_column,
        "after_column": after_column,
        "sample_size": int(len(differences)),
        "excluded_pairs": excluded,
        "mean_before": float(np.mean(before_values)),
        "mean_after": float(np.mean(after_values)),
        "mean_paired_difference_after_minus_before": mean_difference,
        "median_paired_difference_after_minus_before": median_difference,
        "estimate": estimate,
        "confidence_level": confidence,
        "confidence_interval": interval,
        "test_statistic": statistic,
        "p_value": p_value,
        "effect_size": None if effect is None else float(effect),
        "effect_size_name": effect_name,
        "assumptions_and_checks": assumptions,
        "data_fingerprint": hashlib.sha256(
            pd.util.hash_pandas_object(
                pd.DataFrame({
                    "subject": selected.loc[valid, subject_column].astype(str),
                    "before": before_values,
                    "after": after_values,
                }),
                index=True,
            ).to_numpy().tobytes()
        ).hexdigest(),
        "interpretation": (
            "All paired differences are identical; inferential paired-t statistics, confidence intervals and standardized effect sizes are undefined. "
            "The observed mean change is descriptive only. "
            if analysis_status == "INDETERMINATE_ZERO_VARIANCE" else
            "Paired sample change only. The analysis does not establish causation, exclude secular trends, "
            "control concurrent changes, or validate the measurement process."
        ),
    }


def run_correlation_analysis(
    frame: pd.DataFrame,
    *,
    x_column: str,
    y_column: str,
    method: str = "pearson",
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Run an explicitly selected Pearson or Spearman correlation."""
    from scipy import stats

    if method not in {"pearson", "spearman"}:
        raise ValueError("Choose Pearson or Spearman correlation.")
    if x_column == y_column:
        raise ValueError("Choose two different variables.")
    if x_column not in frame.columns or y_column not in frame.columns:
        raise ValueError("Selected variables must exist.")
    if not (0.8 <= confidence <= 0.999):
        raise ValueError("Confidence level must be between 0.80 and 0.999.")
    x = pd.to_numeric(frame[x_column], errors="coerce")
    y = pd.to_numeric(frame[y_column], errors="coerce")
    finite = x.notna() & y.notna() & np.isfinite(x.to_numpy(dtype=float, na_value=np.nan)) & np.isfinite(y.to_numpy(dtype=float, na_value=np.nan))
    excluded = int((~finite).sum())
    xv = x.loc[finite].to_numpy(dtype=float)
    yv = y.loc[finite].to_numpy(dtype=float)
    if len(xv) < 4:
        raise ValueError("At least four complete numeric pairs are required for correlation.")
    if np.std(xv) <= 0 or np.std(yv) <= 0:
        raise ValueError("Correlation is undefined for a constant variable.")
    if method == "pearson":
        result = stats.pearsonr(xv, yv)
        coefficient = float(result.statistic)
        p_value = float(result.pvalue)
        # Fisher z interval; the approximation is reported and needs sample-design review.
        if len(xv) <= 3:
            interval = None
        else:
            z = np.arctanh(np.clip(coefficient, -0.999999999, 0.999999999))
            se = 1 / math.sqrt(len(xv) - 3)
            critical = float(stats.norm.ppf(1 - (1 - confidence) / 2))
            interval = [
                float(np.tanh(z - critical * se)),
                float(np.tanh(z + critical * se)),
            ]
        ci_method = "Fisher z approximate confidence interval"
    else:
        result = stats.spearmanr(xv, yv, alternative="two-sided")
        coefficient = float(result.statistic)
        p_value = float(result.pvalue)
        interval = None
        ci_method = "Not calculated for Spearman in this workflow"
    return {
        "method": "Pearson correlation" if method == "pearson" else "Spearman rank correlation",
        "x_variable": x_column,
        "y_variable": y_column,
        "sample_size": int(len(xv)),
        "excluded_rows": excluded,
        "correlation_coefficient": coefficient,
        "p_value": p_value,
        "confidence_level": confidence,
        "confidence_interval": interval,
        "confidence_interval_method": ci_method,
        "assumptions_and_limitations": [
            "Correlation does not establish causation.",
            "Pearson evaluates linear association and is sensitive to outliers.",
            "Spearman evaluates monotonic rank association.",
            "Independence and sampling design require researcher confirmation.",
        ],
        "data_fingerprint": hashlib.sha256(
            pd.util.hash_pandas_object(
                pd.DataFrame({"x": xv, "y": yv}), index=True
            ).to_numpy().tobytes()
        ).hexdigest(),
    }
