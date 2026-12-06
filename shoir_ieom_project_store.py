"""Versioned, owner-isolated research-project records for the IEOM workbench.

This module stores JSON-safe research record snapshots inside the caller's
existing authenticated workspace. It does not create a second database and
does not retain uploaded source-file bytes.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping

PROJECT_FORMAT = "shoir-ieom-research-project"
PROJECT_SCHEMA_VERSION = 1


def _owner_key(owner: str) -> str:
    value = str(owner or "").strip().casefold()
    if not value or value in {"guest", "guest visitor"}:
        raise PermissionError("An authenticated project owner is required.")
    return value


def _stamp(value: str | datetime | None = None) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    if isinstance(value, datetime):
        point = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return point.astimezone(timezone.utc).isoformat(timespec="seconds")
    text = str(value).strip()
    if not text:
        raise ValueError("Timestamp cannot be blank.")
    return text


def _json_copy(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError("Research project content must be a mapping.")
    try:
        encoded = json.dumps(
            dict(value), ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        )
        copied = json.loads(encoded)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Research project content is not JSON-safe: {exc}") from exc
    if not isinstance(copied, dict):
        raise ValueError("Research project content must be a JSON object.")
    return copied


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _activity(action: str, actor: str, timestamp: str, message: str) -> dict[str, str]:
    return {
        "event_id": uuid.uuid4().hex,
        "action": str(action),
        "actor": actor,
        "created_at_utc": timestamp,
        "message": str(message)[:300],
    }


def _owned_project(
    projects: Mapping[str, Mapping[str, Any]], project_id: str, owner: str
) -> Mapping[str, Any]:
    key = str(project_id or "").strip()
    project = projects.get(key)
    if not isinstance(project, Mapping):
        raise KeyError("Research project not found.")
    if str(project.get("owner_lc") or "").casefold() != _owner_key(owner):
        raise PermissionError("Research project is not owned by the signed-in user.")
    return project


def create_project(
    projects: Mapping[str, Mapping[str, Any]],
    *,
    owner: str,
    title: str,
    content: Mapping[str, Any] | None = None,
    project_id: str | None = None,
    now: str | datetime | None = None,
) -> tuple[dict[str, Any], str]:
    owner_lc = _owner_key(owner)
    label = str(title or "").strip()
    if not label:
        raise ValueError("Project title is required.")
    if len(label) > 200:
        raise ValueError("Project title must not exceed 200 characters.")
    result = copy.deepcopy(dict(projects or {}))
    identifier = str(project_id or uuid.uuid4().hex).strip()
    if not identifier or identifier in result:
        raise ValueError("Project identifier is blank or already exists.")
    stamp = _stamp(now)
    snapshot = _json_copy(content or {})
    digest = _sha256(snapshot)
    version = {
        "version": 1,
        "created_at_utc": stamp,
        "created_by": owner_lc,
        "message": "Project created",
        "sha256": digest,
        "content_snapshot": snapshot,
    }
    result[identifier] = {
        "project_id": identifier,
        "owner_lc": owner_lc,
        "title": label,
        "created_at_utc": stamp,
        "updated_at_utc": stamp,
        "archived": False,
        "current_version": 1,
        "current_sha256": digest,
        "content": snapshot,
        "versions": [version],
        "activity_log": [_activity("CREATE", owner_lc, stamp, "Project created")],
    }
    return result, identifier


def list_projects(
    projects: Mapping[str, Mapping[str, Any]],
    owner: str,
    *,
    include_archived: bool = False,
) -> list[str]:
    owner_lc = _owner_key(owner)
    matches = [
        (identifier, project)
        for identifier, project in (projects or {}).items()
        if isinstance(project, Mapping)
        and str(project.get("owner_lc") or "").casefold() == owner_lc
        and (include_archived or not bool(project.get("archived")))
    ]
    matches.sort(key=lambda item: str(item[1].get("updated_at_utc") or ""), reverse=True)
    return [identifier for identifier, _ in matches]


def rename_project(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    title: str,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Rename a project while retaining all versions and evidence metadata."""
    _owned_project(projects or {}, project_id, owner)
    label = str(title or "").strip()
    if not label:
        raise ValueError("Project title is required.")
    if len(label) > 200:
        raise ValueError("Project title must not exceed 200 characters.")
    result = copy.deepcopy(dict(projects or {}))
    project = result[str(project_id)]
    if bool(project.get("archived")):
        raise ValueError("Archived projects must be restored before renaming.")
    if label == str(project.get("title") or ""):
        return result
    stamp = _stamp(now)
    project["title"] = label
    project["updated_at_utc"] = stamp
    project.setdefault("activity_log", []).append(
        _activity("RENAME", _owner_key(owner), stamp, f"Project renamed to {label}")
    )
    project["activity_log"] = project["activity_log"][-200:]
    return result


