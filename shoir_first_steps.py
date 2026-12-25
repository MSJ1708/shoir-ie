"""The first steps for a new user: what is done is read from the workspace, never ticked by a button."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd
import streamlit as st

from shoir_lineage import SHARED_TABLE_KEYS, activate_dataset

SAMPLE_SOURCE = "Sample data (invented numbers)"
SAMPLE_WARNING = "This table comes from the sample data. The numbers are invented."
_KEPT = "first_steps"  # Saved with the workspace, so that the steps do not come back after the next sign-in.
IMPORT_TOOL = "Excel Data Cleaning & Import"


def sample_table() -> pd.DataFrame:
    """Two machines over eight weeks. The numbers are invented and only show what a table can look like."""
    hours = {"Press 1": (38, 41, 40, 37, 42, 39, 40, 43), "Press 2": (22, 25, 21, 24, 23, 26, 22, 25)}
    weeks = pd.date_range("2026-01-05", periods=8, freq="7D").strftime("%Y-%m-%d")
    return pd.DataFrame([{"Week": week, "Machine": machine, "Running hours": float(run), "Stops": 50 - run}
                         for machine, runs in hours.items() for week, run in zip(weeks, runs)])


def is_sample(table: Any) -> bool:
    """Whether a table, or a copy that someone changed, comes from the sample."""
    if not isinstance(table, pd.DataFrame) or table.empty or not {"Week", "Machine", "Running hours", "Stops"} <= set(table.columns):
        return False
    sample = sample_table()
    return all(set(table[c].dropna().astype(str)) & set(sample[c]) for c in ("Week", "Machine"))


def shared_table_source(state: Mapping[str, Any], name: str) -> str:
    """The name of the shared table for a copy of it. A copy of the sample says so."""
    return f"{name} · {SAMPLE_SOURCE}" if state.get("shoir_data_source") == SAMPLE_SOURCE else name


def _held(state: Mapping[str, Any]) -> dict[str, pd.DataFrame]:
    return {key: state[key] for key in SHARED_TABLE_KEYS if isinstance(state.get(key), pd.DataFrame) and not state[key].empty}


def _remove_sample() -> None:
    """Take the sample out of the shared tables. A table of the user that stands in one of them stays."""
    kept = {key: table for key, table in _held(st.session_state).items() if not is_sample(table)}
    activate_dataset(st.session_state, pd.DataFrame(), source="", status="")
    for key, table in kept.items():
        st.session_state[key] = table


def steps_done(state: Mapping[str, Any]) -> dict[str, bool]:
    table = state.get(SHARED_TABLE_KEYS[0])
    has_table = isinstance(table, pd.DataFrame) and not table.empty
    return {
        "Import your own table": has_table and str(state.get("shoir_data_status") or "").upper() not in {"DEMO", "SIMULATED"} and not is_sample(table),
        "Open a second tool": len(state.get("shoir_recent_modules") or []) > 1,
    }


def render_first_steps(allowed_modules: Sequence[str]) -> None:
    kept = st.session_state.get(_KEPT)
    kept = kept if isinstance(kept, dict) else {}
    using_sample = st.session_state.get("shoir_data_source") == SAMPLE_SOURCE
    if using_sample:
        note, remove = st.columns([4, 1])
        note.warning("You are working with sample data. The numbers are invented. Import your own table before you use a result.")
        if remove.button("Remove sample data", key="first_steps_remove_sample", use_container_width=True):
            _remove_sample()
            st.rerun()
    if kept.get("hidden"):
        return
    # A step that was done once stays done, also after the next sign-in.
    done = {step: now or step in kept.get("done", []) for step, now in steps_done(st.session_state).items()}
    st.session_state[_KEPT] = {**kept, "done": [step for step, is_done in done.items() if is_done]}
    if all(done.values()):
        return
    with st.expander(f"First steps: {sum(done.values())} of {len(done)} done", expanded=True):
        help_text = {
            "Import your own table": "Excel or CSV, one row for each record.",
            "Open a second tool": "Choose it in the side menu, or search by name. Tools show the shared table where they can use it.",
        }
        for step, is_done in done.items():
            st.markdown(f"{'✅ Done' if is_done else '⬜ To do'}: **{step}**. {help_text[step]}")
        st.caption("Your work is saved while you go on. The line at the top of the page shows the last save, or why it failed.")
        bring, sample, skip = st.columns(3)
        if IMPORT_TOOL in allowed_modules and bring.button("Import a table", type="primary", key="first_steps_import", use_container_width=True):
            from shoir_application_shell import open_module
            open_module(IMPORT_TOOL)
        if sample.button("Try with sample data", key="first_steps_sample", use_container_width=True, disabled=bool(_held(st.session_state)),
                         help="Loads a small table with invented numbers. It never replaces a table of yours."):
            activate_dataset(st.session_state, sample_table(), source=SAMPLE_SOURCE, status="DEMO", source_key="sample")
            st.rerun()
        if skip.button("Skip these steps", key="first_steps_skip", use_container_width=True):
            st.session_state[_KEPT] = {**st.session_state[_KEPT], "hidden": True}
            st.rerun()
