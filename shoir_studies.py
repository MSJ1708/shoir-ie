"""The signed-in account's studies: open, copy, archive, bring back and delete them.

A study is a row of ``experience_projects``. It lives in the account's own records file, and every statement also filters on
the owner. A study that holds a research protocol is evidence: it can be archived, not deleted.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Callable, MutableMapping, Sequence

import pandas as pd
import streamlit as st

from industrial_experience import _db, _now, ensure_experience_db, save_project
from shoir_plain_errors import plain_reason
from shoir_table_editor import same_values
from shoir_unified_product import ensure_unified_db, is_sample_scenarios, load_saved_scenarios

ARCHIVED = "Archived"
# Tables whose rows belong to one study. ``_ENTRIES`` are the user's own and go into a copy; ``_HISTORY`` stays behind.
_ENTRIES = (("unified_scenario_values", "study_id"), ("unified_scenario_tables", "study_id"),
            ("unified_implementation_actions", "study_id"))
_HISTORY = (("unified_dataset_runs", "study_id"), ("experience_project_snapshots", "project_id"), ("experience_comments", "project_id"))
_PROTOCOL = ("(EXISTS(SELECT 1 FROM experience_research_studies r WHERE r.study_id=p.project_id)"
             " OR p.payload_json LIKE '%\"research_protocol\"%')")


def _ensure() -> None:
    ensure_experience_db()
    ensure_unified_db()


def list_studies(owner: str, archived: bool = False) -> list[dict]:
    """The owner's studies, newest change first: the archived ones, or all the others."""
    _ensure()
    with _db() as conn:
        rows = conn.execute(
            f"SELECT p.project_id, p.name, p.module, p.updated_at, {_PROTOCOL} FROM experience_projects p "
            f"WHERE p.owner=? AND COALESCE(p.status,'') {'=' if archived else '<>'} ? ORDER BY p.updated_at DESC, p.rowid DESC",
            (owner, ARCHIVED),
        ).fetchall()
    return [dict(zip(("id", "name", "module", "updated", "protocol"), row)) for row in rows]


def _owned(conn, study_id: str, owner: str) -> tuple:
    row = conn.execute(
        f"SELECT p.name, p.module, p.payload_json, {_PROTOCOL} FROM experience_projects p WHERE p.project_id=? AND p.owner=?",
        (study_id, owner),
    ).fetchone()
    if row is None:
        raise PermissionError("Study not found or not owned by this account.")
    return row


def study_inputs(study_id: str, owner: str) -> dict:
    """What opening a study puts on screen. ``scenarios`` is None when the study has no saved scenario table."""
    _ensure()
    with _db() as conn:
        name, module, payload, _ = _owned(conn, study_id, owner)
    return {
        "title": name, "module": module, "objective": json.loads(payload or "{}").get("objective"),
        "scenarios": load_saved_scenarios(study_id),
    }


def _remove(conn, study_id: str, owner: str) -> None:
    for table, key in (*_ENTRIES, *_HISTORY):
        conn.execute(f"DELETE FROM {table} WHERE {key}=?", (study_id,))
    conn.execute("DELETE FROM experience_projects WHERE project_id=? AND owner=?", (study_id, owner))


def duplicate_study(study_id: str, owner: str) -> str:
    """A new study with the same saved inputs, scenarios and actions. Runs and earlier versions stay with the original."""
    _ensure()
    with _db() as conn:
        name, module, payload, _ = _owned(conn, study_id, owner)
    # A protocol is evidence of the original. A copy that kept it could never be deleted.
    inputs = {key: value for key, value in json.loads(payload or "{}").items() if key != "research_protocol"}
    copy_id = save_project(f"{name} (copy)", module, owner, inputs)
    try:
        with _db() as conn:
            for table, key in _ENTRIES:
                found = conn.execute(f"SELECT * FROM {table} WHERE {key}=? ORDER BY rowid", (study_id,))
                columns = [column[0] for column in found.description]
                for row in found.fetchall():
                    values = dict(zip(columns, row))
                    values[key] = copy_id
                    values.pop("id", None)  # numbered by the database
                    if "action_id" in values:
                        values["action_id"] = "ACT-" + uuid.uuid4().hex[:12].upper()
                    conn.execute(f"INSERT INTO {table}({','.join(values)}) VALUES({','.join('?' * len(values))})", list(values.values()))
    except Exception:
        with _db() as conn:  # no half copy stays behind
            _remove(conn, copy_id, owner)
        raise
    return copy_id


def set_archived(study_id: str, owner: str, archived: bool) -> None:
    _ensure()
    with _db() as conn:
        _owned(conn, study_id, owner)
        conn.execute("UPDATE experience_projects SET status=?, updated_at=? WHERE project_id=? AND owner=?",
                     (ARCHIVED if archived else "Draft", _now(), study_id, owner))


