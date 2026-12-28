"""Safe, lazy Excel ingestion surface for Shoir-IE.

The production Excel module used to build the full XLSX + ZIP evidence package
while handling the upload event. On large workbooks that could spike memory
before Streamlit had a chance to render the page. This module separates:
1) upload/clean/inspect (fast path), from
2) workbook/evidence export (explicit user action).

It reuses the existing Excel Intelligence cleaning primitives, so domain
semantics and governance rules remain centralized.
"""
from __future__ import annotations

import hashlib
import io
import math
import re
import zipfile
from datetime import datetime, timezone
from typing import Any, Mapping

import numpy as np
import pandas as pd
import streamlit as st

from shoir_safe_archive import UnsafeArchive, UnsafeTable
from shoir_lineage import activate_dataset, release
from shoir_table_view import show_first
from shoir_series_identity import identify

MAX_UPLOAD_BYTES = 75 * 1024 * 1024


SERIES_RULES = 4  # Raise this when the rules for telling machines apart change: results made by earlier rules are checked again.

# The workbook and the evidence package that the Export tab makes on a click. They are kept here and not in the result: the
# result (the cleaned tables of the import) is saved with the workspace, and the two files add over a megabyte to it, which
# pushed a customer's own table out of the saved workspace. The workspace leaves this key out (workspace_persistence).
EXPORT_FILES_KEY = "excel_studio_safe_files"


def _load_primitives():
    from shoir_excel_studio import (
        _deduplicate_headers,
        _enhanced_clean_dataframe,
        _enhanced_detect_header_row,
        _enhanced_read_raw_workbook,
        _enhanced_profile_dataframe,
        _field_intelligence_rows,
        _quality_review_register,
        _cross_sheet_map,
        _table_block_count,
        _excel_series_panel,
        build_ultimate_workbook,
        build_ultimate_bundle,
    )
    return {
        "deduplicate_headers": _deduplicate_headers,
        "clean": _enhanced_clean_dataframe,
        "detect_header": _enhanced_detect_header_row,
        "read": _enhanced_read_raw_workbook,
        "profile": _enhanced_profile_dataframe,
        "field_intelligence": _field_intelligence_rows,
        "review": _quality_review_register,
        "cross_sheet_map": _cross_sheet_map,
        "count_blocks": _table_block_count,
        "series_panel": _excel_series_panel,
        "build_workbook": build_ultimate_workbook,
        "build_bundle": build_ultimate_bundle,
    }


