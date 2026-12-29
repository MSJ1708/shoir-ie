"""What the user sees and can do when their workspace is restored, saved or left.

``workspace_persistence`` does the storage work and records the outcome. This
module shows that outcome and offers the ways out of a failure. The buttons use
callbacks, which run before the page is drawn, so they may replace values that
belong to input fields.
"""
from __future__ import annotations

from typing import Any, Callable, MutableMapping

import streamlit as st

from shoir_safe_export import release_file_name, safe_csv
from shoir_visual_system import render_workspace_status
from workspace_persistence import (
    LOADED_FOR,
    RESTORE_FAILED,
    SAVE_STATUS,
    earlier_version_names,
    keep_stored_seals,
    open_earlier_version,
    remove_earlier_version,
    restore_user_workspace,
    save_user_workspace,
)
from workspace_snapshot import IDENTITY_KEYS

_REVISION = "_workspace_revision"
_LEAVE_UNSAVED = "_workspace_leave_unsaved"
_CONTINUE_UNSAVED = "_workspace_continue_unsaved"
_SIGN_OUT = "_workspace_sign_out_requested"
_PROBLEMS = {"failed", "conflict", "blocked"}
_OPEN_EARLIER = "_workspace_open_earlier"
_CSV_FOR = "_workspace_csv_for"
_NOT_REPLACED = "_workspace_not_replaced"
PREVIEW_ROWS = 200
MAX_LISTED = 50


def clear_workspace_values(state: MutableMapping[str, Any]) -> None:
    """Remove everything from the session except who is signed in."""
    for key in list(state.keys()):
        if key not in IDENTITY_KEYS:
            del state[key]


def reload_saved_workspace() -> None:
    """Drop what is on screen; the next page view loads the stored workspace."""
    clear_workspace_values(st.session_state)


def _overwrite() -> None:
    try:
        keep_stored_seals(str(st.session_state.get("current_user") or ""), st.session_state)
    except Exception:  # Nothing is replaced: data files made in the other tab could not be brought back any more.
        st.session_state[_NOT_REPLACED] = True
        return
    st.session_state.pop(_NOT_REPLACED, None)
    st.session_state.pop(_REVISION, None)
    st.session_state.pop(SAVE_STATUS, None)


def _continue_unsaved() -> None:
    st.session_state[_CONTINUE_UNSAVED] = True


def _ask_to_sign_out(leave_unsaved: bool = False) -> None:
    st.session_state[_SIGN_OUT] = True
    st.session_state[_LEAVE_UNSAVED] = leave_unsaved


def restore_after_sign_in(username: str) -> None:
    """Load the user's workspace once per sign-in. Stops the page if it cannot be read."""
    state = st.session_state
    loaded_for = state.get(LOADED_FOR)
    if loaded_for != username:
        if loaded_for:
            # Another account used this browser session. None of its work may remain.
            clear_workspace_values(state)
        result = restore_user_workspace(username, state)
        state[LOADED_FOR] = username
        if result.status == "failed":
            state[RESTORE_FAILED] = True
        elif result.unread:
            st.warning(
                "Some saved items could not be opened: " + ", ".join(result.unread) + ". "
                "They stay in your saved workspace, but the app starts without them."
            )
        if result.combined:
            st.warning(
                "These records were changed both here and in your saved workspace: " + ", ".join(result.combined) + ". "
                "You see both sets of changes. A record that you had deleted in one place can be back."
                + (" Where one record had two versions, the other one is under **Earlier versions of records** in "
                   "**Edit Account**." if result.replaced else "")
            )
        elif result.replaced:
            st.warning(
                "There are two versions of these records: " + ", ".join(result.replaced) + ". "
                "One is in use. The other is kept under **Earlier versions of records** in **Edit Account**, where "
                "you can open, download or remove it."
            )
    if state.get(RESTORE_FAILED) and not state.get(_CONTINUE_UNSAVED) and not state.get(_SIGN_OUT):
        st.error(
            "Your saved workspace could not be opened. It has not been changed or deleted. "
            "Saving is off until it opens, so that nothing is written over it."
        )
        st.button("Try again", type="primary", key="_workspace_restore_retry", on_click=reload_saved_workspace)
        st.button("Continue without saving", key="_workspace_restore_skip", on_click=_continue_unsaved)
        st.button("Sign out", key="_workspace_restore_sign_out", on_click=_ask_to_sign_out, args=(True,))
        st.stop()


def _open_version(key: str) -> None:
    st.session_state[_OPEN_EARLIER] = key
    st.session_state.pop(_CSV_FOR, None)


def _prepare_csv(key: str) -> None:
    st.session_state[_CSV_FOR] = key


def _remove_version(key: str) -> None:
    for name in (_OPEN_EARLIER, _CSV_FOR):
        if st.session_state.get(name) == key:
            st.session_state.pop(name, None)
    remove_earlier_version(st.session_state, key)


