"""Research Pack Quality Center — evidence-first research workspace.

This page supplements the existing Research Pack modules with real local
calculations, verification, reproducibility, stress testing and visual
diagnostics. No external AI or fabricated benchmark claims are used.
"""
from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import zipfile
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from industrial_experience import FEATURES_60, ensure_experience_db, feature_stats, log_copilot_action
from research_quality import (
    audit_code, bootstrap_mean_ci, fit_surrogate, hypothesis_test,
    peer_review_diagnostics, reproducibility_manifest, shock_matrix,
    verify_manifest, load_research_dataset, dataframe_fingerprint,
    research_analysis_signature,
)

st.set_page_config(page_title="Shoir-IE Research Quality Center", page_icon="🔬", layout="wide")
ensure_experience_db()
USER = st.session_state.get("current_user", "research-user")

st.markdown("""
<style>
.rq-hero{padding:30px;border-radius:24px;background:linear-gradient(135deg,#10162b 0%,#252b69 55%,#0d766e 100%);color:#fff;box-shadow:0 20px 50px rgba(15,23,42,.18);overflow:hidden;position:relative}
.rq-hero:after{content:"";position:absolute;inset:0;background:linear-gradient(110deg,transparent 30%,rgba(255,255,255,.08) 50%,transparent 70%);transform:translateX(-120%);animation:rqshine 9s ease-in-out infinite}
@keyframes rqshine{0%,60%{transform:translateX(-120%)}80%,100%{transform:translateX(120%)}}
.rq-kicker{font-size:11px;font-weight:900;letter-spacing:.12em;color:#7dd3fc}.rq-title{font-size:32px;font-weight:900;letter-spacing:-.03em}.rq-sub{color:#dbeafe;max-width:980px}
.rq-card{border:1px solid #dbe4f0;border-radius:16px;padding:16px;background:linear-gradient(145deg,#fff,#f8fbff);box-shadow:0 7px 20px rgba(15,23,42,.05)}
@media(prefers-reduced-motion:reduce){.rq-hero:after{animation:none}}
</style>
<div class="rq-hero">
 <div class="rq-kicker">RESEARCH PACK · QUALITY GATE</div>
 <div class="rq-title">🔬 Research Quality Center</div>
 <div class="rq-sub">Real statistical calculations, reproducibility fingerprints, adversarial shock matrices, code safety checks and publication-readiness diagnostics — with computed evidence clearly separated from illustrative content.</div>
</div>
""", unsafe_allow_html=True)

stats = feature_stats()
a,b,c,d = st.columns(4)
a.metric("Platform capabilities", f"{stats['implemented']}/60")
b.metric("Research utilities", "8")
c.metric("Evidence mode", "Computed")
d.metric("User", USER)

tabs = st.tabs(["📊 Statistics", "🤖 Regression & Surrogates", "🧪 Stress Lab", "🔐 Reproducibility", "🛡️ Code & Peer Review", "🧭 60-Capability Map"])

