"""Research workspace account-switch isolation tests."""
from __future__ import annotations

import pandas as pd

from shoir_research_workspace_ui import (
    PREPARED_KEY,
    PROJECTS_KEY,
    VAULT_KEY,
    _retain_owner_workspace,
)


def test_owner_switch_removes_other_users_projects_files_and_prepared_tables():
    state = {
        PROJECTS_KEY: {
            "project-a": {
                "owner_lc": "student-a",
                "content": {"prepared_datasets": [{"prepared_id": "prepared-a"}]},
            },
            "project-b": {
                "owner_lc": "student-b",
                "content": {"prepared_datasets": [{"prepared_id": "prepared-b"}]},
            },
        },
        VAULT_KEY: {
            "file-a": {"owner_lc": "student-a", "content_b64": "secret-a"},
            "file-b": {"owner_lc": "student-b", "content_b64": "secret-b"},
        },
        PREPARED_KEY: {
            "prepared-a": pd.DataFrame({"value": [111]}),
            "prepared-b": pd.DataFrame({"value": [222]}),
        },
        "shoir_research_active_project_id": "project-a",
    }

    _retain_owner_workspace("student-b", state)

    assert list(state[PROJECTS_KEY]) == ["project-b"]
    assert list(state[VAULT_KEY]) == ["file-b"]
    assert list(state[PREPARED_KEY]) == ["prepared-b"]
    assert state[PROJECTS_KEY]["project-b"]["owner_lc"] == "student-b"
    assert state["shoir_research_active_project_id"] == ""


def test_unknown_owner_never_inherits_existing_research_workspace_state():
    state = {
        PROJECTS_KEY: {
            "project-a": {
                "owner_lc": "student-a",
                "content": {"prepared_datasets": [{"prepared_id": "prepared-a"}]},
            }
        },
        VAULT_KEY: {"file-a": {"owner_lc": "student-a"}},
        PREPARED_KEY: {"prepared-a": pd.DataFrame({"value": [1]})},
    }

    _retain_owner_workspace("student-without-project", state)

    assert state[PROJECTS_KEY] == {}
    assert state[VAULT_KEY] == {}
    assert state[PREPARED_KEY] == {}



def test_research_projects_source_vault_and_prepared_tables_round_trip_through_workspace_store(tmp_path):
    import base64
    import hashlib
    import zlib

    from workspace_persistence import load_user_workspace, save_user_workspace

    raw = b"synthetic project source\nid,value\nA,10\n"
    compressed = zlib.compress(raw)
    state = {
        "shoir_research_workspace_projects": {
            "project-a": {
                "project_id": "project-a",
                "owner_lc": "student-a",
                "title": "Synthetic research",
                "content": {
                    "source_files": {
                        "file-a": {
                            "file_id": "file-a",
                            "filename": "synthetic.csv",
                            "source_sha256": hashlib.sha256(raw).hexdigest(),
                            "raw_bytes": len(raw),
                        }
                    },
                    "prepared_datasets": [{"prepared_id": "prepared-a"}],
                },
                "versions": [{"version": 1}],
            }
        },
        "shoir_research_file_vault": {
            "file-a": {
                "owner_lc": "student-a",
                "filename": "synthetic.csv",
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "raw_bytes": len(raw),
                "compressed_bytes": len(compressed),
                "compression": "zlib",
                "content_b64": base64.b64encode(compressed).decode("ascii"),
            }
        },
        "shoir_research_prepared_tables": {
            "prepared-a": pd.DataFrame({
                "id": ["A"],
                "value": [10.0],
                "__source_lineage_json": ['[{"file_id":"file-a","filename":"synthetic.csv","source_row":2,"source_sha256":"' + hashlib.sha256(raw).hexdigest() + '"}]'],
            })
        },
        "_shoir_research_project_loaded_user": "student-a",
    }
    path = str(tmp_path / "research-workspace.sqlite")
    assert save_user_workspace("student-a", state, db_path=path) is True

    restored = {}
    assert load_user_workspace("student-a", restored, db_path=path) is True
    project = restored["shoir_research_workspace_projects"]["project-a"]
    assert project["owner_lc"] == "student-a"
    file_record = restored["shoir_research_file_vault"]["file-a"]
    assert hashlib.sha256(
        zlib.decompress(base64.b64decode(file_record["content_b64"]))
    ).hexdigest() == file_record["source_sha256"]
    pd.testing.assert_frame_equal(
        restored["shoir_research_prepared_tables"]["prepared-a"],
        state["shoir_research_prepared_tables"]["prepared-a"],
    )



def test_research_record_json_normalization_handles_pandas_and_nonfinite_values():
    import json
    import numpy as np

    from shoir_research_workspace_ui import _json_safe_value

    normalized = _json_safe_value({
        "nan": float("nan"),
        "positive_infinity": float("inf"),
        "numpy_integer": np.int64(7),
        "numpy_float": np.float64(2.5),
        "timestamp": pd.Timestamp("2026-12-05T00:00:00Z"),
        "nested": [pd.NA, np.float64("-inf"), "kept"],
    })
    assert normalized["nan"] is None
    assert normalized["positive_infinity"] is None
    assert normalized["numpy_integer"] == 7
    assert normalized["numpy_float"] == 2.5
    assert normalized["timestamp"] == "2026-12-05T00:00:00+00:00"
    assert normalized["nested"] == [None, None, "kept"]
    json.dumps(normalized, allow_nan=False)



