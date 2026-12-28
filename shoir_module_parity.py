"""Universal module parity layer for Shoir-IE.

Every module receives the same engineering workflow surface:
Import -> Validate -> Results -> Live Graphs -> Export -> Persist.

The layer is deliberately additive. Existing module-specific engines, tables,
calculations and controls remain responsible for their domain behavior; this
module provides a consistent cross-module data/evidence contract around them.
"""

from __future__ import annotations

from shoir_plain_errors import plain_reason
from shoir_table_view import show_first
import functools
import hashlib
import html
import io
import json
import re
import time
import zipfile
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from shoir_operations import failure_text
import plotly.graph_objects as go
import streamlit as st
from shoir_table_checks import different_values, duplicated_rows

from shoir_performance import (
    DEFAULT_PREVIEW_ROWS,
    as_frame as _perf_as_frame,
    cached_bytes_sha256,
    cached_workbook_read,
    lightweight_frame_signature,
    sample_preview,
)
from shoir_module_customization import (
    apply_display_labels,
    display_field_label,
    evaluate_kpi_target,
    get_module_profile,
    render_module_customization,
)
from industrial_experience import (
    FALLBACK_MODULE_BLUEPRINTS,
    analyze_fallback_module,
    build_profiled_module_figure,
    fallback_module_blueprint,
    render_module_run_history,
    save_module_analysis_run,
)
from shoir_lineage import activate_dataset, release, table_fingerprint
from shoir_safe_export import release_file_name, safe_csv
from shoir_chart_image import chart_html
from shoir_first_steps import SAMPLE_SOURCE, SAMPLE_WARNING, is_sample, shared_table_source
from shoir_table_editor import has_typed_changes, keeping_editor

LARGE_TABLE_ROWS = 50_000


_FROM_HUB, _FROM_MODULE = "Shared Data Hub", "Existing module state · "  # Where a table came from that nobody imported here.


def module_token(module: str) -> str:
    return hashlib.sha1(str(module).encode("utf-8")).hexdigest()[:12]


def parity_keys(module: str) -> dict[str, str]:
    token = module_token(module)
    return {
        "data": f"module_parity_data_{token}",
        "original": f"module_parity_original_{token}",
        "meta": f"module_parity_meta_{token}",
        "validation": f"module_parity_validation_{token}",
        "clean_audit": f"module_parity_clean_audit_{token}",
        "results": f"module_parity_results_{token}",
        "signature": f"module_parity_signature_{token}",
        "workbook": f"module_parity_workbook_{token}",
    }


