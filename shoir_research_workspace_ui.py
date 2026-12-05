"""Customer-facing, owner-scoped research project and linked-data workspace UI."""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import math
import re
import zlib
import zipfile
from datetime import datetime, timezone
from typing import Any, Mapping

import pandas as pd
import streamlit as st

from durable_account_store import durable_backend_configured
from shoir_ieom_project_store import (
    archive_project,
    compare_project_versions,
    create_project,
    delete_project,
    duplicate_project,
    export_project_bundle,
    import_project_bundle,
    list_projects,
    rename_project,
    restore_project_version,
    save_project_version,
)
from shoir_ieom_research import (
    PROVENANCE_TYPES,
    CONFIDENTIALITY_LEVELS,
    build_dataset_manifest,
)
from shoir_research_data import (
    JOIN_STATUS_COLUMN,
    LINEAGE_COLUMN,
    MAX_UPLOAD_BYTES,
    build_research_evidence_bundle,
    infer_column_roles,
    join_research_datasets,
    lineage_for_row,
    list_workbook_sheets,
    read_research_source,
    run_holdout_regression,
    run_two_group_analysis,
    run_before_after_analysis,
    run_correlation_analysis,
    safe_csv_bytes,
    summarize_numeric_columns,
    validate_research_dataset,
)
from workspace_persistence import load_user_workspace, save_user_workspace
from shoir_tool_registry import require_tool_access
from shoir_research_writing import (
    audit_manuscript,
    build_manuscript_docx,
    format_apa7_reference,
    audit_apa7_references,
)
from shoir_validation_center import (
    validate_project_evidence_integrity,
    validate_analysis_reproducibility,
)




