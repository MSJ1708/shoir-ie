"""Reusable customer-facing supply-chain and logistics analysis workbench."""
from __future__ import annotations

import hashlib
import io
import json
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
        frame = pd.read_csv(io.BytesIO(raw))
    elif name.endswith((".xlsx", ".xls")):
        frame = pd.read_excel(io.BytesIO(raw), sheet_name=0)
    else:
        raise ValueError("Upload a CSV or Excel workbook.")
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
        archive.writestr("source/" + artifact["source_file_name"], raw)
        archive.writestr("analysis/result.csv", table.to_csv(index=False))
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False, default=str))
    return result.getvalue()


def _load_table(record: dict[str, Any]) -> pd.DataFrame:
    return pd.read_json(io.StringIO(str(record["table_json"])), orient="split")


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

    tabs = st.tabs(["Inventory movements", "Procurement & suppliers", "Stockouts & fulfilment", "Reorder policy", "Advanced replenishment"])

    with tabs[0]:
        st.subheader("Inventory movement reconstruction")
        st.caption("Required: movement_id, item_id, event_date, event_type, quantity, unit, location. Quantity is a positive magnitude; event type determines direction.")
        st.download_button(
            "Download CSV template",
            pd.DataFrame(columns=["movement_id","item_id","event_date","event_type","quantity","unit","location"]).to_csv(index=False),
            "inventory_movements_template.csv", "text/csv", key="sc_inventory_template",
        )
        upload = st.file_uploader("Upload movements (CSV / Excel)", type=["csv","xlsx","xls"], key="sc_inventory_upload")
        if upload:
            provenance = st.selectbox("Provenance", ["IMPORTED","REAL","SYNTHETIC","SIMULATED","ESTIMATED"], key="sc_inventory_prov")
            source = st.text_input("Source / permission reference", key="sc_inventory_source")
            period = st.text_input("Observation period", key="sc_inventory_period")
            unit = st.text_input("Quantity unit", "units", key="sc_inventory_unit")
            frame, raw = read_supply_chain_upload(upload)
            st.caption(f"{len(frame):,} rows · SHA-256 {hashlib.sha256(raw).hexdigest()}")
            if st.button("Reconstruct balances", type="primary", key="sc_inventory_run", disabled=(provenance=="REAL" and not source.strip())):
                result = analyze_inventory_movements(frame)
                summary = {
                    "status": result["status"], "warnings": result["warning"],
                    "method": result["method"],
                    "item_location_groups": int(len(result["item_location_summary"])),
                    "negative_balance_events": int(result["item_location_summary"]["negative_balance_events"].sum()),
                }
                save_supply_chain_result("inventory_movements","Inventory movement reconstruction",result["item_location_summary"],summary,upload,raw,provenance,source,period,unit)
            record=(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("inventory_movements")
            if record:
                table=_load_table(record); st.json(record["summary"]); st.dataframe(table,use_container_width=True,hide_index=True)
                if hashlib.sha256(raw).hexdigest()==record["source_sha256"]:
                    st.download_button("Download original source + results + manifest",build_supply_chain_evidence_bundle(record,table,raw),"inventory_reconstruction_evidence.zip","application/zip",key="sc_inventory_evidence")
                else:
                    st.warning("The current upload differs from the source used for the saved result.")

    with tabs[1]:
        st.subheader("Procurement and supplier delivery performance")
        st.caption("Required: po_id, item_id, supplier_id, order_date, order_quantity, unit, requested_delivery_date. actual_delivery_date is optional; blank dates remain open orders.")
        st.download_button(
            "Download CSV template",
            pd.DataFrame(columns=["po_id","item_id","supplier_id","order_date","order_quantity","unit","requested_delivery_date","actual_delivery_date"]).to_csv(index=False),
            "purchase_orders_template.csv", "text/csv", key="sc_po_template",
        )
        upload=st.file_uploader("Upload purchase orders (CSV / Excel)",type=["csv","xlsx","xls"],key="sc_po_upload")
        if upload:
            provenance=st.selectbox("Provenance",["IMPORTED","REAL","SYNTHETIC","SIMULATED","ESTIMATED"],key="sc_po_prov")
            source=st.text_input("Source / permission reference",key="sc_po_source")
            period=st.text_input("Observation period",key="sc_po_period")
            unit=st.text_input("Quantity unit","units",key="sc_po_unit")
            frame,raw=read_supply_chain_upload(upload)
            st.caption(f"{len(frame):,} rows · SHA-256 {hashlib.sha256(raw).hexdigest()}")
            if st.button("Calculate supplier metrics",type="primary",key="sc_po_run",disabled=(provenance=="REAL" and not source.strip())):
                result=analyze_purchase_orders(frame)
                summary=dict(result["summary"]); summary["status"]=result["status"]
                save_supply_chain_result("purchase_orders","Procurement / supplier delivery analysis",result["supplier_summary"],summary,upload,raw,provenance,source,period,unit)
            record=(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}).get("purchase_orders")
            if record:
                table=_load_table(record); st.json(record["summary"]); st.dataframe(table,use_container_width=True,hide_index=True)
                if hashlib.sha256(raw).hexdigest()==record["source_sha256"]:
                    st.download_button("Download original source + results + manifest",build_supply_chain_evidence_bundle(record,table,raw),"procurement_evidence.zip","application/zip",key="sc_po_evidence")
                else:
                    st.warning("The current upload differs from the source used for the saved result.")

    with tabs[2]:
        st.subheader("Stockout, unfulfilled demand and fill-rate analysis")
        st.caption("Required: event_id, item_id, location, event_start, requested_quantity, fulfilled_quantity, unit. Optional: event_end, backorder_quantity, lost_demand_quantity.")
        template=pd.DataFrame(columns=["event_id","item_id","location","event_start","event_end","requested_quantity","fulfilled_quantity","backorder_quantity","lost_demand_quantity","unit"])
        st.download_button("Download CSV template",template.to_csv(index=False),"stockout_events_template.csv","text/csv",key="sc_stockout_template")
        upload=st.file_uploader("Upload stockout / fulfilment records (CSV / Excel)",type=["csv","xlsx","xls"],key="sc_stockout_upload")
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
        if st.button("Calculate reorder policy",type="primary",key="sc_rop_run"):
            result=calculate_reorder_policy(mean_daily_demand=mu,std_daily_demand=sd,mean_lead_time_days=lead,std_lead_time_days=sdlead,review_period_days=review,service_level=service)
            table=pd.DataFrame([{"Measure":"Expected demand in protection period","Value":result["expected_protection_period_demand"]},{"Measure":"Safety stock","Value":result["safety_stock_units"]},{"Measure":"Reorder point","Value":result["reorder_point_units"]}])
            record={"label":"Reorder policy estimate","table_json":table.to_json(orient="split"),"summary":result,"source_file_name":"User-entered parameters","source_sha256":hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest(),"provenance":"ESTIMATED","source_reference":"User-entered assumptions","observation_period":"Not supplied","unit":"units","calculated_at_utc":datetime.now(timezone.utc).isoformat(),"status":result["status"]}
            artifacts=dict(st.session_state.get("shoir_supply_chain_analysis_artifacts") or {}); artifacts["reorder_policy"]=record; st.session_state["shoir_supply_chain_analysis_artifacts"]=artifacts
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
    st.caption("The existing native T071/T072 simulation tools and existing customer plan entitlements remain unchanged.")
