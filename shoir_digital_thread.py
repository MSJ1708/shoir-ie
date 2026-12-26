"""Global Project + Digital Thread for Shoir-IE.

Creates a persistent, workspace-scoped traceability graph:
Dataset -> Asset -> Process -> KPI -> Model -> Experiment -> Decision -> Outcome

The canonical graph is stored in Streamlit session state, which is already
captured by the Shoir-IE workspace autosave/durable persistence path.
No synthetic measurements are created; unresolved links are explicitly marked
as pending or inferred from available workspace metadata.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import zipfile
from collections import deque
from datetime import datetime, timezone
from itertools import combinations
from typing import Any, Iterable
from shoir_data_dictionary import entity_of, names_a_thing
from shoir_records import connect_records
from shoir_table_view import show_first

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import shoir_notices
from shoir_safe_export import safe_csv


# Canonical entity vocabulary for the Industrial Decision Operating System.
# Domain modules own their calculations; this module owns cross-domain identity
# and relationships. Every other integration layer should reference this list
# instead of defining a competing entity taxonomy.
THREAD_TYPES = [
    "Dataset",
    "Asset",
    "Process",
    "Product",
    "Material",
    "Order",
    "Workforce",
    "Quality",
    "Maintenance",
    "Energy",
    "Cost",
    "Scenario",
    "KPI",
    "Model",
    "Experiment",
    "Decision",
    "Outcome",
]

CANONICAL_LIFECYCLE = [
    "Asset", "Process", "Product", "Material", "Order", "Workforce",
    "Quality", "Maintenance", "Energy", "Cost", "Scenario", "Decision", "Outcome",
]

# Words of the thread that the shared data dictionary does not have.
_MORE_WORDS = {
    "Asset": ("node",),
    "Material": ("bom",),
    "Quality": ("nonconformance", "fpy"),
    "Maintenance": ("rul", "reliability"),
    "Energy": ("water",),
    "Scenario": ("case",),
    "Decision": ("action",),
    "Outcome": ("result", "verification", "impact"),
}
_THINGS = {"Asset", "Process", "Product", "Material", "Order", "Workforce"}


def thread_type(column: Any) -> tuple[str, float]:
    """The type of this thread that a column belongs to, and how sure that is. Empty when none fits."""
    entity, sure = entity_of(column, _MORE_WORDS)
    entity = "Asset" if entity == "Site" else entity  # The thread has no type of its own for places.
    return (entity, sure) if entity in CANONICAL_LIFECYCLE else ("", 0.0)


def _names_a_thing(column: Any) -> bool:
    """Order numbers name orders. An ordered quantity is about an order too, but 14 is not the name of one."""
    return names_a_thing(column, [word for kind in _THINGS for word in _MORE_WORDS.get(kind, ())])


NOT_IN_TABLE = "Not in the current table"
_NAMES_TAKEN, _PAIRS_TAKEN, _COLUMNS_TAKEN = 40, 200, 4
_SAME_ROW = re.compile(r"[a-z]+ and [a-z]+ in the same row( \(.*\))?", re.DOTALL)
_BELONGS = re.compile(r"(contains|uses) [a-z]+|identifies .*", re.DOTALL)


def _names(values: pd.Series) -> pd.Series:
    """The names in a column: without outer blanks and empty cells, and 10 where a blank in the column made it 10.0."""
    def text(value: Any) -> str:
        if isinstance(value, datetime) and value == pd.Timestamp(value).normalize():
            return value.date().isoformat()
        whole = isinstance(value, (float, np.floating)) and float(value).is_integer() and abs(value) < 2 ** 53
        return str(int(value)) if whole else str(value).strip()

    names = values.dropna().map(text).astype(object)
    return names[~names.str.casefold().isin(["", "nan", "none", "null", "nat", "<na>"])] if len(names) else names


def _single_headings(df: pd.DataFrame) -> pd.DataFrame:
    """A heading that appears twice gets a number, or its two columns could not be told apart."""
    taken, used, headings = {str(column) for column in df.columns}, set(), []
    for column in df.columns:
        name, number = column, 2
        while str(name) in used or (name is not column and str(name) in taken):
            name, number = f"{column} ({number})", number + 1
        used.add(str(name))
        headings.append(name)
    return df.set_axis(headings, axis=1)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_") or "item"


def stable_id(node_type: str, name: str, source: str = "") -> str:
    raw = f"{node_type}|{name}|{source}"
    return f"{node_type[:3].upper()}-{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:12].upper()}"


def _keys() -> dict[str, str]:
    return {
        "project": "global_thread_project",
        "nodes": "global_thread_nodes",
        "edges": "global_thread_edges",
        "sync": "global_thread_last_sync",
        "version": "global_thread_version",
        "removed": "global_thread_removed",
    }


def _workspace_name() -> str:
    return str(
        st.session_state.get("shoir_workspace_name")
        or st.session_state.get("workspace")
        or st.session_state.get("active_workspace_name")
        or "default"
    )


def _entry(node: dict[str, Any]) -> tuple[str, str, str]:
    """What the user sees as one entry. The same name found through two columns has two node IDs."""
    return str(node.get("node_type", "")), str(node.get("name", "")), str(node.get("module", ""))


def _edge_id(source_id: str, target_id: str, relation: str) -> str:
    return f"EDG-{hashlib.sha1(f'{source_id}|{target_id}|{relation}'.encode('utf-8')).hexdigest()[:12].upper()}"


def _made_up(edge: dict[Any, Any]) -> bool:
    """Earlier versions linked the first six entries of one kind with the first six of the next, without any data."""
    if (edge.get("metadata") or {}).get("by_hand") or '"by_hand"' in str(edge.get("metadata_json") or ""):
        return False
    return str(edge.get("relation", "")) in {f"canonical {one.lower()} to {two.lower()}" for one, two in zip(CANONICAL_LIFECYCLE, CANONICAL_LIFECYCLE[1:])}


def _from_table(relation: Any, metadata: Any, sources: Iterable[Any], modules: Iterable[str]) -> bool:
    """Whether a sync took this link from a table of one of these modules. ``sources`` belong to its two ends."""
    if isinstance(metadata, dict) and metadata.get("by_hand"):
        return False
    text = str(relation)
    if not (_SAME_ROW.fullmatch(text) or _BELONGS.fullmatch(text) or text == "participates in"):
        return False
    return any(str(source).startswith(f"{module}|") or str(source) == f"module:{module}" for source in sources for module in modules)


def ensure_thread_state(owner: str) -> dict[str, Any]:
    keys = _keys()
    if keys["project"] not in st.session_state or not isinstance(st.session_state.get(keys["project"]), dict):
        st.session_state[keys["project"]] = {
            "project_id": "PRJ-" + hashlib.sha1(f"{owner}|global".encode("utf-8")).hexdigest()[:12].upper(),
            "name": "Shoir-IE Global Engineering Project",
            "description": "Cross-module engineering workspace with end-to-end traceability.",
            "status": "Active",
            "owner": owner,
            "created_at": _now(),
            "updated_at": _now(),
        }
    if not isinstance(st.session_state.get(keys["nodes"]), list):
        st.session_state[keys["nodes"]] = []
    if not isinstance(st.session_state.get(keys["edges"]), list):
        st.session_state[keys["edges"]] = []
    if not isinstance(st.session_state.get(keys["removed"]), dict):
        st.session_state[keys["removed"]] = {"nodes": [], "edges": []}
    st.session_state.setdefault(keys["sync"], "")
    st.session_state.setdefault(keys["version"], 1)
    return keys


def ensure_removed() -> dict[str, list[dict[str, Any]]]:
    key = _keys()["removed"]
    if not isinstance(st.session_state.get(key), dict):
        st.session_state[key] = {"nodes": [], "edges": []}
    return st.session_state[key]


def _upsert_node(node_type: str, name: str, source: str = "", module: str = "", status: str = "Observed", metadata: dict[str, Any] | None = None) -> str:
    keys = _keys()
    node_id = stable_id(node_type, name, source)
    nodes = st.session_state[keys["nodes"]]
    payload = {
        "node_id": node_id,
        "node_type": node_type,
        "name": str(name)[:180],
        "source": str(source)[:240],
        "module": str(module)[:180],
        "status": str(status)[:80],
        "metadata": metadata or {},
        "updated_at": _now(),
    }
    if any(_entry(node) == _entry(payload) for node in ensure_removed()["nodes"]):
        return node_id  # The user removed this entry.
    for idx, existing in enumerate(nodes):
        if existing.get("node_id") == node_id:
            nodes[idx] = payload
            return node_id
    nodes.append(payload)
    return node_id


def _upsert_edge(source_id: str, target_id: str, relation: str, status: str = "Linked", metadata: dict[str, Any] | None = None) -> str:
    keys = _keys()
    edge_id = _edge_id(source_id, target_id, relation)
    edges = st.session_state[keys["edges"]]
    payload = {
        "edge_id": edge_id,
        "source_id": source_id,
        "target_id": target_id,
        "relation": str(relation)[:160],
        "status": str(status)[:80],
        "metadata": metadata or {},
        "updated_at": _now(),
    }
    # No link to an entry that is not in the thread, and none that the user removed.
    present = {node["node_id"] for node in st.session_state[keys["nodes"]]}
    if not {source_id, target_id} <= present or any(edge["edge_id"] == edge_id for edge in ensure_removed()["edges"]):
        return edge_id
    for idx, existing in enumerate(edges):
        if existing.get("edge_id") == edge_id:
            edges[idx] = payload
            return edge_id
    edges.append(payload)
    return edge_id


def _safe_workspace_frames() -> Iterable[tuple[str, pd.DataFrame]]:
    try:
        from shoir_live_visuals import _MODULE_KEYS
    except Exception:
        _MODULE_KEYS = {}

    seen: set[str] = set()
    for module, state_keys in _MODULE_KEYS.items():
        for state_key in state_keys:
            value = st.session_state.get(state_key)
            if isinstance(value, pd.DataFrame) and not value.empty and state_key not in seen:
                seen.add(state_key)
                yield module, value.copy(deep=True)


def _discover_experience_records(owner: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    studies: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []
    try:
        with connect_records("enterprise_full_workspace.db", timeout=10) as conn:
            rows = conn.execute(
                "SELECT study_id,research_id,title,methodology,module,updated_at FROM experience_research_studies WHERE owner=? ORDER BY updated_at DESC LIMIT 100",
                (owner,),
            ).fetchall()
            for row in rows:
                studies.append({
                    "study_id": row[0],
                    "research_id": row[1],
                    "title": row[2],
                    "methodology": row[3],
                    "module": row[4],
                    "updated_at": row[5],
                })
            rows = conn.execute(
                "SELECT decision_id,title,module,status,created_at,updated_at FROM experience_decisions WHERE owner=? ORDER BY updated_at DESC LIMIT 100",
                (owner,),
            ).fetchall()
            for row in rows:
                decisions.append({
                    "decision_id": row[0],
                    "title": row[1],
                    "module": row[2],
                    "status": row[3],
                    "created_at": row[4],
                    "updated_at": row[5],
                })
            # Include governed platform Decision Center records when present.
            try:
                platform_rows = conn.execute(
                    "SELECT decision_id,title,module,status,created_at,created_at FROM platform_decisions WHERE created_by=? ORDER BY created_at DESC LIMIT 100",
                    (owner,),
                ).fetchall()
                for row in platform_rows:
                    decisions.append({
                        "decision_id": row[0],
                        "title": row[1],
                        "module": row[2],
                        "status": row[3],
                        "created_at": row[4],
                        "updated_at": row[5],
                    })
            except Exception:
                pass

            # Include Experiment Engine runs from the platform experiment ledger.
            try:
                experiment_rows = conn.execute(
                    "SELECT experiment_id,name,module,created_by,created_at FROM platform_experiments WHERE created_by=? ORDER BY created_at DESC LIMIT 100",
                    (owner,),
                ).fetchall()
                for row in experiment_rows:
                    studies.append({
                        "study_id": row[0],
                        "research_id": row[0],
                        "title": row[1],
                        "methodology": "Platform experiment run",
                        "module": row[2],
                        "updated_at": row[4],
                    })
            except Exception:
                pass

            # De-duplicate records across the legacy and platform stores.
            studies = list({str(x["study_id"]): x for x in studies}.values())
            decisions = list({str(x["decision_id"]): x for x in decisions}.values())

    except Exception:
        pass
    return studies, decisions


def _link_rows(module: str, df: pd.DataFrame, columns: dict[str, list[Any]], found: dict[str, list[str]]) -> list[str]:
    """Link two names when a row of the table holds both, for every two kinds. Returns what was left out."""
    kinds = [(kind, col, place) for kind in CANONICAL_LIFECYCLE if kind in _THINGS and kind != "Process" for place, col in enumerate(columns[kind])]
    left_out = []
    for (left, left_col, left_place), (right, right_col, right_place) in combinations(kinds, 2):
        if left == right:
            continue
        pairs = pd.concat([_names(df[left_col]), _names(df[right_col])], axis=1, join="inner").drop_duplicates()
        known = pairs[pairs.iloc[:, 0].isin(found[left]) & pairs.iloc[:, 1].isin(found[right])]
        if len(known) > _PAIRS_TAKEN:
            left_out.append(f"{len(known):,} pairs of {left_col} and {right_col}, {_PAIRS_TAKEN} linked")
        # A second column of a kind, such as a backup machine, says something else than the first. The link names it.
        which = f" ({left_col}, {right_col})" if left_place or right_place else ""
        for one, two in known.head(_PAIRS_TAKEN).itertuples(index=False, name=None):
            _upsert_edge(
                stable_id(left, one, f"{module}|canonical|{left}|{one}"), stable_id(right, two, f"{module}|canonical|{right}|{two}"),
                f"{left.lower()} and {right.lower()} in the same row{which}", "Observed", {"fields": [str(left_col), str(right_col)]},
            )
    return left_out


def _take_over_removals(owner: str) -> None:
    """Take out what was removed in another session. An older snapshot of the workspace does not know about it."""
    from shoir_enterprise_layer import canonical_entities_frame, canonical_relationships_frame

    keys, removed, workspace = _keys(), ensure_removed(), _workspace_name()
    entities = canonical_entities_frame(owner, workspace, limit=5000, include_removed=True, status="Removed")
    relationships = canonical_relationships_frame(owner, workspace, limit=10000, include_removed=True, status="Removed")
    if entities.empty and relationships.empty:
        return
    from shoir_enterprise_layer import canonical_entity_id

    nodes, edges = st.session_state[keys["nodes"]], st.session_state[keys["edges"]]
    unsaved = set(removed.get("back_unsaved") or [])  # Put back here while the store could not be written.
    known = {node["node_id"] for node in removed["nodes"]}
    ids: dict[str, str] = {}
    for row in entities.to_dict("records"):
        node = _stored_node(row)
        ids[str(row["entity_id"])] = node["node_id"]
        if node["node_id"] not in unsaved and node["node_id"] not in known:
            removed["nodes"].append(node)
    gone = {node["node_id"] for node in removed["nodes"]}
    if not relationships.empty:  # A new session does not know the entries of a removed link yet.
        for row in canonical_entities_frame(owner, workspace, limit=5000).to_dict("records"):
            ids[str(row["entity_id"])] = _stored_node(row)["node_id"]
    for node in [*nodes, *removed["nodes"]]:
        ids[canonical_entity_id(owner, workspace, str(node["node_type"]), str(node["name"]), str(node.get("source", "")))] = node["node_id"]
    known = {edge["edge_id"] for edge in removed["edges"]}
    for row in relationships.to_dict("records"):
        source, target = ids.get(str(row["source_entity_id"])), ids.get(str(row["target_entity_id"]))
        if not source or not target or _made_up(row):
            continue
        edge = _stored_edge(row, source, target)
        if edge["edge_id"] not in unsaved and edge["edge_id"] not in known:
            removed["edges"].append(edge)
    cut = {edge["edge_id"] for edge in removed["edges"]}
    loose = [{**edge, "with_entry": True} for edge in edges if edge["edge_id"] not in cut and gone & {edge["source_id"], edge["target_id"]}]
    removed["edges"].extend(loose)
    cut |= {edge["edge_id"] for edge in loose}
    st.session_state[keys["nodes"]] = [node for node in nodes if node["node_id"] not in gone]
    st.session_state[keys["edges"]] = [edge for edge in edges if edge["edge_id"] not in cut]


def sync_workspace_to_thread(owner: str, active_module: str | None = None) -> dict[str, int]:
    """Harvest safe workspace evidence into a canonical traceability graph."""
    ensure_thread_state(owner)
    keys = _keys()
    if not st.session_state.get(keys["sync"]) and not st.session_state[keys["nodes"]] and not ensure_removed()["nodes"]:
        # A sync from another page: without the stored thread, the links of a row that was corrected since would stay in the store.
        _restore_thread_from_canonical_store(owner, _workspace_name())
    try:
        _take_over_removals(owner)
        store_read = True
    except Exception:
        store_read = False  # Without the removals of other sessions nothing is written over them.
    st.session_state["_thread_store_away"] = True  # Until everything is written.
    present: dict[str, set[tuple[str, str]]] = {}
    left_out: dict[str, list[str]] = {}
    dataset_ids: list[str] = []
    process_by_module: dict[str, str] = {}
    kpi_count = 0
    model_count = 0

    for module, df in _safe_workspace_frames():
        if active_module and module != active_module:
            # Keep previously synchronized modules; only harvest this active
            # module during scoped refreshes.
            continue

        if module not in present:
            # Links of a corrected row must not stay. The rows that are there now bring theirs back.
            present[module], left_out[module] = set(), []
            sources = {node["node_id"]: node.get("source", "") for node in st.session_state[_keys()["nodes"]]}
            st.session_state[_keys()["edges"]] = [
                edge for edge in st.session_state[_keys()["edges"]]
                if not _from_table(edge["relation"], edge.get("metadata"), (sources.get(edge["source_id"], ""), sources.get(edge["target_id"], "")), [module])
            ]
        original, df = list(df.columns), _single_headings(df.reset_index(drop=True))  # Two tables put together can repeat their row labels.
        types = {col: thread_type(name)[0] for col, name in zip(df.columns, original)}
        naming = {col for col, name in zip(df.columns, original) if _names_a_thing(name)}
        columns = {kind: [col for col in df.columns if types[col] == kind and (kind not in _THINGS or col in naming)] for kind in CANONICAL_LIFECYCLE}
        source_key = f"{module}|workspace"
        dataset_id = _upsert_node(
            "Dataset",
            f"{module} dataset",
            source_key,
            module,
            metadata={"rows": int(len(df)), "columns": int(len(df.columns)), "column_names": [str(c) for c in df.columns[:80]]},
        )
        dataset_ids.append(dataset_id)

        process_id = process_by_module.get(module) or _upsert_node("Process", module, f"module:{module}", module)
        process_by_module[module] = process_id
        _upsert_edge(dataset_id, process_id, "feeds process")

        canonical_by_type: dict[str, list[str]] = {}
        for node_type in CANONICAL_LIFECYCLE:
            if node_type == "Process":
                values = [module]
                matched_cols = []
            else:
                matched_cols = columns[node_type]
                everything = list(dict.fromkeys(name for col in matched_cols for name in _names(df[col])))
                values = list(dict.fromkeys(name for col in matched_cols[:_COLUMNS_TAKEN] for name in _names(df[col]).drop_duplicates().head(_NAMES_TAKEN)))[:_NAMES_TAKEN]
                present[module] |= {(node_type, name[:180]) for name in everything}
                if len(everything) > len(values):
                    left_out[module].append(f"{len(everything):,} names of the kind {node_type}, {len(values)} taken")
            canonical_by_type[node_type] = values
            for value in values:
                node_id = _upsert_node(
                    node_type,
                    value,
                    f"{module}|canonical|{node_type}|{value}",
                    module,
                    status="Observed",
                    metadata={"canonical": True, "fields": [str(col) for col in matched_cols[:_COLUMNS_TAKEN]]},
                )
                if node_type != "Process":
                    _upsert_edge(dataset_id, node_id, f"contains {node_type.lower()}")
                _upsert_edge(process_id, node_id, f"uses {node_type.lower()}")
                if node_type == "Asset":
                    _upsert_edge(node_id, process_id, "participates in")

        left_out[module] += _link_rows(module, df, {kind: cols[:_COLUMNS_TAKEN] for kind, cols in columns.items()}, canonical_by_type)
        for node in st.session_state[_keys()["nodes"]]:
            if node["node_id"] == dataset_id:
                node["metadata"]["left_out"] = left_out[module]

        numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
        present[module] |= {("KPI", str(col)[:180]) for col in df.columns}
        for col in numeric_cols[:12]:
            kpi_id = _upsert_node(
                "KPI",
                str(col),
                f"{module}|kpi|{col}",
                module,
                metadata={"dtype": str(df[col].dtype)},
            )
            _upsert_edge(process_id, kpi_id, "produces KPI")
            _upsert_edge(dataset_id, kpi_id, "measures")
            kpi_count += 1

        result_keys = [
            key for key in sorted(st.session_state.keys(), key=str)  # Streamlit's own order is random.
            if not str(key).startswith(("_", "password", "token", "secret", "otp"))
            and any(term in str(key).lower() for term in ("result", "forecast", "optimization", "model", "schedule", "prediction"))
        ]
        module_result_keys = [k for k in result_keys if module.lower().split()[0] in str(k).lower()]
        if module_result_keys or numeric_cols:
            source = module_result_keys[0] if module_result_keys else f"module:{module}"
            model_status = "Observed" if module_result_keys else "Inferred"
            model_id = _upsert_node("Model", f"{module} analytical model", source, module, status=model_status)
            model_count += 1
            for col in numeric_cols[:4]:
                _upsert_edge(_stable_kpi_for(module, col), model_id, "supports model", "Inferred", {"basis": "same module"})

    for node in st.session_state[_keys()["nodes"]]:
        module, source = node["module"], str(node.get("source", ""))
        if module in present and source.startswith(f"{module}|") and node["node_type"] not in {"Dataset", "Process"} and (node["node_type"], str(node["name"]).strip()) not in present[module]:
            node["status"] = NOT_IN_TABLE

    studies, decisions = _discover_experience_records(owner)

    experiment_ids: list[str] = []
    for study in studies:
        experiment_id = _upsert_node(
            "Experiment",
            study["title"],
            study["study_id"],
            study.get("module", "") or "Experiment Lab",
            status="Observed",
            metadata={"research_id": study["research_id"], "methodology": study["methodology"]},
        )
        experiment_ids.append(experiment_id)

    decision_ids: list[str] = []
    for decision in decisions:
        decision_id = _upsert_node(
            "Decision",
            decision["title"],
            decision["decision_id"],
            decision.get("module", ""),
            status=decision["status"],
            metadata={"decision_id": decision["decision_id"]},
        )
        decision_ids.append(decision_id)

        # Explicitly represent outcome state. "Pending" is not an invented
        # result; it makes the missing verification step visible.
        outcome_id = _upsert_node(
            "Outcome",
            f"Outcome verification · {decision['title']}",
            f"{decision['decision_id']}|outcome",
            decision.get("module", ""),
            status="Pending verification",
            metadata={"decision_id": decision["decision_id"]},
        )
        _upsert_edge(decision_id, outcome_id, "has outcome")

    # Link the canonical spine using observed nodes and module affinity.
    nodes = st.session_state[_keys()["nodes"]]
    for module in process_by_module:
        process_id = process_by_module[module]
        module_kpis = [n for n in nodes if n["node_type"] == "KPI" and n["module"] == module]
        module_models = [n for n in nodes if n["node_type"] == "Model" and n["module"] == module]
        module_experiments = [n for n in nodes if n["node_type"] == "Experiment" and (not n["module"] or n["module"] == module)]
        module_decisions = [n for n in nodes if n["node_type"] == "Decision" and (not n["module"] or n["module"] == module)]

        for kpi in module_kpis[:6]:
            for model in module_models[:2]:
                _upsert_edge(kpi["node_id"], model["node_id"], "feeds model", "Inferred", {"basis": "same module"})
        for model in module_models[:2]:
            for experiment in module_experiments[:3]:
                _upsert_edge(model["node_id"], experiment["node_id"], "tested by experiment", "Inferred", {"basis": "same module"})
            for decision in module_decisions[:3]:
                _upsert_edge(model["node_id"], decision["node_id"], "supports decision", "Inferred", {"basis": "same module"})
        for experiment in module_experiments[:3]:
            for decision in module_decisions[:3]:
                _upsert_edge(experiment["node_id"], decision["node_id"], "informs decision", "Inferred", {"basis": "same module"})

    edges = st.session_state[_keys()["edges"]]
    edges[:] = [edge for edge in edges if not _made_up(edge)]
    workspace = _workspace_name()

    # Durable canonical store is the source of truth; session state is a cache.
    try:
        from shoir_enterprise_layer import record_canonical_event
        if not store_read:
            raise RuntimeError("The record store could not be read.")
        entity_count, relationship_count = _store(owner, nodes, edges)
        ensure_removed().pop("back_unsaved", None)
        late = set(ensure_removed().get("gone_unsaved") or [])  # Removed here while the store could not be written.
        _store(owner, [node for node in ensure_removed()["nodes"] if node["node_id"] in late], [edge for edge in ensure_removed()["edges"] if edge["edge_id"] in late], removed=True)
        ensure_removed().pop("gone_unsaved", None)
        _retire(owner, workspace, nodes, edges, present)
        record_canonical_event(
            owner,
            "digital_thread_sync",
            {
                "project_id": st.session_state[_keys()["project"]].get("project_id", "global-thread"),
                "module": active_module or "global",
                "entity_count": entity_count,
                "relationship_count": relationship_count,
                "canonical_lifecycle": CANONICAL_LIFECYCLE,
            },
            workspace=workspace,
        )
        st.session_state["_thread_store_away"] = False
    except Exception:
        # The graph remains available in-session if a persistence backend is temporarily unavailable.
        pass

    try:
        from shoir_enterprise_layer import record_artifact
        if not store_read:
            raise RuntimeError("The record store could not be read.")
        record_artifact(
            owner,
            "digital_thread_state",
            st.session_state[_keys()["project"]].get("project_id", "global-thread"),
            {
                "project": st.session_state[_keys()["project"]],
                "nodes": nodes,
                "edges": st.session_state[_keys()["edges"]],
                "removed": ensure_removed(),
                "canonical_lifecycle": CANONICAL_LIFECYCLE,
                "version": int(st.session_state.get(_keys()["version"], 1)) + 1,
            },
            workspace,
        )
    except Exception:
        pass

    st.session_state[_keys()["sync"]] = _now()
    st.session_state[_keys()["version"]] = int(st.session_state.get(_keys()["version"], 1)) + 1
    st.session_state[_keys()["project"]]["updated_at"] = _now()
    return {
        "datasets": len({n["node_id"] for n in nodes if n["node_type"] == "Dataset"}),
        "assets": len({n["node_id"] for n in nodes if n["node_type"] == "Asset"}),
        "processes": len({n["node_id"] for n in nodes if n["node_type"] == "Process"}),
        "kpis": kpi_count,
        "models": model_count,
        "experiments": len(experiment_ids),
        "decisions": len(decision_ids),
        "outcomes": len({n["node_id"] for n in nodes if n["node_type"] == "Outcome"}),
        "edges": len(st.session_state[_keys()["edges"]]),
        "left out": sum(len(texts) for texts in left_out.values()),
    }


def _store(owner: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]], *, removed: bool = False) -> tuple[int, int]:
    """Write entries and links to the durable store. A removed one keeps its record, with the status Removed."""
    from shoir_enterprise_layer import canonical_entity_id, upsert_canonical_entity, upsert_canonical_relationship

    workspace, removed_ids = _workspace_name(), {node["node_id"] for node in nodes}
    for node in nodes:
        upsert_canonical_entity(
            owner, str(node.get("node_type", "Entity")), str(node.get("name", "")), str(node.get("source", "")),
            state={**node, "thread_node_id": node.get("node_id")},
            status="Removed" if removed else str(node.get("status", "Observed")), workspace=workspace,
        )
    everyone = [*st.session_state[_keys()["nodes"]], *ensure_removed()["nodes"], *(node for node in nodes if node["node_id"] in removed_ids)]
    entity = {str(node["node_id"]): canonical_entity_id(owner, workspace, str(node.get("node_type", "Entity")), str(node.get("name", "")), str(node.get("source", ""))) for node in everyone}
    count = 0
    for edge in edges:
        source, target = entity.get(str(edge.get("source_id"))), entity.get(str(edge.get("target_id")))
        if source and target:
            count += 1
            upsert_canonical_relationship(
                owner, source, target, str(edge.get("relation", "Linked")), status="Removed" if removed else str(edge.get("status", "Linked")),
                metadata={**(edge.get("metadata") or {}), "status": edge.get("status", "Linked"), **({"with_entry": True} if edge.get("with_entry") else {})}, workspace=workspace,
            )
    return len(nodes), count


def _retire(owner: str, workspace: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]], modules: Iterable[str]) -> None:
    """Mark links in the durable store that no table holds: made up by an earlier version, or from a row that was changed since."""
    from shoir_enterprise_layer import canonical_entities_frame, canonical_entity_id, canonical_relationships_frame, upsert_canonical_relationship

    stored = canonical_entities_frame(owner, workspace, limit=5000)
    sources = dict(zip(stored["entity_id"].astype(str), stored["source"]))
    ids = {node["node_id"]: canonical_entity_id(owner, workspace, str(node["node_type"]), str(node["name"]), str(node.get("source", ""))) for node in nodes}
    removed = ensure_removed()["edges"]  # Another browser may have put these back. This one cannot judge them, nor links of entries that it does not hold.
    current = {(ids.get(edge["source_id"]), ids.get(edge["target_id"]), str(edge["relation"])[:180]) for edge in [*edges, *removed]}
    held = set(ids.values())
    for row in canonical_relationships_frame(owner, workspace, limit=10000).to_dict("records"):
        link = str(row["source_entity_id"]), str(row["target_entity_id"]), str(row["relation"])
        try:
            metadata = json.loads(row.get("metadata_json") or "{}")
        except (TypeError, ValueError):
            metadata = {}
        if _made_up(row) or (link not in current and {link[0], link[1]} <= held and _from_table(link[2], metadata, (sources.get(link[0], ""), sources.get(link[1], "")), modules)):
            upsert_canonical_relationship(owner, *link, status="Outdated", metadata=metadata, workspace=workspace)


def _changed(owner: str, event: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]], *, removed: bool) -> bool:
    if not nodes and not edges:
        return True
    keys = _keys()
    st.session_state[keys["project"]]["updated_at"] = _now()
    st.session_state[keys["version"]] = int(st.session_state.get(keys["version"], 1)) + 1
    try:
        from shoir_enterprise_layer import record_canonical_event
        _store(owner, nodes, edges, removed=removed)
        record_canonical_event(owner, event, {"entries": [list(_entry(node)) for node in nodes], "links": len(edges)}, workspace=_workspace_name())
        return True
    except Exception:
        return False


def remove_from_thread(owner: str, nodes: Iterable[tuple[str, str, str]] = (), edges: Iterable[str] = ()) -> bool:
    """Take wrong entries, with their links, and wrong links out of the thread. A sync does not add them again.

    Entries are given as (type, name, module). Returns whether the durable store has taken the change too.
    """
    keys, removed = ensure_thread_state(owner), ensure_removed()
    entries, links = {tuple(entry) for entry in nodes}, set(edges)
    gone = [node for node in st.session_state[keys["nodes"]] if _entry(node) in entries]
    ids = {node["node_id"] for node in gone}
    cut = [edge for edge in st.session_state[keys["edges"]] if edge["edge_id"] in links or ids & {edge["source_id"], edge["target_id"]}]
    cut_ids = {edge["edge_id"] for edge in cut}
    st.session_state[keys["nodes"]] = [node for node in st.session_state[keys["nodes"]] if node["node_id"] not in ids]
    st.session_state[keys["edges"]] = [edge for edge in st.session_state[keys["edges"]] if edge["edge_id"] not in cut_ids]
    removed["nodes"] = [*removed["nodes"], *gone]
    removed["back_unsaved"] = [one for one in removed.get("back_unsaved") or [] if one not in ids | cut_ids]
    # Links that went with an entry are noted as such: they come back with it, the others only when asked for.
    cut = [{**edge, "with_entry": edge["edge_id"] not in links} for edge in cut]
    removed["edges"] = [*removed["edges"], *cut]
    stored = _changed(owner, "digital_thread_removed", gone, cut, removed=True)
    if not stored:
        removed["gone_unsaved"] = [*(removed.get("gone_unsaved") or []), *ids, *cut_ids]
    return stored


def put_back(owner: str, nodes: Iterable[tuple[str, str, str]] = (), edges: Iterable[str] = ()) -> bool:
    """Undo a removal. A link comes back only when both of its ends are in the thread."""
    keys, removed = ensure_thread_state(owner), ensure_removed()
    entries, links = {tuple(entry) for entry in nodes}, set(edges)
    back = [node for node in removed["nodes"] if _entry(node) in entries]
    present = {node["node_id"] for node in [*st.session_state[keys["nodes"]], *back]}
    ids = {node["node_id"] for node in back}
    joined = [edge for edge in removed["edges"] if {edge["source_id"], edge["target_id"]} <= present
              and (edge["edge_id"] in links or (edge.get("with_entry") and ids & {edge["source_id"], edge["target_id"]}))]
    joined_ids = {edge["edge_id"] for edge in joined}
    removed["nodes"] = [node for node in removed["nodes"] if node["node_id"] not in ids]
    removed["edges"] = [edge for edge in removed["edges"] if edge["edge_id"] not in joined_ids]
    removed["gone_unsaved"] = [one for one in removed.get("gone_unsaved") or [] if one not in ids | joined_ids]
    joined = [{name: value for name, value in edge.items() if name != "with_entry"} for edge in joined]
    st.session_state[keys["nodes"]] = [*st.session_state[keys["nodes"]], *back]
    st.session_state[keys["edges"]] = [*st.session_state[keys["edges"]], *joined]
    stored = _changed(owner, "digital_thread_put_back", back, joined, removed=False)
    if not stored:
        removed["back_unsaved"] = [*(removed.get("back_unsaved") or []), *ids, *joined_ids]
    return stored


def _restore_thread_from_artifact(owner: str, workspace: str = "default") -> bool:
    """Recover the most recent durable Digital Thread snapshot into session state."""
    try:
        from shoir_enterprise_layer import list_artifacts
        table = list_artifacts(owner, "digital_thread_state", workspace, limit=1)
        if table.empty or "payload_json" not in table.columns:
            return False
        raw = table.iloc[0]["payload_json"]
        payload = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
        project = payload.get("project")
        nodes = payload.get("nodes")
        edges = payload.get("edges")
        if not isinstance(project, dict) or not isinstance(nodes, list) or not isinstance(edges, list):
            return False
        keys = ensure_thread_state(owner)
        if st.session_state.get(keys["nodes"]) or st.session_state.get(keys["edges"]):
            return False
        st.session_state[keys["project"]] = project
        st.session_state[keys["nodes"]] = nodes
        st.session_state[keys["edges"]] = [edge for edge in edges if not _made_up(edge)]
        if isinstance(payload.get("removed"), dict):
            st.session_state[keys["removed"]] = {name: list(payload["removed"].get(name) or []) for name in ("nodes", "edges")}
        st.session_state[keys["sync"]] = project.get("updated_at", _now())
        st.session_state[keys["version"]] = int(payload.get("version", 1))
        return True
    except Exception:
        return False


def _stored_node(row: dict[str, Any]) -> dict[str, Any]:
    try:
        payload = json.loads(row.get("state_json") or "{}")
    except Exception:
        payload = {}
    return {
        "node_id": payload.get("thread_node_id") or row["entity_id"],
        "node_type": str(row.get("entity_type", "Entity")),
        "name": str(row.get("name", "")),
        "source": str(row.get("source", "")),
        "module": str(payload.get("module", "")),
        "status": str(payload.get("status") or "Observed") if row.get("status") == "Removed" else str(row.get("status", "Observed")),
        "metadata": payload.get("metadata", {}),
        "updated_at": str(row.get("updated_at") or row.get("created_at") or _now()),
    }


def _stored_edge(row: dict[str, Any], source: str, target: str) -> dict[str, Any]:
    """The link as the session keeps it. A removed one says whether it went with its entry."""
    try:
        metadata = json.loads(row.get("metadata_json") or "{}")
    except Exception:
        metadata = {}
    before, with_entry = str(metadata.pop("status", "") or "Linked"), bool(metadata.pop("with_entry", False))
    gone, relation = str(row.get("status", "Linked")) == "Removed", str(row.get("relation", "Linked"))
    return {
        "edge_id": _edge_id(source, target, relation), "source_id": source, "target_id": target, "relation": relation,
        "status": before if gone else str(row.get("status", "Linked")), "metadata": metadata,
        "updated_at": str(row.get("updated_at") or row.get("created_at") or _now()), **({"with_entry": with_entry} if gone else {}),
    }


def _restore_thread_from_canonical_store(owner: str, workspace: str = "default") -> bool:
    """Restore the canonical Digital Thread from durable entities/relationships."""
    try:
        from shoir_enterprise_layer import canonical_entities_frame, canonical_relationships_frame
        entities = canonical_entities_frame(owner, workspace, limit=5000, include_removed=True)
        relationships = canonical_relationships_frame(owner, workspace, limit=10000, include_removed=True)
        if entities.empty:
            return False
        keys = ensure_thread_state(owner)
        nodes: list[dict[str, Any]] = []
        removed: dict[str, list[dict[str, Any]]] = {"nodes": [], "edges": []}
        canonical_to_thread = {}
        for row in entities.to_dict("records"):
            thread_node = _stored_node(row)
            (removed["nodes"] if row.get("status") == "Removed" else nodes).append(thread_node)
            canonical_to_thread[str(row["entity_id"])] = thread_node["node_id"]

        edges = []
        for row in relationships.to_dict("records"):
            source = canonical_to_thread.get(str(row.get("source_entity_id")))
            target = canonical_to_thread.get(str(row.get("target_entity_id")))
            if not source or not target or _made_up(row):
                continue
            (removed["edges"] if row.get("status") == "Removed" else edges).append(_stored_edge(row, source, target))
        st.session_state[keys["nodes"]] = nodes
        st.session_state[keys["edges"]] = edges
        st.session_state[keys["removed"]] = removed
        st.session_state[keys["sync"]] = _now()
        st.session_state[keys["version"]] = max(1, int(st.session_state.get(keys["version"], 1)))
        if nodes:
            st.session_state[keys["project"]]["updated_at"] = _now()
        return bool(nodes or removed["nodes"])  # An emptied thread is a thread too, or an older copy would come back.
    except Exception:
        return False


def canonical_flow_figure(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> go.Figure | None:
    """Plot only observed canonical lifecycle objects; never create measurements."""
    allowed = set(CANONICAL_LIFECYCLE)
    selected = [node for node in nodes if node.get("node_type") in allowed]
    if not selected or not edges:
        return None
    index = {node["node_id"]: idx for idx, node in enumerate(selected)}
    labels = [f"{node['node_type']} · {str(node.get('name', ''))[:36]}" for node in selected]
    sources, targets, values = [], [], []
    for edge in edges:
        if edge.get("source_id") in index and edge.get("target_id") in index:
            sources.append(index[edge["source_id"]])
            targets.append(index[edge["target_id"]])
            values.append(1)
    if not sources:
        return None
    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node={"label": labels, "pad": 12, "thickness": 14},
        link={"source": sources, "target": targets, "value": values},
    ))
    fig.update_layout(title="Canonical Industrial Decision Flow", height=620, margin={"l":10,"r":10,"t":60,"b":10})
    return fig

def _stable_kpi_for(module: str, col: str) -> str:
    return stable_id("KPI", str(col), f"{module}|kpi|{col}")


def node_frame() -> pd.DataFrame:
    ensure_thread_state("")
    rows = st.session_state[_keys()["nodes"]]
    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=["node_id", "node_type", "name", "source", "module", "status", "updated_at"])
    out["metadata"] = out["metadata"].map(lambda value: json.dumps(value, default=str, ensure_ascii=False))
    return out


def edge_frame() -> pd.DataFrame:
    ensure_thread_state("")
    rows = st.session_state[_keys()["edges"]]
    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=["edge_id", "source_id", "target_id", "relation", "status", "updated_at"])
    out["metadata"] = out["metadata"].map(lambda value: json.dumps(value, default=str, ensure_ascii=False))
    return out


def _layered_positions(nodes: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
    positions: dict[str, tuple[float, float]] = {}
    buckets = {kind: [n for n in nodes if n["node_type"] == kind] for kind in THREAD_TYPES}
    for layer_index, kind in enumerate(THREAD_TYPES):
        items = buckets[kind]
        for idx, node in enumerate(items):
            x = float(layer_index)
            if len(items) == 1:
                y = 0.0
            else:
                y = (idx - (len(items) - 1) / 2) / max(1.0, len(items) - 1) * 10.0
            positions[node["node_id"]] = (x, y)
    return positions


def network_figure(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], title: str = "Global Digital Thread") -> go.Figure | None:
    if not nodes:
        return None
    positions = _layered_positions(nodes)
    fig = go.Figure()

    for edge in edges:
        if edge["source_id"] not in positions or edge["target_id"] not in positions:
            continue
        x0, y0 = positions[edge["source_id"]]
        x1, y1 = positions[edge["target_id"]]
        fig.add_trace(go.Scatter(
            x=[x0, x1, None],
            y=[y0, y1, None],
            mode="lines",
            line=dict(width=1.5),
            hoverinfo="none",
            showlegend=False,
        ))

    for kind in THREAD_TYPES:
        subset = [n for n in nodes if n["node_type"] == kind]
        if not subset:
            continue
        xs, ys, labels, hover = [], [], [], []
        for node in subset:
            x, y = positions[node["node_id"]]
            xs.append(x)
            ys.append(y)
            labels.append(node["name"][:28])
            hover.append(f"{kind} · {node['name']}<br>Status: {node.get('status','')}")
        fig.add_trace(go.Scatter(
            x=xs,
            y=ys,
            mode="markers+text",
            text=labels,
            textposition="middle right",
            hovertext=hover,
            hoverinfo="text",
            marker=dict(size=18),
            name=kind,
        ))

    fig.update_layout(
        title=title,
        height=650,
        xaxis=dict(
            tickmode="array",
            tickvals=list(range(len(THREAD_TYPES))),
            ticktext=THREAD_TYPES,
            showgrid=False,
            zeroline=False,
            showline=False,
        ),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        margin=dict(l=20, r=20, t=55, b=20),
        template="plotly_white",
        legend_title_text="Thread layer",
    )
    return fig


def sankey_figure(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> go.Figure | None:
    if not edges:
        return None
    index = {n["node_id"]: i for i, n in enumerate(nodes)}
    labels = [f"{n['node_type']} · {n['name'][:34]}" for n in nodes]
    sources, targets, values = [], [], []
    for edge in edges:
        if edge["source_id"] in index and edge["target_id"] in index:
            sources.append(index[edge["source_id"]])
            targets.append(index[edge["target_id"]])
            values.append(1)
    if not sources:
        return None
    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node=dict(label=labels, pad=16, thickness=14),
        link=dict(source=sources, target=targets, value=values),
    ))
    fig.update_layout(title="Traceability Flow · Dataset to Outcome", height=560, margin=dict(l=10, r=10, t=55, b=10))
    return fig


def trace_from(node_id: str) -> list[dict[str, Any]]:
    """The entries that are linked with this one, each name once.

    "In the same row" is followed in both directions, but only one step: M1 and P1 share a row and P1 and A2 share another, which
    does not join M1 with A2. A link made by hand is followed forwards, and one step backwards from the chosen entry. A dataset or process names everything in it, so that is followed only from the dataset or process itself.
    """
    nodes = {n["node_id"]: n for n in st.session_state.get(_keys()["nodes"], [])}
    if node_id not in nodes:
        return []
    links: dict[tuple[str, str, str], list[tuple[tuple[str, str, str], str]]] = {}
    first: dict[tuple[str, str, str], dict[str, Any]] = {}
    for node in nodes.values():
        first.setdefault(_entry(node), node)
    first[_entry(nodes[node_id])] = nodes[node_id]
    for edge in st.session_state.get(_keys()["edges"], []):
        if edge["source_id"] in nodes and edge["target_id"] in nodes:
            source, target, relation = _entry(nodes[edge["source_id"]]), _entry(nodes[edge["target_id"]]), str(edge["relation"])
            kind = "" if (edge.get("metadata") or {}).get("by_hand") else "row" if _SAME_ROW.fullmatch(relation) else "belongs" if _BELONGS.fullmatch(relation) else ""
            links.setdefault(source, []).append((target, kind))
            by_hand = (edge.get("metadata") or {}).get("by_hand")
            if kind == "row" or by_hand:
                links.setdefault(target, []).append((source, "back" if by_hand else kind))
    start = _entry(nodes[node_id])
    found, waiting, seen = {start: None}, deque([(start, False)]), {(start, False)}
    while waiting:
        current, by_row = waiting.popleft()
        for target, kind in links.get(current, []):
            if kind == "back":
                if current == start:
                    found.setdefault(target, None)
                continue
            if (kind == "row" and by_row) or (kind == "belongs" and current != start) or (target, kind == "row") in seen:
                continue
            seen.add((target, kind == "row"))
            found.setdefault(target, None)
            waiting.append((target, kind == "row"))
    return [first[entry] for entry in found]


def _export_bundle(project: dict[str, Any], nodes: pd.DataFrame, edges: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    manifest = {
        "project": project,
        "contract": ["Dataset", "Asset", "Process", "KPI", "Model", "Experiment", "Decision", "Outcome"],
        "generated_at": _now(),
        "node_count": int(len(nodes)),
        "edge_count": int(len(edges)),
    }
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", json.dumps(project, indent=2, default=str).encode("utf-8"))
        zf.writestr("digital_thread_nodes.csv", safe_csv(nodes, index=False).encode("utf-8"))
        zf.writestr("digital_thread_edges.csv", safe_csv(edges, index=False).encode("utf-8"))
        zf.writestr("manifest.json", json.dumps(manifest, indent=2).encode("utf-8"))
    return buf.getvalue()


def _render_corrections(username: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
    """Remove wrong entries and links, and put them back."""
    def act(work: Any, node_key: str, edge_key: str, said: str) -> None:
        chosen, links = st.session_state.get(node_key) or [], st.session_state.get(edge_key) or []
        if not chosen and not links:
            st.session_state["_thread_notice"] = ("warning", "Choose an entry or a link first.")
            return
        stored = work(username, nodes=chosen, edges=links)
        st.session_state["_thread_notice"] = ("success", said) if stored else ("warning", f"{said} It could not be written to the record store. It is part of your workspace from the next save on.")
        st.session_state[node_key], st.session_state[edge_key] = [], []

    st.markdown("### Correct wrong entries")
    st.caption("A removed entry leaves the thread with its links, and a sync does not add it again. Your tables are not changed. You can put it back at any time.")
    notice = st.session_state.pop("_thread_notice", None)
    if notice:
        getattr(st, notice[0])(notice[1])
    removed = ensure_removed()
    name = {node["node_id"]: f"{node['node_type']} · {node['name']}" for node in [*nodes, *removed["nodes"]]}

    def entry_label(entry: tuple[str, str, str]) -> str:
        return f"{entry[0]} · {entry[1]}" + (f" ({entry[2]})" if entry[2] else "")

    def pick(area: str, some_nodes: list[dict[str, Any]], some_edges: list[dict[str, Any]], what: str) -> None:
        text = {edge["edge_id"]: f"{name.get(edge['source_id'], '?')} → {name.get(edge['target_id'], '?')}: {edge['relation']}" for edge in some_edges}
        left, right = st.columns(2)
        left.multiselect(f"Entries to {what}", list(dict.fromkeys(_entry(node) for node in some_nodes)), format_func=entry_label, key=f"global_thread_{area}_nodes")
        right.multiselect(f"Links to {what}", list(text), format_func=text.get, key=f"global_thread_{area}_edges")

    pick("remove", nodes, edges, "remove")
    st.button("Remove from the thread", key="global_thread_remove", on_click=act,
              args=(remove_from_thread, "global_thread_remove_nodes", "global_thread_remove_edges", "Removed from the thread."))
    if removed["nodes"] or removed["edges"]:
        pick("back", removed["nodes"], [edge for edge in removed["edges"] if not edge.get("with_entry")], "put back")
        st.button("Put back", key="global_thread_back", on_click=act, args=(put_back, "global_thread_back_nodes", "global_thread_back_edges", "Put back into the thread."))


def render_global_project_digital_thread(module: str, username: str) -> None:
    keys = ensure_thread_state(username)
    project = st.session_state[keys["project"]]

    st.markdown("## 🌐 Global Project & Digital Thread")
    st.caption("One engineering project connects evidence across Shoir-IE instead of leaving datasets, analyses, decisions and outcomes in isolated modules.")

    p1, p2 = st.columns([1.5, 1])
    with p1:
        project["name"] = st.text_input("Project name", value=project.get("name", ""), key="global_thread_project_name")
        project["description"] = st.text_area("Project description", value=project.get("description", ""), height=75, key="global_thread_project_description")
    with p2:
        project["status"] = st.selectbox("Project status", ["Active", "On Hold", "Completed", "Archived"], index=["Active", "On Hold", "Completed", "Archived"].index(project.get("status", "Active")), key="global_thread_project_status")
        st.metric("Project ID", project.get("project_id", "—"))
    project["updated_at"] = _now()

    # First-open experience: recover durable canonical state before artifact/session state.
    if not st.session_state.get(keys["sync"]):
        workspace = _workspace_name()
        restored = _restore_thread_from_canonical_store(username, workspace)
        if not restored:
            _restore_thread_from_artifact(username, workspace)

    if not st.session_state.get(keys["sync"]):
        try:
            sync_workspace_to_thread(username, active_module=None)
        except Exception as exc:
            st.warning(f"The thread could not be made from your tables ({type(exc).__name__}). Your tables are not changed.")
    if st.session_state.get("_thread_store_away"):
        st.warning("The record store could not be used at the last sync. The thread is part of your workspace, but removals from another window can be missing. Sync again later.")

    c1, c2, c3, c4 = st.columns(4)
    nodes = node_frame()
    raw_nodes = st.session_state[keys["nodes"]]
    raw_edges = st.session_state[keys["edges"]]
    counts = {kind: sum(1 for n in raw_nodes if n["node_type"] == kind) for kind in THREAD_TYPES}
    c1.metric("Thread nodes", f"{len(raw_nodes):,}")
    c2.metric("Traceability links", f"{len(raw_edges):,}")
    c3.metric("Experiments + Decisions", f'{counts["Experiment"] + counts["Decision"]:,}')
    c4.metric("Last sync", st.session_state.get(keys["sync"]) or "Never")

    if st.button("🔄 Sync Entire Workspace into Digital Thread", type="primary", use_container_width=True, key="global_thread_sync"):
        with st.spinner("Harvesting datasets, assets, KPIs, models, experiments and decisions..."):
            stats = sync_workspace_to_thread(username)
        shoir_notices.success("Digital Thread synchronized: " + ", ".join(f"{k}={v}" for k, v in stats.items()))
        st.rerun()

    missing = [f"{node['module']}: {text}" for node in raw_nodes if node["node_type"] == "Dataset" for text in (node.get("metadata") or {}).get("left_out") or []]
    if missing:
        st.warning("The thread does not hold everything in your tables. " + "; ".join(missing[:8]) + (f"; and {len(missing) - 8} more" if len(missing) > 8 else "") + ".")

    tabs = st.tabs(["🧭 Overview", "🕸️ Thread Map", "🧬 Trace an Item", "🔗 Manage Links", "📦 Evidence"])

    with tabs[0]:
        st.markdown("### Canonical entity lifecycle")
        for row_start in range(0, len(THREAD_TYPES), 6):
            kinds = THREAD_TYPES[row_start : row_start + 6]
            step_cols = st.columns(len(kinds))
            for offset, kind in enumerate(kinds):
                idx = row_start + offset
                step_cols[offset].markdown(
                    f"<div class='sx-step'>{idx+1}. {kind}<br><small>{counts[kind]:,}</small></div>",
                    unsafe_allow_html=True,
                )

        missing_layers = [kind for kind in THREAD_TYPES if counts[kind] == 0]
        if missing_layers:
            st.info("Layers not populated yet: " + ", ".join(missing_layers) + ". Run a workspace sync or create the missing record explicitly.")
        else:
            st.success(f"✅ All {len(THREAD_TYPES)} canonical entity layers are represented in this project.")

        if raw_nodes:
            show_first(nodes, 300, use_container_width=True, hide_index=True)

    with tabs[1]:
        node_type_filter = st.multiselect("Thread layers", THREAD_TYPES, default=THREAD_TYPES, key="global_thread_layers")
        selected_ids = {n["node_id"] for n in raw_nodes if n["node_type"] in node_type_filter}
        filtered_nodes = [n for n in raw_nodes if n["node_id"] in selected_ids]
        filtered_edges = [e for e in raw_edges if e["source_id"] in selected_ids and e["target_id"] in selected_ids]
        fig = network_figure(filtered_nodes, filtered_edges)
        if fig is not None:
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No traceability graph yet. Sync the workspace to create the graph.")
        sankey = sankey_figure(filtered_nodes, filtered_edges)
        if sankey is not None:
            st.plotly_chart(sankey, use_container_width=True)

    with tabs[2]:
        if not raw_nodes:
            st.info("Sync the workspace first.")
        else:
            labels = {n["node_id"]: f"{n['node_type']} · {n['name']}" + (f" ({n['module']})" if n["module"] else "") for n in {_entry(n): n for n in reversed(raw_nodes)}.values()}
            selected_id = st.selectbox("Select any canonical thread item", list(labels.keys()), format_func=labels.get, key="global_thread_trace_node")
            traced = trace_from(selected_id)
            st.metric("Linked entries", max(0, len(traced) - 1))
            st.caption("Names from one table are listed when they share a row with the chosen entry. Links between two of the other names are not followed, "
                       "because they can come from other rows. An entry that you linked by hand brings the names that share a row with it. The same name in two modules is two entries. Do not use this list alone to decide a recall: a sync does not take every name of a long table.")
            if traced:
                show_first(pd.DataFrame(traced), 300, use_container_width=True, hide_index=True)

    with tabs[3]:
        st.markdown("### Add explicit traceability link")
        if raw_nodes:
            labels = {n["node_id"]: f"{n['node_type']} · {n['name']}" for n in raw_nodes}
            left, right = st.columns(2)
            with left:
                source_id = st.selectbox("Source node", list(labels.keys()), format_func=labels.get, key="global_thread_source")
            with right:
                target_id = st.selectbox("Target node", list(labels.keys()), format_func=labels.get, key="global_thread_target")
            relation = st.text_input("Relationship", value="depends on", key="global_thread_relation")
            if st.button("🔗 Create traceability link", use_container_width=True, key="global_thread_link"):
                if source_id == target_id:
                    st.warning("A node cannot link to itself.")
                else:
                    put_back(username, edges=[_edge_id(source_id, target_id, relation)])
                    _upsert_edge(source_id, target_id, relation, metadata={"by_hand": True})
                    st.session_state[keys["project"]]["updated_at"] = _now()
                    st.success("Traceability link created.")
        else:
            st.info("Sync the workspace first to populate nodes.")
        st.markdown("### Create a node manually")
        n1, n2, n3 = st.columns(3)
        with n1:
            node_type = st.selectbox("Type", THREAD_TYPES, key="global_thread_new_type")
        with n2:
            node_name = st.text_input("Name", key="global_thread_new_name")
        with n3:
            node_status = st.selectbox("Status", ["Observed", "Inferred", "Pending verification"], key="global_thread_new_status")
        if st.button("＋ Add node", use_container_width=True, key="global_thread_add_node"):
            if node_name.strip():
                entry = (node_type, node_name.strip()[:180], module[:180])
                put_back(username, nodes=[entry])
                if any(_entry(node) == entry for node in st.session_state[keys["nodes"]]):
                    st.info("This entry is in the thread already.")
                else:
                    _upsert_node(node_type, node_name.strip(), f"manual:{username}", module, node_status)
                    st.success("Node added to the project thread.")
            else:
                st.warning("Enter a node name first.")
        _render_corrections(username, raw_nodes, raw_edges)

    with tabs[4]:
        try:
            from shoir_upgrade import build_excel_report
            excel = build_excel_report(
                "Shoir-IE | Global Digital Thread",
                [("Nodes", nodes), ("Edges", edge_frame())],
            )
            st.download_button(
                "📊 Download Digital Thread Excel",
                excel,
                f"shoir_ie_{_slug(project.get('name','global_thread'))}_digital_thread.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        except Exception as exc:
            st.warning(f"Excel export unavailable: {exc}")

        bundle = _export_bundle(project, nodes, edge_frame())
        st.download_button(
            "📦 Download complete thread evidence bundle",
            bundle,
            f"shoir_ie_{_slug(project.get('name','global_thread'))}_digital_thread.zip",
            "application/zip",
            use_container_width=True,
        )

        st.markdown("### Traceability coverage")
        coverage = pd.DataFrame([{"Layer": kind, "Nodes": counts[kind], "Present": counts[kind] > 0} for kind in THREAD_TYPES])
        st.dataframe(coverage, use_container_width=True, hide_index=True)

    st.caption("Persistence: project metadata and Digital Thread nodes/links live in your workspace and are saved with it. A sync takes at most 40 names of a column and 200 links between two columns.")
