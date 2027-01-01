"""Where the active table came from, and which release of the app produced a result.

Every import goes through ``activate_dataset``, so the source shown with a table always belongs to
that table. Every run record and export takes ``data_context``, which is written once, at that moment.
"""
from __future__ import annotations

import hashlib
import io
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, MutableMapping

import pandas as pd

from shoir_upload_checks import upload_problem

SHARED_TABLE_KEYS = (
    "universal_active_dataset", "excel_studio_visual_df", "data_platform_latest_df",
    "unified_data", "industrial_workbook_current_df",
)
NOT_RECORDED = "Not recorded"


@lru_cache(maxsize=1)
def release() -> str:
    """The code release: SHOIR_RELEASE when it is set, otherwise the commit that is checked out."""
    named = os.environ.get("SHOIR_RELEASE", "").strip()
    if named:
        return named[:80]
    folder = Path(__file__).resolve().parent / ".git"
    try:
        head = (folder / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head[:12] or NOT_RECORDED
        name = head[5:]
        if (folder / name).is_file():
            return (folder / name).read_text(encoding="utf-8").strip()[:12]
        for line in (folder / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + name):
                return line[:12]
    except OSError:
        pass
    return NOT_RECORDED


def table_fingerprint(table: Any) -> str:
    """SHA-256 of the table saved as CSV (UTF-8, no index). It changes when any value changes."""
    if not isinstance(table, pd.DataFrame) or table.empty:
        return ""
    return hashlib.sha256(table.to_csv(index=False).encode("utf-8", errors="replace")).hexdigest()


def activate_dataset(
    state: MutableMapping[str, Any], table: pd.DataFrame, *, source: str, sheet: str = "",
    file_hash: str = "", status: str = "IMPORTED", source_key: str = "upload", version: str = "",
) -> None:
    """Make one table the shared dataset and replace everything recorded about the previous one."""
    if not isinstance(table, pd.DataFrame):
        raise TypeError("The active dataset must be a pandas DataFrame.")
    active = table.copy(deep=True)
    for key in SHARED_TABLE_KEYS:
        state[key] = active
    state["shoir_data_status"] = status
    state["shoir_data_source_key"] = source_key
    state["shoir_data_source"] = f"{source} · {sheet}" if sheet else str(source)
    state["shoir_data_hash"] = str(file_hash or "")
    state["shoir_data_version"] = version or str(file_hash or "")[:12] or datetime.now(timezone.utc).strftime("import %Y-%m-%d %H:%M:%S UTC")
    state["shoir_active_workbook_sheet"] = str(sheet)
    # Marks the record as written by this release: the caller gives a file of the user, or says DEMO. A record of an earlier
    # release has no mark and is checked for example rows. The mark holds the version, so it does not cover a later record.
    state["shoir_data_checked"] = state["shoir_data_version"]
    # The study workspace reads the same table, so it gets the same name and the same answer to "is this the user's data?".
    state["unified_source"] = state["shoir_data_source"]
    state["unified_is_sample"] = status in ("DEMO", "SIMULATED")


def activate_upload(
    state: MutableMapping[str, Any], table: pd.DataFrame, upload: Any, *, source_key: str, sheet: str = "",
) -> None:
    """``activate_dataset`` for a file uploader. The uploader holds its file on every run; the file is taken in once."""
    taken = f"_shoir_upload_taken_{source_key}"
    mark = getattr(upload, "file_id", "") or hashlib.sha256(upload.getvalue()).hexdigest()
    if state.get(taken) == mark and "unified_data" in state:
        return
    activate_dataset(state, table, source=str(upload.name), sheet=sheet,
                     file_hash=hashlib.sha256(upload.getvalue()).hexdigest(), source_key=source_key)
    state[taken] = mark


def take_upload(state: MutableMapping[str, Any], widget_key: str, source_key: str) -> None:
    """``on_change`` of a data uploader: record the file before the page is drawn, so that the header above the tool names it.

    Only the first sheet that holds data is taken. A file that fails the upload check, cannot be read or holds no data is
    left for the screen to report, and the shared dataset stays as it was.
    """
    upload = state.get(widget_key)
    if upload is None or upload_problem(upload.name, upload.getbuffer()):
        return
    try:
        raw = io.BytesIO(upload.getvalue())
        sheets = {"": pd.read_csv(raw)} if upload.name.lower().endswith("csv") else pd.read_excel(raw, sheet_name=None)
    except Exception:
        return
    sheet, table = next(((name, frame) for name, frame in sheets.items() if not frame.empty), ("", None))
    if table is None:
        return
    activate_upload(state, table, upload, source_key=source_key, sheet=str(sheet))


def data_context(state: MutableMapping[str, Any]) -> dict[str, Any]:
    """Describe the shared dataset as it is now, together with the release and the time."""
    table = state.get(SHARED_TABLE_KEYS[0])
    has_table = isinstance(table, pd.DataFrame) and not table.empty
    return {
        "data_state": str(state.get("shoir_data_status") or NOT_RECORDED) if has_table else "No shared dataset",
        "data_source": str(state.get("shoir_data_source") or NOT_RECORDED) if has_table else NOT_RECORDED,
        "data_version": str(state.get("shoir_data_version") or NOT_RECORDED) if has_table else NOT_RECORDED,
        "source_file_sha256": str(state.get("shoir_data_hash") or NOT_RECORDED) if has_table else NOT_RECORDED,
        "table_sha256": table_fingerprint(table) if has_table else NOT_RECORDED,
        "table_rows": len(table) if has_table else 0,
        "table_columns": len(table.columns) if has_table else 0,
        "release": release(),
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
