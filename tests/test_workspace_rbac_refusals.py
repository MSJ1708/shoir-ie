"""Membership edits that must be refused, and what a refusal leaves behind. Synthetic names, one database for each test."""
import sqlite3

import pandas as pd
import pytest
import streamlit as st

from shoir_workspace_rbac import list_workspace_members, save_workspace_members


def session(monkeypatch, username="alice", role="User"):
    monkeypatch.setattr(st, "session_state", {"current_user": username, "user_role": role, "authenticated": True})


def rows(*pairs):
    return [{"Username": name, "Role": role} for name, role in pairs]


def stored(db, workspace):
    with sqlite3.connect(db) as conn:
        try:
            return sorted(conn.execute("SELECT username, role FROM workspace_members WHERE workspace=?", (workspace,)).fetchall())
        except sqlite3.OperationalError:  # A refusal before anything was written leaves no table either.
            return []


def legacy(db, *members):
    """What an old version may have written: no checks at all."""
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE workspace_members(workspace TEXT NOT NULL, username TEXT NOT NULL, role TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(workspace, username))")
        conn.executemany("INSERT INTO workspace_members VALUES('Plant', ?, ?, 'then')", members)


def test_a_session_without_a_name_is_refused(monkeypatch, tmp_path):
    session(monkeypatch, username="")
    with pytest.raises(PermissionError, match="no signed-in username"):
        list_workspace_members("Plant", "alice", str(tmp_path / "m.db"))


@pytest.mark.parametrize("name, message", [("", "name is required"), ("   ", "name is required"), ("x" * 161, "160 characters"), ("Plant\x07", "control characters")])
def test_a_workspace_name_must_be_plain(monkeypatch, tmp_path, name, message):
    session(monkeypatch)
    with pytest.raises(ValueError, match=message):
        save_workspace_members(name, "alice", rows(("alice", "Owner")), str(tmp_path / "m.db"))
    assert not (tmp_path / "m.db").exists() or stored(str(tmp_path / "m.db"), name) == []


@pytest.mark.parametrize("members, message", [
    ("alice:Owner", "table of usernames and roles"),
    (None, "table of usernames and roles"),
    ([{"Username": "u%d" % n, "Role": "Viewer"} for n in range(201)], "at most 200"),
    (["alice"], "row 1 is not a record"),
    ([{"Username": "  ", "Role": "Owner"}], "row 1 requires a username"),
    ([{"Username": "bad\x00name", "Role": "Owner"}], "row 1 has an invalid username"),
    ([{"Username": "n" * 161, "Role": "Owner"}], "row 1 has an invalid username"),
    ([], "At least one workspace member"),
])
def test_a_member_table_must_be_a_table_of_members(monkeypatch, tmp_path, members, message):
    session(monkeypatch)
    db = str(tmp_path / "m.db")
    with pytest.raises(ValueError, match=message):
        save_workspace_members("Plant", "alice", members, db)
    assert stored(db, "Plant") == []


def test_200_members_are_allowed_and_the_creator_becomes_the_owner_whatever_the_table_says(monkeypatch, tmp_path):
    session(monkeypatch)
    db = str(tmp_path / "m.db")
    saved = save_workspace_members("Plant", "alice", [{"Username": "u%d" % n, "Role": "Viewer"} for n in range(200)], db)
    # 200 rows were sent, the creator was not among them and is added: 201 rows, one of them Owner.
    assert len(saved) == 201 and saved.loc[saved["Username"] == "alice", "Role"].tolist() == ["Owner"]
    assert [role for _name, role in stored(db, "Plant")].count("Owner") == 1
    save_workspace_members("Plant2", "alice", rows(("ALICE", "Viewer"), ("bob", "Viewer")), db)
    assert stored(db, "Plant2") == [("ALICE", "Owner"), ("bob", "Viewer")]


