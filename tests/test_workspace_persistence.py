from pathlib import Path

import pandas as pd

from workspace_persistence import load_user_workspace, save_user_workspace, _workspace_change_signature


def test_workspace_round_trip_and_secret_exclusion(tmp_path: Path):
    db = str(tmp_path / "workspace.db")
    source = {
        "authenticated": True,
        "current_user": "Alice",
        "user_tier": "Professional Tier",
        "selected_nav": "Dashboard",
        "enterprise_module_selector": "Inventory · EOQ",
        "demand": 1250,
        "copilot_messages": [{"role": "user", "content": "run my scenario"}],
        "df": pd.DataFrame({"SKU": ["A", "B"], "Demand": [10, 20]}),
        "signin_password_input": "must-not-persist",
    }

    assert save_user_workspace("Alice", source, db)

    restored = {
        "authenticated": True,
        "current_user": "Alice",
        "demand": 999,
    }
    assert load_user_workspace("Alice", restored, db)

    assert restored["current_user"] == "Alice"
    assert restored["demand"] == 1250
    assert restored["selected_nav"] == "Dashboard"
    assert restored["enterprise_module_selector"] == "Inventory · EOQ"
    assert restored["copilot_messages"][0]["content"] == "run my scenario"
    pd.testing.assert_frame_equal(restored["df"], source["df"])
    assert "signin_password_input" not in restored


def test_workspace_isolated_per_user(tmp_path: Path):
    db = str(tmp_path / "workspace.db")
    assert save_user_workspace("Alice", {"selection": "A"}, db)
    assert save_user_workspace("Bob", {"selection": "B"}, db)

    alice = {}
    bob = {}
    assert load_user_workspace("Alice", alice, db)
    assert load_user_workspace("Bob", bob, db)
    assert alice["selection"] == "A"
    assert bob["selection"] == "B"


def test_workspace_round_trips_simulation_plan_zip_bytes(tmp_path: Path):
    db = str(tmp_path / "workspace.db")
    package = b"PK\x03\x04synthetic-plan-zip-payload"
    source = {
        "shoir_simulation_experiment_spec": {
            "software_name": "Simul8",
            "software_version": "user declared",
        },
        "shoir_simulation_experiment_package": package,
    }

    assert save_user_workspace("Alice", source, db)
    restored = {}
    assert load_user_workspace("Alice", restored, db)
    assert restored["shoir_simulation_experiment_package"] == package
    assert restored["shoir_simulation_experiment_spec"] == source["shoir_simulation_experiment_spec"]


def test_supply_chain_analysis_artifacts_survive_owner_scoped_workspace_reload(tmp_path: Path):
    from shoir_supply_chain_workbench import _load_table

    db = str(tmp_path / "workspace.db")
    table = pd.DataFrame({"item_id": ["0010", "0007"], "ending_on_hand": [12.0, 4.0]})
    artifact = {
        "label": "Synthetic inventory reconstruction",
        "table_json": table.to_json(orient="split"),
        "summary": {"status": "RECONSTRUCTED", "quantity_unit": "each"},
        "source_sha256": "synthetic-source-fingerprint",
    }
    source = {
        "shoir_supply_chain_analysis_artifacts": {"inventory_movements": artifact},
        "shoir_supply_chain_network_scenarios": {
            "base": {"status": "OPTIMAL", "objective_value": 25.0},
            "stress": {"status": "NOT_OPTIMAL", "recommended_decisions": False},
        },
    }
    assert save_user_workspace("Alice", source, db)

    restored = {}
    assert load_user_workspace("Alice", restored, db)
    restored_table = _load_table(
        restored["shoir_supply_chain_analysis_artifacts"]["inventory_movements"]
    )
    pd.testing.assert_frame_equal(restored_table, table)
    assert restored["shoir_supply_chain_analysis_artifacts"]["inventory_movements"]["summary"]["quantity_unit"] == "each"
    assert restored["shoir_supply_chain_network_scenarios"]["base"]["objective_value"] == 25.0
    assert restored["shoir_supply_chain_network_scenarios"]["stress"]["status"] == "NOT_OPTIMAL"

    other_owner = {}
    assert not load_user_workspace("Bob", other_owner, db)
    assert "shoir_supply_chain_analysis_artifacts" not in other_owner


def test_workspace_does_not_restore_streamlit_action_widget_keys(tmp_path: Path):
    db = str(tmp_path / "workspace.db")
    source = {
        "sidebar_edit_acc": True,
        "btn_confirm_pay": True,
        "shoir_shell_new_study": True,
        "shoir_shell_present": True,
        "shoir_shell_trust": True,
        "shoir_shell_runs": True,
        "shoir_shell_copilot": True,
        "shoir_shell_os": True,
        "shoir_shell_excellence": True,
        "shoir_shell_edit_account": True,
        "shoir_shell_logout": True,
        "shoir_create_study": True,
        "shoir_presentation_return": True,
        "shoir_global_module_0": True,
        "shoir_home_open_workbook": True,
        "shoir_home_open_excel": True,
        "shoir_home_open_core": True,
        "shoir_data_hub_upload": "transient",
        "shoir_data_hub_sheet": "Sheet1",
        "enterprise_module_selector": "Inventory · EOQ",
        "research_title": "My Study",
        "research_question": "A durable question that should be restored.",
    }
    assert save_user_workspace("Alice", source, db)

    restored = {}
    assert load_user_workspace("Alice", restored, db)

    assert "sidebar_edit_acc" not in restored
    assert "btn_confirm_pay" not in restored
    for key in (
        "shoir_shell_new_study",
        "shoir_shell_present",
        "shoir_shell_trust",
        "shoir_shell_runs",
        "shoir_shell_copilot",
        "shoir_shell_os",
        "shoir_shell_excellence",
        "shoir_shell_edit_account",
        "shoir_shell_logout",
        "shoir_create_study",
        "shoir_presentation_return",
    ):
        assert key not in restored
    assert "global_command_open_inventory" not in restored
    assert "shoir_global_module_0" not in restored
    for key in ("shoir_home_open_workbook", "shoir_home_open_excel", "shoir_home_open_core", "shoir_data_hub_upload", "shoir_data_hub_sheet"):
        assert key not in restored
    assert restored["enterprise_module_selector"] == "Inventory · EOQ"
    assert restored["research_title"] == "My Study"