def test_research_workspace_loader_refuses_authenticated_non_research_pack_user(monkeypatch):
    from types import SimpleNamespace

    import pytest
    import shoir_research_workspace_ui as workspace

    state = {
        "authenticated": True,
        "current_user": "student-a",
        "user_tier": "Enterprise",
    }
    monkeypatch.setattr(workspace, "st", SimpleNamespace(session_state=state))
    monkeypatch.setattr(
        workspace,
        "require_tool_access",
        lambda tier, code: (_ for _ in ()).throw(PermissionError("T090 required")),
    )
    monkeypatch.setattr(
        workspace,
        "load_user_workspace",
        lambda username, target: pytest.fail("Workspace must not load before the tier check."),
    )
    with pytest.raises(PermissionError, match="T090 required"):
        workspace._ensure_loaded("student-a")


def test_research_workspace_loader_refuses_cross_account_owner_reference(monkeypatch):
    from types import SimpleNamespace

    import pytest
    import shoir_research_workspace_ui as workspace

    state = {
        "authenticated": True,
        "current_user": "student-a",
        "user_tier": "Research Pack ($30 add-on)",
    }
    monkeypatch.setattr(workspace, "st", SimpleNamespace(session_state=state))
    monkeypatch.setattr(
        workspace,
        "require_tool_access",
        lambda tier, code: pytest.fail("Owner mismatch must be checked before entitlement."),
    )
    monkeypatch.setattr(
        workspace,
        "load_user_workspace",
        lambda username, target: pytest.fail("Cross-account workspace loading is forbidden."),
    )
    with pytest.raises(PermissionError, match="same authenticated account"):
        workspace._ensure_loaded("student-b")



def test_source_file_lineage_resolves_unprefixed_original_dataset_ids_and_chained_prepared_ids():
    from shoir_research_workspace_ui import (
        _normalise_dataset_reference,
        _source_file_ids_for_dataset_option,
    )

    project = {
        "content": {
            "datasets": [
                {"dataset_id": "dataset-a", "file_id": "file-a"},
                {"dataset_id": "dataset-b", "file_id": "file-b"},
                {"dataset_id": "dataset-c", "file_id": "file-c"},
            ],
            "prepared_datasets": [
                {
                    "prepared_id": "prepared-ab",
                    "left_dataset_id": "source:dataset-a",
                    "right_dataset_id": "source:dataset-b",
                },
                {
                    "prepared_id": "prepared-abc",
                    "left_dataset_id": "prepared:prepared-ab",
                    "right_dataset_id": "source:dataset-c",
                },
            ],
        }
    }
    assert _normalise_dataset_reference(project, "dataset-a") == "source:dataset-a"
    assert _normalise_dataset_reference(project, "prepared-abc") == "prepared:prepared-abc"
    assert _source_file_ids_for_dataset_option(project, "dataset-a") == {"file-a"}
    assert _source_file_ids_for_dataset_option(project, "prepared:prepared-abc") == {
        "file-a", "file-b", "file-c"
    }



def test_mutated_cached_prepared_table_is_rebuilt_from_sources_before_use(monkeypatch):
    import json
    from types import SimpleNamespace

    import shoir_research_workspace_ui as workspace
    from shoir_research_data import LINEAGE_COLUMN, join_research_datasets

    left = pd.DataFrame({
        "sku": ["A"],
        "inventory": ["10"],
        LINEAGE_COLUMN: [json.dumps([{
            "file_id": "file-a", "filename": "inventory.csv",
            "source_row": 2, "source_sha256": "a" * 64,
        }])],
    })
    right = pd.DataFrame({
        "sku": ["A"],
        "description": ["Widget A"],
        LINEAGE_COLUMN: [json.dumps([{
            "file_id": "file-b", "filename": "products.csv",
            "source_row": 2, "source_sha256": "b" * 64,
        }])],
    })
    canonical, report = join_research_datasets(
        left, right, left_key="sku", right_key="sku",
        how="left", relationship="one_to_one",
    )
    mutated = canonical.copy(deep=True)
    mutated.loc[0, "inventory"] = "999"

    state = {workspace.PREPARED_KEY: {"prepared-ab": mutated}}
    monkeypatch.setattr(workspace, "st", SimpleNamespace(session_state=state))
    monkeypatch.setattr(
        workspace,
        "_load_dataset",
        lambda project, dataset_id, username: {
            "dataset-a": left,
            "dataset-b": right,
        }[dataset_id],
    )
    project = {
        "content": {
            "datasets": [
                {"dataset_id": "dataset-a"},
                {"dataset_id": "dataset-b"},
            ],
            "prepared_datasets": [{
                "prepared_id": "prepared-ab",
                "left_dataset_id": "source:dataset-a",
                "right_dataset_id": "source:dataset-b",
                "left_key": "sku",
                "right_key": "sku",
                "join_type": "left",
                "relationship": "one_to_one",
                "confirm_many_to_many": False,
                "data_sha256": workspace._frame_fingerprint(canonical),
            }],
        }
    }
    rebuilt = workspace._load_dataset_option(
        project, "prepared:prepared-ab", "student-a"
    )
    pd.testing.assert_frame_equal(rebuilt, canonical)
    pd.testing.assert_frame_equal(
        state[workspace.PREPARED_KEY]["prepared-ab"], canonical
    )
