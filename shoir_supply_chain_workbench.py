"""Reusable customer-facing supply-chain and logistics analysis workbench."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import streamlit as st

from shoir_ieom_competition import (
    analyze_inventory_movements, analyze_purchase_orders, analyze_stockout_events,
    calculate_reorder_policy, optimize_multi_period_inventory,
)
from shoir_tool_registry import require_tool_access, tier_allows_tool
from shoir_research_data import safe_csv_bytes
from shoir_supply_chain_advanced import (
    analyze_abc_xyz,
    analyze_inventory_ageing,
    analyze_supplier_price_variance,
    calculate_inventory_turnover,
    calculate_economic_order_quantity,
    identify_slow_moving_inventory,
    match_inventory_transfers,
    optimize_multi_sku_multi_location,
    optimize_multi_period_network,
    reconcile_physical_counts,
)
from shoir_validation_center import validate_time_phased_network_solution

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
SENSITIVE_HEADER_TOKENS = (
    "patient", "mrn", "national_id", "national id", "passport", "iqama",
    "email", "phone", "mobile", "date_of_birth", "birth_date", "employee_name",
)


def read_supply_chain_upload(uploaded: Any) -> tuple[pd.DataFrame, bytes]:
    raw = uploaded.getvalue()
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Upload must be non-empty and no larger than 20 MB.")
    name = str(uploaded.name or "").lower()
    if name.endswith(".csv"):
        try:
            source_headers = next(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
        except (UnicodeDecodeError, csv.Error, StopIteration) as exc:
            raise ValueError("CSV must contain a readable UTF-8 header row.") from exc
        normalized_headers = [str(value).strip().casefold() for value in source_headers]
        duplicate_headers = sorted({
            value for value in normalized_headers
            if value and normalized_headers.count(value) > 1
        })
        if duplicate_headers:
            raise ValueError("Duplicate source CSV headers are not allowed: " + ", ".join(duplicate_headers))
        if not source_headers or any(not str(value).strip() for value in source_headers):
            raise ValueError("CSV source headers must be non-empty.")
        # Preserve SKU/PO/supplier IDs and literal codes (including leading
        # zeroes and "NA") exactly. Numeric coercion belongs to the selected
        # calculation, not to file ingestion.
        frame = pd.read_csv(
            io.BytesIO(raw),
            encoding="utf-8-sig",
            dtype=str,
            keep_default_na=False,
            na_filter=False,
            low_memory=False,
            skip_blank_lines=False,
        )
    elif name.endswith(".xlsx"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                members = archive.infolist()
                expanded_bytes = sum(item.file_size for item in members)
                if (
                    len(members) > 2_000
                    or expanded_bytes > 150 * 1024 * 1024
                    or any(
                        item.file_size > 80 * 1024 * 1024
                        or (
                            item.compress_size > 0
                            and item.file_size / item.compress_size > 200
                        )
                        for item in members
                    )
                ):
                    raise ValueError("Excel workbook exceeds safe archive expansion limits.")
                if archive.testzip() is not None:
                    raise ValueError("Excel workbook contains a corrupt archive member.")
                if "[Content_Types].xml" not in archive.namelist() or "xl/workbook.xml" not in archive.namelist():
                    raise ValueError("Uploaded XLSX file is not a valid Excel workbook.")
            from openpyxl import load_workbook
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
            try:
                first_sheet = book.worksheets[0]
                raw_headers = list(next(first_sheet.iter_rows(min_row=1, max_row=1, values_only=True), ()))
                while raw_headers and (raw_headers[-1] is None or str(raw_headers[-1]).strip() == ""):
                    raw_headers.pop()
                normalized_headers = [str(value).strip().casefold() if value is not None else "" for value in raw_headers]
                if not normalized_headers or any(not value for value in normalized_headers):
                    raise ValueError("Excel source headers must be non-empty.")
                duplicate_headers = sorted({
                    value for value in normalized_headers
                    if normalized_headers.count(value) > 1
                })
                if duplicate_headers:
                    raise ValueError("Duplicate source Excel headers are not allowed: " + ", ".join(duplicate_headers))
                formula_cells = []
                for sheet in book.worksheets:
                    if (sheet.max_row or 0) > 500_001 or (sheet.max_column or 0) > 250:
                        raise ValueError("Excel workbook exceeds the 500,000-row or 250-column limit.")
                    for row_index, row in enumerate(sheet.iter_rows(values_only=False), start=1):
                        for cell in row:
                            if isinstance(cell.value, str) and cell.value.startswith("="):
                                formula_cells.append(f"{sheet.title}!{cell.coordinate}")
                                if len(formula_cells) >= 10:
                                    break
                        if len(formula_cells) >= 10:
                            break
                    if len(formula_cells) >= 10:
                        break
            finally:
                book.close()
            if formula_cells:
                raise ValueError(
                    "Excel formula cells are not accepted for supply-chain calculations. "
                    "Replace them with reviewed static values first. Examples: "
                    + ", ".join(formula_cells)
                )
            frame = pd.read_excel(
                io.BytesIO(raw),
                sheet_name=0,
                dtype=str,
                keep_default_na=False,
                engine="openpyxl",
            )
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Excel upload failed safe validation: {type(exc).__name__}.") from exc
    else:
        raise ValueError("Upload a UTF-8 CSV or XLSX workbook. Legacy XLS and macro-enabled formats are not accepted.")
    if frame.empty:
        raise ValueError("The first worksheet/table contains no data rows.")
    if frame.columns.duplicated().any():
        raise ValueError("Duplicate column names are not allowed.")
    sensitive = [
        str(column) for column in frame.columns
        if any(token in str(column).casefold().replace("-", "_") for token in SENSITIVE_HEADER_TOKENS)
    ]
    if sensitive:
        raise ValueError("Potentially sensitive headers detected; remove or anonymise these columns first: " + ", ".join(sensitive))
    return frame, raw


def save_supply_chain_result(
    key: str, label: str, table: pd.DataFrame, summary: dict[str, Any],
    uploaded: Any, raw: bytes, provenance: str, source_reference: str,
    period: str, unit: str,
) -> dict[str, Any]:
    artifact = {
        "label": label,
        "table_json": table.to_json(orient="split", date_format="iso"),
        "table_dtypes": [str(dtype) for dtype in table.dtypes],
        "summary": summary,
        "source_file_name": str(uploaded.name),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "provenance": provenance,
        "source_reference": source_reference,
        "observation_period": period,
        "unit": unit,
        "calculated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "COMPUTED_FROM_UPLOADED_DATA",
    }
    all_artifacts = dict(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {})
    all_artifacts[key] = artifact
    st.session_state["shoir_supply_chain_analysis_artifacts"] = all_artifacts
    return artifact


def build_supply_chain_evidence_bundle(artifact: dict[str, Any], table: pd.DataFrame, raw: bytes) -> bytes:
    manifest = {
        key: value for key, value in artifact.items() if key != "table_json"
    }
    manifest["integrity_note"] = (
        "SHA-256 fingerprints the provided bytes. It does not authenticate the source, owner, "
        "permission, authorship or correctness of the supplied records."
    )
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as archive:
        source_name = str(artifact.get("source_file_name") or "source.csv").replace("\\", "/").split("/")[-1]
        source_name = re.sub(r"[^A-Za-z0-9._ -]+", "_", source_name).strip(" .")
        if not source_name or source_name in {".", ".."}:
            source_name = "source.csv"
        archive.writestr("source/" + source_name[:180], raw)
        archive.writestr("analysis/result.csv", safe_csv_bytes(table))
        archive.writestr("analysis/result.xlsx", safe_xlsx_bytes(table))
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False, default=str))
    return result.getvalue()


def build_supply_chain_analysis_export_bundle(
    artifact: dict[str, Any],
    table: pd.DataFrame,
) -> bytes:
    manifest = {key: value for key, value in artifact.items() if key != "table_json"}
    manifest["source_file_included"] = False
    manifest["integrity_note"] = (
        "The source SHA-256 is a reference only; this bundle contains derived results and metadata, "
        "not the original source bytes. Retain the original source separately."
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("analysis/result.csv", safe_csv_bytes(table))
        archive.writestr("analysis/result.xlsx", safe_xlsx_bytes(table))
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, indent=2, ensure_ascii=False, default=str),
        )
    return output.getvalue()


def _load_table(record: dict[str, Any]) -> pd.DataFrame:
    table = pd.read_json(
        io.StringIO(str(record["table_json"])),
        orient="split",
        dtype=False,
    )
    saved_dtypes = record.get("table_dtypes")
    if isinstance(saved_dtypes, list) and len(saved_dtypes) == len(table.columns):
        for column, dtype in zip(table.columns, saved_dtypes):
            try:
                table[column] = table[column].astype(dtype)
            except (TypeError, ValueError, OverflowError) as exc:
                import warnings
                warnings.warn(
                    f"Could not restore saved dtype {dtype!r} for supply-chain column {column!r}: {exc}",
                    RuntimeWarning,
                    stacklevel=2,
                )
    return table


def safe_xlsx_bytes(frame: pd.DataFrame, sheet_name: str = "Analysis") -> bytes:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("An analysis table is required for Excel export.")
    output = io.BytesIO()
    with pd.ExcelWriter(
        output,
        engine="xlsxwriter",
        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}},
    ) as writer:
        frame.to_excel(writer, sheet_name=sheet_name[:31] or "Analysis", index=False)
    return output.getvalue()


def _combine_procurement_outputs(result: dict[str, Any]) -> pd.DataFrame:
    """Keep delivery, receipt-fill and spend outputs together as typed evidence rows."""
    frames: list[pd.DataFrame] = []
    for label, key in (
        ("SUPPLIER_DELIVERY", "supplier_summary"),
        ("SUPPLIER_ITEM_FILL", "supplier_item_fill_summary"),
        ("SUPPLIER_ITEM_SPEND", "supplier_item_spend_summary"),
    ):
        frame = result.get(key)
        if isinstance(frame, pd.DataFrame) and not frame.empty:
            part = frame.copy()
            part.insert(0, "metric_type", label)
            frames.append(part)
    if not frames:
        raise ValueError("Procurement analysis did not produce a non-empty evidence table.")
    return pd.concat(frames, ignore_index=True, sort=False)


def build_network_scenario_comparison(
    results: dict[str, dict[str, Any]],
) -> pd.DataFrame:
    rows = []
    for scenario_id, result in sorted(results.items()):
        optimized = result.get("optimized") or {}
        costs = result.get("cost_components") or {}
        orders = result.get("orders")
        rows.append({
            "scenario_id": scenario_id,
            "status": result.get("status"),
            "recommended_decisions": bool(result.get("recommended_decisions")),
            "cost_currency": result.get("cost_currency"),
            "quantity_unit": result.get("quantity_unit"),
            "objective_value": result.get("objective_value"),
            "purchase_cost": costs.get("purchase_cost"),
            "holding_cost": costs.get("holding_cost"),
            "shortage_penalty": costs.get("shortage_penalty"),
            "total_cost": optimized.get("total_cost"),
            "service_level": optimized.get("service_level"),
            "order_line_count": len(orders) if isinstance(orders, pd.DataFrame) else None,
        })
    return pd.DataFrame(rows, dtype=object)


def _build_input_evidence_zip(files: list[tuple[str, bytes]], manifest: dict[str, Any]) -> bytes:
    """Build a deterministic ZIP so an identical source pair has an identical hash."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for filename, raw in files:
            parts = [
                re.sub(r"[^A-Za-z0-9._ -]+", "_", part).strip(" .")
                for part in str(filename).replace("\\", "/").split("/")
                if part not in {"", ".", ".."}
            ]
            if not parts or any(not part for part in parts):
                raise ValueError("Evidence archive contains an unsafe filename.")
            safe_path = "/".join(parts)
            info = zipfile.ZipInfo(safe_path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, raw)
        info = zipfile.ZipInfo("manifest.json", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o600 << 16
        archive.writestr(info, json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8"))
    return output.getvalue()


def _render_project_attachment(
    artifact_key: str,
    record: dict[str, Any],
    table: pd.DataFrame,
    source_bytes: bytes,
) -> None:
    user = str(st.session_state.get("current_user") or "").strip()
    if not user or not bool(st.session_state.get("authenticated")):
        return
    if hashlib.sha256(source_bytes).hexdigest() != str(record.get("source_sha256") or ""):
        st.warning("Project attachment is unavailable because the selected upload no longer matches the source used for this result.")
        return
    from shoir_research_workspace_ui import _ensure_loaded
    try:
        _ensure_loaded(user)
    except PermissionError:
        st.info("Attaching project evidence requires the Research Pack (T090) entitlement in addition to Supply Chain access.")
        return
    projects = st.session_state.get("shoir_research_workspace_projects")
    from shoir_ieom_project_store import list_projects
    project_ids = list_projects(projects or {}, user, include_archived=False)
    with st.expander("Attach this result to a research project", expanded=False):
        if not project_ids:
            st.info("Create a project first in Research Quality Center → Projects & Linked Data.")
            return
        labels = {
            project_id: str((projects or {}).get(project_id, {}).get("title") or project_id)
            for project_id in project_ids
        }
        selected = st.selectbox(
            "Research project",
            project_ids,
            format_func=lambda project_id: labels.get(project_id, project_id),
            key=f"sc_attach_project_{artifact_key}",
        )
        if st.button("Attach original source and derived result", key=f"sc_attach_run_{artifact_key}"):
            try:
                from shoir_research_workspace_ui import attach_supply_chain_analysis_to_project
                result = attach_supply_chain_analysis_to_project(
                    user,
                    selected,
                    artifact_key=artifact_key,
                    artifact=record,
                    table=table,
                    original_source_bytes=source_bytes,
                )
                if result.get("status") == "SAVED":
                    st.success("Original source and derived table attached to the selected project.")
                elif result.get("status") == "ALREADY_ATTACHED":
                    st.info("This exact source/result pair is already attached to the selected project.")
                else:
                    st.warning("Project state changed in this session, but durable save was not confirmed. Export the project archive before leaving.")
                st.json(result)
            except Exception as exc:
                st.error(f"Project evidence attachment failed safely: {type(exc).__name__}: {exc}")


def _render_source_evidence_download(
    artifact_key: str,
    record: dict[str, Any],
    table: pd.DataFrame,
    uploaded: Any,
) -> None:
    raw = uploaded.getvalue()
    if hashlib.sha256(raw).hexdigest() != str(record.get("source_sha256") or ""):
        st.warning("The current upload differs from the source used for this result; source-backed evidence is unavailable.")
        return
    st.download_button(
        "Download original source + results + manifest",
        build_supply_chain_evidence_bundle(record, table, raw),
        f"{artifact_key}_evidence.zip",
        "application/zip",
        key=f"sc_source_evidence_{artifact_key}",
    )


def render_supply_chain_workbench() -> None:
    user = str(st.session_state.get("current_user") or "")
    tier = str(st.session_state.get("user_tier") or "Starter")
    if not st.session_state.get("authenticated") or not user or user.casefold() in {"guest", "guest visitor"}:
        st.error("Sign in to use the Supply Chain & Logistics Workbench.")
        st.stop()
    try:
        require_tool_access(tier, "T055")
    except PermissionError as exc:
        st.error("This workbench requires the existing Mid-Tier Pro inventory entitlement.")
        st.caption(str(exc))
        st.stop()

    st.title("Supply Chain & Logistics Workbench")
    st.caption("General-purpose inventory, procurement, supplier delivery, fulfilment and replenishment analysis.")
    st.warning(
        "Uploads are analysed in the current session. Remove personal identifiers before upload. "
        "Header checks flag common sensitive fields but do not prove that a file contains no personal data."
    )
    existing = st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}
    if existing:
        st.caption(f"{len(existing)} saved analysis result(s) in this session can be reused in Research Poster Studio.")

    tabs = st.tabs([
        "Inventory movements", "Procurement & suppliers", "Stockouts & fulfilment",
        "Reorder policy", "Advanced replenishment", "Network analytics & validation",
        "Saved analyses & exports",
    ])

    with tabs[0]:
        st.subheader("Inventory movement reconstruction")
        st.caption("Required: movement_id, item_id, event_date, event_type, quantity, unit, location. Quantity is a positive magnitude; use RETURN for customer returns. Transfer movements also require a shared transfer_id for the outbound and inbound rows.")
        st.download_button(
            "Download CSV template",
            safe_csv_bytes(pd.DataFrame(columns=["movement_id","transfer_id","item_id","event_date","event_type","quantity","unit","location"])),
            "inventory_movements_template.csv", "text/csv", key="sc_inventory_template",
        )
        upload = st.file_uploader("Upload movements (CSV / Excel)", type=["csv","xlsx"], key="sc_inventory_upload")
        if upload:
            provenance = st.selectbox("Provenance", ["IMPORTED","REAL","SYNTHETIC","SIMULATED","ESTIMATED"], key="sc_inventory_prov")
            source = st.text_input("Source / permission reference", key="sc_inventory_source")
            period = st.text_input("Observation period", key="sc_inventory_period")
            unit = st.text_input("Quantity unit", "units", key="sc_inventory_unit")
            frame, raw = read_supply_chain_upload(upload)
            st.caption(f"{len(frame):,} rows · SHA-256 {hashlib.sha256(raw).hexdigest()}")
            if st.button("Reconstruct balances", type="primary", key="sc_inventory_run", disabled=(provenance=="REAL" and not source.strip())):
                result = analyze_inventory_movements(frame)
                transfer_validation = result["transfer_validation"]
                summary = {
                    "status": result["status"], "warnings": result["warning"],
                    "method": result["method"],
                    "item_location_groups": int(len(result["item_location_summary"])),
                    "negative_balance_events": int(result["item_location_summary"]["negative_balance_events"].sum()),
                    "transfer_validation_status": transfer_validation["status"],
                    "matched_transfer_count": transfer_validation["matched_count"],
                    "unmatched_transfer_count": transfer_validation["unmatched_count"],
                    "transfer_validation_records": transfer_validation["records"].to_dict(orient="records"),
                }
                save_supply_chain_result("inventory_movements","Inventory movement reconstruction",result["item_location_summary"],summary,upload,raw,provenance,source,period,unit)
            record=(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("inventory_movements")
            if record:
                table=_load_table(record)
                summary = record["summary"]
                st.json({
                    key: value for key, value in summary.items()
                    if key != "transfer_validation_records"
                })
                transfer_records = summary.get("transfer_validation_records") or []
                if transfer_records:
                    st.markdown("**Transfer matching validation**")
                    st.dataframe(pd.DataFrame(transfer_records),use_container_width=True,hide_index=True)
                st.dataframe(table,use_container_width=True,hide_index=True)
                _render_project_attachment("inventory_movements", record, table, raw)
                if hashlib.sha256(raw).hexdigest()==record["source_sha256"]:
                    st.download_button("Download original source + results + manifest",build_supply_chain_evidence_bundle(record,table,raw),"inventory_reconstruction_evidence.zip","application/zip",key="sc_inventory_evidence")
                else:
                    st.warning("The current upload differs from the source used for the saved result.")

    with tabs[1]:
        st.subheader("Procurement and supplier delivery performance")
        st.caption("Required: po_id, item_id, supplier_id, order_date, order_quantity, unit, requested_delivery_date. Optional: actual_delivery_date and aggregate received_quantity per PO for partial-delivery/fill-rate analysis; unit_purchase_price (or legacy unit_price) and currency together for procurement-spend analysis. Blank receipt quantities remain unknown, not zero.")
        st.download_button(
            "Download CSV template",
            safe_csv_bytes(pd.DataFrame(columns=["po_id","item_id","supplier_id","order_date","order_quantity","unit","requested_delivery_date","actual_delivery_date","received_quantity","unit_purchase_price","currency"])),
            "purchase_orders_template.csv", "text/csv", key="sc_po_template",
        )
        upload=st.file_uploader("Upload purchase orders (CSV / Excel)",type=["csv","xlsx"],key="sc_po_upload")
        if upload:
            provenance=st.selectbox("Provenance",["IMPORTED","REAL","SYNTHETIC","SIMULATED","ESTIMATED"],key="sc_po_prov")
            source=st.text_input("Source / permission reference",key="sc_po_source")
            period=st.text_input("Observation period",key="sc_po_period")
            unit=st.text_input("Quantity unit","units",key="sc_po_unit")
            frame,raw=read_supply_chain_upload(upload)
            st.caption(f"{len(frame):,} rows · SHA-256 {hashlib.sha256(raw).hexdigest()}")
            if st.button("Calculate supplier metrics",type="primary",key="sc_po_run",disabled=(provenance=="REAL" and not source.strip())):
                try:
                    result=analyze_purchase_orders(frame)
                    summary=dict(result["summary"]); summary["status"]=result["status"]
                    evidence_table=_combine_procurement_outputs(result)
                    save_supply_chain_result("purchase_orders","Procurement / delivery, receipts, fill and spend analysis",evidence_table,summary,upload,raw,provenance,source,period,unit)
                except Exception as exc:
                    st.error(f"Procurement analysis refused or failed safely: {type(exc).__name__}: {exc}")
            record=(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("purchase_orders")
            if record:
                table=_load_table(record)
                st.json(record["summary"])
                st.markdown("**Supplier delivery performance**")
                delivery_table=table.loc[table["metric_type"].eq("SUPPLIER_DELIVERY")] if "metric_type" in table.columns else table
                if not delivery_table.empty:
                    st.dataframe(delivery_table.drop(columns=["metric_type"],errors="ignore"),use_container_width=True,hide_index=True)
                st.markdown("**Supplier / item receipt and fill-rate performance**")
                fill_table=table.loc[table["metric_type"].eq("SUPPLIER_ITEM_FILL")] if "metric_type" in table.columns else pd.DataFrame()
                if not fill_table.empty:
                    st.dataframe(fill_table.drop(columns=["metric_type"],errors="ignore"),use_container_width=True,hide_index=True)
                elif "received_quantity" not in frame.columns:
                    st.info("Receipt fill metrics are unavailable because received_quantity was not supplied.")
                else:
                    st.info("Receipt fill metrics are unavailable because no valid received quantities were recorded.")
                st.markdown("**Supplier / item procurement spend (separated by currency)**")
                spend_table=table.loc[table["metric_type"].eq("SUPPLIER_ITEM_SPEND")] if "metric_type" in table.columns else pd.DataFrame()
                if not spend_table.empty:
                    st.dataframe(spend_table.drop(columns=["metric_type"],errors="ignore"),use_container_width=True,hide_index=True)
                else:
                    st.info("Spend metrics are unavailable until both unit_price and currency are supplied.")
                _render_project_attachment("purchase_orders", record, table, raw)
                if hashlib.sha256(raw).hexdigest()==record["source_sha256"]:
                    st.download_button("Download original source + all procurement results + manifest",build_supply_chain_evidence_bundle(record,table,raw),"procurement_evidence.zip","application/zip",key="sc_po_evidence")
                else:
                    st.warning("The current upload differs from the source used for the saved result.")

    with tabs[2]:
        st.subheader("Stockout, unfulfilled demand and fill-rate analysis")
        st.caption("Required: event_id, item_id, location, event_start, requested_quantity, fulfilled_quantity, unit. Optional: event_end, backorder_quantity, lost_demand_quantity.")
        template=pd.DataFrame(columns=["event_id","item_id","location","event_start","event_end","requested_quantity","fulfilled_quantity","backorder_quantity","lost_demand_quantity","unit"])
        st.download_button("Download CSV template",safe_csv_bytes(template),"stockout_events_template.csv","text/csv",key="sc_stockout_template")
        upload=st.file_uploader("Upload stockout / fulfilment records (CSV / Excel)",type=["csv","xlsx"],key="sc_stockout_upload")
        if upload:
            provenance=st.selectbox("Provenance",["IMPORTED","REAL","SYNTHETIC","SIMULATED","ESTIMATED"],key="sc_stockout_prov")
            source=st.text_input("Source / permission reference",key="sc_stockout_source")
            period=st.text_input("Observation period",key="sc_stockout_period")
            unit=st.text_input("Quantity unit","units",key="sc_stockout_unit")
            frame,raw=read_supply_chain_upload(upload)
            st.caption(f"{len(frame):,} rows · SHA-256 {hashlib.sha256(raw).hexdigest()}")
            if st.button("Calculate stockout and fill metrics",type="primary",key="sc_stockout_run",disabled=(provenance=="REAL" and not source.strip())):
                result=analyze_stockout_events(frame)
                summary=dict(result["summary"]); summary["status"]=result["status"]
                columns=[c for c in ["event_id","item_id","location","requested_quantity","fulfilled_quantity","unfulfilled_quantity","duration_hours"] if c in result["events"].columns]
                save_supply_chain_result("stockout_events","Stockout and fulfilment analysis",result["events"][columns],summary,upload,raw,provenance,source,period,unit)
            record=(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("stockout_events")
            if record:
                table=_load_table(record); st.json(record["summary"]); st.dataframe(table,use_container_width=True,hide_index=True)
                _render_project_attachment("stockout_events", record, table, raw)
                if hashlib.sha256(raw).hexdigest()==record["source_sha256"]:
                    st.download_button("Download original source + results + manifest",build_supply_chain_evidence_bundle(record,table,raw),"stockout_evidence.zip","application/zip",key="sc_stockout_evidence")
                else:
                    st.warning("The current upload differs from the source used for the saved result.")

    with tabs[3]:
        st.subheader("Reorder point and safety-stock policy")
        st.caption("Normal approximation. Daily demand and lead-time variation are assumed independent; this is an estimate, not a validated policy.")
        a,b,c=st.columns(3)
        mu=a.number_input("Mean daily demand",min_value=0.0,value=20.0,key="sc_rop_mu")
        sd=b.number_input("Daily demand standard deviation",min_value=0.0,value=4.0,key="sc_rop_sd")
        lead=c.number_input("Mean lead time (days)",min_value=0.01,value=7.0,key="sc_rop_lead")
        d,e,f=st.columns(3)
        sdlead=d.number_input("Lead-time standard deviation",min_value=0.0,value=1.0,key="sc_rop_sdlead")
        review=e.number_input("Review period (days)",min_value=0.0,value=0.0,key="sc_rop_review")
        service=f.selectbox("Cycle service level",[0.90,0.95,0.975,0.99],index=1,key="sc_rop_service")
        quantity_unit=st.text_input("Demand and stock unit","units",key="sc_rop_unit")
        if st.button("Calculate reorder policy",type="primary",key="sc_rop_run"):
            try:
                result=calculate_reorder_policy(mean_daily_demand=mu,std_daily_demand=sd,mean_lead_time_days=lead,quantity_unit=quantity_unit,std_lead_time_days=sdlead,review_period_days=review,service_level=service)
                table=pd.DataFrame([{"Measure":"Expected demand in protection period","Value":result["expected_protection_period_demand"],"Unit":quantity_unit},{"Measure":"Safety stock","Value":result["safety_stock_units"],"Unit":quantity_unit},{"Measure":"Reorder point","Value":result["reorder_point_units"],"Unit":quantity_unit}])
                record={"label":"Reorder policy estimate","table_json":table.to_json(orient="split"),"summary":result,"source_file_name":"User-entered parameters","source_sha256":hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest(),"provenance":"ESTIMATED","source_reference":"User-entered assumptions","observation_period":"Not supplied","unit":quantity_unit,"calculated_at_utc":datetime.now(timezone.utc).isoformat(),"status":result["status"]}
                artifacts=dict(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}); artifacts["reorder_policy"]=record; st.session_state["shoir_supply_chain_analysis_artifacts"]=artifacts
            except Exception as exc:
                st.error(f"Reorder policy refused or failed safely: {type(exc).__name__}: {exc}")
        record=(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("reorder_policy")
        if record: st.json(record["summary"]); st.dataframe(_load_table(record),use_container_width=True,hide_index=True)

    with tabs[4]:
        st.subheader("Advanced multi-period replenishment")
        st.caption("Single-SKU / single-location deterministic MILP. It is not a multi-SKU, multi-supplier, multi-echelon or stochastic model.")
        allowed=tier_allows_tool(tier,"T060")
        if not allowed: st.warning("Execution requires the existing T060 Enterprise supply-chain planning entitlement.")
        demand_text=st.text_input("Demand by period (comma-separated units)","100,120,90,140",key="sc_milp_demand")
        c1,c2,c3=st.columns(3)
        initial=c1.number_input("Starting inventory",min_value=0.0,value=50.0,key="sc_milp_initial")
        purchase=c2.number_input("Purchase cost / unit",min_value=0.0,value=5.0,key="sc_milp_purchase")
        holding=c3.number_input("Holding cost / unit / period",min_value=0.0,value=0.5,key="sc_milp_holding")
        c4,c5,c6=st.columns(3)
        shortage=c4.number_input("Backorder cost / unit / period",min_value=0.0,value=20.0,key="sc_milp_shortage")
        capacity=c5.number_input("Supplier capacity / period",min_value=0.0,value=180.0,key="sc_milp_capacity")
        lead=c6.number_input("Lead time (whole periods)",min_value=0,max_value=12,value=1,key="sc_milp_lead")
        c7,c8,c9=st.columns(3)
        moq=c7.number_input("Minimum order quantity",min_value=0.0,value=0.0,key="sc_milp_moq")
        multiple=c8.number_input("Order multiple",min_value=1.0,value=1.0,key="sc_milp_multiple")
        budget=c9.number_input("Total budget (0 = none)",min_value=0.0,value=0.0,key="sc_milp_budget")
        if st.button("Optimise replenishment plan",type="primary",disabled=not allowed,key="sc_milp_run"):
            try:
                require_tool_access(tier, "T060")
                demand=[float(x.strip()) for x in demand_text.split(",") if x.strip()]
                result=optimize_multi_period_inventory(demand,initial_inventory=initial,purchase_cost_per_unit=purchase,holding_cost_per_unit_period=holding,shortage_cost_per_unit_period=shortage,supplier_capacity_per_period=capacity,lead_time_periods=int(lead),minimum_order_quantity=moq,order_multiple=multiple,total_budget=budget if budget>0 else None,allow_backorders=True)
                st.session_state["shoir_supply_chain_latest_milp"]=result
            except Exception as exc:
                st.error(f"Optimisation failed safely: {type(exc).__name__}: {exc}")
        result=st.session_state.get("shoir_supply_chain_latest_milp")
        if result:
            st.json({k:v for k,v in result.items() if not isinstance(v,(pd.DataFrame,list))})
            for name in ("period_plan","feasibility_checks"):
                if isinstance(result.get(name),pd.DataFrame): st.dataframe(result[name],use_container_width=True,hide_index=True)

    with tabs[5]:
        st.subheader("Inventory control, supplier diagnostics and network planning")
        st.caption(
            "Every result is calculated from uploaded source tables. The tools do not auto-adjust inventory, "
            "guess transfer matches, fill missing periods, convert currencies or invent supplier capacities."
        )
        analytics_tabs = st.tabs([
            "Ageing & slow-moving",
            "Physical counts & transfers",
            "ABC/XYZ & supplier prices",
            "Multi-SKU network optimizer",
            "Turnover & EOQ",
        ])

        with analytics_tabs[0]:
            st.markdown("#### Batch ageing and expiry")
            ageing_upload = st.file_uploader(
                "Upload batch inventory (CSV/XLSX)",
                type=["csv", "xlsx"],
                key="sc_advanced_ageing_upload",
            )
            ageing_as_of = st.date_input("Ageing as-of date", key="sc_advanced_ageing_date")
            ageing_days = st.number_input("Aged-stock review threshold (days)", min_value=1, value=180, key="sc_advanced_age_days")
            expiry_days = st.number_input("Expiry warning window (days)", min_value=1, value=30, key="sc_advanced_expiry_days")
            if st.button("Classify batch ageing and expiry", key="sc_advanced_age_run", disabled=ageing_upload is None):
                try:
                    frame, raw = read_supply_chain_upload(ageing_upload)
                    result = analyze_inventory_ageing(
                        frame, as_of_date=ageing_as_of.isoformat(),
                        ageing_warning_days=int(ageing_days),
                        expiry_warning_days=int(expiry_days),
                    )
                    table = result["batches"]
                    summary = {
                        "status": result["status"],
                        "as_of_date": result["as_of_date"],
                        "batch_count": len(table),
                        "aged_batches": int(table["ageing_status"].eq("AGED_REVIEW").sum()),
                        "expired_batches": int(table["expiry_status"].eq("EXPIRED").sum()),
                        "expiring_soon_batches": int(table["expiry_status"].eq("EXPIRING_SOON").sum()),
                        "warnings": result["warnings"],
                    }
                    save_supply_chain_result(
                        "advanced_inventory_ageing", "Batch ageing and expiry",
                        table, summary, ageing_upload, raw, "IMPORTED",
                        "User-supplied batch inventory", ageing_as_of.isoformat(), "source units",
                    )
                    st.success("Ageing and expiry results recorded. No stock write-off or adjustment was applied.")
                except Exception as exc:
                    st.error(f"Ageing analysis refused or failed: {type(exc).__name__}: {exc}")
            saved = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("advanced_inventory_ageing")
            if saved:
                st.json(saved["summary"])
                age_table = _load_table(saved)
                st.dataframe(age_table, use_container_width=True, hide_index=True)
                if ageing_upload is not None:
                    _render_source_evidence_download(
                        "advanced_inventory_ageing", saved, age_table, ageing_upload
                    )
                    ageing_raw_current = ageing_upload.getvalue()
                    _render_project_attachment("advanced_inventory_ageing", saved, age_table, ageing_raw_current)

            st.divider()
            st.markdown("#### Slow-moving / obsolete review screen")
            slow_upload = st.file_uploader(
                "Upload item/location on-hand and last-movement dates",
                type=["csv", "xlsx"],
                key="sc_advanced_slow_upload",
            )
            slow_as_of = st.date_input("Movement screen as-of date", key="sc_advanced_slow_date")
            slow_days = st.number_input("Slow-moving threshold (days)", min_value=1, value=90, key="sc_advanced_slow_days")
            obsolete_days = st.number_input("Obsolete-review threshold (days)", min_value=2, value=180, key="sc_advanced_obsolete_days")
            if st.button(
                "Screen slow-moving inventory",
                key="sc_advanced_slow_run",
                disabled=slow_upload is None or obsolete_days <= slow_days,
            ):
                try:
                    frame, raw = read_supply_chain_upload(slow_upload)
                    result = identify_slow_moving_inventory(
                        frame, as_of_date=slow_as_of.isoformat(),
                        slow_days=int(slow_days), obsolete_days=int(obsolete_days),
                    )
                    summary = {
                        "status": result["status"],
                        "slow_moving_rows": result["slow_moving_rows"],
                        "obsolete_review_rows": result["obsolete_review_rows"],
                        "warning": result["warning"],
                    }
                    save_supply_chain_result(
                        "advanced_slow_moving", "Slow-moving inventory review",
                        result["records"], summary, slow_upload, raw, "IMPORTED",
                        "User-supplied last-movement data", slow_as_of.isoformat(), "source units",
                    )
                    st.success("Slow-moving review completed. Classification is a review flag, not a disposal instruction.")
                except Exception as exc:
                    st.error(f"Slow-moving review failed safely: {type(exc).__name__}: {exc}")
            saved = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("advanced_slow_moving")
            if saved:
                st.json(saved["summary"])
                slow_table = _load_table(saved)
                st.dataframe(slow_table, use_container_width=True, hide_index=True)
                if slow_upload is not None:
                    _render_source_evidence_download(
                        "advanced_slow_moving", saved, slow_table, slow_upload
                    )
                    _render_project_attachment("advanced_slow_moving", saved, slow_table, slow_upload.getvalue())

        with analytics_tabs[1]:
            st.markdown("#### Physical count reconciliation")
            left, right = st.columns(2)
            ledger_upload = left.file_uploader(
                "Ledger balances (item_id, location, unit, ending_on_hand)",
                type=["csv", "xlsx"],
                key="sc_advanced_ledger_upload",
            )
            count_upload = right.file_uploader(
                "Physical counts (item_id, location, unit, counted_quantity)",
                type=["csv", "xlsx"],
                key="sc_advanced_count_upload",
            )
            if st.button(
                "Reconcile physical counts",
                key="sc_advanced_reconcile_run",
                disabled=ledger_upload is None or count_upload is None,
            ):
                try:
                    ledger, ledger_raw = read_supply_chain_upload(ledger_upload)
                    counts, counts_raw = read_supply_chain_upload(count_upload)
                    result = reconcile_physical_counts(ledger, counts)
                    table = result["records"]
                    summary = {k: v for k, v in result.items() if k != "records"}
                    manifest = {
                        "ledger_filename": str(ledger_upload.name),
                        "ledger_sha256": hashlib.sha256(ledger_raw).hexdigest(),
                        "count_filename": str(count_upload.name),
                        "count_sha256": hashlib.sha256(counts_raw).hexdigest(),
                    }
                    combined_raw = _build_input_evidence_zip([
                        ("ledger/" + str(ledger_upload.name).replace("\\", "/").split("/")[-1], ledger_raw),
                        ("physical_counts/" + str(count_upload.name).replace("\\", "/").split("/")[-1], counts_raw),
                    ], manifest)
                    combined_upload = type(
                        "CombinedEvidenceUpload",
                        (),
                        {"name": "physical_count_reconciliation_inputs.zip", "getvalue": lambda self: combined_raw},
                    )()
                    save_supply_chain_result(
                        "advanced_physical_count", "Physical count reconciliation",
                        table, summary, combined_upload, combined_raw, "IMPORTED",
                        "Original ledger and count tables retained in the source ZIP",
                        "User-supplied count date", "source unit",
                    )
                    st.json(summary)
                    st.dataframe(table, use_container_width=True, hide_index=True)
                    st.warning("Variance rows are not automatically posted back to inventory.")
                except Exception as exc:
                    st.error(f"Reconciliation failed safely: {type(exc).__name__}: {exc}")
            saved_count = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("advanced_physical_count")
            if saved_count and ledger_upload is not None and count_upload is not None:
                ledger_current = ledger_upload.getvalue()
                counts_current = count_upload.getvalue()
                manifest = {
                    "ledger_filename": str(ledger_upload.name),
                    "ledger_sha256": hashlib.sha256(ledger_current).hexdigest(),
                    "count_filename": str(count_upload.name),
                    "count_sha256": hashlib.sha256(counts_current).hexdigest(),
                }
                combined_raw = _build_input_evidence_zip([
                    ("ledger/" + str(ledger_upload.name).replace("\\", "/").split("/")[-1], ledger_current),
                    ("physical_counts/" + str(count_upload.name).replace("\\", "/").split("/")[-1], counts_current),
                ], manifest)
                _render_project_attachment(
                    "advanced_physical_count", saved_count, _load_table(saved_count), combined_raw
                )
                _render_source_evidence_download(
                    "advanced_physical_count", saved_count, _load_table(saved_count), combined_upload
                )

            st.divider()
            st.markdown("#### Transfer matching by explicit transfer reference")
            transfer_upload = st.file_uploader(
                "Upload transfers with movement_id, transfer_id, item_id, location, event_date, event_type, quantity and unit",
                type=["csv", "xlsx"],
                key="sc_advanced_transfer_upload",
            )
            if st.button(
                "Match transfer movements",
                key="sc_advanced_transfer_run",
                disabled=transfer_upload is None,
            ):
                try:
                    frame, raw = read_supply_chain_upload(transfer_upload)
                    result = match_inventory_transfers(frame)
                    table = result.get("records", pd.DataFrame())
                    summary = {k: v for k, v in result.items() if k != "records"}
                    save_supply_chain_result(
                        "advanced_transfers", "Transfer movement matching",
                        table, summary, transfer_upload, raw, "IMPORTED",
                        "Explicit transfer_id from uploaded source", "As supplied", "source unit",
                    )
                    st.json(summary)
                    if not table.empty:
                        st.dataframe(table, use_container_width=True, hide_index=True)
                    st.caption("No transfer was paired by inference; unmatched and ambiguous references remain visible.")
                except Exception as exc:
                    st.error(f"Transfer matching failed safely: {type(exc).__name__}: {exc}")
            saved = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("advanced_transfers")
            if saved:
                transfer_table = _load_table(saved)
                st.dataframe(transfer_table, use_container_width=True, hide_index=True)
                if transfer_upload is not None:
                    _render_source_evidence_download(
                        "advanced_transfers", saved, transfer_table, transfer_upload
                    )
                    _render_project_attachment("advanced_transfers", saved, transfer_table, transfer_upload.getvalue())

        with analytics_tabs[2]:
            st.markdown("#### ABC/XYZ segmentation")
            abc_upload = st.file_uploader(
                "Upload periodic item demand and comparable unit costs",
                type=["csv", "xlsx"],
                key="sc_advanced_abc_upload",
            )
            if abc_upload:
                try:
                    abc_frame, abc_raw = read_supply_chain_upload(abc_upload)
                    abc_columns = list(map(str, abc_frame.columns))
                    c1, c2, c3, c4, c5, c6 = st.columns(6)
                    item_col = c1.selectbox("SKU/item column", abc_columns, key="sc_advanced_abc_item")
                    period_col = c2.selectbox("Period column", [c for c in abc_columns if c != item_col], key="sc_advanced_abc_period")
                    qty_col = c3.selectbox("Demand quantity column", abc_columns, key="sc_advanced_abc_qty")
                    cost_col = c4.selectbox("Unit cost column", abc_columns, key="sc_advanced_abc_cost")
                    unit_col = c5.selectbox("Measurement unit column", abc_columns, key="sc_advanced_abc_unit")
                    currency_col = c6.selectbox("Currency column", abc_columns, key="sc_advanced_abc_currency")
                    fill_zeros = st.checkbox(
                        "Confirm absent item/period cells represent zero demand",
                        key="sc_advanced_abc_fill_zeros",
                    )
                    if st.button("Classify ABC/XYZ", key="sc_advanced_abc_run"):
                        result = analyze_abc_xyz(
                            abc_frame, item_column=item_col, period_column=period_col,
                            quantity_column=qty_col, unit_cost_column=cost_col,
                            unit_column=unit_col, currency_column=currency_col,
                            missing_periods_as_zero=fill_zeros,
                        )
                        raw = abc_upload.getvalue()
                        summary = {k: v for k, v in result.items() if k != "classification"}
                        save_supply_chain_result(
                            "advanced_abc_xyz", "ABC/XYZ inventory segmentation",
                            result["classification"], summary, abc_upload, raw, "IMPORTED",
                            "User-supplied item-period demand and unit cost", "As supplied", "source units/currency",
                        )
                        st.json(summary)
                        st.dataframe(result["classification"], use_container_width=True, hide_index=True)
                except Exception as exc:
                    st.error(f"ABC/XYZ analysis failed safely: {type(exc).__name__}: {exc}")
            saved_abc = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("advanced_abc_xyz")
            if saved_abc:
                abc_table = _load_table(saved_abc)
                if abc_upload is not None:
                    st.dataframe(abc_table, use_container_width=True, hide_index=True)
                    _render_source_evidence_download(
                        "advanced_abc_xyz", saved_abc, abc_table, abc_upload
                    )
                    _render_project_attachment("advanced_abc_xyz", saved_abc, abc_table, abc_upload.getvalue())

            st.divider()
            st.markdown("#### Supplier price variance")
            price_upload = st.file_uploader(
                "Upload item_id, supplier_id, unit, currency and unit_price",
                type=["csv", "xlsx"],
                key="sc_advanced_price_upload",
            )
            if st.button("Compare supplier prices", key="sc_advanced_price_run", disabled=price_upload is None):
                try:
                    frame, raw = read_supply_chain_upload(price_upload)
                    result = analyze_supplier_price_variance(frame)
                    summary = {k: v for k, v in result.items() if k != "supplier_summary"}
                    save_supply_chain_result(
                        "advanced_supplier_price", "Supplier price variance",
                        result["supplier_summary"], summary, price_upload, raw, "IMPORTED",
                        "Compared only within same item, unit and currency", "As supplied", "source currency",
                    )
                    st.json(summary)
                    st.dataframe(result["supplier_summary"], use_container_width=True, hide_index=True)
                except Exception as exc:
                    st.error(f"Supplier price comparison failed safely: {type(exc).__name__}: {exc}")
            saved_price = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("advanced_supplier_price")
            if saved_price and price_upload is not None:
                price_table = _load_table(saved_price)
                st.dataframe(price_table, use_container_width=True, hide_index=True)
                _render_source_evidence_download(
                    "advanced_supplier_price", saved_price, price_table, price_upload
                )
                _render_project_attachment("advanced_supplier_price", saved_price, price_table, price_upload.getvalue())

        with analytics_tabs[3]:
            st.markdown("#### Time-phased multi-SKU / multi-location / multi-supplier replenishment MILP")
            st.warning("This model plans multiple demand periods. Supplier orders arrive only after their declared lead time. Use a complete SKU/location/period panel and do not silently omit periods with zero demand.")
            try:
                require_tool_access(tier, "T060")
                optimizer_allowed = True
            except PermissionError as exc:
                optimizer_allowed = False
                st.info("This advanced optimizer requires the existing T060 Enterprise entitlement.")
                st.caption(str(exc))
            demand_upload = st.file_uploader(
                "Demand table: sku, location, period, scenario_id, cost_currency, unit, demand_qty, initial_inventory (constant per SKU/location), holding_cost_per_unit, shortage_penalty_per_unit, service_level (constant per SKU/location); optional storage_capacity_units. One explicit common quantity unit is required across the selected network because supplier and storage capacities are shared.",
                type=["csv", "xlsx"],
                key="sc_network_demand_upload",
                disabled=not optimizer_allowed,
            )
            lane_upload = st.file_uploader(
                "Supplier lanes: sku, location, supplier_id, unit, currency, unit_cost, lead_time_periods, supplier_capacity_per_period, minimum_order_quantity, order_multiple",
                type=["csv", "xlsx"],
                key="sc_network_lanes_upload",
                disabled=not optimizer_allowed,
            )
            if demand_upload is not None and lane_upload is not None:
                demand_frame, _ = read_supply_chain_upload(demand_upload)
                lane_frame, _ = read_supply_chain_upload(lane_upload)
                scenarios = sorted(demand_frame["scenario_id"].dropna().astype(str).unique().tolist()) if "scenario_id" in demand_frame else []
                selected_scenario = st.selectbox(
                    "Demand scenario to optimize",
                    scenarios,
                    key="sc_network_scenario",
                ) if scenarios else ""
                scenario_currency = ""
                if (
                    selected_scenario
                    and "cost_currency" in demand_frame.columns
                    and "currency" in lane_frame.columns
                ):
                    demand_currency_values = sorted(
                        demand_frame.loc[
                            demand_frame["scenario_id"].astype(str) == str(selected_scenario),
                            "cost_currency",
                        ].astype(str).str.strip().str.upper().unique().tolist()
                    )
                    lane_currency_values = sorted(
                        lane_frame["currency"].astype(str).str.strip().str.upper().unique().tolist()
                    )
                    scenario_currency = demand_currency_values[0] if len(demand_currency_values) == 1 else ""
                    st.caption(
                        f"Selected scenario cost currency: {demand_currency_values}; "
                        f"supplier-lane currencies: {lane_currency_values}. "
                        "The optimizer accepts one common matching currency only."
                    )
                budget_label = (
                    f"Optional total purchase budget ({scenario_currency}; blank = no budget constraint)"
                    if scenario_currency
                    else "Optional total purchase budget (enter in the one common input currency)"
                )
                budget_text = st.text_input(
                    budget_label,
                    key="sc_network_budget",
                )
                if st.button(
                    "Solve network replenishment",
                    key="sc_network_run",
                    type="primary",
                    disabled=not optimizer_allowed or not selected_scenario,
                ):
                    try:
                        budget_value = None if not budget_text.strip() else float(budget_text)
                        result = optimize_multi_period_network(
                            demand_frame, lane_frame,
                            scenario_id=selected_scenario,
                            total_budget=budget_value,
                        )
                        independent_validation = validate_time_phased_network_solution(
                            demand_frame, lane_frame, result,
                            scenario_id=selected_scenario,
                            total_budget=budget_value,
                        )
                        result["independent_validation"] = independent_validation
                        if independent_validation["status"] == "FAILED":
                            result["recommended_decisions"] = False
                            result["status"] = "INDEPENDENT_VALIDATION_FAILED"
                        st.session_state["shoir_supply_chain_network_milp"] = result
                        scenario_runs = dict(
                            st.session_state.get("shoir_supply_chain_network_scenarios") or {}
                        )
                        scenario_runs[str(selected_scenario)] = {
                            key: result.get(key)
                            for key in (
                                "status", "recommended_decisions", "cost_currency",
                                "quantity_unit", "objective_value", "cost_components",
                                "optimized", "orders", "solver_status",
                            )
                        }
                        st.session_state["shoir_supply_chain_network_scenarios"] = scenario_runs
                        network_bundle = io.BytesIO()
                        demand_raw = demand_upload.getvalue()
                        lanes_raw = lane_upload.getvalue()
                        network_manifest = {
                            "scenario_id": selected_scenario,
                            "demand_filename": str(demand_upload.name),
                            "demand_sha256": hashlib.sha256(demand_raw).hexdigest(),
                            "lanes_filename": str(lane_upload.name),
                            "lanes_sha256": hashlib.sha256(lanes_raw).hexdigest(),
                            "solver_status": result.get("solver_status"),
                            "status": result.get("status"),
                        }
                        with zipfile.ZipFile(network_bundle, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
                            demand_name = re.sub(r"[^A-Za-z0-9._ -]+", "_", str(demand_upload.name).replace("\\", "/").split("/")[-1]).strip(" .") or "demand.csv"
                            lane_name = re.sub(r"[^A-Za-z0-9._ -]+", "_", str(lane_upload.name).replace("\\", "/").split("/")[-1]).strip(" .") or "supplier_lanes.csv"
                            bundle.writestr("demand/" + demand_name[:180], demand_raw)
                            bundle.writestr("supplier_lanes/" + lane_name[:180], lanes_raw)
                            bundle.writestr("manifest.json", json.dumps(network_manifest, sort_keys=True, indent=2))
                        network_raw = network_bundle.getvalue()
                        network_sources = {
                            **network_manifest,
                            "bundle_sha256": hashlib.sha256(network_raw).hexdigest(),
                            "bundle_bytes": network_raw,
                        }
                        st.session_state["shoir_supply_chain_network_sources"] = network_sources
                        if (
                            result.get("recommended_decisions")
                            and isinstance(result.get("orders"), pd.DataFrame)
                            and isinstance(result.get("inventory_plan"), pd.DataFrame)
                        ):
                            summary = {k: v for k, v in result.items() if not isinstance(v, pd.DataFrame)}
                            has_orders = not result["orders"].empty
                            # A feasible zero-order solution is still valid evidence:
                            # preserve the period-level inventory/service plan rather
                            # than hiding the run because no purchase was required.
                            output_table = result["orders"] if has_orders else result["inventory_plan"]
                            artifacts = dict(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {})
                            artifacts["network_multi_sku_milp"] = {
                                "label": "Time-phased multi-SKU multi-location replenishment optimization"
                                + ("" if has_orders else " (no purchase required under supplied assumptions)"),
                                "table_json": output_table.to_json(orient="split"),
                                "table_dtypes": [str(dtype) for dtype in output_table.dtypes],
                                "summary": summary,
                                "source_file_name": "multi_sku_network_optimizer_inputs.zip",
                                "source_sha256": hashlib.sha256(network_raw).hexdigest(),
                                "provenance": "IMPORTED_AND_COMPUTED",
                                "source_reference": "Demand and supplier-lane tables retained in the input evidence ZIP",
                                "observation_period": str(selected_scenario),
                                "unit": "source units",
                                "calculated_at_utc": datetime.now(timezone.utc).isoformat(),
                                "status": result.get("status"),
                                "evidence_table_type": "SUPPLIER_ORDERS" if has_orders else "PERIOD_INVENTORY_SERVICE",
                            }
                            st.session_state["shoir_supply_chain_analysis_artifacts"] = artifacts
                    except Exception as exc:
                        st.error(f"Network optimization refused or failed safely: {type(exc).__name__}: {exc}")
            result = st.session_state.get("shoir_supply_chain_network_milp")
            scenario_runs = st.session_state.get("shoir_supply_chain_network_scenarios") or {}
            if scenario_runs:
                comparison = build_network_scenario_comparison(scenario_runs)
                st.subheader("Saved scenario comparison")
                st.dataframe(comparison, use_container_width=True, hide_index=True)
                st.download_button(
                    "Export scenario comparison",
                    safe_csv_bytes(comparison),
                    "network_scenario_comparison.csv",
                    "text/csv",
                    key="sc_network_scenario_comparison_export",
                )
            if isinstance(result, dict):
                st.json({k: v for k, v in result.items() if not isinstance(v, pd.DataFrame)})
                if not result.get("recommended_decisions"):
                    st.error("No feasible verified recommendation is available. Review solver status and constraints.")
                if isinstance(result.get("orders"), pd.DataFrame):
                    st.subheader("Supplier order decisions")
                    if result["orders"].empty and result.get("recommended_decisions"):
                        st.info("No purchases are required for this scenario under the supplied opening stock, demand, lead times and constraints.")
                    st.dataframe(result["orders"], use_container_width=True, hide_index=True)
                    st.download_button(
                        "Export supplier order plan",
                        safe_csv_bytes(result["orders"]),
                        "time_phased_supplier_order_plan.csv",
                        "text/csv",
                        key="sc_network_orders_export",
                    )
                    st.download_button(
                        "Export supplier order plan (Excel)",
                        safe_xlsx_bytes(result["orders"], "Supplier Orders"),
                        "time_phased_supplier_order_plan.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="sc_network_orders_excel_export",
                    )
                if isinstance(result.get("inventory_plan"), pd.DataFrame):
                    st.subheader("Inventory / service-level results")
                    st.dataframe(result["inventory_plan"], use_container_width=True, hide_index=True)
                    st.download_button(
                        "Export inventory and service plan",
                        safe_csv_bytes(result["inventory_plan"]),
                        "time_phased_inventory_service_plan.csv",
                        "text/csv",
                        key="sc_network_inventory_export",
                    )
                    st.download_button(
                        "Export inventory and service plan (Excel)",
                        safe_xlsx_bytes(result["inventory_plan"], "Inventory Service"),
                        "time_phased_inventory_service_plan.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="sc_network_inventory_excel_export",
                    )
                st.subheader("Solver feasibility checks")
                st.dataframe(pd.DataFrame(result.get("feasibility_checks") or []), use_container_width=True, hide_index=True)
                st.subheader("Independent post-solver validation")
                independent_report = result.get("independent_validation")
                if independent_report:
                    st.json(independent_report)
                    if independent_report.get("status") == "FAILED":
                        st.error("Independent validation found a defect. Do not use the optimizer output as a recommendation.")
                    elif independent_report.get("status") == "REQUIRES_REVIEW":
                        st.warning("Arithmetic constraints passed, but the report includes external/source assumptions that still require human review.")
                network_artifact = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("network_multi_sku_milp")
                network_sources = st.session_state.get("shoir_supply_chain_network_sources") or {}
                network_raw = network_sources.get("bundle_bytes")
                if (
                    result.get("recommended_decisions")
                    and isinstance(network_artifact, dict)
                    and isinstance(network_raw, bytes)
                    and hashlib.sha256(network_raw).hexdigest() == network_artifact.get("source_sha256")
                    and isinstance(result.get("orders"), pd.DataFrame)
                    and isinstance(result.get("inventory_plan"), pd.DataFrame)
                ):
                    evidence_table = (
                        result["orders"]
                        if not result["orders"].empty
                        else result["inventory_plan"]
                    )
                    st.download_button(
                        "Download demand + supplier inputs + result + manifest",
                        build_supply_chain_evidence_bundle(
                            network_artifact, evidence_table, network_raw
                        ),
                        "time_phased_network_evidence.zip",
                        "application/zip",
                        key="sc_network_evidence_export",
                    )
                    _render_project_attachment(
                        "network_multi_sku_milp", network_artifact, evidence_table, network_raw
                    )

        with analytics_tabs[4]:
            st.subheader("Inventory turnover and days on hand")
            st.caption(
                "Supply beginning inventory value, ending inventory value and COGS in the same currency and period. "
                "The calculation uses the arithmetic average of opening and closing inventory; it is not time-weighted."
            )
            turnover_upload = st.file_uploader(
                "Upload period inventory values and COGS",
                type=["csv", "xlsx"],
                key="sc_advanced_turnover_upload",
            )
            if st.button(
                "Calculate inventory turnover",
                key="sc_advanced_turnover_run",
                disabled=turnover_upload is None,
            ):
                try:
                    frame, raw = read_supply_chain_upload(turnover_upload)
                    result = calculate_inventory_turnover(frame)
                    table = result["records"]
                    summary = {
                        key: value for key, value in result.items()
                        if key != "records"
                    }
                    save_supply_chain_result(
                        "advanced_inventory_turnover",
                        "Inventory turnover and days on hand",
                        table,
                        summary,
                        turnover_upload,
                        raw,
                        "IMPORTED",
                        "User-supplied beginning/ending inventory values and COGS",
                        "As supplied by period_id",
                        "Source currency and period units",
                    )
                    st.json(summary)
                    st.dataframe(table, use_container_width=True, hide_index=True)
                except Exception as exc:
                    st.error(f"Turnover calculation refused or failed safely: {type(exc).__name__}: {exc}")
            saved_turnover = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("advanced_inventory_turnover")
            if saved_turnover and turnover_upload is not None:
                turnover_table = _load_table(saved_turnover)
                _render_source_evidence_download(
                    "advanced_inventory_turnover", saved_turnover, turnover_table, turnover_upload
                )
                _render_project_attachment(
                    "advanced_inventory_turnover",
                    saved_turnover,
                    turnover_table,
                    turnover_upload.getvalue(),
                )

            st.divider()
            st.subheader("Economic order quantity (EOQ) scenario")
            st.caption(
                "Enter observed or explicitly declared annual demand and cost assumptions. "
                "The result is a deterministic estimate, not a purchase order."
            )
            eoq_cols = st.columns(3)
            annual_demand = eoq_cols[0].number_input(
                "Annual demand (units)",
                min_value=0.0001,
                value=1200.0,
                key="sc_eoq_annual_demand",
            )
            order_cost = eoq_cols[1].number_input(
                "Cost per order",
                min_value=0.0001,
                value=50.0,
                key="sc_eoq_order_cost",
            )
            holding_cost = eoq_cols[2].number_input(
                "Annual holding cost per unit",
                min_value=0.0001,
                value=2.0,
                key="sc_eoq_holding_cost",
            )
            cost_currency = st.text_input(
                "Cost currency (required)",
                placeholder="e.g. SAR",
                key="sc_eoq_cost_currency",
            ).strip().upper()
            quantity_unit = st.text_input(
                "Demand and stock unit (required)",
                placeholder="e.g. each",
                key="sc_eoq_quantity_unit",
            )
            eoq_cols2 = st.columns(3)
            working_days = eoq_cols2[0].number_input(
                "Working days per year",
                min_value=1.0,
                value=250.0,
                key="sc_eoq_working_days",
            )
            lead_days = eoq_cols2[1].number_input(
                "Supplier lead time (days)",
                min_value=0.0,
                value=7.0,
                key="sc_eoq_lead_days",
            )
            safety_stock = eoq_cols2[2].number_input(
                "Safety stock (units)",
                min_value=0.0,
                value=0.0,
                key="sc_eoq_safety_stock",
            )
            eoq_cols3 = st.columns(2)
            moq = eoq_cols3[0].number_input(
                "Minimum order quantity",
                min_value=0.0,
                value=0.0,
                key="sc_eoq_moq",
            )
            multiple = eoq_cols3[1].number_input(
                "Order multiple",
                min_value=0.0001,
                value=1.0,
                key="sc_eoq_multiple",
            )
            if st.button("Calculate EOQ scenario", key="sc_eoq_run", type="primary"):
                try:
                    result = calculate_economic_order_quantity(
                        annual_demand_units=annual_demand,
                        order_cost_per_order=order_cost,
                        annual_holding_cost_per_unit=holding_cost,
                        cost_currency=cost_currency,
                        quantity_unit=quantity_unit,
                        working_days_per_year=working_days,
                        supplier_lead_time_days=lead_days,
                        safety_stock_units=safety_stock,
                        minimum_order_quantity=moq,
                        order_multiple=multiple,
                    )
                    inputs = {
                        "annual_demand_units": annual_demand,
                        "order_cost_per_order": order_cost,
                        "annual_holding_cost_per_unit": holding_cost,
                        "cost_currency": cost_currency,
                        "quantity_unit": quantity_unit,
                        "working_days_per_year": working_days,
                        "supplier_lead_time_days": lead_days,
                        "safety_stock_units": safety_stock,
                        "minimum_order_quantity": moq,
                        "order_multiple": multiple,
                        "assumption_type": "USER_DECLARED_SCENARIO_NOT_OBSERVED_DATA",
                    }
                    eoq_evidence = pd.DataFrame([{
                        **inputs,
                        **{
                            key: value for key, value in result.items()
                            if isinstance(value, (str, int, float, bool)) or value is None
                        },
                    }])
                    eoq_source_bytes = safe_csv_bytes(pd.DataFrame([inputs]))
                    eoq_artifact = {
                        "label": "Economic order quantity (EOQ) scenario",
                        "table_json": eoq_evidence.to_json(orient="split", date_format="iso"),
                        "summary": result,
                        "source_file_name": "eoq_scenario_user_declared_inputs.csv",
                        "source_sha256": hashlib.sha256(eoq_source_bytes).hexdigest(),
                        "provenance": "USER_DECLARED_ASSUMPTIONS",
                        "source_reference": "User-entered EOQ assumptions; not observed operational data",
                        "observation_period": "Annual planning scenario",
                        "unit": f"{quantity_unit}; costs in {cost_currency}",
                        "calculated_at_utc": datetime.now(timezone.utc).isoformat(),
                        "status": "PLANNING_SCENARIO_NOT_OPERATIONAL_RECOMMENDATION",
                    }
                    artifacts = dict(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {})
                    artifacts["eoq_scenario"] = eoq_artifact
                    st.session_state["shoir_supply_chain_analysis_artifacts"] = artifacts
                    st.session_state["shoir_supply_chain_eoq_result"] = result
                    st.session_state["shoir_supply_chain_eoq_inputs"] = inputs
                except Exception as exc:
                    st.error(f"EOQ scenario refused or failed: {type(exc).__name__}: {exc}")
            eoq_result = st.session_state.get("shoir_supply_chain_eoq_result")
            eoq_inputs = st.session_state.get("shoir_supply_chain_eoq_inputs") or {}
            if isinstance(eoq_result, dict):
                st.json(eoq_result)
                eoq_evidence = pd.DataFrame([{
                    **eoq_inputs,
                    **{
                        key: value for key, value in eoq_result.items()
                        if isinstance(value, (str, int, float, bool)) or value is None
                    },
                }])
                eoq_source_bytes = safe_csv_bytes(pd.DataFrame([eoq_inputs]))
                eoq_artifact = (st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("eoq_scenario")
                st.download_button(
                    "Download EOQ inputs and result",
                    safe_csv_bytes(eoq_evidence),
                    "eoq_scenario_evidence.csv",
                    "text/csv",
                    key="sc_eoq_export",
                )
                if isinstance(eoq_artifact, dict):
                    _render_project_attachment(
                        "eoq_scenario",
                        eoq_artifact,
                        eoq_evidence,
                        eoq_source_bytes,
                    )
                st.caption(
                    "This scenario record is based on user-entered assumptions. It is not an observed operational result."
                )

    with tabs[6]:
        st.subheader("Saved analysis results and exports")
        artifacts = st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}
        if not isinstance(artifacts, dict) or not artifacts:
            st.info("Run a calculation first; its current-workspace result will appear here.")
        else:
            valid_artifacts = {
                str(key): value for key, value in artifacts.items()
                if isinstance(value, dict) and value.get("table_json")
            }
            if not valid_artifacts:
                st.info("There are no tabular analysis results available to export.")
            else:
                selected_key = st.selectbox(
                    "Analysis result",
                    sorted(valid_artifacts),
                    format_func=lambda key: str(valid_artifacts[key].get("label") or key),
                    key="sc_saved_analysis_export_selection",
                )
                artifact = valid_artifacts[selected_key]
                table = _load_table(artifact)
                st.json({
                    key: value for key, value in artifact.items()
                    if key != "table_json"
                })
                st.dataframe(table, use_container_width=True, hide_index=True)
                st.download_button(
                    "Download result CSV",
                    safe_csv_bytes(table),
                    f"{selected_key}_result.csv",
                    "text/csv",
                    key="sc_saved_analysis_csv_export",
                )
                st.download_button(
                    "Download result workbook",
                    safe_xlsx_bytes(table),
                    f"{selected_key}_result.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="sc_saved_analysis_xlsx_export",
                )
                st.download_button(
                    "Download results and metadata bundle (source file not included)",
                    build_supply_chain_analysis_export_bundle(artifact, table),
                    f"{selected_key}_analysis_evidence.zip",
                    "application/zip",
                    key="sc_saved_analysis_bundle_export",
                )

    st.caption("The existing native T071/T072 simulation tools and existing customer plan entitlements remain unchanged.")
