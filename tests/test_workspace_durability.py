"""Work survives sign-out, a failed load destroys nothing, and a failed save is never called saved.

These tests drive the real ``app.py`` against an in-memory edge function that
applies the server's rules for tokens, expiry and revisions.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import types
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
import shoir_records as records
import workspace_persistence as wp
from fake_edge import FakeEdge
from workspace_snapshot import EARLIER_PREFIX, keep_aside

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture
def edge(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    fake = FakeEdge()
    monkeypatch.setattr(durable_account_store, "_edge_call", fake)
    return fake


def enter(at: AppTest, user: str = "tenant-a") -> AppTest:
    at.text_input(key="signin_username_input").input(user)
    at.text_input(key="signin_password_input").input("synthetic")
    at.button(key="btn_sign_action").click().run()
    assert not at.exception
    return at


def sign_in(user: str = "tenant-a") -> AppTest:
    return enter(AppTest.from_file(APP, default_timeout=90).run(), user)


def value(at: AppTest, key: str):
    return at.session_state[key] if key in at.session_state else None


def edit(at: AppTest, note: str) -> AppTest:
    at.session_state["my_note"] = note
    at.run()
    assert not at.exception
    return at


def ribbon(at: AppTest) -> str:
    return next(item.value for item in at.markdown if "shoir-system-ribbon" in item.value and "Last save" in item.value)


def messages(at: AppTest) -> str:
    return " ".join(item.value for item in [*at.error, *at.warning])


def saves(edge: FakeEdge) -> int:
    return sum(action == "workspace_save" for action, _ in edge.calls)


def test_work_is_kept_across_repeated_sign_outs(edge):
    for note in ("first", "second", "third"):
        at = sign_in()
        token = value(at, "remote_session_token")
        assert token in edge.sessions, "the page must use the token issued by this sign-in"
        edit(at, note)
        assert edge.state("tenant-a")["my_note"] == note
        assert "Saved " in ribbon(at)
        at.button(key="shoir_shell_logout").click().run()
        assert not edge.sessions and not value(at, "current_user")
    assert value(sign_in(), "my_note") == "third"


def test_the_stored_workspace_holds_no_sign_in_details(edge):
    edit(sign_in(), "note")
    raw = edge.stored["tenant-a"][0]
    assert "tok-" not in raw and "example.test" not in raw
    assert not {"remote_session_token", "user_tier", "user_role", "subscription_expires_at"} & set(json.loads(raw))


def test_a_renewed_customer_is_not_locked_out_by_an_old_workspace(edge):
    edge.stored["tenant-a"] = (json.dumps({
        "remote_session_token": "tok-revoked", "subscription_expires_at": "2020-01-01T00:00:00+00:00",
        "user_tier": "Starter Tier ($29)", "renewal_mode": True, "my_note": "before renewal",
    }), "2026-01-01T00:00:00+00:00")
    at = sign_in()
    at.run()
    assert value(at, "my_note") == "before renewal"
    assert value(at, "authenticated") is True and value(at, "user_tier") == "Enterprise Plus Tier ($399)"
    assert value(at, "remote_session_token") in edge.sessions
    assert not value(at, "renewal_mode")


def test_a_failed_load_never_replaces_the_stored_workspace(edge):
    edit(sign_in(), "valuable")
    before = edge.stored["tenant-a"]
    edge.fail.add("workspace_load")
    edge.calls.clear()

    at = sign_in()
    assert "could not be opened" in messages(at)
    at.button(key="_workspace_restore_skip").click().run()
    edit(at, "typed over defaults")
    assert "Saving is off" in ribbon(at)
    assert saves(edge) == 0 and edge.stored["tenant-a"] == before

    edge.fail.clear()
    next(item for item in at.button if item.label == "Open my saved workspace").click().run()
    assert value(at, "my_note") == "valuable"
    edit(at, "after recovery")
    assert edge.state("tenant-a")["my_note"] == "after recovery"


def test_a_failed_load_can_be_retried_or_left(edge):
    edit(sign_in(), "valuable")
    edge.fail.add("workspace_load")
    at = sign_in()
    at.button(key="_workspace_restore_retry").click().run()
    assert "could not be opened" in messages(at)
    edge.fail.clear()
    at.button(key="_workspace_restore_retry").click().run()
    assert value(at, "my_note") == "valuable" and value(at, "authenticated") is True

    edge.fail.add("workspace_load")
    other = sign_in()
    other.button(key="_workspace_restore_sign_out").click().run()
    assert not value(other, "current_user") and edge.state("tenant-a")["my_note"] == "valuable"


def test_a_failed_save_is_shown_and_blocks_a_silent_sign_out(edge):
    at = edit(sign_in(), "first")
    edge.fail.add("workspace_save")
    edit(at, "unsaved")
    assert "Not saved since" in ribbon(at) and "Not saved." in messages(at)

    at.button(key="shoir_shell_logout").click().run()
    assert "still signed in" in messages(at) and value(at, "my_note") == "unsaved"

    edge.fail.clear()
    at.button(key="_workspace_sign_out_retry").click().run()
    assert not value(at, "current_user")
    assert edge.state("tenant-a")["my_note"] == "unsaved"


def test_unsaved_work_can_be_given_up_on_purpose(edge):
    at = edit(sign_in(), "first")
    edge.fail |= {"workspace_save", "logout"}
    edit(at, "unsaved")
    at.button(key="shoir_shell_logout").click().run()
    at.button(key="_workspace_sign_out_discard").click().run()
    assert not value(at, "current_user") and value(at, "my_note") is None
    assert edge.state("tenant-a")["my_note"] == "first"


def test_a_save_refused_for_an_expired_subscription_is_not_called_saved(edge):
    at = edit(sign_in(), "first")
    edge.account("tenant-a")["expired"] = True
    edit(at, "too late")
    assert "Not saved since" in ribbon(at) and "subscription has expired" in messages(at)
    assert edge.state("tenant-a")["my_note"] == "first"


def test_two_devices_do_not_overwrite_each_other_silently(edge):
    first, second = sign_in(), sign_in()
    edit(second, "newer")
    edit(first, "older")
    assert edge.state("tenant-a")["my_note"] == "newer"
    assert "another tab or device" in messages(first)

    next(item for item in first.button if item.label == "Open the newer version").click().run()
    assert value(first, "my_note") == "newer"
    edit(first, "agreed")
    assert edge.state("tenant-a")["my_note"] == "agreed"

    edit(second, "second device again")
    assert edge.state("tenant-a")["my_note"] == "agreed"
    next(item for item in second.button if item.label == "Save this screen; keep stored records in use").click().run()
    assert edge.state("tenant-a")["my_note"] == "second device again"


def test_a_lost_answer_and_then_a_lost_request_are_not_a_conflict(edge):
    at = sign_in("tenant-a")
    edge.lose_answer.add("workspace_save")
    at.session_state["my_note"] = "arrived"
    at.run()
    edge.lose_answer.clear()
    edge.fail.add("workspace_save")
    at.session_state["my_note"] = "never arrived"
    at.run()
    edge.fail.clear()
    at.session_state["my_note"] = "third"
    at.run()
    assert edge.state("tenant-a")["my_note"] == "third"
    assert at.session_state["_workspace_save_status"]["state"] == "saved"


@pytest.fixture
def state(edge, monkeypatch):
    """A signed-in session without the app around it, for cases that need many saves."""
    token = edge("login", {"username": "tenant-a", "password": "x"})["token"]
    values = {"authenticated": True, "current_user": "tenant-a", "remote_session_token": token}
    monkeypatch.setattr(durable_account_store, "st", types.SimpleNamespace(session_state=values))
    assert wp.restore_user_workspace("tenant-a", values).status == "empty"
    values[wp.LOADED_FOR] = "tenant-a"
    return values


def test_a_long_outage_after_a_lost_answer_is_not_a_conflict(edge, state):
    """The first save arrived. Every later attempt failed, and the customer went on working."""
    edge.lose_answer.add("workspace_save")
    state["my_note"] = "arrived"
    assert not wp.save_user_workspace("tenant-a", state)
    edge.lose_answer.clear()
    edge.fail.add("workspace_save")
    for number in range(30):
        state["my_note"] = f"attempt {number}"
        assert not wp.save_user_workspace("tenant-a", state)
    edge.fail.clear()
    state["my_note"] = "last"
    assert wp.save_user_workspace("tenant-a", state), state[wp.SAVE_STATUS]
    assert edge.state("tenant-a")["my_note"] == "last"


def test_looking_at_the_stored_version_does_not_hide_a_conflict(edge, state):
    """The account's file disappears while another device has saved. The older screen must not win."""
    state["my_note"] = "first"
    assert wp.save_user_workspace("tenant-a", state)
    other = {**edge.state("tenant-a"), "my_note": "from another device"}
    edge.stored["tenant-a"] = (json.dumps(other), "a newer revision")
    shutil.rmtree(records.RECORDS_DIR)
    state["my_note"] = "second"
    assert not wp.save_user_workspace("tenant-a", state)
    assert state[wp.SAVE_STATUS]["state"] == "conflict" and edge.state("tenant-a")["my_note"] == "from another device"


