"""FU-8 and V11A-5.2 at the application layer: one account's saved workspace never reaches another account.

The database boundary is attacked in tests/test_rls_adversarial_postgres.py. These tests use the same two synthetic customers on
the code path the app runs before a page is drawn (``save_user_workspace`` and ``restore_user_workspace``), against a temporary
SQLite file, and look at the stored rows directly. The remote backend is not used; its side of the same promise is the
Edge Function's handler tests.
"""
from __future__ import annotations

import sqlite3

import pytest

import workspace_persistence as wp
from test_customer_records import edge, sign_in  # noqa: F401

A, B = "synthetic-tenant-a", "synthetic-tenant-b"
SECRET_A, SECRET_B = "SECRET-OF-TENANT-A", "SECRET-OF-TENANT-B"


@pytest.fixture
def db(tmp_path):
    return str(tmp_path / "workspace_states.db")


def save(name, db, **values):
    state = {"authenticated": True, "username": name, **values}
    assert wp.save_user_workspace(name, state, db) is True
    return state


def rows(db):
    with sqlite3.connect(db) as conn:
        return conn.execute("SELECT username, state_json FROM workspace_states ORDER BY username").fetchall()


def test_a_second_account_opens_an_empty_workspace_not_the_first_ones(db):
    save(A, db, tenant_note=SECRET_A)
    fresh = {}
    result = wp.restore_user_workspace(B, fresh, db)
    assert result.status == "empty"
    assert fresh == {}


def test_each_account_gets_back_only_its_own_values_after_both_have_saved(db):
    save(A, db, tenant_note=SECRET_A, only_a="a")
    save(B, db, tenant_note=SECRET_B, only_b="b")
    for name, note, other in ((A, SECRET_A, SECRET_B), (B, SECRET_B, SECRET_A)):
        restored = {}
        assert wp.restore_user_workspace(name, restored, db).status == "loaded"
        assert restored["tenant_note"] == note
        assert other not in repr(restored)
    only = {}
    wp.restore_user_workspace(A, only, db)
    assert "only_b" not in only and only["only_a"] == "a"


def test_saving_as_the_second_account_leaves_the_first_accounts_row_unchanged(db):
    save(A, db, tenant_note=SECRET_A)
    before = dict(rows(db))
    save(B, db, tenant_note=SECRET_B)
    after = dict(rows(db))
    assert sorted(after) == [A, B]
    assert after[A] == before[A]
    assert SECRET_A not in after[B] and SECRET_B not in after[A]


def test_a_later_save_by_the_first_account_does_not_touch_the_second_row(db):
    save(A, db, tenant_note=SECRET_A)
    save(B, db, tenant_note=SECRET_B)
    row_b = dict(rows(db))[B]
    save(A, db, tenant_note=SECRET_A + "-edited")
    assert dict(rows(db))[B] == row_b


@pytest.mark.parametrize("spelling", ["Synthetic-Tenant-A", "  synthetic-tenant-a  ", "SYNTHETIC-TENANT-A"])
def test_the_same_account_written_with_other_capitals_or_spaces_is_still_one_account(db, spelling):
    save(A, db, tenant_note=SECRET_A)
    restored = {}
    assert wp.restore_user_workspace(spelling, restored, db).status == "loaded"
    assert restored["tenant_note"] == SECRET_A


@pytest.mark.parametrize("name", ["%", "_", "synthetic-tenant-%", "synthetic-tenant-_", "' OR '1'='1", "synthetic-tenant-a' --", "synthetic-tenant-a\x00", "synthetic-tenant-a;DROP TABLE workspace_states"])
def test_a_name_that_looks_like_a_wildcard_or_sql_opens_nothing(db, name):
    save(A, db, tenant_note=SECRET_A)
    save(B, db, tenant_note=SECRET_B)
    fresh = {}
    assert wp.restore_user_workspace(name, fresh, db).status in {"empty", "failed"}
    assert fresh == {}
    assert len(rows(db)) == 2  # nothing was dropped or added


@pytest.mark.parametrize("name", ["", "Guest Visitor", None])
def test_a_guest_or_a_blank_name_saves_nothing_and_restores_nothing(db, name):
    save(A, db, tenant_note=SECRET_A)
    state = {"tenant_note": "guest-work"}
    assert wp.save_user_workspace(name, state, db) is False
    fresh = {}
    assert wp.restore_user_workspace(name, fresh, db).status == "empty"
    assert fresh == {}
    assert [r[0] for r in rows(db)] == [A]


# The keys the app sets when someone signs in (app.py, after the sign-in call). Their names are the app's, not the test's.
SIGN_IN_OF_A = {
    "remote_session_token": "token-of-a-0123456789abcdef",
    "current_user": A,
    "user_role": "admin",
    "user_tier": "Enterprise Plus Tier ($399)",
    "user_email": "tenant-a@example.invalid",
    "subscription_expires_at": "2099-01-01T00:00:00+00:00",
    "base_plan_missing": False,
}


def test_the_sign_in_of_the_first_account_is_not_stored_with_its_workspace(db):
    save(A, db, tenant_note=SECRET_A, **SIGN_IN_OF_A)
    stored = dict(rows(db))[A]
    assert SECRET_A in stored  # the control: the workspace itself was stored
    for key in SIGN_IN_OF_A:
        assert f'"{key}"' not in stored, key
    for value in ("token-of-a-0123456789abcdef", "Enterprise Plus", "tenant-a@example.invalid", "2099-01-01", '"admin"'):
        assert value not in stored, value


def test_opening_the_first_accounts_workspace_leaves_the_sign_in_of_the_session_as_it_was(db):
    save(A, db, tenant_note=SECRET_A, **SIGN_IN_OF_A)
    session = {
        "remote_session_token": "token-of-b", "current_user": B, "user_role": "user",
        "user_tier": "Starter Tier ($29)", "subscription_expires_at": "2026-01-01T00:00:00+00:00",
    }
    before = dict(session)
    assert wp.restore_user_workspace(A, session, db).status == "loaded"
    assert session["tenant_note"] == SECRET_A
    assert {key: session[key] for key in before} == before
    # A second account that has saved nothing gets nothing at all.
    other = dict(before)
    assert wp.restore_user_workspace(B, other, db).status == "empty"
    assert other == before


def test_a_workspace_saved_by_an_older_version_does_not_bring_back_a_stale_plan_flag(db, monkeypatch):
    """base_plan_missing was stored with the workspace until this change; opening such a workspace must not overwrite the flag
    that sign-in set from the plan the account has now."""
    import workspace_snapshot as snapshot

    monkeypatch.setattr(snapshot, "IDENTITY_KEYS", snapshot.IDENTITY_KEYS - {"base_plan_missing"})
    save(A, db, tenant_note=SECRET_A, base_plan_missing=True)  # the older version stored it
    assert '"base_plan_missing":true' in dict(rows(db))[A]
    monkeypatch.undo()
    session = {"base_plan_missing": False}  # signed in now with a base plan
    assert wp.restore_user_workspace(A, session, db).status == "loaded"
    assert session["base_plan_missing"] is False and session["tenant_note"] == SECRET_A


def test_the_sign_in_keys_used_above_are_the_ones_the_app_sets(edge):  # noqa: F811
    """Without this the list above could be keys that the app never uses, and the tests would prove nothing."""
    session = sign_in("tenant-a").session_state.to_dict()
    missing = sorted(set(SIGN_IN_OF_A) - set(session))
    assert not missing, missing
    assert session["current_user"] == "tenant-a" and session["authenticated"] is True