def render_earlier_versions() -> None:
    """Let the user look at, download or remove the versions of records that lost when two changes met.

    Only the names are listed, the first ``MAX_LISTED`` of them. A version is opened when asked for, one at a time,
    and shows its first rows; the whole table is read again only for a download that is asked for, and again on each
    page view until another version is opened or this one is removed.
    """
    names = earlier_version_names(st.session_state)
    if not names:
        return
    st.subheader("Earlier versions of records")
    st.caption(
        "These records were changed in two places. The app uses one version and keeps the other here. "
        "Each one takes space in your saved workspace."
    )
    if len(names) > MAX_LISTED:
        st.caption(f"Showing {MAX_LISTED} of {len(names):,} earlier versions. Remove some to see the others.")
    for position, (key, table) in enumerate(list(names.items())[:MAX_LISTED]):
        label, open_, remove = st.columns([3, 1, 1])
        label.markdown(f"**{table}**")
        open_.button("Open", key=f"_workspace_open_earlier_{position}", on_click=_open_version, args=(key,))
        remove.button("Remove", key=f"_workspace_remove_earlier_{position}", on_click=_remove_version, args=(key,),
                      help="Removes this version from your saved workspace at the next save.")
    shown = st.session_state.get(_OPEN_EARLIER)
    if shown not in names:
        return
    try:
        table, rows, total = open_earlier_version(st.session_state, shown, PREVIEW_ROWS)
    except ValueError as exc:
        st.error(str(exc))
        return
    st.markdown(f"**{table}: {total:,} records**" + (f" (the first {PREVIEW_ROWS:,} are shown)" if total > PREVIEW_ROWS else ""))
    st.dataframe(rows, width="stretch", hide_index=True)
    if st.session_state.get(_CSV_FOR) != shown:
        st.button("Prepare a CSV download", key="_workspace_prepare_csv", on_click=_prepare_csv, args=(shown,))
        return
    try:
        _, everything, _ = open_earlier_version(st.session_state, shown)
    except ValueError as exc:
        st.error(str(exc))
        return
    st.download_button("Download as CSV", safe_csv(everything), release_file_name(f"{table}_earlier_version.csv"), "text/csv",
                       key="download_earlier_version")


class StatusRibbon:
    """The status line under the page header. ``refresh`` redraws it after a save."""

    def __init__(self, *, user: str, tier: str, durable: bool) -> None:
        self._details = {"user": user, "tier": tier, "durable": durable}
        self._slot = st.empty()
        self._shown: Any = object()
        self._draws = 0
        self.refresh()

    def refresh(self) -> None:
        status = st.session_state.get(SAVE_STATUS)
        if status == self._shown:
            return
        self._shown = status
        self._draws += 1
        with self._slot.container():
            render_workspace_status(**self._details, save_status=status)
            if status:
                self._explain(status)

    def _explain(self, status: dict[str, Any]) -> None:
        state, message = status.get("state"), status.get("message")
        if state not in _PROBLEMS:
            if message:
                st.warning(message)
            return
        (st.error if state != "blocked" else st.warning)(f"Not saved. {message}")
        draw = self._draws  # A redraw in the same run needs its own button keys.
        if state == "conflict":
            if st.session_state.get(_NOT_REPLACED):
                st.error("Your saved workspace could not be reached, so nothing was replaced. Try again.")
            keep, reload = st.columns(2)
            keep.button("Save this screen; keep stored records in use", key=f"_workspace_keep_{draw}", on_click=_overwrite,
                        help="Saves this screen over the newer version. Records that this server no longer held are taken from the saved version, and yours are kept under Earlier versions of records.")
            reload.button("Open the newer version", key=f"_workspace_reload_{draw}", on_click=reload_saved_workspace,
                          help="Discards the changes on this screen.")
        elif state == "blocked":
            st.button("Open my saved workspace", key=f"_workspace_reload_{draw}", on_click=reload_saved_workspace,
                      help="Replaces what is on this screen.")


def save_and_report(ribbon: StatusRibbon | None) -> bool:
    """Save, then show the outcome in the ribbon on the same page view."""
    user = st.session_state.get("current_user")
    if not (st.session_state.get("authenticated") and user):
        return False
    saved = save_user_workspace(user, st.session_state)
    if ribbon is not None:
        ribbon.refresh()
    return saved


def sign_out_requested() -> bool:
    return bool(st.session_state.pop(_SIGN_OUT, False))


def sign_out(revoke: Callable[[str, str], Any], record: Callable[[str, str], Any]) -> None:
    """Save, end the server session and clear this one. Does not lose unsaved work without asking."""
    state = st.session_state
    user = str(state.get("current_user") or "")
    token = str(state.get("remote_session_token") or state.get("renewal_session_token") or "")
    leave_unsaved = bool(state.pop(_LEAVE_UNSAVED, False))
    # Save before revoking: the service rejects a save made with a revoked token.
    if user and not save_user_workspace(user, state) and not leave_unsaved:
        reason = (state.get(SAVE_STATUS) or {}).get("message") or "The workspace could not be saved."
        st.error(f"You are still signed in because your latest changes are not saved. {reason}")
        st.button("Save and sign out", type="primary", key="_workspace_sign_out_retry", on_click=_ask_to_sign_out)
        st.button("Sign out and lose the unsaved changes", key="_workspace_sign_out_discard",
                  on_click=_ask_to_sign_out, args=(True,))
        st.button("Stay signed in", key="_workspace_stay")
        st.stop()
    if user:
        try:
            record(user, "User Logged Out")
        except Exception:
            pass
    if user and token:
        try:
            revoke(user, token)
        except Exception:
            if not leave_unsaved:
                st.error("Server logout could not revoke this session. Please retry; you are still signed in.")
                st.stop()
    state["_shoir_clear_session_before_render"] = True
    st.rerun()