def delete_study(study_id: str, owner: str) -> None:
    """Remove the study and its rows, all or nothing."""
    _ensure()
    with _db() as conn:
        if _owned(conn, study_id, owner)[3]:
            raise ValueError("This study holds a research protocol, so it is not deleted here. You can archive it.")
        _remove(conn, study_id, owner)


def leave_study(state: MutableMapping[str, Any], study_id: str, saved: pd.DataFrame | None = None) -> None:
    """Take what belongs to the open study out of the workspace, before a new study becomes the active one.

    Scenario figures that were typed and never saved stay: the table goes only when it holds what the study has saved, or
    the sample figures.
    """
    for key in ("unified_data", "unified_source", "unified_is_sample", "unified_readiness_score",
                "unified_decision_id", "unified_decision_status", "ui_decision_title", "ui_chosen_scenario",
                "ui_decision_rationale"):
        state.pop(key, None)
    table = state.get("unified_scenarios")
    if not isinstance(table, pd.DataFrame):
        return
    saved = load_saved_scenarios(study_id) if saved is None else saved
    if is_sample_scenarios(table) or (saved is not None and same_values(table, saved)):
        state.pop("unified_scenarios")
        state.pop("unified_scenario_count", None)


def _put_on_screen(study_id: str, inputs: dict) -> None:
    """Make the study the active one, with its own saved inputs. Nothing typed or loaded for another study stays with it.

    A dataset is not stored with a study, so the workspace shows none until the user loads it again.
    """
    state = st.session_state
    for key in ("unified_objective", "unified_scenarios", "unified_decision_id", "unified_decision_status",
                "unified_data", "unified_source", "unified_is_sample", "unified_readiness_score", "unified_scenario_count",
                "ui_study_title", "ui_study_objective", "ui_decision_title", "ui_chosen_scenario", "ui_decision_rationale"):
        state.pop(key, None)
    state["unified_study_id"] = study_id
    state["unified_title"] = state["shoir_project_name"] = inputs["title"]
    if inputs["objective"]:
        state["unified_objective"] = inputs["objective"]
    if inputs["scenarios"] is not None:
        state["unified_scenarios"] = inputs["scenarios"]


def render_studies(username: str, show_study: Callable[[str], None]) -> None:
    """The list of studies. ``show_study`` gets the study's module and opens the study workspace."""
    st.markdown("### Your studies")
    note = st.session_state.pop("_shoir_studies_note", None)
    if note:
        st.success(note)
    archived = st.toggle("Show archived studies", key="shoir_studies_archived")
    studies = {study["id"]: study for study in list_studies(username, archived)}
    if not studies:
        st.caption("No archived studies." if archived else "No studies yet. Create one above.")
        return
    if st.session_state.get("shoir_studies_pick") not in studies:
        st.session_state.pop("shoir_studies_pick", None)
    chosen = st.selectbox(
        "Study", list(studies), key="shoir_studies_pick",
        format_func=lambda key: f"{studies[key]['name']} · {studies[key]['module']} · changed {str(studies[key]['updated'])[:10]}",
    )
    study = studies[chosen]
    st.caption("Opening a study brings back its saved title, objective and scenarios. They replace the scenario table on screen.")
    open_column, copy_column, archive_column = st.columns(3)
    done = None
    opening = open_column.button("Open study", key="shoir_studies_open", width="stretch")
    try:
        if opening:
            _put_on_screen(chosen, study_inputs(chosen, username))
        if copy_column.button("Duplicate study", key="shoir_studies_copy", width="stretch"):
            duplicate_study(chosen, username)
            done = f"Copied “{study['name']}”."
        if archive_column.button("Bring back study" if archived else "Archive study", key="shoir_studies_archive", width="stretch"):
            set_archived(chosen, username, not archived)
            done = f"“{study['name']}” is back in the list." if archived else f"“{study['name']}” is archived."
        if study["protocol"]:
            st.caption("This study holds a research protocol, so it can be archived but not deleted.")
        else:
            sure = st.checkbox("Delete this study with its saved versions. This cannot be undone.", key=f"shoir_studies_sure_{chosen}")
            if st.button("Delete study", key="shoir_studies_delete", disabled=not sure):
                was_open = st.session_state.get("unified_study_id") == chosen
                saved = load_saved_scenarios(chosen) if was_open else None  # Read while the study still exists.
                delete_study(chosen, username)
                if was_open:
                    leave_study(st.session_state, chosen, saved)
                    st.session_state.pop("unified_study_id", None)
                done = f"Deleted “{study['name']}”."
    except Exception as exc:
        st.error(f"Nothing was changed. {plain_reason(exc)}")
        return
    if opening:
        show_study(study["module"])  # runs the page again, in the study workspace
    if done:
        st.session_state["_shoir_studies_note"] = done
        st.rerun()


def open_workspace(module: str, allowed_modules: Sequence[str]) -> None:
    """Show the study workspace. The module changes only to one that the plan includes."""
    if module in allowed_modules:
        st.session_state["selected_module"] = module
    st.session_state["force_unified_workspace"] = True
    st.rerun()
