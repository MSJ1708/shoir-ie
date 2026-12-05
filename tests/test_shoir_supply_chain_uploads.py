"""Tests for safe supply-chain upload ingestion."""
from __future__ import annotations

import io

import pandas as pd
import pytest
from openpyxl import Workbook

from shoir_supply_chain_workbench import (
    build_supply_chain_evidence_bundle,
    read_supply_chain_upload,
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
    import zipfile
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
