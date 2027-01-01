"""Payment receipts kept on this server: list them, read them and delete them (REQ-043).

With the account service connected, a receipt goes to the service's private storage and no copy is kept here. Without it
(a stand-alone or development run) the app saves the receipt in ``payment_proofs/``. This module is used by the
administrator's panel only. It deletes files on this server; it does not reach the private storage of the account service.
"""
from __future__ import annotations

import datetime as dt
import os
from typing import Any, Callable, Iterable, Mapping

import pandas as pd
import streamlit as st

import shoir_notices

FOLDER = "payment_proofs"


def is_receipt_file(path: str, folder: str = FOLDER) -> bool:
    """Whether ``path`` is a file inside the receipts folder. A link that leads outside the folder is not one.

    Paths can come from a stored request, so nothing may open or delete another file with one.
    """
    root, target = os.path.realpath(folder), os.path.realpath(path)
    return os.path.isfile(target) and os.path.commonpath([root, target]) == root


def list_receipts(requests: Iterable[Mapping[str, Any]], folder: str = FOLDER) -> list[dict[str, Any]]:
    """Every receipt file in the folder, by name, with the payment requests that name it.

    A file that no request names is listed too: it is still kept, so the administrator has to be able to see and delete it.
    """
    if not os.path.isdir(folder):
        return []
    named: dict[str, list[Mapping[str, Any]]] = {}
    for request in requests:
        path = str(request.get("screenshot_path") or "").strip()
        if path and is_receipt_file(path, folder):
            named.setdefault(os.path.realpath(path), []).append(request)
    rows = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not is_receipt_file(path, folder):
            continue
        matches = named.get(os.path.realpath(path), [])
        saved = dt.datetime.fromtimestamp(os.path.getmtime(path), dt.timezone.utc)
        rows.append({
            "name": name,
            "path": path,
            "bytes": os.path.getsize(path),
            "saved": saved.strftime("%Y-%m-%d %H:%M UTC"),
            "requests": [f"#{r.get('id')} {r.get('username')} ({r.get('status')})" for r in matches],
            "pending": any(str(r.get("status")) == "Pending" for r in matches),
        })
    return rows


def delete_receipt(path: str, folder: str = FOLDER) -> None:
    """Delete one receipt file. A path that is not a file inside the receipts folder is refused."""
    if not is_receipt_file(path, folder):
        raise ValueError("Only a file inside the receipts folder can be deleted.")
    os.remove(path)


def render_receipts_panel(requests: Iterable[Mapping[str, Any]], record: Callable[[str], None]) -> None:
    """The administrator's list of receipts on this server. ``record`` writes one line to the audit trail."""
    with st.expander("🧾 Payment receipts kept on this server"):
        st.caption(
            "These are receipt files on this server only. With the account service connected, new receipts go to its private "
            "storage; a receipt there is deleted in the storage console, not here."
        )
        rows = list_receipts(requests)
        if not rows:
            st.info("No receipt file is kept on this server.")
            return
        st.dataframe(pd.DataFrame([{
            "File": row["name"], "Saved": row["saved"], "Size (KB)": round(row["bytes"] / 1024, 1),
            "Request": ", ".join(row["requests"]) or "No request names it",
        } for row in rows]), width="stretch", hide_index=True)
        by_name = {row["name"]: row for row in rows}
        name = st.selectbox("Receipt file", list(by_name), key="receipt_file_choice")
        row = by_name[name]
        try:
            with open(row["path"], "rb") as handle:
                st.download_button("Download this receipt", handle.read(), file_name=name, key="receipt_file_download")
        except OSError:
            st.warning("This receipt file could not be read.")
        if row["pending"]:
            st.warning("A request that still waits for a decision names this receipt.")
        confirmed = st.checkbox(f"Delete {name} for good", key=f"receipt_delete_confirm_{name}")
        if st.button("🗑️ Delete receipt", key="receipt_delete", disabled=not confirmed):
            try:
                delete_receipt(row["path"])
            except (OSError, ValueError) as exc:
                st.error(f"The receipt was not deleted ({type(exc).__name__}).")
                return
            record(f"Deleted payment receipt {name}")
            shoir_notices.success(f"Receipt {name} was deleted from this server.")
            st.rerun()
