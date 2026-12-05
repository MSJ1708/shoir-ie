import io
import json
import zipfile

import pandas as pd
import pytest

from shoir_ieom_research import (
    PROVENANCE_TYPES,
    build_dataset_evidence_bundle,
    build_dataset_manifest,
    build_supply_chain_template_bundle,
    validate_supply_chain_dataset,
)


def test_template_bundle_contains_blank_templates_and_labelled_synthetic_example():
    raw = build_supply_chain_template_bundle()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = set(archive.namelist())
        assert "inventory_movements_template.csv" in names
        assert "purchase_orders_template.csv" in names
        assert "stockout_events_template.csv" in names
        assert "synthetic_example_inventory_movements.csv" in names
        readme = archive.read("README_DATA_COLLECTION.txt").decode()
        assert "SYNTHETIC" in readme
        assert "Obtain permission" in readme
        sample = archive.read("synthetic_example_inventory_movements.csv").decode()
        assert "SYN-MOV-001" in sample


def test_inventory_validator_flags_duplicate_key_bad_date_negative_qty_and_preserves_rows():
    frame = pd.DataFrame({
        "movement_id": ["M1", "M1", "M3"],
        "item_id": ["A", "A", "A"],
        "event_date": ["2026-01-01", "not-a-date", "2026-01-03"],
        "event_type": ["RECEIPT", "ISSUE", "ISSUE"],
        "quantity": [10, -2, 4],
        "unit": ["each", "each", "box"],
        "location": ["L1", "L1", "L1"],
    })
    before = frame.copy(deep=True)
    report = validate_supply_chain_dataset(frame, "inventory_movements")
    assert report["status"] == "BLOCKED"
    assert report["duplicate_key_rows"] == 1
    assert report["invalid_dates_by_column"]["event_date"] == 1
    assert report["negative_values_by_column"]["quantity"] == 1
    assert report["items_with_unit_mismatch"] == 1
    assert report["records_modified_or_removed"] == 0
    pd.testing.assert_frame_equal(frame, before)


def test_purchase_order_validator_checks_delivery_dates_and_missing_required_columns():
    frame = pd.DataFrame({
        "po_id": ["P1"], "item_id": ["A"], "supplier_id": ["S1"],
        "order_date": ["2026-02-10"], "order_quantity": [10], "unit": ["each"],
        "requested_delivery_date": ["2026-02-01"],
        "actual_delivery_date": ["2026-02-09"],
    })
    report = validate_supply_chain_dataset(frame, "purchase_orders")
    assert report["status"] == "BLOCKED"
    assert report["date_order_issues"]["requested_delivery_before_order"] == 1

    incomplete = pd.DataFrame({"po_id": ["P2"]})
    incomplete_report = validate_supply_chain_dataset(incomplete, "purchase_orders")
    assert "item_id" in incomplete_report["required_columns_missing"]


def test_stockout_validator_rejects_fulfilment_above_requested_and_bad_event_order():
    frame = pd.DataFrame({
        "event_id": ["E1"], "item_id": ["A"], "location": ["L1"],
        "event_start": ["2026-03-01T10:00:00"],
        "event_end": ["2026-03-01T09:00:00"],
        "requested_quantity": [5], "fulfilled_quantity": [6], "unit": ["each"],
    })
    report = validate_supply_chain_dataset(frame, "stockout_events")
    assert report["status"] == "BLOCKED"
    assert report["fulfillment_issues"] == 1
    assert report["date_order_issues"]["event_end_before_start"] == 1


def test_clean_import_ready_status_does_not_claim_research_or_model_validity():
    frame = pd.DataFrame({
        "movement_id": ["M1", "M2"], "item_id": ["A", "A"],
        "event_date": ["2026-01-01", "2026-01-02"],
        "event_type": ["OPENING_BALANCE", "ISSUE"],
        "quantity": [10, 1], "unit": ["each", "each"], "location": ["L1", "L1"],
    })
    report = validate_supply_chain_dataset(frame, "inventory_movements")
    assert report["status"] == "IMPORT_READY"
    assert "does not establish provenance" in report["interpretation"]