def test_an_earlier_version_of_a_record_can_be_downloaded_and_removed(edge, state):
    kept = keep_aside({"records:mes_events": records._pack_table(["id", "reason"], [(1, "=cmd"), (2, "stop")])}, EARLIER_PREFIX)
    state[wp.UNREAD_ITEMS] = {**kept, "kept:other#1": {"__type__": "kept", "value": "{}"}}
    state["my_note"] = "x"
    assert wp.save_user_workspace("tenant-a", state) and set(kept) < set(edge.state("tenant-a"))

    def page():
        import shoir_table_view
        import workspace_recovery

        # app.py and every page in pages/ install this before they show anything. This page stands in for them. Without it
        # the table is safe only if an earlier test in the same process happened to install it, so the result changed with
        # the order of the tests and with which test files were collected.
        shoir_table_view.install_safe_tables()
        workspace_recovery.render_earlier_versions()

    at = AppTest.from_function(page, default_timeout=60)
    at.session_state[wp.UNREAD_ITEMS] = state[wp.UNREAD_ITEMS]
    at.run()
    assert not at.exception and not at.dataframe, "a version is opened only when asked for"
    at.button(key="_workspace_open_earlier_0").click().run()
    # On screen a text that a spreadsheet would run starts with "'" (REQ-040: Streamlit's own download and copy take what the
    # table holds). Worked by hand: "=cmd" starts with "=", so it becomes "'=cmd"; "stop" starts with a letter and stays.
    assert not at.exception and at.dataframe[0].value["reason"].tolist() == ["'=cmd", "stop"]
    # The saved version keeps the person's own text: the apostrophe belongs to the screen and the download, not to the record.
    (key,) = wp.earlier_version_names(state)
    assert wp.open_earlier_version(state, key)[1]["reason"].tolist() == ["=cmd", "stop"]
    assert not at.get("download_button"), "the whole table is read again only for a download"
    at.button(key="_workspace_prepare_csv").click().run()
    assert not at.exception and len(at.get("download_button")) == 1
    at.button(key="_workspace_remove_earlier_0").click().run()
    assert not at.exception and list(at.session_state[wp.UNREAD_ITEMS]) == ["kept:other#1"] and not at.dataframe

    wp.remove_earlier_version(state, *kept)
    assert wp.save_user_workspace("tenant-a", state) and not set(kept) & set(edge.state("tenant-a"))