def save_project_version(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    content: Mapping[str, Any],
    message: str = "Research record saved",
    now: str | datetime | None = None,
    action: str = "SAVE",
) -> dict[str, Any]:
    _owned_project(projects or {}, project_id, owner)
    result = copy.deepcopy(dict(projects or {}))
    project = result[str(project_id)]
    if bool(project.get("archived")):
        raise ValueError("Archived projects must be restored before editing.")
    snapshot = _json_copy(content)
    digest = _sha256(snapshot)
    if digest == str(project.get("current_sha256") or "") and snapshot == project.get("content"):
        return result
    stamp = _stamp(now)
    next_version = max(
        (int(item.get("version", 0)) for item in project.get("versions", []) if isinstance(item, Mapping)),
        default=0,
    ) + 1
    project.setdefault("versions", []).append({
        "version": next_version,
        "created_at_utc": stamp,
        "created_by": _owner_key(owner),
        "message": str(message)[:300],
        "sha256": digest,
        "content_snapshot": snapshot,
    })
    project["content"] = snapshot
    project["current_version"] = next_version
    project["current_sha256"] = digest
    project["updated_at_utc"] = stamp
    project.setdefault("activity_log", []).append(
        _activity(action, _owner_key(owner), stamp, message)
    )
    project["activity_log"] = project["activity_log"][-200:]
    return result


def duplicate_project(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    title: str | None = None,
    now: str | datetime | None = None,
) -> tuple[dict[str, Any], str]:
    original = _owned_project(projects or {}, project_id, owner)
    new_title = title or f"Copy of {original.get('title') or 'Research project'}"
    result, new_id = create_project(
        projects,
        owner=owner,
        title=new_title,
        content=original.get("content") or {},
        now=now,
    )
    copy_record = result[new_id]
    copy_record["source_project_id"] = str(project_id)
    copy_record["activity_log"].append(
        _activity("DUPLICATE", _owner_key(owner), _stamp(now), f"Duplicated from {project_id}")
    )
    return result, new_id