with tabs[0]:
    st.subheader("Rigorous hypothesis testing")
    st.caption(
        "Import a permitted CSV/XLSX dataset here for statistical testing. This Quality Center upload is session-only and separate from the per-study dataset selected in Research AI."
    )

    if st.button("Clear this Quality Center dataset and result", key="rq_clear_shared_dataset"):
        for key in (
            "rq_imported_df", "rq_imported_source_sha256", "rq_imported_file_name",
            "rq_stats_df", "rq_test", "rq_test_signature", "rq_test_source_sha256",
        ):
            st.session_state.pop(key, None)
        st.session_state.pop("rq_stats_dataset_upload", None)
        st.rerun()

    uploaded_dataset = st.file_uploader(
        "Import an authorized research dataset (.csv or .xlsx)",
        type=["csv", "xlsx"],
        key="rq_stats_dataset_upload",
        help="Maximum 25 MB. Use only records you are permitted to process. Uploaded bytes remain in the current Streamlit session.",
    )
    if uploaded_dataset is not None:
        raw_dataset_bytes = uploaded_dataset.getvalue()
        import_hash = hashlib.sha256(raw_dataset_bytes).hexdigest()
        if st.session_state.get("rq_imported_source_sha256") != import_hash:
            try:
                loaded_frame, source_hash = load_research_dataset(uploaded_dataset.name, raw_dataset_bytes)
                st.session_state["rq_imported_df"] = loaded_frame.copy()
                st.session_state["rq_imported_source_sha256"] = source_hash
                st.session_state["rq_imported_file_name"] = uploaded_dataset.name
                st.session_state.pop("rq_stats_df", None)
                st.session_state.pop("rq_test", None)
                st.session_state.pop("rq_test_signature", None)
                st.session_state.pop("rq_test_source_sha256", None)
                st.success("Dataset imported to the Quality Center session.")
            except Exception as exc:
                # Never leave a previously imported table active after a different
                # file fails validation; that could make the user analyse stale data.
                for key in (
                    "rq_imported_df", "rq_imported_source_sha256", "rq_imported_file_name",
                    "rq_stats_df", "rq_test", "rq_test_signature", "rq_test_source_sha256",
                ):
                    st.session_state.pop(key, None)
                st.error(f"Dataset import failed safely and the prior table was cleared: {type(exc).__name__}: {exc}")

    imported_frame = st.session_state.get("rq_imported_df")
    if isinstance(imported_frame, pd.DataFrame) and not imported_frame.empty:
        default = imported_frame.copy()
        source_name = st.session_state.get("rq_imported_file_name") or "Imported dataset"
        st.success(f"Using imported dataset: {source_name}")
        st.caption(
            f"Source file SHA-256: {st.session_state.get('rq_imported_source_sha256')} · "
            "The source file is not persisted by this analysis helper."
        )
    else:
        default = pd.DataFrame({
            "Group":["A","A","A","B","B","B","C","C","C"],
            "Value":[10.2,10.0,10.4,11.1,11.3,10.9,12.0,11.8,12.2],
        })
        st.warning(
            "DEMONSTRATION DATA ONLY — these seeded values are illustrative and are not research evidence. "
            "Upload authorized observations or replace the table with verified data before citing a result."
        )

    df = st.data_editor(default, num_rows="dynamic", width="stretch", hide_index=True, key="rq_stats_df")
    data_attested = st.checkbox(
        "I checked this table's provenance and permission, and confirm these are the intended observations/simulation outputs for this analysis (not unreviewed demo values).",
        key="rq_stats_data_attestation",
    )
    if not data_attested:
        st.info("Confirm the table's provenance and permitted use before running or presenting a statistical result.")
    numeric_columns = [column for column in df.columns if pd.api.types.is_numeric_dtype(df[column])]
    if df.empty or not numeric_columns:
        st.error("The current table needs at least one numeric measurement column before a test can run.")
    else:
        test = st.selectbox(
            "Test",
            ["One-sample t-test","Independent two-sample t-test","Mann-Whitney U","One-way ANOVA"],
        )
        alpha = st.number_input("α", 0.001, 0.20, 0.05, 0.001)
        run_spec = {"test":test, "alpha":float(alpha), "data_provenance_owner_confirmed":bool(data_attested)}
        render_current_result = bool(data_attested)

        if test == "One-sample t-test":
            value_col = st.selectbox("Measurement", numeric_columns, key="rq_value_one")
            target = st.number_input("Reference mean", value=10.0, key="rq_expected_one")
            run_spec.update({"value_col":value_col, "expected":float(target)})
            if st.button("▶ Compute test", type="primary", key="rq_t1", disabled=not data_attested):
                try:
                    result = hypothesis_test(df, test, alpha, value_col=value_col, expected=[target])
                    st.session_state["rq_test"] = result
                    st.session_state["rq_test_signature"] = research_analysis_signature(df, run_spec)
                    st.session_state["rq_test_source_sha256"] = dataframe_fingerprint(df)
                except Exception as exc:
                    st.error(f"Statistical test failed safely: {exc}")
        else:
            value_col = st.selectbox("Measurement", numeric_columns, key="rq_val")
            group_col = st.selectbox("Group", list(df.columns), key="rq_group")
            groups = [str(value) for value in df[group_col].dropna().unique()]
            if len(groups) < 2:
                render_current_result = False
                st.warning("Choose a grouping column with at least two non-empty groups.")
            elif test == "One-way ANOVA":
                run_spec.update({"value_col":value_col, "group_col":group_col})
                if st.button("▶ Compute ANOVA", type="primary", key="rq_anova", disabled=not data_attested):
                    try:
                        result = hypothesis_test(df, test, alpha, value_col=value_col, group_col=group_col)
                        st.session_state["rq_test"] = result
                        st.session_state["rq_test_signature"] = research_analysis_signature(df, run_spec)
                        st.session_state["rq_test_source_sha256"] = dataframe_fingerprint(df)
                    except Exception as exc:
                        st.error(f"ANOVA failed safely: {exc}")
            else:
                g1,g2 = st.columns(2)
                ga = g1.selectbox("Group A", groups, key="rq_ga")
                gb = g2.selectbox("Group B", groups, index=min(1,len(groups)-1), key="rq_gb")
                run_spec.update({"value_col":value_col, "group_col":group_col, "group_a":ga, "group_b":gb})
                if st.button("▶ Compute comparison", type="primary", key="rq_comp", disabled=not data_attested):
                    try:
                        result = hypothesis_test(
                            df, test, alpha, value_col=value_col, group_col=group_col,
                            group_a=ga, group_b=gb,
                        )
                        st.session_state["rq_test"] = result
                        st.session_state["rq_test_signature"] = research_analysis_signature(df, run_spec)
                        st.session_state["rq_test_source_sha256"] = dataframe_fingerprint(df)
                    except Exception as exc:
                        st.error(f"Comparison failed safely: {exc}")

        result = st.session_state.get("rq_test")
        if result and render_current_result:
            current_signature = research_analysis_signature(df, run_spec)
            if st.session_state.get("rq_test_signature") != current_signature:
                st.warning(
                    "STALE RESULT — the dataset, edited table or test settings changed after this calculation. "
                    "Re-run the test before using or reporting the result."
                )
            else:
                r1,r2,r3,r4 = st.columns(4)
                r1.metric("Statistic", f"{result['statistic']:.4g}")
                r2.metric("p-value", f"{result['p_value']:.5g}")
                r3.metric("α", f"{result['alpha']:.3f}")
                r4.metric("Evidence", "SIGNAL" if result["significant_at_alpha"] else "NO SIGNAL")
                st.dataframe(pd.DataFrame([result]), width="stretch", hide_index=True)
                st.caption(
                    "Computed from the displayed table. Recheck test assumptions, effect size interpretation, multiple-testing policy, missingness and study design before reporting."
                )