def test_the_next_account_in_the_same_browser_sees_nothing_of_the_last(edge):
    at = edit(sign_in("tenant-a"), "confidential")
    for key in ("authenticated", "current_user", "user_role", "user_tier", "user_email",
                "subscription_expires_at", "remote_session_token"):
        del at.session_state[key]  # What the admin panel does when its session has expired.
    at.run()
    enter(at, "tenant-b")
    at.run()
    assert value(at, "current_user") == "tenant-b" and value(at, "my_note") is None
    assert "confidential" not in edge.stored.get("tenant-b", ("",))[0]
    assert edge.state("tenant-a")["my_note"] == "confidential"


def test_an_expired_account_leaves_nothing_in_the_session(edge):
    at = edit(sign_in(), "confidential")
    with sqlite3.connect("enterprise_full_workspace.db") as conn:
        conn.execute("UPDATE users SET subscription_expires_at='2020-01-01T00:00:00+00:00' WHERE username='tenant-a'")
    at.run()
    assert not value(at, "current_user") and value(at, "my_note") is None
    assert value(at, "remote_session_token") is None


def test_restore_button_brings_back_the_saved_version(edge):
    """It used to set values of inputs already on the page, which Streamlit refuses."""
    def page():
        import streamlit as st

        from shoir_enterprise_ops import render_persistence_extension
        from workspace_recovery import StatusRibbon, restore_after_sign_in, save_and_report

        restore_after_sign_in("tenant-a")
        ribbon = StatusRibbon(user="tenant-a", tier="Starter Tier", durable=True)
        st.text_input("Note", key="my_note")
        render_persistence_extension("tenant-a")
        if st.session_state.get("autosave", True):
            save_and_report(ribbon)

    at = AppTest.from_function(page)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "tenant-a"
    at.session_state["remote_session_token"] = edge("login", {"username": "tenant-a"})["token"]
    at.run()
    at.text_input(key="my_note").input("saved").run()
    assert edge.state("tenant-a")["my_note"] == "saved"
    edge.fail.add("workspace_save")
    at.text_input(key="my_note").input("mistake").run()
    at.button(key="enterprise_persistence_save").click().run()
    assert "Not saved." in messages(at) and not at.success
    edge.fail.clear()
    edge.fail.add("workspace_save")
    at.button(key="enterprise_persistence_restore").click().run()
    assert not at.exception and at.text_input(key="my_note").value == "saved"


