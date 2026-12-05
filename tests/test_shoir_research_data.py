"""Regression coverage for linked research data intake and row lineage."""
from __future__ import annotations

import io
import json
import zipfile

import pandas as pd
import pytest
from openpyxl import Workbook

from shoir_research_data import (
    JOIN_STATUS_COLUMN,
    LINEAGE_COLUMN,
    build_research_evidence_bundle,
    infer_column_roles,
    join_research_datasets,
    lineage_for_row,
    list_workbook_sheets,
    read_research_source,
    safe_csv_bytes,
    summarize_numeric_columns,
    validate_research_dataset,
)


def _csv(text: str):
    return text.encode("utf-8")


def test_csv_intake_preserves_original_source_rows_and_sha256():
    frame, manifest = read_research_source(
        _csv("item_id,quantity,location\nSKU-1,10,Riyadh\nSKU-2,4,Jeddah\n"),
        "inventory.csv",
    )
    assert manifest["filename"] == "inventory.csv"
    assert manifest["row_count"] == 2
    assert manifest["source_row_numbers"] == {"first": 2, "last": 3}
    assert frame[LINEAGE_COLUMN].map(lambda value: json.loads(value)[0]["source_row"]).tolist() == [2, 3]
    assert frame[LINEAGE_COLUMN].map(lambda value: json.loads(value)[0]["source_sha256"]).nunique() == 1


def test_csv_duplicate_or_blank_headers_are_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        read_research_source(_csv("sku,SKU\nA,1\n"), "duplicates.csv")
    with pytest.raises(ValueError, match="Blank"):
        read_research_source(_csv("sku,,location\nA,1,Riyadh\n"), "blank.csv")


def test_unsupported_and_oversized_uploads_are_rejected():
    with pytest.raises(ValueError, match="Supported source formats"):
        read_research_source(b"fake", "payload.xlsm")
    with pytest.raises(ValueError, match="20 MiB"):
        read_research_source(b"x" * (20 * 1024 * 1024 + 1), "large.csv")