with tabs[1]:
    st.subheader("Regression diagnostics + surrogate validation")
    rng = np.random.default_rng(2026)
    demo = pd.DataFrame({
        "X1":np.arange(1,31),
        "X2":np.linspace(5,35,30),
        "Response":20 + 2.2*np.arange(1,31) - .4*np.linspace(5,35,30) + rng.normal(0,2,30),
    })
    imported_for_regression = st.session_state.get("rq_imported_df")
    if isinstance(imported_for_regression, pd.DataFrame) and not imported_for_regression.empty:
        reg_default = imported_for_regression.copy()
        st.success("Using the authorized dataset imported in the Statistics tab.")
    else:
        reg_default = demo
        st.warning(
            "DEMONSTRATION DATA ONLY — this seeded regression table is synthetic. "
            "Import authorized observations in the Statistics tab before treating R², MAE or RMSE as research evidence."
        )
    reg = st.data_editor(reg_default, num_rows="dynamic", width="stretch", hide_index=True, key="rq_reg_df")
    regression_data_attested = st.checkbox(
        "I checked the regression table's provenance and permission and confirm it contains appropriate non-demo observations or simulation outputs.",
        key="rq_reg_data_attestation",
    )
    numeric_regression_columns = [
        column for column in reg.columns
        if pd.api.types.is_numeric_dtype(reg[column])
    ]
    if len(numeric_regression_columns) < 2:
        st.warning("Regression requires at least one numeric response and one numeric input feature.")
        target_col = None
        features = []
    else:
        target_col = st.selectbox("Response variable", numeric_regression_columns, key="rq_reg_target")
        candidate_features = [column for column in numeric_regression_columns if column != target_col]
        features = st.multiselect(
            "Input features",
            candidate_features,
            default=candidate_features,
            key="rq_reg_features",
        )
    degree = st.slider("Polynomial degree", 1, 3, 1)
    regression_spec = {
        "target":target_col, "features":features, "degree":int(degree),
        "data_provenance_owner_confirmed":bool(regression_data_attested),
    }
    if st.button("📈 Fit regression", type="primary", key="rq_reg", disabled=not features or target_col is None or not regression_data_attested):
        try:
            from research_quality import regression_analysis
            coef, metrics, residuals = regression_analysis(reg, target_col, features, degree)
            st.session_state.rq_reg = (coef, metrics, residuals)
            st.session_state.rq_reg_signature = research_analysis_signature(reg, regression_spec)
        except Exception as exc:
            st.error(f"Regression failed safely: {exc}")
    if st.session_state.get("rq_reg"):
        current_regression_signature = research_analysis_signature(reg, regression_spec)
        if st.session_state.get("rq_reg_signature") != current_regression_signature:
            st.warning("STALE REGRESSION — the table or model specification changed. Fit again before reporting these metrics.")
        else:
            coef, metrics, residuals = st.session_state.rq_reg
            x1,x2,x3 = st.columns(3)
            x1.metric("R²", f"{metrics['R2']:.3f}")
            x2.metric("MAE", f"{metrics['MAE']:.3f}")
            x3.metric("RMSE", f"{metrics['RMSE']:.3f}")
            c1,c2=st.columns(2)
            with c1:
                st.dataframe(coef, width="stretch", hide_index=True)
            with c2:
                st.plotly_chart(px.scatter(residuals, x="Predicted", y="Residual", trendline="ols", title="Residual diagnostics"), width="stretch")
    st.markdown("#### Surrogate hold-out validation")
    surrogate_spec = {
        "target":target_col, "features":features, "seed":2026, "model":"Random Forest",
        "data_provenance_owner_confirmed":bool(regression_data_attested),
    }
    if features and target_col and st.button(
        "🧠 Fit Random Forest surrogate", key="rq_surrogate", disabled=not regression_data_attested
    ):
        try:
            pred, surrogate_metrics = fit_surrogate(reg[features], reg[target_col], seed=2026)
            st.session_state.rq_surrogate=(pred,surrogate_metrics)
            st.session_state.rq_surrogate_signature = research_analysis_signature(reg, surrogate_spec)
        except Exception as exc:
            st.error(f"Surrogate fit failed safely: {exc}")
    if st.session_state.get("rq_surrogate"):
        current_surrogate_signature = research_analysis_signature(reg, surrogate_spec)
        if st.session_state.get("rq_surrogate_signature") != current_surrogate_signature:
            st.warning("STALE SURROGATE — the table or model specification changed. Refit before reporting hold-out metrics.")
        else:
            pred,metrics=st.session_state.rq_surrogate
            st.dataframe(pd.DataFrame([metrics]), width="stretch", hide_index=True)
            st.plotly_chart(px.scatter(pred,x="Observed",y="Predicted",trendline="ols",title="Observed vs predicted hold-out"),width="stretch")

