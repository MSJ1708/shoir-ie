from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.staging_restore_rehearsal import (
    load_objects,
    measure_recovery_point,
    parse_utc,
    safe_object_path,
    normalize_bucket_config,
    validate_migration_history,
    validate_storage_object_inventory,
)


def test_safe_object_path_resolves_nested_storage_key(tmp_path: Path) -> None:
    result = safe_object_path(tmp_path, "private-bucket", "folder/image.jpg")
    assert result == (tmp_path / "private-bucket" / "folder" / "image.jpg").resolve()


@pytest.mark.parametrize(
    ("bucket", "name"),
    [
        ("../escape", "file.bin"),
        ("bucket", "../escape.bin"),
        ("bucket", "folder/../../escape.bin"),
        ("bucket", "/absolute.bin"),
        ("bucket", "folder\\\\escape.bin"),
    ],
)
def test_safe_object_path_rejects_path_traversal(
    tmp_path: Path, bucket: str, name: str
) -> None:
    with pytest.raises(ValueError):
        safe_object_path(tmp_path, bucket, name)


def test_load_objects_reads_ndjson_and_skips_blank_lines(tmp_path: Path) -> None:
    manifest = tmp_path / "objects.ndjson"
    manifest.write_text(
        json.dumps({"bucket_id": "private", "name": "one.bin"})
        + "\n\n"
        + json.dumps({"bucket_id": "private", "name": "two.bin"})
        + "\n",
        encoding="utf-8",
    )
    rows = load_objects(manifest)
    assert rows == [
        {"bucket_id": "private", "name": "one.bin"},
        {"bucket_id": "private", "name": "two.bin"},
    ]


def test_load_objects_rejects_invalid_json(tmp_path: Path) -> None:
    manifest = tmp_path / "objects.ndjson"
    manifest.write_text('{"name": "good"}\nnot-json\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        load_objects(manifest)


def test_parse_utc_requires_timezone_and_normalizes() -> None:
    parsed = parse_utc("2026-11-22T12:00:00+03:00")
    assert parsed.isoformat() == "2026-11-22T09:00:00+00:00"
    with pytest.raises(ValueError, match="timezone"):
        parse_utc("2026-11-22T12:00:00")


def test_measure_recovery_point_uses_verified_data_completion_for_rpo() -> None:
    manifest = {
        "export_started_at_utc": "2026-12-05T10:00:00Z",
        "recovery_point_completed_at_utc": "2026-12-05T10:15:00Z",
        "created_at_utc": "2026-12-05T10:16:00Z",
        "rpo_measurement_basis": "DATABASE_AND_STORAGE_DATA_VERIFIED",
    }
    restore_started = parse_utc("2026-12-05T11:00:00Z")

    result = measure_recovery_point(manifest, restore_started)

    assert result["rpo_seconds"] == 2700
    assert result["recovery_point_completed_at"].isoformat() == "2026-12-05T10:15:00+00:00"
    assert result["manifest_created_at"].isoformat() == "2026-12-05T10:16:00+00:00"
    assert result["rpo_measurement_basis"] == "DATABASE_AND_STORAGE_DATA_VERIFIED"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"recovery_point_completed_at_utc": "2026-12-05T09:59:00Z"}, "precede export start"),
        ({"created_at_utc": "2026-12-05T10:14:00Z"}, "cannot precede verified"),
        ({"rpo_measurement_basis": "EXPORT_STARTED"}, "does not declare"),
    ],
)
def test_measure_recovery_point_rejects_invalid_manifest_timestamps(
    changes: dict[str, str], message: str
) -> None:
    manifest = {
        "export_started_at_utc": "2026-12-05T10:00:00Z",
        "recovery_point_completed_at_utc": "2026-12-05T10:15:00Z",
        "created_at_utc": "2026-12-05T10:16:00Z",
        "rpo_measurement_basis": "DATABASE_AND_STORAGE_DATA_VERIFIED",
    }
    manifest.update(changes)

    with pytest.raises(ValueError, match=message):
        measure_recovery_point(manifest, parse_utc("2026-12-05T11:00:00Z"))


def test_measure_recovery_point_rejects_restore_before_backup_completion() -> None:
    manifest = {
        "export_started_at_utc": "2026-12-05T10:00:00Z",
        "recovery_point_completed_at_utc": "2026-12-05T10:15:00Z",
        "created_at_utc": "2026-12-05T10:16:00Z",
        "rpo_measurement_basis": "DATABASE_AND_STORAGE_DATA_VERIFIED",
    }
    with pytest.raises(ValueError, match="Restore began before"):
        measure_recovery_point(manifest, parse_utc("2026-12-05T10:14:00Z"))


def test_validate_local_target_urls_accepts_only_supabase_local_ports() -> None:
    from scripts.staging_restore_rehearsal import validate_local_target_urls

    validate_local_target_urls(
        "postgresql://postgres:postgres@127.0.0.1:54322/postgres",
        "http://127.0.0.1:54321",
    )


@pytest.mark.parametrize(
    ("db_url", "api_url"),
    [
        ("postgresql://postgres:secret@db.example.supabase.co:5432/postgres", "http://127.0.0.1:54321"),
        ("postgresql://postgres:postgres@127.0.0.1:5432/postgres", "http://127.0.0.1:54321"),
        ("postgresql://postgres:postgres@127.0.0.1:54322/postgres", "https://shoir-ie-app.streamlit.app"),
    ],
)
def test_validate_local_target_urls_rejects_nonlocal_targets(
    db_url: str, api_url: str
) -> None:
    from scripts.staging_restore_rehearsal import validate_local_target_urls

    with pytest.raises(RuntimeError):
        validate_local_target_urls(db_url, api_url)