def test_an_owner_cannot_be_removed_or_demoted_and_nothing_changes(monkeypatch, tmp_path):
    session(monkeypatch)
    db = str(tmp_path / "m.db")
    save_workspace_members("Plant", "alice", rows(("alice", "Owner"), ("bob", "Owner"), ("carol", "Viewer")), db)
    before = stored(db, "Plant")
    assert before == [("alice", "Owner"), ("bob", "Owner"), ("carol", "Viewer")]
    for wrong in (rows(("alice", "Owner"), ("carol", "Viewer")), rows(("alice", "Owner"), ("bob", "Admin"), ("carol", "Viewer"))):
        with pytest.raises(PermissionError, match="Owner records cannot be removed or demoted"):
            save_workspace_members("Plant", "alice", wrong, db)
        assert stored(db, "Plant") == before
    # The same owner can add and remove other members.
    save_workspace_members("Plant", "alice", rows(("alice", "Owner"), ("bob", "Owner"), ("dave", "Admin")), db)
    assert stored(db, "Plant") == [("alice", "Owner"), ("bob", "Owner"), ("dave", "Admin")]


def test_an_admin_cannot_make_an_owner_and_cannot_touch_one(monkeypatch, tmp_path):
    session(monkeypatch, "dave")
    db = str(tmp_path / "m.db")
    legacy(db, ("alice", "Owner"), ("dave", "Admin"), ("erin", "Viewer"))
    for wrong, message in ((rows(("alice", "Owner"), ("dave", "Owner"), ("erin", "Viewer")), "cannot assign the Owner role"),
                           (rows(("alice", "Owner"), ("dave", "Admin"), ("erin", "Owner")), "cannot assign the Owner role"),
                           (rows(("dave", "Admin"), ("erin", "Viewer")), "Owner records cannot be removed or demoted")):
        with pytest.raises(PermissionError, match=message):
            save_workspace_members("Plant", "dave", wrong, str(db))
    assert stored(db, "Plant") == [("alice", "Owner"), ("dave", "Admin"), ("erin", "Viewer")]
    save_workspace_members("Plant", "dave", rows(("alice", "Owner"), ("dave", "Admin"), ("erin", "Planner")), db)
    assert ("erin", "Planner") in stored(db, "Plant")


def test_a_workspace_without_an_owner_cannot_be_edited_and_a_stranger_is_refused(monkeypatch, tmp_path):
    db = str(tmp_path / "m.db")
    legacy(db, ("dave", "Admin"), ("erin", "Viewer"))
    session(monkeypatch, "dave")
    with pytest.raises(PermissionError, match="no valid Owner"):
        save_workspace_members("Plant", "dave", rows(("dave", "Admin"), ("erin", "Owner")), db)
    session(monkeypatch, "mallory")
    with pytest.raises(PermissionError, match="not a member"):
        save_workspace_members("Plant", "mallory", rows(("mallory", "Owner")), db)
    with pytest.raises(PermissionError, match="not a member"):
        list_workspace_members("Plant", "mallory", db)
    session(monkeypatch, "erin")
    with pytest.raises(PermissionError, match="Only a workspace Owner or Admin"):
        save_workspace_members("Plant", "erin", rows(("erin", "Viewer")), db)
    assert stored(db, "Plant") == [("dave", "Admin"), ("erin", "Viewer")]


def test_a_saved_role_that_nobody_knows_blocks_the_workspace(monkeypatch, tmp_path):
    session(monkeypatch)
    db = str(tmp_path / "m.db")
    legacy(db, ("alice", "Owner"), ("bob", "SuperUser"))
    with pytest.raises(PermissionError, match="unsupported saved role"):
        list_workspace_members("Plant", "alice", db)
    with pytest.raises(PermissionError, match="unsupported saved role"):
        save_workspace_members("Plant", "alice", rows(("alice", "Owner")), db)
    assert stored(db, "Plant") == [("alice", "Owner"), ("bob", "SuperUser")]


def test_an_unknown_workspace_is_a_draft_only_when_allowed(monkeypatch, tmp_path):
    session(monkeypatch)
    db = str(tmp_path / "m.db")
    frame = list_workspace_members("Plant", "alice", db)
    assert isinstance(frame, pd.DataFrame) and frame[["Username", "Role"]].values.tolist() == [["alice", "Owner"]]
    with pytest.raises(LookupError, match="does not exist yet"):
        list_workspace_members("Plant", "alice", db, allow_draft=False)
    assert stored(db, "Plant") == [], "looking at a draft writes nothing"
