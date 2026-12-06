"""IEOM 2027 undergraduate competition workbench.

Research evidence is user-supplied and must be verified by the student and supervisor.
This page never contacts competition organisers and does not confer software approval.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from shoir_tool_registry import require_tool_access, tier_allows_tool
from shoir_admin_access import is_shoir_admin_session
from workspace_persistence import durable_backend_configured, save_user_workspace
from shoir_ieom_research import (
    PROVENANCE_TYPES,
    build_dataset_evidence_bundle,
    build_dataset_manifest,
    build_supply_chain_template_bundle,
    find_duplicate_csv_headers,
    validate_supply_chain_dataset,
)
from shoir_ieom_project_store import (
    archive_project,
    create_project,
    duplicate_project,
    export_project_bundle,
    import_project_bundle,
    list_projects,
    restore_project_version,
    save_project_version,
    record_student_contribution,
    rename_project,
)
from shoir_ieom_competition import (
    analyze_inventory_movements,
    analyze_purchase_orders,
    analyze_stockout_events,
    assess_competition_readiness,
    build_poster_exports,
    build_simul8_companion_bundle,
    calculate_reorder_policy,
    optimize_multi_period_inventory,
    poster_readiness,
    validate_simul8_output_import,
)
from shoir_target_engines import simulate_discrete_event_process




def render_ieom_admin_workspace() -> None:
    
    USER = str(st.session_state.get("current_user") or "")
    TIER = str(st.session_state.get("user_tier") or "Starter")
    
    # This competition-specific workspace is an internal owner/admin facility,
    # not a customer-facing subscription feature. Match the same canonical
    # administrator identity + role rule used by app.py; fail closed otherwise.
    if not is_shoir_admin_session(st.session_state):
        st.error("Restricted workspace. The IEOM competition research area is available only to the authorised Shoir-IE administrator.")
        st.stop()
    
    if "ieom_project_record" not in st.session_state:
        st.session_state["ieom_project_record"] = {}
    
    # Research project state is stored inside the user's existing, isolated
    # workspace snapshot. Each record has content snapshots and content hashes.
    stored_projects = st.session_state.get("ieom_research_projects")
    if not isinstance(stored_projects, dict):
        stored_projects = {}
    legacy_record = dict(st.session_state.get("ieom_project_record") or {})
    active_project_id = str(st.session_state.get("ieom_active_project_id") or "")
    if not list_projects(stored_projects, USER, include_archived=False):
        title = str(legacy_record.get("title") or "IEOM research project").strip() or "IEOM research project"
        stored_projects, active_project_id = create_project(
            stored_projects, owner=USER, title=title, content=legacy_record
        )
        st.session_state["ieom_research_projects"] = stored_projects
        st.session_state["ieom_active_project_id"] = active_project_id
    else:
        active_ids = list_projects(stored_projects, USER, include_archived=False)
        if active_project_id not in active_ids:
            active_project_id = active_ids[0]
            st.session_state["ieom_active_project_id"] = active_project_id
        active_record = stored_projects[active_project_id]
        st.session_state["ieom_project_record"] = dict(active_record.get("content") or {})
    
    st.markdown(
        """
        <style>
        .ieom-hero{padding:24px 26px;border:1px solid #e7d8cf;border-left:6px solid #a62432;border-radius:16px;background:#fffdf9;margin-bottom:18px}
        .ieom-kicker{font-size:11px;font-weight:800;letter-spacing:.11em;text-transform:uppercase;color:#a62432}
        .ieom-hero h1{font-size:30px;color:#292522;margin:5px 0}
        .ieom-hero p{color:#655b55;margin:0;max-width:1080px}
        .ieom-note{padding:12px 14px;border:1px solid #e8d9cc;border-radius:12px;background:#fbf7f1}
        </style>
        <div class="ieom-hero">
          <div class="ieom-kicker">Undergraduate research · IEOM Malaysia 2027</div>
          <h1>SHOIR-IE Competition Workbench</h1>
          <p>Research design and evidence → university supply-chain analysis → planning experiments → simulation compliance → academic poster. Computed outputs remain separate from real-world validation and competition approval.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    
    st.warning(
        "Research integrity: synthetic or simulated records are useful for software testing and preparation, "
        "but they are not real university/industry observations. This workspace does not invent findings, "
        "authenticate uploaded sources, prove authorship, or guarantee competition eligibility."
    )
    
    # A manager action saves through the existing durable workspace when configured.
    # Without a managed backend, export/import remains available and the UI says so.
    def _persist_project_manager_change(message: str) -> None:
        if durable_backend_configured():
            saved = save_user_workspace(USER, st.session_state)
            st.session_state["_workspace_ieom_notice"] = (
                f"{message} Saved to the configured managed workspace."
                if saved else
                f"{message} WARNING: managed save was not confirmed; export a JSON backup."
            )
        else:
            st.session_state["_workspace_ieom_notice"] = (
                f"{message} This session has no managed cloud persistence; export the project JSON before leaving."
            )
    
    notice = st.session_state.pop("_workspace_ieom_notice", "")
    if notice:
        if "WARNING" in notice:
            st.error(notice)
        elif "no managed cloud persistence" in notice:
            st.warning(notice)
        else:
            st.success(notice)
    
    with st.expander("Research project manager · projects, versions and backups", expanded=False):
        stored_projects = st.session_state.get("ieom_research_projects") or {}
        active_ids = list_projects(stored_projects, USER, include_archived=False)
        active_project_id = str(st.session_state.get("ieom_active_project_id") or "")
        selected_project_id = st.selectbox(
            "Active research project",
            options=active_ids,
            index=active_ids.index(active_project_id) if active_project_id in active_ids else 0,
            format_func=lambda pid: str(stored_projects[pid].get("title") or "Untitled research project"),
        )
        if selected_project_id != active_project_id:
            st.session_state["ieom_active_project_id"] = selected_project_id
            st.session_state["ieom_project_record"] = dict(stored_projects[selected_project_id].get("content") or {})
            active_project_id = selected_project_id
    
        selected_record = stored_projects.get(active_project_id) or {}
        rename_value = st.text_input(
            "Rename active project",
            value=str(selected_record.get("title") or "IEOM research project"),
            key=f"ieom_rename_project_title_{active_project_id}",
        )
        if st.button("Save project name", key=f"ieom_rename_project_button_{active_project_id}"):
            try:
                stored_projects = rename_project(
                    stored_projects, active_project_id, owner=USER, title=rename_value
                )
                st.session_state["ieom_research_projects"] = stored_projects
                _persist_project_manager_change("Research project name updated.")
                st.rerun()
            except Exception as exc:
                st.error(f"Project name could not be updated: {exc}")
    
        new_project_title = st.text_input("New project title", value="IEOM research project", key="ieom_new_project_title")
        action_cols = st.columns(3)
        if action_cols[0].button("Create project", key="ieom_create_project_button"):
            stored_projects, new_id = create_project(stored_projects, owner=USER, title=new_project_title)
            st.session_state["ieom_research_projects"] = stored_projects
            st.session_state["ieom_active_project_id"] = new_id
            st.session_state["ieom_project_record"] = {}
            _persist_project_manager_change("New research project created.")
            st.rerun()
        if action_cols[1].button("Duplicate current", key="ieom_duplicate_project_button"):
            stored_projects, new_id = duplicate_project(stored_projects, active_project_id, owner=USER)
            st.session_state["ieom_research_projects"] = stored_projects
            st.session_state["ieom_active_project_id"] = new_id
            st.session_state["ieom_project_record"] = dict(stored_projects[new_id].get("content") or {})
            _persist_project_manager_change("Research project duplicated with its current record.")
            st.rerun()
        if action_cols[2].button("Archive current", key="ieom_archive_project_button"):
            stored_projects = archive_project(stored_projects, active_project_id, owner=USER, archived=True)
            st.session_state["ieom_research_projects"] = stored_projects
            remaining_ids = list_projects(stored_projects, USER, include_archived=False)
            if not remaining_ids:
                stored_projects, new_id = create_project(stored_projects, owner=USER, title="IEOM research project")
                st.session_state["ieom_research_projects"] = stored_projects
                st.session_state["ieom_active_project_id"] = new_id
                st.session_state["ieom_project_record"] = {}
            else:
                st.session_state["ieom_active_project_id"] = remaining_ids[0]
                st.session_state["ieom_project_record"] = dict(stored_projects[remaining_ids[0]].get("content") or {})
            _persist_project_manager_change("Research project archived.")
            st.rerun()
    
        current = stored_projects.get(active_project_id) or {}
        versions = current.get("versions") or []
        if versions:
            version_numbers = [int(item.get("version", 0)) for item in versions]
            selected_version = st.selectbox(
                "Saved versions",
                options=version_numbers,
                index=len(version_numbers) - 1,
                format_func=lambda number: (
                    f"Version {number} · " +
                    str(next((item.get("created_at_utc", "") for item in versions if int(item.get("version", 0)) == number), ""))[:19]
                ),
            )
            if st.button("Restore selected version as a new version", key="ieom_restore_version_button"):
                stored_projects = restore_project_version(
                    stored_projects, active_project_id, owner=USER, version_number=selected_version
                )
                st.session_state["ieom_research_projects"] = stored_projects
                st.session_state["ieom_project_record"] = dict(stored_projects[active_project_id].get("content") or {})
                _persist_project_manager_change(f"Version {selected_version} restored as a new version.")
                st.rerun()
    
        st.download_button(
            "Export selected project (JSON backup)",
            data=export_project_bundle(current, owner=USER),
            file_name=re.sub(r"[^A-Za-z0-9_-]+", "_", str(current.get("title") or "ieom_research_project")).strip("_")[:60] + ".json",
            mime="application/json",
            key="download_ieom_project_export",
        )
        restore_upload = st.file_uploader(
            "Restore a project JSON backup",
            type=["json"],
            key="uploaded_ieom_project_restore",
            help="Imports a checksum-verified export as a new project owned by the signed-in account.",
        )
        if st.button("Import project backup", disabled=restore_upload is None, key="ieom_import_project_button"):
            try:
                stored_projects, imported_id = import_project_bundle(restore_upload.getvalue(), owner=USER)
                st.session_state["ieom_research_projects"] = stored_projects
                st.session_state["ieom_active_project_id"] = imported_id
                st.session_state["ieom_project_record"] = dict(stored_projects[imported_id].get("content") or {})
                _persist_project_manager_change("Project backup imported and its version history preserved.")
                st.rerun()
            except Exception as exc:
                st.error(f"Project backup could not be imported: {exc}")
    
        archived_ids = [
            pid for pid, item in stored_projects.items()
            if str(item.get("owner_lc") or "").casefold() == USER.casefold() and bool(item.get("archived"))
        ]
        if archived_ids:
            archived_id = st.selectbox(
                "Archived projects",
                options=archived_ids,
                format_func=lambda pid: str(stored_projects[pid].get("title") or "Archived project"),
            )
            if st.button("Restore archived project", key="ieom_unarchive_project_button"):
                stored_projects = archive_project(stored_projects, archived_id, owner=USER, archived=False)
                st.session_state["ieom_research_projects"] = stored_projects
                st.session_state["ieom_active_project_id"] = archived_id
                st.session_state["ieom_project_record"] = dict(stored_projects[archived_id].get("content") or {})
                _persist_project_manager_change("Archived research project restored.")
                st.rerun()
    
        st.markdown("**Student contribution log**")
        with st.form("ieom_student_contribution_form"):
            contribution_type = st.selectbox(
                "Contribution type",
                ["RESEARCH_DECISION", "DATA_ANALYSIS", "EXPERIMENT", "WRITING", "LITERATURE_REVIEW", "VALIDATION", "SUPERVISOR_DISCUSSION"],
            )
            contribution_description = st.text_area(
                "What did you personally do or decide?",
                placeholder="Record your actual research decision, analysis, experiment, writing or review activity.",
                max_chars=4000,
            )
            contribution_references = st.text_input(
                "Optional evidence references (comma-separated file names, run IDs or notes)"
            )
            contribution_saved = st.form_submit_button("Record student contribution")
        if contribution_saved:
            try:
                stored_projects = record_student_contribution(
                    stored_projects,
                    active_project_id,
                    owner=USER,
                    contribution_type=contribution_type,
                    description=contribution_description,
                    source_references=[item.strip() for item in contribution_references.split(",") if item.strip()],
                )
                st.session_state["ieom_research_projects"] = stored_projects
                if durable_backend_configured():
                    if save_user_workspace(USER, st.session_state):
                        st.success("Contribution entry saved to the configured managed workspace.")
                    else:
                        st.error("Contribution entry is in this session, but the managed save was not confirmed. Export a backup.")
                else:
                    st.warning("Contribution entry is session-only until a managed backend is configured. Export the project JSON before leaving.")
            except Exception as exc:
                st.error(f"Contribution entry could not be recorded: {exc}")
    
        current_log = (stored_projects.get(active_project_id) or {}).get("contribution_log") or []
        if current_log:
            st.caption("Recent contribution entries · user-recorded, not independently verified")
            st.dataframe(
                pd.DataFrame(current_log[-10:][::-1]),
                use_container_width=True,
                hide_index=True,
            )
        st.caption("Version history stores research-record content and checksums in the existing user workspace. The contribution log is a student-entered activity record, not proof of authorship. Raw uploaded CSV bytes are not retained by this project manager; preserve source exports in your evidence backups.")
    
    project = dict(st.session_state.get("ieom_project_record") or {})
    tabs = st.tabs([
        "1 · Research priorities",
        "2 · University data & analysis",
        "3 · Multi-period planning",
        "4 · Simulation competition",
        "5 · Poster builder",
    ])
    
    # ---------------------------------------------------------------------------
    # 1. Undergraduate research and paper foundation
    # ---------------------------------------------------------------------------
    with tabs[0]:
        st.subheader("Daikin Undergraduate Research + Siemens Undergraduate Paper")
        st.caption(
            "Build one coherent student-led research record. A completeness check is not a scientific "
            "quality score and does not certify that the competition requirements have been met."
        )
    
        def val(key: str, default: str = "") -> str:
            return str(project.get(key, default) or "")
    
        with st.form("ieom_research_record_form"):
            c1, c2 = st.columns(2)
            with c1:
                research_title = st.text_input("Research title", value=val("title"))
                research_area = st.text_input("Research area", value=val("research_area", "Inventory and supply-chain planning"))
                authors_affiliation = st.text_input("Authors and affiliation", value=val("authors_affiliation"))
                background = st.text_area("Background and motivation", value=val("background"), height=100)
                problem = st.text_area("Problem statement", value=val("problem_statement"), height=100)
                research_question = st.text_area("Research question", value=val("research_question"), height=80)
                objectives = st.text_area("Measurable objectives", value=val("objectives"), height=90)
                hypotheses = st.text_area("Hypotheses (where appropriate)", value=val("hypotheses"), height=70)
                literature = st.text_area(
                    "Literature records (one verified reference per line; include DOI or stable URL)",
                    value=val("literature"),
                    height=130,
                )
            with c2:
                methodology = st.text_area("Methodology and justification", value=val("methodology"), height=120)
                mathematical_detail = st.text_area("Mathematical formulation / method specification", value=val("mathematical_or_method_detail"), height=120)
                statistical_analysis = st.text_area("Statistical analysis and interpretation", value=val("statistical_analysis"), height=100)
                baseline_analysis = st.text_area("Baseline supply-chain / process analysis", value=val("baseline_analysis"), height=90)
                proposed_policy = st.text_area("Proposed policy, optimisation or intervention", value=val("proposed_policy_or_optimisation"), height=90)
                results_summary = st.text_area("Quantitative findings (never enter invented results)", value=val("results_summary"), height=120)
                validation_evidence = st.text_area("Verification / validation evidence", value=val("validation_evidence"), height=100)
                limitations = st.text_area("Limitations and boundary conditions", value=val("limitations"), height=80)
                conclusion = st.text_area("Conclusion", value=val("conclusion"), height=70)
    
            st.markdown("**Dataset, permissions and student contribution**")
            d1, d2 = st.columns(2)
            with d1:
                data_provenance = st.selectbox(
                    "Current dataset provenance",
                    options=["NONE", *PROVENANCE_TYPES],
                    index=(["NONE", *PROVENANCE_TYPES].index(val("data_provenance", "NONE").upper())
                           if val("data_provenance", "NONE").upper() in ["NONE", *PROVENANCE_TYPES] else 0),
                )
                data_source = st.text_input("Data source / record system", value=val("data_source"))
                data_collection_period = st.text_input("Observation period", value=val("data_collection_period"))
                collection_method = st.text_input("Collection method", value=val("collection_method"))
                permission_reference = st.text_input("Institution/data-owner permission reference", value=val("permission_reference"))
                permission_attested = st.checkbox(
                    "I confirm the relevant institution/data owner permitted this use and restricted information was screened.",
                    value=bool(project.get("permission_attested", False)),
                )
            with d2:
                student_first_author = st.checkbox(
                    "Student researcher is the first author (student declaration)",
                    value=bool(project.get("student_first_author", False)),
                )
                student_primary = st.checkbox(
                    "Student is the primary contributor/researcher (student declaration)",
                    value=bool(project.get("student_primary_researcher", False)),
                )
                full_paper = st.checkbox(
                    "Complete technical paper has been authored and reviewed",
                    value=bool(project.get("full_paper_complete", False)),
                )
                validation_completed = st.checkbox(
                    "Independent model/result validation has been completed and documented",
                    value=bool(project.get("validation_completed", False)),
                )
                st.caption("These are user declarations. SHOIR-IE cannot independently verify authorship, permissions or scientific validity.")
                dataset_name = st.text_input("Dataset name", value=val("dataset_name"))
                data_owner = st.text_input("Data owner / responsible unit", value=val("data_owner"))
    
            submitted = st.form_submit_button("Save research record and assess gaps", type="primary", use_container_width=True)
    
        if submitted:
            st.session_state["ieom_project_record"] = {
                "title": research_title.strip(),
                "research_area": research_area.strip(),
                "authors_affiliation": authors_affiliation.strip(),
                "background": background.strip(),
                "problem_statement": problem.strip(),
                "research_question": research_question.strip(),
                "objectives": objectives.strip(),
                "hypotheses": hypotheses.strip(),
                "literature": literature.strip(),
                "methodology": methodology.strip(),
                "mathematical_or_method_detail": mathematical_detail.strip(),
                "statistical_analysis": statistical_analysis.strip(),
                "baseline_analysis": baseline_analysis.strip(),
                "proposed_policy_or_optimisation": proposed_policy.strip(),
                "results_summary": results_summary.strip(),
                "validation_evidence": validation_evidence.strip(),
                "validation_completed": bool(validation_completed),
                "limitations": limitations.strip(),
                "conclusion": conclusion.strip(),
                "data_provenance": data_provenance,
                "data_source": data_source.strip(),
                "data_collection_period": data_collection_period.strip(),
                "collection_method": collection_method.strip(),
                "permission_reference": permission_reference.strip(),
                "permission_attested": bool(permission_attested),
                "dataset_name": dataset_name.strip(),
                "data_owner": data_owner.strip(),
                "student_first_author": bool(student_first_author),
                "student_primary_researcher": bool(student_primary),
                "full_paper_complete": bool(full_paper),
                "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            project = dict(st.session_state["ieom_project_record"])
            stored_projects = save_project_version(
                st.session_state.get("ieom_research_projects") or {},
                str(st.session_state.get("ieom_active_project_id") or ""),
                owner=USER,
                content=project,
                message="Saved research record from the competition workbench",
            )
            st.session_state["ieom_research_projects"] = stored_projects
            if durable_backend_configured():
                saved = save_user_workspace(USER, st.session_state)
                if saved:
                    st.success("Research record saved through the configured managed workspace.")
                else:
                    st.error("Managed workspace save was not confirmed. Download the JSON record as a backup.")
            else:
                st.info("No managed cloud persistence is configured for this session. The record is held in this session; download the JSON backup before leaving.")
    
        project = dict(st.session_state.get("ieom_project_record") or {})
        if project:
            report = assess_competition_readiness(project)
            st.markdown("### Competition gap assessment")
            status_rows = [
                {"Priority": "Daikin Applied Undergraduate Research", "Status": report["daikin"]["status"], "Remaining gaps": len(report["daikin"]["gaps"])},
                {"Priority": "Siemens Undergraduate Student Paper", "Status": report["siemens"]["status"], "Remaining gaps": len(report["siemens"]["gaps"])},
                {"Priority": "Supply Chain and Logistics", "Status": report["supply_chain"]["status"], "Remaining gaps": len(report["supply_chain"]["gaps"])},
                {"Priority": "Poster", "Status": report["poster"]["status"], "Remaining gaps": len(report["poster"]["gaps"])},
                {"Priority": "Simulation", "Status": report["simulation"]["competition_software_status"], "Remaining gaps": "External software rule"},
            ]
            st.dataframe(pd.DataFrame(status_rows), hide_index=True, use_container_width=True)
            with st.expander("Show exact gaps by priority", expanded=True):
                for key, label in [
                    ("daikin", "Daikin research"),
                    ("siemens", "Siemens paper"),
                    ("supply_chain", "Supply Chain and Logistics"),
                    ("poster", "Poster"),
                ]:
                    st.markdown(f"**{label}**")
                    gaps = report[key]["gaps"]
                    if gaps:
                        for gap in gaps:
                            st.write("- " + gap)
                    else:
                        st.success("Completeness fields are present; supervisor and evidence review still required.")
            st.download_button(
                "Download research record and gap report (JSON)",
                data=json.dumps({"project": project, "readiness_report": report}, indent=2, ensure_ascii=False, default=str).encode("utf-8"),
                file_name="shoir_ieom_2027_research_record.json",
                mime="application/json",
                key="ieom_research_record_json",
            )
            st.caption("Status is a completeness assessment only. A selected REAL provenance label and permission reference remain user-supplied and are not authenticated by the application.")
        else:
            st.info("Start by recording the actual research problem, objectives, literature, methodology and evidence source. Empty fields are intentional; do not fill them with invented content.")
    
        st.markdown("**Published key deadlines checked 4 December 2026**")
        st.write("30 December 2026 — general paper/abstract and Supply Chain submission. 15 March 2027 — final revised paper/abstract. 23–25 March 2027 — conference.")
        st.caption("Daikin and Siemens first-author/student-primary-contributor conditions must be checked against the official competition rules before submission.")
    
    # ---------------------------------------------------------------------------
    # 2. University data and operational analysis
    # ---------------------------------------------------------------------------
    with tabs[1]:
        st.subheader("University inventory, procurement and stockout case data")
        st.markdown(
            "Import a CSV after receiving university/data-owner permission. This page analyses the current upload in memory and prepares a byte-preserving evidence bundle. "
            "It does not certify the source or store the uploaded records in the research database."
        )
        st.download_button(
            "Download blank collection templates + labelled synthetic example",
            data=build_supply_chain_template_bundle(),
            file_name="shoir_ieom_2027_university_data_templates.zip",
            mime="application/zip",
            key="ieom_page_templates",
        )
        kind = st.selectbox(
            "Dataset type",
            options=["inventory_movements", "purchase_orders", "stockout_events"],
            format_func=lambda x: {"inventory_movements":"Inventory movements","purchase_orders":"Purchase orders","stockout_events":"Stockout / backorder events"}[x],
            key="ieom_analysis_dataset_type",
        )
        upload = st.file_uploader("Upload the approved CSV extract", type=["csv"], key="ieom_analysis_upload")
        meta1, meta2 = st.columns(2)
        with meta1:
            ds_name = st.text_input("Dataset name", value=str(project.get("dataset_name") or ""), key="ieom_analysis_name")
            ds_description = st.text_input("Dataset description", value="University operations dataset; describe exact scope", key="ieom_analysis_description")
            ds_source = st.text_input("Source system / record owner", value=str(project.get("data_source") or ""), key="ieom_analysis_source")
            ds_owner = st.text_input("Data owner / responsible unit", value=str(project.get("data_owner") or ""), key="ieom_analysis_owner")
        with meta2:
            ds_period = st.text_input("Observation period", value=str(project.get("data_collection_period") or ""), key="ieom_analysis_period")
            ds_method = st.text_input("Collection method", value=str(project.get("collection_method") or ""), key="ieom_analysis_method")
            ds_version = st.text_input("Dataset version", value="1.0", key="ieom_analysis_version")
            ds_confidentiality = st.selectbox("Confidentiality", ["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED"], index=1, key="ieom_analysis_confidentiality")
        provenance_options = ["IMPORTED", *PROVENANCE_TYPES]
        selected_provenance = st.selectbox(
            "Provenance label for this uploaded dataset",
            options=list(dict.fromkeys(provenance_options)),
            index=0,
            key="ieom_analysis_provenance",
            help="IMPORTED describes ingestion into SHOIR-IE; it does not prove that the underlying records are real observations.",
        )
        permission_reference = st.text_input(
            "Permission reference / approval record ID (required for REAL data)",
            value=str(project.get("permission_reference") or ""),
            key="ieom_analysis_permission_ref",
        )
        permission_confirm = st.checkbox(
            "I confirm permission and screening for personal/restricted information (required for REAL data)",
            value=bool(project.get("permission_attested", False)),
            key="ieom_analysis_permission_confirm",
        )
    
        if upload is not None:
            source_bytes = upload.getvalue()
            source_hash = hashlib.sha256(source_bytes).hexdigest()
            try:
                source_frame = pd.read_csv(io.BytesIO(source_bytes), dtype=str)
            except Exception as exc:
                source_frame = None
                st.error(f"CSV could not be read safely: {exc}")
            if source_frame is not None:
                st.caption(f"{upload.name} · {len(source_frame):,} rows · {len(source_frame.columns):,} columns · SHA-256 {source_hash[:16]}…")
                st.dataframe(source_frame.head(25), use_container_width=True, hide_index=True)
                try:
                    quality = validate_supply_chain_dataset(source_frame, kind)
                    duplicate_headers = find_duplicate_csv_headers(source_bytes)
                    if duplicate_headers:
                        quality["status"] = "BLOCKED"
                        quality["errors"] = list(quality.get("errors", [])) + ["Duplicate raw CSV header(s): " + ", ".join(duplicate_headers)]
                    if quality["status"] == "IMPORT_READY":
                        st.success("Template structure and deterministic data-quality checks passed. This is not source authentication or scientific validation.")
                    elif quality["status"] == "REVIEW":
                        st.warning("Review the quality warnings before using the analysis.")
                    else:
                        st.error("Blocking data-quality issues were detected.")
                    st.json({
                        "status": quality["status"],
                        "required_columns_missing": quality.get("required_columns_missing"),
                        "duplicate_key_rows": quality.get("duplicate_key_rows"),
                        "invalid_dates_by_column": quality.get("invalid_dates_by_column"),
                        "invalid_numeric_by_column": quality.get("invalid_numeric_by_column"),
                        "negative_values_by_column": quality.get("negative_values_by_column"),
                        "unit_mismatch": quality.get("items_with_unit_mismatch"),
                        "warnings": quality.get("warnings"),
                        "errors": quality.get("errors"),
                        "interpretation": quality.get("interpretation"),
                    })
                    real_blocked = selected_provenance == "REAL" and (not permission_confirm or not permission_reference.strip())
                    if real_blocked:
                        st.warning("REAL-data analysis and evidence export are disabled until permission is attested and a reference is recorded.")
                    run_analysis = st.button(
                        "Run operational analysis + build evidence package",
                        type="primary",
                        disabled=(quality["status"] == "BLOCKED" or real_blocked),
                        key="ieom_run_data_analysis",
                    )
                    if run_analysis:
                        try:
                            clean_for_analysis = source_frame.copy()
                            if kind == "inventory_movements":
                                result = analyze_inventory_movements(clean_for_analysis)
                            elif kind == "purchase_orders":
                                result = analyze_purchase_orders(clean_for_analysis)
                            else:
                                result = analyze_stockout_events(clean_for_analysis)
                            manifest = build_dataset_manifest(
                                source_frame,
                                dataset_name=ds_name or upload.name,
                                description=ds_description or "User-supplied operational dataset",
                                source=ds_source,
                                provenance=selected_provenance,
                                owner=ds_owner,
                                observation_period=ds_period,
                                source_file_name=upload.name,
                                source_bytes=source_bytes,
                                dataset_version=ds_version,
                                confidentiality=ds_confidentiality,
                                permission_reference=permission_reference,
                                collection_method=ds_method,
                            )
                            bundle = build_dataset_evidence_bundle(
                                source_bytes=source_bytes,
                                source_file_name=upload.name,
                                manifest=manifest,
                                quality_report=quality,
                            )
                            st.session_state["ieom_analysis_result"] = {
                                "source_hash": source_hash,
                                "dataset_type": kind,
                                "result": result,
                                "manifest": manifest,
                                "bundle": bundle,
                            }
                        except Exception as exc:
                            st.error(f"Analysis/evidence preparation stopped safely: {exc}")
    
                    saved_analysis = st.session_state.get("ieom_analysis_result")
                    if saved_analysis and saved_analysis.get("source_hash") == source_hash and saved_analysis.get("dataset_type") == kind:
                        result = saved_analysis["result"]
                        st.markdown("### Computed operational evidence")
                        for key, value in result.items():
                            if isinstance(value, pd.DataFrame):
                                st.markdown(f"**{key.replace('_',' ').title()}**")
                                st.dataframe(value, use_container_width=True, hide_index=True)
                            elif isinstance(value, dict):
                                st.markdown(f"**{key.replace('_',' ').title()}**")
                                st.json(value)
                            elif isinstance(value, list):
                                st.markdown(f"**{key.replace('_',' ').title()}**")
                                st.write(value)
                            else:
                                st.write(f"**{key.replace('_',' ').title()}:** {value}")
                        st.download_button(
                            "Download original CSV + provenance + quality + analysis evidence",
                            data=saved_analysis["bundle"],
                            file_name="shoir_ieom_university_case_evidence.zip",
                            mime="application/zip",
                            key="ieom_analysis_evidence_download",
                        )
                        st.download_button(
                            "Download computed analysis table(s) (JSON)",
                            data=json.dumps({
                                "dataset_type": kind,
                                "source_sha256": source_hash,
                                "summary": {
                                    k: (v.to_dict(orient="records") if isinstance(v, pd.DataFrame) else v)
                                    for k, v in result.items()
                                    if k not in {"movements_with_balances", "item_location_summary", "purchase_orders", "supplier_summary", "events"}
                                },
                                "manifest": saved_analysis["manifest"],
                            }, indent=2, ensure_ascii=False, default=str).encode("utf-8"),
                            file_name="shoir_ieom_analysis_summary.json",
                            mime="application/json",
                            key="ieom_analysis_summary_download",
                        )
                except Exception as exc:
                    st.error(f"Quality checks could not be completed: {exc}")
        else:
            st.info("Upload an approved CSV to run quality checks and calculate a baseline. Synthetic examples are for testing only.")
    
    # ---------------------------------------------------------------------------
    # 3. Multi-period inventory replenishment planning
    # ---------------------------------------------------------------------------
    with tabs[2]:
        st.subheader("Multi-period replenishment MILP")
        st.caption(
            "A new deterministic single-SKU, single-location lot-sizing model. It extends basic EOQ and the existing single-period T060 transportation allocator, "
            "but it is not a multi-echelon / multi-supplier network optimiser."
        )
        if not tier_allows_tool(TIER, "T060"):
            st.warning("This optimisation action requires the existing T060 Enterprise entitlement. No subscription restriction is bypassed.")
        with st.form("ieom_multiperiod_form"):
            c1, c2 = st.columns(2)
            with c1:
                demand_text = st.text_input("Demand by period (comma-separated)", "5, 5, 5")
                initial_stock = st.number_input("Opening inventory (units)", min_value=0.0, value=5.0, step=1.0)
                lead_periods = st.number_input("Supplier lead time (periods)", min_value=0, max_value=100, value=1, step=1)
                capacity_text = st.text_input("Supplier capacity per period (single value or comma list)", "10")
                budget_text = st.text_input("Total purchase budget (optional; blank = no budget)", "")
            with c2:
                purchase_cost = st.text_input("Purchase cost per unit (single value or comma list)", "2")
                holding_cost = st.text_input("Holding cost per unit per period", "1")
                shortage_cost = st.text_input("Backorder penalty per unit per period", "100")
                minimum_order = st.number_input("Minimum order quantity (MOQ)", min_value=0.0, value=5.0, step=1.0)
                order_pack = st.number_input("Order multiple / pack size", min_value=0.001, value=5.0, step=1.0)
                allow_backorders = st.checkbox("Allow backorders", value=False)
            time_limit = st.number_input("Solver time limit (seconds)", min_value=0.1, max_value=120.0, value=10.0, step=1.0)
            run_inventory_milp = st.form_submit_button("Optimise replenishment plan", type="primary", disabled=not tier_allows_tool(TIER, "T060"))
    
        if run_inventory_milp:
            try:
                require_tool_access(TIER, "T060")
                parse_vector = lambda text: [float(v.strip()) for v in str(text).split(",") if v.strip()]
                demand_values = parse_vector(demand_text)
                cost_values = parse_vector(purchase_cost)
                holding_values = parse_vector(holding_cost)
                shortage_values = parse_vector(shortage_cost)
                capacity_values = parse_vector(capacity_text)
                def scalar_or_vector(values):
                    return values[0] if len(values) == 1 else values
                budget = None if not budget_text.strip() else float(budget_text)
                result = optimize_multi_period_inventory(
                    demand_values,
                    initial_inventory=initial_stock,
                    purchase_cost_per_unit=scalar_or_vector(cost_values),
                    holding_cost_per_unit_period=scalar_or_vector(holding_values),
                    shortage_cost_per_unit_period=scalar_or_vector(shortage_values),
                    supplier_capacity_per_period=scalar_or_vector(capacity_values),
                    lead_time_periods=int(lead_periods),
                    minimum_order_quantity=minimum_order,
                    order_multiple=order_pack,
                    total_budget=budget,
                    allow_backorders=allow_backorders,
                    time_limit_seconds=time_limit,
                )
                st.session_state["ieom_multi_period_plan"] = result
            except PermissionError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Planning model rejected the inputs or failed safely: {exc}")
    
        plan_result = st.session_state.get("ieom_multi_period_plan")
        if plan_result:
            st.markdown("### Solver result")
            st.metric("Solver status", plan_result["solver_status"])
            if plan_result.get("plan") is not None:
                a, b, c, d = st.columns(4)
                a.metric("Total order quantity", f"{plan_result['orders_total']:,.2f}")
                b.metric("Purchase cost", f"{plan_result['purchase_cost']:,.2f}")
                c.metric("Holding cost", f"{plan_result['holding_cost']:,.2f}")
                d.metric("Backorder at horizon end", f"{plan_result['ending_backorder']:,.2f}")
                st.dataframe(plan_result["plan"], use_container_width=True, hide_index=True)
                st.caption(
                    f"Reported objective: {plan_result['objective_cost']:,.2f} · "
                    f"Optimality proven: {plan_result['optimality_proven']} · "
                    f"Max constraint residual: {plan_result['max_constraint_violation']:.2g} · "
                    f"Max bound residual: {plan_result['max_variable_bound_violation']:.2g}"
                )
                st.download_button(
                    "Download replenishment plan CSV",
                    data=plan_result["plan"].to_csv(index=False).encode("utf-8"),
                    file_name="shoir_ieom_multiperiod_inventory_plan.csv",
                    mime="text/csv",
                    key="ieom_plan_download",
                )
            else:
                st.error(f"No feasible plan returned: {plan_result['solver_message']}")
            with st.expander("Method and model limitations"):
                st.write(plan_result.get("method"))
                st.write(plan_result.get("limitations"))
            st.warning("A mathematical plan is not a purchase order. Confirm supplier terms, demand, inventory records, budget and approval before any operational decision.")
    
        st.markdown("#### Reorder point with demand and lead-time uncertainty")
        with st.form("ieom_rop_form"):
            r1, r2, r3 = st.columns(3)
            mu_d = r1.number_input("Mean daily demand", min_value=0.0, value=10.0, key="ieom_rop_mu")
            sd_d = r2.number_input("Daily demand standard deviation", min_value=0.0, value=2.0, key="ieom_rop_sd")
            mu_l = r3.number_input("Mean lead time (days)", min_value=0.001, value=5.0, key="ieom_rop_l")
            r4, r5, r6 = st.columns(3)
            sd_l = r4.number_input("Lead-time standard deviation (days)", min_value=0.0, value=1.0, key="ieom_rop_sdl")
            review_days = r5.number_input("Review interval (days; 0 for continuous review)", min_value=0.0, value=0.0, key="ieom_rop_review")
            service_level = r6.selectbox("Target cycle service level", [0.90, 0.95, 0.975, 0.99], index=1, key="ieom_rop_service")
            calc_rop = st.form_submit_button("Calculate safety stock and reorder point")
        if calc_rop:
            try:
                st.session_state["ieom_rop_result"] = calculate_reorder_policy(
                    mean_daily_demand=mu_d, std_daily_demand=sd_d, mean_lead_time_days=mu_l,
                    std_lead_time_days=sd_l, review_period_days=review_days, service_level=service_level,
                )
            except Exception as exc:
                st.error(f"Reorder policy calculation failed safely: {exc}")
        rop = st.session_state.get("ieom_rop_result")
        if rop:
            a, b = st.columns(2)
            a.metric("Safety stock", f"{rop['safety_stock_units']:,.2f} units")
            b.metric("Reorder point", f"{rop['reorder_point_units']:,.2f} units")
            st.write(rop["assumptions"])
            st.caption(rop["warning"])
    
    # ---------------------------------------------------------------------------
    # 4. Simulation competition workflow: Simul8-first, native practice only
    # ---------------------------------------------------------------------------
    with tabs[3]:
        st.subheader("Official Simulation Competition software compliance")
        st.error(
            "The detailed official rule checked on 4 December 2026 states that all simulation modelling and analysis "
            "must be performed in Simul8. Native SHOIR-IE simulation is NOT approved as a replacement. Approval status: NOT_REQUESTED."
        )
        st.write(
            "No organiser contact has been made. The companion package below contains model/data templates only; "
            "it is not a native Simul8 model file and does not integrate directly with Simul8."
        )
        st.markdown("[Official Simulation Competition rules](https://ieomsociety.org/malaysia2027/simulation-competition/)")
        st.info(
            "The official page contains inconsistencies between finalist counts and the final-round location, "
            "and does not clearly resolve solo participation. Confirm these published details independently before registration."
        )
        st.download_button(
            "Download Simul8 companion specification + CSV templates",
            data=build_simul8_companion_bundle(),
            file_name="shoir_ieom_2027_simul8_companion.zip",
            mime="application/zip",
            key="ieom_simul8_companion_download",
        )
    
        st.markdown("### Native SHOIR-IE T071 practice model (not competition-compliant by itself)")
        st.caption(
            "T071 currently models a fixed serial route with FCFS queues, finite parallel servers, deterministic/exponential arrivals and services, "
            "seeded independent replications and job-count warm-up exclusion. It does not model alternate routing, priorities, setups, breakdowns, rework or shared labour pools."
        )
        if not tier_allows_tool(TIER, "T071"):
            st.warning("T071 simulation execution requires the existing Enterprise entitlement.")
        with st.form("ieom_t071_practice_form"):
            stations_json = st.text_area(
                "Ordered stations (JSON list)",
                value='[{"station":"Receiving","servers":1,"mean_service_time":2,"service_distribution":"deterministic"},{"station":"Put-away","servers":1,"mean_service_time":3,"service_distribution":"exponential"},{"station":"Picking","servers":2,"mean_service_time":2,"service_distribution":"deterministic"}]',
                height=130,
                key="ieom_t071_stations",
            )
            s1, s2, s3 = st.columns(3)
            jobs = s1.number_input("Jobs", min_value=2, max_value=10000, value=100, step=10, key="ieom_t071_jobs")
            interarrival = s2.number_input("Mean interarrival", min_value=0.001, value=1.5, key="ieom_t071_interarrival")
            reps = s3.number_input("Independent replications", min_value=1, max_value=100, value=20, key="ieom_t071_reps")
            s4, s5, s6 = st.columns(3)
            warmup = s4.number_input("Warm-up jobs excluded", min_value=0, max_value=9999, value=10, key="ieom_t071_warmup")
            arrival_dist = s5.selectbox("Arrival distribution", ["deterministic", "exponential"], key="ieom_t071_arrival_dist")
            seed = s6.number_input("Base random seed", min_value=-2147483648, max_value=2147483647, value=42, step=1, key="ieom_t071_seed")
            run_t071 = st.form_submit_button("Run native T071 practice simulation", type="primary", disabled=not tier_allows_tool(TIER, "T071"))
        if run_t071:
            try:
                require_tool_access(TIER, "T071")
                stations = json.loads(stations_json)
                result = simulate_discrete_event_process(
                    stations, job_count=int(jobs), mean_interarrival_time=float(interarrival),
                    arrival_distribution=arrival_dist, warmup_jobs=int(warmup),
                    replications=int(reps), random_seed=int(seed), time_unit="minutes",
                )
                st.session_state["ieom_t071_practice_result"] = result
            except PermissionError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"T071 practice simulation failed safely: {exc}")
        sim_result = st.session_state.get("ieom_t071_practice_result")
        if sim_result:
            st.success(sim_result["status"])
            st.dataframe(sim_result["metric_summary"], use_container_width=True, hide_index=True)
            st.markdown("**Station summary**")
            st.dataframe(sim_result["station_summary"], use_container_width=True, hide_index=True)
            st.download_button(
                "Download practice replication results",
                data=sim_result["replication_results"].to_csv(index=False).encode("utf-8"),
                file_name="shoir_ieom_t071_practice_replications.csv",
                mime="text/csv",
                key="ieom_t071_rep_download",
            )
            with st.expander("T071 run limitations"):
                for limitation in sim_result["limitations"]:
                    st.write("- " + limitation)
            st.warning("These are SHOIR-IE practice results. Do not label them as Simul8 outputs or submit them as official competition model evidence.")
    
        st.markdown("### Import actual Simul8 output records")
        simul8_upload = st.file_uploader("Upload Simul8 output CSV exported from the official Simul8 run", type=["csv"], key="ieom_simul8_output_upload")
        if simul8_upload is not None:
            try:
                simul8_df = pd.read_csv(simul8_upload)
                check = validate_simul8_output_import(simul8_df)
                st.success(check["status"])
                st.json(check)
                st.dataframe(simul8_df.head(100), use_container_width=True, hide_index=True)
                st.warning(check["warning"])
            except Exception as exc:
                st.error(f"Simul8 output import was rejected: {exc}")
    
        st.markdown("**Published Simulation dates**")
        st.write("Team registration closes 13 December 2026; case release 21 December 2026; work submission 1 February 2027; finalist presentations 23–25 March 2027. Verify the latest official page before acting.")
    
    # ---------------------------------------------------------------------------
    # 5. Academic poster
    # ---------------------------------------------------------------------------
    with tabs[4]:
        st.subheader("40-inch high × 30-inch wide portrait research poster")
        st.caption("The export is editable PowerPoint plus a print-size PDF. An incomplete or unvalidated project is watermarked as a draft.")
        with st.form("ieom_poster_form"):
            poster_title = st.text_input("Poster title", value=str(project.get("title") or ""))
            poster_authors = st.text_input("Authors, affiliation and contact", value=str(project.get("authors_affiliation") or ""))
            p1, p2 = st.columns(2)
            with p1:
                overview = st.text_area("Overview", value=str(project.get("background") or project.get("overview") or ""), height=90)
                poster_objectives = st.text_area("Objectives", value=str(project.get("objectives") or ""), height=90)
                poster_methods = st.text_area("Methods", value=str(project.get("methodology") or ""), height=120)
                poster_results = st.text_area("Results", value=str(project.get("results_summary") or ""), height=150)
            with p2:
                poster_conclusion = st.text_area("Conclusion", value=str(project.get("conclusion") or ""), height=90)
                poster_limitations = st.text_area("Limitations", value=str(project.get("limitations") or ""), height=90)
                poster_validation = st.text_area("Validation evidence", value=str(project.get("validation_evidence") or ""), height=100)
                poster_references = st.text_area("References (verified APA/DOI records)", value=str(project.get("literature") or project.get("references") or ""), height=120)
            st.markdown("**Optional quantitative figure (use values from a cited dataset or experiment)**")
            ch1, ch2 = st.columns(2)
            with ch1:
                chart_title = st.text_input("Chart title", value=str(project.get("chart_title") or ""))
                chart_series = st.text_input("Series label", value=str(project.get("chart_series_label") or "Observed value"))
                chart_categories_text = st.text_input("Chart categories (comma-separated)", value=str(project.get("chart_categories_text") or ""))
            with ch2:
                chart_values_text = st.text_input("Chart values (comma-separated)", value=str(project.get("chart_values_text") or ""))
                chart_unit = st.text_input("Chart unit", value=str(project.get("chart_unit") or ""))
                chart_source = st.text_input("Chart source / experiment reference", value=str(project.get("chart_source") or ""))
            poster_source = st.text_input("Data source for poster footer", value=str(project.get("data_source") or ""))
            poster_provenance = st.selectbox(
                "Poster data provenance",
                ["NONE", *PROVENANCE_TYPES],
                index=(["NONE", *PROVENANCE_TYPES].index(str(project.get("data_provenance") or "NONE").upper())
                       if str(project.get("data_provenance") or "NONE").upper() in ["NONE", *PROVENANCE_TYPES] else 0),
            )
            poster_validated = st.checkbox(
                "I have independently checked the results against the cited data and method, and the validation evidence above is accurate.",
                value=bool(project.get("validation_completed", False)),
            )
            export_poster = st.form_submit_button("Build poster PowerPoint + PDF", type="primary", use_container_width=True)
    
        if export_poster:
            try:
                chart_labels = [item.strip() for item in chart_categories_text.split(",") if item.strip()]
                chart_values = [float(item.strip()) for item in chart_values_text.split(",") if item.strip()]
            except ValueError:
                chart_labels, chart_values = ["INVALID"], []
            poster_record = {
                "title": poster_title,
            "poster_context": "IEOM Malaysia 2027",
                "authors_affiliation": poster_authors,
                "overview": overview,
                "objectives": poster_objectives,
                "methodology": poster_methods,
                "results_summary": poster_results,
                "conclusion": poster_conclusion,
                "limitations": poster_limitations,
                "validation_evidence": poster_validation,
                "references": poster_references,
                "validation_completed": bool(poster_validated),
                "data_source": poster_source,
                "data_provenance": poster_provenance,
                "chart_title": chart_title,
                "chart_series_label": chart_series,
                "chart_labels": chart_labels,
                "chart_values": chart_values,
                "chart_unit": chart_unit,
                "chart_source": chart_source,
            }
            try:
                readiness = poster_readiness(poster_record)
                exports = build_poster_exports(poster_record)
                st.session_state["ieom_poster_exports"] = exports
                st.session_state["ieom_poster_record"] = poster_record
                if readiness["status"] == "DRAFT_ONLY":
                    st.warning("Poster files were created as DRAFT ONLY. Complete every missing section and independently validate the findings before submission.")
                else:
                    st.success("Poster files are ready for human academic and visual review. This does not mean they have been submitted.")
                st.json(readiness)
            except Exception as exc:
                st.error(f"Poster export failed safely: {exc}")
    
        exports = st.session_state.get("ieom_poster_exports")
        if exports:
            poster_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", str(st.session_state.get("ieom_poster_record", {}).get("title", "shoir_ieom_poster"))).strip("_")[:70] or "shoir_ieom_poster"
            st.download_button(
                "Download editable 30×40-inch PowerPoint",
                data=exports["pptx"],
                file_name=poster_slug + ".pptx",
                mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                key="ieom_poster_pptx_download",
            )
            st.download_button(
                "Download 30×40-inch print-ready PDF",
                data=exports["pdf"],
                file_name=poster_slug + ".pdf",
                mime="application/pdf",
                key="ieom_poster_pdf_download",
            )
            with st.expander("Poster export checks"):
                st.json(exports["readiness"])
                st.write("PowerPoint is editable. The PDF uses the exact 30 × 40 inch portrait page size. Confirm all text, charts/figures, captions, source labels, references and print legibility manually.")
        else:
            st.info("No poster has been generated in this session yet. Build a draft from the research record; do not invent results or references.")
    
    st.divider()
    st.caption(
        "SHOIR-IE workbench status: software preparation only. Genuine case-study readiness still depends on professor/university permission, "
        "real observations, the student's own research contribution, independent validation, official competition compliance and submission."
    )
    
