"""Tests for Shoir-IE private administrator-route authorization."""
from __future__ import annotations

import sqlite3

from shoir_admin_access import is_shoir_admin_session


def test_only_authenticated_canonical_admin_username_and_role_are_allowed():
    assert is_shoir_admin_session({
        "authenticated": True, "current_user": "sho", "user_role": "Enterprise Admin",
        "user_tier": "Enterprise",
    })
    assert not is_shoir_admin_session({
        "authenticated": True, "current_user": "sho", "user_role": "Engineer",
        "user_tier": "Research Pack",
    })
    assert not is_shoir_admin_session({
        "authenticated": True, "current_user": "customer", "user_role": "Administrator",
        "user_tier": "Enterprise Plus",
    })
    assert not is_shoir_admin_session({
        "authenticated": False, "current_user": "sho", "user_role": "Enterprise Admin",
    })


def test_missing_session_role_uses_only_the_legacy_admin_account_record(tmp_path):
    db_path = str(tmp_path / "accounts.db")
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE enterprise_users (username TEXT, role TEXT)")
        conn.execute("INSERT INTO enterprise_users VALUES (?, ?)", ("sho", "Administrator"))
        conn.execute("INSERT INTO enterprise_users VALUES (?, ?)", ("customer", "Administrator"))
    assert is_shoir_admin_session(
        {"authenticated": True, "current_user": "sho"}, db_path=db_path
    )
    assert not is_shoir_admin_session(
        {"authenticated": True, "current_user": "customer"}, db_path=db_path
    )


def test_a_present_non_admin_session_role_cannot_be_overridden_by_legacy_admin_row(tmp_path):
    db_path = str(tmp_path / "accounts.db")
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE enterprise_users (username TEXT, role TEXT)")
        conn.execute("INSERT INTO enterprise_users VALUES (?, ?)", ("sho", "Enterprise Admin"))
    assert not is_shoir_admin_session(
        {"authenticated": True, "current_user": "sho", "user_role": "Engineer"},
        db_path=db_path,
    )


def test_missing_or_unavailable_account_table_fails_closed(tmp_path):
    assert not is_shoir_admin_session(
        {"authenticated": True, "current_user": "sho"},
        db_path=str(tmp_path / "missing.db"),
    )
