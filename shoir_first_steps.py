"""The first steps for a new user: what is done is read from the workspace, never ticked by a button."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd
import streamlit as st

from shoir_lineage import SHARED_TABLE_KEYS, activate_dataset

SAMPLE_SOURCE = "Sample data (invented numbers)"
_KEPT = "first_steps"  # Saved with the workspace, so that the steps do not come back after the next sign-in.
IMPORT_TOOL = "Excel Data Cleaning & Import"


def sample_table() -> pd.DataFrame:
    """Two machines over eight weeks. The numbers are invented and only show what a table can look like."""
    hours = {"Press 1": (38, 41, 40, 37, 42, 39, 40, 43), "Press 2": (22, 25, 21, 24, 23, 26, 22, 25)}
    weeks = pd.date_range("2026-01-05", periods=8, freq="7D").strftime("%Y-%m-%d")
    return pd.DataFrame([{"Week": week, "Machine": machine, "Running hours": float(run), "Stops": 50 - run}
                         for machine, runs in hours.items() for week, run in zip(weeks, runs)])


def steps_done(state: Mapping[str, Any]) -> dict[str, bool]:
    table = state.get(SHARED_TABLE_KEYS[0])
    has_table = isinstance(table, pd.DataFrame) and not table.empty
    save = state.get("_workspace_save_status")
    return {
        "Import your own table": has_table and state.get("shoir_data_source") != SAMPLE_SOURCE,
        "Open a second tool": len(state.get("shoir_recent_modules") or []) > 1,
        "Have your work saved": isinstance(save, Mapping) and bool(save.get("last_saved_at")),
    }


def render_first_steps(allowed_modules: Sequence[str]) -> None:
    kept = st.session_state.get(_KEPT)
    kept = kept if isinstance(kept, dict) else {}
    using_sample = st.session_state.get("shoir_data_source") == SAMPLE_SOURCE
    if using_sample:
        note, remove = st.columns([4, 1])
        note.warning("You are working with sample data. The numbers are invented. Import your own table before you use a result.")
        if remove.button("Remove sample data", key="first_steps_remove_sample", use_container_width=True):
            activate_dataset(st.session_state, pd.DataFrame(), source="", status="")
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
            "Have your work saved": "This happens by itself while you work. The save status is shown on the page.",
        }
        for step, is_done in done.items():
            st.markdown(f"{'✅ Done' if is_done else '⬜ To do'}: **{step}**. {help_text[step]}")
        shared = st.session_state.get(SHARED_TABLE_KEYS[0])
        empty = not (isinstance(shared, pd.DataFrame) and not shared.empty)
        bring, sample, skip = st.columns(3)
        if IMPORT_TOOL in allowed_modules and bring.button("Import a table", type="primary", key="first_steps_import", use_container_width=True):
            from shoir_application_shell import open_module
            open_module(IMPORT_TOOL)
        if sample.button("Try with sample data", key="first_steps_sample", use_container_width=True, disabled=not empty,
                         help="Loads a small table with invented numbers. It never replaces a table of yours."):
            activate_dataset(st.session_state, sample_table(), source=SAMPLE_SOURCE, status="DEMO", source_key="sample")
            st.rerun()
        if skip.button("Skip these steps", key="first_steps_skip", use_container_width=True):
            st.session_state[_KEPT] = {**st.session_state[_KEPT], "hidden": True}
            st.rerun()
