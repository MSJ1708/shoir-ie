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


def test_the_sign_in_of_the_first_account_is_never_handed_to_the_second(db):
    save(A, db, tenant_note=SECRET_A, remote_session_token="token-of-a", tier="Enterprise Plus", role="admin")
    stored = dict(rows(db))[A]
    assert "token-of-a" not in stored
    fresh = {"tier": "Starter"}
    wp.restore_user_workspace(B, fresh, db)
    assert fresh == {"tier": "Starter"}