def _read_raw_sheets(raw: bytes, filename: str) -> dict[str, pd.DataFrame]:
    if not raw:
        raise ValueError("The uploaded file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        size_mb = len(raw) / (1024 * 1024)
        raise ValueError(
            f"This upload is {size_mb:,.1f} MB. The interactive import path is "
            f"limited to {MAX_UPLOAD_BYTES / (1024 * 1024):,.0f} MB so the application "
            "stays responsive. Split the workbook into smaller logical workbooks "
            "or save only the required sheets and retry."
        )

    name = str(filename or "upload.xlsx")
    lower = name.lower()
    p = _load_primitives()
    if lower.endswith(".xls"):
        # The main Excel studio parser intentionally targets modern OOXML files.
        # The shared Data Hub advertises .xls, so handle legacy workbooks here
        # explicitly instead of letting an unsupported format crash the app.
        try:
            book = pd.ExcelFile(io.BytesIO(raw), engine="xlrd")
        except ImportError as exc:
            raise ValueError(
                "Legacy .xls support is not installed on this deployment. "
                "Save the workbook as .xlsx and retry."
            ) from exc
        except Exception as exc:
            raise ValueError("This .xls workbook could not be opened. It may be damaged or protected by a password. Open it in Excel, save a copy as .xlsx and import that copy.") from exc
        return {
            str(sheet): pd.read_excel(book, sheet_name=sheet, header=None, dtype=object, keep_default_na=False, na_values=[""])
            for sheet in book.sheet_names
        }

    if lower.endswith((".xlsx", ".xlsm", ".csv", ".tsv", ".txt")):
        try:
            return p["read"](raw, name)
        except pd.errors.EmptyDataError as exc:
            raise ValueError("The file holds no table.") from exc
        except (pd.errors.ParserError, UnicodeDecodeError) as exc:
            raise ValueError(
                "This text file could not be read as a table. Check that every row has the same number of columns, that every quotation mark "
                "is closed and that the file is saved as UTF-8. Or open it in Excel, save it as .xlsx and import that copy."
            ) from exc
        except (UnsafeArchive, UnsafeTable) as exc:
            raise ValueError(str(exc)) from exc
        except (zipfile.BadZipFile, KeyError) as exc:  # Not a workbook inside, whatever the file is called.
            raise ValueError(
                "This file could not be opened as an Excel workbook. It may be damaged, protected by a password, or another kind of file "
                "with a changed ending. Open it in Excel, save a copy as .xlsx and import that copy."
            ) from exc

    raise ValueError("Supported imports are .xlsx, .xlsm, .xls, .csv, .tsv and .txt.")


def _extract_tables(
    raw_sheets: Mapping[str, pd.DataFrame],
) -> tuple[dict[str, pd.DataFrame], dict[str, int], dict[str, list[dict[str, str]]]]:
    """Return the clean tables, the header rows and, for each sheet, every cleaning step that was taken."""
    p = _load_primitives()
    cleaned: dict[str, pd.DataFrame] = {}
    header_rows: dict[str, int] = {}
    steps: dict[str, list[dict[str, str]]] = {}

    for source_name, raw_df in raw_sheets.items():
        if not isinstance(raw_df, pd.DataFrame) or raw_df.empty:
            continue

        header_row = int(p["detect_header"](raw_df))
        header_row = max(0, min(header_row, len(raw_df) - 1))
        headers = p["deduplicate_headers"](raw_df.iloc[header_row].tolist())
        table = raw_df.iloc[header_row + 1:].copy()
        table.columns = headers
        table = table.dropna(axis=1, how="all").dropna(axis=0, how="all")
        cleaned_df, steps[str(source_name)] = p["clean"](table)

        header_rows[str(source_name)] = header_row
        if not cleaned_df.empty:
            cleaned[str(source_name)] = cleaned_df

    if not cleaned:
        raise ValueError("The workbook contained no usable data rows after table detection and cleaning.")

    return cleaned, header_rows, steps


def process_fast(raw: bytes, filename: str) -> dict[str, Any]:
    """Clean/profile the workbook without generating XLSX/ZIP exports."""
    signature = hashlib.sha256(raw).hexdigest()
    raw_sheets = _read_raw_sheets(raw, filename)
    cleaned, header_rows, steps = _extract_tables(raw_sheets)
    p = _load_primitives()

    profiles: dict[str, dict[str, Any]] = {}
    fields: list[dict[str, Any]] = []
    reviews: list[dict[str, Any]] = []
    audits: dict[str, list[dict[str, str]]] = {}
    splits: dict[str, dict[str, Any]] = {}

    for sheet, frame in cleaned.items():
        split = identify(frame)
        splits[sheet] = split.summary()
        raw_frame = raw_sheets[sheet]
        audit = [
            {
                "Action": "Detect table header",
                "Details": f"Detected source header row {header_rows.get(sheet, 0) + 1}.",
            },
            *steps[sheet],
        ]
        profiles[sheet] = p["profile"](frame, split)
        fields.extend(p["field_intelligence"](frame, sheet, split))
        reviews.extend(p["review"](frame, sheet, split))
        audits[sheet] = audit
        # Keep a reference to source structure without copying it into a second
        # workbook package during import.
        _ = raw_frame

    return {
        "signature": signature,
        "imported_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "release": release(),
        "filename": str(filename),
        "raw_sheets": raw_sheets,
        "cleaned_sheets": cleaned,
        "profiles": profiles,
        "field_intelligence": fields,
        "review_register": reviews,
        "series_split": splits,
        "series_rules": SERIES_RULES,
        "audits": audits,
        "header_rows": header_rows,
        "before_after": [
            {
                "Sheet": sheet,
                "Source rows": max(0, len(raw_sheets[sheet]) - header_rows.get(sheet, 0) - 1),
                "Clean rows": len(frame),
                "Rows removed": max(
                    0,
                    len(raw_sheets[sheet]) - header_rows.get(sheet, 0) - 1 - len(frame),
                ),
                "Source columns": len(raw_sheets[sheet].columns),
                "Clean columns": len(frame.columns),
                "Columns removed": max(0, len(raw_sheets[sheet].columns) - len(frame.columns)),
            }
            for sheet, frame in cleaned.items()
        ],
        "cross_sheet_map": p["cross_sheet_map"](cleaned),
        "module_readiness": [],
        "data_contract": [],
        "relationship_integrity": [],
        "duplicate_candidates": [],
        "privacy_scan": [],
        "formula_quality": [],
        # These are deliberately lazy. The legacy/default public API still
        # returns bytes; only this interactive path postpones the expensive work.
        "xlsx": None,
        "bundle": None,
    }


def set_series(result: dict[str, Any], sheet: str, columns: list[Any] | None, confirmed: bool = False) -> None:
    """Check one sheet again by the user's choice of the columns that name its series. A prepared download no longer fits and is dropped.

    ``confirmed`` says that the groups are right although another column still holds readings apart. None: no choice was made.
    """
    p = _load_primitives()
    frame = result["cleaned_sheets"][sheet]
    split = identify(frame, columns, confirmed=confirmed)
    if columns is not None:
        result.setdefault("series_choice", {})[sheet] = list(columns)
        result.setdefault("series_confirmed", {})[sheet] = bool(confirmed)
    result.setdefault("series_split", {})[sheet] = split.summary()
    result.setdefault("profiles", {})[sheet] = p["profile"](frame, split)
    for key, rows in (("field_intelligence", p["field_intelligence"](frame, sheet, split)), ("review_register", p["review"](frame, sheet, split))):
        result[key] = [row for row in result.get(key) or [] if row.get("Sheet") != sheet] + rows
    result["xlsx"] = result["bundle"] = None
    # The files that the page prepared are not in the result (see EXPORT_FILES_KEY). They name the revision they were made from.
    result["export_revision"] = int(result.get("export_revision") or 0) + 1


def check_by_current_rules(result: dict[str, Any]) -> bool:
    """Check a result again that was made, and perhaps saved, under earlier rules for telling machines apart. Says whether it was."""
    if result.get("series_rules") == SERIES_RULES:
        return False
    for sheet, frame in list((result.get("cleaned_sheets") or {}).items()):
        if not isinstance(frame, pd.DataFrame):
            continue
        set_series(result, sheet, (result.get("series_choice") or {}).get(sheet), bool((result.get("series_confirmed") or {}).get(sheet)))
    result["series_rules"] = SERIES_RULES
    return True


def _source_metadata(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    signature = str(result.get("signature") or "")
    rows = []
    headers = result.get("header_rows") or {}
    raw_sheets = result.get("raw_sheets") or {}
    count_blocks = _load_primitives()["count_blocks"]
    for sheet, frame in raw_sheets.items():
        rows.append(
            {
                "File": str(result.get("filename") or ""),
                "SHA256": signature,
                "Imported": str(result.get("imported_at") or "Not recorded"),
                "Cleaned by release": str(result.get("release") or "Not recorded"),
                "Source type": "Excel / delimited text",
                "Source sheet": str(sheet),
                "Source rows": int(len(frame)),
                "Source columns": int(len(frame.columns)),
                "Detected header row": int(headers.get(sheet, 0)) + 1,
                "Detected table blocks": count_blocks(frame, int(headers.get(sheet, 0))),
                "Merged ranges": "Not checked",
                "Source formulas": "Not checked",
            }
        )
    return rows


def _clear_previous_upload(session_state: Any) -> None:
    """Clear any previous workbook before attempting to load a different upload."""
    session_state["excel_studio_safe_result"] = None
    session_state.pop(EXPORT_FILES_KEY, None)
    session_state.pop("excel_studio_safe_signature", None)
    session_state.pop("excel_studio_safe_error_signature", None)
    session_state.pop("excel_studio_safe_error", None)


def _record_upload_failure(session_state: Any, signature: str, error: Exception) -> str:
    """Hide stale exports and cache a clear error for the currently selected file."""
    session_state["excel_studio_safe_result"] = None
    session_state.pop(EXPORT_FILES_KEY, None)
    session_state.pop("excel_studio_safe_signature", None)
    message = str(error) if isinstance(error, ValueError) else f"The file could not be processed ({type(error).__name__}). Save a copy as .xlsx or CSV and import that."
    session_state["excel_studio_safe_error_signature"] = str(signature)
    session_state["excel_studio_safe_error"] = message
    return message


def prepare_exports(result: dict[str, Any]) -> None:
    """Make the workbook and the evidence package and put them in ``result``.

    The page does not use this: its result is saved with the workspace, and the files are over a megabyte. It calls
    ``build_export_files`` and keeps them under ``EXPORT_FILES_KEY``.
    """
    result.update(build_export_files(result))


def build_export_files(result: dict[str, Any]) -> dict[str, bytes]:
    """Make the workbook and the evidence package of a result. Returns ``{"xlsx": ..., "bundle": ...}`` and changes nothing."""
    if not isinstance(result, dict) or not result.get("cleaned_sheets"):
        raise ValueError("There is no processed workbook available to export.")

    p = _load_primitives()
    cleaned = result["cleaned_sheets"]
    raw_sheets = result.get("raw_sheets") or {}
    audits = result.get("audits") or {}
    profiles = result.get("profiles") or {}
    field_intelligence = result.get("field_intelligence") or []
    review_register = result.get("review_register") or []
    before_after = result.get("before_after") or []
    cross_sheet_map = result.get("cross_sheet_map") or []
    source_metadata = _source_metadata(result)

    title = f"Shoir-IE — {result.get('filename', 'Industrial Workbook')}"
    xlsx = p["build_workbook"](
        title,
        cleaned,
        raw_sheets,
        audits,
        profiles,
        source_metadata=source_metadata,
        field_intelligence=field_intelligence,
        review_register=review_register,
        before_after=before_after,
        formula_inventory=[],
        cross_sheet_map=cross_sheet_map,
    )
    bundle = p["build_bundle"](
        title,
        xlsx,
        audits,
        profiles,
        cleaned_sheets=cleaned,
        raw_sheets=raw_sheets,
        field_intelligence=field_intelligence,
        review_register=review_register,
        source_metadata=source_metadata,
    )
    return {"xlsx": xlsx, "bundle": bundle}


def current_export_files(session_state: Any, result: Mapping[str, Any]) -> dict[str, Any] | None:
    """The files that were prepared for this result as it is now, or None. A new choice of series or another file makes them stale."""
    files = session_state.get(EXPORT_FILES_KEY)
    if not isinstance(files, dict) or not isinstance(files.get("xlsx"), (bytes, bytearray)):
        return None
    if files.get("signature") != result.get("signature") or files.get("revision") != int(result.get("export_revision") or 0):
        return None
    return files


def _activate_shared_dataset(df: pd.DataFrame, filename: str, sheet: str, signature: str) -> None:
    """Publish the selected clean table to the existing shared workspace state."""
    activate_dataset(st.session_state, df, source=filename, sheet=sheet, file_hash=signature)


def render_excel_intelligence_safe(tier: str, username: str) -> None:
    from shoir_tier_capabilities import tier_allows

    if not tier_allows(tier, "Starter"):
        st.warning("This workspace is not included in your current package.")
        return

    st.markdown("## 📊 Excel Intelligence & Data Cleaning Studio")
    st.caption(
        "Safe import mode: upload → clean → inspect → activate. "
        "Large workbook exports are generated only when you explicitly prepare a download."
    )

    upload = st.file_uploader(
        "Upload raw Excel / CSV / TSV / TXT",
        type=["xlsx", "xlsm", "xls", "csv", "tsv", "txt"],
        key="excel_studio_safe_upload",
        help=(
            "Modern .xlsx/.xlsm plus legacy .xls and common delimited text exports are supported. "
            f"Interactive imports are limited to {MAX_UPLOAD_BYTES / (1024 * 1024):.0f} MB."
        ),
    )

    if upload is not None:
        raw = upload.getvalue()
        signature = hashlib.sha256(raw).hexdigest()
        current_signature = st.session_state.get("excel_studio_safe_signature")
        cached_error_signature = st.session_state.get("excel_studio_safe_error_signature")

        if current_signature != signature and cached_error_signature != signature:
            # The newly selected file supersedes any previous workbook. Never
            # leave an old workbook/export visible if this replacement fails.
            _clear_previous_upload(st.session_state)
            try:
                with st.spinner("Inspecting and cleaning your workbook…"):
                    result = process_fast(raw, upload.name)
                st.session_state["excel_studio_safe_signature"] = signature
                st.session_state["excel_studio_safe_result"] = result
                st.session_state.pop("excel_studio_safe_error_signature", None)
                st.session_state.pop("excel_studio_safe_error", None)
                # Immediately make the first clean table available to downstream
                # engineering tools without creating an export package.
                first_sheet = next(iter(result["cleaned_sheets"]))
                _activate_shared_dataset(
                    result["cleaned_sheets"][first_sheet],
                    result["filename"],
                    first_sheet,
                    result["signature"],
                )
                st.success(
                    f"✅ Loaded {len(result['cleaned_sheets']):,} cleaned sheet(s) "
                    f"from **{result['filename']}**."
                )
            except Exception as exc:
                message = _record_upload_failure(st.session_state, signature, exc)
                st.error(f"The file was not imported. {message}")
        elif cached_error_signature == signature and current_signature != signature:
            cached_message = str(st.session_state.get("excel_studio_safe_error") or "This upload previously failed validation.")
            st.error(f"The file was not imported. {cached_message}")

    result = st.session_state.get("excel_studio_safe_result")
    if not isinstance(result, dict):
        st.info("Upload a valid workbook to activate the safe Excel Intelligence workflow.")
        return
    if upload is not None and str(result.get("signature") or "") != signature:
        # Defence in depth: never expose downloads/results from any other upload.
        st.info("The selected upload has not been processed successfully. Previous workbook results are hidden.")
        return

    cleaned = result.get("cleaned_sheets") or {}
    if result.get("xlsx") is not None or result.get("bundle") is not None:
        # An earlier version kept the prepared files in the result, so they were saved with the workspace and could push the
        # customer's table out of it. They are made again on a click.
        result["xlsx"] = result["bundle"] = None
    if check_by_current_rules(result):
        st.session_state["excel_studio_safe_result"] = result
        st.info("This workbook was checked by an earlier version. It has been checked again, so outliers may differ. Prepare the export again before you download it.")
    from shoir_excel_studio import import_notes
    for sheet, steps in (result.get("audits") or {}).items():
        for line in import_notes(steps):
            st.warning(f"{sheet}: {line}")
    profiles = result.get("profiles") or {}
    if not cleaned:
        st.warning("No usable tables are currently active.")
        return

    sheet_names = list(cleaned)
    selected = st.session_state.get("excel_studio_safe_sheet") or sheet_names[0]
    if selected not in cleaned:
        selected = sheet_names[0]
    st.session_state["excel_studio_visual_df"] = cleaned[selected].copy(deep=True)
    _activate_shared_dataset(cleaned[selected], result["filename"], selected, result["signature"])

    scores = [float(v.get("Quality score", 0.0)) for v in profiles.values()]
    high_reviews = sum(1 for x in result.get("review_register", []) if x.get("Severity") == "High")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Sheets", len(cleaned))
    m2.metric("Clean rows", f"{sum(len(v) for v in cleaned.values()):,}")
    m3.metric("Avg quality", f"{float(np.mean(scores)):.1f}%" if scores else "—")
    m4.metric("Review items", f"{len(result.get('review_register', [])):,}")
    m5.metric("High priority", high_reviews)

    def _apply_series(sheet: str, columns: list[Any], confirmed: bool) -> None:
        set_series(result, sheet, columns, confirmed)
        st.session_state["excel_studio_safe_result"] = result

    _load_primitives()["series_panel"](result, _apply_series)

    tabs = st.tabs(["Overview", "Clean Data", "Quality Center", "Field Intelligence", "Export"])

    with tabs[0]:
        st.markdown("### Workbook loaded")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Sheet": name,
                        "Rows": len(frame),
                        "Columns": len(frame.columns),
                        "Quality": f"{profiles.get(name, {}).get('Quality score', 0):.1f}%",
                        "Readiness": profiles.get(name, {}).get("Readiness", "—"),
                    }
                    for name, frame in cleaned.items()
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
        st.markdown("### Before vs after")
        st.dataframe(pd.DataFrame(result.get("before_after", [])), use_container_width=True, hide_index=True)
        st.markdown("### Source provenance")
        st.dataframe(pd.DataFrame(_source_metadata(result)), use_container_width=True, hide_index=True)
        st.info(
            "The cleaned data is ready to use. The Excel report is made only when you ask for it, in the download center."
        )

    with tabs[1]:
        selected = st.selectbox("Clean sheet", sheet_names, index=sheet_names.index(selected), key="excel_studio_safe_sheet")
        df = cleaned[selected]
        _activate_shared_dataset(df, result["filename"], selected, result["signature"])
        st.caption(
            f"{selected} · {len(df):,} rows × {len(df.columns):,} fields · "
            f"{profiles.get(selected, {}).get('Readiness', '—')}"
        )
        show_first(df, 2000, use_container_width=True, hide_index=True)

    with tabs[2]:
        review_frame = pd.DataFrame(result.get("review_register", []))
        if review_frame.empty:
            st.success("No automated review exceptions detected.")
        else:
            st.dataframe(review_frame, use_container_width=True, hide_index=True)
            counts = review_frame["Severity"].value_counts().rename_axis("Severity").reset_index(name="Count")
            st.dataframe(counts, use_container_width=True, hide_index=True)
        st.caption("Potential outliers are flags for review; they are never silently deleted by the interactive upload path.")

    with tabs[3]:
        field_frame = pd.DataFrame(result.get("field_intelligence", []))
        st.dataframe(field_frame, use_container_width=True, hide_index=True)

    with tabs[4]:
        st.markdown("### Download center")
        files = current_export_files(st.session_state, result)
        if files is None:
            st.info(
                "The Excel report has not been made yet. For a large file it can take a while."
            )
            if st.button(
                "⚙️ Prepare Industrial Excel Workbook",
                type="primary",
                use_container_width=True,
                key="excel_studio_safe_prepare_export",
            ):
                try:
                    with st.spinner("Assembling the downloadable workbook…"):
                        made = build_export_files(result)
                    # Not in the result: the result is saved with the workspace, and these files are over a megabyte.
                    st.session_state[EXPORT_FILES_KEY] = {
                        "signature": result.get("signature"),
                        "revision": int(result.get("export_revision") or 0),
                        **made,
                    }
                    files = current_export_files(st.session_state, result)
                    st.success("Download package prepared.")
                except Exception as exc:
                    st.error(
                        f"The source workbook is loaded, but the download could not be prepared: {exc}"
                    )
        if files is not None:
            safe_name = re.sub(r"[^A-Za-z0-9]+", "_", str(result["filename"])).strip("_").lower()
            st.download_button(
                "📥 Download Industrial Excel Intelligence Workbook",
                files["xlsx"],
                file_name=f"shoir_ie_industrial_{safe_name}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                use_container_width=True,
                key="excel_studio_safe_download_xlsx",
            )
            if files.get("bundle") is not None:
                st.download_button(
                    "📦 Download Complete Evidence Package",
                    files["bundle"],
                    file_name=f"shoir_ie_industrial_{safe_name}.zip",
                    mime="application/zip",
                    use_container_width=True,
                    key="excel_studio_safe_download_bundle",
                )
            st.caption(
                "Fast export preserves the governed CLEAN tables, review register, field intelligence, provenance and RAW archive. "
                "Source formulas are not rescanned during the safe export path."
            )


def process_upload_for_data_hub(raw: bytes, filename: str) -> tuple[dict[str, pd.DataFrame], str]:
    result = process_fast(raw, filename)
    return result["cleaned_sheets"], result["signature"]
