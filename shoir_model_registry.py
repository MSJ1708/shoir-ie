"""The customer's register of engineering models: versions, states, evidence, review dates and data limits.

A version never changes after it was registered: a change is a new version. The state moves only along ``NEXT_STATES``,
and every step keeps who took it, when and why. The data limits are the smallest and largest values of the active dataset
when the version was registered. Values outside them are counted; whether that matters is for an engineer to decide.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date
from typing import Any, Mapping

import numpy as np
import pandas as pd
import streamlit as st

from industrial_platform import _now
from shoir_lineage import NOT_RECORDED, SHARED_TABLE_KEYS, data_context
from shoir_records import connect_records

DB = "enterprise_full_workspace.db"
DRAFT, VALIDATED, IN_USE, REPLACED, RETIRED = "Draft", "Validated", "In use", "Replaced", "Retired"
NEXT_STATES = {DRAFT: (VALIDATED, RETIRED), VALIDATED: (IN_USE, DRAFT, RETIRED), IN_USE: (RETIRED,), REPLACED: (IN_USE, RETIRED), RETIRED: ()}
RISKS = ("Low: a wrong result costs time", "Medium: a wrong result costs money or quality", "High: a wrong result can hurt people")
KINDS = ("Optimisation", "Forecast", "Simulation", "Statistical model", "Engineering formula", "Machine learning", "Other")


COLUMNS_TAKEN = 200


def _columns(table: Any) -> dict[str, pd.Series]:
    """Each column under its heading. A heading that appears again gets a number."""
    found: dict[str, pd.Series] = {}
    for position, column in enumerate(table.columns if isinstance(table, pd.DataFrame) else []):
        name, number = str(column), 2
        while name in found:
            name, number = f"{column} ({number})", number + 1
        found[name] = table.iloc[:, position]
    return found


def value_limits(table: Any) -> dict[str, list[float]]:
    """The smallest and largest number of each numeric column, at most ``COLUMNS_TAKEN``."""
    limits = {}
    for name, column in _columns(table).items():
        if pd.api.types.is_numeric_dtype(column) and not pd.api.types.is_bool_dtype(column) and len(limits) < COLUMNS_TAKEN:
            values = column.to_numpy(dtype=float, na_value=np.nan)
            values = values[np.isfinite(values)]
            if len(values):
                limits[name] = [float(values.min()), float(values.max())]
    return limits


def outside_limits(table: Any, limits: Mapping[str, list[float]]) -> pd.DataFrame:
    """Compare a table with the limits of a version: how many values lie outside, and which columns are missing."""
    rows = []
    columns = _columns(table)
    for column, (low, high) in limits.items():
        if column not in columns:
            rows.append({"Column": column, "Lowest at registration": low, "Highest at registration": high, "Values now": 0, "Outside": None, "Result": "Column is missing"})
            continue
        values = pd.to_numeric(columns[column], errors="coerce").to_numpy(dtype=float)
        values = values[np.isfinite(values)]
        rounding = 1e-12 * max(abs(low), abs(high))  # 0.1 + 0.2 is not above 0.3.
        outside = int(((values < low - rounding) | (values > high + rounding)).sum())
        rows.append({"Column": column, "Lowest at registration": low, "Highest at registration": high, "Values now": len(values), "Outside": outside if len(values) else None,
                     "Result": "No numbers" if not len(values) else f"{outside} outside" if outside else "All inside"})
    return pd.DataFrame(rows, columns=["Column", "Lowest at registration", "Highest at registration", "Values now", "Outside", "Result"])


def _details(row: Mapping[str, Any]) -> dict[str, Any]:
    try:
        found = json.loads(row.get("details_json") or "{}")
    except (TypeError, ValueError):
        found = {}
    return found if isinstance(found, dict) else {}


def models(db_path: str = DB) -> list[dict[str, Any]]:
    """All versions, newest first, each with its details under ``details``."""
    with connect_records(db_path) as conn:
        rows = pd.read_sql("SELECT * FROM platform_models ORDER BY created_at DESC, rowid DESC", conn).astype(object)
    rows = rows.where(rows.notna(), None).to_dict("records")
    return [{**row, "details": _details(row)} for row in rows]


def history(model_id: str, db_path: str = DB) -> pd.DataFrame:
    with connect_records(db_path) as conn:
        return pd.read_sql("SELECT created_at AS 'When', actor AS 'By', from_state AS 'From', to_state AS 'To', reason AS 'Reason' FROM platform_model_events WHERE model_id=? ORDER BY id", conn, params=(model_id,))


def _event(conn: Any, model_id: str, actor: str, before: str, after: str, reason: str) -> None:
    conn.execute("INSERT INTO platform_model_events(model_id,actor,from_state,to_state,reason,created_at) VALUES(?,?,?,?,?,?)", (model_id, actor, before, after, reason[:2000], _now()))


def _version_key(version: Any) -> str:
    """The same for 1.0, 1.00 and v1.0."""
    parts = re.sub(r"^v\.?\s*(?=\d)", "", str(version).strip().casefold()).split(".")
    if not all(re.fullmatch("[0-9]+", part) for part in parts):
        return ".".join(parts)
    while len(parts) > 1 and not parts[-1].strip("0"):
        parts.pop()
    return ".".join(part if part.strip("0") else "0" for part in parts)  # 1.01 and 1.1 are two versions.


def register_version(
    name: str, version: str, kind: str, username: str, *, intended_use: str, method: str, risk: str, limits_text: str = "",
    parameters: Mapping[str, Any] | None = None, runtime: str = "", change_note: str = "", review_date: str = "", state: Mapping[str, Any] | None = None, db_path: str = DB,
) -> str:
    """Store a new version as a draft, with the active dataset it was made with. Returns its ID."""
    name, version = " ".join(str(name).split()), str(version).strip()
    needed = {"a name": name, "a version": version, "the intended use": str(intended_use).strip(), "the method": str(method).strip()}
    missing = [label for label, value in needed.items() if not value]
    if missing:
        raise ValueError(f"Enter {', '.join(missing)}.")
    if risk not in RISKS:
        raise ValueError("Choose what a wrong result can cause.")
    if review_date:
        date.fromisoformat(review_date)
    earlier = [row for row in models(db_path) if " ".join(str(row["name"]).split()).casefold() == " ".join(name.split()).casefold()]
    taken = f"Version {version} of {name} is already registered. A registered version is not changed: enter a new version number."
    if any(_version_key(row["version"]) == _version_key(version) for row in earlier):
        raise ValueError(taken)
    if earlier and not str(change_note).strip():
        raise ValueError("Say what changed since the earlier version.")
    context = data_context(dict(state or {}))
    table = (state or {}).get(SHARED_TABLE_KEYS[0])
    has_data = context["table_rows"] > 0
    details = {
        "intended_use": str(intended_use).strip()[:2000], "method": str(method).strip()[:2000], "risk": risk, "known_limits": str(limits_text).strip()[:2000],
        "change_note": str(change_note).strip()[:2000], "review_date": review_date, "value_limits": value_limits(table) if has_data else {}, "data": context,
    }
    # The ID says which model and version it is, so two browsers that register the same one meet in the same row, and the second is refused.
    model_id = "MOD-" + hashlib.sha256(f"{' '.join(name.split()).casefold()}|{_version_key(version)}".encode()).hexdigest()[:12].upper()
    with connect_records(db_path) as conn:
        try:
            conn.execute(
                "INSERT INTO platform_models(model_id,name,version,model_type,parameters_json,data_hash,assumptions_json,created_by,created_at,status,solver_version,result_hash,dataset_id,run_id,details_json) "
                "VALUES(?,?,?,?,?,?,'{}',?,?,?,?,'','','',?)",
                (model_id, name, version, kind, json.dumps(dict(parameters or {}), default=str), context["table_sha256"] if has_data else "", username, _now(), DRAFT, str(runtime).strip()[:200], json.dumps(details, default=str)))
        except sqlite3.IntegrityError:
            raise ValueError(taken) from None
        _event(conn, model_id, username, "", DRAFT, str(change_note).strip() or "First version")
        conn.commit()
    return model_id


def change_state(model_id: str, to_state: str, username: str, reason: str, *, db_path: str = DB) -> None:
    """Move one version to another state. Validation needs its evidence as the reason. One version of a model is in use at a time."""
    reason = str(reason).strip()
    row = next((row for row in models(db_path) if row["model_id"] == model_id), None)
    if row is None:
        raise ValueError("This version no longer exists.")
    before = str(row["status"] or DRAFT)
    if to_state not in NEXT_STATES.get(before, ()):
        raise ValueError(f"A version that is '{before}' cannot become '{to_state}'.")
    if to_state in (VALIDATED, IN_USE) and not all(row["details"].get(key) for key in ("intended_use", "method", "risk")):
        raise ValueError("This version has no recorded use, method and risk. Register it as a new version first.")
    if len(re.findall(r"\w", reason)) < 10:
        raise ValueError("Say which check was made, on which data and with which result." if to_state == VALIDATED else "Give a reason of at least ten characters.")
    with connect_records(db_path) as conn:
        done = conn.execute("UPDATE platform_models SET status=? WHERE model_id=? AND COALESCE(status,?)=?", (to_state, model_id, DRAFT, before)).rowcount
        if done != 1:
            raise ValueError("Someone changed this version at the same time. Look at its state again.")
        if to_state == IN_USE:
            for other in models(db_path):
                if other["model_id"] != model_id and other["status"] == IN_USE and str(other["name"]).casefold() == str(row["name"]).casefold():
                    conn.execute("UPDATE platform_models SET status=? WHERE model_id=?", (REPLACED, other["model_id"]))
                    _event(conn, other["model_id"], username, IN_USE, REPLACED, f"Version {row['version']} was put into use.")
        _event(conn, model_id, username, before, to_state, reason)
        conn.commit()


def review_state(row: Mapping[str, Any], today: date) -> str:
    planned = row["details"].get("review_date")
    if row["status"] in (REPLACED, RETIRED):
        return "Not needed"
    if not planned:
        return "No review date"
    return "Review overdue" if date.fromisoformat(planned) < today else f"Review by {planned}"


def overview(rows: list[dict[str, Any]], today: date) -> pd.DataFrame:
    return pd.DataFrame([{
        "Model": row["name"], "Version": row["version"], "State": row["status"], "Review": review_state(row, today), "Kind": row["model_type"],
        "Wrong result can cause": row["details"].get("risk", NOT_RECORDED), "Registered by": row["created_by"], "Registered at": row["created_at"],
        "Data": (row["details"].get("data") or {}).get("data_source", NOT_RECORDED), "SHOIR-IE release": (row["details"].get("data") or {}).get("release", NOT_RECORDED), "ID": row["model_id"],
    } for row in rows], columns=["Model", "Version", "State", "Review", "Kind", "Wrong result can cause", "Registered by", "Registered at", "Data", "SHOIR-IE release", "ID"])


def details_table(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """What was recorded with each version, for the export."""
    return pd.DataFrame([{
        "Model": row["name"], "Version": row["version"], "Intended use": row["details"].get("intended_use", NOT_RECORDED), "Method": row["details"].get("method", NOT_RECORDED),
        "Known limits": row["details"].get("known_limits", NOT_RECORDED), "Changed since the earlier version": row["details"].get("change_note", ""), "Review date": row["details"].get("review_date", ""),
        "Parameters": row["parameters_json"] or "{}", "Solver or library": row["solver_version"] or "", "SHA-256 of the data": row["data_hash"] or "", "ID": row["model_id"],
    } for row in rows])


def limits_table(rows: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame([(row["name"], row["version"], column, low, high) for row in rows for column, (low, high) in (row["details"].get("value_limits") or {}).items()],
                        columns=["Model", "Version", "Column", "Lowest at registration", "Highest at registration"])


def _say(kind: str, text: str) -> None:
    st.session_state["_model_registry_notice"] = (kind, text)


def render(username: str, export: Any = None) -> None:
    """The screen of the register."""
    st.caption("Keep every version of your own models with its use, method, limits, evidence and review date. A registered version does not change. "
               "SHOIR-IE records what you enter; it does not check the model.")
    notice = st.session_state.pop("_model_registry_notice", None)
    if notice:
        getattr(st, notice[0])(notice[1])
    rows, today = models(), date.today()
    register, work = st.tabs(["Registered models", "Register a version"])
    with work:
        first, second, third = st.columns(3)
        name = first.text_input("Model name", key="model_reg_name")
        version = second.text_input("Version", value="1.0.0", key="model_reg_version")
        kind = third.selectbox("Kind", KINDS, key="model_reg_kind")
        use = st.text_area("Intended use: which decision, for which part of the plant", key="model_reg_use")
        method = st.text_area("Method: formula, algorithm or file, and its assumptions", key="model_reg_method")
        known = st.text_area("Known limits: when it must not be used", key="model_reg_limits")
        risk = st.selectbox("What can a wrong result cause?", RISKS, key="model_reg_risk")
        first, second = st.columns(2)
        runtime = first.text_input("Solver or library with version (optional)", key="model_reg_runtime")
        review = second.date_input("Next review", value=None, min_value=today, key="model_reg_review")
        parameters = st.text_area("Parameters as JSON (optional)", key="model_reg_parameters", placeholder='{"service_level": 0.95}')
        change = st.text_area("What changed since the earlier version", key="model_reg_change")
        about = data_context(st.session_state)
        if about["table_rows"]:
            st.info(f"The active dataset is recorded with the version: {about['data_source']}, {about['table_rows']:,} rows. The lowest and highest value of each number column become its data limits" + (f" (the first {COLUMNS_TAKEN} number columns)" if len(value_limits(st.session_state.get(SHARED_TABLE_KEYS[0]))) == COLUMNS_TAKEN else "") + ".")
        else:
            st.info("No dataset is active. The version is recorded without data and without data limits.")
        if st.button("Register this version", type="primary", key="model_reg_save"):
            try:
                values = json.loads(parameters) if parameters.strip() else {}
                if not isinstance(values, dict):
                    raise ValueError("Parameters must be a JSON object such as {\"service_level\": 0.95}.")
                model_id = register_version(name, version, kind, username, intended_use=use, method=method, risk=risk, limits_text=known, parameters=values, runtime=runtime,
                                            change_note=change, review_date=review.isoformat() if review else "", state=st.session_state)
            except json.JSONDecodeError as exc:
                st.error(f"The parameters are not valid JSON: {exc.msg} in line {exc.lineno}.")
            except ValueError as exc:
                st.error(str(exc))
            else:
                _say("success", f"Version {version} of {name} is registered as a draft ({model_id}).")
                st.rerun()
    with register:
        if not rows:
            st.info("No model is registered yet. Use the tab \"Register a version\".")
            return
        table = overview(rows, today)
        late = int((table["Review"] == "Review overdue").sum())
        if late:
            st.warning(f"{late} version(s) are past their review date.")
        st.dataframe(table, use_container_width=True, hide_index=True)
        labels = {row["model_id"]: f"{row['name']} · {row['version']} · {row['status']}" for row in rows}
        chosen = st.selectbox("Version", list(labels), format_func=labels.get, key="model_reg_pick")
        row = next(row for row in rows if row["model_id"] == chosen)
        details = row["details"]
        for label, key in (("Intended use", "intended_use"), ("Method", "method"), ("Known limits", "known_limits"), ("Changed since the earlier version", "change_note")):
            st.text(f"{label}: {details.get(key) or NOT_RECORDED}")
        st.text(f"Parameters: {row['parameters_json'] or '{}'}")
        if not details:
            st.caption("This version was registered before SHOIR-IE recorded use, method, limits and data. Its data hash and result hash may be the hash of the registry table and prove nothing about data or a result.")
        if details.get("value_limits"):
            st.markdown("**Active dataset against the data limits of this version**")
            active = st.session_state.get(SHARED_TABLE_KEYS[0])
            if isinstance(active, pd.DataFrame) and not active.empty:
                st.dataframe(outside_limits(active, details["value_limits"]), use_container_width=True, hide_index=True)
                st.caption("A value outside the limits means that the model is used beyond the data it was made with. It does not say that the result is wrong.")
            else:
                st.info("No dataset is active, so there is nothing to compare.")
        steps = NEXT_STATES.get(row["status"] or DRAFT, ())
        if steps:
            step = st.selectbox("Next state", steps, key=f"model_reg_step_{chosen}_{row['status']}")
            reason = st.text_area("Evidence: which check, on which data, with which result" if step == VALIDATED else "Reason", key=f"model_reg_reason_{chosen}_{row['status']}")
            if step == IN_USE and row["created_by"] == username:
                st.warning("You registered this version yourself. For a model whose error can cost money or hurt people, a second person should check it first.")
            if step == IN_USE and review_state(row, today) == "Review overdue":
                st.warning("The review of this version is overdue. Review the model before you put it into use.")
            if st.button("Change the state", key="model_reg_change_state"):
                try:
                    change_state(chosen, step, username, reason)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    _say("success", f"{row['name']} {row['version']} is now: {step}.")
                    st.rerun()
        st.markdown("**History**")
        st.dataframe(history(chosen), use_container_width=True, hide_index=True)
        if export is not None:
            export([("Models", table), ("Details", details_table(rows)), ("Data limits", limits_table(rows)), ("History", pd.concat([history(one["model_id"]).assign(Model=one["name"], Version=one["version"]) for one in rows], ignore_index=True))])