def archive_project(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    archived: bool = True,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    _owned_project(projects or {}, project_id, owner)
    result = copy.deepcopy(dict(projects or {}))
    project = result[str(project_id)]
    project["archived"] = bool(archived)
    stamp = _stamp(now)
    project["updated_at_utc"] = stamp
    label = "ARCHIVE" if archived else "UNARCHIVE"
    project.setdefault("activity_log", []).append(
        _activity(label, _owner_key(owner), stamp, f"Project {'archived' if archived else 'restored'}")
    )
    project["activity_log"] = project["activity_log"][-200:]
    return result


def restore_project_version(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    version_number: int,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    project = _owned_project(projects or {}, project_id, owner)
    versions = project.get("versions") or []
    selected = next(
        (item for item in versions if isinstance(item, Mapping) and int(item.get("version", 0)) == int(version_number)),
        None,
    )
    if selected is None:
        raise KeyError("Requested research project version does not exist.")
    snapshot = _json_copy(selected.get("content_snapshot") or {})
    if not hmac.compare_digest(_sha256(snapshot), str(selected.get("sha256") or "")):
        raise ValueError("Saved version checksum failed; restore was refused.")
    return save_project_version(
        projects, project_id, owner=owner, content=snapshot,
        message=f"Restored saved version {int(version_number)} as a new version",
        now=now, action="RESTORE_VERSION",
    )


def record_student_contribution(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    contribution_type: str,
    description: str,
    source_references: list[str] | None = None,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Record a student-entered contribution without presenting it as verified proof."""
    _owned_project(projects or {}, project_id, owner)
    label = str(contribution_type or "").strip().upper()
    allowed = {
        "RESEARCH_DECISION", "DATA_ANALYSIS", "EXPERIMENT",
        "WRITING", "LITERATURE_REVIEW", "VALIDATION", "SUPERVISOR_DISCUSSION",
    }
    if label not in allowed:
        raise ValueError("Unsupported contribution type.")
    note = str(description or "").strip()
    if not note:
        raise ValueError("Contribution description is required.")
    if len(note) > 4000:
        raise ValueError("Contribution description must not exceed 4,000 characters.")
    result = copy.deepcopy(dict(projects or {}))
    project = result[str(project_id)]
    if bool(project.get("archived")):
        raise ValueError("Archived projects cannot accept contribution entries.")
    stamp = _stamp(now)
    references = [str(item).strip()[:500] for item in (source_references or []) if str(item).strip()]
    entry = {
        "contribution_id": uuid.uuid4().hex,
        "contribution_type": label,
        "description": note,
        "created_by": _owner_key(owner),
        "created_at_utc": stamp,
        "source_references": references[:50],
        "verification_status": "USER_RECORDED_UNVERIFIED",
    }
    project.setdefault("contribution_log", []).append(entry)
    project["contribution_log"] = project["contribution_log"][-500:]
    project["updated_at_utc"] = stamp
    project.setdefault("activity_log", []).append(
        _activity("STUDENT_CONTRIBUTION_RECORDED", _owner_key(owner), stamp, f"{label}: {note[:220]}")
    )
    project["activity_log"] = project["activity_log"][-200:]
    return result


def export_project_bundle(
    project: Mapping[str, Any], *, owner: str, exported_at: str | datetime | None = None
) -> bytes:
    if not isinstance(project, Mapping):
        raise TypeError("A research project record is required.")
    if str(project.get("owner_lc") or "").casefold() != _owner_key(owner):
        raise PermissionError("Research project is not owned by the signed-in user.")
    safe_project = _json_copy(project)
    envelope = {
        "format": PROJECT_FORMAT,
        "schema_version": PROJECT_SCHEMA_VERSION,
        "exported_at_utc": _stamp(exported_at),
        "project": safe_project,
        "project_sha256": _sha256(safe_project),
    }
    return _canonical(envelope)


def import_project_bundle(
    raw: bytes | str,
    *,
    owner: str,
    projects: Mapping[str, Mapping[str, Any]] | None = None,
    now: str | datetime | None = None,
) -> tuple[dict[str, Any], str]:
    owner_lc = _owner_key(owner)
    try:
        payload = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        if len(payload.encode("utf-8")) > 20 * 1024 * 1024:
            raise ValueError("Project backup exceeds the 20 MiB import limit.")
        envelope = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError) as exc:
        raise ValueError("Project backup is not valid UTF-8 JSON.") from exc
    if not isinstance(envelope, dict) or envelope.get("format") != PROJECT_FORMAT:
        raise ValueError("Unsupported project backup format.")
    if int(envelope.get("schema_version", 0)) != PROJECT_SCHEMA_VERSION:
        raise ValueError("Unsupported project backup schema version.")
    source_project = envelope.get("project")
    if not isinstance(source_project, dict):
        raise ValueError("Project backup does not contain a project object.")
    expected = str(envelope.get("project_sha256") or "")
    if not hmac.compare_digest(_sha256(source_project), expected):
        raise ValueError("Project backup checksum failed; import was refused.")

    content = _json_copy(source_project.get("content") or {})
    versions = source_project.get("versions")
    if not isinstance(versions, list) or not versions:
        raise ValueError("Project backup has no version history.")
    verified_versions = []
    for position, item in enumerate(versions, start=1):
        if not isinstance(item, dict) or int(item.get("version", 0)) != position:
            raise ValueError("Project version history is malformed or out of order.")
        snapshot = _json_copy(item.get("content_snapshot") or {})
        if not hmac.compare_digest(_sha256(snapshot), str(item.get("sha256") or "")):
            raise ValueError(f"Checksum failed for saved version {position}.")
        verified_versions.append(copy.deepcopy(item))
    if int(source_project.get("current_version", 0)) != len(verified_versions):
        raise ValueError("Current project version does not match the history.")
    if not hmac.compare_digest(_sha256(content), str(source_project.get("current_sha256") or "")):
        raise ValueError("Current project content checksum failed.")
    if content != verified_versions[-1]["content_snapshot"]:
        raise ValueError("Current project content does not match the latest saved version.")

    title = str(source_project.get("title") or "Imported research project").strip()
    result, imported_id = create_project(
        projects or {}, owner=owner_lc, title=title, content=content, now=now
    )
    imported = result[imported_id]
    imported["versions"] = verified_versions
    imported["current_version"] = len(verified_versions)
    imported["current_sha256"] = _sha256(content)
    imported["source_project_id"] = str(source_project.get("project_id") or "")
    imported["imported_history_unverified"] = True
    imported["activity_log"].append(
        _activity("IMPORT", owner_lc, _stamp(now), "Imported a checksum-verified project backup; source authorship is not authenticated")
    )
    imported["activity_log"] = imported["activity_log"][-200:]
    return result, imported_id



def compare_project_versions(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    version_a: int,
    version_b: int,
) -> dict[str, Any]:
    """Compare two immutable snapshots without changing project history."""
    project = _owned_project(projects or {}, project_id, owner)
    versions = project.get("versions") or []

    def load(number: int) -> dict[str, Any]:
        selected = next(
            (
                item for item in versions
                if isinstance(item, Mapping) and int(item.get("version", 0)) == int(number)
            ),
            None,
        )
        if selected is None:
            raise KeyError(f"Research project version {number} does not exist.")
        snapshot = _json_copy(selected.get("content_snapshot") or {})
        if not hmac.compare_digest(_sha256(snapshot), str(selected.get("sha256") or "")):
            raise ValueError(f"Saved version {number} checksum failed; comparison was refused.")
        return snapshot

    left = load(version_a)
    right = load(version_b)
    changes: list[dict[str, Any]] = []

    def walk(path: str, old: Any, new: Any) -> None:
        if type(old) is dict and type(new) is dict:
            for key in sorted(set(old) | set(new)):
                child = f"{path}.{key}" if path else str(key)
                if key not in old:
                    changes.append({"path": child, "change": "ADDED", "before": None, "after": new[key]})
                elif key not in new:
                    changes.append({"path": child, "change": "REMOVED", "before": old[key], "after": None})
                else:
                    walk(child, old[key], new[key])
            return
        if old != new:
            changes.append({"path": path or "$", "change": "CHANGED", "before": old, "after": new})

    walk("", left, right)
    return {
        "project_id": str(project_id),
        "version_a": int(version_a),
        "version_b": int(version_b),
        "sha256_a": _sha256(left),
        "sha256_b": _sha256(right),
        "change_count": len(changes),
        "changes": changes[:500],
        "truncated": len(changes) > 500,
    }


def delete_project(
    projects: Mapping[str, Mapping[str, Any]],
    project_id: str,
    *,
    owner: str,
    confirmation_title: str,
) -> dict[str, Any]:
    """Permanently delete an owner-scoped project after exact-title confirmation."""
    project = _owned_project(projects or {}, project_id, owner)
    expected = str(project.get("title") or "").strip()
    supplied = str(confirmation_title or "").strip()
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise ValueError("Exact project-title confirmation is required for permanent deletion.")
    result = copy.deepcopy(dict(projects or {}))
    del result[str(project_id)]
    return result