def test_manifest_requires_real_metadata_and_explicit_provenance_label():
    frame = pd.DataFrame({"x": [1, 2]})
    with pytest.raises(ValueError, match="provenance"):
        build_dataset_manifest(frame, dataset_name="D", description="desc", source="system", provenance="REALISH")
    with pytest.raises(ValueError, match="dataset_name"):
        build_dataset_manifest(frame, dataset_name="", description="desc", source="system", provenance="REAL")
    assert set(PROVENANCE_TYPES) == {"REAL", "IMPORTED", "MANUAL", "SYNTHETIC", "SIMULATED", "ESTIMATED", "STALE"}


def test_manifest_and_bundle_fingerprint_original_bytes_and_keep_uploaded_filename_safe():
    frame = pd.DataFrame({"item_id": ["A"], "qty": [2]})
    source = b"item_id,qty\nA,2\n"
    manifest = build_dataset_manifest(
        frame, dataset_name="Inventory sample", description="Synthetic fixture",
        source="Fixture generator", provenance="SYNTHETIC", source_file_name="../../evil.csv",
        source_bytes=source, created_at_utc="2026-12-04T00:00:00+00:00",
        data_dictionary={"qty": {"meaning": "Count", "unit": "each"}},
        permission_reference="UNI-OPS-APPROVAL-REF-01",
        collection_method="Approved stock transaction export",
    )
    assert manifest["permission_reference"] == "UNI-OPS-APPROVAL-REF-01"
    assert manifest["permission_reference_status"] == "USER_SUPPLIED_REFERENCE_NOT_VERIFIED"
    assert manifest["collection_method"] == "Approved stock transaction export"
    assert manifest["source_bytes_sha256"]
    assert manifest["hash_basis"] == "original uploaded bytes"
    assert manifest["data_dictionary"]["qty"]["unit"] == "each"
    assert manifest["manifest_sha256"]
    bundle = build_dataset_evidence_bundle(source_bytes=source, source_file_name="../../evil.csv", manifest=manifest, quality_report={"status": "REVIEW"})
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        names = archive.namelist()
        assert "source_original/evil.csv" in names
        assert "evidence/provenance_manifest.json" in names
        saved = json.loads(archive.read("evidence/provenance_manifest.json"))
        assert saved["provenance"] == "SYNTHETIC"
        assert archive.read("source_original/evil.csv") == source


def test_duplicate_required_headers_block_without_crashing():
    frame = pd.DataFrame(
        [["M1", "M2", "A", "2026-01-01", "ISSUE", 1, "each", "L1"]],
        columns=["movement_id", "movement_id", "item_id", "event_date", "event_type", "quantity", "unit", "location"],
    )
    before = frame.copy(deep=True)
    report = validate_supply_chain_dataset(frame, "inventory_movements")
    assert report["status"] == "BLOCKED"
    assert "movement_id" in report["duplicate_column_names"]
    assert report["records_modified_or_removed"] == 0
    pd.testing.assert_frame_equal(frame, before)


def test_raw_csv_header_check_detects_duplicates_before_pandas_renames_them():
    from shoir_ieom_research import find_duplicate_csv_headers

    raw = b"movement_id,item_id,movement_id,quantity\nM1,A,M2,10\n"
    assert find_duplicate_csv_headers(raw) == ["movement_id"]
    assert find_duplicate_csv_headers(b"\xef\xbb\xbfitem_id,quantity\nA,1\n") == []
    assert find_duplicate_csv_headers(b"\\xff\\xfe") == []



def test_purchase_order_template_includes_optional_partial_receipt_and_spend_fields():
    from shoir_ieom_research import TEMPLATE_DEFINITIONS

    spec = TEMPLATE_DEFINITIONS["purchase_orders"]
    assert "received_quantity" in spec["optional"]
    assert "received_quantity" in spec["numeric"]
    assert "unit_purchase_price" in spec["numeric"]
    assert "currency" in spec["optional"]
    assert len(spec["required"]) + len(spec["optional"]) == len(spec["sample"])
    bundle = build_supply_chain_template_bundle()
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        header = archive.read("purchase_orders_template.csv").decode().splitlines()[0]
    assert "received_quantity" in header
    assert "unit_purchase_price" in header
    assert "currency" in header