def test_workspace_change_signature_is_stable_for_unchanged_large_frame():
    df = pd.DataFrame({"value": range(100_000)})
    state = {"current_user": "Alice", "large": df}
    first = _workspace_change_signature(state)
    second = _workspace_change_signature(state)
    assert first == second
    state["large"] = df.copy()
    third = _workspace_change_signature(state)
    assert third != first


def test_workspace_save_excludes_session_secrets_at_every_depth(tmp_path: Path):
    import json
    import sqlite3

    db = str(tmp_path / "workspace.db")
    source = {
        "REMOTE_SESSION_TOKEN": "old-revoked-top-level-token",
        "renewal_session_token": "old-renewal-token",
        "api_secret": "old-api-secret",
        "research_title": "A real research project",
        "research_metadata": {
            "Access_Token": "nested-access-token",
            "safe_note": "retain this research note",
            "provenance": {
                "client_secret": "nested-client-secret",
                "password": "nested-password",
                "method": "Welch t-test",
            },
        },
    }

    assert save_user_workspace("Alice", source, db)

    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT state_json FROM workspace_states WHERE username = ?",
            ("alice",),
        ).fetchone()
    assert row is not None
    stored = row[0]
    for secret in (
        "old-revoked-top-level-token",
        "old-renewal-token",
        "old-api-secret",
        "nested-access-token",
        "nested-client-secret",
        "nested-password",
    ):
        assert secret not in stored
    json.loads(stored)

    restored = {"remote_session_token": "fresh-session-issued-at-login"}
    assert load_user_workspace("Alice", restored, db)
    assert restored["remote_session_token"] == "fresh-session-issued-at-login"
    assert restored["research_title"] == "A real research project"
    assert restored["research_metadata"] == {
        "safe_note": "retain this research note",
        "provenance": {"method": "Welch t-test"},
    }


def test_legacy_workspace_hydration_cannot_restore_revoked_session_tokens(tmp_path: Path):
    import json
    import sqlite3

    from workspace_persistence import ensure_workspace_state_db

    db = str(tmp_path / "legacy-workspace.db")
    ensure_workspace_state_db(db)
    # Simulate a pre-hardening snapshot written before credential filtering.
    legacy = {
        "remote_session_token": "legacy-revoked-session-token",
        "fresh_research_value": "preserve this",
        "research_metadata": {
            "__type__": "dict",
            "value": {
                "renewal_session_token": "legacy-nested-renewal-token",
                "API_SECRET": "legacy-nested-api-secret",
                "study": "approved synthetic study",
                "details": {
                    "__type__": "dict",
                    "value": {
                        "password_hash": "legacy-password-hash",
                        "method": "paired t-test",
                    },
                },
            },
        },
    }
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO workspace_states (username, state_json, updated_at) VALUES (?, ?, ?)",
            ("alice", json.dumps(legacy), "2026-12-05T00:00:00+00:00"),
        )
        conn.commit()

    restored = {
        "remote_session_token": "fresh-session-issued-at-login",
        "renewal_session_token": "fresh-renewal-token",
    }
    assert load_user_workspace("Alice", restored, db)
    assert restored["remote_session_token"] == "fresh-session-issued-at-login"
    assert restored["renewal_session_token"] == "fresh-renewal-token"
    assert restored["fresh_research_value"] == "preserve this"
    assert restored["research_metadata"] == {
        "study": "approved synthetic study",
        "details": {"method": "paired t-test"},
    }



def test_renewal_receipt_and_chat_widget_keys_are_never_restored(tmp_path: Path):
    db = str(tmp_path / "workspace.db")
    source = {
        "project_name": "Research project",
        "active_renewal_reference": "PAYMENT-REF",
        "active_renewal_receipt": None,
        "active_renewal_extra_state": "temporary",
        "copilot_chat_catalog_search": "poster",
        "copilot_chat_module_choice": "Research Poster Studio",
        "copilot_chat_tool_choice": "T090 · Research Report and Methods Builder",
        "copilot_recommendation_prompt": "research methods",
        "copilot_recommend": False,
    }

    assert save_user_workspace("Alice", source, db)
    restored = {}
    assert load_user_workspace("Alice", restored, db)
    assert restored == {"project_name": "Research project"}


def test_old_workspace_snapshot_with_uploader_none_does_not_break_restore(tmp_path: Path):
    import json
    import sqlite3

    from workspace_persistence import ensure_workspace_state_db

    db = str(tmp_path / "workspace.db")
    ensure_workspace_state_db(db)
    legacy_snapshot = {
        "project_name": "Research project",
        "active_renewal_receipt": None,
        "active_renewal_reference": "LEGACY-REF",
        "active_renewal_file_upload": "legacy-upload-state",
    }
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO workspace_states (username, state_json, updated_at) VALUES (?, ?, ?)",
            ("alice", json.dumps(legacy_snapshot), "2026-12-17T00:00:00+00:00"),
        )
        conn.commit()

    restored = {}
    assert load_user_workspace("Alice", restored, db)
    assert restored == {"project_name": "Research project"}

