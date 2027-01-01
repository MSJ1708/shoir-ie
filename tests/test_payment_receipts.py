"""REQ-043: the receipts that this server keeps can be listed, read and deleted by the administrator, and by nobody else.

With the account service connected no copy is kept here; a stand-alone run saves one in ``payment_proofs/``. Before this there
was no list of decided receipts and no way to delete one.
"""
from __future__ import annotations

import sqlite3

import pytest

import shoir_payment_receipts as receipts
from test_sign_in_and_password import admin_reading, edge, warnings  # noqa: F401  (``edge`` is the fixture)


def make(folder, name, content=b"%PDF-1.4 receipt"):
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(content)
    return folder / name


def test_every_file_is_listed_with_the_requests_that_name_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make(tmp_path / "payment_proofs", "ada_receipt.pdf")
    make(tmp_path / "payment_proofs", "old_receipt.png", b"\x89PNG\r\n\x1a\n" + b"0" * 2040)  # 2,048 bytes, 2.0 KB
    requests = [
        {"id": 3, "username": "ada", "status": "Approved", "screenshot_path": "payment_proofs/ada_receipt.pdf"},
        {"id": 4, "username": "bo", "status": "Pending", "screenshot_path": "payment_proofs/missing.pdf"},
    ]
    rows = receipts.list_receipts(requests)
    assert [(row["name"], row["requests"], row["pending"]) for row in rows] == [
        ("ada_receipt.pdf", ["#3 ada (Approved)"], False),
        ("old_receipt.png", [], False),  # no request names it: it is kept, so it is shown
    ]
    assert rows[1]["bytes"] == 2048
    requests[0]["status"] = "Pending"
    assert receipts.list_receipts(requests)[0]["pending"] is True


def test_no_folder_means_no_receipts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert receipts.list_receipts([]) == []


def test_only_a_file_inside_the_folder_is_listed_or_deleted(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    inside = make(tmp_path / "payment_proofs", "ada_receipt.pdf")
    outside = tmp_path / "enterprise_full_workspace.db"
    outside.write_bytes(b"accounts")
    (tmp_path / "payment_proofs" / "link.pdf").symlink_to(outside)  # a link that leads outside is not a receipt
    named = [{"id": 1, "username": "x", "status": "Pending", "screenshot_path": "payment_proofs/../enterprise_full_workspace.db"}]
    assert [row["name"] for row in receipts.list_receipts(named)] == ["ada_receipt.pdf"]
    for path in (str(outside), "payment_proofs/../enterprise_full_workspace.db", "payment_proofs/link.pdf", "payment_proofs/none.pdf"):
        with pytest.raises(ValueError, match="inside the receipts folder"):
            receipts.delete_receipt(path)
    assert outside.read_bytes() == b"accounts" and inside.exists()
    receipts.delete_receipt("payment_proofs/ada_receipt.pdf")
    assert not inside.exists() and outside.exists()


def test_the_administrator_deletes_a_receipt_on_the_admin_screen_and_it_is_recorded(edge, monkeypatch, tmp_path):  # noqa: F811
    kept = make(tmp_path / "payment_proofs", "new-customer_receipt.pdf")
    at, _ = admin_reading(edge, monkeypatch, "payment_proofs/new-customer_receipt.pdf", {"ok": True})
    assert any(e.label == "🧾 Payment receipts kept on this server" for e in at.expander)
    listed = next(frame.value for frame in at.dataframe if "File" in frame.value.columns)
    assert listed["File"].tolist() == ["new-customer_receipt.pdf"]
    assert listed["Request"].tolist()[0].endswith("new-customer (Pending)")
    assert "still waits for a decision" in warnings(at)
    delete = next(b for b in at.button if b.key == "receipt_delete")
    assert delete.disabled  # nothing is deleted before the box is ticked
    at.checkbox(key="receipt_delete_confirm_new-customer_receipt.pdf").check().run()
    next(b for b in at.button if b.key == "receipt_delete").click().run()
    assert not at.exception and not kept.exists()
    with sqlite3.connect(tmp_path / "enterprise_full_workspace.db") as conn:
        actions = [row[0] for row in conn.execute("SELECT action FROM audit_trail WHERE user='sho' AND action LIKE '%receipt%'")]
    assert actions == ["Deleted payment receipt new-customer_receipt.pdf"]
