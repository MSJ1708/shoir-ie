"""Access checks for the pages in ``pages/``.

Streamlit serves each of those files at its own address, so a visitor can open
one without passing the sign-in screen in ``app.py``. Call these checks right
after ``st.set_page_config`` and before reading any data.
"""
from __future__ import annotations

import streamlit as st

import shoir_notices
import shoir_safe_archive  # noqa: F401  (Excel files are then read with limits)
from durable_account_store import no_end_date_message, subscription_state
from shoir_table_view import install_safe_tables
from shoir_tier_capabilities import tier_allows
from shoir_upload_checks import install_upload_checks

# A page can be the first script that a visitor opens, so it makes its tables safe to download and copy by itself (REQ-040).
install_safe_tables()
install_upload_checks()  # Also checks that an upload is what its name says (V7-123).


# Every screen with its own address, and the name it is linked by. Streamlit's own page list is off.
PAGES = (
    ("app.py", "Main workspace"),
    ("pages/Industrial_Engineering_Workbench.py", "Engineering Workbench"),
    ("pages/Industrial_Platform_Command_Center.py", "Command Center"),
    ("pages/Research_Quality_Center.py", "Research Quality Center"),
)
PAGE_NEEDS = {"pages/Research_Quality_Center.py": "Research Pack"}  # A screen is linked only where it can open.


def page_links() -> None:
    """Links to the app's screens in the sidebar. Each screen still checks for itself who may open it."""
    tier = str(st.session_state.get("user_tier") or "Starter Tier")
    try:
        for path, title in PAGES:
            if path not in PAGE_NEEDS or tier_allows(tier, PAGE_NEEDS[path]):
                st.sidebar.page_link(path, label=title)
    except Exception:  # The script was started on its own, so there are no other screens to link to.
        pass


def require_sign_in() -> str:
    """Return the signed-in user, or show a sign-in message and stop the page."""
    state = st.session_state
    user = str(state.get("current_user") or "").strip()
    if state.get("authenticated") is not True or not user:
        _stop("Sign in to open this page.")
    access = subscription_state(state.get("subscription_expires_at"), user)
    if access == "no_end_date":
        _stop(no_end_date_message())
    if access == "ended":
        _stop("Your subscription has ended. Sign in again to renew it.")
    page_links()
    shoir_notices.show()
    return user


def require_tier(required: str) -> str:
    """Return the user's plan, or name the plan this page needs and stop."""
    tier = str(st.session_state.get("user_tier") or "Starter Tier")
    if not tier_allows(tier, required):
        _stop(f"This page needs the {required}. Your plan is {tier}.")
    return tier


def _stop(message: str) -> None:
    st.info(message)
    try:
        st.page_link("app.py", label="Go to the main page")
    except Exception:  # The page was started on its own, so there is no main page to link to.
        st.caption("Open the main page of the app to continue.")
    st.stop()
