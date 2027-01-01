"""Messages that must survive ``st.rerun()``.

A message that is drawn just before a rerun is wiped before anybody can read it. That is bad for "added", and worse for
"this was not saved". Such messages are kept for the next run, which shows them once at the top of the screen.
"""
from __future__ import annotations

import streamlit as st

KEY = "_shoir_notices"  # Keys that begin with an underscore are never part of a saved workspace.


def _keep(kind: str, text: object) -> None:
    st.session_state[KEY] = [*st.session_state.get(KEY, []), (kind, str(text))]


def success(text: object) -> None:
    _keep("success", text)


def info(text: object) -> None:
    _keep("info", text)


def warning(text: object) -> None:
    _keep("warning", text)


def show() -> None:
    """Show what the last run said, once."""
    for kind, text in st.session_state.pop(KEY, []):
        {"success": st.success, "info": st.info, "warning": st.warning}[kind](text)
