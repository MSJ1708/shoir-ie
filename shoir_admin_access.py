"""Fail-closed Shoir-IE administrator identity check shared with private pages.

Subscription tiers are deliberately not treated as administrative roles.
The canonical admin account is the existing `sho` account and it must carry
an approved administrator role in the authenticated session (or, only when
that role is absent, in the legacy local account record).
"""
from __future__ import annotations

import sqlite3
from typing import Any, Mapping

ADMIN_USERNAME = "sho"
ADMIN_ROLES = frozenset({"enterprise admin", "administrator", "admin"})


def is_shoir_admin_session(
    session_state: Mapping[str, Any],
    *,
    db_path: str = "enterprise_full_workspace.db",
) -> bool:
    """Return True only for the authenticated canonical admin identity.

    A customer with a Research Pack/Enterprise subscription cannot satisfy
    this check. If the login session has no canonical role, the legacy account
    table may supply it; a present non-admin session role always wins and
    fails closed.
    """
    try:
        if not bool(session_state.get("authenticated")):
            return False
        username = str(session_state.get("current_user") or "").strip()
        if username.casefold() != ADMIN_USERNAME:
            return False
        role = str(session_state.get("user_role") or "").strip().casefold()
        if role:
            return role in ADMIN_ROLES
        with sqlite3.connect(db_path, timeout=1.0) as conn:
            row = conn.execute(
                "SELECT role FROM enterprise_users WHERE LOWER(username)=? LIMIT 1",
                (ADMIN_USERNAME,),
            ).fetchone()
        return bool(row and str(row[0] or "").strip().casefold() in ADMIN_ROLES)
    except (sqlite3.Error, TypeError, ValueError):
        return False