def _slug(module: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", str(module)).strip("_").lower()


def _as_frame(value: Any) -> pd.DataFrame:
    if isinstance(value, pd.DataFrame):
        return value.copy(deep=True)
    if isinstance(value, list):
        if not value:
            return pd.DataFrame()
        if all(isinstance(item, dict) for item in value):
            return pd.DataFrame(value)
        return pd.DataFrame({"Value": value})
    if isinstance(value, dict):
        scalar = {
            str(k): v
            for k, v in value.items()
            if isinstance(v, (str, int, float, bool, np.integer, np.floating))
            and not isinstance(v, bool)
        }
        return pd.DataFrame([scalar]) if scalar else pd.DataFrame()
    return pd.DataFrame()


def _json_default(value: Any) -> Any:
    if isinstance(value, (np.integer, np.floating)):
        return value.item()
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    return str(value)


def validate_module_dataframe(df: pd.DataFrame) -> dict[str, Any]:
    """Return deterministic, non-destructive data-quality diagnostics."""
    if not isinstance(df, pd.DataFrame):
        df = _as_frame(df)

    rows, cols = df.shape
    duplicate_columns = int(len(df.columns) - len(set(map(str, df.columns))))
    duplicate_rows = int(duplicated_rows(df).sum()) if not df.empty else 0
    missing_cells = int(df.isna().sum().sum()) if not df.empty else 0
    empty_strings = 0
    if not df.empty:
        for col in df.columns:
            try:
                empty_strings += int(df[col].astype("string").str.strip().eq("").sum())
            except Exception:
                continue

    numeric_columns = [str(c) for i, c in enumerate(df.columns) if pd.api.types.is_numeric_dtype(df.iloc[:, i])]
    date_like_columns: list[str] = []
    for i, col in enumerate(df.columns):
        series = df.iloc[:, i]
        if pd.api.types.is_datetime64_any_dtype(series):
            date_like_columns.append(str(col))
            continue
        if series.dtype == object:
            sample = series.dropna().astype(str).head(40)
            if len(sample) >= 5:
                parsed = pd.to_datetime(sample, errors="coerce")
                if float(parsed.notna().mean()) >= 0.8:
                    date_like_columns.append(str(col))

    constant_columns = [
        str(c) for i, c in enumerate(df.columns)
        if len(df) > 1 and different_values(df.iloc[:, i], dropna=False) <= 1
    ]

    negative_numeric_cells = 0
    unit_hints: list[dict[str, str]] = []
    id_like_columns: list[str] = []
    for col in numeric_columns:
        try:
            s = pd.to_numeric(df[col], errors="coerce").dropna()
            negative_numeric_cells += int(s.lt(0).sum())
        except Exception:
            continue
    from shoir_series_identity import fenced_outliers, not_checked_text

    outliers, unknown_series = fenced_outliers(df)
    outlier_cells = sum(outliers.values())
    for col in df.columns:
        name = str(col)
        low = name.lower()
        if any(token in low for token in ("id", "code", "sku", "asset", "order", "serial", "part")):
            id_like_columns.append(name)
        match = re.search(r"(?:\(([^)]+)\)|\[([^\]]+)\]|_([a-zA-Z%]+))$", name[-200:])
        if match:
            unit_hints.append({"Column": name, "Unit": next(x for x in match.groups() if x)})

    checks = [
        {
            "Check": "Dataset contains rows",
            "Status": "PASS" if rows > 0 else "REVIEW",
            "Detail": f"{rows:,} rows",
        },
        {
            "Check": "Column names are unique",
            "Status": "PASS" if duplicate_columns == 0 else "REVIEW",
            "Detail": "No duplicate columns" if duplicate_columns == 0 else f"{duplicate_columns} duplicate column name(s)",
        },
        {
            "Check": "Duplicate rows",
            "Status": "PASS" if duplicate_rows == 0 else "REVIEW",
            "Detail": "None" if duplicate_rows == 0 else f"{duplicate_rows:,} duplicate row(s)",
        },
        {
            "Check": "Missing cells",
            "Status": "PASS" if missing_cells == 0 else "REVIEW",
            "Detail": "None" if missing_cells == 0 else f"{missing_cells:,} missing cell(s)",
        },
        {
            "Check": "Empty text cells",
            "Status": "PASS" if empty_strings == 0 else "REVIEW",
            "Detail": "None" if empty_strings == 0 else f"{empty_strings:,} empty text cell(s)",
        },
        {
            "Check": "Outliers",
            "Status": "REVIEW" if unknown_series or outlier_cells else "PASS",
            "Detail": (not_checked_text(unknown_series) + " " if unknown_series else "") + f"{outlier_cells:,} reading(s) far from the others of their series",
        },
        {
            "Check": "Numeric measures",
            "Status": "PASS" if numeric_columns else "INFO",
            "Detail": f"{len(numeric_columns):,} numeric column(s)",
        },
        {
            "Check": "Date/time fields",
            "Status": "PASS" if date_like_columns else "INFO",
            "Detail": f"{len(date_like_columns):,} date-like column(s)",
        },
        {
            "Check": "Constant columns",
            "Status": "PASS" if not constant_columns else "INFO",
            "Detail": "None" if not constant_columns else f"{len(constant_columns)} constant column(s)",
        },
        {
            "Check": "Negative numeric cells",
            "Status": "INFO",
            "Detail": f"{negative_numeric_cells:,} negative numeric cell(s); review against domain rules.",
        },
        {
            "Check": "Likely ID fields",
            "Status": "INFO",
            "Detail": f"{len(id_like_columns):,} identifier-like field(s) detected",
        },
        {
            "Check": "Unit hints",
            "Status": "INFO",
            "Detail": f"{len(unit_hints):,} unit annotation(s) detected from column names",
        },
        {
            "Check": "Potential outlier cells",
            "Status": "INFO",
            "Detail": f"{outlier_cells:,} IQR-based outlier cell(s) detected",
        },
    ]

    penalty = 0.0
    if rows == 0:
        penalty += 40
    if duplicate_columns:
        penalty += min(25, duplicate_columns * 5)
    if rows:
        penalty += min(20, (duplicate_rows / rows) * 100)
        penalty += min(20, (missing_cells / max(1, rows * max(1, cols))) * 100)

    score = round(max(0.0, min(100.0, 100.0 - penalty)), 1)
    status = "PASS" if rows > 0 and duplicate_columns == 0 and score >= 90 else "REVIEW"

    return {
        "status": status,
        "score": score,
        "rows": rows,
        "columns": cols,
        "duplicate_columns": duplicate_columns,
        "duplicate_rows": duplicate_rows,
        "missing_cells": missing_cells,
        "empty_strings": empty_strings,
        "numeric_columns": numeric_columns,
        "date_like_columns": date_like_columns,
        "constant_columns": constant_columns,
        "negative_numeric_cells": negative_numeric_cells,
        "id_like_columns": id_like_columns,
        "unit_hints": unit_hints,
        "outlier_cells": outlier_cells,
        "checks": checks,
    }


def summarize_module_dataframe(df: pd.DataFrame, validation: dict[str, Any] | None = None) -> dict[str, Any]:
    """Figures of a table. Pass ``validation`` when the table has just been validated, so that it is not done twice."""
    if not isinstance(df, pd.DataFrame):
        df = _as_frame(df)

    validation = validation or validate_module_dataframe(df)
    numeric_summary = pd.DataFrame()
    if validation["numeric_columns"] and not df.empty:
        numeric_summary = (
            df.set_axis([str(c) for c in df.columns], axis=1)[validation["numeric_columns"]]  # A heading can be a number.
            .apply(pd.to_numeric, errors="coerce")
            .agg(["count", "mean", "median", "min", "max"])
            .T.reset_index()
            .rename(columns={"index": "Measure"})
            .round(6)
        )

    return {
        "Rows": int(len(df)),
        "Columns": int(len(df.columns)),
        "Numeric Measures": int(len(validation["numeric_columns"])),
        "Missing Cells": int(validation["missing_cells"]),
        "Duplicate Rows": int(validation["duplicate_rows"]),
        "Outlier Cells": int(validation.get("outlier_cells", 0)),
        "ID-like Fields": int(len(validation.get("id_like_columns", []))),
        "Unit Hints": int(len(validation.get("unit_hints", []))),
        "Data Quality Score": float(validation["score"]),
        "Readiness": validation["status"],
        "numeric_summary": numeric_summary,
    }


def _store_copy(keys: dict[str, str], table: pd.DataFrame, source: str, sheet: str = "") -> None:
    """Put a copy of a table that already exists in the workspace into the panel."""
    seed = table.copy(deep=True)
    validation = validate_module_dataframe(seed)
    st.session_state[keys["data"]] = seed
    st.session_state[keys["original"]] = seed.copy(deep=True)
    st.session_state[keys["validation"]] = validation
    st.session_state[keys["results"]] = summarize_module_dataframe(seed, validation)
    st.session_state[keys["clean_audit"]] = []
    st.session_state[keys["meta"]] = {
        "source": source,
        "source_sheet": sheet,
        "imported_at": datetime.now(timezone.utc).isoformat() if len(seed) else "",
    }


def _module_table(module: str) -> tuple[str, pd.DataFrame] | None:
    """The first table with rows among the module's own results."""
    from shoir_live_visuals import _MODULE_KEYS
    for state_key in _MODULE_KEYS.get(module, []):
        table = st.session_state.get(state_key)
        if isinstance(table, pd.DataFrame) and not table.empty:
            return state_key, table
    return None


def _hub_table() -> pd.DataFrame | None:
    shared = st.session_state.get("universal_active_dataset")
    return shared if isinstance(shared, pd.DataFrame) and not shared.empty else None


def _has_typed_changes(module: str) -> bool:
    """Whether the table in the panel holds changes that the user typed."""
    return has_typed_changes(f"module_parity_editor_{module_token(module)}")


def _newer_source(module: str, keys: dict[str, str]) -> tuple[pd.DataFrame, str, str] | None:
    """The table, source and sheet to show in place of a copy from a result of the module or from the Data Hub, once that source shows something else.

    Only a copy that nobody changed is renewed, and from the same kind of source: what the user edited, cleaned or
    imported here stays. A source that is not in the workspace, such as one too large to be saved, says nothing new.
    """
    meta, data, original = (st.session_state.get(keys[k]) for k in ("meta", "data", "original"))
    source = str(meta.get("source", "")) if isinstance(meta, dict) else ""
    if not isinstance(data, pd.DataFrame) or data.empty or not isinstance(original, pd.DataFrame):
        return None
    if source in (_FROM_HUB, f"{_FROM_HUB} · {SAMPLE_SOURCE}"):
        source_key, now = "universal_active_dataset", _hub_table()
        name, sheet = shared_table_source(st.session_state, _FROM_HUB), str(st.session_state.get("shoir_active_workbook_sheet", ""))
    elif source.startswith(_FROM_MODULE):
        source_key, found = source.removeprefix(_FROM_MODULE), _module_table(module)
        now = found[1] if found else None
        name, sheet = f"{_FROM_MODULE}{found[0]}" if found else source, ""
    else:
        return None
    if source_key not in st.session_state or (now is not None and now.equals(original)):
        return None
    if _has_typed_changes(module) or not data.equals(original):
        return None
    return (pd.DataFrame(), "No dataset imported yet", "") if now is None else (now, name, sheet)


def _seed_from_known_module_table(module: str, keys: dict[str, str]) -> None:
    if isinstance(st.session_state.get(keys["data"]), pd.DataFrame) and not st.session_state[keys["data"]].empty:
        return

    # The Data Hub is the shared handoff point. When a user has already loaded
    # data on Home/Data, every module should start from that active dataset
    # rather than presenting a disconnected empty state or requiring another upload.
    shared = _hub_table()
    if shared is not None:
        _store_copy(keys, shared, shared_table_source(st.session_state, _FROM_HUB), str(st.session_state.get("shoir_active_workbook_sheet", "")))
        return
    found = _module_table(module)
    if found:
        _store_copy(keys, found[1], f"{_FROM_MODULE}{found[0]}")


def _init_state(module: str, *, renew: bool = True) -> dict[str, str]:
    """``renew`` only before the table is drawn. Behind a table on the screen, the change typed next would be lost."""
    keys = parity_keys(module)
    if renew and (newer := _newer_source(module, keys)):
        _store_copy(keys, *newer)
    if keys["data"] not in st.session_state:
        st.session_state[keys["data"]] = pd.DataFrame()
        st.session_state[keys["original"]] = pd.DataFrame()
        st.session_state[keys["validation"]] = validate_module_dataframe(pd.DataFrame())
        st.session_state[keys["clean_audit"]] = []
        st.session_state[keys["results"]] = summarize_module_dataframe(pd.DataFrame())
        st.session_state[keys["meta"]] = {
            "source": "No dataset imported yet",
            "source_sheet": "",
            "imported_at": "",
        }
    # Re-seed from a known module table on later runs when the module renderer
    # has already initialized its domain-specific state. We never seed from
    # unrelated global workspace tables.
    _seed_from_known_module_table(module, keys)
    return keys


def _import_workbook(uploaded: Any) -> tuple[dict[str, pd.DataFrame], str, str, dict[str, list[str]]]:
    """Return the sheets, the file hash, a note when the usual cleaning could not be done, and what cleaning left blank or found repeated in each sheet."""
    note = ""
    notes: dict[str, list[str]] = {}
    raw = uploaded.getvalue()
    signature = cached_bytes_sha256(raw)
    try:
        # Reuse the production Excel Intelligence pipeline so module uploads
        # receive the same header detection, cleaning and governance treatment
        # as the dedicated Excel Data Cleaning Studio.
        from shoir_excel_studio import import_notes, process_uploaded_workbook
        processed = process_uploaded_workbook(raw, uploaded.name, make_files=False)
        books = processed.get("cleaned_sheets") or processed.get("raw_sheets") or {}
        books = {
            str(name): frame.copy(deep=True)
            for name, frame in books.items()
            if isinstance(frame, pd.DataFrame) and not frame.empty
        }
        signature = str(processed.get("signature") or signature)
        notes = {str(name): import_notes(steps) for name, steps in (processed.get("audits") or {}).items()}
    except Exception as exc:
        # A plain reader may still open the file, but then nothing was cleaned, so say so.
        books = cached_workbook_read(raw, uploaded.name)
        note = f"The file was read without the usual cleaning and header detection ({exc}). Check the columns before you use it."
    if not books:
        raise ValueError("The uploaded workbook contains no readable sheets.")
    return books, signature, note, notes


def _store_import(module: str, raw_df: pd.DataFrame, filename: str, sheet: str, signature: str) -> None:
    keys = parity_keys(module)
    st.session_state[keys["data"]] = raw_df
    st.session_state[keys["original"]] = raw_df.copy(deep=True)
    st.session_state[keys["signature"]] = signature
    st.session_state[keys["clean_audit"]] = []
    st.session_state[keys["validation"]] = validate_module_dataframe(raw_df)
    st.session_state[keys["results"]] = summarize_module_dataframe(raw_df)
    st.session_state[keys["meta"]] = {
        "source": filename,
        "source_sheet": sheet,
        "imported_at": datetime.now(timezone.utc).isoformat(),
    }

    # Publish the same uploaded table to the shared data contract so the rest
    # of Shoir-IE can consume it without forcing a second upload.
    # The signature is "<file hash>:<sheet>"; only the file hash describes the file.
    activate_dataset(st.session_state, raw_df, source=filename, sheet=sheet, file_hash=str(signature).split(":")[0])


def _apply_module_edit(module: str, edited: pd.DataFrame) -> None:
    keys = parity_keys(module)
    current = edited.copy(deep=True)
    st.session_state[keys["data"]] = current
    st.session_state[keys["validation"]] = validate_module_dataframe(current)
    st.session_state[keys["results"]] = summarize_module_dataframe(current, st.session_state[keys["validation"]])


def _build_export_xlsx(module: str, df: pd.DataFrame, validation: dict[str, Any], results: dict[str, Any], figure: go.Figure | None) -> bytes:
    from shoir_upgrade import build_excel_report

    validation_df = pd.DataFrame(validation.get("checks", []))
    results_df = results.get("numeric_summary", pd.DataFrame())
    if not isinstance(results_df, pd.DataFrame):
        results_df = pd.DataFrame()

    username = str(st.session_state.get("current_user", "unknown"))
    profile = get_module_profile(st.session_state, module, username)
    profile_rows = [
        {"Setting": key.replace("_", " ").title(), "Value": json.dumps(value, ensure_ascii=False, default=_json_default) if isinstance(value, (dict, list)) else str(value)}
        for key, value in profile.items()
    ]
    tables = [
        ("Module Data", df),
        ("Validation", validation_df),
        ("Results Summary", results_df),
        ("Module Personalization", pd.DataFrame(profile_rows)),
    ]
    playbook_record = st.session_state.get(f"module_playbook_result_{module_token(module)}")
    if (
        isinstance(playbook_record, dict)
        and playbook_record.get("data_signature") == lightweight_frame_signature(df)
        and isinstance(playbook_record.get("analysis", {}).get("result"), pd.DataFrame)
    ):
        tables.append(("Module-Specific Analysis", apply_display_labels(playbook_record["analysis"]["result"], profile)))
        metrics = playbook_record["analysis"].get("metrics", {})
        tables.append((
            "Module Analysis Metrics",
            pd.DataFrame([{"Metric": name, "Value": value} for name, value in metrics.items()]),
        ))
    figures = [("Live Engineering Chart", figure)] if figure is not None else []
    return build_excel_report("Shoir-IE | " + profile["display_name"] + " | Universal Parity", tables, figures)


def _build_export_zip(
    module: str,
    df: pd.DataFrame,
    validation: dict[str, Any],
    results: dict[str, Any],
    xlsx: bytes,
    figure_json: str | None,
) -> bytes:
    safe = _slug(module) or "module"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{safe}_data.csv", safe_csv(df, index=False).encode("utf-8"))
        zf.writestr(f"{safe}_validation.json", json.dumps(validation, indent=2, default=_json_default).encode("utf-8"))
        serializable_results = {
            k: (v.to_dict(orient="records") if isinstance(v, pd.DataFrame) else v)
            for k, v in results.items()
        }
        zf.writestr(f"{safe}_results.json", json.dumps(serializable_results, indent=2, default=_json_default).encode("utf-8"))
        playbook_record = st.session_state.get(f"module_playbook_result_{module_token(module)}")
        if (
            isinstance(playbook_record, dict)
            and playbook_record.get("data_signature") == lightweight_frame_signature(df)
            and isinstance(playbook_record.get("analysis", {}).get("result"), pd.DataFrame)
        ):
            analysis = playbook_record["analysis"]
            zf.writestr(
                f"{safe}_module_specific_analysis.csv",
                safe_csv(apply_display_labels(analysis["result"], get_module_profile(st.session_state, module, str(st.session_state.get("current_user", "unknown")))), index=False).encode("utf-8"),
            )
            zf.writestr(
                f"{safe}_module_analysis_metrics.json",
                json.dumps({
                    "method": analysis.get("method"),
                    "metrics": analysis.get("metrics", {}),
                    "guardrail": analysis.get("guardrail"),
                    "source_key": playbook_record.get("source_key"),
                    "source_signature": playbook_record.get("data_signature"),
                }, indent=2, ensure_ascii=False, default=_json_default).encode("utf-8"),
            )
        zf.writestr(f"{safe}_universal_parity.xlsx", xlsx)

        if figure_json:
            try:
                fig = go.Figure(json.loads(figure_json))
                zf.writestr(f"{safe}_live_chart.html", chart_html(fig).encode("utf-8"))
                zf.writestr(f"{safe}_live_chart.json", figure_json.encode("utf-8"))
            except Exception:
                pass

        username = str(st.session_state.get("current_user", "unknown"))
        profile = get_module_profile(st.session_state, module, username)
        zf.writestr(
            f"{safe}_module_profile.json",
            json.dumps(profile, indent=2, ensure_ascii=False, default=_json_default).encode("utf-8"),
        )
        manifest = {
            "module": module,
            "display_name": profile["display_name"],
            "project_name": profile["project_name"],
            "site_name": profile["site_name"],
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "contract": ["import", "validate", "analyze", "visualize", "decide", "export", "persist"],
            "observation_rows": int(len(df)),
            "observation_columns": int(len(df.columns)),
            "data_quality_score": validation.get("score"),
            "module_profile_included": True,
            "table_sha256": table_fingerprint(df),
            "table_source": {key: value or "Not recorded" for key, value in (st.session_state.get(parity_keys(module)["meta"]) or {}).items()},
            "release": release(),
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"))

    return buf.getvalue()


def _render_validation_card(validation: dict[str, Any]) -> None:
    status = validation.get("status", "REVIEW")
    icon = "✅" if status == "PASS" else "🟡"
    st.markdown(f"**{icon} Data readiness: {status}**")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Quality Score", f'{float(validation.get("score", 0.0)):.1f}%')
    c2.metric("Rows", f'{int(validation.get("rows", 0)):,}')
    c3.metric("Missing Cells", f'{int(validation.get("missing_cells", 0)):,}')
    c4.metric("Duplicate Rows", f'{int(validation.get("duplicate_rows", 0)):,}')
    checks = pd.DataFrame(validation.get("checks", []))
    if not checks.empty:
        with st.expander("🔎 Validation checks", expanded=False):
            st.dataframe(checks, use_container_width=True, hide_index=True)


def _render_prepare(module: str, keys: dict[str, str]) -> None:
    token = module_token(module)
    st.markdown("## 📦 Universal Module Studio")
    st.caption("A consistent engineering workspace for every module: Import → Validate → Analyze → Visualize → Decide → Export → Persist.")
    profile = get_module_profile(
        st.session_state,
        module,
        str(st.session_state.get("current_user", "unknown")),
    )
    display_name = html.escape(profile["display_name"])
    st.markdown(f"**Active module:** {display_name}  ·  **Workspace contract:** PARITY-{token.upper()}")
    if profile["display_name"] != module:
        st.caption(f"Internal module identity: {html.escape(module)} · Subscription access and calculations remain unchanged.")
    context = [x for x in (profile["project_name"], profile["site_name"], profile["owner_team"]) if x]
    if context:
        st.caption(" · ".join(html.escape(str(x)) for x in context))

    up = st.file_uploader(
        "📤 Import Excel / CSV",
        type=["xlsx", "xlsm", "xls", "csv", "tsv", "txt"],
        key=f"module_parity_upload_{token}",
        help="The imported dataset is kept separate from authentication secrets and is included in workspace persistence.",
    )

    if up is not None:
        try:
            books, signature, import_note, sheet_notes = _import_workbook(up)
            if import_note:
                st.warning(import_note)
            st.session_state[keys["workbook"]] = books
            sheet_names = list(books.keys())
            current_sheet = st.selectbox("Workbook sheet", sheet_names, key=f"module_parity_sheet_{token}")
            for line in sheet_notes.get(current_sheet, []):
                st.warning(line)
            import_signature = f"{signature}:{current_sheet}"
            if st.session_state.get(keys["signature"]) != import_signature:
                _store_import(module, books[current_sheet], up.name, current_sheet, import_signature)
                st.success(f"Imported {len(books[current_sheet]):,} rows × {len(books[current_sheet].columns):,} columns from {current_sheet}.")
        except Exception as exc:
            st.error(f"Import failed: {exc}")

    df = st.session_state.get(keys["data"], pd.DataFrame())
    if not isinstance(df, pd.DataFrame):
        df = _as_frame(df)

    if df.empty:
        st.info("No module dataset is loaded yet. Import an Excel/CSV file above to activate validation, live graphs and evidence exports.")
        current_validation = validate_module_dataframe(df)
    elif len(df) >= LARGE_TABLE_ROWS:
        st.info(
            f"Large dataset detected ({len(df):,} rows). Shoir-IE keeps the full dataset for analysis, "
            "but uses a bounded preview instead of loading every row into the browser editor."
        )
        st.dataframe(sample_preview(df, DEFAULT_PREVIEW_ROWS), use_container_width=True, hide_index=True)
        current_validation = st.session_state.get(keys["validation"])
        if not isinstance(current_validation, dict):
            current_validation = validate_module_dataframe(df)
            st.session_state[keys["validation"]] = current_validation
        if not isinstance(st.session_state.get(keys["results"]), dict):
            st.session_state[keys["results"]] = summarize_module_dataframe(df)
    else:
        edited = keeping_editor(
            df,
            num_rows="dynamic",
            use_container_width=True,
            key=f"module_parity_editor_{token}",
        )
        # Without a change the table stays as it is: the editor may give back other types than it was given.
        if _has_typed_changes(module):
            _apply_module_edit(module, edited)
            df = edited
        current_validation = st.session_state[keys["validation"]]

    render_module_customization(
        module,
        str(st.session_state.get("current_user", "unknown")),
        df,
    )

    if not isinstance(current_validation, dict):
        current_validation = validate_module_dataframe(df)
        st.session_state[keys["validation"]] = current_validation
    if not isinstance(st.session_state.get(keys["results"]), dict):
        st.session_state[keys["results"]] = summarize_module_dataframe(df)
    _render_validation_card(current_validation)

    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("✅ Validate & Record", type="primary", use_container_width=True, key=f"module_parity_validate_{token}"):
            st.session_state[keys["validation"]] = validate_module_dataframe(df)
            st.session_state[keys["results"]] = summarize_module_dataframe(df)
            meta = st.session_state.get(keys["meta"], {})
            if not isinstance(meta, dict):
                meta = {}
            meta["validated_at"] = datetime.now(timezone.utc).isoformat()
            st.session_state[keys["meta"]] = meta
            st.success("Validation snapshot recorded in the workspace.")
    with c2:
        if st.button("✨ Auto Clean & Revalidate", use_container_width=True, key=f"module_parity_clean_{token}"):
            try:
                from shoir_upgrade import clean_dataframe
                cleaned, audit = clean_dataframe(df)
                st.session_state[keys["data"]] = cleaned.copy(deep=True)
                st.session_state[keys["validation"]] = validate_module_dataframe(cleaned)
                st.session_state[keys["results"]] = summarize_module_dataframe(cleaned)
                st.session_state[keys["clean_audit"]] = audit
                st.success("Cleaning completed; the original imported snapshot remains available for reset.")
            except Exception as exc:
                st.error(f"Cleaning failed: {exc}")
    with c3:
        if st.button("↩️ Reset to Imported Snapshot", use_container_width=True, key=f"module_parity_reset_{token}"):
            original = st.session_state.get(keys["original"], pd.DataFrame())
            restored = original.copy(deep=True) if isinstance(original, pd.DataFrame) else pd.DataFrame()
            st.session_state[keys["data"]] = restored
            st.session_state[keys["clean_audit"]] = []
            st.session_state[keys["validation"]] = validate_module_dataframe(restored)
            st.session_state[keys["results"]] = summarize_module_dataframe(restored)
            st.success("Module dataset restored to the imported snapshot.")

    repeated = duplicated_rows(df) if not df.empty else pd.Series(dtype=bool)
    if repeated.any():
        st.caption(f"{int(repeated.sum()):,} row(s) repeat an earlier row exactly. Cleaning keeps them, because they can be separate observations.")
        if st.button("Remove repeated rows", key=f"module_parity_clean_repeats_{token}"):
            _apply_module_edit(module, df[~repeated].reset_index(drop=True))
            st.rerun()

    meta = st.session_state.get(keys["meta"], {})
    source = meta.get("source", "No source recorded") if isinstance(meta, dict) else "No source recorded"
    sheet = meta.get("source_sheet", "") if isinstance(meta, dict) else ""
    st.caption(f"Source: {source}{(' · ' + sheet) if sheet else ''} · Changes are captured by the workspace autosave.")
    if SAMPLE_SOURCE in str(source) or is_sample(df):
        st.warning(SAMPLE_WARNING)


def _render_results(module: str, keys: dict[str, str]) -> None:
    token = module_token(module)
    df = st.session_state.get(keys["data"], pd.DataFrame())
    if not isinstance(df, pd.DataFrame):
        df = _as_frame(df)
    if newer := _newer_source(module, keys):
        df = newer[0]  # The module has just renewed it. The panel above follows on the next run.

    # Optional native-input bridge: after the specialized module has rendered,
    # its schema-specific DataFrames exist and can safely receive the canonical
    # parity dataset. This preserves domain mappings without hiding the native
    # engine controls.
    try:
        from industrial_platform import MODULE_TABLE_KEYS
        native_targets = [k for k in MODULE_TABLE_KEYS.get(module, []) if isinstance(st.session_state.get(k), pd.DataFrame)]
    except Exception:
        native_targets = []
    if native_targets and not df.empty:
        st.markdown("### 🔄 Native Module Input Bridge")
        st.caption("Apply the validated parity dataset to compatible native module inputs. This is schema-aware and never overwrites unrelated tables.")
        invented = SAMPLE_SOURCE in str((st.session_state.get(keys["meta"]) or {}).get("source", "")) or is_sample(df)
        if invented:
            st.caption("Sample data stays here, because the tool's own tables cannot show that its numbers are invented.")
        if st.button("🔗 Apply parity data to compatible native inputs", disabled=invented, use_container_width=True, key=f"module_parity_apply_native_{token}"):
            try:
                from shoir_upgrade import align_imported_table
                applied = 0
                for target_key in native_targets:
                    target = st.session_state.get(target_key)
                    overlap = len(set(map(str, df.columns)) & set(map(str, target.columns)))
                    if overlap >= 1:
                        st.session_state[target_key] = align_imported_table(df, target)
                        st.session_state.pop(target_key.replace("_df", "_editor"), None)
                        applied += 1
                if applied:
                    st.success(f"Parity data applied to {applied} native input table(s). Re-run the module calculation to use the updated inputs.")
                else:
                    st.info("No compatible native input table was found for this dataset.")
            except Exception as exc:
                st.error(f"Native input bridge failed: {exc}")

    result_options: list[tuple[str, str, pd.DataFrame]] = [("Universal Module Dataset", keys["data"], df)]
    try:
        from shoir_live_visuals import discover_visual_tables
        seen = {keys["data"]}
        for label, state_key, candidate in discover_visual_tables(module):
            if state_key in seen:
                continue
            result_options.append((label, state_key, candidate))
            seen.add(state_key)
    except Exception:
        pass

    labels = [x[0] for x in result_options]
    selected_label = st.selectbox("Result dataset", labels, key=f"module_parity_result_source_{token}")
    result_df = result_options[labels.index(selected_label)][2]

    result_state_key = result_options[labels.index(selected_label)][1]
    result_cache = st.session_state.setdefault(f"module_parity_result_cache_{token}", {})
    result_signature = f"{result_state_key}:{id(result_df)}:{lightweight_frame_signature(result_df)}"
    cached_result = result_cache.get(result_signature)
    if isinstance(cached_result, dict) and isinstance(cached_result.get("summary"), dict) and isinstance(cached_result.get("validation"), dict):
        summary = cached_result["summary"]
        validation = cached_result["validation"]
    else:
        summary = summarize_module_dataframe(result_df)
        validation = validate_module_dataframe(result_df)
        result_cache.clear()
        result_cache[result_signature] = {"summary": summary, "validation": validation}
    st.session_state[keys["results"]] = summary
    st.session_state[keys["validation"]] = validation

    username = str(st.session_state.get("current_user", "unknown"))
    profile = get_module_profile(st.session_state, module, username)
    st.markdown(f"### 📈 Results — {html.escape(profile['display_name'])}")
    context = [x for x in (profile["project_name"], profile["site_name"], profile["owner_team"]) if x]
    if context:
        st.caption(" · ".join(html.escape(str(x)) for x in context))

    target_result = None
    kpi_column = profile.get("primary_kpi")
    if (
        profile.get("target_enabled")
        and kpi_column in result_df.columns
        and pd.api.types.is_numeric_dtype(result_df[kpi_column])
    ):
        target_result = evaluate_kpi_target(result_df[kpi_column], profile)
    if target_result:
        metric_label = html.escape(display_field_label(kpi_column, profile))
        precision = int(profile.get("decimal_places", 2))
        unit = str(target_result.get("unit") or "")
        actual_text = f"{target_result['actual']:,.{precision}f}" + (f" {html.escape(unit)}" if unit else "")
        target_text = f"{target_result['target']:,.{precision}f}" + (f" {html.escape(unit)}" if unit else "")
        delta_text = f"{target_result['difference']:+,.{precision}f} vs target"
        target_cols = st.columns(3)
        delta_color = "normal" if target_result["direction"] == "At least" else "inverse" if target_result["direction"] == "At most" else "off"
        target_cols[0].metric(f"{metric_label} · {target_result['statistic']}", actual_text, delta=delta_text, delta_color=delta_color)
        target_cols[1].metric("Configured target", target_text, delta=target_result["direction"])
        target_cols[2].metric("Target check", "MEETS TARGET" if target_result["passed"] else "REVIEW")
        note = (
            f"User-configured rule: {target_result['direction']} · tolerance {target_result['tolerance']:,.{precision}f} · "
            f"{target_result['observations']:,} usable observations. This is a calculated comparison, not an independently verified operational outcome."
        )
        st.caption(note)
        if target_result["passed"]:
            st.success("The selected dataset satisfies the configured KPI target rule.")
        else:
            st.warning("The selected dataset does not satisfy the configured KPI target rule.")
    elif profile.get("target_enabled") and profile.get("primary_kpi"):
        st.info("The configured KPI target is not shown because the selected result table does not contain that numeric field. Choose a compatible result dataset or update the module profile.")

    # Named domain playbooks extend legacy/specialist modules that do not share
    # the platform renderer. If the same module already rendered its native
    # fallback playbook earlier in this script, avoid presenting it twice.
    native_fallback_module = st.session_state.pop("shoir_native_fallback_module_active", None)
    if module in FALLBACK_MODULE_BLUEPRINTS and native_fallback_module != module:
        blueprint = fallback_module_blueprint(module)
        result_key = f"module_playbook_result_{token}"
        cached_playbook = st.session_state.get(result_key)
        expand_playbook = bool(
            isinstance(cached_playbook, dict)
            and cached_playbook.get("signature") == result_signature
        )
        with st.expander(f"🧰 Module playbook · {blueprint['focus']}", expanded=expand_playbook):
            st.caption(blueprint["purpose"])
            st.caption(f"**Recommended method:** {blueprint['method']}")
            st.caption(f"**Expected inputs:** {blueprint['inputs']}")
            if st.button(
                "▶ Run module-specific review on this result dataset",
                type="primary",
                use_container_width=True,
                key=f"module_playbook_run_{token}",
                disabled=result_df.empty,
            ):
                playbook_started_ns = time.perf_counter_ns()
                try:
                    playbook_analysis = analyze_fallback_module(module, result_df)
                    run_record = None
                    try:
                        run_record = save_module_analysis_run(
                            module, username, profile, result_df, playbook_analysis,
                            duration_ms=max(0.0, (time.perf_counter_ns() - playbook_started_ns) / 1_000_000.0),
                            status="Completed",
                        )
                    except Exception as persist_exc:
                        st.warning(
                            "The review completed, but saved history could not be updated: "
                            f"{type(persist_exc).__name__}: {persist_exc}"
                        )
                    st.session_state[result_key] = {
                        "signature": result_signature,
                        "data_signature": lightweight_frame_signature(result_df),
                        "source_key": result_state_key,
                        "analysis": playbook_analysis,
                        "run_id": run_record.get("run_id") if run_record else None,
                        "input_hash": run_record.get("input_hash") if run_record else None,
                    }
                    cached_playbook = st.session_state[result_key]
                    expand_playbook = True
                    st.success(
                        "Module-specific review completed"
                        + (f" and saved as {run_record['run_id']}." if run_record else ".")
                    )
                except (TypeError, ValueError, KeyError, ZeroDivisionError) as exc:
                    st.session_state.pop(result_key, None)
                    cached_playbook = None
                    st.info(f"This dataset does not yet meet the module's input contract: {exc}")
                except Exception as exc:
                    st.session_state.pop(result_key, None)
                    cached_playbook = None
                    st.error(f"Module-specific review stopped: {plain_reason(exc)}")

            if isinstance(cached_playbook, dict) and cached_playbook.get("signature") == result_signature:
                analysis = cached_playbook.get("analysis", {})
                analysis_df = analysis.get("result", pd.DataFrame())
                metrics = analysis.get("metrics", {})
                if isinstance(metrics, dict) and metrics:
                    metric_items = list(metrics.items())
                    metric_columns = st.columns(min(4, len(metric_items)))
                    for metric_index, (metric_name, metric_value) in enumerate(metric_items):
                        if metric_value is None:
                            metric_display = "N/A"
                        elif isinstance(metric_value, (float, np.floating)):
                            metric_display = f"{float(metric_value):,.2f}"
                        elif isinstance(metric_value, (int, np.integer)):
                            metric_display = f"{int(metric_value):,}"
                        else:
                            metric_display = str(metric_value)
                        metric_columns[metric_index % len(metric_columns)].metric(str(metric_name), metric_display)
                if isinstance(analysis_df, pd.DataFrame) and not analysis_df.empty:
                    st.dataframe(apply_display_labels(analysis_df, profile), use_container_width=True, hide_index=True)
                    import plotly.express as px
                    chart_x = analysis.get("chart_x")
                    chart_y = analysis.get("chart_y")
                    display_analysis = apply_display_labels(analysis_df, profile)
                    x_label = display_field_label(chart_x, profile) if chart_x and chart_x in result_df.columns else chart_x
                    y_label = display_field_label(chart_y, profile) if chart_y and chart_y in result_df.columns else chart_y
                    if x_label and x_label not in display_analysis.columns:
                        x_label = None
                    if not y_label or y_label not in display_analysis.columns or not pd.api.types.is_numeric_dtype(display_analysis[y_label]):
                        numeric_candidates = [str(column) for column in display_analysis.columns if pd.api.types.is_numeric_dtype(display_analysis[column])]
                        y_label = numeric_candidates[-1] if numeric_candidates else None
                    if y_label:
                        fig, actual_chart, chart_notice = build_profiled_module_figure(
                            analysis_df, chart_x, chart_y, profile,
                            f"{profile['display_name']} · {y_label}",
                        )
                        if chart_notice:
                            st.info(chart_notice)
                        if fig is not None:
                            st.caption(f"Visualization: {actual_chart} · configured for this module profile.")
                            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": True, "responsive": True})
                        if cached_playbook.get("run_id"):
                            st.caption(f"Saved run: {cached_playbook['run_id']} · Analysed table SHA-256: {cached_playbook.get('input_hash', 'unavailable')}")
                st.warning(analysis.get("guardrail", blueprint["guardrail"]))
                st.caption("Calculated output is based on the selected result table, not an independent verification of real-world performance.")

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Rows", f'{summary["Rows"]:,}')
    c2.metric("Columns", f'{summary["Columns"]:,}')
    c3.metric("Numeric Measures", f'{summary["Numeric Measures"]:,}')
    c4.metric("Quality", f'{summary["Data Quality Score"]:.1f}%')
    c5.metric("Readiness", summary["Readiness"])

    if not result_df.empty:
        show_first(result_df, 500, use_container_width=True, hide_index=True)
    else:
        st.info("No tabular result has been produced yet. Import data above or run the module's own calculation to populate this surface.")

    numeric_summary = summary.get("numeric_summary", pd.DataFrame())
    if isinstance(numeric_summary, pd.DataFrame) and not numeric_summary.empty:
        with st.expander("📐 Numeric result statistics", expanded=False):
            st.dataframe(numeric_summary, use_container_width=True, hide_index=True)

    try:
        from shoir_live_visuals import render_live_visualization_studio
        render_live_visualization_studio(module, expanded=True, preferred_key=keys["data"])
    except Exception as exc:
        st.warning("Live Visualization Studio is temporarily unavailable; tabular results remain available.")
        with st.expander("Visualization diagnostic"):
            st.code(failure_text("Visualization", exc))

    figure_json = st.session_state.get(f"liveviz_last_figure_json_{token}")
    figure: go.Figure | None = None
    if isinstance(figure_json, str) and figure_json:
        try:
            figure = go.Figure(json.loads(figure_json))
        except Exception:
            figure = None

    xlsx_key = f"module_parity_xlsx_bytes_{token}"
    zip_key = f"module_parity_zip_bytes_{token}"
    csv_key = f"module_parity_csv_bytes_{token}"

    st.markdown("### 📤 Export & Evidence")
    ea, eb, ec = st.columns(3)
    if len(result_df) >= LARGE_TABLE_ROWS:
        st.caption("Large-result optimization: export files are generated only when requested, so analysis results do not wait on workbook/ZIP serialization.")
        with ea:
            if st.button("📦 Prepare Excel evidence", use_container_width=True, key=f"module_parity_prepare_xlsx_{token}"):
                try:
                    st.session_state[xlsx_key] = _build_export_xlsx(module, result_df, validation, summary, figure)
                    st.session_state.pop(zip_key, None)
                    st.session_state.pop(csv_key, None)
                except Exception as exc:
                    st.error(f"Workbook export could not be generated: {exc}")
            if isinstance(st.session_state.get(xlsx_key), (bytes, bytearray)):
                st.download_button(
                    "📥 Download Excel evidence",
                    data=st.session_state[xlsx_key],
                    file_name=f"shoir_ie_{_slug(module)}_parity.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key=f"module_parity_xlsx_{token}",
                )
        with eb:
            if st.button("📄 Prepare CSV", use_container_width=True, key=f"module_parity_prepare_csv_{token}"):
                st.session_state[csv_key] = safe_csv(result_df, index=False).encode("utf-8")
            if isinstance(st.session_state.get(csv_key), (bytes, bytearray)):
                st.download_button(
                    "📄 Download CSV results",
                    data=st.session_state[csv_key],
                    file_name=release_file_name(f"shoir_ie_{_slug(module)}_results.csv"),
                    mime="text/csv",
                    use_container_width=True,
                    key=f"module_parity_csv_{token}",
                )
        with ec:
            if st.button("🗂️ Prepare evidence bundle", use_container_width=True, key=f"module_parity_prepare_zip_{token}"):
                try:
                    xlsx_for_zip = st.session_state.get(xlsx_key)
                    if not isinstance(xlsx_for_zip, (bytes, bytearray)):
                        xlsx_for_zip = _build_export_xlsx(module, result_df, validation, summary, figure)
                        st.session_state[xlsx_key] = xlsx_for_zip
                    st.session_state[zip_key] = _build_export_zip(
                        module, result_df, validation, summary, xlsx_for_zip,
                        figure_json if isinstance(figure_json, str) else None,
                    )
                except Exception as exc:
                    st.error(f"Evidence bundle could not be generated: {exc}")
            if isinstance(st.session_state.get(zip_key), (bytes, bytearray)):
                st.download_button(
                    "🗂️ Download evidence bundle",
                    data=st.session_state[zip_key],
                    file_name=f"shoir_ie_{_slug(module)}_evidence.zip",
                    mime="application/zip",
                    use_container_width=True,
                    key=f"module_parity_zip_{token}",
                )
    else:
        # Preserve the existing one-click behavior for normal-sized results.
        try:
            xlsx_bytes = _build_export_xlsx(module, result_df, validation, summary, figure) if not result_df.empty else None
        except Exception as exc:
            xlsx_bytes = None
            st.warning(f"Workbook export could not be generated for this result set: {exc}")
        with ea:
            if xlsx_bytes is not None:
                st.download_button("📥 Download Excel evidence", data=xlsx_bytes, file_name=f"shoir_ie_{_slug(module)}_parity.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True, key=f"module_parity_xlsx_{token}")
        with eb:
            st.download_button("📄 Download CSV results", data=safe_csv(result_df, index=False).encode("utf-8"), file_name=release_file_name(f"shoir_ie_{_slug(module)}_results.csv"), mime="text/csv", use_container_width=True, key=f"module_parity_csv_{token}")
        with ec:
            # Made when the button is clicked: the bundle carries the chart page with plotly.js (over a megabyte), and this
            # page is drawn again at every interaction. The values are bound now, so the click uses what this page shows.
            make_bundle = functools.partial(
                _build_export_zip, module, result_df, validation, summary, xlsx_bytes or b"",
                figure_json if isinstance(figure_json, str) else None,
            )
            st.download_button("🗂️ Download evidence bundle", data=make_bundle, file_name=f"shoir_ie_{_slug(module)}_evidence.zip", mime="application/zip", use_container_width=True, key=f"module_parity_zip_{token}")

    st.caption("Persistence: the parity dataset, validation snapshot and results summary live in workspace state and are captured by Shoir-IE autosave; the configured durable backend remains authoritative in managed deployments.")


    st.markdown("### 💾 Run history")
    st.caption(
        "Save the selected result table with its input hash, configured profile, data-quality checks and a dated snapshot. "
        "This action does not re-run the native module calculation."
    )
    save_col, note_col = st.columns([1.0, 2.0])
    with save_col:
        save_snapshot = st.button(
            "📌 Save result snapshot",
            type="primary",
            use_container_width=True,
            disabled=result_df.empty,
            key=f"module_parity_save_run_{token}",
        )
    with note_col:
        st.caption("Snapshots are private to your account and module. Oversized payloads retain schema and hash even if raw data is omitted.")
    if save_snapshot:
        try:
            snapshot_analysis = {
                "result": result_df.copy(deep=True),
                "metrics": {
                    "Source dataset": selected_label,
                    "Rows": int(len(result_df)),
                    "Columns": int(len(result_df.columns)),
                    "Numeric measures": int(summary.get("Numeric Measures", 0)),
                    "Data quality score": float(validation.get("score", 0.0)),
                    "Readiness": str(summary.get("Readiness", "REVIEW")),
                    "Validation status": str(validation.get("status", "REVIEW")),
                },
                "method": "Universal module result snapshot",
                "guardrail": (
                    "This record captures the selected result table and validation summary. "
                    "It does not re-run a native calculation or independently verify operational outcomes."
                ),
            }
            saved_run = save_module_analysis_run(
                module, username, profile, result_df, snapshot_analysis,
                duration_ms=0.0, status="Snapshot",
            )
            st.session_state[f"module_parity_last_run_{token}"] = saved_run["run_id"]
            st.success(f"Result snapshot saved as {saved_run['run_id']}.")
            if saved_run["snapshot_status"] != "Complete":
                st.info(saved_run["snapshot_status"] + ". Run metadata and hash were retained.")
        except Exception as exc:
            st.error(f"Result snapshot could not be saved: {plain_reason(exc)}")

    render_module_run_history(module, username, key_suffix=token)


def render_universal_module_parity(module: str, *, phase: str = "prepare") -> None:
    """Render the shared module parity surface.

    phase='prepare' belongs before the module engine; phase='results' belongs
    after it. Splitting these stages prevents module-specific calculations from
    being disrupted while still giving every module the same contract.
    """
    if not module:
        return

    keys = _init_state(module, renew=phase == "prepare")

    if phase == "prepare":
        _render_prepare(module, keys)
    elif phase == "results":
        _render_results(module, keys)
    else:
        raise ValueError("phase must be 'prepare' or 'results'")