PROJECTS_KEY = "shoir_research_workspace_projects"
VAULT_KEY = "shoir_research_file_vault"
PREPARED_KEY = "shoir_research_prepared_tables"
LOADED_USER_KEY = "_shoir_research_project_loaded_user"
MAX_PROJECT_RAW_BYTES = 50 * 1024 * 1024
MAX_PROJECT_COMPRESSED_BYTES = 2 * 1024 * 1024
MAX_PROJECT_SOURCE_FILES = 20


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json_safe_value(value: Any) -> Any:
    """Convert NumPy/pandas scalars and non-finite numbers to strict JSON values."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    if hasattr(value, "item") and type(value).__module__.startswith("numpy"):
        try:
            return _json_safe_value(value.item())
        except Exception:
            return str(value)
    if isinstance(value, Mapping):
        return {str(key): _json_safe_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe_value(item) for item in value]
    if isinstance(value, pd.DataFrame):
        return _json_safe_value(value.to_dict(orient="records"))
    if isinstance(value, pd.Series):
        return _json_safe_value(value.to_dict())
    return str(value)


def _owner(username: str) -> str:
    value = str(username or "").strip()
    if not value or value.casefold() in {"guest", "guest visitor"}:
        raise PermissionError("Sign in to manage research projects.")
    return value.casefold()


def _retain_owner_workspace(owner: str, session_state: Any) -> None:
    """Remove stale research objects belonging to other owners on session switch."""
    owner_key = _owner(owner)
    projects = session_state.get(PROJECTS_KEY)
    if isinstance(projects, dict):
        owned = {
            str(project_id): project
            for project_id, project in projects.items()
            if isinstance(project, dict)
            and str(project.get("owner_lc") or "").casefold() == owner_key
        }
    else:
        owned = {}
    session_state[PROJECTS_KEY] = owned

    vault = session_state.get(VAULT_KEY)
    if isinstance(vault, dict):
        session_state[VAULT_KEY] = {
            str(file_id): record
            for file_id, record in vault.items()
            if isinstance(record, dict)
            and str(record.get("owner_lc") or "").casefold() == owner_key
        }
    else:
        session_state[VAULT_KEY] = {}

    referenced_prepared = {
        str(item.get("prepared_id"))
        for project in owned.values()
        for item in (project.get("content") or {}).get("prepared_datasets", [])
        if isinstance(item, dict) and item.get("prepared_id")
    }
    prepared = session_state.get(PREPARED_KEY)
    if isinstance(prepared, dict):
        session_state[PREPARED_KEY] = {
            prepared_id: value
            for prepared_id, value in prepared.items()
            if str(prepared_id) in referenced_prepared
        }
    else:
        session_state[PREPARED_KEY] = {}
    session_state["shoir_research_active_project_id"] = ""


def _ensure_loaded(username: str) -> None:
    owner = _owner(username)
    current_user = _owner(str(st.session_state.get("current_user") or ""))
    if (
        not bool(st.session_state.get("authenticated"))
        or owner != current_user
    ):
        raise PermissionError("Research workspace access requires the same authenticated account.")
    require_tool_access(str(st.session_state.get("user_tier") or "Starter"), "T090")
    if str(st.session_state.get(LOADED_USER_KEY) or "") == owner:
        return
    # Streamlit can reuse a browser session across logout/login. Remove stale
    # projects and file-vault entries before hydrating the next authenticated
    # user's workspace; owner checks remain enforced by each store operation.
    _retain_owner_workspace(owner, st.session_state)
    # The main application normally restores workspaces during login. This
    # one-time page-level load also supports the authenticated direct page.
    load_user_workspace(username, st.session_state)
    # Re-filter after hydration in case a malformed/legacy snapshot contains
    # objects for another owner.
    _retain_owner_workspace(owner, st.session_state)
    st.session_state[LOADED_USER_KEY] = owner


def _state_dict(key: str) -> dict[str, Any]:
    value = st.session_state.get(key)
    if not isinstance(value, dict):
        value = {}
        st.session_state[key] = value
    return value


def _persist(username: str) -> None:
    try:
        saved = bool(save_user_workspace(username, st.session_state))
    except Exception as exc:
        st.error(f"Research workspace save failed safely: {type(exc).__name__}: {exc}")
        return
    if durable_backend_configured() and saved:
        st.success("Project changes saved to the configured managed workspace.")
    elif saved:
        st.warning(
            "Changes were saved using local SQLite fallback only. This is not a durable cloud backup. "
            "Download the complete project archive before leaving or restarting the application."
        )
    else:
        st.error(
            "A persistent save could not be confirmed. Download the complete project archive before leaving this page."
        )


def _save_content(username: str, project_id: str, content: dict[str, Any], message: str) -> None:
    projects = _state_dict(PROJECTS_KEY)
    updated = save_project_version(
        projects,
        project_id,
        owner=username,
        content=content,
        message=message,
        now=_now(),
    )
    st.session_state[PROJECTS_KEY] = updated
    _persist(username)


def _project_label(project: dict[str, Any]) -> str:
    state = "Archived · " if project.get("archived") else ""
    return state + str(project.get("title") or "Untitled project")


def _get_project(projects: dict[str, Any], project_id: str, username: str) -> dict[str, Any]:
    from shoir_ieom_project_store import _owned_project  # owner check remains in the canonical store
    return dict(_owned_project(projects, project_id, username))


def _file_id(filename: str, raw: bytes) -> str:
    raw_name = str(filename or "").replace("\\", "/").split("/")[-1].strip()
    safe_name = re.sub(r"[^A-Za-z0-9._ -]+", "_", raw_name).strip(" .")
    if not safe_name:
        raise ValueError("Source filename has no safe characters.")
    digest = hashlib.sha256(raw).hexdigest()
    return hashlib.sha256((safe_name + "\0" + digest).encode("utf-8")).hexdigest()[:24]


def _vault_sizes(vault: dict[str, Any], username: str) -> tuple[int, int]:
    raw_total = 0
    compressed_total = 0
    for record in vault.values():
        if not isinstance(record, dict) or str(record.get("owner_lc") or "") != _owner(username):
            continue
        raw_total += int(record.get("raw_bytes") or 0)
        compressed_total += int(record.get("compressed_bytes") or 0)
    return raw_total, compressed_total


def _store_source_file(vault: dict[str, Any], username: str, filename: str, raw: bytes) -> str:
    if not raw:
        raise ValueError("Empty source file cannot be attached.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("A source file exceeds the 20 MiB per-file limit.")
    digest = hashlib.sha256(raw).hexdigest()
    file_id = _file_id(filename, raw)
    existing = vault.get(file_id)
    if isinstance(existing, dict):
        if existing.get("source_sha256") != digest or existing.get("owner_lc") != _owner(username):
            raise PermissionError("Existing source-file record failed its owner or fingerprint check.")
        return file_id

    current_raw, current_compressed = _vault_sizes(vault, username)
    compressed = zlib.compress(raw, level=6)
    if current_raw + len(raw) > MAX_PROJECT_RAW_BYTES:
        raise ValueError("Project raw-source storage would exceed the 50 MiB per-user workspace limit.")
    if current_compressed + len(compressed) > MAX_PROJECT_COMPRESSED_BYTES:
        raise ValueError(
            "Compressed source files would exceed the 2 MiB compressed managed-workspace budget (kept below the 8 MiB account-workspace JSON limit). "
            "Split the source into smaller files or keep the original separately and use its evidence export."
        )
    if sum(
        1 for item in vault.values()
        if isinstance(item, dict) and item.get("owner_lc") == _owner(username)
    ) >= MAX_PROJECT_SOURCE_FILES:
        raise ValueError(f"A workspace may retain at most {MAX_PROJECT_SOURCE_FILES} source files.")
    vault[file_id] = {
        "owner_lc": _owner(username),
        "filename": str(filename).replace("\\", "/").split("/")[-1][:180],
        "source_sha256": digest,
        "raw_bytes": len(raw),
        "compressed_bytes": len(compressed),
        "compression": "zlib",
        "content_b64": base64.b64encode(compressed).decode("ascii"),
        "attached_at_utc": _now(),
    }
    return file_id


def _load_source_file(vault: dict[str, Any], file_id: str, username: str) -> bytes:
    record = vault.get(str(file_id))
    if not isinstance(record, dict) or record.get("owner_lc") != _owner(username):
        raise PermissionError("Source file is unavailable or is not owned by this user.")
    try:
        compressed = base64.b64decode(str(record["content_b64"]), validate=True)
        inflater = zlib.decompressobj()
        raw = inflater.decompress(compressed, MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES or inflater.unconsumed_tail:
            raise ValueError("Decompressed source exceeds the per-file limit.")
        raw += inflater.flush()
        if len(raw) > MAX_UPLOAD_BYTES or not inflater.eof or inflater.unused_data:
            raise ValueError("Compressed source stream is incomplete, oversized or contains trailing data.")
    except Exception as exc:
        raise ValueError("Stored source file is corrupt or cannot be decompressed.") from exc
    if len(raw) != int(record.get("raw_bytes") or -1):
        raise ValueError("Stored source file byte count does not match its manifest.")
    if hashlib.sha256(raw).hexdigest() != str(record.get("source_sha256") or ""):
        raise ValueError("Stored source file fingerprint failed; source was not used.")
    return raw





def load_project_evidence_file(username: str, file_id: str) -> bytes:
    """Load and fingerprint-check one owner-scoped original or derived evidence file."""
    _ensure_loaded(username)
    return _load_source_file(_state_dict(VAULT_KEY), str(file_id), username)


def attach_generated_evidence_to_project(
    username: str,
    project_id: str,
    *,
    filename: str,
    raw: bytes,
    evidence_type: str,
    description: str,
    source_record_id: str = "",
) -> dict[str, Any]:
    """Attach a generated DOCX/PPTX/PDF or other evidence artifact to a project."""
    _ensure_loaded(username)
    projects = _state_dict(PROJECTS_KEY)
    project = _get_project(projects, project_id, username)
    if bool(project.get("archived")):
        raise ValueError("Restore the project before attaching generated evidence.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Generated evidence file exceeds the 20 MiB per-file limit.")
    if evidence_type not in {
        "RESEARCH_MANUSCRIPT_DRAFT",
        "RESEARCH_POSTER_POWERPOINT",
        "RESEARCH_POSTER_PDF",
        "ANALYSIS_REPORT",
        "OTHER_RESEARCH_EVIDENCE",
    }:
        raise ValueError("Unsupported generated-evidence type.")
    content = copy.deepcopy(dict(project.get("content") or {}))
    vault = _state_dict(VAULT_KEY)
    file_id = _store_source_file(vault, username, filename, raw)
    digest = hashlib.sha256(raw).hexdigest()
    file_record = {
        "file_id": file_id,
        "filename": str(filename).replace("\\", "/").split("/")[-1][:180],
        "source_sha256": digest,
        "raw_bytes": len(raw),
        "evidence_type": evidence_type,
        "attached_at_utc": _now(),
    }
    content.setdefault("source_files", {})[file_id] = file_record
    evidence = {
        "evidence_id": hashlib.sha256(
            (project_id + file_id + digest + evidence_type).encode()
        ).hexdigest()[:24],
        "file_id": file_id,
        "filename": file_record["filename"],
        "sha256": digest,
        "bytes": len(raw),
        "evidence_type": evidence_type,
        "description": str(description or "")[:1000],
        "source_record_id": str(source_record_id or ""),
        "created_at_utc": _now(),
    }
    existing = list(content.get("generated_evidence") or [])
    if not any(
        item.get("file_id") == file_id and item.get("evidence_type") == evidence_type
        for item in existing if isinstance(item, dict)
    ):
        content["generated_evidence"] = (existing + [evidence])[-500:]
    updated = save_project_version(
        projects,
        project_id,
        owner=username,
        content=content,
        message=f"Generated evidence attached: {evidence_type}",
        now=_now(),
        action="ATTACH_GENERATED_EVIDENCE",
    )
    st.session_state[PROJECTS_KEY] = updated
    st.session_state[VAULT_KEY] = vault
    try:
        saved = bool(save_user_workspace(username, st.session_state))
    except Exception as exc:
        return {
            "status": "SESSION_STATE_UPDATED_SAVE_NOT_CONFIRMED",
            "evidence": evidence,
            "warning": f"{type(exc).__name__}: {exc}",
        }
    return {
        "status": "SAVED" if saved else "SAVE_NOT_CONFIRMED",
        "evidence": evidence,
        "durable_backend_configured": durable_backend_configured(),
    }

def _dataset_record(project: dict[str, Any], dataset_id: str) -> dict[str, Any]:
    matches = [
        item for item in project.get("content", {}).get("datasets", [])
        if isinstance(item, dict) and str(item.get("dataset_id")) == str(dataset_id)
    ]
    if not matches:
        raise KeyError("Dataset is not attached to the selected project.")
    return matches[0]


def _load_dataset(project: dict[str, Any], dataset_id: str, username: str) -> pd.DataFrame:
    record = _dataset_record(project, dataset_id)
    vault = _state_dict(VAULT_KEY)
    raw = _load_source_file(vault, str(record["file_id"]), username)
    sheet = str(record.get("sheet") or "")
    frame, manifest = read_research_source(
        raw,
        str(record["filename"]),
        sheet_name=sheet if sheet != "CSV" else None,
    )
    if manifest["source_sha256"] != record["source_sha256"]:
        raise ValueError("Source dataset fingerprint differs from the attached project record.")
    return frame





def _normalise_dataset_reference(project: dict[str, Any], reference: str) -> str:
    value = str(reference or "")
    if value.startswith(("source:", "prepared:")):
        return value
    if any(
        isinstance(item, dict) and str(item.get("dataset_id")) == value
        for item in (project.get("content") or {}).get("datasets", [])
    ):
        return "source:" + value
    if any(
        isinstance(item, dict) and str(item.get("prepared_id")) == value
        for item in (project.get("content") or {}).get("prepared_datasets", [])
    ):
        return "prepared:" + value
    raise KeyError(f"Dataset reference is not part of this project: {value}")


def _load_dataset_option(
    project: dict[str, Any],
    reference: str,
    username: str,
    *,
    visited: set[str] | None = None,
) -> pd.DataFrame:
    """Load original or recursively rebuild a prepared dataset from its join recipe."""
    selected = _normalise_dataset_reference(project, reference)
    kind, key = selected.split(":", 1)
    if kind == "source":
        return _load_dataset(project, key, username)

    seen = set(visited or set())
    if key in seen:
        raise ValueError("Prepared dataset recipes contain a cycle; rebuild was refused.")
    seen.add(key)
    prepared = _state_dict(PREPARED_KEY)
    cached = prepared.get(key)
    recipe = next(
        (
            item for item in (project.get("content") or {}).get("prepared_datasets", [])
            if isinstance(item, dict) and str(item.get("prepared_id")) == key
        ),
        None,
    )
    if recipe is None:
        raise KeyError(f"Prepared dataset {key} is not recorded in this project.")
    if isinstance(cached, pd.DataFrame):
        if _frame_fingerprint(cached) == str(recipe.get("data_sha256") or ""):
            return cached
        # A mutated in-memory prepared DataFrame is never trusted; rebuild from
        # the stored immutable source and explicit recipe below.
        prepared.pop(key, None)

    left_reference = str(recipe.get("left_dataset_id") or "")
    right_reference = str(recipe.get("right_dataset_id") or "")
    left = _load_dataset_option(project, left_reference, username, visited=seen)
    right = _load_dataset_option(project, right_reference, username, visited=seen)
    rebuilt, _report = join_research_datasets(
        left,
        right,
        left_key=str(recipe.get("left_key") or ""),
        right_key=str(recipe.get("right_key") or ""),
        how=str(recipe.get("join_type") or ""),
        relationship=str(recipe.get("relationship") or ""),
        confirm_many_to_many=bool(recipe.get("confirm_many_to_many")),
    )
    if _frame_fingerprint(rebuilt) != str(recipe.get("data_sha256") or ""):
        raise ValueError(
            f"Prepared dataset {key} could not be reproduced from the saved source and join recipe. "
            "The source or transformation history has changed."
        )
    prepared[key] = rebuilt
    st.session_state[PREPARED_KEY] = prepared
    return rebuilt


def _source_file_ids_for_dataset_option(
    project: dict[str, Any],
    reference: str,
    *,
    visited: set[str] | None = None,
) -> set[str]:
    selected = _normalise_dataset_reference(project, reference)
    kind, key = selected.split(":", 1)
    if kind == "source":
        dataset = next(
            (
                item for item in (project.get("content") or {}).get("datasets", [])
                if isinstance(item, dict) and str(item.get("dataset_id")) == key
            ),
            None,
        )
        return {str(dataset["file_id"])} if dataset and dataset.get("file_id") else set()
    seen = set(visited or set())
    if key in seen:
        raise ValueError("Prepared dataset recipes contain a cycle.")
    seen.add(key)
    recipe = next(
        (
            item for item in (project.get("content") or {}).get("prepared_datasets", [])
            if isinstance(item, dict) and str(item.get("prepared_id")) == key
        ),
        None,
    )
    if recipe is None:
        raise KeyError(f"Prepared dataset {key} is not recorded in this project.")
    return (
        _source_file_ids_for_dataset_option(project, str(recipe.get("left_dataset_id") or ""), visited=seen)
        | _source_file_ids_for_dataset_option(project, str(recipe.get("right_dataset_id") or ""), visited=seen)
    )

def _frame_fingerprint(frame: pd.DataFrame) -> str:
    return hashlib.sha256(safe_csv_bytes(frame)).hexdigest()


def _record_project_output(
    username: str,
    project_id: str,
    *,
    collection: str,
    record: dict[str, Any],
    message: str,
) -> None:
    projects = _state_dict(PROJECTS_KEY)
    project = _get_project(projects, project_id, username)
    content = copy.deepcopy(dict(project.get("content") or {}))
    dataset_reference = str(record.get("dataset") or "")
    normalized_reference = (
        _normalise_dataset_reference(project, dataset_reference)
        if dataset_reference else ""
    )
    source_file_ids = (
        sorted(_source_file_ids_for_dataset_option(project, normalized_reference))
        if normalized_reference else []
    )
    record["dataset"] = normalized_reference or dataset_reference
    record["source_file_ids"] = sorted(set(source_file_ids))
    source_metadata = content.get("source_files") or {}
    source_names = [
        str(source_metadata.get(file_id, {}).get("filename") or file_id)
        for file_id in record["source_file_ids"]
    ]
    source_file_hashes = {
        file_id: str(source_metadata.get(file_id, {}).get("source_sha256") or "")
        for file_id in record["source_file_ids"]
    }
    if any(not digest for digest in source_file_hashes.values()):
        raise ValueError("A linked source file is missing its original SHA-256 metadata; analysis evidence was not saved.")
    if collection == "analysis_records":
        result = record.get("result")
        if isinstance(result, list):
            table = pd.DataFrame(result)
        elif isinstance(result, Mapping):
            table = pd.DataFrame([{
                str(key): json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
                if isinstance(value, (dict, list, tuple)) else value
                for key, value in result.items()
            }])
        else:
            table = pd.DataFrame([{"result": str(result)}])
        if table.empty or len(table.columns) == 0:
            raise ValueError("Analysis result cannot be represented as a derived evidence table.")
        output_bytes = safe_csv_bytes(table)
        output_name = "analysis_" + str(record.get("record_id") or hashlib.sha256(output_bytes).hexdigest()[:16]) + ".csv"
        vault = _state_dict(VAULT_KEY)
        output_file_id = _store_source_file(vault, username, output_name, output_bytes)
        output_sha256 = hashlib.sha256(output_bytes).hexdigest()
        content.setdefault("source_files", {})[output_file_id] = {
            "file_id": output_file_id,
            "filename": output_name,
            "source_sha256": output_sha256,
            "raw_bytes": len(output_bytes),
            "evidence_type": "DERIVED_STATISTICAL_ANALYSIS",
            "attached_at_utc": _now(),
        }
        record["output_file_id"] = output_file_id
        record["output_filename"] = output_name
        record["output_sha256"] = output_sha256
        record["output_rows"] = int(len(table))
        record["output_columns"] = [str(column) for column in table.columns]
        record["source_dataset_sha256"] = str(record.get("data_sha256") or "")
        record["source_file_sha256s"] = source_file_hashes
        record["source_sha256"] = (
            next(iter(source_file_hashes.values()))
            if len(source_file_hashes) == 1
            else ""
        )
        record["source_reference"] = (
            "Dataset fingerprint " + str(record.get("data_sha256") or "")
            + (" · original file(s): " + ", ".join(source_names) if source_names else "")
        )
        record["provenance"] = "PROJECT_LINKED_DATASET_COMPUTATION"
        evidence = {
            "evidence_id": str(record.get("record_id") or output_file_id),
            "file_id": output_file_id,
            "source_file_ids": sorted(set(source_file_ids)),
            "method": str(record.get("method") or "Research analysis"),
            "source_dataset_sha256": str(record.get("data_sha256") or ""),
            "source_file_sha256s": source_file_hashes,
            "derived_sha256": output_sha256,
            "created_at_utc": str(record.get("created_at_utc") or _now()),
        }
        existing_evidence = list(content.get("generated_evidence") or [])
        existing_evidence.append(evidence)
        content["generated_evidence"] = existing_evidence[-500:]
        st.session_state[VAULT_KEY] = vault

    record = _json_safe_value(record)
    items = list(content.get(collection) or [])
    items.append(record)
    content[collection] = items[-200:]
    _save_content(username, project_id, content, message)


def _full_archive(
    project: dict[str, Any],
    project_id: str,
    username: str,
    prepared: dict[str, Any],
) -> bytes:
    projects = _state_dict(PROJECTS_KEY)
    project_record = _get_project(projects, project_id, username)
    content = dict(project_record.get("content") or {})
    vault = _state_dict(VAULT_KEY)
    source_files: dict[str, bytes] = {}
    for file_id in (content.get("source_files") or {}):
        source_files[str(file_id)] = _load_source_file(vault, str(file_id), username)

    # Prepared tables may be absent after a session reset or a legacy workspace
    # load. Rebuild them only from the stored source bytes and explicit join
    # recipe, then compare the reconstructed fingerprint before exporting.
    for recipe in content.get("prepared_datasets") or []:
        prepared_id = str(recipe.get("prepared_id") or "")
        if not prepared_id:
            raise ValueError("A prepared dataset has no stable identifier; complete export was refused.")
        if isinstance(prepared.get(prepared_id), pd.DataFrame):
            continue
        left_reference = str(recipe.get("left_dataset_id") or "")
        right_reference = str(recipe.get("right_dataset_id") or "")
        left = _load_dataset_option(project_record, left_reference, username)
        right = _load_dataset_option(project_record, right_reference, username)
        rebuilt, report = join_research_datasets(
            left,
            right,
            left_key=str(recipe.get("left_key") or ""),
            right_key=str(recipe.get("right_key") or ""),
            how=str(recipe.get("join_type") or ""),
            relationship=str(recipe.get("relationship") or ""),
            confirm_many_to_many=bool(recipe.get("confirm_many_to_many")),
        )
        if _frame_fingerprint(rebuilt) != str(recipe.get("data_sha256") or ""):
            raise ValueError(
                f"Prepared dataset {prepared_id} could not be rebuilt with its original fingerprint. "
                "Source file or join recipe has changed; the archive was not created."
            )
        prepared[prepared_id] = rebuilt

    evidence_project = {
        "project_id": project_id,
        "title": project_record.get("title"),
        "source_files": dict(content.get("source_files") or {}),
    }
    evidence = build_research_evidence_bundle(
        project=evidence_project,
        source_files=source_files,
        validation=(content.get("validation_reports") or [])[-1] if content.get("validation_reports") else {},
        transformations=content.get("transformations") or [],
        analyses=content.get("analysis_records") or [],
    )

    outer = io.BytesIO()
    prepared_manifest = []
    with zipfile.ZipFile(outer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "project/project_backup.json",
            export_project_bundle(project_record, owner=username),
        )
        archive.writestr("evidence/research_evidence.zip", evidence)
        for item in content.get("prepared_datasets") or []:
            prepared_id = str(item.get("prepared_id") or "")
            frame = prepared.get(prepared_id)
            if not prepared_id:
                raise ValueError("Prepared dataset has no stable identifier.")
            if not isinstance(frame, pd.DataFrame):
                raise ValueError(
                    f"Prepared dataset {prepared_id} is not loaded. Rebuild it from its saved source references before exporting."
                )
            payload = safe_csv_bytes(frame)
            relative = f"prepared_tables/{prepared_id}.csv"
            archive.writestr(relative, payload)
            prepared_manifest.append({
                "prepared_id": prepared_id,
                "path": relative,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "rows": int(len(frame)),
            })
        archive.writestr(
            "prepared_tables/manifest.json",
            json.dumps(prepared_manifest, ensure_ascii=False, indent=2),
        )
        archive.writestr(
            "README.txt",
            "SHOIR-IE complete research project backup\n"
            "project_backup.json contains owner-scoped project metadata and immutable versions.\n"
            "research_evidence.zip contains unchanged source files and a source integrity manifest.\n"
            "prepared_tables contains prepared CSV datasets. Each output row includes source lineage.\n"
            "Verify all hashes after transfer. A hash is an integrity check, not proof of source authenticity or permission.\n",
        )
    return outer.getvalue()


def _import_full_archive(raw: bytes, username: str) -> tuple[dict[str, Any], str, dict[str, Any], dict[str, Any]]:
    if not raw or len(raw) > 100 * 1024 * 1024:
        raise ValueError("Project archive is empty or exceeds the 100 MiB import limit.")
    try:
        outer = zipfile.ZipFile(io.BytesIO(raw))
        outer_infos = outer.infolist()
        if len(outer_infos) > 2_000 or sum(item.file_size for item in outer_infos) > 150 * 1024 * 1024:
            raise ValueError("Project archive expands beyond the safe 150 MiB limit.")
        for info in outer_infos:
            if info.file_size > 100 * 1024 * 1024 or (info.compress_size and info.file_size / info.compress_size > 200):
                raise ValueError("Project archive contains an oversized or unusually compressed member.")
        bad = outer.testzip()
        if bad:
            raise ValueError(f"Project archive contains a corrupt member: {bad[:80]}")
        names = set(outer.namelist())
        required = {"project/project_backup.json", "evidence/research_evidence.zip", "prepared_tables/manifest.json"}
        if not required.issubset(names):
            raise ValueError("Project archive is missing its project, evidence or prepared-table manifest.")
        projects = _state_dict(PROJECTS_KEY)
        imported_projects, imported_id = import_project_bundle(
            outer.read("project/project_backup.json"),
            owner=username,
            projects=projects,
        )
        imported_project = imported_projects[imported_id]
        content = dict(imported_project.get("content") or {})
        evidence_raw = outer.read("evidence/research_evidence.zip")
        if len(evidence_raw) > 100 * 1024 * 1024:
            raise ValueError("Research evidence archive exceeds its 100 MiB limit.")
        with zipfile.ZipFile(io.BytesIO(evidence_raw)) as evidence_zip:
            evidence_infos = evidence_zip.infolist()
            if len(evidence_infos) > 2_000 or sum(item.file_size for item in evidence_infos) > 150 * 1024 * 1024:
                raise ValueError("Research evidence expands beyond the safe 150 MiB limit.")
            for info in evidence_infos:
                if info.file_size > 100 * 1024 * 1024 or (info.compress_size and info.file_size / info.compress_size > 200):
                    raise ValueError("Research evidence contains an oversized or unusually compressed member.")
            bad_evidence = evidence_zip.testzip()
            if bad_evidence:
                raise ValueError(f"Evidence archive contains a corrupt member: {bad_evidence[:80]}")
            manifest = json.loads(evidence_zip.read("manifest.json").decode("utf-8"))
            if manifest.get("format") != "shoir-research-evidence":
                raise ValueError("Unsupported research evidence archive format.")
            source_manifest = manifest.get("source_files") or []
            source_files = {}
            for item in source_manifest:
                file_id = str(item.get("file_id") or "")
                filename = str(item.get("filename") or "")
                if (
                    not re.fullmatch(r"[0-9a-f]{24}", file_id)
                    or not filename
                    or "/" in filename
                    or "\\" in filename
                    or filename in {".", ".."}
                ):
                    raise ValueError("Source-file evidence manifest is malformed or contains an unsafe filename.")
                expected_metadata = (content.get("source_files") or {}).get(file_id)
                if not isinstance(expected_metadata, dict):
                    raise ValueError(f"Project backup does not reference source file {file_id}.")
                if expected_metadata.get("source_sha256") != item.get("sha256"):
                    raise ValueError(f"Source-file hash disagrees with the project record for {filename}.")
                member = f"source_files/{file_id}_{filename}"
                if member not in evidence_zip.namelist():
                    raise ValueError(f"Source-file archive member is missing: {filename}.")
                source_bytes = evidence_zip.read(member)
                if len(source_bytes) > MAX_UPLOAD_BYTES:
                    raise ValueError(f"Source file exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB per-file limit.")
                if len(source_bytes) != int(item.get("bytes") or -1):
                    raise ValueError(f"Source-file byte count failed for {filename}.")
                if hashlib.sha256(source_bytes).hexdigest() != str(item.get("sha256") or ""):
                    raise ValueError(f"Source-file fingerprint failed for {filename}.")
                source_files[file_id] = source_bytes

        referenced = {
            str(item.get("file_id"))
            for item in content.get("datasets", [])
            if isinstance(item, dict) and item.get("file_id")
        }
        referenced.update(
            str(item.get("source_file_id"))
            for item in content.get("generated_evidence", [])
            if isinstance(item, dict) and item.get("source_file_id")
        )
        referenced.update(
            str(item.get("derived_file_id"))
            for item in content.get("generated_evidence", [])
            if isinstance(item, dict) and item.get("derived_file_id")
        )
        referenced.update(
            str(item.get("file_id"))
            for item in content.get("generated_evidence", [])
            if isinstance(item, dict) and item.get("file_id")
        )
        if referenced != set(source_files):
            raise ValueError(
                "The archive's source/derived files do not exactly match the project's "
                "dataset and generated-evidence references."
            )

        if len(source_files) > MAX_PROJECT_SOURCE_FILES:
            raise ValueError(f"Archive contains more than {MAX_PROJECT_SOURCE_FILES} source files.")
        new_vault = {}
        imported_raw_total = 0
        imported_compressed_total = 0
        for file_id, source_bytes in source_files.items():
            metadata = (content.get("source_files") or {})[file_id]
            compressed = zlib.compress(source_bytes, level=6)
            imported_raw_total += len(source_bytes)
            imported_compressed_total += len(compressed)
            if imported_raw_total > MAX_PROJECT_RAW_BYTES or imported_compressed_total > MAX_PROJECT_COMPRESSED_BYTES:
                raise ValueError("Imported project sources exceed the configured raw/compressed workspace storage limits.")
            new_vault[file_id] = {
                "owner_lc": _owner(username),
                "filename": metadata["filename"],
                "source_sha256": metadata["source_sha256"],
                "raw_bytes": len(source_bytes),
                "compressed_bytes": len(compressed),
                "compression": "zlib",
                "content_b64": base64.b64encode(compressed).decode("ascii"),
                "attached_at_utc": _now(),
            }

        imported_prepared = {}
        prepared_manifest = json.loads(outer.read("prepared_tables/manifest.json").decode("utf-8"))
        referenced_prepared = {
            str(item.get("prepared_id"))
            for item in content.get("prepared_datasets", [])
            if isinstance(item, dict)
        }
        for item in prepared_manifest:
            prepared_id = str(item.get("prepared_id") or "")
            relative = str(item.get("path") or "")
            if not prepared_id or relative != f"prepared_tables/{prepared_id}.csv":
                raise ValueError("Prepared-table manifest path is invalid.")
            payload = outer.read(relative)
            if hashlib.sha256(payload).hexdigest() != str(item.get("sha256") or ""):
                raise ValueError(f"Prepared dataset fingerprint failed: {prepared_id}")
            if len(payload) > 80 * 1024 * 1024:
                raise ValueError(f"Prepared dataset {prepared_id} exceeds the 80 MiB import limit.")
            frame = pd.read_csv(
                io.BytesIO(payload),
                dtype=str,
                keep_default_na=False,
                na_filter=False,
                skip_blank_lines=False,
            )
            if len(frame) > 1_000_000 or len(frame.columns) > 252:
                raise ValueError(f"Prepared dataset {prepared_id} exceeds safe row/column limits.")
            if len(frame) != int(item.get("rows") or -1):
                raise ValueError(f"Prepared dataset row count failed: {prepared_id}")
            if LINEAGE_COLUMN not in frame.columns:
                raise ValueError(f"Prepared dataset {prepared_id} has no source-lineage column.")
            imported_prepared[prepared_id] = frame
        if referenced_prepared != set(imported_prepared):
            raise ValueError("Prepared datasets in the archive do not exactly match the project manifest.")
        return imported_projects, imported_id, new_vault, imported_prepared
    except zipfile.BadZipFile as exc:
        raise ValueError("Research project archive is not a valid ZIP file.") from exc


def render_research_project_workspace(username: str) -> None:
    """Render project lifecycle, linked intake, validation, analysis and backups."""
    _ensure_loaded(username)
    user = _owner(username)
    projects = _state_dict(PROJECTS_KEY)
    vault = _state_dict(VAULT_KEY)
    prepared = _state_dict(PREPARED_KEY)

    st.subheader("Research Projects & Linked Data")
    st.caption(
        "Owner-scoped research records, multi-file datasets, explicit joins, source-row lineage, "
        "independent structural checks, project-linked analysis and complete export/recovery."
    )
    st.warning(
        "Use only data you are permitted to process. This workspace records the source and any permission reference you enter; "
        "it does not independently verify authorisation, source authenticity or research validity."
    )

    with st.expander("Create a research project", expanded=not bool(list_projects(projects, user, include_archived=True))):
        with st.form("rp_create_project_form"):
            title = st.text_input("Project title", max_chars=200)
            description = st.text_area("Short project description")
            submitted = st.form_submit_button("Create project", type="primary")
        if submitted:
            try:
                projects, project_id = create_project(
                    projects,
                    owner=username,
                    title=title,
                    content={
                        "schema_version": 1,
                        "description": description.strip(),
                        "research_metadata": {
                            "research_question": "",
                            "objectives": "",
                            "hypotheses": "",
                            "methodology": "",
                            "study_scope": "",
                            "independent_variables": "",
                            "dependent_variables": "",
                            "control_variables": "",
                            "measurement_units": "",
                            "study_population": "",
                            "data_collection_method": "",
                            "status": "Planning",
                        },
                        "source_files": {},
                        "datasets": [],
                        "transformations": [],
                        "prepared_datasets": [],
                        "validation_reports": [],
                        "analysis_records": [],
                    },
                )
                st.session_state[PROJECTS_KEY] = projects
                st.session_state["shoir_research_active_project_id"] = project_id
                _persist(username)
                st.rerun()
            except Exception as exc:
                st.error(f"Project could not be created safely: {type(exc).__name__}: {exc}")

    all_ids = list_projects(projects, user, include_archived=True)
    if not all_ids:
        st.info("Create a research project to begin. Project records are kept separate by authenticated owner.")
        return

    label_by_id = {project_id: _project_label(projects[project_id]) for project_id in all_ids}
    active_id = str(st.session_state.get("shoir_research_active_project_id") or "")
    if active_id not in all_ids:
        active_id = all_ids[0]
        st.session_state["shoir_research_active_project_id"] = active_id
    project_id = st.selectbox(
        "Selected project",
        options=all_ids,
        index=all_ids.index(active_id),
        format_func=lambda item: label_by_id.get(item, item),
        key="shoir_research_project_selector",
    )
    st.session_state["shoir_research_active_project_id"] = project_id
    project = _get_project(projects, project_id, username)
    content = copy.deepcopy(dict(project.get("content") or {}))
    archived = bool(project.get("archived"))
    st.caption(
        f"Owner: {project.get('owner_lc')} · Version {project.get('current_version', 1)} · "
        f"Created {str(project.get('created_at_utc') or '')[:19]} · "
        + ("Archived" if archived else "Active")
    )

    lifecycle = st.columns(4)
    with lifecycle[0]:
        with st.form(f"rp_rename_{project_id}"):
            new_title = st.text_input("Rename project", value=str(project.get("title") or ""), key=f"rp_title_{project_id}")
            rename_clicked = st.form_submit_button("Save title", disabled=archived)
        if rename_clicked:
            try:
                st.session_state[PROJECTS_KEY] = rename_project(
                    _state_dict(PROJECTS_KEY), project_id, owner=username,
                    title=new_title, now=_now(),
                )
                _persist(username)
                st.rerun()
            except Exception as exc:
                st.error(f"Rename failed safely: {exc}")
    with lifecycle[1]:
        if st.button("Duplicate", key=f"rp_duplicate_{project_id}", disabled=archived):
            try:
                updated, new_id = duplicate_project(
                    _state_dict(PROJECTS_KEY), project_id, owner=username, now=_now()
                )
                st.session_state[PROJECTS_KEY] = updated
                st.session_state["shoir_research_active_project_id"] = new_id
                _persist(username)
                st.rerun()
            except Exception as exc:
                st.error(f"Duplicate failed safely: {exc}")
    with lifecycle[2]:
        label = "Restore project" if archived else "Archive project"
        if st.button(label, key=f"rp_archive_{project_id}"):
            try:
                st.session_state[PROJECTS_KEY] = archive_project(
                    _state_dict(PROJECTS_KEY), project_id, owner=username,
                    archived=not archived, now=_now(),
                )
                _persist(username)
                st.rerun()
            except Exception as exc:
                st.error(f"Archive/restore failed safely: {exc}")
    with lifecycle[3]:
        with st.popover("Permanent deletion"):
            st.warning("This permanently removes the selected project record. Export a backup first.")
            confirmation = st.text_input("Type the exact project title", key=f"rp_delete_confirm_{project_id}")
            if st.button("Permanently delete", key=f"rp_delete_{project_id}"):
                try:
                    st.session_state[PROJECTS_KEY] = delete_project(
                        _state_dict(PROJECTS_KEY), project_id,
                        owner=username, confirmation_title=confirmation,
                    )
                    remaining = list_projects(st.session_state[PROJECTS_KEY], username, include_archived=True)
                    # Remove prepared tables for this project and raw blobs no longer referenced by any project.
                    prepared_map = _state_dict(PREPARED_KEY)
                    for item in content.get("prepared_datasets", []):
                        prepared_map.pop(str(item.get("prepared_id") or ""), None)
                    referenced_files = {
                        str(file_id)
                        for candidate_id in remaining
                        for file_id in (
                            st.session_state[PROJECTS_KEY][candidate_id].get("content", {}).get("source_files", {}) or {}
                        )
                    }
                    vault_map = _state_dict(VAULT_KEY)
                    for file_id in list(content.get("source_files", {}) or {}):
                        if str(file_id) not in referenced_files:
                            vault_map.pop(str(file_id), None)
                    st.session_state["shoir_research_active_project_id"] = remaining[0] if remaining else ""
                    _persist(username)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Permanent deletion refused or failed: {exc}")

    project_tabs = st.tabs(["Project protocol", "Datasets & joins", "Validation & analysis", "Versions & recovery", "Writing & manuscript"])

    with project_tabs[0]:
        if archived:
            st.info("Archived projects are read-only. Restore the project before editing its protocol.")
        metadata = dict(content.get("research_metadata") or {})
        with st.form(f"rp_metadata_form_{project_id}"):
            description = st.text_area("Project description", value=str(content.get("description") or ""), key=f"rp_description_{project_id}")
            question = st.text_area("Research question", value=str(metadata.get("research_question") or ""), key=f"rp_question_{project_id}")
            objectives = st.text_area("Objectives", value=str(metadata.get("objectives") or ""), key=f"rp_objectives_{project_id}")
            hypotheses = st.text_area("Hypotheses", value=str(metadata.get("hypotheses") or ""), key=f"rp_hypotheses_{project_id}")
            methodology = st.text_area("Methodology / study design", value=str(metadata.get("methodology") or ""), key=f"rp_methodology_{project_id}")
            scope = st.text_area("Study scope and boundaries", value=str(metadata.get("study_scope") or ""), key=f"rp_scope_{project_id}")
            variables = st.columns(3)
            independent = variables[0].text_area("Independent variables", value=str(metadata.get("independent_variables") or ""), key=f"rp_independent_{project_id}")
            dependent = variables[1].text_area("Dependent variables", value=str(metadata.get("dependent_variables") or ""), key=f"rp_dependent_{project_id}")
            controls = variables[2].text_area("Control variables", value=str(metadata.get("control_variables") or ""), key=f"rp_controls_{project_id}")
            units = st.text_area("Measurement units and conventions", value=str(metadata.get("measurement_units") or ""), key=f"rp_units_{project_id}")
            population = st.text_area("Study population / observation unit", value=str(metadata.get("study_population") or ""), key=f"rp_population_{project_id}")
            collection = st.text_area("Data collection method and source system", value=str(metadata.get("data_collection_method") or ""), key=f"rp_collection_{project_id}")
            status = st.selectbox(
                "Project status",
                ["Planning", "Protocol drafted", "Data collection", "Data preparation", "Analysis", "Review", "Completed"],
                index=["Planning", "Protocol drafted", "Data collection", "Data preparation", "Analysis", "Review", "Completed"].index(str(metadata.get("status") or "Planning"))
                if str(metadata.get("status") or "Planning") in ["Planning", "Protocol drafted", "Data collection", "Data preparation", "Analysis", "Review", "Completed"] else 0,
                key=f"rp_status_{project_id}",
            )
            save_metadata = st.form_submit_button("Save research protocol", type="primary", disabled=archived)
        if save_metadata:
            content["description"] = description.strip()
            content["research_metadata"] = {
                "research_question": question.strip(),
                "objectives": objectives.strip(),
                "hypotheses": hypotheses.strip(),
                "methodology": methodology.strip(),
                "study_scope": scope.strip(),
                "independent_variables": independent.strip(),
                "dependent_variables": dependent.strip(),
                "control_variables": controls.strip(),
                "measurement_units": units.strip(),
                "study_population": population.strip(),
                "data_collection_method": collection.strip(),
                "status": status,
            }
            try:
                _save_content(username, project_id, content, "Research protocol updated")
                st.success("Research protocol saved as a new immutable project version.")
                st.rerun()
            except Exception as exc:
                st.error(f"Protocol could not be saved safely: {exc}")

        st.markdown("#### Declared provenance and permission references")
        st.caption(
            "Record the data owner, source system, collection method and permission/reference ID in the protocol. "
            "A user-entered declaration is not independently verified authorisation."
        )
        provenance_ref = st.text_input(
            "Permission / ethics / data-owner reference (optional)",
            value=str(content.get("permission_reference") or ""),
            key=f"rp_permission_reference_{project_id}",
            disabled=archived,
        )
        if st.button("Save provenance reference", key=f"rp_save_permission_{project_id}", disabled=archived):
            content["permission_reference"] = provenance_ref.strip()
            _save_content(username, project_id, content, "Data provenance reference recorded")
            st.rerun()

    with project_tabs[1]:
        if archived:
            st.info("Archived projects are read-only. Restore the project to attach or join datasets.")
        st.markdown("#### Attach multiple CSV/XLSX sources")
        uploads = st.file_uploader(
            "Choose one or more CSV or XLSX source files (20 MiB per file; 50 MiB total raw bytes and 2 MiB compressed bytes per workspace)",
            type=["csv", "xlsx"],
            accept_multiple_files=True,
            key=f"rp_uploads_{project_id}",
            disabled=archived,
        )
        source_metadata = dict(content.get("research_metadata") or {})
        source_provenance = st.selectbox(
            "Dataset provenance classification",
            options=list(PROVENANCE_TYPES),
            index=list(PROVENANCE_TYPES).index("IMPORTED"),
            key=f"rp_source_provenance_{project_id}",
            disabled=archived,
        )
        source_confidentiality = st.selectbox(
            "Dataset confidentiality",
            options=list(CONFIDENTIALITY_LEVELS),
            index=list(CONFIDENTIALITY_LEVELS).index("INTERNAL"),
            key=f"rp_source_confidentiality_{project_id}",
            disabled=archived,
        )
        source_description = st.text_input(
            "Dataset description",
            value=str(content.get("description") or project.get("title") or ""),
            key=f"rp_source_description_{project_id}",
            disabled=archived,
        )
        source_system = st.text_input(
            "Source system / record reference",
            placeholder="Name the source system or how the dataset was obtained",
            key=f"rp_source_system_{project_id}",
            disabled=archived,
        )
        source_owner = st.text_input(
            "Data owner / responsible unit",
            value=str(source_metadata.get("data_owner") or ""),
            key=f"rp_source_owner_{project_id}",
            disabled=archived,
        )
        source_collection_method = st.text_input(
            "Collection method",
            value=str(source_metadata.get("data_collection_method") or ""),
            key=f"rp_source_collection_{project_id}",
            disabled=archived,
        )
        source_observation_period = st.text_input(
            "Observation period",
            placeholder="e.g. 2026-Q1 or 2026-01-01 to 2026-03-31",
            key=f"rp_source_period_{project_id}",
            disabled=archived,
        )
        source_dataset_version = st.text_input(
            "Dataset version",
            value="1.0",
            key=f"rp_source_version_{project_id}",
            disabled=archived,
        )
        source_permission_reference = str(content.get("permission_reference") or "").strip()
        metadata_errors = []
        if source_confidentiality in {"CONFIDENTIAL", "RESTRICTED"}:
            metadata_errors.append(
                "CONFIDENTIAL/RESTRICTED datasets cannot be attached here. De-identify and obtain an approved lower classification first."
            )
        if not source_description.strip() or not source_system.strip():
            metadata_errors.append("Dataset description and source system/reference are required.")
        if source_provenance == "REAL" and not (
            source_permission_reference and source_owner.strip() and source_collection_method.strip()
        ):
            metadata_errors.append(
                "REAL data require a saved project permission/reference ID, data owner and collection method."
            )
        if uploads and metadata_errors:
            st.warning(" · ".join(metadata_errors))
        selected_sheets: dict[str, list[str]] = {}
        if uploads:
            for uploaded in uploads:
                raw = uploaded.getvalue()
                try:
                    if uploaded.name.casefold().endswith(".xlsx"):
                        sheets = list_workbook_sheets(raw, uploaded.name)
                        selected_sheets[uploaded.name] = st.multiselect(
                            f"Worksheets to attach from {uploaded.name}",
                            options=sheets,
                            default=sheets,
                            key=f"rp_sheets_{project_id}_{hashlib.sha256(uploaded.name.encode()).hexdigest()[:8]}",
                            disabled=archived,
                        )
                    else:
                        selected_sheets[uploaded.name] = ["CSV"]
                    st.caption(
                        f"{uploaded.name}: {len(raw):,} bytes · SHA-256 {hashlib.sha256(raw).hexdigest()}"
                    )
                except Exception as exc:
                    st.error(f"{uploaded.name}: {exc}")
        if st.button(
            "Attach selected source tables",
            key=f"rp_attach_{project_id}",
            type="primary",
            disabled=archived or not uploads or bool(metadata_errors),
        ):
            attached = []
            errors = []
            try:
                vault_map = _state_dict(VAULT_KEY)
                for uploaded in uploads or []:
                    raw = uploaded.getvalue()
                    try:
                        sheets = selected_sheets.get(uploaded.name) or []
                        if not sheets:
                            errors.append(f"{uploaded.name}: no worksheet was selected; no source bytes were retained.")
                            continue
                        for sheet in sheets:
                            frame, source_manifest = read_research_source(
                                raw,
                                uploaded.name,
                                sheet_name=sheet if sheet != "CSV" else None,
                            )
                            candidate_file_id = _file_id(uploaded.name, raw)
                            dataset_id = candidate_file_id + ":" + hashlib.sha256(str(sheet).encode()).hexdigest()[:8]
                            if any(str(item.get("dataset_id")) == dataset_id for item in content.get("datasets", [])):
                                continue
                            manifest_frame = frame.drop(columns=[LINEAGE_COLUMN, JOIN_STATUS_COLUMN], errors="ignore")
                            provenance_manifest = build_dataset_manifest(
                                manifest_frame,
                                dataset_name=f"{uploaded.name} · {sheet}",
                                description=source_description.strip(),
                                source=source_system.strip(),
                                provenance=source_provenance,
                                owner=source_owner.strip(),
                                observation_period=source_observation_period.strip(),
                                confidentiality=source_confidentiality,
                                source_file_name=uploaded.name,
                                source_bytes=raw,
                                dataset_version=source_dataset_version.strip() or "1.0",
                                permission_reference=source_permission_reference,
                                collection_method=source_collection_method.strip(),
                                preprocessing="No transformation applied at source intake.",
                                exclusions="No rows removed at source intake.",
                            )
                            intake_quality = validate_research_dataset(frame)
                            # Retain immutable source bytes only after the selected
                            # sheet has parsed and its manifest/quality report exist.
                            file_id = _store_source_file(vault_map, username, uploaded.name, raw)
                            content.setdefault("source_files", {})[file_id] = {
                                "file_id": file_id,
                                "filename": source_manifest["filename"],
                                "source_sha256": source_manifest["source_sha256"],
                                "raw_bytes": source_manifest["source_bytes"],
                                "provenance": source_provenance,
                                "confidentiality": source_confidentiality,
                                "data_owner": source_owner.strip(),
                                "source_system": source_system.strip(),
                                "collection_method": source_collection_method.strip(),
                                "permission_reference": source_permission_reference,
                                "dataset_version": source_dataset_version.strip() or "1.0",
                                "intake_quality": intake_quality,
                                "attached_at_utc": _now(),
                            }
                            content.setdefault("datasets", []).append({
                                "dataset_id": dataset_id,
                                "file_id": file_id,
                                "filename": source_manifest["filename"],
                                "sheet": source_manifest["sheet"],
                                "source_sha256": source_manifest["source_sha256"],
                                "row_count": source_manifest["row_count"],
                                "column_count": source_manifest["column_count"],
                                "columns": source_manifest["columns"],
                                "warnings": source_manifest["warnings"],
                                "provenance": source_provenance,
                                "confidentiality": source_confidentiality,
                                "data_owner": source_owner.strip(),
                                "source_system": source_system.strip(),
                                "collection_method": source_collection_method.strip(),
                                "observation_period": source_observation_period.strip(),
                                "dataset_version": source_dataset_version.strip() or "1.0",
                                "permission_reference": source_permission_reference,
                                "provenance_manifest": provenance_manifest,
                                "intake_quality": intake_quality,
                                "column_mapping": {},
                                "attached_at_utc": _now(),
                            })
                            attached.append(dataset_id)
                    except Exception as exc:
                        errors.append(f"{uploaded.name}: {type(exc).__name__}: {exc}")
                st.session_state[VAULT_KEY] = vault_map
                if attached:
                    _save_content(username, project_id, content, "Source datasets attached")
                    st.success(f"Attached {len(attached)} source table(s). Original bytes and row references are retained in the workspace vault.")
                if errors:
                    st.error("Some source tables were not attached:\n" + "\n".join(errors))
                st.rerun()
            except Exception as exc:
                st.error(f"Dataset attachment failed safely: {type(exc).__name__}: {exc}")

        projects = _state_dict(PROJECTS_KEY)
        project = _get_project(projects, project_id, username)
        content = dict(project.get("content") or {})
        datasets = list(content.get("datasets") or [])
        if datasets:
            st.dataframe(pd.DataFrame([
                {
                    "dataset_id": item["dataset_id"],
                    "source_file": item["filename"],
                    "sheet": item["sheet"],
                    "rows": item["row_count"],
                    "columns": item["column_count"],
                    "source_sha256": item["source_sha256"],
                    "provenance": item.get("provenance", "NOT_RECORDED"),
                    "confidentiality": item.get("confidentiality", "INTERNAL"),
                    "data_owner": item.get("data_owner", ""),
                    "mapped_roles": sum(bool(value) for value in (item.get("column_mapping") or {}).values()),
                }
                for item in datasets
            ]), use_container_width=True, hide_index=True)

            st.markdown("#### Confirm column roles")
            dataset_options = [str(item["dataset_id"]) for item in datasets]
            dataset_labels = {str(item["dataset_id"]): f"{item['filename']} · {item['sheet']}" for item in datasets}
            selected_dataset = st.selectbox(
                "Dataset to map",
                options=dataset_options,
                format_func=lambda item: dataset_labels.get(item, item),
                key=f"rp_mapping_dataset_{project_id}",
            )
            try:
                frame = _load_dataset(project, selected_dataset, username)
                suggestions = infer_column_roles(frame)
                st.caption("Suggestions are not applied automatically. Confirm every role explicitly.")
                columns = ["Not mapped"] + [str(column) for column in frame.columns if str(column) != LINEAGE_COLUMN]
                roles = ["identifier", "date", "quantity", "cost", "category", "location", "supplier", "product", "unit"]
                mapping = {}
                for role in roles:
                    candidates = suggestions["suggested_roles"].get(role, [])
                    hint = (
                        f" Suggested: {candidates[0]['column']} ({candidates[0]['confidence']:.0%})"
                        if candidates else ""
                    )
                    mapping[role] = st.selectbox(
                        role.replace("_", " ").title() + hint,
                        options=columns,
                        index=0,
                        key=f"rp_map_{project_id}_{selected_dataset}_{role}",
                    )
                if st.button("Save confirmed column mapping", key=f"rp_save_mapping_{project_id}", disabled=archived):
                    current = _get_project(_state_dict(PROJECTS_KEY), project_id, username)
                    current_content = copy.deepcopy(dict(current.get("content") or {}))
                    for item in current_content.get("datasets", []):
                        if item.get("dataset_id") == selected_dataset:
                            item["column_mapping"] = {
                                role: (column if column != "Not mapped" else None)
                                for role, column in mapping.items()
                            }
                            item["mapping_confirmed_at_utc"] = _now()
                    current_content.setdefault("transformations", []).append({
                        "type": "COLUMN_MAPPING_CONFIRMED",
                        "dataset_id": selected_dataset,
                        "mapping": mapping,
                        "created_at_utc": _now(),
                    })
                    _save_content(username, project_id, current_content, "Column mapping saved")
                    st.rerun()
                st.caption(f"Column types: {json.dumps(suggestions['column_types'], ensure_ascii=False)}")
                st.dataframe(frame.head(50), use_container_width=True, hide_index=True)
            except Exception as exc:
                st.error(f"Dataset preview failed safely: {type(exc).__name__}: {exc}")

            st.markdown("#### Join two related datasets")
            prepared_for_join = list(content.get("prepared_datasets") or [])
            join_options = ["source:" + str(item["dataset_id"]) for item in datasets]
            join_labels = {
                "source:" + str(item["dataset_id"]): f"Source · {item['filename']} · {item['sheet']}"
                for item in datasets
            }
            for item in prepared_for_join:
                prepared_key = "prepared:" + str(item.get("prepared_id") or "")
                if prepared_key != "prepared:":
                    join_options.append(prepared_key)
                    join_labels[prepared_key] = f"Prepared · {item.get('rows', 0)} rows · {prepared_key.split(':', 1)[1]}"
            if len(join_options) >= 2:
                left_id = st.selectbox(
                    "Left dataset (source or prepared)",
                    options=join_options,
                    format_func=lambda item: join_labels.get(item, item),
                    key=f"rp_join_left_{project_id}",
                )
                right_options = [item for item in join_options if item != left_id]
                right_id = st.selectbox(
                    "Right dataset (source or prepared)",
                    options=right_options,
                    format_func=lambda item: join_labels.get(item, item),
                    key=f"rp_join_right_{project_id}",
                )
                try:
                    left_frame = _load_dataset_option(project, left_id, username)
                    right_frame = _load_dataset_option(project, right_id, username)
                    left_columns = [str(column) for column in left_frame.columns if str(column) != LINEAGE_COLUMN]
                    right_columns = [str(column) for column in right_frame.columns if str(column) != LINEAGE_COLUMN]
                    keys = st.columns(2)
                    left_key = keys[0].selectbox("Left join key", left_columns, key=f"rp_left_key_{project_id}")
                    right_key = keys[1].selectbox("Right join key", right_columns, key=f"rp_right_key_{project_id}")
                    how = st.selectbox("Join type", ["left", "outer", "inner", "right"], key=f"rp_join_how_{project_id}")
                    relationship = st.selectbox(
                        "Expected relationship",
                        ["many_to_one", "one_to_one", "one_to_many", "many_to_many"],
                        format_func=lambda value: {
                            "many_to_one": "Many left records → one right record",
                            "one_to_many": "One left record → many right records",
                            "one_to_one": "One-to-one",
                            "many_to_many": "Many-to-many (record multiplication risk)",
                        }[value],
                        key=f"rp_join_relationship_{project_id}",
                    )
                    confirm_many = st.checkbox(
                        "I have reviewed and explicitly confirm the many-to-many relationship and its row multiplication risk.",
                        key=f"rp_join_confirm_many_{project_id}",
                        disabled=(relationship != "many_to_many"),
                    )
                    if st.button(
                        "Validate join and prepare linked dataset",
                        key=f"rp_join_run_{project_id}",
                        type="primary",
                        disabled=archived or (relationship == "many_to_many" and not confirm_many),
                    ):
                        try:
                            joined, report = join_research_datasets(
                                left_frame, right_frame,
                                left_key=left_key, right_key=right_key,
                                how=how, relationship=relationship,
                                confirm_many_to_many=confirm_many,
                            )
                            prepared_fingerprint = _frame_fingerprint(joined)
                            prepared_id = hashlib.sha256(
                                (
                                    project_id + left_id + right_id + left_key + right_key
                                    + how + relationship + prepared_fingerprint
                                ).encode()
                            ).hexdigest()[:24]
                            prepared_map = _state_dict(PREPARED_KEY)
                            prepared_map[prepared_id] = joined
                            st.session_state[PREPARED_KEY] = prepared_map
                            current = _get_project(_state_dict(PROJECTS_KEY), project_id, username)
                            current_content = copy.deepcopy(dict(current.get("content") or {}))
                            prepared_records = current_content.setdefault("prepared_datasets", [])
                            existing_recipe = next(
                                (
                                    item for item in prepared_records
                                    if isinstance(item, dict)
                                    and str(item.get("prepared_id")) == prepared_id
                                ),
                                None,
                            )
                            if existing_recipe is None:
                                prepared_records.append({
                                    "prepared_id": prepared_id,
                                    "left_dataset_id": left_id,
                                    "right_dataset_id": right_id,
                                    "left_key": left_key,
                                    "right_key": right_key,
                                    "join_type": how,
                                    "relationship": relationship,
                                    "confirm_many_to_many": bool(confirm_many),
                                    "rows": int(len(joined)),
                                    "columns": int(len(joined.columns)),
                                    "data_sha256": prepared_fingerprint,
                                    "join_report": report,
                                    "created_at_utc": _now(),
                                })
                            elif str(existing_recipe.get("data_sha256") or "") != prepared_fingerprint:
                                raise ValueError(
                                    "An existing prepared-dataset ID has a different fingerprint; "
                                    "the saved recipe was not overwritten."
                                )
                            current_content.setdefault("transformations", []).append({
                                "type": "DATASET_JOIN",
                                "prepared_id": prepared_id,
                                "left_dataset_id": left_id,
                                "right_dataset_id": right_id,
                                "left_key": left_key,
                                "right_key": right_key,
                                "join_type": how,
                                "relationship": relationship,
                                "report": report,
                                "created_at_utc": _now(),
                            })
                            _save_content(username, project_id, current_content, "Linked dataset prepared")
                            st.success(f"Prepared linked dataset with {len(joined):,} row(s). Source lineage was retained.")
                            st.json(report)
                            st.dataframe(joined.head(100), use_container_width=True, hide_index=True)
                        except Exception as exc:
                            st.error(f"Join was refused or failed safely: {type(exc).__name__}: {exc}")
                except Exception as exc:
                    st.error(f"Selected source tables could not be prepared: {type(exc).__name__}: {exc}")
            else:
                st.info("Attach at least two source tables to create a linked dataset.")
        else:
            st.info("Attach CSV/XLSX tables to begin. The original files are retained separately from prepared data.")

    with project_tabs[2]:
        projects = _state_dict(PROJECTS_KEY)
        project = _get_project(projects, project_id, username)
        content = dict(project.get("content") or {})
        with st.expander("Independent project evidence integrity validation", expanded=False):
            st.caption(
                "Checks owner association, immutable version hashes, source/derived-file fingerprints and "
                "evidence references. It cannot authenticate the original source, permission, authorship or scientific validity."
            )
            if st.button(
                "Validate all project versions and attached evidence",
                key=f"rp_validate_project_integrity_{project_id}",
                disabled=archived,
            ):
                loaded_source_files = {}
                load_failures = []
                for file_id in (content.get("source_files") or {}):
                    try:
                        loaded_source_files[str(file_id)] = _load_source_file(
                            _state_dict(VAULT_KEY), str(file_id), username
                        )
                    except Exception as exc:
                        load_failures.append({
                            "file_id": str(file_id),
                            "error": type(exc).__name__,
                        })
                report = validate_project_evidence_integrity(
                    project, authenticated_owner=username, source_files=loaded_source_files
                )
                if load_failures:
                    report["confirmed_errors"].append({
                        "check": "source_file_loading",
                        "status": "FAILED",
                        "failures": load_failures,
                    })
                    report["counts"]["failed"] += 1
                    report["status"] = "FAILED"
                record = {
                    "record_id": hashlib.sha256(
                        (project_id + _now() + "integrity").encode()
                    ).hexdigest()[:24],
                    "dataset": "ALL_PROJECT_EVIDENCE",
                    "data_sha256": str(project.get("current_sha256") or ""),
                    "report": report,
                    "created_at_utc": _now(),
                }
                updated_content = copy.deepcopy(content)
                updated_content.setdefault("validation_reports", []).append(record)
                updated_content["validation_reports"] = updated_content["validation_reports"][-200:]
                try:
                    _save_content(
                        username,
                        project_id,
                        updated_content,
                        "Independent project evidence integrity validation recorded",
                    )
                    st.json(report)
                    st.success("Integrity report saved in a new immutable project version.")
                except Exception as exc:
                    st.error(f"Project integrity report could not be saved: {type(exc).__name__}: {exc}")

        content = dict(_get_project(_state_dict(PROJECTS_KEY), project_id, username).get("content") or {})
        datasets = list(content.get("datasets") or [])
        prepared_records = list(content.get("prepared_datasets") or [])
        prepared_map = _state_dict(PREPARED_KEY)
        options = {}
        for item in datasets:
            options["source:" + str(item["dataset_id"])] = f"Source · {item['filename']} · {item['sheet']}"
        for item in prepared_records:
            options["prepared:" + str(item["prepared_id"])] = f"Prepared · {item['prepared_id']} · {item.get('rows', 0)} rows"
        if not options:
            st.info("Attach a source dataset before validation or analysis.")
        else:
            selected = st.selectbox(
                "Dataset for validation and analysis",
                options=list(options),
                format_func=lambda item: options[item],
                key=f"rp_analysis_dataset_{project_id}",
            )
            dataset_kind, dataset_key = selected.split(":", 1)
            frame = None
            if dataset_kind == "source":
                try:
                    frame = _load_dataset(project, dataset_key, username)
                except Exception as exc:
                    st.error(f"Source dataset could not be loaded: {exc}")
            else:
                frame = prepared_map.get(dataset_key)
                if not isinstance(frame, pd.DataFrame):
                    st.warning("This prepared table is not loaded in the current session. Rebuild it from the saved source references and join specification.")
                    recipe = next((item for item in prepared_records if str(item.get("prepared_id")) == dataset_key), None)
                    if recipe and st.button("Rebuild from saved join specification", key=f"rp_rebuild_{project_id}_{dataset_key}", disabled=archived):
                        try:
                            left = _load_dataset_option(project, str(recipe["left_dataset_id"]), username)
                            right = _load_dataset_option(project, str(recipe["right_dataset_id"]), username)
                            rebuilt, report = join_research_datasets(
                                left, right,
                                left_key=str(recipe["left_key"]),
                                right_key=str(recipe["right_key"]),
                                how=str(recipe["join_type"]),
                                relationship=str(recipe["relationship"]),
                                confirm_many_to_many=bool(recipe.get("confirm_many_to_many")),
                            )
                            if _frame_fingerprint(rebuilt) != recipe.get("data_sha256"):
                                raise ValueError("Rebuilt table fingerprint differs from the saved result; source or transformation history changed.")
                            prepared_map[dataset_key] = rebuilt
                            st.session_state[PREPARED_KEY] = prepared_map
                            st.success("Prepared dataset rebuilt and fingerprint verified.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Rebuild refused: {type(exc).__name__}: {exc}")
            if isinstance(frame, pd.DataFrame):
                st.caption(f"{len(frame):,} rows · {len(frame.columns):,} columns · SHA-256 { _frame_fingerprint(frame) }")
                columns = [str(column) for column in frame.columns if str(column) not in {LINEAGE_COLUMN, JOIN_STATUS_COLUMN}]
                with st.expander("Independent structural validation", expanded=True):
                    key_columns = st.multiselect("Key columns to check", columns, key=f"rp_validate_keys_{project_id}")
                    required_columns = st.multiselect("Required columns", columns, key=f"rp_validate_required_{project_id}")
                    date_candidates = [
                        column for column in columns
                        if "date" in column.casefold() or "time" in column.casefold()
                    ]
                    selected_dates = st.multiselect(
                        "Date/time columns to parse",
                        columns,
                        default=date_candidates,
                        key=f"rp_validate_dates_{project_id}",
                    )
                    numeric_candidates = [
                        column for column in columns
                        if pd.api.types.is_numeric_dtype(frame[column])
                        or pd.to_numeric(frame[column], errors="coerce").notna().any()
                    ]
                    selected_validation_numeric = st.multiselect(
                        "Numeric fields to validate",
                        numeric_candidates,
                        key=f"rp_validate_numeric_{project_id}",
                    )
                    nonnegative_columns = st.multiselect(
                        "Fields that must be non-negative",
                        selected_validation_numeric,
                        key=f"rp_validate_nonnegative_{project_id}",
                    )
                    unit_columns = st.multiselect(
                        "Unit/currency fields to check for consistency",
                        columns,
                        key=f"rp_validate_units_{project_id}",
                    )
                    expected_units_text = st.text_area(
                        "Expected unit per column (optional; one column=unit per line)",
                        placeholder="quantity_unit=each\ncurrency=SAR",
                        key=f"rp_validate_expected_units_{project_id}",
                    )
                    expected_units = {}
                    for line in expected_units_text.splitlines():
                        if "=" in line:
                            field, unit = line.split("=", 1)
                            if field.strip() and unit.strip():
                                expected_units[field.strip()] = unit.strip()
                    if st.button("Run independent validation checks", key=f"rp_validate_run_{project_id}", disabled=archived):
                        try:
                            report = validate_research_dataset(
                                frame,
                                key_columns=key_columns,
                                required_columns=required_columns,
                                date_columns=selected_dates,
                                numeric_columns=selected_validation_numeric,
                                nonnegative_columns=nonnegative_columns,
                                unit_columns=unit_columns,
                                expected_units=expected_units,
                            )
                            record = {
                                "record_id": hashlib.sha256((_frame_fingerprint(frame) + _now()).encode()).hexdigest()[:24],
                                "dataset": selected,
                                "data_sha256": _frame_fingerprint(frame),
                                "report": report,
                                "created_at_utc": _now(),
                            }
                            _record_project_output(
                                username, project_id, collection="validation_reports",
                                record=record, message="Independent structural validation recorded",
                            )
                            st.json(report)
                        except Exception as exc:
                            st.error(f"Validation failed safely: {type(exc).__name__}: {exc}")

                with st.expander("Reproducibility check for saved analysis results", expanded=False):
                    st.caption(
                        "Re-runs the saved calculation against this exact source/prepared dataset and compares the stored output. "
                        "This checks reproducibility, not scientific validity or the suitability of the research design."
                    )
                    matching_analyses = [
                        item for item in content.get("analysis_records", [])
                        if isinstance(item, dict)
                        and str(item.get("dataset") or "") == selected
                        and item.get("result") is not None
                    ]
                    if matching_analyses:
                        analysis_by_id = {
                            str(item.get("record_id")): item
                            for item in matching_analyses
                        }
                        analysis_ids = list(analysis_by_id)
                        selected_analysis = st.selectbox(
                            "Saved analysis to reproduce",
                            analysis_ids,
                            format_func=lambda item: (
                                str(analysis_by_id[item].get("method") or "Analysis")
                                + " · "
                                + str(analysis_by_id[item].get("created_at_utc") or "")[:19]
                                + " · "
                                + item
                            ),
                            key=f"rp_reproduce_analysis_{project_id}_{selected}",
                        )
                        if st.button(
                            "Recalculate and compare saved result",
                            key=f"rp_reproduce_run_{project_id}_{selected}",
                            disabled=archived,
                        ):
                            try:
                                source_record = analysis_by_id[selected_analysis]
                                report = validate_analysis_reproducibility(frame, source_record)
                                validation_record = {
                                    "record_id": hashlib.sha256(
                                        (project_id + selected_analysis + _now() + "reproducibility").encode()
                                    ).hexdigest()[:24],
                                    "analysis_record_id": selected_analysis,
                                    "dataset": selected,
                                    "data_sha256": _frame_fingerprint(frame),
                                    "report": report,
                                    "created_at_utc": _now(),
                                }
                                _record_project_output(
                                    username,
                                    project_id,
                                    collection="validation_reports",
                                    record=validation_record,
                                    message="Saved analysis reproducibility validation recorded",
                                )
                                st.json(report)
                                if report["status"] == "FAILED":
                                    st.error("The stored result did not reproduce. Do not use it until the cause is resolved.")
                                else:
                                    st.warning(
                                        "The calculation reproduced, but this does not validate source permission, "
                                        "sampling, assumptions or scientific conclusions."
                                    )
                            except Exception as exc:
                                st.error(f"Analysis reproducibility check failed safely: {type(exc).__name__}: {exc}")
                    else:
                        st.info("No saved analysis records are linked to this dataset yet.")

                with st.expander("Descriptive statistics", expanded=False):
                    numeric_columns = [
                        column for column in columns
                        if pd.api.types.is_numeric_dtype(frame[column])
                        or pd.to_numeric(frame[column], errors="coerce").notna().any()
                    ]
                    selected_numeric = st.multiselect(
                        "Numeric variables",
                        numeric_columns,
                        key=f"rp_descriptive_cols_{project_id}",
                    )
                    if st.button("Calculate descriptive statistics", key=f"rp_descriptive_run_{project_id}", disabled=archived or not selected_numeric):
                        try:
                            summary = summarize_numeric_columns(frame, selected_numeric)
                            record = {
                                "record_id": hashlib.sha256((_frame_fingerprint(frame) + "descriptive" + _now()).encode()).hexdigest()[:24],
                                "method": "Descriptive statistics",
                                "dataset": selected,
                                "data_sha256": _frame_fingerprint(frame),
                                "result": summary.to_dict(orient="records"),
                                "created_at_utc": _now(),
                            }
                            _record_project_output(username, project_id, collection="analysis_records", record=record, message="Descriptive analysis saved")
                            st.dataframe(summary, use_container_width=True, hide_index=True)
                        except Exception as exc:
                            st.error(f"Descriptive analysis failed: {type(exc).__name__}: {exc}")

                with st.expander("Two-group hypothesis test", expanded=False):
                    numeric_columns = [
                        column for column in columns
                        if pd.api.types.is_numeric_dtype(frame[column])
                        or pd.to_numeric(frame[column], errors="coerce").notna().any()
                    ]
                    if numeric_columns and columns:
                        value_column = st.selectbox("Outcome / measurement", numeric_columns, key=f"rp_test_value_{project_id}")
                        group_candidates = [column for column in columns if column != value_column and frame[column].nunique(dropna=True) <= 30]
                        if group_candidates:
                            group_column = st.selectbox("Grouping variable", group_candidates, key=f"rp_test_group_{project_id}")
                            group_values = [value for value in frame[group_column].dropna().unique().tolist()]
                            if len(group_values) >= 2:
                                groups = st.columns(2)
                                group_a = groups[0].selectbox("Group A", group_values, key=f"rp_test_a_{project_id}")
                                group_b = groups[1].selectbox("Group B", group_values, index=1, key=f"rp_test_b_{project_id}")
                                method = st.selectbox("Method", ["welch_t", "mann_whitney"], format_func=lambda value: "Welch independent-samples t-test" if value == "welch_t" else "Mann-Whitney U", key=f"rp_test_method_{project_id}")
                                alpha = st.number_input("Significance threshold α", 0.001, 0.20, 0.05, 0.001, key=f"rp_test_alpha_{project_id}")
                                if st.button("Run declared two-group test", key=f"rp_test_run_{project_id}", disabled=archived or group_a == group_b):
                                    try:
                                        result = run_two_group_analysis(
                                            frame, value_column=value_column, group_column=group_column,
                                            group_a=group_a, group_b=group_b, method=method, alpha=alpha,
                                        )
                                        record = {
                                            "record_id": hashlib.sha256((_frame_fingerprint(frame) + method + _now()).encode()).hexdigest()[:24],
                                            "method": result["method"],
                                            "dataset": selected,
                                            "data_sha256": _frame_fingerprint(frame),
                                            "result": result,
                                            "created_at_utc": _now(),
                                        }
                                        _record_project_output(username, project_id, collection="analysis_records", record=record, message="Hypothesis test evidence saved")
                                        st.json(result)
                                    except Exception as exc:
                                        st.error(f"Hypothesis test failed safely: {type(exc).__name__}: {exc}")
                            else:
                                st.info("The selected grouping variable needs at least two observed groups.")
                        else:
                            st.info("No suitable categorical grouping variable is available.")
                    else:
                        st.info("Select a dataset with numeric measurement columns.")

                with st.expander("Paired before-and-after analysis", expanded=False):
                    numeric_columns = [
                        column for column in columns
                        if pd.api.types.is_numeric_dtype(frame[column])
                        or pd.to_numeric(frame[column], errors="coerce").notna().any()
                    ]
                    if len(numeric_columns) >= 2:
                        subject_candidates = [
                            column for column in columns
                            if column not in numeric_columns or frame[column].nunique(dropna=True) == len(frame)
                        ]
                        subject_column = st.selectbox(
                            "Unique subject / matched-pair identifier",
                            subject_candidates or columns,
                            key=f"rp_paired_subject_{project_id}",
                        )
                        pair_columns = st.columns(2)
                        before_column = pair_columns[0].selectbox(
                            "Before measurement", numeric_columns,
                            key=f"rp_paired_before_{project_id}",
                        )
                        after_candidates = [item for item in numeric_columns if item != before_column]
                        after_column = pair_columns[1].selectbox(
                            "After measurement", after_candidates or numeric_columns,
                            key=f"rp_paired_after_{project_id}",
                        )
                        paired_method = st.selectbox(
                            "Paired method",
                            ["paired_t", "wilcoxon"],
                            format_func=lambda value: "Paired-samples t-test" if value == "paired_t" else "Wilcoxon signed-rank test",
                            key=f"rp_paired_method_{project_id}",
                        )
                        if st.button(
                            "Run matched before-and-after analysis",
                            key=f"rp_paired_run_{project_id}",
                            disabled=archived or before_column == after_column,
                        ):
                            try:
                                result = run_before_after_analysis(
                                    frame,
                                    subject_column=subject_column,
                                    before_column=before_column,
                                    after_column=after_column,
                                    method=paired_method,
                                )
                                record = {
                                    "record_id": hashlib.sha256((_frame_fingerprint(frame) + "paired" + _now()).encode()).hexdigest()[:24],
                                    "method": result["method"],
                                    "dataset": selected,
                                    "data_sha256": _frame_fingerprint(frame),
                                    "result": result,
                                    "created_at_utc": _now(),
                                }
                                _record_project_output(
                                    username, project_id,
                                    collection="analysis_records",
                                    record=record,
                                    message="Paired before-and-after analysis saved",
                                )
                                st.json(result)
                            except Exception as exc:
                                st.error(f"Paired analysis refused or failed safely: {type(exc).__name__}: {exc}")
                    else:
                        st.info("At least two numeric measurement columns are required.")

                with st.expander("Correlation analysis", expanded=False):
                    numeric_columns = [
                        column for column in columns
                        if pd.api.types.is_numeric_dtype(frame[column])
                        or pd.to_numeric(frame[column], errors="coerce").notna().any()
                    ]
                    if len(numeric_columns) >= 2:
                        corr_columns = st.columns(2)
                        x_column = corr_columns[0].selectbox(
                            "Variable X", numeric_columns,
                            key=f"rp_corr_x_{project_id}",
                        )
                        y_options = [item for item in numeric_columns if item != x_column]
                        y_column = corr_columns[1].selectbox(
                            "Variable Y", y_options or numeric_columns,
                            key=f"rp_corr_y_{project_id}",
                        )
                        corr_method = st.selectbox(
                            "Correlation method",
                            ["pearson", "spearman"],
                            format_func=lambda value: "Pearson (linear association)" if value == "pearson" else "Spearman (rank / monotonic association)",
                            key=f"rp_corr_method_{project_id}",
                        )
                        if st.button(
                            "Calculate selected correlation",
                            key=f"rp_corr_run_{project_id}",
                            disabled=archived or x_column == y_column,
                        ):
                            try:
                                result = run_correlation_analysis(
                                    frame,
                                    x_column=x_column,
                                    y_column=y_column,
                                    method=corr_method,
                                )
                                record = {
                                    "record_id": hashlib.sha256((_frame_fingerprint(frame) + "corr" + _now()).encode()).hexdigest()[:24],
                                    "method": result["method"],
                                    "dataset": selected,
                                    "data_sha256": _frame_fingerprint(frame),
                                    "result": result,
                                    "created_at_utc": _now(),
                                }
                                _record_project_output(
                                    username, project_id,
                                    collection="analysis_records",
                                    record=record,
                                    message="Correlation analysis saved",
                                )
                                st.json(result)
                            except Exception as exc:
                                st.error(f"Correlation analysis refused or failed safely: {type(exc).__name__}: {exc}")
                    else:
                        st.info("At least two numeric measurement columns are required.")

                with st.expander("Holdout regression", expanded=False):
                    numeric_columns = [
                        column for column in columns
                        if pd.api.types.is_numeric_dtype(frame[column])
                        or pd.to_numeric(frame[column], errors="coerce").notna().any()
                    ]
                    if len(numeric_columns) >= 2:
                        target = st.selectbox("Dependent variable", numeric_columns, key=f"rp_reg_target_{project_id}")
                        split_strategy = st.selectbox(
                            "Holdout strategy",
                            ["random", "group", "chronological"],
                            format_func=lambda value: {
                                "random": "Random row split",
                                "group": "Group-aware split (keeps subjects together)",
                                "chronological": "Chronological split (latest periods held out)",
                            }[value],
                            key=f"rp_reg_strategy_{project_id}",
                        )
                        group_column = None
                        time_column = None
                        if split_strategy == "group":
                            group_candidates = [
                                column for column in columns
                                if column != target and frame[column].nunique(dropna=True) >= 2
                            ]
                            if group_candidates:
                                group_column = st.selectbox(
                                    "Group / subject identifier (excluded from predictors)",
                                    group_candidates,
                                    key=f"rp_reg_group_column_{project_id}",
                                )
                            else:
                                st.warning("No usable group identifier is present in this dataset.")
                        elif split_strategy == "chronological":
                            time_candidates = [
                                column for column in columns
                                if column != target
                                and pd.to_datetime(frame[column], errors="coerce", utc=True).notna().sum() >= 2
                            ]
                            if time_candidates:
                                time_column = st.selectbox(
                                    "Time/date field (latest periods are holdout; excluded from predictors)",
                                    time_candidates,
                                    key=f"rp_reg_time_column_{project_id}",
                                )
                            else:
                                st.warning("No usable date/time field is present for chronological holdout.")
                        excluded_split_column = group_column or time_column
                        feature_options = [
                            item for item in numeric_columns
                            if item != target and item != excluded_split_column
                        ]
                        features = st.multiselect(
                            "Independent variables",
                            feature_options,
                            key=f"rp_reg_features_{project_id}",
                        )
                        fraction = st.slider("Holdout share", 0.1, 0.4, 0.2, 0.05, key=f"rp_reg_fraction_{project_id}")
                        exclude = st.checkbox(
                            "Confirm complete-case exclusion for rows with missing/non-numeric model inputs or split identifiers",
                            key=f"rp_reg_exclude_{project_id}",
                        )
                        strategy_ready = (
                            split_strategy == "random"
                            or (split_strategy == "group" and bool(group_column))
                            or (split_strategy == "chronological" and bool(time_column))
                        )
                        if st.button(
                            "Fit training rows and evaluate holdout",
                            key=f"rp_reg_run_{project_id}",
                            disabled=archived or not features or not strategy_ready,
                        ):
                            try:
                                result = run_holdout_regression(
                                    frame,
                                    feature_columns=features,
                                    target_column=target,
                                    test_fraction=fraction,
                                    allow_complete_case_exclusion=exclude,
                                    split_strategy=split_strategy,
                                    group_column=group_column,
                                    time_column=time_column,
                                )
                                record = {
                                    "record_id": hashlib.sha256((_frame_fingerprint(frame) + "regression" + _now()).encode()).hexdigest()[:24],
                                    "method": result["method"],
                                    "dataset": selected,
                                    "data_sha256": _frame_fingerprint(frame),
                                    "result": result,
                                    "created_at_utc": _now(),
                                }
                                _record_project_output(username, project_id, collection="analysis_records", record=record, message="Holdout regression evidence saved")
                                st.json(result)
                            except Exception as exc:
                                st.error(f"Regression failed safely: {type(exc).__name__}: {exc}")

                if LINEAGE_COLUMN in frame.columns:
                    with st.expander("Trace a prepared row to source records", expanded=False):
                        row_number = st.number_input(
                            "Prepared row number",
                            min_value=1,
                            max_value=max(1, len(frame)),
                            value=1,
                            step=1,
                            key=f"rp_lineage_row_{project_id}",
                        )
                        st.json(lineage_for_row(frame.iloc[int(row_number) - 1]))

    with project_tabs[3]:
        projects = _state_dict(PROJECTS_KEY)
        project = _get_project(projects, project_id, username)
        content = dict(project.get("content") or {})
        versions = list(project.get("versions") or [])
        st.markdown("#### Immutable project versions")
        if versions:
            version_numbers = [int(item["version"]) for item in versions]
            st.dataframe(pd.DataFrame([
                {
                    "version": item.get("version"),
                    "created_at_utc": item.get("created_at_utc"),
                    "created_by": item.get("created_by"),
                    "message": item.get("message"),
                    "sha256": item.get("sha256"),
                }
                for item in versions
            ]), use_container_width=True, hide_index=True)
            compare_columns = st.columns(2)
            first = compare_columns[0].selectbox("Compare version", version_numbers, index=max(0, len(version_numbers) - 2), key=f"rp_compare_a_{project_id}")
            second = compare_columns[1].selectbox("With version", version_numbers, index=len(version_numbers) - 1, key=f"rp_compare_b_{project_id}")
            if st.button("Compare selected snapshots", key=f"rp_compare_run_{project_id}"):
                try:
                    comparison = compare_project_versions(
                        projects, project_id, owner=username, version_a=first, version_b=second
                    )
                    st.json(comparison)
                except Exception as exc:
                    st.error(f"Version comparison failed: {exc}")
            restore = st.selectbox("Restore an earlier version as a new version", version_numbers, key=f"rp_restore_version_{project_id}")
            if st.button("Restore selected snapshot", key=f"rp_restore_run_{project_id}", disabled=archived):
                try:
                    st.session_state[PROJECTS_KEY] = restore_project_version(
                        projects, project_id, owner=username, version_number=restore, now=_now()
                    )
                    _persist(username)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Version restoration failed safely: {exc}")
        else:
            st.info("No saved versions are available.")

        st.markdown("#### Full project backup and recovery")
        st.caption("The archive contains immutable project history, original source files, prepared datasets and source-row lineage.")
        if st.button("Build complete project archive", key=f"rp_export_run_{project_id}"):
            try:
                archive_bytes = _full_archive(project, project_id, username, _state_dict(PREPARED_KEY))
                st.session_state[f"rp_export_payload_{project_id}"] = archive_bytes
                st.success(f"Complete archive prepared ({len(archive_bytes):,} bytes). Verify the SHA-256 after downloading.")
            except Exception as exc:
                st.error(f"Project archive could not be created: {type(exc).__name__}: {exc}")
        archive_bytes = st.session_state.get(f"rp_export_payload_{project_id}")
        if archive_bytes:
            st.download_button(
                "Download full project archive",
                data=archive_bytes,
                file_name=f"shoir_research_project_{project_id}.zip",
                mime="application/zip",
                key=f"rp_export_download_{project_id}",
            )
            st.caption("Archive SHA-256: " + hashlib.sha256(archive_bytes).hexdigest())

        restore_upload = st.file_uploader(
            "Import a complete project archive",
            type=["zip"],
            key=f"rp_restore_archive_{project_id}",
            disabled=archived,
        )
        if st.button("Verify and import archive as a new project", key=f"rp_import_archive_{project_id}", disabled=restore_upload is None or archived):
            try:
                imported_projects, imported_id, imported_vault, imported_prepared = _import_full_archive(
                    restore_upload.getvalue(), username
                )
                current_vault = _state_dict(VAULT_KEY)
                current_prepared = _state_dict(PREPARED_KEY)
                merged_vault = copy.deepcopy(current_vault)
                for file_id, record in imported_vault.items():
                    existing = merged_vault.get(file_id)
                    if existing is not None:
                        if (
                            not isinstance(existing, dict)
                            or existing.get("owner_lc") != _owner(username)
                            or existing.get("source_sha256") != record.get("source_sha256")
                        ):
                            raise ValueError(
                                f"Existing file ID {file_id} conflicts with the imported project; no workspace state was changed."
                            )
                        continue
                    merged_vault[file_id] = record
                merged_raw, merged_compressed = _vault_sizes(merged_vault, username)
                owned_file_count = sum(
                    1 for item in merged_vault.values()
                    if isinstance(item, dict) and item.get("owner_lc") == _owner(username)
                )
                if owned_file_count > MAX_PROJECT_SOURCE_FILES:
                    raise ValueError(
                        f"Import would exceed the {MAX_PROJECT_SOURCE_FILES}-file per-workspace limit."
                    )
                if merged_raw > MAX_PROJECT_RAW_BYTES:
                    raise ValueError("Import would exceed the 50 MiB aggregate source-file limit.")
                if merged_compressed > MAX_PROJECT_COMPRESSED_BYTES:
                    raise ValueError("Import would exceed the 2 MiB aggregate compressed source limit.")
                merged_prepared = dict(current_prepared)
                merged_prepared.update(imported_prepared)
                # Commit the imported objects only after all ownership and
                # storage-capacity checks have succeeded.
                st.session_state[VAULT_KEY] = merged_vault
                st.session_state[PREPARED_KEY] = merged_prepared
                st.session_state[PROJECTS_KEY] = imported_projects
                st.session_state["shoir_research_active_project_id"] = imported_id
                _persist(username)
                st.success("Project, version history, source hashes and prepared datasets were verified and imported as a new owner-scoped project.")
                st.rerun()
            except Exception as exc:
                st.error(f"Project archive import refused: {type(exc).__name__}: {exc}")

        st.markdown("#### Activity and evidence records")
        activity = project.get("activity_log") or []
        if activity:
            st.dataframe(pd.DataFrame(activity[-50:]), use_container_width=True, hide_index=True)
        st.caption("Contribution and permission entries are user-recorded declarations; they do not authenticate authorship, data ownership or institutional approval.")

    with project_tabs[4]:
        if archived:
            st.info("Archived projects are read-only. Restore this project before editing manuscript sections.")
        st.subheader("Student research writing workspace")
        st.caption(
            "Draft the paper from your own writing. Select saved analytical evidence to carry into the document. "
            "The exporter does not invent sources, data, findings, citations or student contributions."
        )
        manuscript = copy.deepcopy(dict(content.get("manuscript") or {}))
        with st.expander("Structured APA 7 reference manager", expanded=False):
            st.caption(
                "Add bibliographic details from the original source. Authors should be entered one per line in APA form "
                "(Surname, A. A.) or as the exact corporate-author name. Generated formatting is a draft; source details are not verified."
            )
            structured_references = list(content.get("structured_references") or [])
            with st.form(f"rp_reference_add_form_{project_id}"):
                ref_type = st.selectbox(
                    "Source type",
                    [
                        "journal_article", "book", "webpage", "report",
                        "conference_paper", "thesis",
                    ],
                    format_func=lambda value: {
                        "journal_article": "Journal article",
                        "book": "Book",
                        "webpage": "Webpage",
                        "report": "Report",
                        "conference_paper": "Conference paper",
                        "thesis": "Thesis / dissertation",
                    }[value],
                )
                ref_authors = st.text_area(
                    "Authors / corporate author (one per line)",
                    placeholder="Aldawood, A. A.\nSmith, J. R.",
                )
                ref_year = st.text_input("Publication year (YYYY or n.d.)")
                ref_title = st.text_input("Title (use APA sentence case)")
                ref_source = st.text_input("Journal / website name (where applicable)")
                ref_volume = st.text_input("Journal volume")
                ref_issue = st.text_input("Journal issue")
                ref_pages = st.text_input("Page range / article number")
                ref_publisher = st.text_input("Publisher / issuing organization")
                ref_conference = st.text_input("Conference name (conference papers)")
                ref_location = st.text_input("Conference location (optional)")
                ref_institution = st.text_input("Degree-granting institution (theses)")
                ref_thesis_type = st.text_input("Thesis type (e.g. Undergraduate thesis)")
                ref_repository = st.text_input("Repository (optional)")
                ref_doi = st.text_input("DOI (preferred where available)")
                ref_url = st.text_input("URL (used when DOI is not supplied)")
                add_reference = st.form_submit_button(
                    "Format and save reference",
                    disabled=archived,
                )
            if add_reference:
                try:
                    candidate = {
                        "reference_id": hashlib.sha256(
                            (project_id + ref_title + ref_year + _now()).encode()
                        ).hexdigest()[:24],
                        "reference_type": ref_type,
                        "authors": [line.strip() for line in ref_authors.splitlines() if line.strip()],
                        "year": ref_year.strip(),
                        "title": ref_title.strip(),
                        "source_title": ref_source.strip(),
                        "volume": ref_volume.strip(),
                        "issue": ref_issue.strip(),
                        "pages": ref_pages.strip(),
                        "publisher": ref_publisher.strip(),
                        "conference_name": ref_conference.strip(),
                        "location": ref_location.strip(),
                        "institution": ref_institution.strip(),
                        "thesis_type": ref_thesis_type.strip(),
                        "repository": ref_repository.strip(),
                        "doi": ref_doi.strip(),
                        "url": ref_url.strip(),
                        "created_at_utc": _now(),
                    }
                    formatted = format_apa7_reference(candidate)
                    existing_audit = audit_apa7_references(structured_references + [candidate])
                    duplicate_locator = any(
                        item.get("issue") == "DUPLICATE_DOI_OR_URL"
                        for item in existing_audit.get("errors", [])
                    )
                    if duplicate_locator:
                        raise ValueError("This DOI/URL already exists in the project's reference list.")
                    current = _get_project(_state_dict(PROJECTS_KEY), project_id, username)
                    current_content = copy.deepcopy(dict(current.get("content") or {}))
                    current_refs = list(current_content.get("structured_references") or [])
                    current_refs.append(candidate)
                    current_content["structured_references"] = current_refs[-500:]
                    _save_content(
                        username, project_id, current_content,
                        "APA 7 reference added to project",
                    )
                    st.success("Reference formatted and saved. Check the source metadata before citing it.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Reference was not saved: {type(exc).__name__}: {exc}")

            if structured_references:
                reference_report = audit_apa7_references(structured_references)
                st.json(reference_report)
                st.markdown("**APA 7 reference-list drafts**")
                for reference in structured_references:
                    try:
                        item = format_apa7_reference(reference)
                        st.markdown(item["apa7_text"])
                        st.caption(
                            f"In-text citation example: {item['in_text_citation_example']} · "
                            "Source verification: not performed"
                        )
                    except Exception as exc:
                        st.error(
                            f"{reference.get('reference_id')}: {type(exc).__name__}: {exc}"
                        )
                ref_labels = {
                    str(item.get("reference_id")): str(item.get("title") or item.get("reference_id"))
                    for item in structured_references
                }
                remove_ref_id = st.selectbox(
                    "Reference to remove",
                    options=list(ref_labels),
                    format_func=lambda value: ref_labels.get(value, value),
                    key=f"rp_reference_remove_{project_id}",
                    disabled=archived,
                )
                if st.button(
                    "Remove selected reference",
                    key=f"rp_reference_remove_button_{project_id}",
                    disabled=archived or not remove_ref_id,
                ):
                    current = _get_project(_state_dict(PROJECTS_KEY), project_id, username)
                    current_content = copy.deepcopy(dict(current.get("content") or {}))
                    current_content["structured_references"] = [
                        item for item in current_content.get("structured_references", [])
                        if str(item.get("reference_id")) != str(remove_ref_id)
                    ]
                    _save_content(username, project_id, current_content, "APA 7 reference removed")
                    st.success("Reference removed from the project.")
                    st.rerun()
            else:
                st.info("No structured references have been added to this project.")

        available_analyses = [
            item for item in content.get("analysis_records", [])
            if isinstance(item, dict) and item.get("record_id")
        ]
        available_validations = [
            item for item in content.get("validation_reports", [])
            if isinstance(item, dict) and item.get("record_id")
        ]
        analysis_labels = {
            str(item["record_id"]): (
                str(item.get("method") or "Analysis")
                + " · "
                + str(item.get("created_at_utc") or "")[:19]
                + " · "
                + str(item.get("record_id"))
            )
            for item in available_analyses
        }
        validation_labels = {
            str(item["record_id"]): (
                str((item.get("report") or {}).get("status") or "Validation")
                + " · "
                + str(item.get("created_at_utc") or "")[:19]
                + " · "
                + str(item.get("record_id"))
            )
            for item in available_validations
        }
        selected_analysis_ids = st.multiselect(
            "Computed analysis records to include",
            options=list(analysis_labels),
            default=[item for item in manuscript.get("selected_analysis_ids", []) if item in analysis_labels],
            format_func=lambda value: analysis_labels.get(value, value),
            key=f"rp_manuscript_analysis_{project_id}",
            disabled=archived,
        )
        selected_validation_ids = st.multiselect(
            "Structural validation reports to include",
            options=list(validation_labels),
            default=[item for item in manuscript.get("selected_validation_ids", []) if item in validation_labels],
            format_func=lambda value: validation_labels.get(value, value),
            key=f"rp_manuscript_validation_{project_id}",
            disabled=archived,
        )
        with st.form(f"rp_manuscript_form_{project_id}"):
            title = st.text_input(
                "Research paper title",
                value=str(manuscript.get("title") or project.get("title") or ""),
                max_chars=300,
            )
            authors = st.text_input(
                "Student author(s) and affiliation",
                value=str(manuscript.get("authors_affiliation") or ""),
                help="Enter actual author names, order and affiliations. This is not independently authenticated.",
            )
            fields = [
                ("abstract", "Abstract"),
                ("keywords", "Keywords"),
                ("introduction", "Introduction"),
                ("problem_statement", "Problem statement"),
                ("research_gap", "Research gap"),
                ("objectives", "Objectives"),
                ("literature_review", "Literature review"),
                ("methodology", "Methodology"),
                ("data_and_variables", "Data and variables"),
                ("results", "Results"),
                ("statistical_analysis", "Statistical analysis"),
                ("discussion", "Discussion"),
                ("limitations", "Limitations"),
                ("conclusion", "Conclusion"),
                ("references", "References (student-supplied; one reference per paragraph)"),
            ]
            new_manuscript = {
                "title": title.strip(),
                "authors_affiliation": authors.strip(),
            }
            for key, label in fields:
                new_manuscript[key] = st.text_area(
                    label,
                    value=str(manuscript.get(key) or ""),
                    height=100 if key in {"abstract", "results", "methodology", "literature_review", "discussion", "references"} else 75,
                    key=f"rp_manuscript_{key}_{project_id}",
                )
            save_manuscript = st.form_submit_button(
                "Save manuscript draft as a new project version",
                type="primary",
                disabled=archived,
            )
        if save_manuscript:
            content["manuscript"] = {
                **new_manuscript,
                "selected_analysis_ids": list(selected_analysis_ids),
                "selected_validation_ids": list(selected_validation_ids),
                "saved_at_utc": _now(),
                "authorship_note": "Student-entered working draft; authorship is not independently authenticated.",
            }
            try:
                _save_content(username, project_id, content, "Research manuscript draft updated")
                st.success("Manuscript saved to the project version history.")
                st.rerun()
            except Exception as exc:
                st.error(f"Manuscript draft could not be saved safely: {type(exc).__name__}: {exc}")

        current_project = _get_project(_state_dict(PROJECTS_KEY), project_id, username)
        current_content = dict(current_project.get("content") or {})
        current_manuscript = dict(current_content.get("manuscript") or {})
        if current_manuscript:
            analysis_ids = current_manuscript.get("selected_analysis_ids") or []
            validation_ids = current_manuscript.get("selected_validation_ids") or []
            audit = audit_manuscript(
                current_project,
                current_manuscript,
                analysis_ids,
                validation_ids,
            )
            st.markdown("#### Manuscript completeness review")
            st.json(audit)
            if audit["missing_sections"]:
                st.warning("This manuscript is incomplete. Fill the missing sections and attach relevant evidence before academic review.")
            else:
                st.info("All requested content sections have text and selected records. This is not proof of scientific quality, valid citations or external submission compliance.")
            if st.button(
                "Generate editable Word draft (.docx)",
                key=f"rp_manuscript_generate_{project_id}",
            ):
                try:
                    docx_bytes, export_report = build_manuscript_docx(
                        current_project,
                        current_manuscript,
                        selected_analysis_ids=analysis_ids,
                        selected_validation_ids=validation_ids,
                    )
                    attachment = attach_generated_evidence_to_project(
                        username,
                        project_id,
                        filename="research_manuscript_draft.docx",
                        raw=docx_bytes,
                        evidence_type="RESEARCH_MANUSCRIPT_DRAFT",
                        description="Student-authored project manuscript working draft. Requires human academic, citation and layout review.",
                    )
                    export_report["project_attachment"] = attachment
                    st.session_state[f"rp_manuscript_docx_{project_id}"] = docx_bytes
                    st.session_state[f"rp_manuscript_report_{project_id}"] = export_report
                except Exception as exc:
                    st.error(f"Word export failed safely: {type(exc).__name__}: {exc}")
            export_bytes = st.session_state.get(f"rp_manuscript_docx_{project_id}")
            if isinstance(export_bytes, bytes):
                export_report = st.session_state.get(f"rp_manuscript_report_{project_id}") or {}
                st.json(export_report)
                st.download_button(
                    "Download editable research paper draft",
                    data=export_bytes,
                    file_name="shoir_research_manuscript_draft.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    key=f"rp_manuscript_download_{project_id}",
                )
        else:
            st.info("Enter your actual research content and save the manuscript draft to enable DOCX generation.")
        st.caption(
            "References are reproduced from the text you supply. Check each source and format references using APA 7 "
            "where the target journal or organiser requires it. No official paper template is claimed."
        )




def attach_supply_chain_analysis_to_project(
    username: str,
    project_id: str,
    *,
    artifact_key: str,
    artifact: dict[str, Any],
    table: pd.DataFrame,
    original_source_bytes: bytes,
) -> dict[str, Any]:
    """Attach an uploaded supply-chain source and derived table as project evidence."""
    _ensure_loaded(username)
    user = _owner(username)
    if not isinstance(artifact, dict) or not isinstance(table, pd.DataFrame):
        raise TypeError("A saved supply-chain result and output table are required.")
    if not original_source_bytes:
        raise ValueError("Original source bytes are required to attach evidence.")
    expected_source_hash = str(artifact.get("source_sha256") or "")
    actual_source_hash = hashlib.sha256(original_source_bytes).hexdigest()
    if not expected_source_hash or expected_source_hash != actual_source_hash:
        raise ValueError("The source upload does not match the hash used for this analysis.")
    if table.empty:
        raise ValueError("Empty analysis output cannot be attached as evidence.")

    projects = _state_dict(PROJECTS_KEY)
    project = _get_project(projects, project_id, username)
    if bool(project.get("archived")):
        raise ValueError("Restore the research project before attaching new evidence.")
    content = copy.deepcopy(dict(project.get("content") or {}))
    vault = _state_dict(VAULT_KEY)

    source_name = str(artifact.get("source_file_name") or "supply_chain_source.csv")
    source_id = _store_source_file(vault, username, source_name, original_source_bytes)
    output_bytes = safe_csv_bytes(table)
    output_name = "derived_" + re.sub(
        r"[^A-Za-z0-9_-]+", "_", str(artifact_key)
    ).strip("_")[:60] + ".csv"
    output_id = _store_source_file(vault, username, output_name, output_bytes)

    content.setdefault("source_files", {})
    content["source_files"][source_id] = {
        "file_id": source_id,
        "filename": source_name,
        "source_sha256": actual_source_hash,
        "raw_bytes": len(original_source_bytes),
        "evidence_type": "ORIGINAL_USER_UPLOAD",
        "attached_at_utc": _now(),
    }
    content["source_files"][output_id] = {
        "file_id": output_id,
        "filename": output_name,
        "source_sha256": hashlib.sha256(output_bytes).hexdigest(),
        "raw_bytes": len(output_bytes),
        "evidence_type": "DERIVED_ANALYSIS_OUTPUT",
        "attached_at_utc": _now(),
    }

    summary = _json_safe_value(artifact.get("summary") or {})
    source_reference = str(artifact.get("source_reference") or "")
    analysis_record = {
        "record_id": hashlib.sha256(
            (project_id + artifact_key + actual_source_hash + hashlib.sha256(output_bytes).hexdigest()).encode()
        ).hexdigest()[:24],
        "method": str(artifact.get("label") or artifact_key),
        "artifact_key": str(artifact_key),
        "source_file_id": source_id,
        "source_filename": source_name,
        "source_sha256": actual_source_hash,
        "output_file_id": output_id,
        "output_filename": output_name,
        "output_sha256": hashlib.sha256(output_bytes).hexdigest(),
        "output_rows": int(len(table)),
        "output_columns": [str(column) for column in table.columns],
        "provenance": str(artifact.get("provenance") or "UNSPECIFIED"),
        "source_reference": source_reference,
        "observation_period": str(artifact.get("observation_period") or ""),
        "measurement_unit": str(artifact.get("unit") or ""),
        "summary": summary,
        "created_at_utc": _now(),
        "verification_status": "COMPUTED_FROM_HASHED_USER_SOURCE_NOT_INDEPENDENTLY_VALIDATED",
    }
    existing = list(content.get("analysis_records") or [])
    if any(item.get("record_id") == analysis_record["record_id"] for item in existing if isinstance(item, dict)):
        return {"status": "ALREADY_ATTACHED", "record_id": analysis_record["record_id"]}

    content.setdefault("generated_evidence", []).append({
        "evidence_id": analysis_record["record_id"],
        "source_file_id": source_id,
        "derived_file_id": output_id,
        "method": analysis_record["method"],
        "source_sha256": actual_source_hash,
        "derived_sha256": analysis_record["output_sha256"],
        "created_at_utc": analysis_record["created_at_utc"],
    })
    content["generated_evidence"] = content["generated_evidence"][-500:]
    content["analysis_records"] = (existing + [analysis_record])[-500:]
    updated = save_project_version(
        projects,
        project_id,
        owner=username,
        content=content,
        message=f"Supply-chain evidence attached: {analysis_record['method']}",
        now=_now(),
        action="ATTACH_ANALYSIS_EVIDENCE",
    )
    st.session_state[PROJECTS_KEY] = updated
    st.session_state[VAULT_KEY] = vault
    try:
        saved = bool(save_user_workspace(username, st.session_state))
    except Exception as exc:
        saved = False
        save_error = f"{type(exc).__name__}: {exc}"
    else:
        save_error = ""
    if not saved:
        return {
            "status": "SESSION_STATE_UPDATED_SAVE_NOT_CONFIRMED",
            "record_id": analysis_record["record_id"],
            "warning": save_error or "Managed workspace save failed. Download the complete project archive before leaving.",
        }
    return {
        "status": "SAVED",
        "record_id": analysis_record["record_id"],
        "project_id": project_id,
        "source_sha256": actual_source_hash,
        "derived_sha256": analysis_record["output_sha256"],
        "durable_backend_configured": durable_backend_configured(),
    }
