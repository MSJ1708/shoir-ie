"""The first steps for a new user: what is done is read from the workspace, never ticked by a button."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd
import streamlit as st

from shoir_industrial_workbook import built_in_source
from shoir_lineage import SHARED_TABLE_KEYS, activate_dataset

SAMPLE_SOURCE = "Sample data (invented numbers)"
SAMPLE_WARNING = "This table comes from the sample data. The numbers are invented."
_KEPT = "first_steps"  # Saved with the workspace, so that the steps do not come back after the next sign-in.
_STAYED = "_first_steps_tables_that_stayed"
_PLACES = dict(zip(SHARED_TABLE_KEYS, ("the shared table", "Excel Data Cleaning", "Industrial Data Platform", "the shared workbook data", "Industrial Workbook")))
IMPORT_TOOL = "Excel Data Cleaning & Import"


def sample_table() -> pd.DataFrame:
    """Two machines over eight weeks. The numbers are invented and only show what a table can look like."""
    hours = {"Press 1": (38, 41, 40, 37, 42, 39, 40, 43), "Press 2": (22, 25, 21, 24, 23, 26, 22, 25)}
    weeks = pd.date_range("2026-01-05", periods=8, freq="7D").strftime("%Y-%m-%d")
    return pd.DataFrame([{"Week": week, "Machine": machine, "Running hours": float(run), "Stops": 50 - run}
                         for machine, runs in hours.items() for week, run in zip(weeks, runs)])


def is_sample(table: Any) -> bool:
    """Whether this is the sample, unchanged. Whether a changed copy came from it is known from its recorded source only."""
    return isinstance(table, pd.DataFrame) and table.reset_index(drop=True).equals(sample_table())


def is_invented(table: Any) -> bool:
    """Whether this is the sample or the built-in rows of the workbook (starter rows or a template), unchanged."""
    return is_sample(table) or built_in_source(table) is not None


def shared_table_source(state: Mapping[str, Any], name: str) -> str:
    """The name of the shared table for a copy of it. A copy of sample data says so, and which rows they are."""
    source = str(state.get("shoir_data_source") or "")
    if source == SAMPLE_SOURCE:
        return f"{name} · {SAMPLE_SOURCE}"
    if state.get("shoir_data_status") in ("DEMO", "SIMULATED"):  # Template and starter rows of the workbook, and demos.
        return f"{name} · {SAMPLE_SOURCE} · {source}"
    return name


def _held(state: Mapping[str, Any]) -> dict[str, pd.DataFrame]:
    return {key: state[key] for key in SHARED_TABLE_KEYS if isinstance(state.get(key), pd.DataFrame) and not state[key].empty}


def _remove_sample() -> None:
    """Take the sample out of the shared tables. A table that is not known to be the sample stays, and the user is told."""
    held = _held(st.session_state)
    shared = held.pop(SHARED_TABLE_KEYS[0], None)  # Its source is recorded as the sample, so it goes also when it was changed.
    kept = {key: table for key, table in held.items() if not is_invented(table) and (shared is None or not table.equals(shared))}
    workspace_record = {key: st.session_state[key] for key in ("unified_source", "unified_is_sample") if key in st.session_state}
    activate_dataset(st.session_state, pd.DataFrame(), source="", status="")
    for key, table in kept.items():
        st.session_state[key] = table
    if "unified_data" in kept:  # A table that stays keeps its own record: the starter stays a sample.
        for key in ("unified_source", "unified_is_sample"):
            st.session_state.pop(key, None)
        st.session_state.update(workspace_record)
    st.session_state[_STAYED] = [_PLACES[key] for key in kept]


def steps_done(state: Mapping[str, Any]) -> dict[str, bool]:
    table = state.get(SHARED_TABLE_KEYS[0])
    has_table = isinstance(table, pd.DataFrame) and not table.empty
    return {
        "Import your own table": has_table and str(state.get("shoir_data_status") or "").upper() not in {"DEMO", "SIMULATED"},
        "Open a second tool": len(state.get("shoir_recent_modules") or []) > 1,
    }


def render_first_steps(allowed_modules: Sequence[str]) -> None:
    kept = st.session_state.get(_KEPT)
    kept = kept if isinstance(kept, dict) else {}
    using_sample = (st.session_state.get("shoir_data_source") == SAMPLE_SOURCE
                    or built_in_source(st.session_state.get(SHARED_TABLE_KEYS[0])) is not None)
    if using_sample:
        note, remove = st.columns([4, 1])
        note.warning("You are working with sample data. The numbers are invented. Import your own table before you use a result.")
        if remove.button("Remove sample data", key="first_steps_remove_sample", width="stretch"):
            _remove_sample()
            st.rerun()
    if stayed := st.session_state.pop(_STAYED, None):
        st.info(f"The sample data is removed. The table in {', '.join(stayed)} is not the same as the sample, so it was kept. "
                "Remove it there if you made it from the sample.")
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
        held = _held(st.session_state)
        if held and not using_sample:
            st.caption(f"Sample data is not offered now, because there is already a table in {', '.join(_PLACES[key] for key in held)}.")
        bring, sample, skip = st.columns(3)
        if IMPORT_TOOL in allowed_modules and bring.button("Import a table", type="primary", key="first_steps_import", width="stretch"):
            from shoir_application_shell import open_module
            open_module(IMPORT_TOOL)
        if sample.button("Try with sample data", key="first_steps_sample", width="stretch", disabled=bool(held),
                         help="Loads a small table with invented numbers. It never replaces a table of yours."):
            activate_dataset(st.session_state, sample_table(), source=SAMPLE_SOURCE, status="DEMO", source_key="sample")
            st.rerun()
        if skip.button("Skip these steps", key="first_steps_skip", width="stretch"):
            st.session_state[_KEPT] = {**st.session_state[_KEPT], "hidden": True}
            st.rerun()
