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