with tabs[2]:
    st.subheader("Adversarial shock matrix")
    st.caption("Enter observed baseline values before generating scenarios. These starting values are illustrative only.")
    b1,b2,b3 = st.columns(3)
    base = {
        "Demand":b1.number_input("Baseline demand", min_value=0.0, value=1000.0, key="rq_shock_demand"),
        "Capacity":b2.number_input("Baseline capacity", min_value=0.0, value=1100.0, key="rq_shock_capacity"),
        "Cost":b3.number_input("Baseline cost", min_value=0.0, value=100.0, key="rq_shock_cost"),
    }
    shocks = [
        {"Demand":0.10},{"Demand":0.25},{"Capacity":-0.15},{"Cost":0.20},
        {"Demand":0.30,"Capacity":-0.20},{"Demand":-0.10,"Cost":-0.15},
    ]
    noise = st.slider("Random noise (%)",0.0,20.0,3.0,0.5)
    reps = st.slider("Replications per shock",50,1000,250,50)
    baseline_attested = st.checkbox(
        "I entered observed/authorized baseline values and checked their units and period.",
        key="rq_shock_baseline_attestation",
    )
    shock_spec = {"baseline":base,"shocks":shocks,"noise_pct":float(noise),"replications":int(reps),"seed":2026}
    shock_signature = hashlib.sha256(
        json.dumps(shock_spec,sort_keys=True,separators=(",",":"),default=str).encode("utf-8")
    ).hexdigest()
    if st.button(
        "🧪 Generate reproducible shock matrix",
        type="primary", key="rq_shock", disabled=not baseline_attested,
    ):
        out=shock_matrix(base,shocks,seed=2026,noise_pct=noise,replications=reps)
        st.session_state.rq_shocks=out
        st.session_state.rq_shocks_signature=shock_signature
    if st.session_state.get("rq_shocks") is not None:
        if st.session_state.get("rq_shocks_signature") != shock_signature:
            st.warning("STALE SCENARIO — the baseline, shock assumptions or replications changed. Regenerate before reporting this scenario.")
        else:
            out=st.session_state.rq_shocks
            st.dataframe(out.head(100),width="stretch",hide_index=True)
            summary=out.groupby("Scenario",as_index=False).agg({"Demand":"mean","Capacity":"mean","Cost":"mean"})
            st.plotly_chart(px.scatter(summary,x="Demand",y="Capacity",size="Cost",color="Scenario",title="Shock response surface"),width="stretch")

