"""Tests for safe supply-chain upload ingestion."""
from __future__ import annotations

import io
import zipfile

import pandas as pd
import pytest
from openpyxl import Workbook

from shoir_supply_chain_workbench import (
    _build_input_evidence_zip,
    build_supply_chain_analysis_export_bundle,
    build_supply_chain_evidence_bundle,
    read_supply_chain_upload,
    safe_xlsx_bytes,
)


class Upload:
    def __init__(self, name: str, raw: bytes):
        self.name = name
        self._raw = raw

    def getvalue(self) -> bytes:
        return self._raw


def test_csv_upload_preserves_identifier_leading_zeroes_and_na_codes():
    upload = Upload(
        "purchase_orders.csv",
        b"po_id,item_id,supplier_id,quantity\n0000123,0010,NA,12\n0000124,0007,S-1,5\n",
    )
    frame, raw = read_supply_chain_upload(upload)
    assert raw == upload.getvalue()
    assert frame["po_id"].tolist() == ["0000123", "0000124"]
    assert frame["item_id"].tolist() == ["0010", "0007"]
    assert frame["supplier_id"].tolist() == ["NA", "S-1"]
    assert frame["quantity"].tolist() == ["12", "5"]


def test_csv_upload_preserves_blank_rows_for_source_record_reconciliation():
    upload = Upload("inventory.csv", b"sku,quantity\nA,10\n\nB,5\n")
    frame, _ = read_supply_chain_upload(upload)
    assert len(frame) == 3
    assert frame["sku"].tolist() == ["A", "", "B"]


def test_xlsx_upload_rejects_formula_cells_instead_of_using_cached_values():
    book = Workbook()
    sheet = book.active
    sheet.append(["sku", "quantity"])
    sheet.append(["00123", 10])
    sheet["B3"] = "=SUM(B2:B2)"
    buffer = io.BytesIO()
    book.save(buffer)
    upload = Upload("inventory.xlsx", buffer.getvalue())
    with pytest.raises(ValueError, match="formula cells are not accepted"):
        read_supply_chain_upload(upload)


def test_xlsx_upload_preserves_id_text_and_literal_na_value():
    book = Workbook()
    sheet = book.active
    sheet.append(["item_id", "supplier_id", "quantity"])
    sheet.append(["00123", "NA", 10])
    buffer = io.BytesIO()
    book.save(buffer)
    frame, _ = read_supply_chain_upload(Upload("inventory.xlsx", buffer.getvalue()))
    assert frame.loc[0, "item_id"] == "00123"
    assert frame.loc[0, "supplier_id"] == "NA"
    assert frame.loc[0, "quantity"] == "10"


def test_supply_chain_upload_blocks_sensitive_headers_and_oversized_files():
    with pytest.raises(ValueError, match="Potentially sensitive headers"):
        read_supply_chain_upload(Upload("records.csv", b"item_id,patient_name\nA,Example\n"))
    with pytest.raises(ValueError, match="20 MB"):
        read_supply_chain_upload(Upload("large.csv", b"x" * (20 * 1024 * 1024 + 1)))


def test_supply_chain_evidence_bundle_sanitizes_source_filename():
    artifact = {
        "source_file_name": "../../unsafe.csv",
        "source_sha256": "abc",
        "status": "TEST",
    }
    bundle = build_supply_chain_evidence_bundle(
        artifact,
        pd.DataFrame([{"sku": "A", "quantity": 1}]),
        b"sku,quantity\nA,1\n",
    )
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        assert "source/unsafe.csv" in archive.namelist()
        assert not any("../" in name or name.startswith("/") for name in archive.namelist())
        assert "analysis/result.xlsx" in archive.namelist()


def test_supply_chain_xlsx_export_is_readable_and_does_not_execute_formula_text():
    frame = pd.DataFrame({"sku": ["=1+1", "00123"], "quantity": [2, 4]})
    payload = safe_xlsx_bytes(frame)
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(payload), data_only=False)
    sheet = workbook["Analysis"]
    assert sheet["A2"].value == "=1+1"
    assert sheet["A2"].data_type == "s"
    assert sheet["A3"].value == "00123"
    assert sheet["B3"].value == 4


def test_supply_chain_csv_export_neutralizes_formula_like_source_text():
    from shoir_research_data import safe_csv_bytes

    frame = pd.DataFrame({"sku": ["=1+1", "  @SUM(A1:A2)"], "quantity": [2, 4]})
    exported = pd.read_csv(io.BytesIO(safe_csv_bytes(frame)), dtype=str, keep_default_na=False)
    assert exported["sku"].tolist() == ["'=1+1", "'  @SUM(A1:A2)"]


def test_supply_chain_analysis_export_bundle_includes_result_formats_and_source_boundary():
    import json

    artifact = {
        "label": "Synthetic analysis",
        "source_file_name": "observations.csv",
        "source_sha256": "expected-source-hash",
        "provenance": "SYNTHETIC",
        "table_json": "excluded from manifest",
    }
    bundle = build_supply_chain_analysis_export_bundle(
        artifact,
        pd.DataFrame({"sku": ["A"], "quantity": [12]}),
    )
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        names = set(archive.namelist())
        assert names == {
            "analysis/result.csv",
            "analysis/result.xlsx",
            "manifest.json",
        }
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["source_file_included"] is False
        assert manifest["source_sha256"] == "expected-source-hash"
        assert "not the original source bytes" in manifest["integrity_note"]



def test_csv_upload_rejects_duplicate_original_headers_before_pandas_mangling():
    upload = Upload("duplicate_headers.csv", b"item_id,quantity,item_id\nA,10,B\n")
    with pytest.raises(ValueError, match="Duplicate source CSV headers"):
        read_supply_chain_upload(upload)


def test_xlsx_upload_rejects_duplicate_original_headers_before_pandas_mangling():
    book = Workbook()
    sheet = book.active
    sheet.append(["item_id", "quantity", "item_id"])
    sheet.append(["A", 10, "B"])
    buffer = io.BytesIO()
    book.save(buffer)
    with pytest.raises(ValueError, match="Duplicate source Excel headers"):
        read_supply_chain_upload(Upload("duplicate_headers.xlsx", buffer.getvalue()))


def test_upload_rejects_blank_headers_and_unsupported_excel_formats():
    with pytest.raises(ValueError, match="headers must be non-empty"):
        read_supply_chain_upload(Upload("blank_header.csv", b"item_id,,quantity\nA,x,1\n"))
    with pytest.raises(ValueError, match="UTF-8 CSV or XLSX"):
        read_supply_chain_upload(Upload("legacy.xls", b"not an Excel file"))


def test_multi_source_input_archive_sanitizes_unsafe_source_names():
    payload = _build_input_evidence_zip(
        [("ledger/../../unsafe.csv", b"synthetic"), ("counts\\..\\count.csv", b"synthetic")],
        {"source": "synthetic"},
    )
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        assert all(".." not in name and not name.startswith("/") for name in names)