def _signed_in(edge, monkeypatch, user: str = "tenant-a") -> dict:
    token = edge("login", {"username": user, "password": "x"})["token"]
    values = {"authenticated": True, "current_user": user, "remote_session_token": token}
    monkeypatch.setattr(durable_account_store, "st", types.SimpleNamespace(session_state=values))
    return values


def test_a_table_this_release_cannot_open_survives_a_failed_first_save(edge, monkeypatch):
    """Stored records that cannot be opened stay in the stored workspace, even if the first save after the restore fails."""
    import workspace_snapshot as snap

    held = records._pack_table(["id", "column_from_a_newer_release"], [(1, "kept")])
    edge.stored["tenant-a"] = (json.dumps({snap.VERSION_KEY: snap.SNAPSHOT_VERSION, "records:mes_events": held}), "r1")

    first = _signed_in(edge, monkeypatch)
    result = wp.restore_user_workspace("tenant-a", first)
    assert result.status == "loaded" and result.unread == ("mes_events",)
    first[wp.LOADED_FOR] = "tenant-a"
    edge.fail.add("workspace_save")
    first["my_note"] = "typed after the restore"
    assert not wp.save_user_workspace("tenant-a", first)

    second = _signed_in(edge, monkeypatch)  # The next sign-in: the first session and its set-aside copy are gone.
    again = wp.restore_user_workspace("tenant-a", second)
    assert again.unread == ("mes_events",), "the second sign-in must still say the table is waiting"
    second[wp.LOADED_FOR] = "tenant-a"
    edge.fail.clear()
    second["my_note"] = "typed again"
    assert wp.save_user_workspace("tenant-a", second), second[wp.SAVE_STATUS]
    stored = edge.state("tenant-a")
    assert any("mes_events" in key for key in stored), "the stored table was written over"
    assert not records.aside_items("tenant-a"), "the copy in the account's file is cleared once a save is confirmed"


