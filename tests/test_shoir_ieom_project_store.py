"""Tests for owner-isolated, versioned IEOM research-project records."""
from __future__ import annotations

import json

import pytest

from shoir_ieom_project_store import (
    archive_project,
    create_project,
    duplicate_project,
    export_project_bundle,
    import_project_bundle,
    list_projects,
    restore_project_version,
    save_project_version,
)


def test_project_versions_are_immutable_and_restore_creates_a_new_version():
    projects, project_id = create_project(
        {}, owner="student-a", title="Inventory research",
        content={"title": "Baseline", "provenance": "SYNTHETIC"},
        now="2026-12-04T10:00:00+00:00",
    )
    changed = save_project_version(
        projects, project_id, owner="STUDENT-A",
        content={"title": "Proposed policy", "provenance": "SYNTHETIC"},
        message="Added proposed method",
        now="2026-12-04T11:00:00+00:00",
    )
    assert changed[project_id]["current_version"] == 2
    assert projects[project_id]["content"]["title"] == "Baseline"
    restored = restore_project_version(
        changed, project_id, owner="student-a", version_number=1,
        now="2026-12-04T12:00:00+00:00",
    )
    assert restored[project_id]["current_version"] == 3
    assert restored[project_id]["content"]["title"] == "Baseline"
    assert restored[project_id]["versions"][0]["content_snapshot"]["title"] == "Baseline"
    assert restored[project_id]["activity_log"][-1]["action"] == "RESTORE_VERSION"


def test_duplicate_archive_and_restore_archived_project():
    projects, first_id = create_project(
        {}, owner="student-a", title="Project A", content={"objective": "A"}
    )
    projects, duplicate_id = duplicate_project(projects, first_id, owner="student-a")
    assert duplicate_id != first_id
    assert projects[duplicate_id]["content"] == projects[first_id]["content"]
    assert projects[duplicate_id]["source_project_id"] == first_id
    archived = archive_project(projects, first_id, owner="student-a", archived=True)
    assert first_id not in list_projects(archived, "student-a")
    restored = archive_project(archived, first_id, owner="student-a", archived=False)
    assert first_id in list_projects(restored, "student-a")
    assert projects[first_id]["archived"] is False


def test_projects_are_isolated_by_owner_for_listing_and_mutation():
    projects, project_id = create_project({}, owner="alice", title="Alice's research")
    assert list_projects(projects, "bob") == []
    with pytest.raises(PermissionError):
        save_project_version(
            projects, project_id, owner="bob", content={"title": "tampered"}
        )
    with pytest.raises(PermissionError):
        archive_project(projects, project_id, owner="bob")


def test_export_import_preserves_history_and_reassigns_project_to_signed_in_owner():
    projects, project_id = create_project(
        {}, owner="student-a", title="Replenishment study",
        content={"title": "Baseline", "source": "SYNTHETIC"},
    )
    projects = save_project_version(
        projects, project_id, owner="student-a",
        content={"title": "Proposed", "source": "SYNTHETIC"},
    )
    bundle = export_project_bundle(projects[project_id], owner="student-a")
    restored_projects, restored_id = import_project_bundle(
        bundle, owner="student-b", projects={}
    )
    restored = restored_projects[restored_id]
    assert restored_id != project_id
    assert restored["owner_lc"] == "student-b"
    assert restored["content"]["title"] == "Proposed"
    assert [item["version"] for item in restored["versions"]] == [1, 2]
    assert restored["imported_history_unverified"] is True
    assert restored_id in list_projects(restored_projects, "student-b")
    assert restored_id not in list_projects(restored_projects, "student-a")


def test_project_import_rejects_tampered_backup_and_export_is_owner_scoped():
    projects, project_id = create_project({}, owner="student-a", title="Study")
    with pytest.raises(PermissionError):
        export_project_bundle(projects[project_id], owner="student-b")
    bundle = export_project_bundle(projects[project_id], owner="student-a")
    document = json.loads(bundle)
    document["project"]["content"]["title"] = "Tampered"
    with pytest.raises(ValueError, match="checksum"):
        import_project_bundle(json.dumps(document), owner="student-b")