def test_xlsx_sheet_selection_is_explicit_and_formulas_are_not_evaluated():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Movements"
    sheet.append(["item_id", "quantity"])
    sheet.append(["SKU-1", 12])
    sheet["B3"] = "=1+2"
    extra = workbook.create_sheet("Notes")
    extra.append(["note"])
    extra.append(["synthetic workbook"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    raw = buffer.getvalue()

    assert list_workbook_sheets(raw, "multi.xlsx") == ["Movements", "Notes"]
    with pytest.raises(ValueError, match="Select a worksheet"):
        read_research_source(raw, "multi.xlsx")
    frame, manifest = read_research_source(raw, "multi.xlsx", sheet_name="Movements")
    assert frame.loc[1, "quantity"] == "=1+2"
    assert any("formula cell" in warning.lower() for warning in manifest["warnings"])
    assert json.loads(frame.loc[0, LINEAGE_COLUMN])[0]["source_row"] == 2


def test_role_inference_is_only_a_suggestion_and_reports_types():
    frame, _ = read_research_source(
        _csv("supplier_id,order_date,quantity,unit_cost,warehouse\nS1,2026-01-01,5,2.5,North\n"),
        "orders.csv",
    )
    result = infer_column_roles(frame)
    assert result["automatic_mapping"] is False
    assert result["suggested_roles"]["supplier"][0]["column"] == "supplier_id"
    assert result["suggested_roles"]["date"][0]["column"] == "order_date"
    assert result["suggested_roles"]["quantity"][0]["column"] == "quantity"
    assert "unit_cost" in result["column_types"]


def test_validation_reports_missing_keys_and_retains_all_rows():
    frame, _ = read_research_source(
        _csv("record_id,value\nA,1\n,2\nA,3\n"),
        "observations.csv",
    )
    report = validate_research_dataset(frame, key_columns=["record_id"])
    assert report["status"] == "BLOCKED"
    assert len(frame) == report["row_count"] == 3
    key_check = next(item for item in report["checks"] if item["check"] == "key:record_id")
    assert key_check["missing"] == 1
    assert key_check["duplicate"] == 1
    assert report["records_modified_or_removed"] == 0


def test_left_join_retains_unmatched_left_rows_and_source_references():
    left, _ = read_research_source(
        _csv("supplier_id,po_id\nS1,P1\nS2,P2\n"),
        "purchase_orders.csv",
    )
    right, _ = read_research_source(
        _csv("supplier_id,supplier_name\nS1,Alpha\n"),
        "suppliers.csv",
    )
    joined, report = join_research_datasets(
        left, right, left_key="supplier_id", right_key="supplier_id",
        how="left", relationship="many_to_one",
    )
    assert len(joined) == 2
    assert report["matched_rows"] == 1
    assert report["left_only_rows"] == 1
    assert joined[JOIN_STATUS_COLUMN].tolist() == ["both", "left_only"]
    refs = lineage_for_row(joined.iloc[0])
    assert {item["filename"] for item in refs} == {"purchase_orders.csv", "suppliers.csv"}
    assert len(lineage_for_row(joined.iloc[1])) == 1
    assert report["source_lineage"] == "PRESERVED_PER_OUTPUT_ROW"


def test_inner_join_reports_rows_not_present_in_output_and_does_not_claim_retention():
    left, _ = read_research_source(_csv("id,value\n1,a\n2,b\n"), "left.csv")
    right, _ = read_research_source(_csv("id,flag\n1,x\n3,y\n"), "right.csv")
    joined, report = join_research_datasets(
        left, right, left_key="id", right_key="id", how="inner",
        relationship="one_to_one",
    )
    assert len(joined) == 1
    assert report["left_only_rows"] == 0
    assert report["right_only_rows"] == 0
    assert report["rows_removed_by_inner_join"] == 2


def test_relationship_validation_blocks_unexpected_duplicate_keys():
    left, _ = read_research_source(_csv("id,value\n1,a\n1,b\n"), "left.csv")
    right, _ = read_research_source(_csv("id,flag\n1,x\n"), "right.csv")
    with pytest.raises(ValueError, match="unique keys in the left"):
        join_research_datasets(
            left, right, left_key="id", right_key="id",
            relationship="one_to_many",
        )


def test_many_to_many_requires_explicit_confirmation():
    left, _ = read_research_source(_csv("id,value\n1,a\n1,b\n"), "left.csv")
    right, _ = read_research_source(_csv("id,flag\n1,x\n1,y\n"), "right.csv")
    with pytest.raises(ValueError, match="Explicitly confirm"):
        join_research_datasets(
            left, right, left_key="id", right_key="id",
            relationship="many_to_many",
        )
    joined, report = join_research_datasets(
        left, right, left_key="id", right_key="id",
        relationship="many_to_many", confirm_many_to_many=True,
    )
    assert len(joined) == 4
    assert report["status"] == "REVIEW"
    assert any("multiply records" in item for item in report["warnings"])


def test_safe_csv_export_neutralizes_formula_like_text_without_changing_numbers():
    frame = pd.DataFrame({
        "text": ["=1+1", "+cmd", "-text", "@formula", "normal"],
        "quantity": [1, 2, 3, 4, -5],
    })
    output = safe_csv_bytes(frame).decode("utf-8-sig")
    assert "'=1+1" in output
    assert "'+cmd" in output
    assert "'-text" in output
    assert "'@formula" in output
    assert "-5" in output


def test_evidence_bundle_includes_original_source_prepared_rows_and_manifest():
    raw = _csv("id,value\nA,1\n")
    frame, manifest = read_research_source(raw, "sample.csv")
    bundle = build_research_evidence_bundle(
        project={"title": "Test project", "source_files": {manifest["file_id"]: {"filename": "sample.csv"}}},
        source_files={manifest["file_id"]: raw},
        prepared=frame,
        validation=validate_research_dataset(frame),
        transformations=[{"step": "ingest", "rows": 1}],
    )
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        names = archive.namelist()
        assert "manifest.json" in names
        assert "prepared/prepared_dataset.csv" in names
        assert "prepared/row_lineage.json" in names
        assert any(name.endswith("sample.csv") for name in names)
        saved = json.loads(archive.read("manifest.json"))
        assert saved["source_files"][0]["sha256"] == manifest["source_sha256"]
        assert saved["prepared_rows"] == 1



def test_blank_csv_rows_are_preserved_so_source_row_numbers_do_not_shift():
    frame, manifest = read_research_source(
        _csv("id,value\nA,1\n\nB,2\n"),
        "blank_line.csv",
    )
    assert len(frame) == 3
    source_rows = [
        json.loads(value)[0]["source_row"]
        for value in frame[LINEAGE_COLUMN]
    ]
    assert source_rows == [2, 3, 4]
    assert manifest["source_row_numbers"]["last"] == 4



def test_independent_validation_checks_dates_units_numeric_ranges_and_outliers_without_mutation():
    frame, _ = read_research_source(
        _csv(
            "record_id,event_date,quantity,unit,currency\n"
            "A,2026-01-01,10,each,SAR\n"
            "B,2026-01-02,12,each,SAR\n"
            "C,not-a-date,-3,kg,USD\n"
            "D,2026-01-04,1000,each,SAR\n"
        ),
        "validation.csv",
    )
    original = frame.copy(deep=True)
    report = validate_research_dataset(
        frame,
        key_columns=["record_id"],
        required_columns=["quantity"],
        date_columns=["event_date"],
        numeric_columns=["quantity"],
        nonnegative_columns=["quantity"],
        unit_columns=["unit", "currency"],
        expected_units={"unit": "each", "currency": "SAR"},
    )
    statuses = {item["check"]: item["status"] for item in report["checks"]}
    assert statuses["date_validity"] == "FAILED"
    assert statuses["numeric_validity"] == "PASSED"
    assert statuses["nonnegative_values"] == "FAILED"
    assert statuses["unit_consistency"] == "WARNING"
    assert statuses["outlier_screen"] == "WARNING"
    assert report["status"] == "BLOCKED"
    pd.testing.assert_frame_equal(frame, original)


def test_validation_blocks_missing_selected_numeric_and_date_columns():
    frame, _ = read_research_source(_csv("id,value\nA,3\nB,4\n"), "minimal.csv")
    report = validate_research_dataset(
        frame,
        date_columns=["event_date"],
        numeric_columns=["absent_measurement"],
    )
    statuses = {item["check"]: item["status"] for item in report["checks"]}
    assert statuses["date_validity"] == "FAILED"
    assert statuses["numeric_validity"] == "FAILED"



def test_three_file_chained_join_preserves_all_original_source_lineage():
    inventory, _ = read_research_source(
        _csv("sku,location,quantity\nA,L1,10\nB,L1,5\n"),
        "inventory.csv",
    )
    products, _ = read_research_source(
        _csv("sku,product_name\nA,Widget A\nB,Widget B\n"),
        "products.csv",
    )
    locations, _ = read_research_source(
        _csv("location,region\nL1,Central\n"),
        "locations.csv",
    )
    inventory_products, first = join_research_datasets(
        inventory, products,
        left_key="sku", right_key="sku",
        how="left", relationship="many_to_one",
    )
    final, second = join_research_datasets(
        inventory_products, locations,
        left_key="location", right_key="location",
        how="left", relationship="many_to_one",
    )
    assert len(final) == 2
    assert second["matched_rows"] == 2
    assert first["source_lineage"] == "PRESERVED_PER_OUTPUT_ROW"
    assert {item["filename"] for item in lineage_for_row(final.iloc[0])} == {
        "inventory.csv", "products.csv", "locations.csv"
    }
    assert final["__join_status"].tolist() == ["both", "both"]



def test_blank_join_keys_never_match_each_other_and_are_retained_as_unmatched():
    left, _ = read_research_source(
        _csv("record_id,value\n,Left blank\nA,Left A\n"),
        "left_blank.csv",
    )
    right, _ = read_research_source(
        _csv("record_id,flag\n,Right blank\nA,Right A\n"),
        "right_blank.csv",
    )
    joined, report = join_research_datasets(
        left, right,
        left_key="record_id", right_key="record_id",
        how="outer", relationship="one_to_one",
    )
    assert report["matched_rows"] == 1
    assert report["left_only_rows"] == 1
    assert report["right_only_rows"] == 1
    assert report["left_missing_keys"] == 1
    assert report["right_missing_keys"] == 1
    assert report["blank_key_semantics"] == "NEVER_MATCH_BLANK_KEYS"
    assert set(joined["__join_status"]) == {"both", "left_only", "right_only"}
    blank_rows = joined.loc[joined["__join_status"] != "both"]
    assert len(blank_rows) == 2
    assert all(len(lineage_for_row(row)) == 1 for _, row in blank_rows.iterrows())


def test_mixed_numeric_and_string_join_keys_do_not_match_by_implicit_coercion():
    left, _ = read_research_source(_csv("id,value\n1,Left\n"), "left_numeric.csv")
    right, _ = read_research_source(_csv("id,flag\n1,Right\n"), "right_string.csv")
    left["id"] = pd.to_numeric(left["id"], errors="raise")
    right["id"] = right["id"].astype(str)
    joined, report = join_research_datasets(
        left, right,
        left_key="id", right_key="id",
        how="outer", relationship="one_to_one",
    )
    assert report["matched_rows"] == 0
    assert report["left_only_rows"] == 1
    assert report["right_only_rows"] == 1



def test_csv_intake_preserves_leading_zero_identifiers_and_na_codes_as_text():
    frame, _ = read_research_source(
        _csv("item_code,status,quantity\n00123,NA,10\n00007,ACTIVE,5\n"),
        "codes.csv",
    )
    assert frame["item_code"].tolist() == ["00123", "00007"]
    assert frame["status"].tolist() == ["NA", "ACTIVE"]
    assert frame["quantity"].tolist() == ["10", "5"]
    roles = infer_column_roles(frame)
    assert roles["column_types"]["item_code"] == "numeric-like text (preserved as text)"
    summary = summarize_numeric_columns(frame, ["quantity"])
    assert summary.iloc[0]["n_valid"] == 2
    assert summary.iloc[0]["mean"] == pytest.approx(7.5)


def test_missing_value_validation_counts_blank_text_cells_without_mutating_source():
    frame, _ = read_research_source(
        _csv("id,quantity,note\nA,,\nB,2,NA\n"),
        "blank_cells.csv",
    )
    original = frame.copy(deep=True)
    report = validate_research_dataset(frame)
    check = next(item for item in report["checks"] if item["check"] == "missing_values")
    assert check["counts"]["quantity"] == 1
    assert check["counts"]["note"] == 1
    pd.testing.assert_frame_equal(frame, original)



def test_safe_csv_export_neutralizes_formula_after_leading_whitespace_and_control_characters():
    frame = pd.DataFrame({
        "untrusted_text": [
            " =1+1",
            "\t@SUM(A1:A2)",
            "\r\n+cmd",
            "  -HYPERLINK(\"https://invalid.example\")",
            "ordinary text",
        ]
    })
    exported = safe_csv_bytes(frame).decode("utf-8-sig")
    assert "' =1+1" in exported
    assert "'\t@SUM(A1:A2)" in exported
    assert "'\r\n+cmd" in exported
    assert "'  -HYPERLINK" in exported
    assert "ordinary text" in exported