def _work_order(user: str, order: str | None = None, quantity: float | None = None) -> list[tuple]:
    """Write one work order to the account's own file when ``order`` is given. Return all of them."""
    with records.acting_for(user):
        conn = records.connect_records()
        try:
            if order is not None:
                conn.execute("INSERT OR REPLACE INTO mes_work_orders(work_order, quantity) VALUES(?, ?)", (order, quantity))
                conn.commit()
            return conn.execute("SELECT work_order, quantity FROM mes_work_orders ORDER BY 1").fetchall()
        finally:
            conn.close()


def _open(edge, monkeypatch, user: str = "tenant-a") -> dict:
    values = _signed_in(edge, monkeypatch, user)
    result = wp.restore_user_workspace(user, values)
    values[wp.LOADED_FOR] = user
    with records.acting_for(user):
        records.create_record_tables()
    return values


def _stored_quantities(edge, user: str = "tenant-a") -> set[float]:
    """Every quantity of WO-1 anywhere in the stored workspace, in the table and in set-aside versions."""
    found = set()
    for key, item in edge.state(user).items():
        if key.startswith("records:mes_work_orders"):
            found |= {row[2] for row in records._read_rows(records._unpack(item))[1] if "WO-1" in row}
        elif key.startswith(EARLIER_PREFIX):
            held = json.loads(item["value"])
            found |= {row[2] for row in records._read_rows(records._unpack(held))[1] if "WO-1" in row}
    return found


def test_a_value_entered_again_survives_a_conflict_and_opening_the_newer_version(edge, monkeypatch):
    """R2-02. This server lost the account's file; the customer typed WO-1 again; another device stored a newer one.

    Working: the other device stored 2. The customer typed 300. The save is refused as a conflict, and 2 is
    shown. 300 must still be recoverable after "Open the newer version" (which empties the session) and
    after the next confirmed save.
    """
    from workspace_recovery import clear_workspace_values

    first = _open(edge, monkeypatch)
    _work_order("tenant-a", "WO-1", 1)
    first["note"] = "one"
    assert wp.save_user_workspace("tenant-a", first)
    other = _open(edge, monkeypatch)  # Another device opens the stored workspace and stores its own change.
    _work_order("tenant-a", "WO-1", 2)
    other["note"] = "two"
    assert wp.save_user_workspace("tenant-a", other)

    shutil.rmtree(records.RECORDS_DIR)  # This server's file for the account is gone (a redeploy).
    with records.acting_for("tenant-a"):
        records.create_record_tables()
    _work_order("tenant-a", "WO-1", 300)
    monkeypatch.setattr(durable_account_store, "st", types.SimpleNamespace(session_state=first))
    first["note"] = "three"
    assert not wp.save_user_workspace("tenant-a", first)
    assert first[wp.SAVE_STATUS]["state"] == "conflict"

    clear_workspace_values(first)  # What "Open the newer version" does.
    wp.restore_user_workspace("tenant-a", first)
    first[wp.LOADED_FOR] = "tenant-a"
    assert _work_order("tenant-a") == [("WO-1", 2.0)], "the newer version is the one in use"
    shown = {rows.values.tolist()[0][2] for _, rows in wp.earlier_versions(first).values()}
    assert shown == {300.0}, "the value typed again must be offered as an earlier version"

    first["note"] = "four"
    assert wp.save_user_workspace("tenant-a", first), first[wp.SAVE_STATUS]
    assert _stored_quantities(edge) == {2.0, 300.0}


