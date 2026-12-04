"""Customer-facing Research Poster Studio (general-purpose, not event-specific)."""
from __future__ import annotations

import io
import json
import re
from typing import Any

import pandas as pd
import streamlit as st

from shoir_ieom_competition import build_poster_exports, poster_readiness
from shoir_tool_registry import require_tool_access


def _available_analysis_artifacts() -> dict[str, dict[str, Any]]:
    raw = st.session_state.get("shoir_supply_chain_analysis_artifacts")
    return raw if isinstance(raw, dict) else {}


def _artifact_table(record: dict[str, Any]) -> pd.DataFrame:
    payload = str(record.get("table_json") or "")
    if not payload:
        return pd.DataFrame()
    return pd.read_json(io.StringIO(payload), orient="split")


def _select_computed_chart() -> dict[str, Any] | None:
    artifacts = _available_analysis_artifacts()
    usable: dict[str, tuple[dict[str, Any], pd.DataFrame]] = {}
    for key, record in artifacts.items():
        if not isinstance(record, dict):
            continue
        try:
            frame = _artifact_table(record)
        except Exception:
            continue
        numeric = [str(c) for c in frame.columns if pd.api.types.is_numeric_dtype(frame[c])]
        if len(frame) >= 2 and numeric:
            usable[str(key)] = (record, frame)

    if not usable:
        st.info("No compatible computed table is available yet. Run an analysis in the Supply Chain & Logistics Workbench, or provide a manually sourced chart below.")
        return None

    labels = {
        key: str(value[0].get("label") or key)
        for key, value in usable.items()
    }
    selected = st.selectbox(
        "Computed result",
        list(usable),
        format_func=lambda key: labels.get(key, key),
        key="poster_studio_artifact",
    )
    record, frame = usable[selected]
    numeric = [str(c) for c in frame.columns if pd.api.types.is_numeric_dtype(frame[c])]
    categorical = [str(c) for c in frame.columns if str(c) not in numeric]
    c1, c2 = st.columns(2)
    category = c1.selectbox(
        "Chart category",
        categorical or [str(c) for c in frame.columns],
        key="poster_studio_category",
    )
    measure = c2.selectbox("Chart measure", numeric, key="poster_studio_measure")
    chart_frame = frame[[category, measure]].dropna().head(10)
    if len(chart_frame) < 2:
        st.warning("The selected columns need at least two usable rows.")
        return None

    source_hash = str(record.get("source_sha256") or "")
    source_label = str(record.get("source_reference") or record.get("source_file_name") or "User-supplied analysis")
    source_label += f" · {str(record.get('source_file_name') or 'source')} · SHA-256 {source_hash[:16]}…"
    chart_title = st.text_input(
        "Chart title",
        value=f"{measure} by {category}",
        key="poster_studio_chart_title",
    )
    return {
        "chart_labels": chart_frame[category].astype(str).tolist(),
        "chart_values": pd.to_numeric(chart_frame[measure], errors="coerce").astype(float).tolist(),
        "chart_title": chart_title,
        "chart_source": source_label,
        "chart_unit": str(record.get("unit") or ""),
        "chart_series_label": measure,
    }


def _manual_chart() -> dict[str, Any] | None:
    with st.expander("Enter a manually sourced chart (optional)", expanded=False):
        labels_text = st.text_input(
            "Category labels (comma-separated)",
            key="poster_studio_manual_labels",
        )
        values_text = st.text_input(
            "Numeric values (comma-separated)",
            key="poster_studio_manual_values",
        )
        title = st.text_input("Chart title", key="poster_studio_manual_title")
        unit = st.text_input("Chart unit", key="poster_studio_manual_unit")
        source = st.text_input(
            "Chart source / evidence reference",
            key="poster_studio_manual_source",
        )
        if st.button("Use manually supplied chart", key="poster_studio_use_manual_chart"):
            try:
                labels = [item.strip() for item in labels_text.split(",") if item.strip()]
                values = [float(item.strip()) for item in values_text.split(",") if item.strip()]
                if len(labels) != len(values) or not 2 <= len(labels) <= 10:
                    raise ValueError("Provide 2 to 10 matching labels and values.")
                if not title.strip() or not source.strip():
                    raise ValueError("Chart title and source/evidence reference are required.")
                st.session_state["shoir_poster_studio_manual_chart"] = {
                    "chart_labels": labels,
                    "chart_values": values,
                    "chart_title": title.strip(),
                    "chart_unit": unit.strip(),
                    "chart_source": source.strip(),
                    "chart_series_label": "Value",
                }
            except Exception as exc:
                st.error(f"Manual chart was not accepted: {exc}")
    value = st.session_state.get("shoir_poster_studio_manual_chart")
    return value if isinstance(value, dict) else None


