"""The sidebar links every screen by its title. Streamlit's own list, which names the main screen "app", is off."""
from __future__ import annotations

import tomllib
from pathlib import Path

from streamlit.testing.v1 import AppTest

from shoir_page_access import PAGES

ROOT = Path(__file__).parents[1]


def test_every_screen_in_the_pages_folder_is_linked_and_streamlits_own_list_is_off():
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["client"]["showSidebarNavigation"] is False
    assert config["client"]["toolbarMode"] == "viewer"  # No developer buttons for the people who use the app.
    linked = [path for path, _ in PAGES]
    assert linked[0] == "app.py"
    assert sorted(linked[1:]) == sorted(f"pages/{path.name}" for path in (ROOT / "pages").glob("*.py"))
    assert all(title and not title.lower().startswith("app") for _, title in PAGES)


def _signed_in_page():
    import streamlit as st

    from shoir_page_access import require_sign_in

    st.session_state.update({"authenticated": True, "current_user": "synthetic-user", "user_tier": "Starter Tier",
                             "subscription_expires_at": "2099-01-01T00:00:00+00:00"})
    st.session_state.setdefault("linked", [])
    original = st.sidebar.page_link
    st.sidebar.page_link = lambda page, **options: st.session_state["linked"].append((page, options["label"]))
    try:
        require_sign_in()
    finally:
        st.sidebar.page_link = original


def test_a_signed_in_screen_shows_the_links():
    at = AppTest.from_function(_signed_in_page, default_timeout=30).run()
    assert not at.exception
    assert at.session_state["linked"] == list(PAGES)