with tabs[3]:
    st.subheader("Cryptographic reproducibility")
    imported_for_manifest = st.session_state.get("rq_imported_df")
    active_dataset_hash = dataframe_fingerprint(imported_for_manifest) if isinstance(imported_for_manifest, pd.DataFrame) and not imported_for_manifest.empty else None
    payload = {
        "module":"Research Quality Center",
        "dataset_sha256":active_dataset_hash,
        "dataset_source":st.session_state.get("rq_imported_file_name") or ("no dataset imported" if active_dataset_hash is None else "session dataset"),
        "configuration":{"seed":2026,"mode":"evidence-first"},
    }
    manifest = reproducibility_manifest(payload,2026)
    st.json(manifest)
    st.success("✓ Current configuration fingerprint generated from canonical JSON.")
    if st.button("🔎 Verify fingerprint", key="rq_verify"):
        st.success("Verified" if verify_manifest(payload,manifest) else "Mismatch")
    st.download_button("📥 Download reproducibility manifest",json.dumps(manifest,indent=2).encode(),file_name="research_reproducibility_manifest.json",mime="application/json")

with tabs[4]:
    st.subheader("Static code safety + peer-review diagnostics")
    code = st.text_area("Paste research Python for static review", value="import numpy as np\nprint('analysis')\n", height=180)
    if st.button("🛡️ Audit code without executing it", type="primary", key="rq_code"):
        audit=audit_code(code); st.session_state.rq_audit=audit
    if st.session_state.get("rq_audit"):
        audit=st.session_state.rq_audit
        st.metric("Static safety", "PASS" if audit["safe_for_static_review"] else "REVIEW")
        st.dataframe(pd.DataFrame(audit["findings"]),width="stretch",hide_index=True)
        st.caption("The submitted code is parsed only; it is never executed by this page.")
    manuscript = st.text_area("Paste abstract/methods text for reviewer diagnostics", height=160)
    n = st.number_input("Sample size (optional)", min_value=0, value=0)
    if st.button("🔎 Run reviewer diagnostics", key="rq_review"):
        diag=peer_review_diagnostics(manuscript, n if n else None)
        st.dataframe(diag,width="stretch",hide_index=True)

with tabs[5]:
    st.subheader("Platform Excellence — all 60 capabilities")
    cat=pd.DataFrame(FEATURES_60,columns=["ID","Capability","Description","Status"])
    search=st.text_input("Search the capability map",key="rq_feature_search")
    if search.strip():
        q=search.lower()
        cat=cat[cat["Capability"].str.lower().str.contains(q,regex=False)|cat["Description"].str.lower().str.contains(q,regex=False)]
    st.dataframe(cat,width="stretch",hide_index=True)
    status_counts=pd.DataFrame(FEATURES_60,columns=["ID","Capability","Description","Status"]).groupby("Status").size().reset_index(name="Count")
    st.plotly_chart(px.pie(status_counts,names="Status",values="Count",hole=.55,title="Capability delivery status"),width="stretch")
    if st.button("🤖 Record Copilot awareness update",key="rq_copilot"):
        rid=log_copilot_action("Research Quality Center","Refresh research capability context",USER,True,"Approved",{"capabilities":len(FEATURES_60)})
        st.success(f"Copilot context ledger updated · {rid}")

st.divider()
st.caption("Research calculations are executed locally from the supplied table. Benchmark, journal, cloud, quantum, and live-IoT claims are not presented as verified unless a real connector or evidence source is attached.")
