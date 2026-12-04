"""General-purpose simulation experiment and replication-analysis companion."""
from __future__ import annotations

import csv
import io
import json
import math
import zipfile
import hashlib
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st
from scipy.stats import t
from shoir_tool_registry import require_tool_access

MAX_UPLOAD_BYTES=20*1024*1024
REQUIRED_COLUMNS=["run_id","scenario_id","replication","metric_name","metric_value","unit","software_name","software_version"]


def build_simulation_companion_bundle()->bytes:
    """Create tool-neutral templates; no native model or integration is generated."""
    templates={
        "arrivals.csv":["entity_type","arrival_pattern","distribution","parameter_1","parameter_2","time_unit","source_reference"],
        "activities.csv":["activity_id","activity_name","processing_distribution","parameter_1","parameter_2","time_unit","notes"],
        "queues.csv":["queue_id","queue_name","capacity","queue_discipline","overflow_rule","notes"],
        "resources.csv":["resource_id","resource_name","capacity","calendar_reference","skills_or_constraints","notes"],
        "routing.csv":["from_activity_id","to_activity_id","routing_probability","branch_condition","notes"],
        "experiment_plan.csv":["scenario_id","scenario_name","run_length","warm_up","replications","random_seed","time_unit","changed_inputs"],
        "simulation_outputs.csv":REQUIRED_COLUMNS+["observation_period","source_file_name","notes"],
    }
    spec={"schema_version":"shoir-simulation-companion/v1","purpose":"Tool-neutral model specification, experiment planning and output evidence organisation.","included":["Process definitions","Arrival/service assumptions","Queues and resources","Routing","Warm-up and run-length planning","Replication planning","Scenario comparison","Output import schema"],"not_included":["Native simulation model files","Direct control of third-party simulation software","Automatic source authentication"],"evidence_note":"Keep the original native model and unmodified software exports. This package does not create, execute or certify a native simulation model."}
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("model_specification.json",json.dumps(spec,indent=2)+"\n")
        for name,headers in templates.items():
            buffer=io.StringIO(newline=""); csv.writer(buffer,lineterminator="\n").writerow(headers)
            archive.writestr("templates/"+name,buffer.getvalue())
        archive.writestr("README.txt","SHOIR-IE SIMULATION COMPANION\n\nUse your chosen simulation software for model construction and execution. This package organises assumptions, experiment plans and imported outputs. It does not create or execute a native model.\nPreserve the original model file and unmodified exports. Structural validation does not authenticate their origin.\n")
    return output.getvalue()


def validate_simulation_output_import(frame:pd.DataFrame)->dict[str,Any]:
    if not isinstance(frame,pd.DataFrame) or frame.empty: raise ValueError("Output must be a non-empty table.")
    if frame.columns.duplicated().any(): raise ValueError("Duplicate columns are not allowed.")
    missing=[x for x in REQUIRED_COLUMNS if x not in frame.columns]
    if missing: raise ValueError("Missing required columns: "+", ".join(missing))
    d=frame.copy()
    for column in ("run_id","scenario_id","metric_name","unit","software_name","software_version"):
        d[column]=d[column].astype(str).str.strip()
        if d[column].eq("").any(): raise ValueError(f"{column} contains blank values.")
    d["replication"]=pd.to_numeric(d["replication"],errors="coerce")
    d["metric_value"]=pd.to_numeric(d["metric_value"],errors="coerce")
    if d[["replication","metric_value"]].isna().any().any(): raise ValueError("replication and metric_value must be numeric.")
    if (d["replication"]<1).any() or (d["replication"]%1!=0).any(): raise ValueError("replication must contain positive whole numbers.")
    if not np.isfinite(d["metric_value"].to_numpy(dtype=float)).all(): raise ValueError("metric_value must be finite.")
    if d.duplicated(["run_id","scenario_id","replication","metric_name"]).any(): raise ValueError("Duplicate run/scenario/replication/metric records found.")
    return {"status":"STRUCTURE_VALIDATED_ONLY","rows":int(len(d)),"runs":int(d["run_id"].nunique()),"scenarios":int(d["scenario_id"].nunique()),"replications":int(d["replication"].nunique()),"software":sorted(d["software_name"].unique().tolist()),"versions":sorted(d["software_version"].unique().tolist()),"provenance":"USER_IMPORTED_EXTERNAL_SIMULATION_OUTPUT","warning":"Structural checks do not authenticate the source software. Retain the native model and original export."}