def test_noop_save_does_not_create_duplicate_versions():
    projects, project_id = create_project(
        {}, owner="student-a", title="Study", content={"title": "Baseline"}
    )
    no_op = save_project_version(
        projects, project_id, owner="student-a", content={"title": "Baseline"}
    )
    assert no_op[project_id]["current_version"] == 1
    assert len(no_op[project_id]["versions"]) == 1



def test_student_contribution_log_is_a_user_declaration_and_owner_scoped():
    from shoir_ieom_project_store import record_student_contribution

    projects, project_id = create_project({}, owner="student-a", title="Study")
    recorded = record_student_contribution(
        projects, project_id, owner="student-a",
        contribution_type="DATA_ANALYSIS",
        description="Compared weekly demand against observed receipts.",
        source_references=["run-2026-01"],
        now="2026-12-04T13:00:00+00:00",
    )
    entry = recorded[project_id]["contribution_log"][0]
    assert entry["contribution_type"] == "DATA_ANALYSIS"
    assert entry["verification_status"] == "USER_RECORDED_UNVERIFIED"
    assert entry["source_references"] == ["run-2026-01"]
    assert projects[project_id].get("contribution_log", []) == []
    with pytest.raises(PermissionError):
        record_student_contribution(
            recorded, project_id, owner="student-b",
            contribution_type="WRITING", description="Not owned",
        )
    with pytest.raises(ValueError, match="required"):
        record_student_contribution(
            recorded, project_id, owner="student-a",
            contribution_type="WRITING", description=" ",
        )



def test_rename_project_preserves_version_history_and_checks_owner():
    from shoir_ieom_project_store import rename_project

    projects, project_id = create_project(
        {}, owner="student-a", title="Original title",
        content={"title": "Research record"},
    )
    renamed = rename_project(
        projects, project_id, owner="student-a", title="New title",
        now="2026-12-04T13:10:00+00:00",
    )
    assert renamed[project_id]["title"] == "New title"
    assert len(renamed[project_id]["versions"]) == 1
    assert renamed[project_id]["content"] == {"title": "Research record"}
    assert renamed[project_id]["activity_log"][-1]["action"] == "RENAME"
    with pytest.raises(PermissionError):
        rename_project(renamed, project_id, owner="student-b", title="Tampered")
    with pytest.raises(ValueError, match="required"):
        rename_project(renamed, project_id, owner="student-a", title=" ")



def test_project_versions_compare_immutable_snapshots_and_verify_owner():
    from shoir_ieom_project_store import compare_project_versions, save_project_version

    projects, project_id = create_project(
        {}, owner="student-a", title="Version comparison",
        content={"metadata": {"question": "Q1"}, "variables": ["x"]},
    )
    projects = save_project_version(
        projects, project_id, owner="student-a",
        content={"metadata": {"question": "Q2"}, "variables": ["x", "y"]},
        now="2026-12-05T09:00:00+00:00",
    )
    comparison = compare_project_versions(
        projects, project_id, owner="student-a", version_a=1, version_b=2
    )
    assert comparison["change_count"] == 2
    assert {item["path"] for item in comparison["changes"]} == {
        "metadata.question", "variables"
    }
    with pytest.raises(PermissionError):
        compare_project_versions(
            projects, project_id, owner="student-b", version_a=1, version_b=2
        )


def test_permanent_project_deletion_requires_exact_title_and_owner():
    from shoir_ieom_project_store import delete_project

    projects, project_id = create_project(
        {}, owner="student-a", title="Delete only after confirmation",
        content={"sensitive": "synthetic"},
    )
    with pytest.raises(ValueError, match="Exact project-title"):
        delete_project(
            projects, project_id, owner="student-a",
            confirmation_title="delete",
        )
    with pytest.raises(PermissionError):
        delete_project(
            projects, project_id, owner="student-b",
            confirmation_title="Delete only after confirmation",
        )
    deleted = delete_project(
        projects, project_id, owner="student-a",
        confirmation_title="Delete only after confirmation",
    )
    assert project_id not in deleted
    assert project_id in projects