def test_two_tabs_on_one_server_keep_the_latest_record_after_a_conflict(edge, monkeypatch):
    """Both tabs use the account's one file here, so the record typed last stays; the older one is not brought back."""
    from workspace_recovery import clear_workspace_values

    first = _open(edge, monkeypatch)
    _work_order("tenant-a", "WO-1", 1)
    first["note"] = "one"
    assert wp.save_user_workspace("tenant-a", first)
    other = _open(edge, monkeypatch)
    _work_order("tenant-a", "WO-1", 2)
    other["note"] = "two"
    assert wp.save_user_workspace("tenant-a", other)

    monkeypatch.setattr(durable_account_store, "st", types.SimpleNamespace(session_state=first))
    _work_order("tenant-a", "WO-1", 300)
    first["note"] = "three"
    assert not wp.save_user_workspace("tenant-a", first)
    assert first[wp.SAVE_STATUS]["state"] == "conflict"

    clear_workspace_values(first)
    wp.restore_user_workspace("tenant-a", first)
    first[wp.LOADED_FOR] = "tenant-a"
    assert _work_order("tenant-a") == [("WO-1", 300.0)]
    first["note"] = "four"
    assert wp.save_user_workspace("tenant-a", first), first[wp.SAVE_STATUS]
    assert _stored_quantities(edge) == {300.0}


def _earlier_page():
    import workspace_recovery

    workspace_recovery.render_earlier_versions()


def _table(rows: int) -> dict:
    return records._pack_table(["id", "reason"], [(i, f"r{i}") for i in range(rows)])


def test_an_account_page_view_opens_no_earlier_version_until_asked(edge, monkeypatch):
    """R2-03. Every view of the page used to unpack and parse every earlier version.

    Working: 3 versions are listed, so a view that opened them would call ``_unpack`` 3 times. It must call it 0
    times; opening one calls it once; a table of 250 rows shows the first 200 and says that it has 250.
    """
    kept = keep_aside({"records:mes_a": _table(250), "records:mes_b": _table(2), "records:mes_c": _table(3)}, EARLIER_PREFIX)
    opened = []
    real = records._unpack
    monkeypatch.setattr(records, "_unpack", lambda *a, **k: opened.append(1) or real(*a, **k))
    at = AppTest.from_function(_earlier_page, default_timeout=60)
    at.session_state[wp.UNREAD_ITEMS] = kept
    at.run()
    assert not at.exception and len(at.button) == 6  # An Open and a Remove button for each of the three
    assert not opened and not at.dataframe
    first = next(i for i, name in enumerate(wp.earlier_version_names({wp.UNREAD_ITEMS: kept}).values()) if name == "mes_a")
    at.button(key=f"_workspace_open_earlier_{first}").click().run()
    assert not at.exception and len(opened) == 1
    assert len(at.dataframe[0].value) == 200 and any("250 records" in m.value and "first 200" in m.value for m in at.markdown)


def test_a_damaged_earlier_version_does_not_break_the_page_or_sign_in(edge, monkeypatch):
    """R2-03. One damaged earlier version raised an uncaught error on the page. It must be listed and removable."""
    kept = keep_aside({"records:mes_good": _table(2)}, EARLIER_PREFIX)
    kept["earlier:records:mes_bad#00000000"] = {"__type__": "kept", "value": json.dumps({"__type__": "records", "value": "x"})}
    kept["earlier:records:mes_worse#11111111"] = {"__type__": "kept", "value": "{not json"}
    at = AppTest.from_function(_earlier_page, default_timeout=60)
    at.session_state[wp.UNREAD_ITEMS] = kept
    at.run()
    assert not at.exception and len(at.button) == 6
    names = wp.earlier_version_names({wp.UNREAD_ITEMS: kept})
    bad = [i for i, name in enumerate(names.values()) if name == "mes_bad"][0]
    at.button(key=f"_workspace_open_earlier_{bad}").click().run()
    assert not at.exception and "damaged" in " ".join(e.value for e in at.error)
    at.button(key=f"_workspace_remove_earlier_{bad}").click().run()
    assert not at.exception and "earlier:records:mes_bad#00000000" not in at.session_state[wp.UNREAD_ITEMS]
    assert [name for name, _ in wp.earlier_versions({wp.UNREAD_ITEMS: kept}).values()] == ["mes_good"]

    # A later sign-in reads the names of what is waiting; text that is not JSON must not stop it.
    edge.stored["tenant-a"] = (json.dumps({"my_note": "x", **{k: v for k, v in kept.items()}}), "r1")
    values = _signed_in(edge, monkeypatch)
    result = wp.restore_user_workspace("tenant-a", values)
    assert result.status == "loaded" and set(result.replaced) == {"mes_good", "mes_bad", "mes_worse"}