def summarize_simulation_replications(frame:pd.DataFrame,confidence:float=0.95)->pd.DataFrame:
    validate_simulation_output_import(frame)
    level=float(confidence)
    if not 0.5<level<1: raise ValueError("confidence must be between 0.50 and 1.00.")
    rows=[]
    for key,group in frame.groupby(["scenario_id","metric_name","unit"],sort=True,dropna=False):
        values=pd.to_numeric(group["metric_value"],errors="raise").astype(float)
        n=len(values); mean=float(values.mean()); sd=float(values.std(ddof=1)) if n>1 else math.nan
        if n>1:
            half=float(t.ppf((1+level)/2,n-1)*sd/math.sqrt(n)); lower,upper=mean-half,mean+half
        else: lower=upper=math.nan
        rows.append({"scenario_id":key[0],"metric_name":key[1],"unit":key[2],"replications":n,"mean":mean,"standard_deviation":sd,"confidence_level":level,"ci_lower":lower,"ci_upper":upper,"minimum":float(values.min()),"maximum":float(values.max())})
    return pd.DataFrame(rows)


def build_simulation_evidence_bundle(raw:bytes,filename:str,manifest:dict[str,Any],summary:pd.DataFrame)->bytes:
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("source/"+filename,raw)
        archive.writestr("analysis/replication_summary.csv",summary.to_csv(index=False))
        archive.writestr("manifest.json",json.dumps(manifest,indent=2,ensure_ascii=False,default=str))
    return output.getvalue()


def render_simulation_companion()->None:
    user=str(st.session_state.get("current_user") or "")
    tier=str(st.session_state.get("user_tier") or "Starter")
    if not st.session_state.get("authenticated") or not user:
        st.error("Sign in to use Simulation Experiment Companion."); st.stop()
    try: require_tool_access(tier,"T071")
    except PermissionError as exc:
        st.error("This tool requires the existing Enterprise T071 simulation entitlement."); st.caption(str(exc)); st.stop()
    st.title("Simulation Experiment Companion")
    st.caption("Document process assumptions, prepare experiments and analyse replication-level output from your chosen simulation software.")
    st.warning("This companion does not create or run a native third-party model. Keep the original model and unmodified exports. Output validation is structural, not software attestation.")
    st.download_button("Download experiment templates",build_simulation_companion_bundle(),"shoir_simulation_companion_templates.zip","application/zip",key="sim_companion_templates")
    uploaded=st.file_uploader("Import replication-level output (CSV)",type=["csv"],key="sim_companion_output")
    confidence=st.selectbox("Confidence interval",[0.90,0.95,0.99],index=1,key="sim_companion_conf")
    if uploaded:
        raw=uploaded.getvalue()
        if len(raw)>MAX_UPLOAD_BYTES: st.error("Upload exceeds 20 MB.")
        else:
            try:
                frame=pd.read_csv(io.BytesIO(raw)); checked=validate_simulation_output_import(frame)
                summary=summarize_simulation_replications(frame,confidence)
                st.success("Output structure checked; source authenticity and model validity are not established.")
                st.json(checked); st.dataframe(summary,use_container_width=True,hide_index=True)
                manifest={**checked,"source_file_name":uploaded.name,"source_sha256":hashlib.sha256(raw).hexdigest(),"uploaded_by":user,"confidence_level":confidence,"calculated_at_utc":pd.Timestamp.now(tz="UTC").isoformat()}
                st.download_button("Download original output + replication summary + manifest",build_simulation_evidence_bundle(raw,uploaded.name,manifest,summary),"simulation_output_evidence.zip","application/zip",key="sim_companion_evidence")
            except Exception as exc: st.error(f"Output import failed safely: {type(exc).__name__}: {exc}")
    st.caption("The existing native T071/T072 tools remain separate. This companion does not replace them or claim direct third-party integration.")