def test_validate_migration_history_requires_exact_version_and_name_match(tmp_path: Path) -> None:
    migration_dir = tmp_path / "migrations"
    migration_dir.mkdir()
    (migration_dir / "20261025164602_refresh_refund_policy.sql").write_text(
        "-- migration\n", encoding="utf-8"
    )
    (migration_dir / "20261107120637_shoir_organization_workspaces.sql").write_text(
        "-- migration\n", encoding="utf-8"
    )
    history = [
        {"version": "20261025164602", "name": "refresh_refund_policy"},
        {"version": "20261107120637", "name": "shoir_organization_workspaces"},
    ]

    result = validate_migration_history(history, migration_dir, expected_count=2)

    assert result == {
        "migration_history_count": 2,
        "repository_migration_file_count": 2,
        "migration_history_matches_repository": True,
    }


def test_validate_migration_history_rejects_missing_or_extra_sql_files(tmp_path: Path) -> None:
    migration_dir = tmp_path / "migrations"
    migration_dir.mkdir()
    (migration_dir / "20261025164602_refresh_refund_policy.sql").write_text(
        "-- migration\n", encoding="utf-8"
    )
    history = [
        {"version": "20261025164602", "name": "refresh_refund_policy"},
        {"version": "20261107120637", "name": "shoir_organization_workspaces"},
    ]

    with pytest.raises(RuntimeError, match="does not exactly match"):
        validate_migration_history(history, migration_dir, expected_count=2)


def test_validate_migration_history_rejects_filename_name_mismatch(tmp_path: Path) -> None:
    migration_dir = tmp_path / "migrations"
    migration_dir.mkdir()
    (migration_dir / "20261025164602_wrong_name.sql").write_text(
        "-- migration\n", encoding="utf-8"
    )
    history = [{"version": "20261025164602", "name": "actual_name"}]

    with pytest.raises(RuntimeError, match="name_mismatch"):
        validate_migration_history(history, migration_dir, expected_count=1)


def test_validate_migration_history_rejects_duplicate_ledger_versions(tmp_path: Path) -> None:
    migration_dir = tmp_path / "migrations"
    migration_dir.mkdir()
    (migration_dir / "20261025164602_refresh_refund_policy.sql").write_text(
        "-- migration\n", encoding="utf-8"
    )
    history = [
        {"version": "20261025164602", "name": "refresh_refund_policy"},
        {"version": "20261025164602", "name": "refresh_refund_policy"},
    ]

    with pytest.raises(RuntimeError, match="Duplicate source migration"):
        validate_migration_history(history, migration_dir, expected_count=2)


def test_normalize_bucket_config_preserves_privacy_limits_and_mime_allowlist() -> None:
    source = {
        "id": "private",
        "name": "private",
        "public": False,
        "file_size_limit": 524288,
        "allowed_mime_types": ["image/jpeg", "application/pdf"],
    }
    restored = {**source, "allowed_mime_types": ["application/pdf", "image/jpeg"]}

    assert normalize_bucket_config(source) == normalize_bucket_config(restored)


def test_normalize_bucket_config_rejects_malformed_mime_allowlist() -> None:
    with pytest.raises(RuntimeError, match="allowed_mime_types"):
        normalize_bucket_config(
            {
                "id": "private",
                "name": "private",
                "public": False,
                "file_size_limit": 524288,
                "allowed_mime_types": "image/jpeg",
            }
        )


def test_validate_storage_object_inventory_checks_exact_keys_and_metadata() -> None:
    source = [
        {
            "bucket_id": "private",
            "name": "renewals/proof.jpg",
            "metadata": {
                "size": 1234,
                "mimetype": "image/jpeg",
                "cacheControl": "max-age=300",
            },
        }
    ]
    restored = [
        (
            "private",
            "renewals/proof.jpg",
            {
                "size": 1234,
                "mimetype": "image/jpeg",
                "cacheControl": "max-age=300",
            },
        )
    ]

    validate_storage_object_inventory(source, restored)


def test_validate_storage_object_inventory_rejects_wrong_key_set() -> None:
    source = [
        {
            "bucket_id": "private",
            "name": "expected.jpg",
            "metadata": {"size": 12, "mimetype": "image/jpeg"},
        }
    ]
    restored = [("private", "unexpected.jpg", {"size": 12, "mimetype": "image/jpeg"})]

    with pytest.raises(RuntimeError, match="key set differs"):
        validate_storage_object_inventory(source, restored)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("size", 99),
        ("mimetype", "application/octet-stream"),
        ("cacheControl", "max-age=3600"),
    ],
)
def test_validate_storage_object_inventory_rejects_metadata_drift(
    field: str, bad_value: object
) -> None:
    source_metadata = {
        "size": 12,
        "mimetype": "image/jpeg",
        "cacheControl": "max-age=300",
    }
    restored_metadata = dict(source_metadata)
    restored_metadata[field] = bad_value

    with pytest.raises(RuntimeError, match="metadata mismatch"):
        validate_storage_object_inventory(
            [{"bucket_id": "private", "name": "proof.jpg", "metadata": source_metadata}],
            [("private", "proof.jpg", restored_metadata)],
        )