def test_the_customer_is_told_when_their_version_of_a_table_was_set_aside(monkeypatch):
    """Found in review. When this server had lost the file, 'Open the newer version' replaced the records silently."""
    import workspace_recovery

    def page():
        import workspace_recovery as wr

        wr.restore_after_sign_in("tenant-a")

    monkeypatch.setattr(
        workspace_recovery, "restore_user_workspace", lambda user, state: wp.RestoreResult("loaded", (), (), ("mes_work_orders",)))
    at = AppTest.from_function(page, default_timeout=30)
    at.session_state["authenticated"], at.session_state["current_user"] = True, "tenant-a"
    at.run()
    warning = " ".join(w.value for w in at.warning)
    assert not at.exception and "mes_work_orders" in warning and "Earlier versions of records" in warning


def test_a_version_with_duplicate_column_names_is_listed_as_damaged_not_a_crash():
    held = records._pack_table(["id", "id"], [(1, 2)])
    kept = keep_aside({"records:mes_dup": held}, EARLIER_PREFIX)
    with pytest.raises(ValueError, match="damaged"):
        wp.open_earlier_version({wp.UNREAD_ITEMS: kept}, next(iter(kept)))


def test_only_the_first_fifty_earlier_versions_are_listed():
    """Each name is only about 30 bytes of stored text, so the list itself must be bounded."""
    kept = {}
    for number in range(60):
        kept.update(keep_aside({f"records:mes_t{number:02d}": _table(1)}, EARLIER_PREFIX))
    at = AppTest.from_function(_earlier_page, default_timeout=60)
    at.session_state[wp.UNREAD_ITEMS] = kept
    at.run()
    assert not at.exception and len(at.button) == 100  # An Open and a Remove button for each of 50
    assert any("Showing 50 of 60" in c.value for c in at.caption)


def test_a_record_set_aside_by_a_save_in_the_same_session_is_reported_on_that_save(edge, monkeypatch):
    """Found in review. This server's file is lost while the customer works; they type WO-1 again; the save merges
    the stored version in and set theirs aside, and said only 'saved'."""
    first = _open(edge, monkeypatch)
    _work_order("tenant-a", "WO-1", 1)
    first["note"] = "one"
    assert wp.save_user_workspace("tenant-a", first)
    shutil.rmtree(records.RECORDS_DIR)
    with records.acting_for("tenant-a"):
        records.create_record_tables()
    _work_order("tenant-a", "WO-1", 300)
    first["note"] = "two"
    assert wp.save_user_workspace("tenant-a", first), first[wp.SAVE_STATUS]
    message = first[wp.SAVE_STATUS]["message"]
    assert "mes_work_orders" in message and "Earlier versions of records" in message
    assert _stored_quantities(edge) == {1.0, 300.0}, "both versions are stored"


def test_the_set_aside_notice_survives_a_failed_first_save(edge, monkeypatch):
    """Found in review. The names of the tables set aside were a local variable, so a failed first save lost the notice."""
    first = _open(edge, monkeypatch)
    _work_order("tenant-a", "WO-1", 1)
    first["note"] = "one"
    assert wp.save_user_workspace("tenant-a", first)
    shutil.rmtree(records.RECORDS_DIR)
    with records.acting_for("tenant-a"):
        records.create_record_tables()
    _work_order("tenant-a", "WO-1", 300)
    first["note"] = "two"
    edge.fail.add("workspace_save")
    assert not wp.save_user_workspace("tenant-a", first)
    edge.fail.clear()
    first["note"] = "three"
    assert wp.save_user_workspace("tenant-a", first), first[wp.SAVE_STATUS]
    assert "mes_work_orders" in first[wp.SAVE_STATUS]["message"]
    first["note"] = "four"
    assert wp.save_user_workspace("tenant-a", first)
    assert "mes_work_orders" not in first[wp.SAVE_STATUS]["message"], "said once, after the confirmed save"