def render_research_poster_studio() -> None:
    user = str(st.session_state.get("current_user") or "")
    tier = str(st.session_state.get("user_tier") or "Starter")
    if not bool(st.session_state.get("authenticated")) or not user or user.casefold() in {"guest", "guest visitor"}:
        st.error("Sign in to use Research Poster Studio.")
        st.stop()
    try:
        require_tool_access(tier, "T090")
    except PermissionError as exc:
        st.error("Research Poster Studio requires the existing Research Pack entitlement.")
        st.caption(str(exc))
        st.stop()

    st.title("Research Poster Studio")
    st.caption("A general-purpose research poster creator for university, industry and professional research. Choose the event's required format before submission.")
    st.warning(
        "The current export template is 30 × 40 inches, portrait. A content check is not an independent validation or event approval. "
        "Synthetic, simulated and estimated data must remain clearly labelled."
    )

    computed = None
    artifacts = _available_analysis_artifacts()
    if artifacts:
        computed = _select_computed_chart()
    manual = _manual_chart()
    chart = computed or manual or {}

    if not chart:
        st.info("Attach a computed result from the Supply Chain & Logistics Workbench or enter a chart with a source reference. A chart is required for the current poster template.")

    with st.form("shoir_general_research_poster_form"):
        poster_context = st.text_input("Event / purpose label", value="Research poster")
        title = st.text_input("Poster title")
        authors = st.text_input("Authors and affiliation")
        provenance = st.selectbox(
            "Data provenance",
            ["IMPORTED", "REAL", "SYNTHETIC", "SIMULATED", "ESTIMATED", "NONE"],
        )
        data_source = st.text_input("Primary source and observation period")
        overview = st.text_area("Overview / research problem")
        objectives = st.text_area("Objectives")
        methodology = st.text_area("Methodology")
        results = st.text_area("Results and interpretation")
        conclusion = st.text_area("Conclusion")
        limitations = st.text_area("Limitations")
        validation_evidence = st.text_area("Validation evidence and current review status")
        references = st.text_area("References")
        validation_declaration = st.checkbox(
            "I have reviewed the validation information (user declaration only; not independent proof)"
        )
        submitted = st.form_submit_button(
            "Build editable PowerPoint + print-ready PDF",
            type="primary",
            disabled=not bool(chart),
        )

    if submitted:
        record = {
            "poster_context": poster_context,
            "title": title,
            "authors_affiliation": authors,
            "data_provenance": provenance,
            "data_source": data_source,
            "overview": overview,
            "objectives": objectives,
            "methodology": methodology,
            "results_summary": results,
            "conclusion": conclusion,
            "limitations": limitations,
            "validation_evidence": validation_evidence,
            "references": references,
            "validation_completed": bool(validation_declaration),
            **chart,
        }
        try:
            exports = build_poster_exports(record)
            st.session_state["shoir_general_poster_record"] = record
            st.session_state["shoir_general_poster_exports"] = {
                "pptx_hex": exports["pptx"].hex(),
                "pdf_hex": exports["pdf"].hex(),
                "readiness": exports["readiness"],
            }
        except Exception as exc:
            st.error(f"Poster export failed safely: {type(exc).__name__}: {exc}")

    saved = st.session_state.get("shoir_general_poster_exports")
    if isinstance(saved, dict):
        try:
            pptx = bytes.fromhex(str(saved["pptx_hex"]))
            pdf = bytes.fromhex(str(saved["pdf_hex"]))
            record = st.session_state.get("shoir_general_poster_record") or {}
            slug = re.sub(r"[^A-Za-z0-9_-]+", "_", str(record.get("title") or "shoir_research_poster")).strip("_")[:70] or "shoir_research_poster"
            st.json(saved["readiness"])
            if saved["readiness"].get("status") == "DRAFT_ONLY":
                st.warning("These files are drafts. Complete the missing content and independently verify every value, citation, source and layout.")
            else:
                st.info("Content checks are complete. A human must still review the output against the selected event's instructions.")
            st.download_button(
                "Download editable PowerPoint",
                pptx,
                slug + ".pptx",
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                key="poster_studio_download_pptx",
            )
            st.download_button(
                "Download print-ready PDF",
                pdf,
                slug + ".pdf",
                "application/pdf",
                key="poster_studio_download_pdf",
            )
        except Exception as exc:
            st.error(f"Saved poster exports could not be restored: {exc}")
