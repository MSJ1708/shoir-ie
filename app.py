from shoir_plain_errors import plain_reason
from shoir_table_view import install_safe_tables, show_first
import streamlit as st
from shoir_upload_checks import install_upload_checks
import shoir_notices
from shoir_payment_receipts import is_receipt_file, render_receipts_panel
from shoir_first_steps import render_first_steps
from shoir_table_editor import keeping_editor

# Streamlit's own download and copy of a table take what the table holds, so text that a spreadsheet would run as a formula
# is made inert before any table is shown (REQ-040). It changes the tables of this process once and keeps no state.
install_safe_tables()
# Streamlit filters an upload by its name only, so its content is checked before any screen reads it (V7-123).
install_upload_checks()

# Session keys owned by widgets must be cleared only before those widgets are
# instantiated in a rerun. Logout handlers mark the reset and rerun to this point.
if st.session_state.pop("_shoir_clear_session_before_render", False):
    _preserve_expired_notice = bool(
        st.session_state.pop("_shoir_preserve_expired_notice_on_reset", False)
    )
    _preserve_no_end_date_notice = bool(
        st.session_state.pop("_shoir_no_end_date_notice_on_reset", False)
    )
    for _reset_key in list(st.session_state.keys()):
        del st.session_state[_reset_key]
    if _preserve_expired_notice:
        st.session_state["subscription_expired_notice"] = True
    if _preserve_no_end_date_notice:
        st.session_state["subscription_no_end_date_notice"] = True

import pulp
import math
import folium
from streamlit_folium import st_folium
import sqlite3
import json
import datetime
import secrets
import string
from functools import partial
from urllib.parse import quote, urlencode
import pandas as pd
from shoir_operations import failure_text
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
import hashlib
import shlex
import base64
import io
import re
import html
import time
import zipfile
import smtplib
from email.message import EmailMessage
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from PIL import Image
from scipy import stats
from shoir_table_checks import duplicated_rows, refuse_large_pivot
from shoir_upgrade import (align_imported_table, clean_dataframe, build_excel_report, build_workbook_bundle, read_uploaded_workbook, apply_excel_function, EXCEL_FUNCTIONS, copilot_module_recommendation)
from shoir_safe_export import excel_writer, release_file_name, safe_csv
from industrial_platform import PLATFORM_CATALOG, render_module as render_industrial_module, ml_demand_forecast, slotting_velocity_match, tier_allows as platform_tier_allows
from industrial_operating_system import render_industrial_operating_system
from industrial_experience import ensure_experience_db, feature_stats, load_research_protocol, list_research_studies, register_research_run, log_copilot_action, benchmark_duration
from research_experiment_engine import apply_evidence_conflict
from industrial_excellence_hub import render_platform_excellence_hub
from workspace_persistence import ensure_workspace_state_db, save_user_workspace
from shoir_data_export import render_data_export
from shoir_data_import import render_data_import
import shoir_safe_archive  # noqa: F401  (Excel files are then read with limits)
from workspace_recovery import (
    StatusRibbon,
    render_earlier_versions,
    restore_after_sign_in,
    save_and_report,
    sign_out,
    sign_out_requested,
)
from shoir_visual_system import apply_shoir_design_system
from shoir_live_visuals import discover_visual_tables
from shoir_module_parity import render_universal_module_parity
from shoir_tier_capabilities import (
    MODULE_EXPLORER_TIERS, PLAN_LABELS, PLAN_PRICES, RESEARCH_PACK, RESEARCH_PACK_PRICE, normalize_tier, plan_at_sign_in, plan_label, plan_parts,
    tier_allows, unique_modules,
)
from shoir_copilot_orchestrator import build_workflow_plan, export_package_for_run, recommend_module, remember_run, run_orchestration, stage_copilot_decision, resolve_chat_tool_route
from shoir_digital_thread import render_global_project_digital_thread
from shoir_enterprise_services import render_enterprise_bridge
# Load the persistence module first, then validate its complete public contract.
# A stale Streamlit checkout or partially updated deployment can otherwise raise an
# opaque ImportError here and prevent even the public sign-in page from rendering.
_DURABLE_STORE_REQUIRED_EXPORTS = (
    "durable_backend_configured",
    "ephemeral_local_storage_allowed",
    "sync_durable_accounts",
    "sync_remote_requests_to_local",
    "edge_login",
    "edge_logout",
    "edge_admin_list_requests",
    "edge_admin_approve",
    "edge_admin_decline",
    "edge_renew_request",
    "upsert_remote_account",
    "insert_remote_request",
    "remote_account",
    "account_is_expired",
    "subscription_state",
    "no_end_date_message",
    "renewed_expiry",
)
_DURABLE_STORE_IMPORT_ERROR_TYPE = None
try:
    import durable_account_store as _durable_account_store
except Exception as _durable_store_exc:
    _durable_account_store = None
    _DURABLE_STORE_IMPORT_ERROR_TYPE = type(_durable_store_exc).__name__

_DURABLE_STORE_MISSING_EXPORTS = [
    _name for _name in _DURABLE_STORE_REQUIRED_EXPORTS
    if _durable_account_store is not None
    and not callable(getattr(_durable_account_store, _name, None))
]
if _durable_account_store is None or _DURABLE_STORE_MISSING_EXPORTS:
    st.error("Shoir-IE could not initialize its required account and persistence layer.")
    if _durable_account_store is None:
        st.caption(
            "The durable_account_store module failed to import "
            f"({_DURABLE_STORE_IMPORT_ERROR_TYPE or 'unknown import error'})."
        )
    else:
        st.caption(
            "The durable_account_store module is missing required functions: "
            + ", ".join(_DURABLE_STORE_MISSING_EXPORTS)
        )
    st.info(
        "This is a deployment compatibility error, not a password or account error. "
        "Open Streamlit Cloud → Manage app → Logs, confirm the deployed commit, "
        "and redeploy the complete repository revision. Account access is disabled "
        "until the required persistence functions are available."
    )
    st.stop()

for _durable_store_export in _DURABLE_STORE_REQUIRED_EXPORTS:
    globals()[_durable_store_export] = getattr(
        _durable_account_store, _durable_store_export
    )

from durable_account_store import edge_change_password, no_end_date_message, sign_in_problem, subscription_state, visitor_id

# Referral summaries are an optional extension, not a prerequisite for sign-in.
# Streamlit can briefly retain an older imported persistence module during a
# hot reload. Reuse its Edge caller when possible; otherwise fail only the
# referral panel, never the core login/account initialization.
if callable(getattr(_durable_account_store, "edge_referral_summary", None)):
    edge_referral_summary = _durable_account_store.edge_referral_summary
else:
    _durable_edge_call = getattr(_durable_account_store, "_edge_call", None)
    if callable(_durable_edge_call):
        def edge_referral_summary(username: str, token: str) -> dict:
            return _durable_edge_call(
                "referral_summary_session",
                {"username": username, "token": token},
            )
    else:
        def edge_referral_summary(username: str, token: str) -> dict:
            raise RuntimeError(
                "Referral summary is unavailable in this persistence module version."
            )

# Compatibility guard: a hosted deployment can briefly have a newer app.py than
# its supporting module during a rolling rebuild. Keep a receipt-preview import
# mismatch from taking down the entire login page; the admin UI reports an
# actionable message when signed-link support is unavailable.
try:
    from durable_account_store import edge_admin_payment_proof_url
except ImportError:
    def edge_admin_payment_proof_url(username: str, token: str, screenshot_path: str) -> dict:
        raise RuntimeError(
            "Private receipt preview is not available in this deployment version. "
            "Refresh/redeploy the app before reviewing stored payment proofs."
        )
from shoir_enterprise_layer import (
    ensure_enterprise_schema, save_twin_snapshot, load_twin_state, save_twin_scenario,
    list_twin_scenarios, twin_what_if, twin_replay, build_control_tower_health,
    record_connector_health, connector_health_frame, validate_connector_profile,
    check_rest_connector, add_collaboration_item, collaboration_frame,
    add_knowledge_document, search_knowledge, profile_data_intelligence,
    create_generic_audit_event, list_jobs, inspect_upload, security_policy,
    upsert_security_policy, record_artifact, save_report_provenance,
    build_research_paper_bundle,
)
from shoir_unified_product import render_unified_workspace, render_global_product_dock, copilot_context
from shoir_ai_client import ask_model, conversation
from shoir_application_shell import ACCOUNT_PAGES, SHELL_VERSION, open_module, render_application_shell, render_shell_surface, render_post_module_context, shell_health_snapshot
from shoir_search import find_modules
from shoir_adoption_engine import render_adoption_center
from shoir_universal_engine import render_universal_engine_surface, postflight_contract
from shoir_commercial import render_module_enrichment
from shoir_value_evidence import render_value_pulse, ensure_value_evidence_db, result_button_should_track, begin_result_timer, render_value_receipt


def choose_plan(current: object, key: str) -> str | None:
    """Ask for a base plan and, separately, the Research Pack. Return the plan label, or None without a base plan."""
    base, research_pack = plan_parts(current)
    plans = list(PLAN_LABELS)
    chosen = st.selectbox(
        "Base plan", plans, index=plans.index(base) if current else None, format_func=PLAN_LABELS.get,
        placeholder="Choose a base plan", key=f"{key}_plan",
    )
    if not current:
        st.caption("Your account names the Research Pack without a base plan. Choose the base plan to renew with.")
    add_on = st.checkbox(f"Add the Research Pack (+${RESEARCH_PACK_PRICE})", value=research_pack or not current, key=f"{key}_research")
    return plan_label(chosen, add_on) if chosen else None


def _encode_renewal_proof(uploaded_file):
    """Return a size-limited base64 receipt and allowlisted MIME type for private storage."""
    if uploaded_file is None:
        return None, None
    filename = str(getattr(uploaded_file, "name", "") or "").lower()
    suffix = os.path.splitext(filename)[1]
    mime_by_suffix = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".pdf": "application/pdf",
    }
    content_type = mime_by_suffix.get(suffix)
    if not content_type:
        raise ValueError("Payment receipts must be PNG, JPG, JPEG or PDF files.")
    content = uploaded_file.getvalue()
    if not content:
        raise ValueError("The selected payment receipt is empty.")
    if len(content) > 512 * 1024:
        raise ValueError("Payment receipts must be 512 KiB or smaller so they can be stored and reviewed reliably.")
    # The ending of a file name proves nothing. The administrator opens these files, so the content has to be what it says.
    starts = {"image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",), "application/pdf": (b"%PDF-",)}
    if not content.startswith(starts[content_type]):
        raise ValueError("This file is not a real PNG, JPG or PDF. Choose the receipt again.")
    return base64.b64encode(content).decode("ascii"), content_type


# Central result-action timer: every result-generating button starts a run clock.
# The wrapper marker lives on the Streamlit function itself, not session state,
# so it survives Streamlit reruns without disabling tracking on later runs.
if not getattr(st.button, "_shoir_value_wrapper", False):
    _shoir_original_button = getattr(st.button, "_shoir_original", st.button)
    _shoir_original_form_submit = getattr(st.form_submit_button, "_shoir_original", st.form_submit_button)

    def _shoir_tracked_button(label, *args, **kwargs):
        clicked = _shoir_original_button(label, *args, **kwargs)
        if clicked and result_button_should_track(label, kwargs.get("type", ""), form_submit=False):
            begin_result_timer(st.session_state.get("selected_module", "Default"), label)
        return clicked

    def _shoir_tracked_form_submit(label="Submit", *args, **kwargs):
        submitted = _shoir_original_form_submit(label, *args, **kwargs)
        if submitted and result_button_should_track(label, kwargs.get("type", ""), form_submit=True):
            begin_result_timer(st.session_state.get("selected_module", "Default"), label)
        return submitted

    _shoir_tracked_button._shoir_value_wrapper = True
    _shoir_tracked_button._shoir_original = _shoir_original_button
    _shoir_tracked_form_submit._shoir_value_wrapper = True
    _shoir_tracked_form_submit._shoir_original = _shoir_original_form_submit
    st.button = _shoir_tracked_button
    st.form_submit_button = _shoir_tracked_form_submit

# Value receipt hook for modules that end a render with _shoir_module_stop().
def _shoir_module_stop():
    try:
        render_value_receipt(
            st.session_state.get("selected_module", "Default"),
            st.session_state.get("current_user", "unknown"),
        )
    except Exception:
        pass

    # Several legacy module routes intentionally stop the script after their
    # native UI. Ensure these routes still receive the shared results, charts,
    # validation, and export surface that ordinary module routes render in the
    # common tail below. Shell/settings surfaces are explicitly excluded.
    active_module = str(globals().get("mod") or st.session_state.get("selected_module") or "").strip()
    allowed = globals().get("allowed_modules", [])
    try:
        can_render_results = (
            bool(active_module)
            and bool(st.session_state.get("authenticated"))
            and bool(st.session_state.get("current_user"))
            and st.session_state.get("selected_nav", "Dashboard") == "Dashboard"
            and not globals().get("_shell_surface")
            and active_module in set(map(str, allowed))
        )
    except Exception:
        can_render_results = False

    if can_render_results:
        try:
            render_universal_module_parity(active_module, phase="results")
        except Exception as exc:
            st.warning("Universal Module Studio could not render the results surface; the native module remains available.")
            with st.expander("Module parity diagnostic"):
                st.code(failure_text("Module parity", exc))
    # Shell and settings pages can stop before the module workspace exists, but
    # their account and workspace data follows the same saver.
    save_and_report(globals().get("_workspace_ribbon"))
    st.stop()
from shoir_venture_studio import render_venture_studio
import shoir_app_calculations as calc
from shoir_target_engines import analyze_mm1_queue, plan_inventory_policy, run_one_way_anova, simulate_mm1_discrete_event
from shoir_160 import init_160_platform, render_160_command_center
from shoir_enterprise_ops import (
    render_digital_twin_extension, render_control_tower_extension,
    render_connectivity_extension, render_security_extension,
    render_persistence_extension, render_collaboration_extension,
    render_reporting_extension, render_data_intelligence_extension,
    render_knowledge_extension, render_realtime_monitoring_extension,
    render_economics_extension, render_sustainability_extension,
    render_human_factors_extension, render_geospatial_extension,
    knowledge_context,
)


# =====================================================================
# Shared post-module context
# ---------------------------------------------------------------------
# Must be defined before any module-specific _shoir_module_stop() can interrupt the page.
# -----------------------------------------------------------------------------
# Native/domain modules call this cross-cutting layer after their main UI.
# Keep it defensive: optional workspace context must never crash a module.
def _render_post_module_layers(module: str) -> None:
    try:
        render_post_module_context(
            str(module),
            str(st.session_state.get("current_user", "unknown")),
            str(st.session_state.get("user_tier", "Starter Tier")),
        )
    except Exception as exc:
        st.warning(
            f"Shared module context is temporarily unavailable for {module}. "
            "The domain workspace remains active."
        )
        with st.expander("Module context diagnostic", expanded=False):
            st.code(failure_text("Module context", exc))

# =====================================================================
# PAGE CONFIGURATION & CUSTOM CSS (Professional Styling & Hover Zoom)
# =====================================================================
st.set_page_config(
    page_title="shoir",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="auto"
)

if not st.session_state.get("authenticated"):
    if st.session_state.pop("_shoir_admin_session_expired_notice", False):
        st.warning(
            "Your administrator session expired or this tab was using an older login. "
            "Sign in again in this tab before reviewing or approving requests. "
            "Pending requests have not been changed."
        )
    st.markdown("""
    <div class="hero-card shoir-live-pulse">
      <div class="kicker">Industrial Decision Platform • Engineering Intelligence</div>
      <div class="hero-title">🏭 Shoir-IE Industrial Engineering Command Center</div>
      <div class="hero-copy">Turn industrial data into defensible decisions — analyze, simulate, optimize, compare, explain, and export from one workspace.</div>
    </div>
    """, unsafe_allow_html=True)

st.markdown("""
<style>
    .main { background: linear-gradient(180deg,#f8fafc 0%,#ffffff 42%); }
    .block-container { max-width: 1500px; padding-top: 1.5rem; padding-bottom: 3rem; }
    section[data-testid="stSidebar"] { border-right: 1px solid #e2e8f0; }
    div[data-testid="stMetric"] { border: 1px solid #e2e8f0; border-radius: 14px; padding: 12px 14px; background: #fff; box-shadow: 0 6px 20px rgba(15,23,42,.05); }
    div.stButton > button, div[data-testid="stFormSubmitButton"] button { border-radius: 11px !important; min-height: 42px !important; font-weight: 700 !important; transition: .18s ease !important; }
    div.stButton > button:hover, div[data-testid="stFormSubmitButton"] button:hover { transform: translateY(-1px); box-shadow: 0 8px 18px rgba(15,23,42,.10) !important; border-color: #2563eb !important; }
    div.stButton > button[kind="primary"] { border: 0 !important; background: linear-gradient(135deg,#2563eb,#0f766e) !important; color: white !important; }
    div[data-testid="stExpander"] { border-radius: 14px; border-color: #e2e8f0; }
    .module-card { border:1px solid #dbe4f0; border-radius:16px; padding:14px 16px; background:#fff; box-shadow:0 5px 18px rgba(15,23,42,.04); margin-top:8px; }
    .result-card { border:1px solid #dbeafe; border-radius:16px; padding:15px 17px; background:linear-gradient(135deg,#f8fbff,#fff); box-shadow:0 5px 18px rgba(15,23,42,.04); }
    .hero-card { border:1px solid #dbe4f0; border-radius:20px; padding:22px 24px; background:linear-gradient(135deg,#f8fbff,#fff 58%,#f0fdfa); box-shadow:0 10px 30px rgba(15,23,42,.06); margin-bottom:18px; }
    .kicker { font-size:11px; font-weight:800; letter-spacing:.09em; text-transform:uppercase; color:#0f766e; }
    .hero-title { font-size:30px; font-weight:850; color:#0f172a; margin:3px 0; }
    .hero-copy { color:#64748b; font-size:14px; }
    .blue-metric {
        color: #0066cc !important;
        font-weight: 700;
    }
    div[data-testid="stMetricValue"] {
        color: #0066cc !important;
    }
    .api-card {
        background-color: #f8f9fa;
        border: 1px solid #e9ecef;
        padding: 20px;
        border-radius: 8px;
        margin-top: 10px;
    }
    .ticket-card {
        background: linear-gradient(135deg, #f8f9fa 0%, #e9ecef 100%);
        border: 2px solid #0066cc;
        padding: 20px;
        border-radius: 12px;
        text-align: center;
        transition: transform 0.3s ease, box-shadow 0.3s ease;
        cursor: pointer;
        margin-bottom: 15px;
    }
    .ticket-card:hover {
        transform: scale(0.96);
        box-shadow: 0 8px 20px rgba(0, 102, 204, 0.2);
    }
    .trust-banner {
        background-color: #f0f2f6;
        padding: 12px;
        border-radius: 6px;
        text-align: center;
        margin-bottom: 20px;
    }
</style>
""", unsafe_allow_html=True)

apply_shoir_design_system()
if st.session_state.get("authenticated"):
    try:
        ensure_enterprise_schema()
    except Exception:
        pass
    try:
        init_160_platform()
    except Exception:
        pass


# =====================================================================
# SQLITE ENTERPRISE DATABASE SETUP & AUTO-MIGRATION
# ---------------------------------------------------------------------
# NOTE: this file previously had THREE separate copies of the page-config
# / database-setup / login-and-register section stacked on top of each
# other (leftover from earlier edits that were never cleaned up). That
# caused several concrete bugs:
#   - st.set_page_config() was called 3 times (Streamlit only allows 1).
#   - init_db() was defined twice; the second, much simpler definition
#     silently overrode the first, so the admin account, audit_trail
#     table, and several enterprise_users columns the rest of the app
#     relies on were never actually created.
#   - The register tab was rendered twice (once via a leftover, unused
#     tab object), which is why the register/login tabs looked broken.
# This is now a single, consolidated version. No feature was removed.
# =====================================================================
def init_db():
    with sqlite3.connect("enterprise_full_workspace.db") as conn:
        cursor = conn.cursor()

        # 1. Saved Projects Table (Stores workspace / simulation states)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS saved_projects (
                name TEXT PRIMARY KEY,
                data TEXT,
                updated_at TEXT
            )
        """)

        # 2. Enterprise Users Table (Stores user profiles, roles, and tier levels)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS enterprise_users (
                username TEXT PRIMARY KEY,
                password_hash TEXT,
                role TEXT,
                tier TEXT DEFAULT 'Starter Tier',
                email TEXT,
                trial_expires TEXT,
                linkedin TEXT,
                github TEXT,
                about_me TEXT,
                affiliate_code TEXT,
                ticket_expiry TEXT
            )
        """)

        # Auto-migrate missing columns safely if updating an existing database
        migrations = [
            ("tier", "TEXT DEFAULT 'Starter Tier'"),
            ("email", "TEXT"),
            ("trial_expires", "TEXT"),
            ("linkedin", "TEXT"),
            ("github", "TEXT"),
            ("about_me", "TEXT"),
            ("affiliate_code", "TEXT"),
            ("ticket_expiry", "TEXT")
        ]
        for col, defn in migrations:
            try:
                cursor.execute(f"ALTER TABLE enterprise_users ADD COLUMN {col} {defn}")
            except sqlite3.OperationalError:
                pass

        # 3. Login Credentials Table (this is what "Sign In" actually checks)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                password TEXT,
                role TEXT,
                tier TEXT,
                email TEXT,
                created_at TEXT,
                subscription_expires_at TEXT
            )
        """)

        try:
            cursor.execute("ALTER TABLE users ADD COLUMN subscription_expires_at TEXT")
        except sqlite3.OperationalError:
            pass
        cursor.execute("""
            UPDATE users
            SET subscription_expires_at = datetime(created_at, '+30 days')
            WHERE (subscription_expires_at IS NULL OR subscription_expires_at = '')
              AND created_at IS NOT NULL
              AND LOWER(username) <> 'sho'
        """)

        # 4. License Codes Table (Stores generated tier subscription keys)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS license_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE,
                tier TEXT,
                duration_days INTEGER DEFAULT 30,
                is_used INTEGER DEFAULT 0,
                created_at TEXT
            )
        """)
        for col, defn in [("duration_days", "INTEGER DEFAULT 30"), ("is_used", "INTEGER DEFAULT 0"), ("created_at", "TEXT")]:
            try:
                cursor.execute(f"ALTER TABLE license_codes ADD COLUMN {col} {defn}")
            except sqlite3.OperationalError:
                pass

        # 5. Affiliate Referrals Table (Tracks user referral links and discounts)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS affiliate_referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer TEXT,
                referred_user TEXT,
                discount_applied INTEGER DEFAULT 1,
                timestamp TEXT
            )
        """)

        # 6. Audit Trail Table (Tracks administrative actions and security events)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS audit_trail (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                user TEXT,
                action TEXT
            )
        """)

        # 7. Pending Payment / Ticket Requests Table
        #    (this is what "Send Verification Request" on the register tab
        #    writes to, and what the Admin Panel's "Pending Payment & Ticket
        #    Requests" section reads from)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pending_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                password TEXT,
                email TEXT,
                tier TEXT,
                payment_method TEXT,
                transaction_id TEXT,
                screenshot_path TEXT,
                status TEXT,
                timestamp TEXT
            )
        """)

        try:
            cursor.execute("ALTER TABLE pending_payments ADD COLUMN request_type TEXT DEFAULT 'New'")
        except sqlite3.OperationalError:
            pass

        # Versioned consent must exist in the local fallback store too, and the
        # remote request identifier is required to approve/decline the exact
        # server-side request rather than just a matching username.
        for _column, _definition in (
            ("terms_accepted", "INTEGER NOT NULL DEFAULT 0"),
            ("terms_version", "TEXT"),
            ("privacy_policy_version", "TEXT"),
            ("refund_policy_version", "TEXT"),
            ("cookie_policy_version", "TEXT"),
            ("accepted_at", "TEXT"),
            ("remote_request_id", "INTEGER"),
            ("referral_code", "TEXT"),
        ):
            try:
                cursor.execute(f"ALTER TABLE pending_payments ADD COLUMN {_column} {_definition}")
            except sqlite3.OperationalError:
                pass

        # 8. System Settings Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS system_settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        # 9. SECURITY: Login Attempts Table - backs the rate limiter below.
        # Stored in the database (not st.session_state) so a lockout can't
        # be bypassed just by opening a new tab / incognito window.
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                success INTEGER,
                attempted_at TEXT
            )
        """)

        # 10. Profile row of the owner account 'sho'. The account service decides who signs in and which role they get.
        # No password and no address belongs here: this file is public and nothing reads them from this table.
        cursor.execute("""
            INSERT OR IGNORE INTO enterprise_users (username, role, tier, trial_expires, affiliate_code, ticket_expiry)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ("sho", "Enterprise Admin", "Enterprise Plus Tier ($399)", "2030-01-01T00:00:00", "SHR-ADMIN01",
              "2030-01-01T00:00:00"))
        cursor.execute("UPDATE enterprise_users SET role=?, tier=? WHERE LOWER(username)='sho'",
                       ("Enterprise Admin", "Enterprise Plus Tier ($399)"))

        # Rotate legacy discount-looking referral codes to neutral attribution
        # codes. This changes no payment/subscription records and promises no reward.
        cursor.execute("""
            UPDATE enterprise_users
               SET affiliate_code = 'SHR-' || upper(hex(randomblob(6)))
             WHERE affiliate_code LIKE 'AFF-%'
        """)

        conn.commit()

# =====================================================================
# SECURITY HELPERS
# =====================================================================
def hash_password(password, salt=None):
    """Salted PBKDF2-HMAC-SHA256 password hashing. Returns 'salt$hash'
    (both hex-encoded). 200,000 iterations, matching current OWASP
    guidance for PBKDF2-SHA256."""
    if salt is None:
        salt = os.urandom(16).hex()
    pwd_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${pwd_hash}"

def _sign_in_key(username):
    # Failures count for one account from one address. Counted for the account alone, anyone could lock its owner out.
    return f"{username.strip().lower()}|{visitor_id()}"

def is_login_rate_limited(username, max_attempts=5, window_minutes=10):
    """Stop guessing after too many refused passwords in a short time. The account service keeps its own limits."""
    try:
        conn = sqlite3.connect("enterprise_full_workspace.db")
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM login_attempts WHERE LOWER(username) = ? AND success = 0 AND attempted_at > datetime('now', ?)",
            (_sign_in_key(username), f"-{window_minutes} minutes")
        )
        count = cursor.fetchone()[0]
        conn.close()
        return count >= max_attempts
    except Exception:
        return False

def record_login_attempt(username, success):
    try:
        conn = sqlite3.connect("enterprise_full_workspace.db")
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO login_attempts (username, success, attempted_at) VALUES (?, ?, datetime('now'))",
            (_sign_in_key(username), 1 if success else 0)
        )
        conn.commit()
        conn.close()
    except Exception:
        pass

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,32}$")

def is_valid_username(username):
    """SECURITY: usernames get echoed back on-screen with raw HTML
    rendering allowed elsewhere in the app (e.g. the dashboard header).
    Restricting the character set at the point of registration is what
    actually closes that gap, rather than trying to catch it at every
    place the name is later displayed."""
    return bool(username) and bool(_USERNAME_RE.match(username.strip()))

_EMAIL_RE = re.compile(r"^(?=.{3,254}$)[^@\s]+@[^@\s]+\.[^@\s]+$")

def is_valid_email(email):
    return bool(email) and bool(_EMAIL_RE.match(email.strip()))

def local_account_exists(username):
    with sqlite3.connect("enterprise_full_workspace.db") as conn:
        return conn.execute(
            "SELECT 1 FROM users WHERE LOWER(username)=? LIMIT 1",
            (str(username or "").strip().lower(),)
        ).fetchone() is not None

# =====================================================================
# LEGAL CONTENT
# ---------------------------------------------------------------------
# Drafted from what this app actually does and actually collects (I
# read the registration, admin-approval, and audit-log code to write
# these - they're not generic boilerplate). Business name set to
# "Shoir-IE" as confirmed. Still worth having an actual lawyer familiar
# with Saudi law review this before launch: STC Pay as your payment
# method and your general location both point to Saudi Arabia, which
# means Saudi PDPL (Personal Data Protection Law) and the Ministry of
# Commerce's E-Commerce Law are what actually govern this, not GDPR -
# this text draws on general good practice but is not a substitute for
# that review. If "Shoir-IE" ends up being a trade name for a
# different registered legal entity (an LLC, for example), swap the
# name below for that entity's registered name.
# =====================================================================
TERMS_VERSION = "2026-10-21-beta-v1"
SUPPORT_EMAIL = "shoirtheagent@gmail.com"  # Also named in the legal notices below.
PRIVACY_POLICY_VERSION = "2026-10-21-v1"
REFUND_POLICY_VERSION = "2026-10-23-v2"
COOKIE_POLICY_VERSION = "2026-10-21-v1"

PRIVACY_POLICY_TEXT = """
**Last updated:** October 21, 2026
**Version:** 2026-10-21-v1

### Who operates Shoir-IE
Shoir-IE is the product name of an evolving industrial-engineering software platform. Contact: **shoirtheagent@gmail.com**. Before a public commercial launch, the operator must publish its full legal name, official business address and any applicable registration details.

### Personal information and workspace data
Depending on which features are used, Shoir-IE may process:
- Username and email address for account creation, support, sign-in and account recovery.
- Password submitted during registration and its salted password hash for authentication. The account service hashes the password before persistent account storage; the password is handled transiently to complete registration or sign-in.
- Selected subscription tier, transaction/reference number, payment status and optional payment evidence for manual STC Pay verification and dispute handling.
- User-uploaded spreadsheets, datasets, workbook content, analysis inputs, outputs, reports and saved workspace records to deliver the features requested.
- Optional profile details and referral code/status information.
- Security, session, audit, support and error-diagnostic events.
- AI Copilot prompts and relevant context when the AI integration is enabled and you request it.

Do not submit passwords from other services, payment-card credentials, government identifiers, sensitive personal data, confidential trade secrets, export-controlled material, or another person's information unless you are authorized to share it and the deployment has been approved for that data.

### Legal basis for processing

The lawful basis depends on the particular purpose and applicable law. Processing may be necessary to provide an account or service you request, administer a subscription, comply with a legal obligation, protect the service, or rely on consent or another lawful basis where applicable. Before commercial production, the operator must document and disclose the lawful basis for each processing purpose under Saudi law, and request consent before any processing for which consent is required. Where processing is based on consent, you may withdraw it for future processing by contacting the service, subject to applicable law; withdrawal does not make earlier lawful processing retroactively unlawful.

### Purposes and sharing
Information is used to operate accounts and subscriptions, process requested analyses, maintain requested workspace features, protect the service, respond to support requests, record referral attribution and comply with legal obligations. We do not sell personal information.

Shoir-IE uses or is designed to use third-party infrastructure, including Streamlit for hosting, Supabase for account/database/storage functions, Anthropic when AI Copilot is used, and the email provider configured for service messages. Providers process information as needed for the requested service and under their own terms and privacy practices. The exact providers and settings active in a deployment may vary. Information may also be disclosed when reasonably necessary to protect users or the service, or to comply with applicable law.

When you use AI Copilot, your prompt and relevant context may be processed by the configured AI provider. Do not include information in a prompt unless you are authorized to share it with that provider and have reviewed the provider's applicable terms and handling practices. We do not promise that third-party providers never retain prompts; consult the provider's policies and the applicable account/deployment settings.

### Hosting location and international transfers
Information is stored or processed in the regions configured by hosting, database, storage, email and AI providers. Some processing may occur outside the Kingdom of Saudi Arabia. The operator must verify the actual provider regions, contracts, transfer safeguards and applicable Saudi Personal Data Protection Law requirements before production use with regulated or sensitive data. The beta is not certified for sensitive industrial or personal data.

### Security and retention
We use controls intended to protect accounts and stored information, but the beta has not been independently security-certified and no online service can be guaranteed completely secure. Information may be retained while needed for service delivery, account lifecycle, security, payment review, legal obligations and disputes. A single end-to-end automatic deletion schedule covering every database, backup, cache, log and third-party system is not yet promised. We will review data-access, correction and deletion requests under applicable law; records may need to be retained where the law permits or requires.

### Your requests and rights
Subject to applicable law, you may request access to your personal information, a readable copy, correction or updating, and destruction where permitted once the information is no longer needed. Contact **shoirtheagent@gmail.com** and avoid including unnecessary sensitive information. We may need to verify your identity. You may also contact the competent Saudi data-protection authority where applicable.

### Changes
This notice may change as beta features and integrations evolve. We will update the version and date for material changes and seek any consent required by law. Do not use the beta as a substitute for an approved enterprise data-processing arrangement.
"""

TERMS_AND_CONDITIONS_TEXT = """
**Last updated:** October 21, 2026
**Version:** 2026-10-21-beta-v1

### 1. Beta testing — important
Shoir-IE is in **beta testing and active development**. Features, calculations, module availability, AI responses, reports, integrations, persistence and security controls may be incomplete, experimental, changed or unavailable. Errors, inaccurate outputs, interruptions, lost work or incompatible exports may occur. Improvements and corrections may be added, but no delivery date is promised. Use synthetic or non-sensitive test data unless the operator has specifically approved your deployment and data type. Keep independent backups.

### 2. Operator and contact
Shoir-IE is the product name of the service. Contact: **shoirtheagent@gmail.com**. Before a public commercial launch, the operator must publish its full legal name, official business address and applicable registration details. This beta notice is not a representation that every business-registration or e-commerce obligation has been completed.

### 3. Service and feature status
The platform provides evolving industrial-engineering, data preparation, analytics, simulation, optimization, reporting, research, collaboration and AI-assisted workflows. Availability depends on the selected plan and deployed version. A catalogue entry, demonstration, sample output or marketing example does not mean that a feature is fully verified, certified, connected to a live plant, or available in every deployment.

### 4. Accounts and acceptable use
Provide accurate registration information and protect your credentials. You are responsible for activity using your account except to the extent applicable law provides otherwise. Do not access another user's workspace or the administrator area, bypass plan restrictions, disrupt the service, upload malicious files, scrape or resell access, or use the service unlawfully. Do not use referral codes for fake accounts, self-referrals, misleading claims or unsolicited spam.

### 5. Subscription and payment
Subscription requests are manually reviewed. In the current beta, payment is made separately using the displayed STC Pay QR/payment instructions; there is no integrated card-processing checkout. A transaction reference or receipt is used for manual review. Access begins only after approval and is subject to the period shown in the account. Confirm the selected plan, total amount, subscription period and any applicable tax or fees before paying. Never send payment credentials or one-time verification codes to Shoir-IE.

### 6. Referral codes
Referral codes are currently beta attribution tools. They may record which code was submitted and whether the referred account was approved after manual payment review. **No discount, free month, commission, cash payment or other referral reward is currently offered or guaranteed.** A reward may be introduced only through separate, current, published program terms. Self-referrals, duplicate/fraudulent accounts and spam are prohibited.

### 7. User content and intellectual property
You retain rights in data and content that you own and upload. You confirm that you have the required rights, permissions and legal basis to submit it and authorize processing only as needed to provide the features you request. Do not upload content that infringes another person's copyright, trademark, database right, trade secret, privacy or other rights.

Shoir-IE's software, branding, original interface, documentation and owned content are protected by applicable intellectual-property laws and made available only under rights expressly granted by the operator. The repository's proprietary LICENSE applies to the repository code; it does not remove conditions in separately licensed third-party packages or assets. No ownership of Shoir-IE is transferred to you, and no rights to third-party material are granted beyond its own license.

### 8. Calculations, AI and decision support
Calculations, forecasts, optimization results, simulations, recommendations, generated text and reports are decision-support outputs for testing and evaluation. Inputs may be incomplete, stale, mis-mapped, incorrectly typed or based on assumptions; formulas, units, solver settings, models, AI responses or exports may be wrong. Outputs may omit constraints, fail to represent actual plant conditions or be unsuitable for your intended purpose. Demonstration values and scenario estimates are not actual customer results, verified savings, causal proof or guarantees of performance.

Independently validate source data, formulas, assumptions, units, solver status, boundary conditions and outputs with a suitably qualified professional before acting on them. Do not use Shoir-IE as the sole or real-time controller for safety-critical operations, machinery, medical decisions, legal or regulatory filings, investment decisions or other high-consequence activity. Obtain plant-specific engineering, safety, security, financial and legal review where appropriate. AI-generated material can be inaccurate or fabricated and must be checked.

### 9. Availability, changes and termination
The beta is provided on an evolving, best-efforts basis. We do not promise uninterrupted operation, error-free results, compatibility, permanent storage, a particular uptime, a specific date for improvements, or that a feature will remain available. Features may be changed, suspended or removed for testing, maintenance, security or legal reasons. Access may be suspended for abuse, security risks or unlawful use, subject to applicable law and any mandatory notice or remedy.

### 10. Disclaimers and limitation of liability
To the maximum extent permitted by applicable law, the service is provided without a promise that it will be fit for a particular purpose or produce a particular operational or financial outcome. To the extent legally permitted, Shoir-IE is not liable for indirect or consequential loss arising from use of, or inability to use, the beta. You remain responsible for decisions, independent backups, validation and obligations under your control.

**Nothing in these terms excludes or limits liability that cannot lawfully be excluded or limited, waives mandatory consumer rights, or excuses fraud, intentional misconduct or other non-waivable obligations.** No contract wording can guarantee that a claim will never be brought or decided against the operator.

### 11. Privacy and third-party services
The Privacy Policy, Refund Policy and Cookie Policy describe current intended practices. Third-party hosting, database/storage, email and AI providers may process information to deliver requested features. Review the Privacy Policy before submitting personal, confidential or regulated data.

### 12. Refunds and complaints
Refund requests are handled under the published Refund Policy and applicable law, including mandatory consumer protections. Contact **shoirtheagent@gmail.com** with the account name, payment reference and a short description of the issue. Send only the minimum information needed to locate a transaction.

### 13. Governing law and disputes
These terms are intended to be governed by the laws and regulations of the **Kingdom of Saudi Arabia**, subject to mandatory rules applying to a user or transaction and the jurisdiction of competent authorities and courts. Nothing here prevents a consumer from exercising a non-waivable statutory right.

### 14. Updates
Material changes will be reflected in a new version and date. Where required by law, renewed acceptance will be requested before a material change is applied to an existing user's service. Continued use alone does not override mandatory notice or consent requirements.
"""

REFUND_POLICY_TEXT = """
**Last updated:** October 23, 2026  
**Version:** 2026-10-23-v2

Payments are reviewed manually; STC Pay QR is a separate payment step, not an integrated card checkout. Refund requests are assessed under applicable law and mandatory consumer rights. Nothing in this policy waives rights that cannot lawfully be waived.

**Statutory rights are preserved.** Nothing in this policy limits mandatory cancellation, rescission, refund or other consumer rights under applicable Saudi law. Article 13 of the Saudi E-Commerce Law describes circumstances in which a consumer may rescind an electronic service contract within a statutory period, subject to conditions and exceptions (including rules relating to whether a service has been used or benefited from, and used software). Eligibility depends on the service and the specific circumstances. This policy is not a blanket denial of statutory rights or a guarantee that every request qualifies; Saudi-qualified counsel must confirm this wording before paid consumer access.

Contact **shoirtheagent@gmail.com** with your username, payment reference, amount, date and a short description of the issue. Do not email passwords, card details, one-time codes or unnecessary identity documents.

Requests may include:
- Duplicate payment or payment for the wrong amount.
- Payment where requested access was not activated and the issue was not resolved after contacting support.
- A material service failure, billing mistake or other circumstance in which a refund or remedy is required by law or appropriate to resolve the issue.

Where the service was correctly supplied and the law permits, a refund may not be available. Any approved refund will be handled using a reasonable method available for the original payment route; timing can depend on the payment provider and manual verification.
"""

COOKIE_POLICY_TEXT = """
**Last updated:** October 21, 2026
**Version:** 2026-10-21-v1

Shoir-IE relies on session and security mechanisms provided by the Streamlit framework, hosting and account providers to keep sessions working, protect access and deliver requested features. Providers may use additional cookies or similar technologies under their own policies.

The application source reviewed does not intentionally implement behavioral-advertising cookies. Session, authentication, security and operational logging are not the same as advertising tracking. Blocking required session mechanisms may prevent sign-in or other features from working.

If analytics, advertising or non-essential tracking is introduced, the operator must update this notice and obtain any consent required by applicable law before enabling it.
"""

# =====================================================================
# MODULE CATALOG - powers the "Explore the Modules" tab on the landing
# page. Each module is tagged with the tier it's introduced at (tiers
# are cumulative, so Mid-Tier Pro includes everything in Starter, etc).
# =====================================================================
MODULE_CATALOG = [
    # ---------------- STARTER ($29) ----------------
    {"tier": "Starter", "category": "Core Optimization", "name": "MILP Solvers",
     "when": "You need to decide which warehouses to open and which customers each one should serve, at the lowest total cost.",
     "example": "Feed in 3 candidate warehouse sites and 6 customer zones with demand and fixed costs. The solver returns the exact optimal network in seconds - e.g. \"Open WH Alpha + WH Gamma, close WH Beta, total cost $18,400/mo\" - instead of a week of manual spreadsheet trial-and-error."},
    {"tier": "Starter", "category": "Core Optimization", "name": "Inventory Playback",
     "when": "You want to see how stock levels moved over time and catch a stockout or overstock pattern before it repeats.",
     "example": "Scrub through 90 days of SKU-level inventory like a video timeline. Spot that SKU-B204 hit zero stock every third Tuesday - a reorder-point fix that's invisible in a static end-of-month report."},
    {"tier": "Starter", "category": "Core Optimization", "name": "Core IE Tools",
     "when": "You need fast, textbook-grade calculations - order quantities and OEE - without building a spreadsheet from scratch.",
     "example": "Enter annual demand of 12,000 units, ordering cost $50, holding cost $2/unit: get the Economic Order Quantity and reorder point instantly, cited against the standard IE formula."},
    {"tier": "Starter", "category": "Platform", "name": "Subscriptions",
     "when": "You need to see your own plan, tier, and ticket status at a glance.",
     "example": "Check your active tier, when your access started, and what's included - one place to confirm your account is set up correctly."},
    {"tier": "Starter", "category": "Platform", "name": "Persistence",
     "when": "You're mid-analysis and need to save your exact workspace state to come back to later, or share with a teammate.",
     "example": "Save a named project - \"Q3 Riyadh Network Redesign\" - with every warehouse, customer, and fleet setting intact, and reload it next week exactly as you left it."},
    {"tier": "Starter", "category": "Innovation & Commercialization", "name": "Venture Studio",
     "when": "You are turning an industrial engineering idea into a testable pilot and need customer discovery, hypotheses, dated evidence, value calculations and an investor-ready story in one place.",
     "example": "Create a pilot record, define the hypothesis and success measure, attach dated evidence, compare baseline and post-deployment costs, and prepare a traceable commercialization summary without treating modeled benefits as verified results."},
    {"tier": "Starter", "category": "Facilities", "name": "Facility Layout & Warehousing",
     "when": "You're planning or reorganizing a physical warehouse floor and need to test layouts before moving a single rack.",
     "example": "Compare a U-shaped flow against a straight-through flow for a 40,000 sq ft facility and see the estimated travel-distance difference before committing a crew to move shelving."},
    {"tier": "Starter", "category": "Platform", "name": "Enterprise Integration & Collaboration",
     "when": "Multiple people need to work from the same live data instead of emailing spreadsheets back and forth.",
     "example": "Your ops lead updates warehouse capacity in the morning; by the afternoon, everyone running an optimization sees the updated numbers automatically."},

    # ---------------- MID-TIER PRO ($79) adds ----------------
    {"tier": "Mid-Tier Pro", "category": "Sustainability", "name": "Carbon Accounting",
     "when": "You need a defensible carbon-footprint number for a network decision, not a guess.",
     "example": "Compare two routing plans and see \"Plan A: 4,200 kg CO2e/month vs Plan B: 3,650 kg CO2e/month\" alongside the cost difference, so sustainability and cost trade off transparently in the same decision."},
    {"tier": "Mid-Tier Pro", "category": "Digital Twin", "name": "IoT Digital Twin",
     "when": "You keep a list of sensors and want to see at a glance which readings are outside their limits.",
     "example": "Type or paste readings for five sensors with their limits, and see that the cold store is warmer than it should be. No sensor is connected to the app."},
    {"tier": "Mid-Tier Pro", "category": "Inventory", "name": "MEIO Matrix",
     "when": "You're carrying safety stock at every echelon (retail, regional DC, central warehouse) and suspect you're over-stocking somewhere.",
     "example": "Enter lead time and demand variation for 3 tiers and 16 nodes, choose a 95% service level, and get the safety stock for each node and in total. Each tier is calculated on its own."},
    {"tier": "Mid-Tier Pro", "category": "Facilities", "name": "Slotting & Gantt",
     "when": "You need to decide where each SKU lives in the warehouse, and schedule the crew to move them.",
     "example": "Reslot your top 50 fast-movers into Zone A, generate a Gantt chart for the 2-day re-slotting project, and hand pickers a floor plan that cuts average pick-path distance."},
    {"tier": "Mid-Tier Pro", "category": "Logistics", "name": "Fleet Routing",
     "when": "You want one list of your vehicles with their capacity and status, and a map of your depots and hubs.",
     "example": "Keep the status of 4 trucks up to date and see your warehouses on the map. This module does not calculate routes."},
    {"tier": "Mid-Tier Pro", "category": "Facilities", "name": "Warehouse Heatmap",
     "when": "You want to see congestion and travel-density visually, not infer it from a spreadsheet of pick times.",
     "example": "Paste a day's pick counts by aisle and rack and see which locations are picked most."},
    {"tier": "Mid-Tier Pro", "category": "Risk", "name": "Supplier Risk Matrix",
     "when": "You need to compare suppliers on more than price.",
     "example": "Rank your suppliers on unit cost, lead time, carbon and geopolitical risk with your own weights, and see how the order changes when you change a weight."},
    {"tier": "Mid-Tier Pro", "category": "Risk", "name": "Scenarios",
     "when": "You want to stress-test a plan against \"what if demand jumps 20%\" before it actually happens.",
     "example": "Score a plan and your baseline on cost, carbon, risk, service and lead time, with your own weights, and compare them side by side."},
    {"tier": "Mid-Tier Pro", "category": "Logistics", "name": "AGV Fleet Dispatcher",
     "when": "You're planning automated guided vehicles inside a facility and want to try a layout and task list first.",
     "example": "Place stations and vehicles on a grid, list the tasks and step a simple simulation. It is not connected to real vehicles and does not prevent collisions."},
    {"tier": "Mid-Tier Pro", "category": "Network Design", "name": "Geospatial Network Designer",
     "when": "You're deciding where a new facility should physically go, on a real map, not an abstract grid.",
     "example": "Drop candidate sites on an interactive map of your service region and see drive-time coverage circles update live as you move a pin."},
    {"tier": "Mid-Tier Pro", "category": "Production", "name": "Production Planning & Control (PPC)",
     "when": "You need a master production schedule that actually respects your machine capacity.",
     "example": "Enter 4 product lines and weekly demand; get a capacity-feasible production schedule that flags the exact week machine 3 would be overbooked, before it happens on the floor."},
    {"tier": "Mid-Tier Pro", "category": "Production", "name": "Production Bottleneck & Capacity Recovery Study",
     "when": "Find candidate production constraints from validated line data and quantify a transparent downtime-recovery what-if without replacing your MES or ERP.",
     "example": "Import production-event CSV rows, validate planned time, downtime, ideal cycle, total output and good output, compare line OEE, then export calculated baseline metrics and clearly labeled simulated recovery estimates with input/result hashes."},
    {"tier": "Mid-Tier Pro", "category": "Production", "name": "Lean Manufacturing & Shop Floor Operations",
     "when": "You want to find and quantify waste in a process, not just say \"it feels slow.\"",
     "example": "Map a 9-step assembly process, tag each step value-add or non-value-add, and get a value-stream summary showing 40% of cycle time is waiting - with the exact step to attack first."},
    {"tier": "Mid-Tier Pro", "category": "Quality", "name": "Quality Control, Six Sigma & Reliability",
     "when": "You need to know if a process is actually in control, and what your real defect rate is, with real statistics behind it.",
     "example": "Feed in 30 samples of a critical dimension; get back a control chart, Cpk value, and a clear verdict - \"Cpk = 1.12, process is capable but tightening tolerance by 8% would push it out of spec\" - instead of eyeballing a run chart."},
    {"tier": "Mid-Tier Pro", "category": "Finance", "name": "Engineering Economics & Finance",
     "when": "You're comparing two capital investments and need NPV/IRR/payback, not a gut call.",
     "example": "Compare buying a $180,000 automated conveyor vs. staying manual: get NPV, IRR, and payback period side by side, so the capex request to leadership comes with numbers, not just a recommendation."},

    # ---------------- ENTERPRISE ($199) adds ----------------
    {"tier": "Starter", "category": "AI & Automation", "name": "AI Copilot",
     "when": "You want a plain-language engineering assistant that works inside the tools included in your package.",
     "example": "Ask Shoir-IE to clean a workbook, explain an IE method, inspect your available data, or run a Starter-tier action; package-gated tools remain locked."},
    {"tier": "Enterprise", "category": "Platform", "name": "FastAPI Gateway",
     "when": "You're connecting your own API and want a correct request to start from.",
     "example": "Fill in the address and the inputs of an endpoint and copy the finished curl command. The app sends no request itself."},
    {"tier": "Enterprise", "category": "Risk & Simulation", "name": "Monte Carlo Sim",
     "when": "You want a realistic RANGE of outcomes, not one single point estimate, because real demand is never exactly the forecast.",
     "example": "Run 10,000 simulated demand scenarios against your safety stock policy and get \"92% chance of no stockout\" instead of a single misleadingly-precise number."},
    {"tier": "Enterprise", "category": "Risk & Simulation", "name": "Sensitivity Analysis",
     "when": "You need to know which input actually moves your result, before you spend a week collecting better data for the wrong variable.",
     "example": "Vary fuel cost, demand, and labor rate one at a time against your network cost model; find out demand swings your total cost 3x more than fuel does, so that's where forecasting effort should go."},
    {"tier": "Enterprise", "category": "AI & Automation", "name": "Webhook Alerts",
     "when": "You want a ready-made alert message for Slack, Teams or another webhook.",
     "example": "Choose \"Stockout Risk Breached\", add the details and copy the JSON body into your own tool. The app does not send alerts."},
    {"tier": "Enterprise", "category": "AI & Automation", "name": "Agentic Workflows",
     "when": "You have a multi-step process (check inventory → flag shortfall → draft purchase order) you want written down before you automate it.",
     "example": "Write a 3-step workflow with the module and the approver for each step, and export it. The app does not run the steps for you."},
    {"tier": "Enterprise", "category": "Operations", "name": "Control Tower",
     "when": "You're managing multiple sites/projects and need one screen that shows everything at once, not five browser tabs.",
     "example": "See warehouse status, fleet status, and active alerts across your whole network on a single dashboard, so a problem in any one location is visible immediately, not discovered a day later."},
    {"tier": "Enterprise", "category": "Trust & Security", "name": "Cryptographic Ledger",
     "when": "You need to notice when a record in a list was changed after it was written.",
     "example": "Every entry gets a cryptographic hash chained to the one before it - if someone edits a past record, the hashes no longer match and the page shows which record. Keep a copy of the last hash elsewhere."},
    {"tier": "Enterprise", "category": "Operations", "name": "Predictive Maintenance Hub",
     "when": "You'd rather fix equipment before it breaks than after.",
     "example": "Enter vibration readings from your inspection rounds and see how many days remain until the trend line reaches your alarm limit."},
    {"tier": "Enterprise", "category": "Human Factors", "name": "Human Factors & Ergonomics (NIOSH)",
     "when": "You need to know if a manual lifting task is actually safe, using the real NIOSH lifting equation, not a guess.",
     "example": "Enter the load weight, lift height, and frequency for a packing station; get the NIOSH Recommended Weight Limit and Lifting Index back, flagging exactly which tasks need redesign before an injury does it for you."},
    {"tier": "Enterprise", "category": "Digital Twin", "name": "Digital Twin & Discrete-Event Simulation",
     "when": "You want to test a process change (add a second packing line, change shift patterns) without touching the real floor.",
     "example": "Simulate 30 days of operation with a second packing line added; see the throughput and bottleneck shift in the model before spending money on the real one."},
    {"tier": "Enterprise", "category": "Sustainability", "name": "Green IE & Sustainability",
     "when": "You need sustainability metrics built into engineering decisions, not bolted on as an afterthought report.",
     "example": "Compare two process redesigns on energy use and waste generation alongside cost and cycle time, in the same view - so sustainability is a design input, not a separate audit."},

    # ---------------- RESEARCH PACK ($30 add-on) adds ----------------
    {"tier": "Research Pack", "category": "Research AI", "name": "Research AI",
     "when": "You need a research-focused assistant for protocols, hypotheses, statistical planning, reproducibility, manuscript structure and peer-review preparation.",
     "example": "Ask Research AI to inspect your study design, identify the appropriate analysis plan, review reproducibility risks, and structure reviewer-facing evidence without inventing results or citations."},
    {"tier": "Research Pack", "category": "Research & Experimentation", "name": "Evidence Degradation & Decision-Readiness Lab",
     "when": "You need to test how incomplete, stale, conflicting or uncertain evidence changes an industrial decision under operational stress.",
     "example": "Vary evidence completeness, freshness, conflicts, uncertainty and demand shocks; compare decision regret and identify the evidence conditions where a policy becomes unreliable."},
    {"tier": "Research Pack", "category": "Research Authoring", "name": "Statistical Hypothesis Testing",
     "when": "You're writing a paper and need a properly-run t-test, ANOVA, or chi-square test with the actual statistics, not a claimed result.",
     "example": "Test whether your new layout's cycle times are significantly faster than the baseline: get the test statistic, p-value, and a plain-language verdict - \"p = 0.031, reject H0 at α = 0.05\" - ready to cite."},
    {"tier": "Research Pack", "category": "Research Authoring", "name": "LaTeX Document Formatter",
     "when": "You need your results in proper academic paper formatting without fighting LaTeX syntax by hand.",
     "example": "Drop in your results and figures; get back a formatted LaTeX document structured for journal or conference submission, sections and equation numbering included."},
    {"tier": "Research Pack", "category": "Research Authoring", "name": "Literature & Citation Matrix",
     "when": "You're managing citations across a literature review and need to see how sources relate to each other.",
     "example": "Build a matrix of 40 papers against the themes they cover, so a gap in the literature - a theme nobody's addressed - becomes visible at a glance instead of buried in 40 separate PDFs."},
    {"tier": "Research Pack", "category": "Research Authoring", "name": "Advanced Regression Analysis",
     "when": "A simple linear fit isn't good enough and you need multivariate, polynomial, or robust regression with real diagnostics.",
     "example": "Regress cycle time against 5 process variables at once; get coefficients, R², and residual diagnostics that tell you whether the model is actually trustworthy, not just a fitted line."},
    {"tier": "Research Pack", "category": "Research Authoring", "name": "Live Reproducible Paper Canvas",
     "when": "You want a figure that you can rebuild from its inputs instead of a chart you can no longer trace.",
     "example": "Change the demand or holding cost of one inventory model, watch the chart update, and export the data, the inputs and the file's SHA-256 hash."},
    {"tier": "Research Pack", "category": "Paper-to-Simulation Pipeline", "name": "Paper-to-Simulation Auto-Engine",
     "when": "You have an inventory paper and want to run its reorder-point model with your own numbers.",
     "example": "Type in the demand, lead time and costs from the paper; get the order quantity, safety stock and reorder point, a 60-day simulation and a script. The app does not read the paper for you."},
    {"tier": "Research Pack", "category": "Paper-to-Simulation Pipeline", "name": "Automated Theory-to-Code Formalizer",
     "when": "You have a cost model and want it in a modeling language without typing the syntax.",
     "example": "Fill in items, costs, limits and the required total, and get the model as PuLP, Pyomo, Gurobi, OR-Tools, CVXPY, JuMP or AMPL code and as LaTeX."},
    {"tier": "Research Pack", "category": "Paper-to-Simulation Pipeline", "name": "Automated Code-to-Formal-Proof Verifier",
     "when": "You want a quick overview of a function's branches, loops and checks before you review it.",
     "example": "Paste a function and see which conditions it asserts and where. The app does not prove that the conditions hold."},
    {"tier": "Research Pack", "category": "Paper-to-Simulation Pipeline", "name": "Adversarially Stressed Synthetic Industrial Twins",
     "when": "You want to test a method on deliberately harsh simulated data before you have real data.",
     "example": "Generate 60 periods of demand and stock with a port closure and panic buying in the periods you choose, and download the data with its settings and seed."},
    {"tier": "Research Pack", "category": "Peer Review & Stress-Testing", "name": "Adversarial AI Peer-Review Swarm",
     "when": "You want to be ready for the questions that referees often ask.",
     "example": "Work through ten questions on method, statistics, practice and reproducibility, write your answers and export a draft response. No AI reads your paper here."},
    {"tier": "Research Pack", "category": "Peer Review & Stress-Testing", "name": "Adversarial Chaos & Shock Injector",
     "when": "You want to know how a stock policy copes with a disruption, not just with normal demand.",
     "example": "Add an 80% demand spike and a supplier outage in the periods you choose, and compare the share of demand met with the same run without them."},
    {"tier": "Research Pack", "category": "Peer Review & Stress-Testing", "name": "Autonomous Parametric Surrogate Swarm",
     "when": "You have results for several policies and need to know which are worth keeping.",
     "example": "Enter the cost and risk of six policies and see which ones are beaten on both by another policy."},
    {"tier": "Research Pack", "category": "Advanced Computation Infrastructure", "name": "Real-Time Quantum-Classical Hybrid Optimization Router",
     "when": "You're exploring quantum optimization and need a small problem in QUBO form with a known answer.",
     "example": "Enter a 3 x 3 job and machine cost table, download its QUBO matrix and compare your provider's result with the exact answer. No quantum computer is connected."},
    {"tier": "Research Pack", "category": "Advanced Computation Infrastructure", "name": "Decentralized Cryptographic Reproducibility Vault",
     "when": "You want readers to be able to check that they have the same files as you.",
     "example": "Upload your data and code, get a list of SHA-256 hashes and a small script, and share them with the paper. The script reports any file that has changed."},
    {"tier": "Research Pack", "category": "Advanced Computation Infrastructure", "name": "🔌 Edge-Connected IoT Digital Twin Bridge",
     "when": "You're planning to connect sensors to a model and need the tags, limits and alarm rules written down.",
     "example": "List the gateway, sensor tags and rules, check readings that you type in, and export the plan. The app does not connect to a gateway."},
    {"tier": "Research Pack", "category": "Advanced Computation Infrastructure", "name": "🔌 Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)",
     "when": "You suspect a problem in one field has the same mathematics as a problem in another and want to write that down.",
     "example": "Record the analogy, the matching parts and the evidence for it, and export a draft paper outline with a starter script. The app does not search for or prove analogies."},
    {"tier": "Research Pack", "category": "Advanced Computation Infrastructure", "name": "🔄 Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)",
     "when": "You have predictions from a model and measurements to test them against.",
     "example": "Enter each prediction, the measured value and a tolerance, and see which predictions the data contradicts."},
    {"tier": "Research Pack", "category": "Advanced Computation Infrastructure", "name": "Autonomous Cognitive Operations & Zero-Knowledge Mesh (ACO-ZKMS)",
     "when": "Two plants could exchange a by-product and need a fair price.",
     "example": "Enter the supplier's disposal cost, the buyer's cost of new material and the moving cost, and get the price that splits the gain equally. Costs are visible to whoever uses the page."},
    {"tier": "Research Pack", "category": "Advanced Computation Infrastructure", "name": "⚡ ACO-ZKMS Master Engine",
     "when": "You want the by-product exchange study under its short name.",
     "example": "Opens the same page as ACO-ZKMS: a list of plants and by-products, and a price that shares the gain between two of them."},
]

TIER_BENEFITS = {
    "Starter": {
        "pitch": "The core toolkit: network design with an optimisation solver, order quantities and OEE.",
        "gain": "Replaces the spreadsheet you would otherwise build for these calculations. Each result shows its inputs and method.",
    },
    "Mid-Tier Pro": {
        "pitch": "Adds day-to-day operations: scheduling, quality, inventory across several sites, warehouse and finance tools.",
        "gain": "One workspace for these studies, so data entered once can be used in several tools.",
    },
    "Professional": {
        "pitch": "Adds deeper production, quality, workforce, sustainability and scenario workflows.",
        "gain": "Use the module catalogue to check each capability before you plan a workflow.",
    },
    "Enterprise": {
        "pitch": "Adds simulation, workflow steps with approvals, connectors and the engineering copilot.",
        "gain": "For teams that share studies and records in one account. Connectors need your own systems and credentials.",
    },
    "Enterprise Plus": {
        "pitch": "Adds the advanced copilot, digital-twin and governance modules.",
        "gain": "Some integrations need configuration before they work. The module catalogue says which.",
    },
    "Research Pack": {
        "pitch": "Research tools added to your base plan: statistics, reproducibility records, adversarial review and paper-to-simulation.",
        "gain": "Helps you prepare a study that a reviewer can check. It does not replace peer review.",
    },
}
for _plan, _benefit_text in TIER_BENEFITS.items():
    _benefit_text["price"] = f"+${RESEARCH_PACK_PRICE} add-on" if _plan == RESEARCH_PACK else f"${PLAN_PRICES[_plan]}"

for _platform_module in PLATFORM_CATALOG:
    if not any(x.get("name") == _platform_module["name"] for x in MODULE_CATALOG):
        MODULE_CATALOG.append(_platform_module)

# Unified Industrial Operating System — shared decision-intelligence workspace.
_IOS_CATALOG_ENTRY = {"tier":"Enterprise","category":"Platform","name":"Industrial Operating System","when":"You want one governed workspace connecting KPIs, methods, scenarios, process intelligence, model health, improvement and decision verification.","example":"Use one shared platform layer to compare scenarios, discover process bottlenecks, monitor drift, verify decisions and export auditable results."}
if not any(x.get("name") == _IOS_CATALOG_ENTRY["name"] for x in MODULE_CATALOG):
    MODULE_CATALOG.append(_IOS_CATALOG_ENTRY)

# Venture Studio — durable customer / pilot / evidence / ROI / investor layer.
_VENTURE_CATALOG_ENTRY = {
    "tier": "Starter",
    "category": "Platform",
    "name": "Venture Studio",
    "when": "You are validating Shoir-IE with customers, running pilots, measuring value, or preparing an incubator / investment evidence package.",
    "example": "Capture a customer problem, baseline, pilot stages, hypothesis, evidence, customer-specific ROI, traction, market claims, controlled investor artifacts and a gated case study in one durable workspace.",
}
if not any(x.get("name") == _VENTURE_CATALOG_ENTRY["name"] for x in MODULE_CATALOG):
    MODULE_CATALOG.append(_VENTURE_CATALOG_ENTRY)

# =====================================================================
# COPILOT
# ---------------------------------------------------------------------
# This used to be two separate, hardcoded keyword-matchers (one of them
# duplicated and leaking onto every page regardless of tier - see the
# fix note further down where that duplicate was removed). Neither was
# a real AI, and one fallback response flatly claimed "safety stock
# levels are optimal, no stockouts detected" even when it hadn't
# actually checked anything - a fabricated status claim.
#
# This version:
#   1. Tries a real language model first, IF you've added an API key.
#      The call and its limits are in shoir_ai_client.py. To turn this on: add
#      `anthropic` to requirements.txt and set `api_key` in the [anthropic]
#      section of the app's secrets.
#      That's a real per-request cost billed to your account, so it's
#      opt-in, not switched on for you automatically.
#   2. Without a key, it falls back to real commands grounded in your
#      actual session/database data, and says so honestly when it
#      doesn't have something to check, instead of inventing an answer.
# =====================================================================
def get_copilot_response(prompt, history):
    # Package policy is evaluated before any model call or executable fallback.
    from shoir_tier_capabilities import copilot_capabilities, copilot_gate
    current_tier = normalize_tier(st.session_state.get("user_tier", "Starter Tier"))
    allowed = globals().get("allowed_modules", [])
    capabilities = copilot_capabilities(current_tier, allowed)
    gate = copilot_gate(prompt, current_tier)
    if gate:
        return gate["message"]

    system_prompt = (
        "You are the Shoir-IE Copilot, embedded in an industrial engineering and "
        "operations research platform covering MILP/optimization, inventory, supply chain, APS/MES, "
        "facility layout, quality/reliability, simulation, digital twins, sustainability, economics, "
        "workforce, KPI Studio, engineering methods/equations, scenario versioning, process mining, "
        "drift monitoring, decision verification, DMAIC/A3, templates, platform diagnostics and ShadowShift — Micro-Loss & Recovery Intelligence. "
        "Use ShadowShift for recording interruption and recovery separately, comparing observed loss patterns, ranking evidence gaps, registering small experiments and exporting traceable study snapshots. Clearly separate measured observations from projected shift or annual exposure and scenario-only stress; never present estimates as verified savings or a hypothesis as causal proof. "
        "Use the shared Platform Excellence layer as part of your operating context. " + copilot_context() + ""  
        "Recommend the most relevant existing module or workflow from the live platform catalog. "
        "Prefer validation, explainability, scenario analysis and auditable exports before action. "
        "Be concise and concrete. You may explain general concepts across industrial engineering, but you "
        "have no tools in this chat: you cannot run, open or change anything, so never say that you did. Only recommend "
        "workflows available to the current package. Current package: " + capabilities["tier"] + ". Package-available modules: " +
        ", ".join(capabilities["modules"]) + ". Research AI is enabled only when can_research is true. "
        "Never invent numbers, connectivity, model results, citations or data you don't have."
    )
    answer = ask_model(system_prompt, conversation(history, prompt))
    if answer.text:
        return answer.text
    if answer.problem:
        return f"{answer.problem} This is the built-in reply:\n\n{_built_in_copilot_reply(prompt, capabilities)}"
    return _built_in_copilot_reply(prompt, capabilities)


def _built_in_copilot_reply(prompt, capabilities):
    """Answer from the data in this session, or say that there is no answer."""
    p = prompt.lower().strip()

    # Give ShadowShift useful guidance even when no hosted language model is configured.
    # Use the already tier-filtered module list so the fallback cannot imply unlocked access.
    _shadowshift_terms = ("shadowshift", "micro-loss", "micro loss", "interruption recovery", "recovery burden")
    if any(_term in p for _term in _shadowshift_terms):
        _shadowshift_name = "ShadowShift — Micro-Loss & Recovery Intelligence"
        if _shadowshift_name not in capabilities["modules"]:
            return (
                f"🔒 **{_shadowshift_name}** requires the **Enterprise** tier "
                "(also included in Enterprise Plus). Your current package is "
                f"**{capabilities['tier']}**. I can still help you design an observation protocol, "
                "but opening the module requires an eligible tier."
            )
        return (
            f"**{_shadowshift_name}** is the Shoir-IE workspace for investigating recurring small "
            "interruptions and the time needed to recover to stable work.\n\n"
            "**Recommended starting sequence**\n"
            "1. Open ShadowShift and start an observation or review its clearly labelled demo data.\n"
            "2. Record each event, affected station, people involved, suspected cause and evidence strength.\n"
            "3. Compare interruption time with recovery time, then review the ranked next observations.\n"
            "4. Register a small test with a hypothesis, prediction and outcome, and export the study record.\n\n"
            "**Evidence boundary:** keep observed burden, modelled shift/annual exposure and scenario-only stress separate. "
            "An estimate is not verified savings, and a ranked hypothesis is not proof of causation. "
            "This module is available on Enterprise and Enterprise Plus."
        )

    if any(w in p for w in ["hello", "hi", "hey", "what's up", "whats up"]):
        return (f"Hello {st.session_state.get('current_user', 'there')}! I can run the MILP optimizer, "
                f"report your real warehouse/customer/fleet/inventory data, or point you to the right "
                f"module. What do you need?")

    if "optimize" in p or "milp" in p:
        try:
            customers_tuple = tuple(tuple(sorted(d.items())) for d in st.session_state.customers_list)
            warehouses_tuple = tuple(tuple(sorted(w.items())) for w in st.session_state.warehouses_list)
            status, cost_val, carbon_val, _ = solve_network_for_copilot(customers_tuple, warehouses_tuple, 0.5, 0.3)
            return (f"Ran the MILP network optimizer on your current data. Status: **{status}**. "
                    f"Total cost of the plan: **${cost_val:,.2f}**, carbon: **{round(carbon_val):,} kg CO2e**, "
                    f"at $1.25 and 0.22 kg CO2e per unit-km with weights 0.5 for cost and 0.3 for carbon. "
                    f"Open the MILP Solvers module to change these and see the full breakdown.")
        except Exception as e:
            return f"I tried to run the optimizer but it failed: {e}. Check your data in the MILP Solvers module."

    if "forecast" in p or "predict demand" in p:
        wb=st.session_state.get("copilot_workbook",{})
        if wb:
            try:
                sheet=next(iter(wb)); df=wb[sheet]
                date_col=next((x for x in df.columns if "date" in str(x).lower()),None)
                target_col=next((x for x in df.columns if any(k in str(x).lower() for k in ["demand","sales","qty","quantity"])),None)
                if date_col and target_col:
                    ext=[x for x in df.columns if x not in [date_col,target_col] and pd.api.types.is_numeric_dtype(df[x])]
                    forecast,metrics=ml_demand_forecast(df,date_col,target_col,ext[:5],12)
                    return ("I ran the demand-forecast engine on the first uploaded workbook sheet. "
                            f"Model R²: **{metrics['R2']:.3f}**, MAE: **{metrics['MAE']:.2f}**. "
                            "Open Advanced ML Demand Forecasting for the full forecast, uncertainty band and exports.")
                return "I found the workbook, but could not safely identify both a date column and demand/sales quantity column. Map them explicitly in Advanced ML Demand Forecasting."
            except Exception as e:
                return f"I found the workbook but the forecast could not be completed: {plain_reason(e)}."
        return "Upload the demand workbook first. Then I can run the grounded forecasting workflow."
    
    if "safety stock" in p or ("inventory" in p and "stock" in p):
        try:
            sized = st.session_state.get("meio_safety_stock")
            if sized:
                stock_df = sized["rows"][["Supply Chain Echelon", "Nodes Count", "Safety Stock / Node"]].round(1)
                return (f"Your last MEIO Matrix run, at a {sized['service_level']:.1f}% service level:\n\n"
                        + stock_df.to_markdown(index=False))
            return ("I checked - there's no inventory data yet, so I genuinely don't have a safety-stock "
                    "number to give you rather than guess one. Add records via a supply chain module, "
                    "or use the MEIO Matrix module to calculate optimal levels from scratch.")
        except Exception:
            return ("I don't have a live inventory table to check yet. Rather than guess a status, "
                    "I'll say so directly - try the MEIO Matrix module to calculate safety stock levels.")

    if "warehouse" in p or "facilit" in p:
        wh = st.session_state.get("warehouses_list", [])
        names = ", ".join(w["name"] for w in wh) if wh else "none configured"
        return (f"You have **{len(wh)} warehouse(s)** in this session: {names}. Edit them in Facility "
                f"Layout & Warehousing, or use MILP Solvers to find the optimal set to keep open.")

    if "customer" in p or "demand" in p:
        cu = st.session_state.get("customers_list", [])
        total_demand = sum(c.get("Demand", 0) for c in cu)
        return (f"**{len(cu)} customer node(s)** loaded, total demand **{total_demand:,} units**. "
                f"Edit these in MILP Solvers, or run Scenarios to stress-test against a demand surge.")

    if "fleet" in p or "truck" in p or "vehicle" in p:
        fl = st.session_state.get("fleet_list", [])
        return (f"**{len(fl)} vehicle(s)** in your fleet list. Use Fleet Routing to keep their status, "
                f"or AGV Fleet Dispatcher for automated in-facility vehicles.")

    if "tier" in p or "account" in p or "subscription" in p:
        return (f"You're signed in as **{st.session_state.get('current_user', 'unknown')}**, on the "
                f"**{st.session_state.get('user_tier', 'unknown')}** tier. Check the Subscriptions "
                f"module for full details.")

    if any(w in p for w in ["help", "what can you", "what do you do", "modules"]):
        example_names = ", ".join(m["name"] for m in MODULE_CATALOG[:6])
        return (f"I can run the MILP optimizer, report your real warehouse/customer/fleet/inventory "
                f"data, or point you to a module - for example {example_names}, and "
                f"{len(MODULE_CATALOG) - 6} more. See the 'Explore the Modules' tab on the login page "
                f"for the full catalog with examples for every one.")

    return (f"I'm not connected to a full language model right now, so I match real commands rather "
            f"than reason freely - I don't have a grounded answer for '{prompt}'. Try: optimize the "
            f"network, check safety stocks, list warehouses/customers/fleet, or check your tier. "
            f"Connect a real model (see the comment above this function) and I'll be able to answer "
            f"anything, not just these.")

def send_tier_email(receiver_email, username, tier_code, tier_name):
    """Sends the approved subscription tier code to the user's email."""
    try:
        msg = EmailMessage()
        msg.set_content(
            f"Hello {username},\n\n"
            f"Your payment has been manually verified by the administrator.\n"
            f"You have been successfully enrolled in the **{tier_name}**.\n\n"
            f"Your account is active. Sign in to Shoir-IE with your username and password.\n\n"
            f"Approval reference: {tier_code} (keep it for support questions; you do not need to enter it anywhere)\n\n"
            f"Best regards,\nShoir-IE"
        )
        msg["Subject"] = f"Your Shoir-IE subscription is active ({tier_name})"
        msg["From"] = st.secrets["email"]["sender_email"]
        msg["To"] = receiver_email

        server = smtplib.SMTP_SSL("smtp.gmail.com", 465)
        server.login(st.secrets["email"]["sender_email"], st.secrets["email"]["app_password"])
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        st.error(f"Error sending tier code email: {e}")
        return False

def _editable_table(sample, key, **options):
    """Table the user can type over. It starts as `sample`; edits survive leaving the page.

    Streamlit drops a data editor's edits when the page is not shown, so the edited table is kept
    under its own key and becomes the starting table on the next visit.
    """
    editor_key, table_key, base_key = f"{key}_editor", f"{key}_table", f"_{key}_base"
    if editor_key not in st.session_state or base_key not in st.session_state:
        saved = st.session_state.get(table_key)
        same_columns = isinstance(saved, pd.DataFrame) and list(saved.columns) == list(sample.columns)
        st.session_state[base_key] = saved if same_columns else sample
    options = {"num_rows": "dynamic", "use_container_width": True, "hide_index": True, **options}
    edited = st.data_editor(st.session_state[base_key], key=editor_key, **options)
    st.session_state[table_key] = edited
    return edited


def _render_shock_simulation(key, sample_shocks):
    """Stock with and without the shocks in an editable table, on the same simulated demand."""
    st.markdown("**Shocks** (starts with sample data). A change of 80 in demand means 80% more, and -100 in supply means nothing arrives.")
    shocks = _editable_table(
        pd.DataFrame(sample_shocks, columns=["Shock", "First period", "Last period", "Demand change (%)", "Supply change (%)"]), f"{key}_shocks",
    )
    left, middle, right = st.columns(3)
    with left:
        periods = st.number_input("Periods", 10, 1000, 60, key=f"{key}_periods")
        shape = st.selectbox("Demand Distribution", calc.DEMAND_SHAPES, key=f"{key}_shape")
        seed = st.number_input("Random Seed", 0, 999999, 42, key=f"{key}_seed", help="The same seed and inputs give the same run.")
    with middle:
        mean = st.number_input("Mean Demand per Period", 1.0, value=120.0, step=5.0, key=f"{key}_mean")
        sd = st.number_input("Demand Standard Deviation", 0.0, value=18.0, step=1.0, key=f"{key}_sd", help="Not used for Poisson demand.")
    with right:
        stock = st.number_input("Starting Stock", 0.0, value=500.0, step=50.0, key=f"{key}_stock")
        supply = st.number_input("Supply Arriving per Period", 0.0, value=125.0, step=5.0, key=f"{key}_supply")
    settings = {"periods": periods, "shape": shape, "mean_demand": mean, "sd_demand": sd, "starting_stock": stock, "supply_per_period": supply, "seed": seed}
    try:
        run = calc.simulate_shocks(shocks=shocks.to_dict("records"), **settings)
    except ValueError as exc:
        st.error(str(exc))
        return
    served, served_shocked = (100 * (1 - run[f"Unmet demand{end}"].sum() / run[f"Demand{end}"].sum()) if run[f"Demand{end}"].sum() else 100.0 for end in ("", " with shocks"))
    short, short_shocked = (int((run[f"Unmet demand{end}"] > 0).sum()) for end in ("", " with shocks"))
    m1, m2, m3 = st.columns(3)
    m1.metric("Demand Met with Shocks", f"{served_shocked:.1f}%", delta=f"{served:.1f}% without shocks", delta_color="off")
    m2.metric("Periods with a Shortage", f"{short_shocked} of {periods}", delta=f"{short} without shocks", delta_color="off")
    m3.metric("Lowest Stock with Shocks", f"{run['Stock with shocks'].min():,.0f}", delta=f"{run['Stock'].min():,.0f} without shocks", delta_color="off")
    st.line_chart(run.set_index("Period")[["Stock", "Stock with shocks"]])
    st.caption(
        "One simulated run, not a forecast. Supply arrives before demand in each period, unmet demand is lost, and overlapping shocks multiply. "
        "The data is generated from your settings and contains no real records, so no privacy protection is applied or claimed."
    )
    with st.expander("View the simulated periods"):
        st.dataframe(run, use_container_width=True, hide_index=True)
    st.download_button(
        "📥 Download Simulated Data and Settings (.zip)",
        _zip_bundle({"simulated_periods.csv": safe_csv(run, index=False), "settings.json": json.dumps({**settings, "shocks": shocks.to_dict("records"), "note": "Simulated data"}, indent=2, default=str)}),
        f"{key}_simulation.zip", "application/zip", use_container_width=True, key=f"{key}_export_btn",
    )


def _zip_bundle(files):
    """Zip archive as bytes from {file name: text or bytes}."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def log_audit(user, action):
    """Records an entry in the security audit trail.

    This was called from many places throughout the app (logout, profile
    save, feedback submit, and most module actions) but was never actually
    defined anywhere in the file, which crashed the app with a NameError
    every time one of those actions ran. It's defined here now.
    """
    try:
        conn = sqlite3.connect("enterprise_full_workspace.db")
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS audit_trail (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                user TEXT,
                action TEXT
            )
        """)
        cursor.execute(
            "INSERT INTO audit_trail (timestamp, user, action) VALUES (datetime('now'), ?, ?)",
            (user, action)
        )
        conn.commit()
        conn.close()
    except Exception:
        pass

init_db()

# Managed PostgreSQL/Supabase is the durable account authority when configured.
# Existing local-only accounts are migrated only when absent remotely, then
# durable accounts and pending requests are hydrated back into SQLite.
try:
    _durable_accounts_ready = sync_durable_accounts()
    if _durable_accounts_ready:
        sync_remote_requests_to_local()
except Exception:
    _durable_accounts_ready = False


# =====================================================================
# SESSION STATE INITIALIZATION
# =====================================================================
if "warehouses_list" not in st.session_state:
    st.session_state.warehouses_list = [
        {"name": "WH Alpha (North)", "lat": 24.7800, "lon": 46.6900, "capacity": 12000, "fixed_cost": 4500, "color": "blue"},
        {"name": "WH Beta (South)", "lat": 24.6800, "lon": 46.5900, "capacity": 9500, "fixed_cost": 3800, "color": "blue"},
        {"name": "WH Gamma (East)", "lat": 24.7200, "lon": 46.7800, "capacity": 25000, "fixed_cost": 7200, "color": "blue"}
    ]

if "customers_list" not in st.session_state:
    st.session_state.customers_list = [
        {"Customer": "Olaya Hub", "Demand": 150, "lat": 24.7100, "lon": 46.6800, "color": "green"},
        {"Customer": "Malaz Center", "Demand": 200, "lat": 24.6700, "lon": 46.7200, "color": "green"},
        {"Customer": "Diriyah Outpost", "Demand": 120, "lat": 24.7400, "lon": 46.5700, "color": "green"},
        {"Customer": "Yasmin Node", "Demand": 180, "lat": 24.7900, "lon": 46.6200, "color": "green"},
        {"Customer": "Rawdah Depot", "Demand": 90, "lat": 24.7000, "lon": 46.7500, "color": "green"},
        {"Customer": "Nakhil Retail", "Demand": 130, "lat": 24.7300, "lon": 46.6500, "color": "green"}
    ]

if "fleet_list" not in st.session_state:
    st.session_state.fleet_list = [
        {"id": "TRK-101", "capacity": 290, "type": "Heavy Freight", "status": "Dispatched", "driver": "Ahmed S."},
        {"id": "TRK-102", "capacity": 400, "type": "Medium Delivery", "status": "Dispatched", "driver": "Fahad M."},
        {"id": "VAN-201", "capacity": 150, "type": "Electric Van", "status": "Idle", "driver": "Salem K."},
        {"id": "TRK-103", "capacity": 500, "type": "Heavy Freight", "status": "Maintenance", "driver": "Tariq Z."}
    ]

if "landmarks_list" not in st.session_state:
    st.session_state.landmarks_list = [
        {"name": "Riyadh Logistics Park", "lat": 24.7500, "lon": 46.7000, "type": "Hub"},
        {"name": "King Khalid Port Terminal", "lat": 24.6900, "lon": 46.6100, "type": "Port Depot"}
    ]

if "meio_data" not in st.session_state:
    # Sample data. The MEIO Matrix page says so next to the table.
    st.session_state.meio_data = [
        {"Supply Chain Echelon": "Tier 3: Local Retail Hubs", "Nodes Count": 12, "Echelon Lead Time (wks)": 1.0, "Weekly Demand SD / Node": 30.0},
        {"Supply Chain Echelon": "Tier 2: Regional DCs", "Nodes Count": 3, "Echelon Lead Time (wks)": 3.0, "Weekly Demand SD / Node": 90.0},
        {"Supply Chain Echelon": "Tier 1: Central Warehouse", "Nodes Count": 1, "Echelon Lead Time (wks)": 6.0, "Weekly Demand SD / Node": 220.0}
    ]

if "copilot_messages" not in st.session_state:
    st.session_state.copilot_messages = [
        {"role": "assistant", "content": "Hello! I am the Shoir-IE Copilot. I can run the network optimizer on your data, read your warehouse, customer, fleet and safety stock records, and help you find the right module."}
    ]

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "current_user" not in st.session_state:
    st.session_state.current_user = ""
if "user_role" not in st.session_state:
    st.session_state.user_role = "Starter User"
if "user_tier" not in st.session_state:
    st.session_state.user_tier = "Starter Tier"
if "signup_otp_sent" not in st.session_state:
    st.session_state.signup_otp_sent = False
if "trial_otp_sent" not in st.session_state:
    st.session_state.trial_otp_sent = False
if "selected_nav" not in st.session_state:
    st.session_state.selected_nav = "Dashboard"
if "show_qr" not in st.session_state:
    st.session_state.show_qr = False

# Public authentication screen: keep login/register full-width.
# The authenticated workspace retains its normal Shoir-IE sidebar.
if not st.session_state.get("authenticated", False):
    st.markdown("""
    <style>
        section[data-testid="stSidebar"] { display: none !important; }
        [data-testid="stSidebarCollapsedControl"] { display: none !important; }
        button[data-testid="stSidebarCollapseButton"] { display: none !important; }
        div[data-testid="stAppViewContainer"] { margin-left: 0 !important; }
    </style>
    """, unsafe_allow_html=True)


# ==========================================
# AUTHENTICATION & REGISTRATION GATE (FRONT PAGE)
# ==========================================
# Enforce the explicit 30-day subscription expiry timestamp.
if st.session_state.get("authenticated"):
    try:
        active_user = st.session_state.get("current_user", "")
        conn = sqlite3.connect("enterprise_full_workspace.db")
        row = conn.execute(
            "SELECT subscription_expires_at,email FROM users WHERE LOWER(username)=? LIMIT 1",
            (active_user.lower(),),
        ).fetchone()
        conn.close()
        # D-05: the date the account service gave at sign-in is the one that counts. The local copy fills a missing date
        # with creation plus 30 days, so it must not stand in for a date the service did not give. It may still end
        # a session early; it never extends one.
        _access = subscription_state(st.session_state.get("subscription_expires_at"), active_user)
        if _access == "ok" and row and row[0]:
            _access = subscription_state(row[0], active_user)
        if _access != "ok":
            save_user_workspace(active_user, st.session_state)
            # Leave nothing of this account behind for whoever signs in next.
            st.session_state["_shoir_preserve_expired_notice_on_reset"] = _access == "ended"
            st.session_state["_shoir_no_end_date_notice_on_reset"] = _access == "no_end_date"
            st.session_state["_shoir_clear_session_before_render"] = True
            st.rerun()
    except Exception:
        pass

# Expired subscriptions receive a narrowly scoped renewal-only surface.
# Do not render module navigation or workspace data in this state.
if st.session_state.get("renewal_mode") and not st.session_state.get("current_user"):
    st.title("🔁 Renew your Shoir-IE subscription")
    st.warning("Your 30-day subscription period has ended. Workspace access is paused until your renewal is reviewed and approved.")
    st.info("Your existing account, profile, research records and saved workspace are preserved. Do not create a new account; renewing restores access to your existing account.")
    _renew_expiry = st.session_state.get("renewal_expires_at")
    if _renew_expiry:
        st.caption(f"Previous subscription expiry: {_renew_expiry}")
    st.markdown("### Submit a renewal request")
    st.write("Pay for the selected plan using the instructions below, then provide a transaction reference or upload your receipt. Access resumes only after administrator approval.")
    try:
        _renew_qr_image = Image.open("stc_pay_qr.png")
        st.image(_renew_qr_image, caption="STC Pay payment QR code", width=230)
    except Exception:
        st.info("The payment QR image is unavailable in this deployment. Contact the administrator for current STC Pay payment instructions before submitting a renewal.")
    st.caption("Keep your transaction reference and receipt private. Upload only the proof needed to review this subscription request.")
    st.caption("Payment method: STC Pay QR. Scan the code below and enter the payment transaction reference.")
    with st.form("expired_subscription_renewal_form", clear_on_submit=False):
        _renew_tier = choose_plan(st.session_state.get("renewal_tier"), "expired_renewal")
        _renew_method = "STC Pay (QR)"
        _renew_reference = st.text_input("Transaction / payment reference", key="expired_renewal_reference")
        _renew_receipt = st.file_uploader("Payment receipt (PNG, JPG, JPEG or PDF)", type=["png", "jpg", "jpeg", "pdf"], key="expired_renewal_receipt")
        _renew_submit = st.form_submit_button("Submit renewal request", type="primary")
    if _renew_submit:
        if _renew_tier is None:
            st.warning("Choose a base plan.")
        elif not str(_renew_reference or "").strip():
            st.warning("Enter the payment transaction/reference. The uploaded receipt is supplementary; the reference is retained with the renewal request for durable review.")
        else:
            try:
                _renew_proof_base64, _renew_proof_type = _encode_renewal_proof(_renew_receipt)
            except ValueError as _proof_exc:
                st.warning(str(_proof_exc))
                _renew_proof_base64, _renew_proof_type = None, None
                _renew_proof_invalid = True
            else:
                _renew_proof_invalid = False
            if not _renew_proof_invalid:
                try:
                    _renew_result = edge_renew_request(
                        st.session_state.get("renewal_username", ""),
                        st.session_state.get("renewal_session_token", ""),
                        {
                            "tier": _renew_tier,
                            "payment_method": _renew_method,
                            "transaction_id": str(_renew_reference or "").strip(),
                            "proof_base64": _renew_proof_base64,
                            "proof_content_type": _renew_proof_type,
                        },
                    )
                    st.session_state["renewal_request_submitted"] = _renew_result.get("request_id", True)
                    st.success("Renewal request submitted. Your payment reference and any receipt are saved for administrator review. Your existing workspace remains preserved until approval.")
                except Exception as _renew_exc:
                    st.error("We could not submit the renewal request. Your account and saved work have not been deleted.")
                    st.caption(f"Renewal request diagnostic: {type(_renew_exc).__name__}: {_renew_exc}")
    if st.session_state.get("renewal_request_submitted"):
        st.success(f"Renewal request reference: {st.session_state['renewal_request_submitted']}")
        st.caption("You can close this page safely. Sign in again after the administrator confirms approval.")
    if st.button("Back to sign in", key="expired_renewal_back"):
        _renew_username = str(st.session_state.get("renewal_username") or "")
        _renew_token = str(st.session_state.get("renewal_session_token") or "")
        if _renew_username and _renew_token:
            try:
                edge_logout(_renew_username, _renew_token)
            except Exception:
                st.error("The renewal session could not be revoked. Please retry before leaving this screen.")
                st.stop()
        st.session_state.pop("renewal_mode", None)
        st.session_state.pop("renewal_session_token", None)
        st.session_state.pop("renewal_request_submitted", None)
        st.rerun()
    st.stop()

if not st.session_state.get("current_user"):
    if getattr(_durable_account_store, "APP_ENVIRONMENT", "production") == "staging":
        st.warning(f"STAGING TEST ENVIRONMENT · SHOIR-IE SHELL VERSION: {SHELL_VERSION} — use disposable test accounts and synthetic data only.", icon="🧪")
    st.title("🔐 Welcome to Shoir-IE Workspace")
    if st.session_state.pop("subscription_no_end_date_notice", False):
        st.warning(no_end_date_message())
    if st.session_state.pop("subscription_expired_notice", False):
        st.warning(
            "Your 30-day subscription has expired. Sign in using the same account to open its renewal page. "
            "Your existing account, profile and saved workspace are preserved."
        )
    st.markdown("Please sign in with your approved account or register and submit your payment ticket below.")
    st.warning("BETA — Shoir-IE is still in testing. Independently validate source data, formulas and outputs before operational decisions; do not rely on beta output alone for safety-critical work.")
    # Streamlit's tab bar is horizontally scrollable by default. On narrow phones
    # that can leave the first or last auth tab label partially clipped. Wrap only
    # the public landing-page tabs on small screens; desktop layout stays unchanged.
    st.markdown(
        """
        <style>
        @media (max-width: 600px) {
          /* BaseWeb's current Streamlit tabs use data-baseweb attributes; retain
             ARIA selectors as a fallback and wrap actual tab labels, not just the strip. */
          div[data-testid="stTabs"] [role="tablist"],
          div[data-testid="stTabs"] [data-baseweb="tab-list"] {
            display: grid !important;
            grid-template-columns: minmax(0, 1fr) !important;
            align-items: stretch !important;
            gap: 0.25rem !important;
            width: 100% !important;
            max-width: 100% !important;
            min-width: 0 !important;
            overflow-x: visible !important;
            white-space: normal !important;
            box-sizing: border-box !important;
          }
          div[data-testid="stTabs"] [role="tab"],
          div[data-testid="stTabs"] [data-baseweb="tab"] {
            width: 100% !important;
            min-width: 0 !important;
            max-width: 100% !important;
            height: auto !important;
            min-height: 2.5rem !important;
            padding: 0.45rem 0.55rem !important;
            white-space: normal !important;
            overflow-wrap: anywhere !important;
            text-align: center !important;
            box-sizing: border-box !important;
          }
          div[data-testid="stTabs"] [role="tab"] [data-testid="stMarkdownContainer"],
          div[data-testid="stTabs"] [data-baseweb="tab"] [data-testid="stMarkdownContainer"] {
            white-space: normal !important;
            overflow-wrap: anywhere !important;
            min-width: 0 !important;
            max-width: 100% !important;
          }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    shoir_notices.show()
    auth_tab1, auth_tab2, auth_tab3 = st.tabs(["🔑 Sign In", "📝 Get Ticket & Register", "🧭 Explore the Modules"])

    # ------------------------------------------
    # TAB 1: SIGN IN
    # ------------------------------------------
    with auth_tab1:
        st.subheader("Sign In to Your Workspace")
        # A form, so that Enter in either field signs in (a plain button is not reached by Enter).
        with st.form("signin_form", border=False):
            signin_user = st.text_input("Username", key="signin_username_input")
            signin_pass = st.text_input("Password", type="password", key="signin_password_input")
            sign_in_submitted = st.form_submit_button("Sign In", type="primary", key="btn_sign_action")

        if sign_in_submitted:
            if signin_user and is_login_rate_limited(signin_user):
                st.error("Too many failed sign-in attempts. Please wait 10 minutes and try again.")
                _shoir_module_stop()

            try:
                # Supabase Edge is the authoritative authentication service.
                auth = edge_login(signin_user, signin_pass)
                record_login_attempt(signin_user, True)
            except Exception as sign_in_error:
                if getattr(sign_in_error, "status", None) == 401:
                    record_login_attempt(signin_user, False)
                st.error(sign_in_problem(sign_in_error))
                _shoir_module_stop()

            username = str(auth.get("username") or signin_user).strip()
            role = str(auth.get("role") or "User")
            tier = str(auth.get("tier") or "Starter Tier")
            email = str(auth.get("email") or "")
            expiry = auth.get("expires_at")
            token = str(auth.get("token") or "")

            # Expiry is enforced by the durable authentication service.
            if auth.get("error") == "SUBSCRIPTION_EXPIRED":
                # Authentication succeeded, but normal workspace access is expired.
                # The server issues a short-lived renewal-only token; it cannot load/save workspaces.
                renewal_token = str(auth.get("token") or "")
                if renewal_token:
                    st.session_state["renewal_mode"] = True
                    st.session_state["renewal_session_token"] = renewal_token
                    st.session_state["renewal_username"] = username
                    st.session_state["renewal_tier"] = None if normalize_tier(tier) == RESEARCH_PACK else tier
                    st.session_state["renewal_email"] = email
                    st.session_state["renewal_expires_at"] = expiry
                    st.rerun()
                else:
                    st.error("Your subscription has expired, but a renewal-only session could not be created. Please contact support.")
            elif token and subscription_state(expiry, username) == "no_end_date":
                # D-05: no end date means no access. End the session the service just opened.
                try:
                    edge_logout(username, token)
                except Exception:
                    pass
                st.error(no_end_date_message())
            elif token:
                st.session_state.pop("renewal_mode", None)
                st.session_state.pop("renewal_session_token", None)
                st.session_state.pop("renewal_request_submitted", None)
                st.session_state["remote_session_token"] = token
                st.session_state["current_user"] = username
                st.session_state["user_role"] = role
                st.session_state["user_tier"] = plan_at_sign_in(tier)
                st.session_state["base_plan_missing"] = normalize_tier(tier) == RESEARCH_PACK
                st.session_state["user_email"] = email
                st.session_state["subscription_expires_at"] = expiry
                st.session_state["authenticated"] = True

                # Populate the ephemeral local cache for modules that still
                # read user metadata from SQLite. This cache is never the
                # source of truth for authentication or workspace persistence.
                try:
                    conn_local = sqlite3.connect("enterprise_full_workspace.db")
                    local_row = conn_local.execute(
                        "SELECT id FROM users WHERE LOWER(username)=? LIMIT 1",
                        (username.lower(),),
                    ).fetchone()
                    if local_row:
                        conn_local.execute(
                            """
                            UPDATE users
                            SET role=?, tier=?, email=?, subscription_expires_at=?
                            WHERE id=?
                            """,
                            (role, tier, email, expiry, local_row[0]),
                        )
                    else:
                        conn_local.execute(
                            """
                            INSERT INTO users
                            (username,password,role,tier,email,created_at,subscription_expires_at)
                            VALUES (?,?,?,?,?,?,?)
                            """,
                            (
                                username,
                                "REMOTE_MANAGED",
                                role,
                                tier,
                                email,
                                datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                expiry,
                            ),
                        )
                    conn_local.execute(
                        "INSERT OR IGNORE INTO enterprise_users (username) VALUES (?)",
                        (username,),
                    )
                    conn_local.execute(
                        "UPDATE enterprise_users SET role=?,tier=?,email=?,ticket_expiry=? WHERE LOWER(username)=?",
                        (role,tier,email,expiry,username.lower()),
                    )
                    conn_local.commit()
                    conn_local.close()
                except Exception:
                    pass

                shoir_notices.success(f"Welcome back, {username}!")
                st.rerun()
    # ------------------------------------------
    # TAB 2: GET TICKET & REGISTER
    # ------------------------------------------
    with auth_tab2:
        st.subheader("Get Subscription Ticket & Register")
        reg_tier = st.selectbox("Choose Subscription Tier", list(PLAN_LABELS.values()))
        st.caption(f"The Research Pack is an add-on to any plan (+${RESEARCH_PACK_PRICE}). Once your account is active, add it under Subscription & Renewal.")
        reg_name = st.text_input("Name / Username", key="reg_name")
        reg_email = st.text_input("Email Address", placeholder="name@company.com", key="reg_email", max_chars=254)
        reg_pass = st.text_input("Password", type="password", key="reg_pass")
        reg_ticket_code = st.text_input("Activation / Ticket Code (If you already have one)", placeholder="Enter ticket code here", key="reg_ticket")
        reg_referral_code = st.text_input("Referral code (optional)", placeholder="Enter a referral code if someone invited you", key="reg_referral_code")

        st.markdown("---")
        st.markdown("### Legal & Privacy")
        st.caption("Shoir-IE is in beta. Review the current notices before submitting a registration request. Your Terms version and acceptance time are recorded with the request where the connected account service supports it.")

        with st.expander("📄 Privacy Policy"):
            st.markdown(PRIVACY_POLICY_TEXT)
        with st.expander("📄 Terms & Conditions"):
            st.markdown(TERMS_AND_CONDITIONS_TEXT)
        with st.expander("📄 Refund Policy"):
            st.markdown(REFUND_POLICY_TEXT)
        with st.expander("📄 Cookie Policy"):
            st.markdown(COOKIE_POLICY_TEXT)

        accepted_terms = st.checkbox(
            "I agree to the Beta Terms & Conditions and acknowledge the Privacy, Refund, and Cookie notices above.",
            key="reg_chk"
        )

        if accepted_terms:
            if st.button("Proceed to Pay & Show QR", type="primary", key="btn_confirm_pay"):
                st.session_state["_registration_accepted_terms_version"] = TERMS_VERSION
                st.session_state["_registration_accepted_policy_versions"] = (
                    PRIVACY_POLICY_VERSION,
                    REFUND_POLICY_VERSION,
                    COOKIE_POLICY_VERSION,
                )
                st.session_state["_registration_accepted_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                st.session_state.show_qr = True
        else:
            st.session_state.pop("_registration_accepted_terms_version", None)
            st.session_state.pop("_registration_accepted_policy_versions", None)
            st.session_state.pop("_registration_accepted_at", None)

        if st.session_state.get("show_qr", False):
            st.markdown("---")
            st.markdown("### Scan to Pay via STC Pay")

            qr_path = "stc_pay_qr.png"
            try:
                img = Image.open(qr_path)
                st.image(img, caption="Scan QR Code to Pay Exact Amount", width=230)
            except Exception:
                st.info("Could not load image.")

            uploaded_screenshot = st.file_uploader("Upload Payment Screenshot", type=["png", "jpg", "jpeg"], key="payment_screenshot_upload")

            st.markdown("---")
            confirmed_delivery = st.checkbox(
                "Ticket code will be sent by shoirtheagent@gmail.com through email upon verification.",
                key="reg_confirm_delivery"
            )

            if confirmed_delivery:
                if st.button("Send Verification Request", type="primary", key="btn_send_request"):
                    _accepted_policy_versions = (
                        PRIVACY_POLICY_VERSION,
                        REFUND_POLICY_VERSION,
                        COOKIE_POLICY_VERSION,
                    )
                    if (
                        not accepted_terms
                        or st.session_state.get("_registration_accepted_terms_version") != TERMS_VERSION
                        or st.session_state.get("_registration_accepted_policy_versions") != _accepted_policy_versions
                        or not st.session_state.get("_registration_accepted_at")
                    ):
                        st.warning("Review the current Beta Terms & Conditions and policy notices, tick the acknowledgement, then click Proceed to Pay & Show QR before submitting.")
                        st.stop()
                    if not _durable_accounts_ready and not ephemeral_local_storage_allowed():
                        # A request kept only in this server's file is lost when the server restarts, and nobody would know. Local development opts in explicitly.
                        st.warning("The account service is not connected, so registration is closed and nothing was stored. Try again later or contact support.")
                        st.stop()
                    referral_code = str(reg_referral_code or "").strip().upper()
                    if referral_code and not re.fullmatch(r"[A-Z0-9-]{3,32}", referral_code):
                        st.warning("Referral codes may contain only letters, numbers and hyphens (3-32 characters).")
                        st.stop()
                    local_referrer_username = None
                    if referral_code and not _durable_accounts_ready:
                        with sqlite3.connect("enterprise_full_workspace.db") as _ref_conn:
                            _ref_matches = _ref_conn.execute(
                                "SELECT username FROM enterprise_users WHERE UPPER(affiliate_code)=? LIMIT 2",
                                (referral_code,),
                            ).fetchall()
                            _existing_referral = _ref_conn.execute(
                                "SELECT 1 FROM affiliate_referrals WHERE LOWER(referred_user)=LOWER(?) LIMIT 1",
                                (str(reg_name or "").strip(),),
                            ).fetchone()
                        if not _ref_matches:
                            st.warning("That referral code was not found. Check it or leave the field blank.")
                            st.stop()
                        if len(_ref_matches) > 1:
                            st.warning("That referral code is ambiguous. Please contact support rather than submitting it.")
                            st.stop()
                        local_referrer_username = str(_ref_matches[0][0])
                        if local_referrer_username.strip().lower() == str(reg_name or "").strip().lower():
                            st.warning("Self-referrals are not allowed.")
                            st.stop()
                        if _existing_referral:
                            st.warning("This username already has referral attribution recorded.")
                            st.stop()
                    # SECURITY: usernames get displayed elsewhere in the app
                    # with raw HTML rendering allowed. Restricting the
                    # character set here (letters, numbers, . _ -, 3-32
                    # chars) is what actually prevents a malicious username
                    # from being usable as a stored XSS payload later.
                    if reg_name and not is_valid_username(reg_name):
                        st.warning("Username can only contain letters, numbers, periods, underscores, and hyphens (3-32 characters).")
                    elif reg_name and (
                        (not _durable_accounts_ready and local_account_exists(reg_name))
                        or (
                            _durable_accounts_ready
                            and remote_account(reg_name) is not None
                        )
                    ):
                        st.warning("This username already has an account. Please sign in instead of creating a duplicate.")
                    elif reg_email and not is_valid_email(reg_email):
                        st.warning("Please enter a valid email address.")
                    elif reg_pass and (len(reg_pass) < 8 or len(reg_pass) > 128):
                        st.warning("Password must be between 8 and 128 characters.")
                    elif reg_name and reg_pass and reg_email:
                        # Receipt upload is optional. If supplied, validate its actual
                        # bytes before writing either the remote request or local cache.
                        _registration_proof_base64 = None
                        _registration_proof_content_type = None
                        file_path = None
                        if uploaded_screenshot is not None:
                            try:
                                _registration_proof_base64, _registration_proof_content_type = _encode_renewal_proof(uploaded_screenshot)
                            except ValueError as exc:
                                st.warning(str(exc))
                                st.stop()

                            # With the account service the receipt goes to its private storage. A second copy on this server would
                            # keep payment papers that nobody reads or deletes.
                            if not _durable_accounts_ready:
                                os.makedirs("payment_proofs", exist_ok=True)
                                _registration_upload_name = os.path.basename(str(uploaded_screenshot.name or "payment-proof.png"))
                                file_path = os.path.join("payment_proofs", f"{reg_name}_{_registration_upload_name}")
                                with open(file_path, "wb") as f:
                                    f.write(uploaded_screenshot.getbuffer())

                        if reg_pass and (len(reg_pass) < 8 or len(reg_pass) > 128):
                            st.warning("Password must be between 8 and 128 characters.")
                            st.stop()

                        _registration_result = {}
                        # The durable service is authoritative. Submit it first so a
                        # failed remote write cannot leave a local-only pending request.
                        if _durable_accounts_ready:
                            try:
                                _registration_result = insert_remote_request({
                                    "username": reg_name, "password": reg_pass,
                                    "email": reg_email, "tier": reg_tier,
                                    "request_type": "New", "payment_method": "STC Pay (QR)",
                                    "transaction_id": reg_ticket_code if reg_ticket_code else None,
                                    "screenshot_path": file_path, "status": "Pending",
                                    "proof_base64": _registration_proof_base64,
                                    "proof_content_type": _registration_proof_content_type,
                                    "referral_code": referral_code or None,
                                    "terms_accepted": True,
                                    "accepted_at": st.session_state.get("_registration_accepted_at"),
                                    "terms_version": TERMS_VERSION,
                                    "privacy_policy_version": PRIVACY_POLICY_VERSION,
                                    "refund_policy_version": REFUND_POLICY_VERSION,
                                    "cookie_policy_version": COOKIE_POLICY_VERSION,
                                })
                            except Exception as exc:
                                if file_path:
                                    try:
                                        os.remove(file_path)
                                    except OSError:
                                        pass
                                st.error(f"Could not create the durable account request: {exc}")
                                _shoir_module_stop()

                        conn = sqlite3.connect("enterprise_full_workspace.db")
                        cursor = conn.cursor()
                        _local_acceptance_at = st.session_state.get("_registration_accepted_at")
                        _remote_request_id = (
                            _registration_result.get("request_id")
                            if _durable_accounts_ready and isinstance(_registration_result, dict)
                            else None
                        )
                        cursor.execute("""
                            INSERT INTO pending_payments
                                (username, password, email, tier, payment_method, transaction_id, screenshot_path,
                                 status, timestamp, request_type, terms_accepted, remote_request_id, referral_code,
                                 terms_version, privacy_policy_version, refund_policy_version, cookie_policy_version, accepted_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'New', ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            reg_name,
                            hash_password(reg_pass),
                            reg_email,
                            reg_tier,
                            "STC Pay (QR)",
                            reg_ticket_code if reg_ticket_code else None,
                            file_path,
                            "Pending",
                            datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            1,
                            _remote_request_id,
                            referral_code or None,
                            TERMS_VERSION,
                            PRIVACY_POLICY_VERSION,
                            REFUND_POLICY_VERSION,
                            COOKIE_POLICY_VERSION,
                            _local_acceptance_at,
                        ))
                        if referral_code and local_referrer_username:
                            cursor.execute(
                                """INSERT INTO affiliate_referrals
                                   (referrer, referred_user, discount_applied, timestamp, referral_code, status)
                                   VALUES (?, ?, 0, ?, ?, 'Pending')""",
                                (local_referrer_username, reg_name, datetime.datetime.now(datetime.timezone.utc).isoformat(), referral_code),
                            )

                        conn.commit()
                        conn.close()
                        if _durable_accounts_ready:
                            if _registration_result.get("legal_acceptance_recorded") is not True:
                                shoir_notices.warning("The account service did not confirm the versioned legal-acceptance record. Check the deployment before relying on that record.")
                            if referral_code and _registration_result.get("referral_attributed") is not True:
                                shoir_notices.warning(str(_registration_result.get("referral_warning") or "The account service did not confirm referral attribution. No reward or discount is implied."))
                        shoir_notices.success("Request received. Account activation still requires manual payment review.")
                        if not _durable_accounts_ready:
                            shoir_notices.warning("The account service is not connected, so this request is kept only on this server and can be lost when the server restarts. Tell the administrator before you rely on it.")
                        st.session_state.show_qr = False
                        st.session_state.pop("_registration_accepted_terms_version", None)
                        st.session_state.pop("_registration_accepted_policy_versions", None)
                        st.session_state.pop("_registration_accepted_at", None)
                        st.rerun()
                    else:
                        st.warning("Please fill in your name, password, and email address.")

    # ------------------------------------------
    # TAB 3: EXPLORE THE MODULES — PUBLIC VALUE SHOWCASE
    # ------------------------------------------
    with auth_tab3:
        # This page is intentionally outcome-led: visitors see the problems
        # each capability solves, where it applies, and a concrete example.
        # Implementation details stay out of the buying conversation.
        st.markdown("""
        <div class="public-showcase-hero">
          <div class="kicker">INDUSTRIAL ENGINEERING • OPERATIONS • AI</div>
          <div class="public-showcase-title">Turn hard industrial decisions into clear next moves.</div>
          <div class="public-showcase-copy">
            Shoir-IE brings optimization, planning, quality, simulation, facilities,
            supply chain, sustainability, research and decision intelligence into one
            industrial workspace — so teams can move from <b>“What is happening?”</b>
            to <b>“What should we do?”</b> with evidence.
          </div>
        </div>
        """, unsafe_allow_html=True)

        _showcase_css = """
        <style>
        .public-showcase-hero {
            border:1px solid #cbd5e1; border-radius:24px; padding:28px 30px;
            background:linear-gradient(135deg,#f8fbff 0%,#ffffff 48%,#ecfeff 100%);
            box-shadow:0 14px 38px rgba(15,23,42,.08); margin:4px 0 20px;
        }
        .public-showcase-title {font-size:34px;font-weight:900;line-height:1.08;color:#0f172a;margin:5px 0 9px;}
        .public-showcase-copy {font-size:16px;line-height:1.6;color:#475569;max-width:980px;}
        .value-strip {
            border:1px solid #dbe4f0;border-radius:16px;padding:16px 18px;
            background:#fff;height:100%;box-shadow:0 6px 18px rgba(15,23,42,.04);
        }
        .value-strip b {font-size:19px;color:#0f172a;}
        .value-strip span {display:block;color:#64748b;font-size:13px;line-height:1.45;margin-top:4px;}
        .proof-card {
            border:1px solid #dbe4f0;border-radius:16px;padding:17px 18px;
            background:linear-gradient(135deg,#ffffff,#f8fafc);height:100%;
        }
        .proof-card .proof-kicker {font-size:10px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#0f766e;}
        .proof-card .proof-stat {font-size:25px;font-weight:900;color:#0f172a;margin:3px 0;}
        .proof-card .proof-text {font-size:13px;line-height:1.45;color:#64748b;}
        .module-value-card {
            border:1px solid #e2e8f0;border-radius:15px;padding:14px 16px;
            background:#fff;min-height:126px;margin-bottom:8px;
        }
        .module-value-card .module-name {font-weight:850;color:#0f172a;font-size:16px;}
        .module-value-card .module-category {font-size:11px;color:#0f766e;font-weight:800;text-transform:uppercase;letter-spacing:.06em;}
        .module-value-card .module-when {font-size:13px;color:#475569;line-height:1.45;margin-top:6px;}
        .module-example {border-left:3px solid #0f766e;padding:8px 11px;background:#f8fafc;border-radius:8px;color:#334155;font-size:13px;line-height:1.5;}
        </style>
        """
        st.markdown(_showcase_css, unsafe_allow_html=True)

        _value_cols = st.columns(4)
        _value_items = [
            ("DECIDE", "Compare options with numbers instead of opinions."),
            ("SIMULATE", "Test changes before they disrupt the real operation."),
            ("OPTIMIZE", "Find better schedules, routes, layouts and allocations."),
            ("PROVE", "Turn results into evidence leaders can inspect and act on."),
        ]
        for _col, (_label, _copy) in zip(_value_cols, _value_items):
            with _col:
                st.markdown(
                    f'<div class="value-strip"><b>{_label}</b><span>{_copy}</span></div>',
                    unsafe_allow_html=True
                )

        st.markdown("### Why industrial teams are moving this way")
        st.markdown(
            "The shift is visible across manufacturing: AI, digital twins, connected engineering, "
            "optimization and industrial data are moving from isolated pilots toward operational use. "
            "Shoir-IE is positioned around the practical questions those technologies are meant to answer."
        )

        _proof_cols = st.columns(3)
        _proofs = [
            (
                "WORLD ECONOMIC FORUM • 2026",
                "238",
                "industrial sites are now in the Global Lighthouse Network. The 2026 cohort includes Saudi Aramco and highlights end-to-end intelligence, human-machine collaboration and measurable operational value.",
                "https://www.weforum.org/press/2026/06/new-global-lighthouse-sites-demonstrate-how-ai-is-rewiring-manufacturing-and-supply-chains/"
            ),
            (
                "SIEMENS • REALIZE LIVE 2026",
                "20%",
                "reported throughput improvement across PepsiCo’s end-to-end value chain in a digital-twin transformation; Siemens also reported 90%+ of potential operational issues avoided before implementation.",
                "https://news.siemens.com/en-us/realize-live-americas-2026-recap-day-1/"
            ),
            (
                "NIST • 2026 ROADMAP",
                "4 priorities",
                "the smart-manufacturing roadmap emphasizes data, integration, digital twins, optimization, explainability and trustworthy operation — the same decision chain industrial teams increasingly need to connect.",
                "https://www.nist.gov/publications/2026-roadmap-artificial-intelligence-and-machine-learning-smart-manufacturing"
            ),
        ]
        for _col, (_kicker, _stat, _text, _url) in zip(_proof_cols, _proofs):
            with _col:
                st.markdown(
                    f'<div class="proof-card"><div class="proof-kicker">{_kicker}</div>'
                    f'<div class="proof-stat">{_stat}</div><div class="proof-text">{_text}</div>'
                    f'<div style="margin-top:10px;"><a href="{_url}" target="_blank">Read the source ↗</a></div></div>',
                    unsafe_allow_html=True
                )

        st.caption(
            "External examples are industry evidence, not Shoir-IE customer results. "
            "They show the kinds of operational outcomes industrial organizations are pursuing."
        )

        st.markdown("---")
        st.markdown("## 🚀 Venture Studio")
        st.markdown(
            "### Turn an industrial idea into customer evidence, a measurable pilot, and an investable story."
        )
        st.markdown(
            "Venture Studio is Shoir-IE's business-building workspace for teams that need to prove "
            "that an industrial problem is real, that a solution creates measurable value, and that "
            "the evidence is strong enough to support pilots, customers, partnerships and investment."
        )

        _venture_cols = st.columns(4)
        _venture_items = [
            ("🎯 CUSTOMER", "Capture the real problem", "Record target users, stakeholders, pain severity, current workarounds and the evidence behind the problem."),
            ("🧪 PILOT", "Turn hypotheses into tests", "Define pilot stages, baselines, hypotheses, success criteria and comparable experiment results."),
            ("💰 VALUE", "Make the business case", "Connect operational improvements to quantified ROI, value evidence, pricing and customer outcomes."),
            ("📈 INVESTOR", "Build evidence for growth", "Bring traction, market intelligence, readiness, case studies and controlled investor artifacts into one place."),
        ]
        for _col, (_kicker, _headline, _body) in zip(_venture_cols, _venture_items):
            with _col:
                st.markdown(
                    f'<div class="value-strip"><div class="kicker">{_kicker}</div>'
                    f'<b>{_headline}</b><span>{_body}</span></div>',
                    unsafe_allow_html=True
                )

        st.markdown("### What Venture Studio helps you answer")
        _venture_questions = [
            ("Is the problem worth solving?", "Connect customer interviews, pain frequency, process burden and evidence instead of relying on assumptions."),
            ("Does the solution create value?", "Compare a baseline with pilot outcomes and preserve the evidence supporting the value claim."),
            ("Will customers adopt it?", "Track pilots, stakeholders, feedback, readiness and the next evidence required to move forward."),
            ("Can we explain the business?", "Connect the problem, solution, market, pricing, ROI, traction and case-study evidence into a coherent story."),
        ]
        for _idx in range(0, len(_venture_questions), 2):
            _pair=_venture_questions[_idx:_idx+2]
            _qcols=st.columns(len(_pair))
            for _qcol, (_q, _a) in zip(_qcols, _pair):
                with _qcol:
                    st.markdown(
                        f'<div class="module-value-card"><div class="module-name">{html.escape(_q)}</div>'
                        f'<div class="module-when">{html.escape(_a)}</div></div>',
                        unsafe_allow_html=True
                    )

        with st.expander("See a Venture Studio example"):
            st.markdown(
                '<div class="module-example"><b>Example:</b> An industrial team identifies a recurring '
                'production bottleneck, records the customer and baseline evidence, defines a pilot, '
                'compares before/after performance, calculates customer-specific value, captures the '
                'result as a case study, and packages the supporting evidence for a partner or investor.</div>',
                unsafe_allow_html=True
            )

        _venture_catalog = next(
            (m for m in MODULE_CATALOG if str(m.get("name","")).strip().lower()=="venture studio"),
            None
        )
        if _venture_catalog:
            st.caption("Venture Studio is also included in the complete capability catalog below.")
        else:
            st.warning("Venture Studio is not currently present in the capability catalog.")

        st.markdown("---")
        st.markdown("## 🧭 Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience")
        st.markdown("### Explore how disruption can propagate across a connected industrial logistics network.")
        st.markdown(
            "AKDT is an Enterprise Plus scenario workflow for mapping logistics dependencies and comparing resilience options. "
            "It helps teams frame the question, make assumptions explicit, and understand which routes, resources or hand-offs "
            "deserve closer investigation before changing a live operation."
        )
        _akdt_cols = st.columns(3)
        _akdt_items = [
            ("MODEL", "Connect the flow", "Represent suppliers, routes, hand-offs, capacity limits, critical materials and downstream demand."),
            ("STRESS-TEST", "Explore disruption scenarios", "Vary route availability, lead times, demand, throughput and recovery assumptions with clearly labelled scenarios."),
            ("COMPARE", "Explain the trade-offs", "Compare baseline and stressed cases, identify potential bottlenecks, and record the next evidence needed."),
        ]
        for _col, (_kicker, _headline, _body) in zip(_akdt_cols, _akdt_items):
            with _col:
                st.markdown(
                    f'<div class="value-strip"><div class="kicker">{_kicker}</div>'
                    f'<b>{_headline}</b><span>{_body}</span></div>',
                    unsafe_allow_html=True
                )

        with st.expander("See an illustrative logistics-resilience example"):
            st.markdown(
                '<div class="module-example"><b>Example:</b> A manufacturer maps critical suppliers, inbound routes, '
                'plant-feed points and downstream demand. The team models a port or route disruption, compares alternate '
                'paths and capacity limits, then documents a recovery option and the evidence gaps that must be resolved '
                'before operational use.</div>',
                unsafe_allow_html=True
            )
        st.caption(
            "Plan access: Enterprise Plus. Scenario outputs depend on their inputs and assumptions; they are not a live "
            "autonomous controller, a guaranteed recovery, or proof of realized savings."
        )

        st.markdown("---")
        st.markdown("## ⏱️ ShadowShift — Micro-Loss & Recovery Intelligence")
        st.markdown(
            "### Make the small interruptions visible — then test what to change."
        )
        st.markdown(
            "Short blockages, waiting and recovery time can repeat across a shift without standing out "
            "in a high-level downtime report. ShadowShift gives industrial teams one place to capture "
            "those events, compare their burden, examine evidence gaps and register the next experiment."
        )
        _shadowshift_cols = st.columns(4)
        _shadowshift_items = [
            ("CAPTURE", "Record the interruption", "Log the station, event type, duration, people affected, suspected cause and evidence strength."),
            ("SEPARATE", "Measure recovery", "Keep interruption time distinct from the time needed to return to stable work."),
            ("PRIORITIZE", "Choose the next observation", "Rank where additional evidence or a low-effort test may be most useful."),
            ("TEST", "Preserve the learning", "Register a hypothesis and prediction, record the outcome and export a traceable study."),
        ]
        for _col, (_label, _title, _copy) in zip(_shadowshift_cols, _shadowshift_items):
            with _col:
                st.markdown(
                    f'<div class="value-strip"><div class="kicker">{html.escape(_label)}</div>'
                    f'<b>{html.escape(_title)}</b><span>{html.escape(_copy)}</span></div>',
                    unsafe_allow_html=True
                )

        with st.expander("See a ShadowShift example"):
            st.markdown(
                '<div class="module-example"><b>Example:</b> A team notices recurring blockages at an assembly station. '
                'It records each interruption and the separate recovery period, notes how many people were affected, '
                'compares stations, and registers a short observation test for the suspected cause. The study can preserve '
                'the event records and supporting evidence for later review.</div>',
                unsafe_allow_html=True
            )
        st.caption(
            "Plan access: Enterprise and Enterprise Plus. Observed records, projected shift/annual exposure and "
            "scenario-only stress are shown as separate quantities; estimates are not verified savings."
        )

        st.markdown("### Find the capability for the problem you have")

        # Keep the full engineering-tool registry searchable beside the established
        # module catalogue. Readiness and mapped-route details remain explicit.
        _target_catalog_rows = []
        _target_catalog_error = ""
        try:
            from shoir_tool_registry import TOOL_TARGETS as _target_tool_targets, tool_search_aliases as _tool_search_aliases

            for _target in _target_tool_targets:
                _tool_id = str(_target.get("tool_id", "")).strip()
                _canonical_name = str(_target.get("canonical_name", "")).strip()
                if not _tool_id or not _canonical_name:
                    continue
                _target_catalog_rows.append({
                    "name": f"{_tool_id} · {_canonical_name}",
                    "category": str(_target.get("workbench") or "Engineering Tools"),
                    "tier": str(_target.get("target_minimum_tier") or "Starter"),
                    "when": str(_target.get("calculation_or_action") or ""),
                    "example": (
                        f"Required inputs: {_target.get('input_contract', '')}\n\n"
                        f"Expected output: {_target.get('output_contract', '')}"
                    ),
                    "tool_id": _tool_id,
                    "search_aliases": " ".join(_tool_search_aliases(_tool_id)),
                    "readiness_status": str(_target.get("implementation_status") or "BLOCKED"),
                    "mapped_route": str(_target.get("existing_module_or_route") or ""),
                    "required_inputs": str(_target.get("input_contract") or ""),
                    "expected_outputs": str(_target.get("output_contract") or ""),
                    "remaining_gap": str(_target.get("remaining_gap") or ""),
                    "external_dependency": str(_target.get("external_dependency") or ""),
                })
        except Exception as _registry_exc:
            _target_catalog_error = type(_registry_exc).__name__

        _include_target_tools = st.checkbox(
            "Include specialist tool directory (shows readiness and mapped routes)",
            value=True,
            key="explore_include_target_tools_v2",
            help="The complete specialist registry is included by default. Foundation-only methods and unconfigured integrations are labelled, not presented as verified tools.",
        )
        _explore_catalog = list(MODULE_CATALOG)
        if _include_target_tools:
            _explore_catalog.extend(_target_catalog_rows)
            if _target_catalog_error:
                st.warning(
                    "The 100-tool directory could not be loaded "
                    f"({html.escape(_target_catalog_error)}). The existing module catalog is still available."
                )

        _tier_options = list(MODULE_EXPLORER_TIERS)
        _browse_tier = st.selectbox(
            "Plan / access level",
            _tier_options,
            key="explore_tier_filter_v2"
        )
        _search = st.text_input(
            "Search capabilities",
            placeholder="Try: ShadowShift, Venture Studio, AKDT, logistics resilience, inventory, quality, warehouse, simulation…",
            key="explore_module_search_v2"
        )
        _category_options = ["All categories"] + sorted({str(m.get("category","Other")) for m in _explore_catalog})
        _browse_category = st.selectbox(
            "Area",
            _category_options,
            key="explore_category_filter_v2"
        )

        _query = _search.strip().casefold()
        _query_terms = [
            term for term in re.findall(r"[a-z0-9]+", _query)
            if term not in {"and", "or", "the", "a", "an", "of", "for", "to", "with", "in", "on", "by"}
        ]
        # The same search as the sidebar, so that everyday words and small typing errors work here too.
        _search_order = {}
        if _query:
            from shoir_tool_registry import find_tool
            _found_names = [("name", name) for name in find_modules(_search, [str(m["name"]) for m in MODULE_CATALOG])]
            _found_tools = [("tool_id", tool["tool_id"]) for tool in find_tool(_search)]
            _search_order = {found: place for place, found in enumerate([*_found_names, *_found_tools])}
        _filtered_modules = []
        for _m in _explore_catalog:
            if _browse_tier != "All capabilities" and not platform_tier_allows(_browse_tier, str(_m.get("tier") or "Starter")):
                continue
            if _browse_category != "All categories" and _m.get("category") != _browse_category:
                continue
            _haystack = " ".join([
                str(_m.get("name","")),
                str(_m.get("category","")),
                str(_m.get("when","")),
                str(_m.get("example","")),
                str(_m.get("tool_id","")),
                str(_m.get("search_aliases","")),
                str(_m.get("readiness_status","")),
                str(_m.get("mapped_route","")),
                str(_m.get("required_inputs","")),
                str(_m.get("expected_outputs","")),
                str(_m.get("remaining_gap","")),
            ]).casefold()
            _haystack_terms = re.findall(r"[a-z0-9]+", _haystack)
            _place = _search_order.get(("tool_id", _m["tool_id"]) if _m.get("tool_id") else ("name", str(_m.get("name", ""))))
            if _query and _place is None and not (_query_terms and all(
                any(term in candidate for candidate in _haystack_terms)
                for term in _query_terms
            )):
                continue
            _filtered_modules.append((len(_search_order) if _place is None else _place, _m))
        _filtered_modules = [_m for _, _m in sorted(_filtered_modules, key=lambda item: item[0])]

        st.markdown(
            f"**{len(_filtered_modules)} results shown** · "
            f"{len(MODULE_CATALOG)} established modules + "
            f"{len(_target_catalog_rows) if _include_target_tools else 0} specialist tool entries indexed"
        )

        if _browse_tier != "All capabilities":
            _benefit = TIER_BENEFITS.get(_browse_tier, {})
            _tier_price = _benefit.get("price", "")
            _tier_pitch = _benefit.get("pitch", "")
            _tier_gain = _benefit.get("gain", "")
            st.markdown(
                f"#### {_browse_tier} · {_tier_price}\n"
                f"**{_tier_pitch}**\n\n{_tier_gain}"
            )

        # Every catalog entry remains visible through the filters and keeps
        # its concrete "when" and "example" story. No internal implementation
        # details are exposed on the public buying page.
        for _idx in range(0, len(_filtered_modules), 2):
            _pair = _filtered_modules[_idx:_idx + 2]
            _cols = st.columns(len(_pair))
            for _col, _m in zip(_cols, _pair):
                with _col:
                    st.markdown(
                        f'<div class="module-value-card">'
                        f'<div class="module-category">{html.escape(str(_m.get("category","Industrial Engineering")))}</div>'
                        f'<div class="module-name">{html.escape(str(_m.get("name","Capability")))}</div>'
                        f'<div class="module-when"><b>Helps when:</b> {html.escape(str(_m.get("when","")))}</div>'
                        f'</div>',
                        unsafe_allow_html=True
                    )
                    with st.expander("See a real-world example"):
                        st.markdown(
                            f'<div class="module-example"><b>Example:</b> '
                            f'{html.escape(str(_m.get("example","")))}</div>',
                            unsafe_allow_html=True
                        )
                        _target_tool_id = str(_m.get("tool_id", "")).strip()
                        if _target_tool_id:
                            _target_status = str(_m.get("readiness_status") or "BLOCKED")
                            st.markdown(
                                f"**Target tool ID and readiness**\n\n**{html.escape(_target_tool_id)}** · **{html.escape(_target_status)}**"
                            )
                            st.markdown(f"**Mapped existing route**\n\n{html.escape(str(_m.get('mapped_route', '')))}")
                            st.markdown(f"**Required inputs**\n\n{html.escape(str(_m.get('required_inputs', '')))}")
                            st.markdown(f"**Expected outputs**\n\n{html.escape(str(_m.get('expected_outputs', '')))}")
                            st.markdown(f"**Remaining gap**\n\n{html.escape(str(_m.get('remaining_gap', '')))}")
                            _dependency = str(_m.get("external_dependency", "")).strip()
                            if _dependency:
                                st.markdown(f"**External configuration**\n\n{html.escape(_dependency)}")
                            if st.button(
                                "Open this target in Workbench",
                                key=f"explore_open_target_{_target_tool_id}",
                                use_container_width=True,
                            ):
                                st.session_state["shoir_100_tool_query"] = ""
                                st.session_state["shoir_100_tool_workbench"] = "All workbenches"
                                st.session_state["shoir_100_tool_status"] = "All statuses"
                                st.session_state.pop("shoir_pending_tool_module", None)
                                st.session_state["shoir_expand_target_directory"] = True
                                st.session_state["shoir_100_tool_inspector"] = (
                                    f"{_target_tool_id} · {str(_m.get('name', '')).split(' · ', 1)[-1]}"
                                )
                                st.switch_page("pages/Industrial_Engineering_Workbench.py")

        if not _filtered_modules:
            st.info("No capability matches those filters. Try a broader search or select All capabilities.")

        st.markdown("---")
        st.markdown("### What changes for the person using it?")
        _outcome_cols = st.columns(3)
        _outcomes = [
            ("For an Industrial Engineer", "Go from raw operational data to a quantified improvement case — layout, line balance, inventory, quality, scheduling, simulation and economics in one place."),
            ("For an Operations Manager", "See the constraint, compare scenarios, understand the trade-off and give the team a decision they can execute — instead of another static report."),
            ("For a Researcher / University", "Move from hypothesis to experiment, statistics, reproducibility and presentation-ready evidence without separating the analytical work from the industrial model."),
        ]
        for _col, (_title, _body) in zip(_outcome_cols, _outcomes):
            with _col:
                st.markdown(
                    f'<div class="value-strip"><b>{_title}</b><span>{_body}</span></div>',
                    unsafe_allow_html=True
                )

        st.markdown("### A simple way to choose")
        _plan_copy = [
            ("Starter", "$29", "Core engineering decisions", "Optimization, inventory, facilities and essential IE workflows."),
            ("Mid-Tier Pro", "$79", "Operational improvement", "Adds routing, planning, quality, finance, sustainability and network operations."),
            ("Professional", "$129", "Advanced engineering studies", "For teams combining quality, forecasting, engineering economics and structured specialist workflows."),
            ("Enterprise", "$199", "Connected decision-making", "Adds simulation, automation, monitoring, control-tower capabilities and team-scale workflows."),
            ("Enterprise Plus", "$399", "Flagship industrial intelligence", "For connected decision workflows, advanced operational intelligence and enterprise-scale use."),
            ("Research Pack", "+$30", "Research-grade evidence", "Added to any base plan: statistical analysis, reproducibility, paper-to-simulation and research stress-testing. It does not include other plans' modules."),
        ]
        for _plan_start in range(0, len(_plan_copy), 3):
            _plan_cols = st.columns(3)
            for _col, (_name, _price, _headline, _body) in zip(_plan_cols, _plan_copy[_plan_start:_plan_start + 3]):
                with _col:
                    st.markdown(
                        f'<div class="value-strip"><div class="kicker">{_name}</div>'
                        f'<b>{_price}</b><span><b>{_headline}</b><br>{_body}</span></div>',
                        unsafe_allow_html=True
                    )

        st.success(
            "If you can describe the industrial problem, there is a strong chance the catalog has a workflow "
            "for it. Start with the smallest plan that covers the decision you need to make, then expand as your "
            "use case grows."
        )
        st.info("Ready to see it with your own problem? Open **Get Ticket & Register**, choose a tier, and request access.")

    # FIX: nothing below this point stopped script execution for a visitor
    # who isn't signed in, so the entire dashboard (sidebar, all modules,
    # including the module list that reveals "Admin Panel") was rendering
    # underneath the login form for anyone, logged in or not.
    _shoir_module_stop()

# =====================================================================
# PERSISTENT USER WORKSPACE — load once after authentication
# =====================================================================
if st.session_state.get("current_user") and st.session_state.get("authenticated"):
    ensure_workspace_state_db()
    restore_after_sign_in(st.session_state["current_user"])

# =====================================================================
# WORKSPACE STATUS RIBBON — where work is stored and whether it is saved
# =====================================================================
_workspace_ribbon = StatusRibbon(
    user=st.session_state.get("current_user", "Workspace"),
    tier=st.session_state.get("user_tier", "Starter Tier"),
    durable=bool(durable_backend_configured() and st.session_state.get("remote_session_token")),
)

# =====================================================================
# ENSURE AFFILIATE CODE IS LOADED IN SESSION STATE
# =====================================================================
if not st.session_state.get("user_affiliate"):
    conn = sqlite3.connect("enterprise_full_workspace.db")
    cursor = conn.cursor()

    # Make sure a row exists for this user WITHOUT touching any of their
    # other columns.
    # FIX: this used to be "INSERT OR REPLACE INTO enterprise_users
    # (username, affiliate_code) VALUES (?, ?)". INSERT OR REPLACE deletes
    # the whole existing row and reinserts only the columns given, so every
    # time a user without a cached affiliate code loaded a page, their role,
    # tier, and email were silently wiped back to blank/defaults. This is
    # very likely why the "Registered Enterprise Users" table showed blank
    # role/email for a user who should have had a tier assigned.
    cursor.execute("INSERT OR IGNORE INTO enterprise_users (username) VALUES (?)", (st.session_state.current_user,))

    cursor.execute("SELECT affiliate_code FROM enterprise_users WHERE username = ?", (st.session_state.current_user,))
    row = cursor.fetchone()

    if row and row[0]:
        st.session_state.user_affiliate = row[0]
    else:
        new_aff = "SHR-" + os.urandom(6).hex().upper()
        cursor.execute("UPDATE enterprise_users SET affiliate_code = ? WHERE username = ?", (new_aff, st.session_state.current_user))
        conn.commit()
        st.session_state.user_affiliate = new_aff

    conn.close()


# =====================================================================
# UNIFIED APPLICATION SHELL
# ---------------------------------------------------------------------
# The shell is the single navigation/workspace surface. Existing specialist
# renderers remain intact underneath it. Legacy deep-link flags are consumed
# here so older modules can continue requesting workbook/unified views.
# =====================================================================
tier_val = st.session_state.user_tier
_current_username = str(st.session_state.get("current_user", "")).strip()
_current_role = str(st.session_state.get("user_role", "")).strip()
# Admin access requires both the canonical admin identity and an admin role.
# A stale tier, module selector, or username alone cannot expose administration, and a missing role is no role.
is_admin = (
    _current_username.casefold() == "sho"
    and _current_role.casefold() in {"enterprise admin", "administrator", "admin"}
)


tier1_features = ["MILP Solvers", "Inventory Playback", "Core IE Tools", "Subscriptions", "Persistence", "Facility Layout & Warehousing", "Enterprise Integration & Collaboration", "Engineering Validation Center", "Excel Data Cleaning & Import", "Industrial Workbook", "AI Copilot", "Venture Studio"]
tier2_features = tier1_features + ["Carbon Accounting", "IoT Digital Twin", "MEIO Matrix", "Slotting & Gantt", "Fleet Routing", "Warehouse Heatmap", "Supplier Risk Matrix", "Scenarios", "AGV Fleet Dispatcher", "Geospatial Network Designer", "Production Planning & Control (PPC)", "Production Bottleneck & Capacity Recovery Study", "Lean Manufacturing & Shop Floor Operations", "Quality Control, Six Sigma & Reliability", "Engineering Economics & Finance", "Industrial Data Model & Digital Thread", "Scenario Versioning & Comparison", "Localization & Multi-Currency"]
professional_features = tier2_features + ["Advanced Planning & Scheduling", "Quality Engineering & Reliability", "Capital Investment & Engineering Economics", "Workforce Engineering", "Industrial Sustainability & LCA", "Benchmarking & Engineering Standards"]
tier3_features = professional_features + ["AI Copilot", "FastAPI Gateway", "Monte Carlo Sim", "Sensitivity Analysis", "Webhook Alerts", "Agentic Workflows", "Control Tower", "Cryptographic Ledger", "Predictive Maintenance Hub", "Human Factors & Ergonomics (NIOSH)", "Digital Twin & Discrete-Event Simulation", "Green IE & Sustainability", "Manufacturing Execution System", "Industrial Simulation Lab", "3D Factory Designer", "Industrial Connectivity Hub", "Multi-Objective Optimization", "Robust & Resilient Optimization", "Engineering Model Registry", "Experiment Lab", "Experiment Engine", "Industrial Control Center", "Engineering Decision Center", "Advanced ML Demand Forecasting", "Team Workspaces & RBAC", "Executive Report Center", "Global Project & Digital Thread", "ShadowShift — Micro-Loss & Recovery Intelligence", "Industrial Operating System", "Industrial Data Platform", "Autonomous Global Supply Chain & Resilient Logistics Network", "Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)", "Real-Time Urban Mobility & Smart Infrastructure Grid", "Fully Automated Emergency Response & Humanitarian Disaster Logistics System", "L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator"]
tier4_features = tier3_features + ["Industrial Data Platform", "Advanced Engineering Copilot", "Live Industrial Digital Twin", "Enterprise Security & Governance", "Predictive Maintenance Digital Twin", "Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience"]
# Added to the modules of the base plan.
research_pack_features = tier1_features + [
    "Research AI", "Statistical Hypothesis Testing", "Evidence Degradation & Decision-Readiness Lab",
    "LaTeX Document Formatter", "Literature & Citation Matrix", "Advanced Regression Analysis",
    "Paper-to-Simulation Auto-Engine", "Adversarial AI Peer-Review Swarm", "Live Reproducible Paper Canvas",
    "Adversarial Chaos & Shock Injector", "Adversarially Stressed Synthetic Industrial Twins",
    "Automated Theory-to-Code Formalizer", "Real-Time Quantum-Classical Hybrid Optimization Router",
    "Automated Code-to-Formal-Proof Verifier", "Decentralized Cryptographic Reproducibility Vault",
    "Autonomous Parametric Surrogate Swarm", "🔌 Edge-Connected IoT Digital Twin Bridge",
    "🔌 Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)",
    "🔄 Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)",
    "Autonomous Cognitive Operations & Zero-Knowledge Mesh (ACO-ZKMS)", "⚡ ACO-ZKMS Master Engine"
]
_base_plan, _has_research_pack = plan_parts(tier_val)
if is_admin and not tier_allows(tier_val, "Enterprise"):
    _base_plan = "Enterprise"
allowed_modules = {
    "Starter": tier1_features,
    "Mid-Tier Pro": tier2_features,
    "Professional": professional_features,
    "Enterprise": tier3_features,
    "Enterprise Plus": tier4_features,
}[_base_plan] + (research_pack_features if _has_research_pack else [])

# Cumulative tier lists inherit prior features. Keep one entry per module so
# navigation and tier search never show repeated options.
allowed_modules = unique_modules(allowed_modules)

# Administration is an explicit privilege, never a normal tier feature.
# This prevents stale session state or tier membership from exposing the
# administrative module to ordinary users.
if is_admin:
    allowed_modules = list(allowed_modules)
    if "Admin Panel" not in allowed_modules:
        allowed_modules.append("Admin Panel")

# Deep-link compatibility from the existing global product dock.
if st.session_state.pop("force_workbook_module", False):
    wb = "Industrial Workbook"
    if wb in allowed_modules:
        st.session_state["_shoir_requested_module"] = wb
        st.session_state["shoir_shell_section"] = "WORKBENCH"
if st.session_state.pop("force_adoption_center", False):
    st.session_state["shoir_shell_surface"] = "guided_workbench"
if st.session_state.pop("force_unified_workspace", False):
    st.session_state["shoir_shell_surface"] = "unified"
if st.session_state.pop("force_universal_engine", False):
    st.session_state["shoir_shell_surface"] = "universal"

_current_module = st.session_state.get("_shoir_requested_module") or st.session_state.get("selected_module")
selected_module, _shell_surface = render_application_shell(
    username=st.session_state.get("current_user", "unknown"),
    tier=str(tier_val),
    allowed_modules=allowed_modules,
    current_module=str(_current_module) if _current_module else None,
    is_admin=is_admin,
    module_catalog=MODULE_CATALOG,
)
st.session_state.pop("_shoir_requested_module", None)

if _shell_surface == "logout" or sign_out_requested():
    sign_out(edge_logout, log_audit)
# Compatibility contract retained for existing smoke tests and legacy integrations.
# IMPORTANT: this is state only; it is intentionally NOT reused as a Streamlit widget key,
# avoiding the historical widget-instantiation conflict while preserving the old selector name.
LEGACY_MODULE_SELECTOR_KEY = "enterprise_module_selector"
st.session_state[LEGACY_MODULE_SELECTOR_KEY] = selected_module
st.session_state["selected_module"] = selected_module
shoir_notices.show()  # What the last run said just before it started again.
# The last check before any module runs. The menus above only decide what is offered.
if selected_module not in allowed_modules:
    if selected_module and "admin" not in str(selected_module).casefold():
        st.warning(f"{selected_module} is not part of your plan ({normalize_tier(tier_val)}).")
    selected_module = "MILP Solvers"
    st.session_state["shoir_shell_section"] = "HOME"
    st.session_state["selected_module"] = selected_module

# Subscription countdown and renewal entry point for paid members, on every screen.
# The administrator account is intentionally excluded from subscription controls.
if str(st.session_state.get("current_user", "")).strip().lower() != "sho":
    def _render_subscription_countdown() -> None:
        _sidebar_expiry_raw = st.session_state.get("subscription_expires_at")
        if not _sidebar_expiry_raw:
            return
        try:
            _sidebar_expiry = datetime.datetime.fromisoformat(str(_sidebar_expiry_raw).replace("Z", "+00:00"))
            if _sidebar_expiry.tzinfo is None:
                _sidebar_expiry = _sidebar_expiry.replace(tzinfo=datetime.timezone.utc)
            _sidebar_remaining = max(0.0, (_sidebar_expiry - datetime.datetime.now(datetime.timezone.utc)).total_seconds())
            if (
                _sidebar_remaining <= 0
                and st.session_state.get("authenticated")
                and st.session_state.get("current_user")
            ):
                # A fragment refresh is independent of the main script. Force a
                # full rerun at expiry so cached workspace content is not left
                # visible merely because the user has not clicked anything.
                _expired_user = str(st.session_state.get("current_user", ""))
                try:
                    save_user_workspace(_expired_user, st.session_state)
                except Exception:
                    pass
                _expiry_username = str(st.session_state.get("current_user") or "")
                _expiry_token = str(st.session_state.get("remote_session_token") or "")
                if _expiry_username and _expiry_token:
                    try:
                        edge_logout(_expiry_username, _expiry_token)
                    except Exception:
                        # The server has already expired this workspace scope; local
                        # logout must still complete if revocation transport is down.
                        pass
                st.session_state["_shoir_preserve_expired_notice_on_reset"] = True
                st.session_state["_shoir_clear_session_before_render"] = True
                st.rerun()
            st.caption(
                f"⏳ Subscription: {int(_sidebar_remaining // 86400)}d "
                f"{int((_sidebar_remaining % 86400) // 3600)}h remaining"
            )
        except (TypeError, ValueError, OverflowError):
            st.caption("⏳ Subscription countdown is temporarily unavailable.")

    # A fragment refreshes the countdown even when the user does not interact.
    # Keep a fallback for older Streamlit deployments that do not expose st.fragment.
    if hasattr(st, "fragment"):
        @st.fragment(run_every="60s")
        def _render_subscription_countdown_fragment() -> None:
            _render_subscription_countdown()
        with st.sidebar:
            _render_subscription_countdown_fragment()
    else:
        with st.sidebar:
            _render_subscription_countdown()

    with st.sidebar.expander("Subscription & Renewal", expanded=False):
        _sub_tier = str(st.session_state.get("user_tier", "Starter Tier"))
        _sub_expiry_raw = st.session_state.get("subscription_expires_at")
        st.caption(f"Current plan: {_sub_tier}")
        if _sub_expiry_raw:
            try:
                _sub_expiry = datetime.datetime.fromisoformat(str(_sub_expiry_raw).replace("Z", "+00:00"))
                if _sub_expiry.tzinfo is None:
                    _sub_expiry = _sub_expiry.replace(tzinfo=datetime.timezone.utc)
                _sub_remaining = max(0.0, (_sub_expiry - datetime.datetime.now(datetime.timezone.utc)).total_seconds())
                _sub_days = _sub_remaining / 86400
                st.metric("Time remaining", f"{int(_sub_remaining // 86400)}d {int((_sub_remaining % 86400) // 3600)}h")
                st.caption(f"Subscription expiry (UTC): {_sub_expiry.astimezone(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M')}")
                if _sub_days <= 3:
                    st.warning("Your subscription is nearing expiry. Submit a renewal request before access is interrupted.")
            except (TypeError, ValueError, OverflowError):
                st.info("Subscription expiry is being refreshed from the account service.")
        else:
            st.info("Subscription expiry is not available in this session. Sign in again to refresh account status.")

        st.caption("Payment method: STC Pay QR. Scan the code below, then enter the payment transaction reference.")
        try:
            _active_renew_qr = Image.open("stc_pay_qr.png")
            st.image(_active_renew_qr, caption="STC Pay payment QR code", width=180)
        except Exception:
            st.info("The payment QR image is unavailable in this deployment. Contact the administrator for current STC Pay payment instructions before submitting a renewal.")
        with st.form("active_subscription_renewal_form", clear_on_submit=False):
            _active_renew_tier = choose_plan(None if st.session_state.get("base_plan_missing") else _sub_tier, "active_renewal")
            _active_renew_method = "STC Pay (QR)"
            _active_renew_reference = st.text_input("Transaction / payment reference", key="active_renewal_reference")
            _active_renew_receipt = st.file_uploader(
                "Payment receipt (PNG, JPG, JPEG or PDF)",
                type=["png", "jpg", "jpeg", "pdf"],
                key="active_renewal_receipt",
            )
            _active_renew_submit = st.form_submit_button("Request renewal review", type="primary")
        if _active_renew_submit:
            if _active_renew_tier is None:
                st.warning("Choose a base plan.")
            elif not str(_active_renew_reference or "").strip():
                st.warning("Enter the payment transaction/reference. The uploaded receipt is supplementary; the reference is retained with the renewal request for durable review.")
            else:
                try:
                    _active_proof_base64, _active_proof_type = _encode_renewal_proof(_active_renew_receipt)
                except ValueError as _proof_exc:
                    st.warning(str(_proof_exc))
                    _active_proof_base64, _active_proof_type = None, None
                    _active_proof_invalid = True
                else:
                    _active_proof_invalid = False
                if not _active_proof_invalid:
                    try:
                        _active_renew_result = edge_renew_request(
                            st.session_state.get("current_user", ""),
                            st.session_state.get("remote_session_token", ""),
                            {
                                "tier": _active_renew_tier,
                                "payment_method": _active_renew_method,
                                "transaction_id": str(_active_renew_reference or "").strip(),
                                "proof_base64": _active_proof_base64,
                                "proof_content_type": _active_proof_type,
                            },
                        )
                        st.success(f"Renewal request submitted for administrator review (reference {_active_renew_result.get('request_id', 'created')}). Any uploaded receipt is saved in private storage. Your current access remains governed by its expiry.")
                    except Exception as _active_renew_exc:
                        st.error("Renewal request could not be submitted. Your current account and data remain unchanged.")
                        st.caption(f"Renewal diagnostic: {type(_active_renew_exc).__name__}: {_active_renew_exc}")

# Consolidated platform surfaces remain inside the same application shell.
if _shell_surface:
    if _shell_surface == "unified":
        render_unified_workspace(
            selected_module,
            str(st.session_state.get("user_tier", "Starter Tier")),
            st.session_state.get("current_user", "unknown"),
        )
        _shoir_module_stop()
    if _shell_surface == "universal":
        from shoir_universal_engine import render_universal_engine_surface
        render_universal_engine_surface(
            selected_module,
            str(st.session_state.get("user_tier", "Starter Tier")),
            st.session_state.get("current_user", "unknown"),
        )
        _shoir_module_stop()
    render_shell_surface(
        _shell_surface,
        st.session_state.get("current_user", "unknown"),
        str(tier_val),
        selected_module,
        allowed_modules,
        is_admin=is_admin,
    )
    if _shell_surface not in ACCOUNT_PAGES:  # Those are shown by this file, further down.
        _shoir_module_stop()

# Platform-surface fallbacks kept for old session state/deep links.
if st.session_state.get("selected_nav") in {"Edit Account", "Become an affiliate", "Feedback"}:
    current_view = st.session_state["selected_nav"]
else:
    current_view = "Dashboard"

# Shared status/workflow context is now the first layer above every specialist module.
try:
    render_post_module_context(
        selected_module,
        st.session_state.get("current_user", "unknown"),
        str(tier_val),
    )
except Exception as _shell_context_error:
    st.warning("Unified workspace context is temporarily unavailable; the specialist module remains available.")
    with st.expander("Shell diagnostic", expanded=False):
        st.code(f"{type(_shell_context_error).__name__}: {_shell_context_error}")

# Universal Value Evidence — every specialist module gets a task-specific value pulse.
# Reference times are planning assumptions until the user calibrates them to the real operation.
try:
    ensure_value_evidence_db()
    render_value_pulse(
        str(selected_module),
        st.session_state.get("current_user", "unknown"),
    )
except Exception as _value_engine_error:
    st.caption("Value Evidence Engine is temporarily unavailable; the engineering module remains available.")
    with st.expander("Value engine diagnostic", expanded=False):
        st.code(f"{type(_value_engine_error).__name__}: {_value_engine_error}")

def _render_pretty_result(value, title="Result", key_prefix="result"):
    """Present structured engineering output as cards/tables/charts instead of raw JSON."""
    st.markdown(f"### {html.escape(title)}")
    if isinstance(value, dict):
        scalars={k:v for k,v in value.items() if not isinstance(v,(dict,list,pd.DataFrame,np.ndarray))}
        frames={k:v for k,v in value.items() if isinstance(v,pd.DataFrame)}
        nested={k:v for k,v in value.items() if isinstance(v,(dict,list))}
        if scalars:
            cols=st.columns(min(4,max(1,len(scalars))))
            for i,(k,v) in enumerate(scalars.items()):
                if isinstance(v,(float,np.floating)): display=f"{v:,.3f}"
                elif isinstance(v,(int,np.integer)): display=f"{v:,}"
                else: display=str(v)
                cols[i%len(cols)].metric(str(k).replace("_"," ").title(),display)
        for name,df in frames.items():
            st.markdown(f"**{str(name).replace('_',' ').title()}**")
            st.dataframe(df,use_container_width=True,hide_index=True)
            _render_result_chart(df,str(name).replace("_"," ").title(),f"{key_prefix}_{name}")
        if nested:
            with st.expander("🔎 Detailed diagnostics",expanded=False):
                for name,val in nested.items():
                    st.markdown(f"**{str(name).replace('_',' ').title()}**")
                    if isinstance(val,dict):
                        st.dataframe(pd.json_normalize(val),use_container_width=True,hide_index=True)
                    else:
                        st.dataframe(pd.DataFrame(val) if isinstance(val,list) else pd.DataFrame([val]),use_container_width=True,hide_index=True)
    elif isinstance(value,pd.DataFrame):
        st.dataframe(value,use_container_width=True,hide_index=True)
        _render_result_chart(value,title,key_prefix)
    else:
        st.write(value)

def _render_result_chart(df,title,key_prefix):
    if not isinstance(df,pd.DataFrame) or df.empty: return
    # Manual chart controls stay available, but the universal visualization
    # contract is always the first fallback so categorical/unknown results
    # never silently become graph-less.
    try:
        from shoir_live_visuals import ensure_visualization_suite
        auto_suite=ensure_visualization_suite(df, context=title, max_figures=1)
    except Exception:
        auto_suite=[]
    nums=[x for x in df.columns if pd.api.types.is_numeric_dtype(df[x])]
    if not nums:
        if auto_suite:
            st.plotly_chart(auto_suite[0][1],use_container_width=True,config={"displayModeBar":False,"responsive":True})
        return
    y=st.selectbox("Metric",nums,key=f"{key_prefix}_metric")
    xs=[x for x in df.columns if x!=y]
    x=st.selectbox("X-axis / category",xs,key=f"{key_prefix}_x") if xs else None
    kind=st.selectbox("Chart",["Auto","Bar","Line","Scatter"],key=f"{key_prefix}_chart")
    if kind=="Auto":
        if auto_suite:
            st.plotly_chart(auto_suite[0][1],use_container_width=True,config={"displayModeBar":False,"responsive":True})
        return
    plot=df[[x,y]].dropna() if x else df[[y]].dropna()
    if plot.empty:
        if auto_suite:
            st.plotly_chart(auto_suite[0][1],use_container_width=True,config={"displayModeBar":False,"responsive":True})
        return
    fig=px.line(plot,x=x,y=y,markers=True,title=title) if kind=="Line" and x else px.scatter(plot,x=x,y=y,title=title) if kind=="Scatter" and x else px.bar(plot,x=x,y=y,title=title) if x else px.bar(plot,y=y,title=title)
    fig.update_layout(height=340,margin=dict(l=10,r=10,t=55,b=10))
    st.plotly_chart(fig,use_container_width=True,config={"displayModeBar":False,"responsive":True})

# =====================================================================
# UNIVERSAL MODULE PARITY — PREPARE
# ---------------------------------------------------------------------
# Every module receives the same import / validation / editable-data entry
# point. The specialized module renderer remains untouched and can consume
# its own canonical tables/results as before.
# =====================================================================
if (
    st.session_state.get("authenticated")
    and st.session_state.get("current_user")
    and st.session_state.get("selected_nav", "Dashboard") == "Dashboard"
):
    try:
        render_universal_module_parity(str(selected_module), phase="prepare")
    except Exception as exc:
        st.warning("Universal Module Studio could not render the preparation surface; the selected module remains available.")
        with st.expander("Module parity diagnostic"):
            st.code(failure_text("Module parity", exc))

# =====================================================================
# COMMERCIAL ENGINEERING EXPERIENCE LAYER
# ---------------------------------------------------------------------
try:
    _commercial_frames = [
        value for value in st.session_state.values()
        if isinstance(value, pd.DataFrame) and not value.empty
    ]
    _commercial_df = _commercial_frames[0] if _commercial_frames else pd.DataFrame()
    if str(selected_module) != "Venture Studio":
        render_module_enrichment(
            str(selected_module),
            str(st.session_state.get("user_tier", "Starter Tier")),
            st.session_state.get("current_user", "unknown"),
            _commercial_df,
        )
except Exception as _commercial_error:
    st.caption(f"Integrated workspace enrichment unavailable: {_commercial_error}")

# Non-stopping modules reach this common tail after rendering their result.
try:
    render_value_receipt(
        st.session_state.get("selected_module", "Default"),
        st.session_state.get("current_user", "unknown"),
    )
except Exception:
    pass

# =====================================================================
# AUTOSAVE LAST KNOWN USER WORKSPACE STATE
# =====================================================================
save_and_report(_workspace_ribbon)

# =====================================================================
# PLATFORM EXCELLENCE HUB — unified cross-cutting command center
# =====================================================================
if st.session_state.get("selected_nav") == "🚀 160 Operating System":
    render_160_command_center(
        st.session_state.get("current_user", "unknown"),
        st.session_state.get("user_tier", "Starter Tier"),
    )
    _shoir_module_stop()

if st.session_state.get("selected_nav") == "✨ Excellence Hub":
    render_platform_excellence_hub(
        st.session_state.get("current_user", "unknown"),
        st.session_state.get("user_tier", "Starter Tier"),
    )
    _shoir_module_stop()

st.sidebar.markdown("---")
if st.sidebar.button("Lock / Logout Workspace"):
    sign_out(edge_logout, log_audit)
elif selected_module in ["Autonomous Cognitive Operations & Zero-Knowledge Mesh (ACO-ZKMS)", "⚡ ACO-ZKMS Master Engine"]:
    st.markdown("### ⚡ By-Product Exchange Study (ACO-ZKMS)")
    st.markdown("List plants and their by-products, then find a price that shares the gain from an exchange between two of them.")
    st.info(
        "Zero-knowledge proofs, encrypted sharing between companies and live plant data are not available here. Everything on this page is typed in by you and visible to you. "
        "To keep a cost confidential, agree the price through a neutral party instead of entering it."
    )

    st.markdown("**Plants and by-products** (starts with sample data)")
    zkm_columns = ["Node ID", "Sector", "Byproduct Output"]
    zkm_start = pd.DataFrame([
        ["PLANT_A", "Petrochemical refining", "Steam at 140 C"],
        ["PLANT_B", "Metal foundry", "Aluminium dross"],
    ], columns=zkm_columns)
    if isinstance(st.session_state.get("zkm_nodes"), pd.DataFrame):
        zkm_start = st.session_state["zkm_nodes"].reindex(columns=zkm_columns)
    zkm_nodes = _editable_table(zkm_start, "zkm_plants")

    st.markdown("**Price for one exchange**")
    col_z1, col_z2 = st.columns(2)
    with col_z1:
        zkm_disposal = st.number_input("Supplier's Disposal Cost ($ per tonne)", 0.0, value=40.0, step=5.0, key="zkm_disposal")
        zkm_virgin = st.number_input("Buyer's Cost of New Material ($ per tonne)", 0.0, value=100.0, step=5.0, key="zkm_virgin")
    with col_z2:
        zkm_moving = st.number_input("Moving and Treatment Cost, paid by the Buyer ($ per tonne)", 0.0, value=60.0, step=5.0, key="zkm_moving")
        zkm_share = st.slider("Supplier's Share of the Gain (%)", 0, 100, 50, 5, key="zkm_share", help="50% is the Nash bargaining solution for two equally strong parties.")
    exchange = calc.byproduct_exchange(zkm_disposal, zkm_virgin, zkm_moving, zkm_share)
    if exchange["price"] is None:
        st.warning(f"The exchange loses ${-exchange['gain']:,.2f} per tonne, so no price helps both plants." if exchange["gain"] < 0 else "The exchange has no gain to share.")
    else:
        zkm_m1, zkm_m2, zkm_m3 = st.columns(3)
        zkm_m1.metric("Price Paid by the Buyer", f"${exchange['price']:,.2f} / t")
        zkm_m2.metric("Supplier Gains", f"${exchange['supplier_gain']:,.2f} / t")
        zkm_m3.metric("Buyer Gains", f"${exchange['buyer_gain']:,.2f} / t")
        st.caption("Gain = disposal cost + new material cost - moving and treatment cost. A negative price means the supplier pays the buyer to take the material. Permits, quality and contract costs are not included.")

    st.download_button(
        "📥 Download Study (.zip)",
        _zip_bundle({
            "plants.csv": safe_csv(zkm_nodes, index=False),
            "exchange.json": json.dumps({"disposal_cost": zkm_disposal, "new_material_cost": zkm_virgin, "moving_cost": zkm_moving, "supplier_share_pct": zkm_share, **exchange}, indent=2),
        }),
        "byproduct_exchange_study.zip", "application/zip", use_container_width=True, key="zkm_export_btn",
    )
elif selected_module in ["Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)", "🔄 Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)"]:
    st.markdown("### 🔄 Prediction Check (AE-FRESM)")
    st.markdown("Test your own predictions against measurements. A result outside the tolerance contradicts the prediction. A result inside it does not prove the prediction.")
    st.info("The page runs no experiment and reads no sensor. Enter values that you measured. It does not rewrite equations or correct a model.")

    if "fresm_experiments" not in st.session_state:
        st.session_state["fresm_experiments"] = pd.DataFrame(columns=["Experiment ID", "Isomorphism Pair", "Stress Intensity", "Drift Status", "Status"])
    if "aegis_global_log" not in st.session_state:
        st.session_state["aegis_global_log"] = []

    # The two predicted values are textbook results, worked out here so that they cannot drift from their formulas.
    # The measured values are made-up sample numbers.
    fresm_alpha, fresm_load = 0.3, 0.8
    st.markdown("**Predictions and measurements** (starts with sample data)")
    st.caption("Predicted values: smoothing with weight alpha leaves alpha / (2 - alpha) of the variance of uncorrelated demand, and an M/M/1 queue at load rho waits rho / (1 - rho) service times in the queue. The measured values are sample numbers, not measurements.")
    fresm_table = _editable_table(pd.DataFrame([
        [f"Smoothing uncorrelated demand with alpha {fresm_alpha} leaves this % of its variance", round(100 * fresm_alpha / (2 - fresm_alpha), 1), 19.1, 10.0],
        [f"At {fresm_load:.0%} load, the average wait in an M/M/1 queue is this many service times", round(fresm_load / (1 - fresm_load), 2), 5.2, 10.0],
    ], columns=["Prediction", "Predicted value", "Measured value", "Tolerance (+/- %)"]), "fresm_predictions")
    fresm_notes = st.text_area("Notes on method and data source", key="fresm_notes")
    try:
        fresm_result = calc.check_predictions(fresm_table.to_dict("records"))
    except ValueError as exc:
        fresm_result = None
        st.error(str(exc))
    if fresm_result is not None:
        fresm_m1, fresm_m2 = st.columns(2)
        fresm_m1.metric("Predictions Checked", len(fresm_result))
        fresm_m2.metric("Contradicted", int((fresm_result["Result"] == "Contradicted").sum()))
        st.dataframe(fresm_result.round({"Error (%)": 1}), use_container_width=True, hide_index=True)
        fresm_files = {"prediction_check.csv": safe_csv(fresm_result, index=False), "notes.txt": fresm_notes}

        # Rows and text that a user entered in an earlier version of this page.
        if len(st.session_state["fresm_experiments"]):
            with st.expander("Entries from an earlier version of this page (their status was typed in, not tested)"):
                st.dataframe(st.session_state["fresm_experiments"], use_container_width=True, hide_index=True)
            fresm_files["earlier_entries.csv"] = safe_csv(st.session_state["fresm_experiments"], index=False)
        st.download_button("📥 Download Check (.zip)", _zip_bundle(fresm_files), "prediction_check.zip", "application/zip", use_container_width=True, key="fresm_export_btn")
elif selected_module in ["Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)", "🔌 Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)"]:
    import streamlit as st
    import pandas as pd
    import numpy as np
    import io
    import zipfile
    import json
    import time

    st.markdown("### 🔌 Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)")
    st.markdown("Record analogies between other fields and industrial engineering problems, and turn them into a draft paper outline with a starter script. The page searches no literature and proves nothing: every mapping is your own hypothesis until you test it. The starting rows are sample data.")

    if 'ucmie_domains_registry' not in st.session_state:
        st.session_state['ucmie_domains_registry'] = pd.DataFrame([
            {"Domain": "Fluid mechanics", "Core Topology": "Navier-Stokes turbulence", "Math Signature": "Nonlinear partial differential equation", "Active": True},
            {"Domain": "Macroeconomics", "Core Topology": "General equilibrium", "Math Signature": "Leontief input-output system", "Active": True},
            {"Domain": "Neuroscience", "Core Topology": "Spike propagation", "Math Signature": "Poisson point process", "Active": True},
            {"Domain": "Evolutionary biology", "Core Topology": "Fitness landscape", "Math Signature": "Wright-Fisher Markov chain", "Active": True},
        ])

    if 'ucmie_isomorphism_pairs' not in st.session_state:
        st.session_state['ucmie_isomorphism_pairs'] = [
            {"Match ID": "ISO_01", "Source Domain": "Fluid mechanics", "Target IE Problem": "Multi-echelon supply chain bottleneck", "Structural Homology": "Viscosity compared with inventory lead time", "Evidence": "None yet (sample row)"},
        ]

    if 'ucmie_generated_artifacts' not in st.session_state:
        st.session_state['ucmie_generated_artifacts'] = {}

    if 'aegis_global_log' not in st.session_state:
        st.session_state['aegis_global_log'] = []

    def log_ucmie_event(status):
        st.session_state['aegis_global_log'].append({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "module": "UCMIE",
            "status": status
        })

    # Advanced Multi-Tab Architecture
    tab_strip, tab_match, tab_trans, tab_gen, tab_export = st.tabs([
        "🔬 Fields and Their Mathematics",
        "🔗 Analogy Register",
        "🔄 Reformulation Notes",
        "📝 Draft Paper & Starter Script",
        "📦 Export"
    ])

    with tab_strip:
        st.markdown("**Fields and Their Mathematics**")
        st.markdown("List each field and the mathematical structure you want to borrow from it.")

        domain_df = st.session_state['ucmie_domains_registry']
        edited_domains = keeping_editor(domain_df, num_rows="dynamic", use_container_width=True, key="ucmie_domain_editor_v10")
        st.session_state['ucmie_domains_registry'] = edited_domains

        with st.form("inject_domain_form_v10"):
            st.markdown("**Add a Field**")
            col_d1, col_d2, col_d3 = st.columns(3)
            with col_d1:
                new_dom_name = st.text_input("Discipline Name", placeholder="e.g., Climatology")
            with col_d2:
                new_dom_topo = st.text_input("Core Topology", placeholder="e.g., Lorenz Attractor Chaos")
            with col_d3:
                new_dom_sig = st.text_input("Mathematical Signature", placeholder="e.g., Non-linear ODE Matrix")
            
            submitted_domain = st.form_submit_button("Add Field", use_container_width=True)
            if submitted_domain and new_dom_name:
                new_row = {"Domain": new_dom_name, "Core Topology": new_dom_topo, "Math Signature": new_dom_sig, "Active": True}
                st.session_state['ucmie_domains_registry'] = pd.concat([st.session_state['ucmie_domains_registry'], pd.DataFrame([new_row])], ignore_index=True)
                log_ucmie_event(f"Injected domain: {new_dom_name}")
                shoir_notices.success(f"Added {new_dom_name}.")
                st.rerun()

    with tab_match:
        st.markdown("**Analogy Register**")
        st.markdown("Write down which part of another field's model corresponds to which part of an industrial engineering problem, and what supports it.")

        selected_target_ie = st.selectbox("Select Target Operations Research / IE Problem", [
            "Global Supply Chain Network Re-Routing & Bullwhip Dampening",
            "Stochastic Assembly Line Balancing with Dynamic Bottlenecks",
            "Multi-Warehouse Inventory Control under Demand Shocks",
            "Carbon-Aware Facilities Allocation & Green Logistics Network"
        ])

        st.info("Automatic matching is not available. No paper database is connected and no similarity score is calculated.")

        st.markdown("**Recorded Analogies**")
        iso_df = pd.DataFrame(st.session_state['ucmie_isomorphism_pairs'])
        st.dataframe(iso_df, use_container_width=True)

        with st.form("custom_iso_form_v10"):
            st.markdown("**Add an Analogy**")
            col_i1, col_i2 = st.columns(2)
            with col_i1:
                custom_source = st.text_input("Source Academic Field", placeholder="e.g., Astrophysics")
                custom_homology = st.text_input("Structural Homology Description", placeholder="e.g., Gravitational Lensing $\\leftrightarrow$ Demand Pooling")
            with col_i2:
                custom_conf = st.text_input("Evidence (reference, derivation or test result)", placeholder="Leave blank if there is none yet")
            
            submitted_iso = st.form_submit_button("Add Analogy", use_container_width=True)
            if submitted_iso and custom_source:
                new_id = f"ISO_{len(st.session_state['ucmie_isomorphism_pairs'])+1:02d}"
                st.session_state['ucmie_isomorphism_pairs'].append({
                    "Match ID": new_id, "Source Domain": custom_source, "Target IE Problem": selected_target_ie,
                    "Structural Homology": custom_homology, "Evidence": custom_conf.strip() or "None yet"
                })
                shoir_notices.success(f"Added {new_id}.")
                st.rerun()

    with tab_trans:
        st.markdown("**Reformulation Notes**")
        st.markdown("Write the original equation and your own operations-research version side by side. Both go into the export. Translating a proof automatically is not available.")

        col_t1, col_t2 = st.columns(2)
        with col_t1:
            source_equation = st.text_area("Original equation or theorem", key="ucmie_source_equation", placeholder="For example, the diffusion equation and its boundary conditions")
        with col_t2:
            target_or = st.selectbox("Target model type", [
                "Mixed-Integer Linear Programming (MILP)",
                "Markov Decision Process (MDP)",
                "Quadratic inventory control",
                "Queueing network"
            ])
            reformulation = st.text_area("Your objective, variables and constraints", key="ucmie_reformulation")
        st.caption("To solve a linear or integer model, use MILP Solvers. This page has no quantum computer or quantum simulator.")

    with tab_gen:
        st.markdown("**Draft Paper Outline and Starter Script**")
        st.warning("The files made here are an unverified draft for you to complete. Nothing in them has been proved or tested.")

        paper_title = st.text_input("Working Title", value="An Analogy Between Fluid Flow and Supply Chain Demand Amplification")
        target_journal = st.text_input("Target Journal (optional)")

        if st.button("Create draft and starter script", type="primary", use_container_width=True, key="ucmie_create_draft_btn"):
            st.session_state['ucmie_generated_artifacts'] = {
                "latex": calc.draft_paper_latex(
                    paper_title, st.session_state['ucmie_isomorphism_pairs'],
                    journal=target_journal, source_equation=source_equation, reformulation=reformulation,
                ),
                "code": calc.draft_smoothing_script(paper_title),
                "title": paper_title,
            }
            log_ucmie_event("Created a draft paper outline and starter script")

        if 'latex' in st.session_state['ucmie_generated_artifacts']:
            with st.expander("Draft LaTeX source", expanded=False):
                st.code(st.session_state['ucmie_generated_artifacts']['latex'], language="latex")
            with st.expander("Starter Python script", expanded=False):
                st.code(st.session_state['ucmie_generated_artifacts']['code'], language="python")

    with tab_export:
        st.markdown("**Export**")
        st.markdown("Download your tables, the draft LaTeX source and the starter script in one .zip file.")

        if 'latex' in st.session_state['ucmie_generated_artifacts']:
            artifacts = st.session_state['ucmie_generated_artifacts']
            domains_csv = safe_csv(st.session_state['ucmie_domains_registry'], index=False).encode('utf-8')
            iso_csv = safe_csv(pd.DataFrame(st.session_state['ucmie_isomorphism_pairs']), index=False).encode('utf-8')
            
            manifest = json.dumps({
                "status": "Unverified draft. Nothing in this bundle has been proved or tested.",
                "paper_title": artifacts['title'],
                "active_domains": len(st.session_state['ucmie_domains_registry']),
                "isomorphism_pairs": len(st.session_state['ucmie_isomorphism_pairs'])
            }, indent=4).encode('utf-8')

            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("draft_paper.tex", artifacts['latex'].encode('utf-8'))
                zf.writestr("starter_script.py", artifacts['code'].encode('utf-8'))
                zf.writestr("domain_topology_registry.csv", domains_csv)
                zf.writestr("isomorphism_pairs.csv", iso_csv)
                zf.writestr("ucmie_master_manifest.json", manifest)

            st.download_button(
                label="📥 Download Draft Bundle (.zip)",
                data=zip_buffer.getvalue(),
                file_name="shoir_ie_ucmie_draft_bundle.zip",
                mime="application/zip",
                type="primary",
                use_container_width=True
            )
        else:
            st.info("Create the draft in the previous tab first.")
elif selected_module in ["Edge-Connected IoT Digital Twin Bridge", "🔌 Edge-Connected IoT Digital Twin Bridge"]:
    st.markdown("### 🔌 Edge IoT Bridge Planner")
    st.markdown("Write down the gateway, sensor tags and alarm rules for a digital twin, check readings that you paste in, and export the plan for your automation team.")
    st.info("No gateway is connected. The page opens no connection, receives no live values and sends nothing to a controller. Rules here are a written plan: put them into your PLC or gateway yourself.")

    if "iot_custom_protocols" not in st.session_state:
        st.session_state["iot_custom_protocols"] = {}
    if "iot_control_rules" not in st.session_state:
        st.session_state["iot_control_rules"] = []

    tab_iot_ingest, tab_iot_tags, tab_iot_control, tab_iot_export = st.tabs(["📡 Gateway", "🏷️ Tags & Readings", "⚙️ Alarm Rules", "📦 Export"])

    with tab_iot_ingest:
        edge_protocols = ["MQTT", "OPC UA", "WebSocket", "Modbus TCP"]
        edge_protocols += [name for name in st.session_state["iot_custom_protocols"] if name not in edge_protocols]
        col_i1, col_i2 = st.columns(2)
        with col_i1:
            selected_protocol = st.selectbox("Protocol", edge_protocols, key="edge_protocol")
            broker_endpoint = st.text_input("Gateway Address", placeholder="mqtts://gateway.example.com:8883", key="edge_endpoint")
        with col_i2:
            topic_subscription = st.text_input("Topic or Node Namespace", placeholder="factory/line-4/telemetry", key="edge_topic")
            sampling_rate_hz = st.slider("Sampling Rate (Hz)", 1, 200, 25, 1, key="edge_sampling_rate")
        st.caption("Do not enter a password or key here. The address is saved with your workspace.")
        with st.form("new_protocol_form", clear_on_submit=True):
            new_p_name = st.text_input("Add another protocol")
            if st.form_submit_button("Add Protocol") and new_p_name.strip():
                st.session_state["iot_custom_protocols"][new_p_name.strip()] = {}
                st.rerun()

    with tab_iot_tags:
        st.markdown("**Sensor tags** (starts with sample data). Type a reading in the last column to check it.")
        edge_columns = ["Tag ID", "Name", "Unit", "Target Min", "Target Max"]
        edge_start = pd.DataFrame([
            ["TAG_TEMP_01", "Reactor temperature", "C", 80.0, 120.0],
            ["TAG_PRESS_02", "Hydraulic pressure", "psi", 1500.0, 2200.0],
            ["TAG_VIB_03", "Spindle vibration", "mm/s", 0.1, 2.5],
        ], columns=edge_columns)
        if isinstance(st.session_state.get("iot_sensor_tags"), pd.DataFrame):
            edge_start = st.session_state["iot_sensor_tags"].reindex(columns=edge_columns)
        edge_tags = _editable_table(edge_start.assign(Reading=pd.Series(np.nan, index=edge_start.index, dtype=float)), "edge_tags")
        edge_numbers = edge_tags[["Target Min", "Target Max", "Reading"]].apply(pd.to_numeric, errors="coerce")
        edge_status = np.select(
            [edge_numbers["Reading"].isna(), edge_numbers.isna().any(axis=1), edge_numbers["Reading"].between(edge_numbers["Target Min"], edge_numbers["Target Max"])],
            ["No reading entered", "Limit missing", "Within limits"], "Outside limits",
        )
        edge_checked = edge_tags.assign(Status=edge_status)
        st.dataframe(edge_checked, use_container_width=True, hide_index=True)

    with tab_iot_control:
        if st.session_state["iot_control_rules"]:
            st.dataframe(pd.DataFrame(st.session_state["iot_control_rules"]).drop(columns="Status", errors="ignore"), use_container_width=True, hide_index=True)
        else:
            st.info("No rules yet. Example: if spindle vibration is above 2.0 mm/s, slow the spindle by 20%.")
        with st.form("new_rule_form", clear_on_submit=True):
            col_r1, col_r2 = st.columns(2)
            rule_cond = col_r1.text_input("Condition")
            rule_act = col_r2.text_input("Action for the controller")
            if st.form_submit_button("Add Rule") and rule_cond.strip() and rule_act.strip():
                st.session_state["iot_control_rules"].append({"Rule ID": f"RULE_{len(st.session_state['iot_control_rules']) + 1:02d}", "Condition": rule_cond.strip(), "Action": rule_act.strip()})
                st.rerun()
        st.caption("Test each rule on the real controller before relying on it. Safety shutdowns belong in a rated safety system, not in a rule list.")

    with tab_iot_export:
        st.download_button(
            "📥 Download Plan (.zip)",
            _zip_bundle({
                "sensor_tags.csv": safe_csv(edge_checked, index=False),
                "alarm_rules.json": json.dumps(st.session_state["iot_control_rules"], indent=2, ensure_ascii=False),
                "gateway.json": json.dumps({"protocol": selected_protocol, "address": broker_endpoint, "topic": topic_subscription, "sampling_rate_hz": sampling_rate_hz, "status": "Plan only. No connection was made."}, indent=2, ensure_ascii=False),
            }),
            "edge_iot_plan.zip", "application/zip", use_container_width=True, key="edge_export_btn",
        )
elif selected_module == "Autonomous Parametric Surrogate Swarm":
    st.markdown("### 🐝 Policy Comparison (Parametric Surrogate Swarm)")
    st.markdown("Compare operating policies on cost and risk, and find the ones that no other policy beats on both.")
    st.info("This page runs no simulation and fits no surrogate model. Enter results from your own model, or produce them in Monte Carlo Sim, Industrial Simulation Lab or Experiment Engine.")

    surrogate_objectives = ["Expected cost ($)", "Risk exposure (%)"]
    st.markdown("**Policies** (starts with sample data). Lower is better in both columns.")
    surrogate_table = _editable_table(pd.DataFrame([
        ["Policy 1", 12450.0, 3.2], ["Policy 2", 13800.0, 1.5], ["Policy 3", 11200.0, 8.4], ["Policy 4", 15100.0, 0.8], ["Policy 5", 10900.0, 11.2], ["Policy 6", 13900.0, 3.5],
    ], columns=["Policy", *surrogate_objectives]), "surrogate_policies")
    try:
        surrogate_keep = calc.non_dominated(surrogate_table, surrogate_objectives)
    except ValueError as exc:
        st.session_state.pop("surrogate_pareto_df", None)
        st.error(str(exc))
    else:
        surrogate_result = surrogate_table.assign(**{"Pareto result": np.where(surrogate_keep, "Not dominated", "Dominated")})
        st.session_state["surrogate_pareto_df"] = surrogate_result
        st.metric("Policies Not Dominated", f"{sum(surrogate_keep)} of {len(surrogate_keep)}")
        st.dataframe(surrogate_result, use_container_width=True, hide_index=True)
        st.plotly_chart(px.scatter(surrogate_result, x=surrogate_objectives[0], y=surrogate_objectives[1], color="Pareto result", text="Policy", title="Cost and Risk by Policy", template="plotly_white").update_traces(textposition="top center"), use_container_width=True)
        st.caption("A policy is dominated when another one is at least as good on both measures and better on one. Choosing between the rest is a judgement about how much risk is worth.")
        st.download_button("📥 Download Comparison (CSV)", safe_csv(surrogate_result, index=False).encode("utf-8"), release_file_name("policy_comparison.csv"), "text/csv", use_container_width=True, key="surrogate_csv_btn")
elif selected_module == "Decentralized Cryptographic Reproducibility Vault":
    st.markdown("### 🔐 Reproducibility Record")
    st.markdown("Record the hash of each study file with your seed, solver and package versions, so a reader can check that they have the same files.")
    st.info(
        "The hashes show whether a file has changed. They do not show that the study is correct, and nothing here is certified by a journal or stored on a public ledger. "
        "For a dated public record, deposit the files in an archive such as Zenodo or OSF."
    )

    col_h1, col_h2 = st.columns(2)
    with col_h1:
        vault_seed = st.text_input("Random Seed(s)", key="vault_seed")
        vault_solver = st.text_input("Solver and Settings", placeholder="CBC 2.10, gap 0", key="vault_solver")
    with col_h2:
        vault_packages = st.text_area("Package Versions (one per line, name==version)", placeholder="numpy==2.2.0", key="vault_packages")
        vault_method = st.selectbox("Hash Method", list(calc.HASH_METHODS), key="vault_method")
    vault_files = st.file_uploader("Study Files (data, code, results)", accept_multiple_files=True, key="vault_uploads")
    if vault_files:
        vault_contents = {file.name: file.getvalue() for file in vault_files}
        if len(vault_contents) < len(vault_files):
            st.error("Two files have the same name. Rename one, because each name can be listed only once.")
        elif {"manifest.json", "verify_files.py"} & set(vault_contents):
            st.error("Rename any file called manifest.json or verify_files.py. The download uses those names.")
        else:
            vault_manifest = calc.reproducibility_manifest({"random_seed": vault_seed, "solver": vault_solver, "packages": vault_packages}, vault_contents, vault_method)
            vault_hashes = json.loads(vault_manifest)["files"]
            st.dataframe(pd.DataFrame({"File": list(vault_hashes), f"{vault_method} hash": list(vault_hashes.values())}), use_container_width=True, hide_index=True)
            st.markdown("**SHA-256 of the record itself**")
            st.code(calc.sha256_hex(vault_manifest), language="text")
            st.caption("Print this value in the paper. It lets a reader check that manifest.json was not changed.")
            st.download_button("📥 Download Record, Files and Check Script (.zip)", _zip_bundle({**vault_contents, "manifest.json": vault_manifest, "verify_files.py": calc.VERIFY_SCRIPT}), "reproducibility_record.zip", "application/zip", use_container_width=True, key="vault_export_btn")
            with st.expander("Check script (verify_files.py)"):
                st.code(calc.VERIFY_SCRIPT, language="python")
    else:
        st.caption("Add at least one file to create the record. Files are hashed in this session and are not kept.")
elif selected_module == "Automated Code-to-Formal-Proof Verifier":
    st.markdown("### 🛡️ Code Structure Check (Code-to-Formal-Proof Verifier)")
    st.markdown("Paste Python code to see its functions, branches, loops and the conditions it asserts.")
    st.info(
        "This page makes no proof. It reads the code without running it, and it cannot tell whether an assertion always holds or whether a mass balance is correct. "
        "To search for a failing case, test the function with a tool such as Hypothesis or CrossHair on your own computer."
    )
    verifier_source = st.text_area(
        "Python Code", key="verifier_source", height=220,
        value="def next_stock(stock, demand, capacity):\n    remaining = stock - demand\n    assert remaining >= 0, 'Demand is more than the stock'\n    return min(remaining, capacity)\n",
    )
    if verifier_source.strip():
        try:
            verifier_functions, verifier_assertions = calc.code_structure(verifier_source)
        except ValueError as exc:
            st.error(str(exc))
        else:
            verifier_m1, verifier_m2 = st.columns(2)
            verifier_m1.metric("Functions", len(verifier_functions))
            verifier_m2.metric("Conditions Asserted", len(verifier_assertions))
            st.dataframe(verifier_functions, use_container_width=True, hide_index=True)
            if verifier_assertions.empty:
                st.warning("The code asserts nothing, so a wrong value would pass through without an error.")
            else:
                st.markdown("**Conditions the code checks when it runs** (not proved)")
                st.dataframe(verifier_assertions, use_container_width=True, hide_index=True)
            st.download_button(
                "📥 Download Report (.zip)",
                _zip_bundle({"functions.csv": safe_csv(verifier_functions, index=False), "asserted_conditions.csv": safe_csv(verifier_assertions, index=False), "source.py": verifier_source}),
                "code_structure_report.zip", "application/zip", use_container_width=True, key="verifier_export_btn",
            )
elif selected_module == "Real-Time Quantum-Classical Hybrid Optimization Router":
    st.markdown("### ⚛️ Assignment Problem to QUBO (Quantum-Classical Router)")
    st.markdown("Turn a small one-to-one assignment into the QUBO form that quantum annealers and QAOA tools read, and compare with the exact answer.")
    st.info("No quantum computer or emulator is connected, so there is no quantum result, runtime or speed-up to show. Take the QUBO file to your provider's own tool.")

    st.markdown("**Cost of giving each job to each machine** (starts with sample data; change the size below)")
    qubo_size = st.slider("Jobs and Machines", 2, 8, 3, key="qubo_size")
    qubo_rng = np.random.default_rng(42)
    qubo_costs = st.data_editor(
        pd.DataFrame(qubo_rng.integers(1, 20, (qubo_size, qubo_size)), index=[f"Job {i + 1}" for i in range(qubo_size)], columns=[f"Machine {i + 1}" for i in range(qubo_size)]),
        use_container_width=True, key=f"qubo_costs_{qubo_size}",
    )
    try:
        qubo_result = calc.assignment_qubo(qubo_costs)
    except ValueError as exc:
        st.error(str(exc))
    else:
        qubo_m1, qubo_m2, qubo_m3 = st.columns(3)
        qubo_m1.metric("Lowest Total Cost", f"{qubo_result['minimum_cost']:,.2f}", delta="Exact, classical method", delta_color="off")
        qubo_m2.metric("Binary Variables", len(qubo_result["qubo"]))
        qubo_m3.metric("Penalty per Broken Rule", f"{qubo_result['penalty']:,.2f}")
        qubo_assignment = pd.DataFrame(qubo_result["assignment"], columns=["Job", "Machine"])
        st.dataframe(qubo_assignment, use_container_width=True, hide_index=True)
        st.caption(f"The lowest QUBO energy plus the constant {qubo_result['offset']:,.2f} equals the lowest total cost, so you can check an annealer's answer against the number above.")
        with st.expander("QUBO matrix (upper triangle)"):
            st.dataframe(qubo_result["qubo"], use_container_width=True)
        st.download_button(
            "📥 Download QUBO and Exact Answer (.zip)",
            _zip_bundle({
                "qubo_matrix.csv": safe_csv(qubo_result["qubo"]), "exact_assignment.csv": safe_csv(qubo_assignment, index=False),
                "about.json": json.dumps({"energy_constant": qubo_result["offset"], "penalty": qubo_result["penalty"], "exact_minimum_cost": qubo_result["minimum_cost"], "solved_by": "classical exact method"}, indent=2),
            }),
            "assignment_qubo.zip", "application/zip", use_container_width=True, key="qubo_export_btn",
        )
elif selected_module == "Automated Theory-to-Code Formalizer":
    st.markdown("### 🪄 Theory-to-Code Formalizer")
    st.markdown("Fill in one standard cost model and get it as code for seven modeling tools and as LaTeX.")
    st.info("The page does not read or interpret text. It writes this model only: lowest total cost, each quantity within its limits, and a minimum total quantity.")

    formal_note = st.text_area("Your hypothesis or problem in words (kept with the export)", key="formalizer_note")
    st.markdown("**Items** (starts with sample data)")
    formal_items = _editable_table(pd.DataFrame([
        ["Warehouse 1", 12.5, 0.0, 400.0], ["Warehouse 2", 18.2, 50.0, 500.0], ["Warehouse 3", 14.1, 0.0, 300.0],
    ], columns=["Item", "Cost per unit", "Minimum", "Maximum"]), "formalizer_items")
    col_p1, col_p2, col_p3 = st.columns(3)
    formal_total = col_p1.number_input("Required Total Quantity", 0.0, value=700.0, step=10.0, key="formalizer_required")
    formal_kind = col_p2.selectbox("Quantities", ["Continuous", "Integer", "Yes/no"], key="formalizer_kind", help="Yes/no items can only be 0 or 1, whatever limits the table shows.")
    formal_language = col_p3.selectbox("Language", calc.MODEL_LANGUAGES, key="formalizer_language")
    try:
        formal_code = calc.cost_model_code(formal_language, formal_items.to_dict("records"), formal_total, formal_kind)
    except ValueError as exc:
        st.error(str(exc))
    else:
        st.markdown(f"**Size:** {len(formal_items)} variables, 1 constraint and a lower and upper limit on each variable.")
        st.code(formal_code, language="julia" if "Julia" in formal_language else "python" if "Python" in formal_language else "text")
        st.caption("The PuLP version is run in this app's own tests. The other versions follow each tool's documentation and have not been run here, so check the first result by hand.")
        formal_domain = {"Continuous": r"\mathbb{R}", "Integer": r"\mathbb{Z}", "Yes/no": r"\{0, 1\}"}[formal_kind]
        formal_latex = "\n".join([
            r"\documentclass{article}", r"\usepackage{amsmath, amssymb}", r"\title{Cost Model}", r"\begin{document}", r"\maketitle",
            calc.latex_text(formal_note), "", r"\begin{align*}",
            r"\min\quad & \sum_{i \in I} c_i x_i \\",
            r"\text{subject to}\quad & \sum_{i \in I} x_i \ge R, \\",
            r"& l_i \le x_i \le u_i, \quad x_i \in " + formal_domain + r", \quad i \in I.",
            r"\end{align*}", r"\end{document}", "",
        ])
        formal_extension = "jl" if "Julia" in formal_language else "mod" if formal_language == "AMPL" else "py"
        st.download_button(
            "📥 Download Code, Data and LaTeX (.zip)",
            _zip_bundle({f"cost_model.{formal_extension}": formal_code, "items.csv": safe_csv(formal_items, index=False), "cost_model.tex": formal_latex}),
            "cost_model.zip", "application/zip", use_container_width=True, key="formalizer_export_btn",
        )
elif selected_module == "Adversarially Stressed Synthetic Industrial Twins":
    st.markdown("### 🌪️ Stressed Synthetic Data Generator")
    st.markdown("Generate simulated demand and stock data that includes disruptions, for testing a method before you have real data.")
    _render_shock_simulation("synthetic_twin", [
        ["Port closure", 15, 24, 0.0, -60.0],
        ["Panic buying", 45, 50, 80.0, 0.0],
    ])
elif selected_module == "Evidence Degradation & Decision-Readiness Lab":
    import streamlit as st
    import pandas as pd
    import numpy as np
    import json
    import io
    import zipfile

    st.markdown("### 🧭 Evidence Degradation & Decision-Readiness Lab")
    st.markdown(
        "A controlled research module for testing how evidence quality and operating stress affect industrial decision reliability."
    )

    active_study_id = st.session_state.get("sx_research_study_id")
    active_protocol = load_research_protocol(active_study_id, owner=st.session_state.current_user) if active_study_id else None
    if active_protocol is None:
        studies = list_research_studies(st.session_state.current_user)
        if not studies.empty:
            preferred = studies[studies["Title"].astype(str).str.contains(
                "Decision-Readiness Boundary", case=False, na=False
            )]
            if not preferred.empty:
                active_study_id = str(preferred.iloc[0]["Study ID"])
                active_protocol = load_research_protocol(active_study_id, owner=st.session_state.current_user)
                st.session_state["sx_research_study_id"] = active_study_id

    if active_protocol:
        st.success(
            "Linked study: " + str(active_protocol["title"]) +
            " · " + str(active_protocol["research_id"])
        )
    else:
        st.warning("No research study is selected. Open Experiment Lab → Studies & Recovery first.")

    tab_design, tab_run, tab_results, tab_export = st.tabs([
        "🧪 Experiment Design",
        "▶️ Controlled Run",
        "📊 Results",
        "📦 Export"
    ])

    with tab_design:
        st.markdown("#### Experimental factors")
        c1, c2 = st.columns(2)
        with c1:
            completeness = st.slider(
                "Evidence completeness (%)", 25, 100, 100, 5,
                key="edrb_completeness"
            )
            freshness = st.select_slider(
                "Evidence freshness delay (hours)",
                options=[0, 1, 6, 12, 24, 48],
                value=0,
                key="edrb_freshness"
            )
            conflict = st.slider(
                "Evidence conflict (%)", 0, 50, 0, 5,
                key="edrb_conflict"
            )
        with c2:
            uncertainty = st.slider(
                "Evidence uncertainty (%)", 0, 60, 0, 5,
                key="edrb_uncertainty"
            )
            shock = st.slider(
                "Operational shock severity", 0.0, 3.0, 0.0, 0.5,
                key="edrb_shock"
            )
            seed = st.number_input(
                "Random seed", 0, 2147483647, 2026, 1,
                key="edrb_seed"
            )

        st.markdown("#### Decision definition")
        decision_type = st.selectbox(
            "Industrial decision",
            [
                "Next-shift production target",
                "Capacity allocation",
                "Inventory replenishment"
            ],
            key="edrb_decision_type"
        )
        baseline_policy = st.selectbox(
            "Baseline decision policy",
            [
                "Evidence-following policy",
                "Historical-average policy"
            ],
            key="edrb_baseline"
        )

        st.info(
            "The readiness boundary is not pre-set. The experiment records evidence conditions and realized decision regret; the boundary is estimated later from the observed data."
        )

        design_summary = pd.DataFrame([
            ["Evidence completeness", completeness, "%"],
            ["Evidence freshness", freshness, "hours delayed"],
            ["Evidence conflict", conflict, "%"],
            ["Evidence uncertainty", uncertainty, "%"],
            ["Operational shock", shock, "severity"],
            ["Decision", decision_type, ""],
            ["Baseline", baseline_policy, ""]
        ], columns=["Factor", "Value", "Unit"])
        st.dataframe(design_summary, use_container_width=True, hide_index=True)

    with tab_run:
        st.markdown("#### Controlled experiment")
        r1, r2, r3 = st.columns(3)
        scenario_count = r1.number_input(
            "Scenarios", 20, 5000,
            int((active_protocol or {}).get("sample_size", 200)), 20,
            key="edrb_scenarios"
        )
        replications = r2.number_input(
            "Replications / scenario", 1, 200,
            int((active_protocol or {}).get("replications", 20)), 1,
            key="edrb_reps"
        )
        holdout_fraction = r3.slider(
            "Held-out fraction", 0.10, 0.40, 0.20, 0.05,
            key="edrb_holdout"
        )

        if st.button(
            "🚀 Run Controlled Evidence Experiment",
            type="primary",
            use_container_width=True,
            key="edrb_run"
        ):
            rng = np.random.default_rng(int(seed))
            n = int(scenario_count) * int(replications)

            # Generate a controlled industrial state with several evidence channels.
            latent_demand = np.clip(rng.normal(120.0, 15.0, n), 50.0, 220.0)
            latent_capacity = np.clip(rng.normal(125.0, 10.0, n), 80.0, 170.0)
            latent_quality_risk = np.clip(rng.normal(8.0, 2.0, n), 0.0, 20.0)
            latent_energy_limit = np.clip(rng.normal(130.0, 10.0, n), 90.0, 170.0)

            # Controlled evidence degradation.
            evidence = latent_demand.copy()
            if int(freshness) > 0:
                evidence = evidence - (rng.normal(0.0, 7.0, n) * min(float(freshness) / 24.0, 2.0))
            evidence += rng.normal(
                0.0,
                np.maximum(0.5, latent_demand * float(uncertainty) / 100.0),
                n
            )

            missing = rng.random(n) > (float(completeness) / 100.0)
            evidence[missing] = np.nan

            # Apply a balanced contradictory evidence signal. The previous
            # reflection rule could preserve absolute error, making the conflict
            # factor statistically degenerate for many scenarios.
            evidence, conflict_mask = apply_evidence_conflict(
                latent_demand,
                evidence,
                float(conflict),
                rng,
            )

            operational_shock = rng.normal(0.0, 10.0 * float(shock), n)
            realized_demand = np.clip(latent_demand + operational_shock, 40.0, 280.0)
            realized_capacity = np.clip(
                latent_capacity - operational_shock * 0.20, 60.0, 180.0
            )

            if baseline_policy == "Historical-average policy":
                baseline_action = np.full(n, 120.0)
            else:
                baseline_action = np.where(
                    np.isfinite(evidence),
                    evidence,
                    120.0
                )

            baseline_action = np.clip(
                np.minimum(baseline_action, latent_energy_limit),
                30.0,
                180.0
            )

            feasible_target = np.minimum(realized_demand, realized_capacity)
            baseline_regret = (
                np.abs(baseline_action - feasible_target)
                / np.maximum(np.abs(feasible_target), 1.0)
            )

            readiness_score = (
                0.30 * float(completeness) / 100.0
                + 0.20 * np.exp(-float(freshness) / 24.0)
                + 0.20 * (1.0 - float(conflict) / 50.0)
                + 0.20 * (1.0 - float(uncertainty) / 60.0)
                + 0.10 * (1.0 - float(shock) / 3.0)
            )

            observations = pd.DataFrame({
                "scenario": np.arange(1, n + 1),
                "latent_demand": latent_demand,
                "evidence": evidence,
                "latent_capacity": latent_capacity,
                "realized_demand": realized_demand,
                "realized_capacity": realized_capacity,
                "action": baseline_action,
                "decision_regret": baseline_regret,
                "readiness_score": readiness_score,
                "evidence_completeness": completeness,
                "evidence_freshness_hours": freshness,
                "evidence_conflict_pct": conflict,
                "evidence_uncertainty_pct": uncertainty,
                "shock_severity": shock
            })

            split_point = int(n * (1.0 - float(holdout_fraction)))
            observations["split"] = np.where(
                observations.index >= split_point, "holdout", "development"
            )

            st.session_state["edrb_results"] = observations
            st.session_state["edrb_config"] = {
                "study_id": active_study_id,
                "research_id": (active_protocol or {}).get("research_id"),
                "decision_type": decision_type,
                "baseline_policy": baseline_policy,
                "scenario_count": int(scenario_count),
                "replications": int(replications),
                "holdout_fraction": float(holdout_fraction),
                "random_seed": int(seed),
                "evidence_completeness": int(completeness),
                "evidence_freshness_hours": int(freshness),
                "evidence_conflict_pct": int(conflict),
                "conflict_signal_bias_pct": 20,
                "conflict_mix_weight": 0.50,
                "evidence_uncertainty_pct": int(uncertainty),
                "shock_severity": float(shock),
            }
            if active_study_id and active_protocol:
                try:
                    run_id = register_research_run(
                        study_id=str(active_study_id),
                        research_id=str(active_protocol.get("research_id")),
                        owner=str(st.session_state.current_user),
                        config=st.session_state["edrb_config"],
                        results=observations,
                    )
                    st.session_state["edrb_run_id"] = run_id
                    st.success("Controlled experiment completed and permanently recorded: " + str(n) + " observations.")
                except Exception as exc:
                    st.warning("Experiment completed, but the durable run-history record could not be written: " + str(exc))
            else:
                st.success("Controlled experiment completed: " + str(n) + " observations.")

    with tab_results:
        results = st.session_state.get("edrb_results")
        if isinstance(results, pd.DataFrame) and not results.empty:
            holdout = results[results["split"] == "holdout"].copy()

            persisted_run_id = st.session_state.get("edrb_run_id")
            if persisted_run_id:
                st.info("Research run permanently recorded: " + str(persisted_run_id))

            st.markdown("#### Primary endpoint")
            st.metric(
                "Mean normalized decision regret",
                "{:.5f}".format(float(holdout["decision_regret"].mean()))
            )

            st.markdown("#### Observed readiness-response relationship")
            curve = (
                results.groupby("readiness_score", as_index=False)
                .agg(
                    mean_regret=("decision_regret", "mean"),
                    observations=("decision_regret", "size")
                )
                .sort_values("readiness_score")
            )
            st.line_chart(curve.set_index("readiness_score")[["mean_regret"]])

            st.markdown("#### Experimental observations")
            show_first(holdout, 100, use_container_width=True, hide_index=True)
            st.caption(
                "This visualization describes the observed relationship. It does not declare a scientifically valid threshold until the planned statistical analysis and robustness checks are complete."
            )
        else:
            st.info("No run has been executed for this experiment yet.")

    with tab_export:
        results = st.session_state.get("edrb_results")
        config = st.session_state.get("edrb_config", {})
        if isinstance(results, pd.DataFrame) and not results.empty:
            payload = io.BytesIO()
            with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(
                    "experiment_results.csv",
                    safe_csv(results, index=False).encode("utf-8")
                )
                zf.writestr(
                    "experiment_configuration.json",
                    json.dumps(config, indent=2, default=str).encode("utf-8")
                )
                zf.writestr(
                    "research_protocol.json",
                    json.dumps(active_protocol or {}, indent=2, default=str).encode("utf-8")
                )
                zf.writestr(
                    "README.txt",
                    "Shoir-IE controlled evidence-degradation experiment. Statistical validation is required before scientific conclusions are stated.\n"
                )

            st.download_button(
                "📥 Download experiment evidence bundle",
                data=payload.getvalue(),
                file_name="shoir_ie_decision_readiness_experiment.zip",
                mime="application/zip",
                type="primary",
                use_container_width=True,
                key="edrb_export"
            )
        else:
            st.info("Run the experiment first to create the evidence bundle.")

elif selected_module == "Adversarial Chaos & Shock Injector":
    st.markdown("### ⚡ Supply Shock Stress Test")
    st.markdown("See how a stock policy copes with disruptions that you define, compared with the same demand and no disruption.")
    _render_shock_simulation("chaos", [
        ["Demand spike", 20, 27, 80.0, 0.0],
        ["Port closure", 35, 44, 0.0, -70.0],
        ["Supplier failure", 50, 60, 0.0, -100.0],
    ])
elif selected_module == "Live Reproducible Paper Canvas":
    import streamlit as st
    import pandas as pd
    import numpy as np
    import io
    import zipfile
    import time

    st.markdown("### 🌐 Live Reproducible Paper Canvas")
    st.markdown("Change the inputs of one inventory model, keep checkpoints, and export the data behind a figure. The starting values are sample data.")

    # State management for time-travel debugging & parameter persistence
    if 'canvas_checkpoints' not in st.session_state:
        st.session_state['canvas_checkpoints'] = []
    if 'active_params' not in st.session_state:
        st.session_state['active_params'] = {
            "Demand Rate ($\\lambda$)": 120.0,
            "Holding Cost ($h$)": 2.0,
            "Capacity Limit ($Q_{max}$)": 1000.0
        }

    col_canvas_edit, col_canvas_live = st.columns([1.3, 1.7], gap="medium")

    with col_canvas_edit:
        st.markdown("#### 📝 Model Inputs")
        
        p_demand = st.slider("Demand per Day ($\\lambda$)", 50.0, 300.0, float(st.session_state['active_params']["Demand Rate ($\\lambda$)"]))
        p_holding = st.slider("Holding Cost per Unit per Day ($h$)", 0.5, 5.0, float(st.session_state['active_params']["Holding Cost ($h$)"]))
        
        st.session_state['active_params']["Demand Rate ($\\lambda$)"] = p_demand
        st.session_state['active_params']["Holding Cost ($h$)"] = p_holding

        st.markdown("---")
        st.markdown("#### 🕒 Checkpoints")
        checkpoint_label = st.text_input("Checkpoint Title", value=f"Iteration_{len(st.session_state['canvas_checkpoints'])+1}")
        if st.button("Save State Checkpoint"):
            st.session_state['canvas_checkpoints'].append({
                "name": checkpoint_label,
                "params": st.session_state['active_params'].copy(),
                "timestamp": time.strftime("%H:%M:%S")
            })
            st.success(f"Checkpoint '{checkpoint_label}' added.")

        if st.session_state['canvas_checkpoints']:
            selected_cp = st.selectbox("Earlier Checkpoints", [cp["name"] for cp in st.session_state['canvas_checkpoints']])
            if st.button("Load Selected Checkpoint"):
                for cp in st.session_state['canvas_checkpoints']:
                    if cp["name"] == selected_cp:
                        st.session_state['active_params'] = cp["params"].copy()
                        st.rerun()

    with col_canvas_live:
        st.markdown("#### 📊 Simulated Stock")
        
        demand_val = st.session_state['active_params']["Demand Rate ($\\lambda$)"]
        holding_val = st.session_state['active_params']["Holding Cost ($h$)"]
        canvas_seed = st.number_input("Random Seed", 0, 999999, 42, key="canvas_seed")

        # Poisson demand, three-day lead time, reorder point at the mean lead-time demand plus 1.645 SD.
        canvas_lead = 3
        canvas_reorder = math.ceil(calc.lead_time_demand_level(demand_val, math.sqrt(demand_val), canvas_lead, 95))
        canvas_order = round(5 * demand_val)
        canvas_df = calc.simulate_reorder_point_stock(40, canvas_reorder + canvas_order, demand_val, math.sqrt(demand_val), canvas_reorder, canvas_order, canvas_lead, canvas_seed)
        canvas_df["Holding cost ($)"] = canvas_df["Closing stock"] * holding_val

        st.line_chart(canvas_df.set_index("Day")[["Closing stock"]])
        st.caption(
            f"Simulated, 40 days. Orders of {canvas_order:,} units (five days of demand) are placed when stock falls to {canvas_reorder:,}, with a {canvas_lead}-day lead time. "
            f"Total holding cost: ${canvas_df['Holding cost ($)'].sum():,.2f}, at the cost per unit per day entered on the left."
        )

        st.markdown("---")
        st.markdown("#### 📦 Export")
        canvas_csv = safe_csv(canvas_df, index=False)
        st.markdown("**SHA-256 of the data file**")
        st.code(calc.sha256_hex(canvas_csv), language="text")
        st.caption("The same inputs and seed give the same file and the same hash on the same version of this app. The hash does not show that the model is right.")
        canvas_inputs = {"demand_per_day": demand_val, "holding_cost_per_unit_per_day": holding_val, "lead_time_days": canvas_lead, "reorder_point": canvas_reorder, "order_quantity": canvas_order, "seed": canvas_seed, "days": 40}
        st.download_button(
            "📥 Download Data and Inputs (.zip)",
            _zip_bundle({"simulation_data.csv": canvas_csv, "inputs.json": json.dumps(canvas_inputs, indent=2)}),
            "paper_figure_data.zip", "application/zip", type="primary", use_container_width=True, key="canvas_export_btn",
        )
elif selected_module == "Adversarial AI Peer-Review Swarm":
    st.markdown("### 🧬 Peer-Review Preparation Checklist")
    st.markdown("Work through the questions that referees often ask, write your answers, and export them as a draft response.")
    st.info("No AI or reviewer reads your manuscript here, and the page cannot predict a journal's decision. The questions are the same for every paper. Ask a colleague to read the draft before you submit it.")

    review_questions = [
        ["Method", "Is each assumption stated, and does the text say what happens when it fails?"],
        ["Method", "Are the objective, variables, constraints and units defined before they are used?"],
        ["Method", "If a result is called optimal, is the solver status or optimality gap reported?"],
        ["Statistics", "Is the sample size justified, and are confidence intervals given with the p-values?"],
        ["Statistics", "Were several tests or models tried, and does the paper say how many?"],
        ["Statistics", "Is the method compared with a simple baseline on the same data?"],
        ["Practice", "Can a plant collect the data that the method needs, and at what cost?"],
        ["Practice", "Were limits such as lead times, set-ups and labor rules left out, and does the paper say so?"],
        ["Contribution", "Does the introduction name the closest published work and what is new here?"],
        ["Reproducibility", "Are data, code, seeds and package versions available to the reader?"],
    ]
    peer_venue = st.text_input("Target Journal or Conference", key="peer_review_venue")
    peer_table = _editable_table(
        pd.DataFrame(review_questions, columns=["Topic", "Question"]).assign(Status="Open", Answer=""), "peer_review_checklist",
        column_config={
            "Question": st.column_config.TextColumn(width="large"), "Answer": st.column_config.TextColumn(width="large"),
            "Status": st.column_config.SelectboxColumn(options=["Open", "Answered in the paper", "Not relevant"]),
        },
    )
    st.metric("Questions Still Open", int((peer_table["Status"].fillna("Open") == "Open").sum()))
    peer_items = [
        rf"\item \textbf{{{calc.latex_text(row['Question'] or '')}}} {calc.latex_text(row['Answer'] or 'TO DO by the author.')}"
        for row in peer_table[peer_table["Status"] != "Not relevant"].fillna("").to_dict("records")
    ]
    peer_latex = "\n".join([
        r"\documentclass{article}", r"\begin{document}",
        rf"\section*{{Notes for reviewers{': ' + calc.latex_text(peer_venue.strip()) if peer_venue.strip() else ''}}}",
        r"\begin{enumerate}", *(peer_items or [r"\item TO DO by the author."]), r"\end{enumerate}", r"\end{document}", "",
    ])
    st.download_button("📥 Download Checklist and Draft Response (.zip)", _zip_bundle({"review_checklist.csv": safe_csv(peer_table, index=False), "draft_response.tex": peer_latex}), "peer_review_preparation.zip", "application/zip", use_container_width=True, key="peer_review_export_btn")
elif selected_module == "Paper-to-Simulation Auto-Engine":
    import streamlit as st
    import pandas as pd
    import numpy as np
    import io
    import zipfile
    import time

    st.markdown("### 📄 Paper-to-Simulation Auto-Engine (Enterprise Research Edition)")
    st.markdown("Run one inventory model from a paper with your own numbers: reorder point and economic order quantity for a single item, then a 60-day simulation.")

    # Configuration & State Management
    if 'sim_config' not in st.session_state:
        st.session_state['sim_config'] = {
            "demand_rate": 150.0,
            "holding_cost": 2.5,
            "setup_cost": 450.0,
            "lead_time": 3.0,
            "service_level": 0.95,
            "monte_carlo_runs": 5000
        }

    col_ctrl, col_viz = st.columns([1.2, 1.8], gap="medium")

    with col_ctrl:
        st.markdown("#### ⚙️ 1. Source Paper")
        
        st.info("This page does not read equations out of a paper. Open the paper, then enter its demand, lead time and cost values below.")
        uploaded_doc = st.file_uploader("Show a paper's text while you work (.tex, .txt)", type=["tex", "txt"])
        if uploaded_doc:
            with st.expander(uploaded_doc.name, expanded=True):
                st.text(uploaded_doc.getvalue().decode("utf-8", errors="replace")[:20000])

        st.markdown("---")
        st.markdown("#### 🎛️ 2. Model Inputs")
        
        # Interactive Sliders for Customization
        st.session_state['sim_config']["demand_rate"] = st.slider(
            "Daily Demand ($\\lambda$)", 50.0, 500.0, float(st.session_state['sim_config']["demand_rate"])
        )
        st.session_state['sim_config']["holding_cost"] = st.slider(
            "Holding Cost per Unit per 30 Days ($h$)", 0.5, 10.0, float(st.session_state['sim_config']["holding_cost"])
        )
        st.session_state['sim_config']["setup_cost"] = st.slider(
            "Order / Setup Cost ($K$)", 100.0, 2000.0, float(st.session_state['sim_config']["setup_cost"])
        )
        st.session_state['sim_config']["service_level"] = st.slider(
            "Target Service Level", 0.80, 0.99, float(st.session_state['sim_config']["service_level"])
        )
        st.session_state['sim_config']["lead_time"] = st.slider(
            "Lead Time (days)", 1, 30, int(st.session_state['sim_config'].get("lead_time", 3)), key="paper_sim_lead_time"
        )

        run_exec = st.button("🚀 Run Simulation", type="primary", use_container_width=True)

    with col_viz:
        st.markdown("#### 📊 3. Results")
        
        cfg = st.session_state['sim_config']
        
        if run_exec or 'simulation_data_logged' in st.session_state:
            daily_demand, daily_sd = cfg["demand_rate"], math.sqrt(cfg["demand_rate"])
            policy = plan_inventory_policy(
                daily_demand, daily_sd, cfg["lead_time"], cfg["setup_cost"], cfg["holding_cost"] * 365 / 30,
                service_factor_z=calc.service_factor(cfg["service_level"] * 100),
            )
            safety_stock = math.ceil(policy["safety_stock_units"])
            reorder_point = math.ceil(policy["reorder_point_units"])
            order_quantity = max(1, round(policy["economic_order_quantity_units"]))
            res_df = calc.simulate_reorder_point_stock(
                60, reorder_point + order_quantity, daily_demand, daily_sd, reorder_point, order_quantity, int(cfg["lead_time"]), 42,
            )
            res_df["Holding cost ($)"] = res_df["Closing stock"] * cfg["holding_cost"] / 30
            total_holding_cost = float(res_df["Holding cost ($)"].sum())
            fill_rate = 100 * res_df["Demand met"].sum() / res_df["Demand"].sum()

            st.session_state['simulation_data_logged'] = res_df

            m1, m2, m3 = st.columns(3)
            m1.metric("Safety Stock", f"{safety_stock:,} units", delta=f"Reorder at {reorder_point:,}", delta_color="off")
            m2.metric("Order Quantity (EOQ)", f"{order_quantity:,} units", delta=f"${total_holding_cost:,.0f} holding in 60 days", delta_color="off")
            m3.metric("Demand Met from Stock", f"{fill_rate:.1f}%", delta="Simulated, 60 days", delta_color="off")
            st.caption(
                "Safety stock = z x sqrt(daily demand x lead time), which assumes Poisson demand and a fixed lead time. "
                "The target service level is the chance of no stock-out in one order cycle, so it differs from the "
                "share of demand met. The chart is one simulated run with seed 42."
            )

            st.markdown("**Simulated Stock and Demand**")
            st.line_chart(res_df.assign(**{"Reorder point": reorder_point}).set_index("Day")[["Closing stock", "Reorder point"]])

            with st.expander("🔍 View the simulated days"):
                st.dataframe(res_df, use_container_width=True)

            st.markdown("---")
            st.markdown("#### 📦 4. Export")

            csv_bytes = safe_csv(res_df, index=False).encode('utf-8')
            python_script_code = f"""# Order quantity, safety stock and reorder point for one item.
import math
from statistics import NormalDist

daily_demand = {cfg['demand_rate']}
lead_time_days = {cfg['lead_time']}
order_cost = {cfg['setup_cost']}
holding_cost_per_unit_per_30_days = {cfg['holding_cost']}
service_level = {cfg['service_level']}

annual_holding = holding_cost_per_unit_per_30_days * 365 / 30
order_quantity = math.sqrt(2 * daily_demand * 365 * order_cost / annual_holding)
safety_stock = NormalDist().inv_cdf(service_level) * math.sqrt(daily_demand * lead_time_days)
reorder_point = daily_demand * lead_time_days + safety_stock

print(f"Order quantity: {{order_quantity:.1f}}")
print(f"Safety stock: {{safety_stock:.1f}}")
print(f"Reorder point: {{reorder_point:.1f}}")
"""
            latex_report = r"""\documentclass{article}
\usepackage{amsmath, booktabs}
\begin{document}
\title{Reorder-Point Simulation}
\maketitle
\section{Inputs}
Daily demand: """ + str(cfg['demand_rate']) + r""" units (Poisson). Lead time: """ + str(cfg['lead_time']) + r""" days.
Holding cost: """ + str(cfg['holding_cost']) + r""" per unit per 30 days. Order cost: """ + str(cfg['setup_cost']) + r""".
\section{Results}
Safety stock: """ + str(safety_stock) + r""" units. Reorder point: """ + str(reorder_point) + r""" units.
Order quantity: """ + str(order_quantity) + r""" units.
Demand met from stock in one simulated 60-day run (seed 42): """ + f"{fill_rate:.1f}" + r"""\%.
\end{document}"""

            zip_io = io.BytesIO()
            with zipfile.ZipFile(zip_io, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("simulation_results.csv", csv_bytes)
                zf.writestr("inventory_policy.py", python_script_code)
                zf.writestr("simulation_summary.tex", latex_report)
                
            st.download_button(
                label="📥 Download Results, Script and Summary (.zip)",
                data=zip_io.getvalue(),
                file_name="shoir_ie_research_bundle.zip",
                mime="application/zip",
                type="primary",
                use_container_width=True
            )
        else:
            st.info("Set the inputs on the left, then select **Run Simulation**.")


elif selected_module == "Advanced Regression Analysis":
    import streamlit as st
    import pandas as pd
    import numpy as np
    import plotly.express as px
    import plotly.graph_objects as go
    from sklearn.linear_model import Ridge, Lasso
    from sklearn.preprocessing import PolynomialFeatures

    st.markdown("### 📈 Advanced Econometric & Operational Regression Studio")
    st.markdown("Fit ordinary least squares, ridge, lasso and polynomial regression. OLS and polynomial models come with tests, confidence intervals, VIF, residual plots and LaTeX or CSV export. The starting table is sample data.")

    # Initialize Session State Data for Regression
    if "regression_dataset" not in st.session_state:
        np.random.seed(42)
        n = 150
        x1 = np.random.uniform(10, 100, n)
        x2 = np.random.uniform(5, 50, n)
        noise = np.random.normal(0, 5, n)
        y = 3.5 * x1 - 2.1 * x2 + 45.0 + noise
        st.session_state.regression_dataset = pd.DataFrame({
            "Throughput_Y": y,
            "Machine_Load_X1": x1,
            "Operator_Hours_X2": x2,
            "Shift_Category": np.random.choice(["Morning", "Night"], n)
        })

    tab_data, tab_fe, tab_model, tab_diag, tab_viz, tab_export = st.tabs([
        "📊 Data Editor & Ingestion",
        "⚙️ Feature Engineering",
        "📐 Model Specification",
        "🔍 Automated Diagnostics",
        "📈 Parity & Residual Visuals",
        "🚀 LaTeX & CSV Export Studio"
    ])

    with tab_data:
        st.markdown("**Interactive Dataset CRUD & File Ingestion**")
        st.info("💡 Double-click any cell to modify values, add new operational runs, or upload custom CSV/Excel benchmark data.")
        
        col_up1, col_up2 = st.columns(2)
        with col_up1:
            uploaded_reg_file = st.file_uploader("Upload Custom Dataset", type=["csv", "xlsx"])
            # The file stays in the uploader on every rerun, so load each file once.
            if uploaded_reg_file and st.session_state.get("reg_loaded_file") != uploaded_reg_file.file_id:
                st.session_state.reg_loaded_file = uploaded_reg_file.file_id
                try:
                    st.session_state.regression_dataset = pd.read_csv(uploaded_reg_file) if uploaded_reg_file.name.lower().endswith('.csv') else pd.read_excel(uploaded_reg_file)
                except Exception as exc:
                    st.error(f"This file could not be read as a table: {exc}")
                else:
                    st.session_state.pop("reg_results", None)
                    st.rerun()
        with col_up2:
            if st.button("🔄 Reset Regression Dataset"):
                del st.session_state.regression_dataset
                st.rerun()

        st.session_state.regression_dataset = keeping_editor(
            st.session_state.regression_dataset,
            num_rows="dynamic",
            use_container_width=True,
            key="reg_data_editor"
        )

    with tab_fe:
        st.markdown("**Interactive Feature Transformation & Interaction Builder**")
        df_reg = st.session_state.regression_dataset
        numeric_cols = df_reg.select_dtypes(include=np.number).columns.tolist()

        col_f1, col_f2 = st.columns(2)
        with col_f1:
            st.markdown("#### Transformation Pipeline")
            trans_col = st.selectbox("Select Numeric Column to Transform", numeric_cols, key="trans_col")
            trans_type = st.selectbox("Transformation Type", ["Log (ln)", "Square Root ($\\sqrt{x}$)", "Square ($x^2$)"])
            if st.button("Apply Transformation"):
                # A log or root that does not exist is left blank, and blank rows are left out of the fit.
                values = df_reg[trans_col]
                if trans_type.startswith("Log"):
                    new_col_name = f"{trans_col}_ln"
                    df_reg[new_col_name] = np.log(values.where(values > 0))
                elif trans_type.startswith("Square Root"):
                    new_col_name = f"{trans_col}_sqrt"
                    df_reg[new_col_name] = np.sqrt(values.where(values >= 0))
                else:
                    new_col_name = f"{trans_col}_squared"
                    df_reg[new_col_name] = values ** 2
                shoir_notices.success(f"Created transformed feature: {new_col_name}")
                st.rerun()

        with col_f2:
            st.markdown("#### Interaction Term Builder")
            if len(numeric_cols) >= 2:
                int_col1 = st.selectbox("Variable A", numeric_cols, key="int_a")
                int_col2 = st.selectbox("Variable B", numeric_cols, key="int_b", index=1)
                if st.button("Create Interaction Term ($A \times B$)"):
                    inter_name = f"{int_col1}_x_{int_col2}"
                    df_reg[inter_name] = df_reg[int_col1] * df_reg[int_col2]
                    shoir_notices.success(f"Created interaction feature: {inter_name}")
                    st.rerun()

    with tab_model:
        st.markdown("**Econometric Model Specification Suite**")
        df_model = st.session_state.regression_dataset
        num_cols_m = df_model.select_dtypes(include=np.number).columns.tolist()

        col_m1, col_m2 = st.columns(2)
        with col_m1:
            model_type = st.selectbox("Regression Estimator", ["Ordinary Least Squares (OLS)", "Ridge Regularized", "Lasso Regularized", "Polynomial Regression"])
            dep_var = st.selectbox("Dependent Variable ($Y$) - Continuous/Target", num_cols_m)
        with col_m2:
            ind_vars = st.multiselect("Independent Variables ($X$)", [c for c in num_cols_m if c != dep_var], default=[c for c in num_cols_m if c != dep_var][:2])
            if model_type in ["Ridge Regularized", "Lasso Regularized"]:
                alpha_val = st.slider("Regularization Strength ($\alpha$)", 0.01, 10.0, 1.0)
            elif model_type == "Polynomial Regression":
                poly_degree = st.slider("Polynomial Degree", 2, 3, 2)

        if st.button("🚀 Fit Regression Model", type="primary") and ind_vars:
            clean_df = df_model[[dep_var] + ind_vars].dropna()
            X = clean_df[ind_vars]
            y = clean_df[dep_var]

            if len(clean_df) < len(df_model):
                st.info(f"{len(df_model) - len(clean_df)} rows with a missing value were left out.")
            if len(clean_df) < 2:
                st.error("At least two complete rows are needed.")
            elif model_type in ["Ridge Regularized", "Lasso Regularized"]:
                reg = Ridge(alpha=alpha_val) if model_type == "Ridge Regularized" else Lasso(alpha=alpha_val)
                reg.fit(X, y)
                st.session_state.reg_results = reg
                st.session_state.reg_type = model_type
                st.success(f"{model_type} Fitted! Intercept: {reg.intercept_:.4f}, Coefs: {reg.coef_}")
            else:
                terms, fitted_name = X, "OLS model"
                if model_type == "Polynomial Regression":
                    poly = PolynomialFeatures(degree=poly_degree, include_bias=False)
                    terms = pd.DataFrame(poly.fit_transform(X), columns=poly.get_feature_names_out(ind_vars))
                    fitted_name = f"Polynomial model of degree {poly_degree}"
                try:
                    st.session_state.reg_results = calc.ordinary_least_squares(terms, y)
                    st.session_state.reg_type = "OLS"
                    st.success(f"{fitted_name} fitted to {len(terms)} rows.")
                except ValueError as exc:
                    st.session_state.pop("reg_results", None)
                    st.error(str(exc))

    with tab_diag:
        st.markdown("**Automated Econometric Assumption & Diagnostic Suite**")
        if "reg_results" in st.session_state and st.session_state.reg_type == "OLS":
            res = st.session_state.reg_results
            col_d1, col_d2, col_d3 = st.columns(3)
            with col_d1:
                st.metric("R-Squared ($R^2$)", f"{res['r_squared']:.4f}")
                st.metric("Adjusted $R^2$", f"{res['adjusted_r_squared']:.4f}")
            with col_d2:
                st.metric("AIC", f"{res['aic']:.2f}")
                st.metric("BIC", f"{res['bic']:.2f}")
            with col_d3:
                st.metric("F-Statistic P-Value", f"{res['f_p_value']:.4e}")
                st.metric("Residual Standard Error", f"{res['residual_sd']:.4f}")

            st.markdown("#### Coefficients, Tests and 95% Confidence Intervals")
            st.dataframe(res["coefficients"].round(6), use_container_width=True)
            st.caption("P-values and intervals assume independent, normal errors with constant variance. Check the residual plot.")

            st.markdown("#### Multicollinearity Check (Variance Inflation Factor - VIF)")
            st.dataframe(res["vif"].round(3), use_container_width=True, hide_index=True)
        else:
            st.info("Fit an OLS model in the Model Specification tab to view automated econometric diagnostics.")

    with tab_viz:
        st.markdown("**Publication-Grade Parity & Residual Visualizations**")
        if "reg_results" in st.session_state and st.session_state.reg_type == "OLS":
            res = st.session_state.reg_results
            pred_y, actual_y, residuals = res["points"]["Predicted"], res["points"]["Actual"], res["points"]["Residuals"]

            col_v1, col_v2 = st.columns(2)
            with col_v1:
                parity_df = pd.DataFrame({"Actual": actual_y, "Predicted": pred_y})
                fig_parity = px.scatter(parity_df, x="Actual", y="Predicted", title="Actual vs. Predicted Parity Plot", template="plotly_white")
                fig_parity.add_shape(type="line", x0=actual_y.min(), y0=actual_y.min(), x1=actual_y.max(), y1=actual_y.max(), line=dict(color="Red", dash="dash"))
                st.plotly_chart(fig_parity, use_container_width=True)
            with col_v2:
                resid_df = pd.DataFrame({"Fitted": pred_y, "Residuals": residuals})
                fig_resid = px.scatter(resid_df, x="Fitted", y="Residuals", title="Residuals vs. Fitted Values Plot", template="plotly_white")
                fig_resid.add_hline(y=0, line_dash="dash", line_color="Red")
                st.plotly_chart(fig_resid, use_container_width=True)
        else:
            st.info("Fit an OLS model to render Plotly visualizations.")

    with tab_export:
        st.markdown("**Frictionless LaTeX booktabs & CSV Report Export**")
        if "reg_results" in st.session_state and st.session_state.reg_type == "OLS":
            res = st.session_state.reg_results
            summary_table = res["coefficients"].round(4)

            latex_table = summary_table.to_latex(escape=True, column_format="l" + "c" * summary_table.shape[1])
            st.markdown("Generated LaTeX `booktabs` Table Syntax:")
            with st.expander("🧩 LaTeX table source (optional)",expanded=False):
                st.code(latex_table, language="latex")

            coefs = res["coefficients"]["Coefficient"]
            eq_terms = [f"{coefs.iloc[i]:.3f} X_{{{i}}}" if i > 0 else f"{coefs.iloc[i]:.3f}" for i in range(len(coefs))]
            latex_eq = "$$Y = " + " + ".join(eq_terms) + " + \\epsilon$$"
            st.markdown("Fitted Equation LaTeX String:")
            with st.expander("🧩 Fitted equation source (optional)",expanded=False):
                st.code(latex_eq, language="latex")

            col_ex1, col_ex2 = st.columns(2)
            with col_ex1:
                st.download_button("📥 Download LaTeX Table (.tex)", data=latex_table.encode("utf-8"), file_name="regression_table.tex", mime="text/plain", type="primary")
            with col_ex2:
                st.download_button("📥 Download Summary Statistics (CSV)", data=safe_csv(summary_table).encode("utf-8"), file_name=release_file_name("regression_summary.csv"), mime="text/csv")
        else:
            st.info("Fit an OLS model to unlock exports.")


elif selected_module == "Literature & Citation Matrix":
    import streamlit as st
    import pandas as pd
    import numpy as np
    import plotly.express as px
    import io

    st.markdown("### 📚 Literature & Citation Matrix")
    st.markdown("Keep a table of the papers you have read, import it from CSV, Excel or BibTeX, and export it as LaTeX, BibTeX or CSV.")

    lit_columns = ["Paper ID", "Authors (Year)", "Title", "DOI", "Core Methodology", "Primary Findings", "Research Gap", "Citation Count"]
    if "lit_matrix_df" not in st.session_state:
        st.session_state.lit_matrix_df = pd.DataFrame(columns=lit_columns).astype({"Citation Count": float})
    # An earlier version started every workspace with three papers that do not exist.
    invented_papers = {("Suhail_2026", "14% lead time reduction"), ("Smith_2025", "Bottleneck mitigation"), ("Chen_2024", "Global optimum convergence")}
    if {"Paper ID", "Primary Findings"} <= set(st.session_state.lit_matrix_df.columns):
        lit_real = [pair not in invented_papers for pair in zip(st.session_state.lit_matrix_df["Paper ID"], st.session_state.lit_matrix_df["Primary Findings"])]
        if not all(lit_real):
            st.session_state.lit_matrix_df = st.session_state.lit_matrix_df[lit_real].reset_index(drop=True)

    # Top-level metrics overview bar
    col_m1, col_m2, col_m3, col_m4 = st.columns(4)
    with col_m1:
        st.metric("Papers", len(st.session_state.lit_matrix_df))
    with col_m2:
        lit_cites = pd.to_numeric(st.session_state.lit_matrix_df.get("Citation Count", pd.Series(dtype=float)), errors="coerce").dropna()
        st.metric("Average Citations (as entered)", f"{lit_cites.mean():,.0f}" if len(lit_cites) else "None entered")
    with col_m3:
        unique_meth = st.session_state.lit_matrix_df["Core Methodology"].nunique() if "Core Methodology" in st.session_state.lit_matrix_df.columns else 0
        st.metric("Different Methods", unique_meth)
    with col_m4:
        st.metric("Columns", len(st.session_state.lit_matrix_df.columns))

    tab_grid, tab_ingest, tab_gaps, tab_export = st.tabs([
        "📊 Papers", 
        "📥 Add & Import", 
        "📈 Gaps", 
        "🚀 Export"
    ])

    with tab_grid:
        st.markdown("**Paper Table**")
        st.info("💡 Double-click any cell to modify values. Use row controls in the table to add or delete rows, or use the toolbar below to add/remove custom review columns.")
        
        col_ctrl1, col_ctrl2, col_ctrl3 = st.columns(3)
        with col_ctrl1:
            new_col_name = st.text_input("New Column Name", placeholder="e.g., Sample Size / Software")
            if st.button("➕ Add Custom Column") and new_col_name:
                if new_col_name not in st.session_state.lit_matrix_df.columns:
                    st.session_state.lit_matrix_df[new_col_name] = ""
                    shoir_notices.success(f"Added column: {new_col_name}")
                    st.rerun()
        with col_ctrl2:
            base_cols = lit_columns
            custom_cols = [c for c in st.session_state.lit_matrix_df.columns if c not in base_cols]
            if custom_cols:
                col_to_drop = st.selectbox("Select Custom Column to Delete", custom_cols)
                if st.button("🗑️ Delete Selected Column"):
                    st.session_state.lit_matrix_df = st.session_state.lit_matrix_df.drop(columns=[col_to_drop])
                    shoir_notices.success(f"Removed column: {col_to_drop}")
                    st.rerun()
            else:
                st.info("No removable custom columns.")
        with col_ctrl3:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("🔄 Clear the Table", type="secondary"):
                del st.session_state.lit_matrix_df
                st.rerun()

        # Fully interactive data editor supporting dynamic row additions, deletions, and edits
        st.session_state.lit_matrix_df = keeping_editor(
            st.session_state.lit_matrix_df, 
            num_rows="dynamic", 
            use_container_width=True,
            key="literature_data_editor"
        )

    with tab_ingest:
        st.markdown("**Add Papers**")
        ingest_sub_tab1, ingest_sub_tab2, ingest_sub_tab3 = st.tabs(["Type In a Paper", "Upload CSV / Excel File", "Upload BibTeX (.bib) File"])
        
        with ingest_sub_tab1:
            col_d1, col_d2 = st.columns(2)
            with col_d1:
                doi_input = st.text_input("DOI or Link", key="lit_new_doi")
                new_authors = st.text_input("Authors", key="lit_new_authors")
                new_year = st.text_input("Year", key="lit_new_year")
                new_title = st.text_input("Title", key="lit_new_title")
            with col_d2:
                custom_tag = st.text_input("Method", key="lit_new_method")
                custom_findings = st.text_input("Main Findings", key="lit_new_findings")
                custom_gap = st.text_input("Research Gap", key="lit_new_gap")
            st.caption("The app does not look up a DOI. Copy the authors, year and title from the publisher's page.")

            if st.button("➕ Add Paper", type="primary", key="lit_add_paper_btn"):
                if new_authors.strip() and re.fullmatch(r"\d{4}", new_year.strip()) and new_title.strip():
                    new_paper = {
                        "Paper ID": f"{re.sub(r'[^A-Za-z0-9]', '', re.split(r'[,;]| and ', new_authors.strip())[0]) or 'paper'}_{new_year.strip()}",
                        "Authors (Year)": f"{new_authors.strip()} ({new_year.strip()})", "Title": new_title.strip(), "DOI": doi_input.strip(),
                        "Core Methodology": custom_tag.strip(), "Primary Findings": custom_findings.strip(), "Research Gap": custom_gap.strip(),
                    }
                    st.session_state.lit_matrix_df = pd.concat([st.session_state.lit_matrix_df, pd.DataFrame([new_paper])], ignore_index=True)
                    st.rerun()
                else:
                    st.error("Enter the authors, a four-digit year and the title.")

        with ingest_sub_tab2:
            uploaded_table = st.file_uploader("Upload structured CSV or Excel review table", type=["csv", "xlsx"])
            if uploaded_table and st.session_state.get("lit_loaded_table") != uploaded_table.file_id:
                try:
                    imported_df = pd.read_csv(uploaded_table) if uploaded_table.name.endswith('.csv') else pd.read_excel(uploaded_table)
                    st.session_state.lit_matrix_df = pd.concat([st.session_state.lit_matrix_df, imported_df], ignore_index=True).drop_duplicates()
                    st.session_state["lit_loaded_table"] = uploaded_table.file_id
                    st.rerun()
                except Exception as e:
                    st.error(f"The file could not be read: {e}")
            elif uploaded_table:
                st.success(f"{uploaded_table.name} is in the table.")

        with ingest_sub_tab3:
            uploaded_bib_file = st.file_uploader("Upload a BibTeX (.bib) file", type=["bib"])
            if uploaded_bib_file and st.session_state.get("lit_loaded_bib") != uploaded_bib_file.file_id:
                bib_entries = calc.parse_bibtex(uploaded_bib_file.getvalue().decode("utf-8", errors="replace"))
                if bib_entries:
                    bib_rows = pd.DataFrame([{
                        "Paper ID": entry["key"], "Authors (Year)": f"{entry['author'] or 'Author missing'} ({entry['year'] or 'year missing'})",
                        "Title": entry["title"], "DOI": entry["doi"],
                    } for entry in bib_entries])
                    st.session_state.lit_matrix_df = pd.concat([st.session_state.lit_matrix_df, bib_rows], ignore_index=True)
                    st.session_state["lit_loaded_bib"] = uploaded_bib_file.file_id
                    st.rerun()
                else:
                    st.error("No BibTeX entries were found in this file.")
            elif uploaded_bib_file:
                st.success(f"{uploaded_bib_file.name} is in the table. Fill in the method, findings and gap yourself.")

    with tab_gaps:
        st.markdown("**Methods, Citations and Gaps, as Entered**")
        
        if not st.session_state.lit_matrix_df.empty:
            df_matrix = st.session_state.lit_matrix_df
            
            if "Core Methodology" in df_matrix.columns and "Citation Count" in df_matrix.columns:
                fig_gap = px.scatter(
                    df_matrix.assign(**{"Citation Count": pd.to_numeric(df_matrix["Citation Count"], errors="coerce")}).dropna(subset=["Citation Count"]),
                    x="Core Methodology", 
                    y="Citation Count", 
                    text="Paper ID",
                    size="Citation Count",
                    color="Core Methodology",
                    title="Citations by Method",
                    template="plotly_white"
                )
                fig_gap.update_traces(textposition='top center')
                st.plotly_chart(fig_gap, use_container_width=True)
            
            st.markdown("#### 🔬 Research Gaps")
            for idx, row in df_matrix.iterrows():
                st.markdown(f"- **{row.get('Paper ID', 'Paper')}** ({row.get('Authors (Year)', 'N/A')}): *{row.get('Research Gap', 'None specified')}*")

    with tab_export:
        st.markdown("**Export**")
        
        df_export = st.session_state.lit_matrix_df
        latex_table_code = df_export.to_latex(
            index=False, 
            escape=True, 
            column_format="c" * len(df_export.columns)
        )
        
        st.markdown("Generated LaTeX `booktabs` Table Code Preview:")
        with st.expander("🧩 LaTeX table source (optional)",expanded=False):
            st.code(latex_table_code, language="latex")
        
        bib_parts, bib_incomplete = [], 0
        for idx, row in df_export.fillna("").iterrows():
            bib_text = str(row.get("Authors (Year)", "")).strip()
            bib_match = re.search(r"\((\d{4})\)$", bib_text)
            bib_authors, bib_year = (bib_text[:bib_match.start()].strip(), bib_match[1]) if bib_match else ("", "")
            bib_incomplete += not (bib_authors and str(row.get("Title", "")).strip())
            bib_parts.append(calc.bibtex_entry(str(row.get("Paper ID", "")) or f"paper_{idx + 1}", {"author": bib_authors, "title": row.get("Title", ""), "year": bib_year, "doi": row.get("DOI", "")}))
        bib_content = "\n".join(bib_parts)
        if bib_incomplete:
            st.warning(f"{bib_incomplete} paper(s) have no title, or no authors with a year such as 'Lee and Wu (2019)'. Those fields are left out of the BibTeX file.")

        csv_data = safe_csv(df_export, index=False).encode("utf-8")
        
        col_ex1, col_ex2, col_ex3 = st.columns(3)
        with col_ex1:
            st.download_button(
                "📥 Download LaTeX Table (.tex)",
                data=latex_table_code.encode("utf-8"),
                file_name="literature_matrix_table.tex",
                mime="text/plain",
                type="primary"
            )
        with col_ex2:
            st.download_button(
                "📥 Download References (.bib)",
                data=bib_content.encode("utf-8"),
                file_name="literature_references.bib",
                mime="text/plain"
            )
        with col_ex3:
            st.download_button(
                "📥 Download Table (CSV)",
                data=csv_data,
                file_name=release_file_name("synthesis_matrix_export.csv"),
                mime="text/csv"
            )


elif selected_module == "LaTeX Document Formatter":
    import streamlit as st
    import pandas as pd
    import numpy as np

    st.markdown("### 📄 Research-Grade LaTeX Document & Manuscript Studio")
    st.markdown("Build, customize, and compile publication-ready manuscripts with dynamic section management, automated package injection, and interactive industrial engineering equation generators.")

    # --- ULTIMATE CUSTOMIZATION TABS ---
    tab_preamble, tab_sections, tab_math, tab_bib, tab_export = st.tabs([
        "🏛️ Publisher & Preamble Engine", 
        "📝 Dynamic Section Builder", 
        "📐 IE & Matrix Equation Studio", 
        "📚 Advanced BibTeX Hub", 
        "🚀 Compile & Export Suite"
    ])

    with tab_preamble:
        st.subheader("Publisher & Document Class Customization")
        col_p1, col_p2 = st.columns(2)
        with col_p1:
            pub_style = st.selectbox(
                "Target Journal / Publisher", 
                ["IEEE (IEEEtran)", "ACM Sigconf", "Springer LNCS", "Elsevier Article", "APA 7th Edition", "arXiv Custom Preprint"]
            )
            doc_class_options = {
                "IEEE (IEEEtran)": r"\documentclass[journal,compsoc]{IEEEtran}",
                "ACM Sigconf": r"\documentclass[sigconf]{acmart}",
                "Springer LNCS": r"\documentclass{llncs}",
                "Elsevier Article": r"\documentclass[review,12pt]{elsarticle}",
                "APA 7th Edition": r"\documentclass[apa]{apa7}",
                "arXiv Custom Preprint": r"\documentclass[11pt,a4paper]{article}\usepackage{arxiv}"
            }
            custom_preamble_class = st.text_input("Root Document Class Statement", doc_class_options[pub_style])
        
        with col_p2:
            doc_title = st.text_input("Manuscript Title", "Cognitive Industrial Operations & Supply Chain Network Optimization")
            author_name = st.text_input("Lead Author", "Mohammed Suhail")
            institution_name = st.text_input("Institution / Laboratory", "Al Maarefa University, Riyadh")

        st.markdown("#### 🧪 Custom Package Injector (Add / Remove Packages)")
        default_packages = ["amsmath", "amssymb", "graphicx", "booktabs", "hyperref", "algorithm2e", "tikz", "siunitx"]
        selected_packages = st.multiselect("Active LaTeX Preamble Packages", default_packages, default=["amsmath", "graphicx", "booktabs", "hyperref"])
        
        package_injection_str = "".join([f"\\usepackage{{{pkg}}}\n" for pkg in selected_packages])

    with tab_sections:
        st.subheader("Dynamic Section Manager (Add, Delete & Rearrange)")
        st.info("💡 Customize your manuscript outline dynamically. Add custom sections or modify existing headings below.")
        
        if "manuscript_sections" not in st.session_state:
            st.session_state.manuscript_sections = [
                {"title": "Abstract", "content": "This paper presents an advanced cognitive framework for enterprise logistics..."},
                {"title": "Introduction", "content": "Modern industrial engineering demands real-time visibility and optimization..."},
                {"title": "Methodology", "content": "We formulate mixed-integer linear programming (MILP) models solved via Python..."},
                {"title": "Results & Discussion", "content": "Report your own results here, with the data and method behind each number..."},
                {"title": "Conclusion", "content": "The proposed architecture successfully bridges digital twins and physical execution..."}
            ]

        # Controls to add or delete sections
        col_sec_ctrl1, col_sec_ctrl2 = st.columns(2)
        with col_sec_ctrl1:
            if st.button("➕ Add New Section"):
                st.session_state.manuscript_sections.append({"title": f"New Section {len(st.session_state.manuscript_sections)+1}", "content": "Enter section text here..."})
                st.rerun()
        with col_sec_ctrl2:
            if len(st.session_state.manuscript_sections) > 1 and st.button("🗑️ Delete Last Section"):
                st.session_state.manuscript_sections.pop()
                st.rerun()

        compiled_sections_latex = ""
        for i, sec in enumerate(st.session_state.manuscript_sections):
            with st.expander(f"Section {i+1}: {sec['title']}", expanded=(i < 2)):
                sec['title'] = st.text_input(f"Section Title {i+1}", sec['title'], key=f"sec_title_{i}")
                sec['content'] = st.text_area(f"Section Content {i+1}", sec['content'], key=f"sec_content_{i}")
                
                if sec['title'].lower() == "abstract":
                    compiled_sections_latex += f"\\begin{{abstract}}\n{sec['content']}\n\\end{{abstract}}\n\n"
                else:
                    compiled_sections_latex += f"\\section{{{sec['title']}}}\n{sec['content']}\n\n"

    with tab_math:
        st.subheader("Industrial Engineering & Matrix Equation Studio")
        eq_mode = st.selectbox("Select Equation Generator", ["MILP Objective Function", "Custom Matrix Builder (bmatrix)", "Inventory / Queuing Model"])
        
        if eq_mode == "MILP Objective Function":
            n_vars = st.slider("Number of Decision Variables", 2, 8, 4)
            var_prefix = st.text_input("Variable Symbol Prefix", "x")
            terms = [f"c_{{i}} {var_prefix}_{{{i}}}" for i in range(1, n_vars + 1)]
            math_code = "$$\\min Z = \\sum_{i=1}^{n} c_i x_i = " + " + ".join(terms) + "$$"
            st.markdown("Live Rendered Preview:")
            st.markdown(math_code)
            with st.expander("🧩 Equation source (optional)",expanded=False):
                st.code(math_code, language="latex")
            
        elif eq_mode == "Custom Matrix Builder (bmatrix)":
            m_r = st.slider("Matrix Rows", 2, 5, 3)
            m_c = st.slider("Matrix Columns", 2, 5, 3)
            matrix_body = "\n".join([" & ".join([f"a_{{{r+1}{c+1}}}" for c in range(m_c)]) + " \\\\" for r in range(m_r)])
            math_code = f"$$\n\\begin{{bmatrix}}\n{matrix_body}\n\\end{{bmatrix}}\n$$"
            st.markdown("Live Rendered Preview:")
            st.markdown(math_code)
            st.code(math_code, language="latex")
            
        else:
            math_code = "$$EOQ = \\sqrt{\\frac{2DS}{H}}, \\quad \\text{where } D=\\text{Demand}, S=\\text{Setup Cost}, H=\\text{Holding Cost}$$"
            st.markdown("Live Rendered Preview:")
            st.markdown(math_code)
            st.code(math_code, language="latex")

    with tab_bib:
        st.subheader("Advanced BibTeX Reference Manager")
        col_b1, col_b2 = st.columns(2)
        with col_b1:
            b_key = st.text_input("Citation Key", "suhail2026cognitive")
            b_author = st.text_input("Authors", "Suhail, Mohammed and Collaborators")
        with col_b2:
            b_title = st.text_input("Article/Book Title", "Cognitive Enterprise Operations Suite")
            b_year = st.text_input("Year", "2026")
            
        bib_output = f"@article{{{b_key},\n  author = {{{b_author}}},\n  title = {{{b_title}}},\n  journal = {{Journal of Industrial Engineering Automation}};\n  year = {{{b_year}}}\n}}"
        with st.expander("🧩 BibTeX source (optional)",expanded=False):
            st.code(bib_output, language="bibtex")
        st.download_button("📥 Download References (.bib)", data=bib_output.encode("utf-8"), file_name="references.bib", mime="text/plain")

    with tab_export:
        st.subheader("🚀 Complete Manuscript Compilation & Export")
        
        complete_latex_document = f"""% ==========================================
% Generated via Shoir-IE Research Studio
% Target Publisher: {pub_style}
% Author: {author_name} ({institution_name})
% ==========================================

{custom_preamble_class}
{package_injection_str}
\\title{{{doc_title}}}
\\author{{{author_name} \\\\ \\textit{{{institution_name}}}}}
\\date{{\\today}}

\\begin{{document}}

\\maketitle

{compiled_sections_latex}

\\bibliographystyle{{IEEEtran}}
\\bibliography{{references}}

\\end{{document}}
"""
        st.markdown("Preview Full Source Code:")
        with st.expander("🧩 Full manuscript source (optional)",expanded=False):
            st.code(complete_latex_document, language="latex")
        
        col_dl1, col_dl2 = st.columns(2)
        with col_dl1:
            st.download_button(
                label="📥 Download Complete .tex Source File",
                data=complete_latex_document.encode("utf-8"),
                file_name="manuscript_source.tex",
                mime="text/plain",
                type="primary"
            )
        with col_dl2:
            st.download_button(
                label="📥 Download Compilation Package Bundle (.zip equivalent text)",
                data=complete_latex_document.encode("utf-8"),
                file_name="research_bundle.txt",
                mime="text/plain"
            )
if selected_module == "Statistical Hypothesis Testing":
    from io import BytesIO
    from research_statistics import (
        read_research_upload,
        groupable_columns,
        groups_from_column,
        chi_square_independence,
        finite_numbers,
        levene_test,
        one_sample_t_test,
        paired_from_long,
        paired_t_test,
        rank_test,
        rows_not_used,
        split_groups,
        cohens_d,
        tukey_hsd_table,
        holm_adjust,
    )
    from shoir_numbers import rounding_note
    from shoir_target_engines import run_welch_t_test

    st.title("📊 Research-Grade Statistical Hypothesis Testing Suite")
    st.caption(
        "A stable research workflow: upload data → map variables → validate → test → "
        "review effect size/post-hoc results → export."
    )

    def _preferred_index(columns, patterns):
        lowered = [str(c).strip().lower() for c in columns]
        for pattern in patterns:
            for i, value in enumerate(lowered):
                if pattern in value:
                    return i
        return 0

    def _analysis_excel(dataframe, summary=None, details=None, posthoc=None):
        buf = BytesIO()
        with excel_writer(buf) as writer:
            dataframe.to_excel(writer, sheet_name="Analysis_Data", index=False)
            if summary is not None and not summary.empty:
                summary.to_excel(writer, sheet_name="Test_Result", index=False)
            if details is not None and not details.empty:
                details.to_excel(writer, sheet_name="Group_Details", index=False)
            if posthoc is not None and not posthoc.empty:
                posthoc.to_excel(writer, sheet_name="Post_Hoc", index=False)
        return buf.getvalue()

    # ---------------------------------------------------------------
    # 1. INGESTION
    # ---------------------------------------------------------------
    ingestion_mode = st.radio(
        "Data Ingestion Mode",
        ["Upload CSV/Excel", "Interactive Data Editor", "Benchmark Dataset"],
        horizontal=True,
        key="stats_ingestion_mode",
    )

    df = None
    source_name = "Generated"
    detected_header_row = 0
    available_sheets = []

    if ingestion_mode == "Upload CSV/Excel":
        uploaded_file = st.file_uploader(
            "Upload research dataset",
            type=["csv", "xlsx"],
            key="stats_upload",
            help="Shoir-IE detects title/metadata rows, normalizes headers, removes blank columns, and converts numeric fields.",
        )
        if uploaded_file:
            source_name = uploaded_file.name
            file_bytes = uploaded_file.getvalue()

            if uploaded_file.name.lower().endswith(".xlsx"):
                try:
                    xls = pd.ExcelFile(BytesIO(file_bytes), engine="openpyxl")
                    available_sheets = xls.sheet_names
                except Exception as exc:
                    st.error(f"Excel workbook could not be read: {exc}")

            selected_sheet = None
            if available_sheets:
                selected_sheet = st.selectbox(
                    "Excel sheet",
                    available_sheets,
                    key="stats_sheet",
                    help="Choose the sheet containing the observations. Shoir-IE will detect the table header automatically.",
                )

            try:
                df, detected_header_row, _ = read_research_upload(
                    file_bytes,
                    uploaded_file.name,
                    selected_sheet,
                )
            except Exception as exc:
                st.error(f"Dataset could not be loaded: {exc}")
                df = None

            if df is not None and not df.empty:
                for note in df.attrs.get("comma_notes", []):
                    st.warning(note)
                if detected_header_row > 0:
                    st.success(
                        f"✅ Detected the table header on source row {detected_header_row + 1} "
                        "and removed the title/metadata rows above it."
                    )
                unnamed = [c for c in df.columns if str(c).lower().startswith("unnamed")]
                if unnamed:
                    st.error(f"❌ Unresolved blank columns remain: {', '.join(map(str, unnamed))}")
                else:
                    st.success("✅ No Unnamed columns remain after cleaning.")

    elif ingestion_mode == "Interactive Data Editor":
        df = st.data_editor(
            pd.DataFrame({
                "Process_A": [88.5, 91.2, 84.1, 89.0, 92.4, 87.1, 85.9, 90.3],
                "Process_B": [82.1, 85.4, 80.0, 83.2, 86.1, 81.9, 79.8, 84.5],
                "Shift": ["Morning", "Evening", "Night", "Morning", "Evening", "Night", "Morning", "Evening"],
            }),
            num_rows="dynamic",
            use_container_width=True,
        )
    else:
        np.random.seed(42)
        df = pd.DataFrame({
            "Control_Group": np.random.normal(78.5, 3.8, 120),
            "Treatment_Group": np.random.normal(83.2, 4.1, 120),
            "Operator": np.random.choice(["Alpha", "Beta", "Gamma"], 120),
        })

    if df is not None and not df.empty:
        df = df.dropna(axis=0, how="all").copy()
        numeric_cols = df.select_dtypes(include=np.number).columns.tolist()
        categorical_cols = df.select_dtypes(include=["object", "category", "string"]).columns.tolist()
        grouping_candidates = groupable_columns(df, max_unique=30)

        # Make the column names immediately visible, so a bad upload can never
        # silently turn into Scenario ID / Unnamed selections.
        st.markdown("---")
        st.subheader("🔎 Data Readiness & Column Map")
        q1, q2, q3, q4 = st.columns(4)
        q1.metric("Rows", f"{len(df):,}")
        q2.metric("Numeric columns", f"{len(numeric_cols):,}")
        q3.metric("Grouping candidates", f"{len(grouping_candidates):,}")
        q4.metric("Missing cells", f"{int(df.isna().sum().sum()):,}")

        if numeric_cols:
            st.caption("Numeric columns: " + ", ".join(map(str, numeric_cols)))
        if grouping_candidates:
            st.caption("Group-capable columns: " + ", ".join(map(str, grouping_candidates)))
        else:
            st.warning(
                "No group-capable column was detected. You can still use the two-numeric-column "
                "t-test layouts, or add a condition/group column."
            )

        with st.expander("Preview cleaned data", expanded=False):
            show_first(df, 25, use_container_width=True)

        st.markdown("---")
        st.subheader("⚙️ Test Configuration & Parameters")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            test_category = st.selectbox(
                "Test Category",
                ["Parametric", "Non-Parametric", "Variance & Goodness"],
                key="stats_category",
            )
        with c2:
            if test_category == "Parametric":
                test_type = st.selectbox(
                    "Select Test",
                    ["One-Sample t-Test", "Independent Two-Sample t-Test", "Paired t-Test", "One-Way ANOVA"],
                    key="stats_test_type",
                )
            elif test_category == "Non-Parametric":
                test_type = st.selectbox(
                    "Select Test",
                    ["Mann-Whitney U Test", "Kruskal-Wallis H-Test"],
                    key="stats_test_type",
                )
            else:
                test_type = st.selectbox(
                    "Select Test",
                    ["Chi-Square Test of Independence", "Levene's Homogeneity Test"],
                    key="stats_test_type",
                )
        with c3:
            alpha = st.selectbox("Significance Level (α)", [0.01, 0.05, 0.10], index=1, key="stats_alpha")
        with c4:
            alternative = st.selectbox(
                "Alternative Hypothesis",
                ["two-sided", "less", "greater"],
                key="stats_alt",
            )

        cfg = {}

        if test_type == "One-Sample t-Test":
            if not numeric_cols:
                st.error("A numeric target column is required.")
            else:
                default_idx = _preferred_index(numeric_cols, ["decision regret", "regret", "response", "outcome", "score"])
                cfg["target_col"] = st.selectbox(
                    "Numeric Target Column",
                    numeric_cols,
                    index=default_idx,
                    key="stats_onesample_target",
                )
                cfg["pop_mean"] = st.number_input(
                    "Hypothesized Mean (μ₀)",
                    value=0.0,
                    key="stats_pop_mean",
                )

        elif test_type in ["Independent Two-Sample t-Test", "Mann-Whitney U Test"]:
            # Keep the simple two-numeric-column workflow available and make the
            # more flexible group-column mode an explicit option.
            layout = st.radio(
                "Comparison Layout",
                ["Variable / Group 1 + Variable / Group 2 (simple)", "Numeric Outcome + Grouping Column"],
                horizontal=True,
                key="stats_ind_layout",
            )

            if layout.startswith("Variable"):
                cfg["mode"] = "columns"
                if len(numeric_cols) < 2:
                    st.error("At least two numeric columns are required.")
                else:
                    idx_a = _preferred_index(numeric_cols, ["0%", "control", "baseline", "group 1", "decision regret"])
                    idx_b = 0 if idx_a != 0 else 1
                    cfg["col_a"] = st.selectbox("Variable / Group 1", numeric_cols, index=idx_a, key="stats_ind_a")
                    cfg["col_b"] = st.selectbox("Variable / Group 2", numeric_cols, index=idx_b, key="stats_ind_b")
            else:
                cfg["mode"] = "group"
                if not numeric_cols or not grouping_candidates:
                    st.error("This layout requires a numeric outcome and a grouping column.")
                else:
                    cfg["target_col"] = st.selectbox(
                        "Numeric Outcome",
                        numeric_cols,
                        index=_preferred_index(numeric_cols, ["decision regret", "regret", "outcome", "response"]),
                        key="stats_ind_target",
                    )
                    group_options = [c for c in grouping_candidates if c != cfg["target_col"]]
                    if not group_options:
                        st.error("No grouping column is available.")
                    else:
                        cfg["group_col"] = st.selectbox(
                            "Grouping / Condition Column",
                            group_options,
                            index=_preferred_index(group_options, ["experiment", "group", "condition", "treatment"]),
                            key="stats_ind_groupcol",
                        )
                        gser = groups_from_column(df, cfg["group_col"])
                        vals = sorted([str(v) for v in pd.unique(gser.dropna())])
                        if len(vals) >= 2:
                            cfg["group_1"] = st.selectbox("Group 1", vals, index=0, key="stats_ind_g1")
                            cfg["group_2"] = st.selectbox("Group 2", vals, index=1, key="stats_ind_g2")

        elif test_type == "Paired t-Test":
            # Legacy-compatible two-column mode is the default. The long-format
            # option is available for general research datasets.
            layout = st.radio(
                "Paired Data Layout",
                ["Variable / Group 1 + Variable / Group 2 (simple)", "Long Format: Outcome + Pair ID + Condition"],
                horizontal=True,
                key="stats_paired_layout",
            )

            if layout.startswith("Variable"):
                cfg["mode"] = "columns"
                if len(numeric_cols) < 2:
                    st.error("At least two numeric columns are required for a paired t-test.")
                else:
                    idx_a = _preferred_index(numeric_cols, ["0% uncertainty", "0% conflict", "baseline", "control", "group 1", "decision regret"])
                    idx_b = 0 if idx_a != 0 else 1
                    cfg["col_a"] = st.selectbox(
                        "Variable / Group 1",
                        numeric_cols,
                        index=idx_a,
                        key="stats_paired_a",
                    )
                    cfg["col_b"] = st.selectbox(
                        "Variable / Group 2",
                        numeric_cols,
                        index=idx_b,
                        key="stats_paired_b",
                    )
                if len(numeric_cols) >= 2:
                    st.caption("Use two columns containing the paired outcome measurements. The row order must represent the same entity/scenario in both columns.")

            else:
                cfg["mode"] = "long"
                if not numeric_cols or not grouping_candidates:
                    st.error("Long-format paired testing requires a numeric outcome and condition column.")
                else:
                    cfg["target_col"] = st.selectbox(
                        "Numeric Outcome",
                        numeric_cols,
                        index=_preferred_index(numeric_cols, ["decision regret", "regret", "outcome", "response"]),
                        key="stats_paired_target",
                    )
                    possible_id = [c for c in df.columns if c != cfg["target_col"]]
                    id_candidates = [
                        c for c in possible_id
                        if re.search(r"\b(id|identifier|scenario|subject|sample|batch|machine)\b", str(c), re.I)
                    ]
                    cfg["pair_col"] = st.selectbox(
                        "Pair / Entity ID",
                        id_candidates or possible_id,
                        index=_preferred_index(id_candidates or possible_id, ["scenario id", "subject id", "sample id", "id"]),
                        key="stats_paired_id",
                    )
                    cond_options = [c for c in grouping_candidates if c not in {cfg["target_col"], cfg["pair_col"]}]
                    if not cond_options:
                        st.error("No condition column is available.")
                    else:
                        cfg["condition_col"] = st.selectbox(
                            "Condition Column",
                            cond_options,
                            index=_preferred_index(cond_options, ["experiment", "condition", "group", "treatment"]),
                            key="stats_paired_condition",
                        )
                        cser = groups_from_column(df, cfg["condition_col"])
                        vals = sorted([str(v) for v in pd.unique(cser.dropna())])
                        if len(vals) >= 2:
                            cfg["condition_1"] = st.selectbox("Condition 1", vals, index=0, key="stats_paired_c1")
                            cfg["condition_2"] = st.selectbox("Condition 2", vals, index=1, key="stats_paired_c2")

        elif test_type in ["One-Way ANOVA", "Kruskal-Wallis H-Test"]:
            if not numeric_cols:
                st.error("A numeric outcome column is required.")
            else:
                cfg["val_col"] = st.selectbox(
                    "Dependent Variable (Numeric)",
                    numeric_cols,
                    index=_preferred_index(numeric_cols, ["decision regret", "regret", "outcome", "response"]),
                    key="stats_anova_target",
                )
                group_options = [c for c in grouping_candidates if c != cfg["val_col"]]
                if not group_options:
                    st.error("No categorical/discrete grouping column is available.")
                else:
                    cfg["group_col"] = st.selectbox(
                        "Independent Grouping Column",
                        group_options,
                        index=_preferred_index(group_options, ["experiment", "group", "condition", "treatment"]),
                        key="stats_anova_group",
                    )
                    gser = groups_from_column(df, cfg["group_col"])
                    cfg["detected_groups"] = sorted([str(v) for v in pd.unique(gser.dropna())])
                    st.info(
                        f"Detected {len(cfg['detected_groups'])} groups: "
                        + ", ".join(cfg["detected_groups"][:20])
                        + ("…" if len(cfg["detected_groups"]) > 20 else "")
                    )

        elif test_type == "Chi-Square Test of Independence":
            cat_options = categorical_cols or grouping_candidates
            if len(cat_options) < 2:
                st.error("Two categorical/discrete columns are required.")
            else:
                cfg["cat_1"] = st.selectbox("Categorical Column 1", cat_options, key="stats_chi1")
                cat2 = [c for c in cat_options if c != cfg["cat_1"]]
                cfg["cat_2"] = st.selectbox("Categorical Column 2", cat2, key="stats_chi2")

        else:
            if not numeric_cols or not grouping_candidates:
                st.error("Levene's test requires a numeric outcome and grouping column.")
            else:
                cfg["levene_val"] = st.selectbox("Numeric Outcome", numeric_cols, key="stats_lev_val")
                lev_options = [c for c in grouping_candidates if c != cfg["levene_val"]]
                cfg["levene_group"] = st.selectbox("Grouping Column", lev_options, key="stats_lev_group")

        # ---------------------------------------------------------------
        # 3. ASSUMPTION DIAGNOSTICS
        # ---------------------------------------------------------------
        st.markdown("---")
        st.subheader("🔍 Automated Assumption Diagnostics")

        def _safe_shapiro(series):
            x = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype=float)
            if len(x) < 3:
                return np.nan, np.nan
            x = x[:5000]
            try:
                result = stats.shapiro(x)
                return float(result.statistic), float(result.pvalue)
            except Exception:
                return np.nan, np.nan

        diag_col = (
            cfg.get("target_col")
            or cfg.get("val_col")
            or cfg.get("levene_val")
            or cfg.get("col_a")
        )

        if diag_col in df.columns:
            _, diag_p = _safe_shapiro(df[diag_col])
            d1, d2, d3 = st.columns(3)
            d1.metric("Normality p-value (all rows)", "N/A" if np.isnan(diag_p) else f"{diag_p:.4f}", help="Shapiro-Wilk test on the whole column. When groups have different averages, a low value here does not show that the groups themselves are not normal.")
            d2.metric("Valid values", f"{df[diag_col].notna().sum():,}")
            d3.metric("Duplicate rows", f"{int(duplicated_rows(df).sum()):,}")

        # ---------------------------------------------------------------
        # 4. EXECUTION
        # ---------------------------------------------------------------
        st.markdown("---")
        if st.button("🚀 Run Rigorous Statistical Analysis", type="primary", use_container_width=True, key="stats_run"):
            stat_value = np.nan
            p_value = np.nan
            df_value = np.nan
            effect_label = ""
            effect_value = np.nan
            detail_rows = []
            groups_left_out = []
            unused = without_partner = 0
            doubt = ""
            posthoc_df = pd.DataFrame()

            try:
                if test_type == "One-Sample t-Test":
                    res = one_sample_t_test(finite_numbers(df[cfg["target_col"]]), cfg["pop_mean"], alternative)
                    doubt = rounding_note([finite_numbers(df[cfg["target_col"]])])
                    stat_value, p_value, df_value = res["statistic"], res["p_value"], res["df"]
                    effect_label, effect_value = "Cohen's d vs μ₀", res["effect"]
                    unused = rows_not_used(df, [cfg["target_col"]])

                elif test_type in ["Independent Two-Sample t-Test", "Mann-Whitney U Test"]:
                    if cfg["mode"] == "group":
                        if cfg["group_1"] == cfg["group_2"]:
                            raise ValueError("Choose two different groups.")
                        gser = groups_from_column(df, cfg["group_col"])
                        x = finite_numbers(df.loc[(gser == cfg["group_1"]).fillna(False), cfg["target_col"]])
                        y = finite_numbers(df.loc[(gser == cfg["group_2"]).fillna(False), cfg["target_col"]])
                        unused = rows_not_used(df, [cfg["target_col"]], [cfg["group_col"]])
                        label_x, label_y = cfg["group_1"], cfg["group_2"]
                    else:
                        if cfg["col_a"] == cfg["col_b"]:
                            raise ValueError("Choose two different columns.")
                        x, y = finite_numbers(df[cfg["col_a"]]), finite_numbers(df[cfg["col_b"]])
                        unused = rows_not_used(df, [cfg["col_a"]]) + rows_not_used(df, [cfg["col_b"]])
                        label_x, label_y = cfg["col_a"], cfg["col_b"]

                    if len(x) < 2 or len(y) < 2:
                        raise ValueError("Each comparison group needs at least two valid observations.")

                    doubt = rounding_note([x, y])
                    if test_type == "Independent Two-Sample t-Test":
                        res = run_welch_t_test(x.tolist(), y.tolist(), alternative=alternative)
                        stat_value, p_value, df_value = res["t_statistic"], res["p_value"], res["degrees_of_freedom"]
                        effect_label, effect_value = "Cohen's d", cohens_d(x, y)
                    else:
                        res = rank_test([x, y], alternative)
                        stat_value, p_value = res["statistic"], res["p_value"]
                        df_value = np.nan
                        effect_label = "Rank-biserial effect"
                        effect_value = calc.rank_biserial(stat_value, len(x), len(y))

                    detail_rows = [
                        {"Group": label_x, "N": len(x), "Mean": float(x.mean()), "SD": float(x.std(ddof=1))},
                        {"Group": label_y, "N": len(y), "Mean": float(y.mean()), "SD": float(y.std(ddof=1))},
                    ]

                elif test_type == "Paired t-Test":
                    if cfg["mode"] == "columns":
                        if cfg["col_a"] == cfg["col_b"]:
                            raise ValueError("Choose two different columns.")
                        aligned = pd.concat(
                            [pd.to_numeric(df[cfg["col_a"]], errors="coerce"),
                             pd.to_numeric(df[cfg["col_b"]], errors="coerce")],
                            axis=1,
                        ).replace([np.inf, -np.inf], np.nan).dropna()
                        unused = rows_not_used(df, [cfg["col_a"], cfg["col_b"]])
                        label_x, label_y = cfg["col_a"], cfg["col_b"]
                        x = aligned.iloc[:, 0].to_numpy(dtype=float)
                        y = aligned.iloc[:, 1].to_numpy(dtype=float)
                    else:
                        if cfg["condition_1"] == cfg["condition_2"]:
                            raise ValueError("Choose two different conditions.")
                        unused = rows_not_used(df, [cfg["target_col"]], [cfg["pair_col"], cfg["condition_col"]])
                        pivot = paired_from_long(
                            df,
                            cfg["target_col"],
                            cfg["pair_col"],
                            cfg["condition_col"],
                            cfg["condition_1"],
                            cfg["condition_2"],
                        )
                        without_partner = pivot.attrs["without_partner"]
                        if len(pivot) < 2:
                            raise ValueError("Fewer than two complete matched pairs are available.")
                        x = pivot.iloc[:, 0].to_numpy(dtype=float)
                        y = pivot.iloc[:, 1].to_numpy(dtype=float)
                        label_x, label_y = cfg["condition_1"], cfg["condition_2"]

                    res = paired_t_test(x, y, alternative)
                    doubt = rounding_note([x - y], [*x, *y])
                    mean_diff = float(np.mean(x - y))
                    stat_value, p_value, df_value = res["statistic"], res["p_value"], res["df"]
                    effect_label, effect_value = "Paired Cohen's d", res["effect"]
                    detail_rows = [
                        {"Condition": label_x, "N matched": len(x), "Mean": float(x.mean()), "SD": float(np.std(x, ddof=1))},
                        {"Condition": label_y, "N matched": len(y), "Mean": float(y.mean()), "SD": float(np.std(y, ddof=1))},
                        {"Paired Mean Difference": mean_diff, "N matched": len(x)},
                    ]

                elif test_type in ["One-Way ANOVA", "Kruskal-Wallis H-Test"]:
                    group_arrays, groups_left_out = split_groups(df, cfg["group_col"], cfg["val_col"])
                    unused = rows_not_used(df, [cfg["val_col"]], [cfg["group_col"]])
                    arrays = list(group_arrays.values())
                    doubt = rounding_note(arrays)
                    if test_type == "One-Way ANOVA":
                        res = run_one_way_anova({name: vals.tolist() for name, vals in group_arrays.items()})
                        stat_value, p_value, df_value = res["f_statistic"], res["p_value"], res["df_between"]
                        effect_label, effect_value = "Eta squared (η²)", res["eta_squared"]
                    else:
                        res = rank_test(arrays, kruskal=True)
                        stat_value, p_value = res["statistic"], res["p_value"]
                        df_value = len(arrays) - 1

                    detail_rows = [
                        {"Group": name, "N": len(vals), "Mean": float(vals.mean()), "SD": float(vals.std(ddof=1))}
                        for name, vals in group_arrays.items()
                    ]
                    if test_type == "One-Way ANOVA" and p_value < alpha:
                        posthoc_df = tukey_hsd_table(group_arrays)

                elif test_type == "Chi-Square Test of Independence":
                    refuse_large_pivot(df, [cfg["cat_1"], cfg["cat_2"]], 1)
                    res = chi_square_independence(df, cfg["cat_1"], cfg["cat_2"])
                    stat_value, p_value, df_value = res["statistic"], res["p_value"], float(res["df"])
                    unused = rows_not_used(df, [], [cfg["cat_1"], cfg["cat_2"]])
                    if res["low_expected"]:
                        st.warning(f"{res['low_expected']} of {res['cells']} cells have an expected count below 5. The p-value is only approximate.")

                else:
                    group_arrays, groups_left_out = split_groups(df, cfg["levene_group"], cfg["levene_val"])
                    unused = rows_not_used(df, [cfg["levene_val"]], [cfg["levene_group"]])
                    res = levene_test(list(group_arrays.values()))
                    doubt = rounding_note(list(group_arrays.values()))
                    stat_value, p_value, df_value = res["statistic"], res["p_value"], res["df"]

                if not (np.isfinite(stat_value) and np.isfinite(p_value)):
                    raise ValueError("The test cannot be calculated from these values. They may all be the same.")

                decision = (
                    "Reject H₀ — statistically significant at the selected α."
                    if p_value < alpha
                    else "Fail to reject H₀ — the test did not detect a statistically significant difference at the selected α."
                )

                summary = pd.DataFrame([{
                    "Test Performed": test_type,
                    "Significance Level (α)": alpha,
                    "Alternative Hypothesis": alternative if test_type in {"One-Sample t-Test", "Independent Two-Sample t-Test", "Mann-Whitney U Test", "Paired t-Test"} else "not used by this test",
                    "Test Statistic": round(stat_value, 6) if not np.isnan(stat_value) else np.nan,
                    "P-Value": round(p_value, 8) if not np.isnan(p_value) else np.nan,
                    "Degrees of Freedom": df_value,
                    "Effect Size": effect_value,
                    "Effect Metric": effect_label,
                    "Final Conclusion": decision,
                    "Groups Left Out": ", ".join(groups_left_out),
                    "Rows Not Used": unused,
                    "Rows Without a Partner": without_partner,
                    "Doubt": doubt,
                    "Source Dataset": source_name,
                }])

                st.success(f"**Result:** {decision} | " + (f"p = {p_value:.8f}" if p_value >= 1e-8 else "p is below 0.00000001"))
                if unused:
                    st.warning(f"{unused} row(s) without a usable number or name in the chosen columns were not used.")
                if doubt:
                    st.warning(doubt)
                if without_partner:
                    st.warning(f"{without_partner} row(s) were not used, because the same ID has no value under the other condition.")
                if groups_left_out:
                    st.warning(f"Left out, because a group needs two or more numbers: {', '.join(groups_left_out)}.")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Test statistic", "N/A" if np.isnan(stat_value) else f"{stat_value:.4f}")
                m2.metric("p-value", "N/A" if np.isnan(p_value) else f"{p_value:.6f}")
                m3.metric("α", f"{alpha:.2f}")
                m4.metric(effect_label or "Effect size", "N/A" if np.isnan(effect_value) else f"{effect_value:.4f}")

                if detail_rows:
                    st.markdown("#### Group / Condition Summary")
                    st.dataframe(pd.DataFrame(detail_rows), use_container_width=True)

                if test_type == "One-Way ANOVA" and not posthoc_df.empty:
                    st.markdown("#### 🔬 Tukey HSD Post-Hoc Comparisons")
                    st.dataframe(posthoc_df, use_container_width=True)
                    st.caption("Tukey HSD is automatically generated after a significant one-way ANOVA.")

                payload = _analysis_excel(
                    df,
                    summary=summary,
                    details=pd.DataFrame(detail_rows),
                    posthoc=posthoc_df,
                )
                st.download_button(
                    "📥 Download Analysis Workbook",
                    data=payload,
                    file_name="shoir_ie_statistical_analysis_results.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary",
                    key="stats_download_results",
                )

            except Exception as exc:
                st.error(f"Analysis could not be completed: {plain_reason(exc)}")

        st.markdown("---")
        with st.expander("🧭 Exploratory Factor Scan", expanded=False):
            st.caption(
                "For exploratory screening only. This compares a numeric outcome across each suitable "
                "low-cardinality factor and reports Holm-adjusted p-values."
            )
            scan_outcome = st.selectbox(
                "Outcome for factor scan",
                numeric_cols,
                index=_preferred_index(numeric_cols, ["decision regret", "regret", "outcome", "response"]),
                key="stats_scan_outcome",
            )
            scan_candidates = [c for c in grouping_candidates if c != scan_outcome]
            if scan_candidates and st.button("Run Exploratory Factor Scan", key="stats_scan_run"):
                scan_rows, scan_skipped = [], []
                for factor in scan_candidates:
                    try:
                        groups, few = split_groups(df, factor, scan_outcome)
                        r = run_one_way_anova({name: vals.tolist() for name, vals in groups.items()})
                    except ValueError as exc:
                        scan_skipped.append(f"{factor}: {exc}")
                        continue
                    scan_rows.append({
                        "Factor": factor,
                        "Groups": r["group_count"],
                        "N": r["observation_count"],
                        "F statistic": r["f_statistic"],
                        "Raw p-value": r["p_value"],
                        "Eta squared": r["eta_squared"],
                        "Groups left out": ", ".join(few),
                        "Rows not used": rows_not_used(df, [scan_outcome], [factor]),
                    })
                if scan_rows:
                    scan_df = pd.DataFrame(scan_rows)
                    scan_df["Holm adjusted p-value"] = holm_adjust(
                        scan_df["Raw p-value"].to_numpy(dtype=float)
                    )
                    st.dataframe(
                        scan_df.sort_values("Holm adjusted p-value").reset_index(drop=True),
                        use_container_width=True,
                    )
                if scan_skipped:
                    st.warning("Not tested:\n\n" + "\n\n".join(f"- {reason}" for reason in scan_skipped))

        if st.button("↩️ Reset Statistical Analysis", use_container_width=True, key="stats_reset"):
            for key in list(st.session_state.keys()):
                if str(key).startswith("stats_"):
                    del st.session_state[key]
            st.rerun()

# AGV FLEET DISPATCHER: a planning board and simple simulation, not connected to vehicles
# ==============================================================================
if selected_module == "AGV Fleet Dispatcher":
    # 1. Initialize Comprehensive Enterprise Session State
    if "facility_name" not in st.session_state:
        st.session_state.facility_name = "Shoir-IE Smart Plant - Riyadh Sector A"
    if "grid_size_x" not in st.session_state:
        st.session_state.grid_size_x = 12
    if "grid_size_y" not in st.session_state:
        st.session_state.grid_size_y = 12
    
    if "facility_stations" not in st.session_state:
        st.session_state.facility_stations = [
            {"name": "Warehouse Rack Alpha", "x": 1, "y": 2, "type": "Pickup"},
            {"name": "Assembly Line Alpha", "x": 10, "y": 10, "type": "Dropoff"},
            {"name": "Conveyor Station 1", "x": 6, "y": 5, "type": "Dropoff"},
            {"name": "Receiving Dock Beta", "x": 2, "y": 9, "type": "Pickup"},
            {"name": "Charging Bay Central", "x": 6, "y": 1, "type": "Charging"}
        ]

    if "agv_fleet" not in st.session_state:
        st.session_state.agv_fleet = [
            {"id": "AMR-01", "x": 1, "y": 2, "status": "NAVIGATING", "battery": 92, "payload": "SKU-A101", "destination": "Assembly Line Alpha", "dist_traveled": 142.5},
            {"id": "AMR-02", "x": 6, "y": 5, "status": "PICKING", "battery": 78, "payload": "Pallet-B2", "destination": "Conveyor Station 1", "dist_traveled": 98.0},
            {"id": "AMR-03", "x": 10, "y": 2, "status": "IDLE", "battery": 88, "payload": "None", "destination": "Home Dock", "dist_traveled": 210.3},
            {"id": "AMR-04", "x": 6, "y": 1, "status": "CHARGING", "battery": 21, "payload": "None", "destination": "Charging Bay Central", "dist_traveled": 315.0}
        ]

    if "task_queue" not in st.session_state:
        st.session_state.task_queue = [
            {"task_id": "TSK-901", "priority": "🔴 High (Emergency)", "pickup": "Warehouse Rack Alpha", "dropoff": "Assembly Line Alpha", "status": "In Progress"},
            {"task_id": "TSK-902", "priority": "🟡 Medium", "pickup": "Receiving Dock Beta", "dropoff": "Conveyor Station 1", "status": "Queued"}
        ]

    if "restricted_nodes" not in st.session_state:
        st.session_state.restricted_nodes = [{"x": 4, "y": 4}, {"x": 4, "y": 5}]

    # The Digital Twin page keeps the same fleet under "agv_id" and may lack the fields used here.
    from industrial_platform import _known_number
    for unit in st.session_state.agv_fleet:
        unit.setdefault("id", unit.get("agv_id", "AMR"))
        for field in ("x", "y", "battery", "dist_traveled"):
            if field in unit:
                number = _known_number(unit[field])
                unit[field] = int(number) if number is not None and number.is_integer() else number
        for field, default in (("x", None), ("y", None), ("status", "IDLE"), ("battery", None), ("payload", "None"), ("destination", ""), ("dist_traveled", 0.0)):
            if unit.get(field) is None or unit[field] != unit[field]:
                unit[field] = default

    st.markdown(f"### 🚚 AGV Fleet Dispatcher: {st.session_state.facility_name}")
    st.warning(
        "This page is a simulation. It is not connected to any vehicle, so it cannot move, stop or locate one, and it does not check for collisions. "
        "To stop a real vehicle, use its physical emergency stop or your fleet control system."
    )
    st.caption("The page starts with sample vehicles, stations and tasks. Replace them with your own in Facility & Fleet Setup.")

    fleet = st.session_state.agv_fleet
    active_units = sum(1 for r in fleet if r.get('status', 'IDLE') != 'CHARGING')
    # A battery level that is not known stays unknown. It is never shown as full.
    known_batt = [r["battery"] for r in fleet if r["battery"] is not None]
    avg_batt = f"{sum(known_batt) // len(known_batt):.0f}%" if known_batt else "Not known"
    total_dist = sum(r.get('dist_traveled', 0.0) for r in fleet)

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric(label="Units Not Charging", value=f"{active_units} / {len(fleet)}")
    with col2:
        st.metric(label="Average Battery", value=avg_batt, delta="Simulated", delta_color="off")
    with col3:
        st.metric(label="Configured Nodes", value=f"{len(st.session_state.facility_stations)} Stations")
    with col4:
        st.metric(label="Distance Traveled", value=f"{total_dist:.1f} m", delta="Simulated", delta_color="off")

    st.markdown("<div style='margin: 16px 0;'></div>", unsafe_allow_html=True)

    # 4. Modern Styled Multi-Tab Navigation
    tab_map, tab_setup, tab_dispatch, tab_battery, tab_sim, tab_analytics = st.tabs([
        "🗺️ Simulated Map", 
        "📐 Facility & Fleet Setup",
        "⚡ Task Queue", 
        "🔋 Batteries", 
        "🚨 Disruption Simulation", 
        "📊 Fleet Summary"
    ])

    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go

    df_fleet = pd.DataFrame(fleet)
    df_stations = pd.DataFrame(st.session_state.facility_stations)
    df_tasks = pd.DataFrame(st.session_state.task_queue)
    df_obstacles = pd.DataFrame(st.session_state.restricted_nodes) if st.session_state.restricted_nodes else pd.DataFrame(columns=["x", "y"])

    # TAB 1: Digital Twin Live Map
    with tab_map:
        st.markdown("#### 🌐 Simulated Vehicle Positions")
        
        c_sim1, c_sim2 = st.columns([1, 3])
        with c_sim1:
            st.markdown("<div style='padding-top: 10px;'></div>", unsafe_allow_html=True)
            if st.button("🔄 Step Simulation Tick", use_container_width=True, type="primary"):
                station_at = {station["name"]: (station["x"], station["y"]) for station in st.session_state.facility_stations}
                for r in st.session_state.agv_fleet:
                    if r.get("status") == "NAVIGATING":
                        if r["x"] is None or r["y"] is None:
                            continue  # Its place is not known, so it cannot be moved.
                        goal_x, goal_y = station_at.get(r["destination"], (r["x"], r["y"]))
                        step_x, step_y = int(np.sign(goal_x - r["x"])), int(np.sign(goal_y - r["y"]))
                        if not step_x and not step_y:
                            r["status"] = "IDLE"
                            continue
                        r["x"], r["y"] = r["x"] + step_x, r["y"] + step_y
                        r["dist_traveled"] += float(np.hypot(step_x, step_y))
                        if r["battery"] is None:
                            continue
                        r["battery"] = max(5, r["battery"] - 2)
                        if r["battery"] <= 20:
                            r["status"] = "CHARGING"
                            r["destination"] = "Charging Bay"
                    elif r.get("status") == "CHARGING":
                        if r["battery"] is None:
                            continue
                        r["battery"] = min(100, r["battery"] + 15)
                        if r["battery"] >= 95:
                            r["status"] = "IDLE"
                st.rerun()
            
            st.markdown("---")
            st.caption(
                "Each tick moves a navigating unit one cell straight toward its destination and uses 2% battery. A unit at 20% or less stops to charge. "
                "Paths are not planned: units ignore blocked cells and each other."
            )

        fig = go.Figure()

        # Restricted Nodes
        if not df_obstacles.empty:
            fig.add_trace(go.Scatter(
                x=df_obstacles["x"], y=df_obstacles["y"],
                mode="markers",
                marker=dict(size=18, color="#f43f5e", symbol="x", line=dict(width=2, color="white")),
                name="Blocked Aisles"
            ))

        # Stations
        if not df_stations.empty:
            fig.add_trace(go.Scatter(
                x=df_stations["x"], y=df_stations["y"],
                mode="text+markers",
                text=df_stations["name"],
                textposition="bottom center",
                marker=dict(size=16, color="#fbbf24", symbol="square", line=dict(width=1, color="white")),
                name="Workstations"
            ))

        # AGV Fleet
        unplaced = [str(r["id"]) for r in st.session_state.agv_fleet if r["x"] is None or r["y"] is None]
        if unplaced:
            st.caption(f"Not drawn, because no position is entered: {', '.join(unplaced)}.")
        if not df_fleet.empty and "x" in df_fleet.columns and "y" in df_fleet.columns:
            fig.add_trace(go.Scatter(
                x=df_fleet["x"], y=df_fleet["y"],
                mode="text+markers",
                text=df_fleet["id"],
                textposition="top center",
                marker=dict(size=30, color=df_fleet["status"].map({
                    "NAVIGATING": "#10b981", 
                    "IDLE": "#6366f1", 
                    "PICKING": "#8b5cf6", 
                    "CHARGING": "#f97316"
                }).fillna("#6366f1"), symbol="circle", line=dict(width=3, color="white")),
                name="AMR Units",
                hovertemplate="<b>%{text}</b><br>Battery: %{customdata[0]}%<br>Status: %{customdata[1]}<br>Payload: %{customdata[2]}<extra></extra>",
                customdata=df_fleet[["battery", "status", "payload"]].values
            ))

        mx, my = st.session_state.grid_size_x, st.session_state.grid_size_y
        fig.update_layout(
            height=480,
            margin=dict(l=15, r=15, t=15, b=15),
            plot_bgcolor="#0b0f19",
            paper_bgcolor="#0b0f19",
            font=dict(color="#f3f4f6", family="sans-serif"),
            xaxis=dict(showgrid=True, gridcolor="#1f2937", range=[-0.5, mx + 0.5], title="Facility X-Axis (meters)"),
            yaxis=dict(showgrid=True, gridcolor="#1f2937", range=[-0.5, my + 0.5], title="Facility Y-Axis (meters)"),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, bgcolor="rgba(0,0,0,0)")
        )
        st.plotly_chart(fig, use_container_width=True)

    # TAB 2: Facility & Fleet Setup
    with tab_setup:
        st.markdown("#### 📐 Facility & Fleet Setup")
        
        col_set1, col_set2 = st.columns(2)
        
        with col_set1:
            st.markdown("##### 1. Plant Identification & Grid Layout")
            with st.form("fac_config_form"):
                new_fn = st.text_input("Facility Name", value=st.session_state.facility_name)
                gx = st.number_input("Grid Max X (meters)", 5, 50, st.session_state.grid_size_x)
                gy = st.number_input("Grid Max Y (meters)", 5, 50, st.session_state.grid_size_y)
                if st.form_submit_button("💾 Save Facility Layout", use_container_width=True):
                    st.session_state.facility_name = new_fn
                    st.session_state.grid_size_x = int(gx)
                    st.session_state.grid_size_y = int(gy)
                    shoir_notices.success("Facility layout updated successfully!")
                    st.rerun()

            st.markdown("##### 2. Add New Workstation / Node")
            with st.form("add_stn_form"):
                sn = st.text_input("Station Name", value="Assembly Bay 2")
                sx = st.number_input("X Coordinate", 0, 50, 3)
                sy = st.number_input("Y Coordinate", 0, 50, 3)
                stype = st.selectbox("Station Type", ["Pickup", "Dropoff", "Charging", "Buffer"])
                if st.form_submit_button("➕ Add Station", use_container_width=True):
                    st.session_state.facility_stations.append({"name": sn, "x": int(sx), "y": int(sy), "type": stype})
                    shoir_notices.success(f"Workstation **{sn}** added!")
                    st.rerun()

        with col_set2:
            st.markdown("##### 3. Add Custom AMR / AGV Unit")
            with st.form("add_amr_form"):
                amr_id = st.text_input("AMR Unit ID", value=f"AMR-0{len(fleet)+1}")
                amr_x = st.number_input("Initial X Coord", 0, 50, 0)
                amr_y = st.number_input("Initial Y Coord", 0, 50, 0)
                amr_batt = st.slider("Starting Battery %", 10, 100, 95)
                amr_payload = st.text_input("Initial Payload / SKU", value="Pallet-Standard")
                if st.form_submit_button("➕ Add AMR Unit", use_container_width=True):
                    st.session_state.agv_fleet.append({
                        "id": amr_id, "x": int(amr_x), "y": int(amr_y), "status": "IDLE", 
                        "battery": int(amr_batt), "payload": amr_payload, "destination": "Home Dock", "dist_traveled": 0.0
                    })
                    shoir_notices.success(f"AMR unit **{amr_id}** added.")
                    st.rerun()

        st.markdown("---")
        st.markdown("##### Fleet List")
        st.dataframe(df_fleet, use_container_width=True, hide_index=True)

    # TAB 3: Smart Task Queue & Priority Dispatcher
    with tab_dispatch:
        st.markdown("#### ⚡ Task Queue")
        st.caption("A list for planning. Adding a task does not send it to a vehicle.")
        
        station_names = [s["name"] for s in st.session_state.facility_stations]
        
        with st.form("task_dispatch_form"):
            col_t1, col_t2, col_t3 = st.columns(3)
            with col_t1:
                new_task_id = st.text_input("Task ID", value=f"TSK-9{len(df_tasks)+10}")
                task_prio = st.selectbox("Priority Level", ["🔴 High (Emergency)", "🟡 Medium", "🟢 Low"])
            with col_t2:
                pickup_stn = st.selectbox("Pickup Station", station_names if station_names else ["Default Dock"])
                drop_stn = st.selectbox("Dropoff Station", station_names if station_names else ["Default Line"])
            with col_t3:
                assign_agv = st.selectbox("Assign AMR Unit", [r["id"] for r in fleet] if fleet else ["None"])
                st.markdown("<div style='margin-top: 22px;'></div>", unsafe_allow_html=True)
                submit_task = st.form_submit_button("➕ Add Task", use_container_width=True, type="primary")
            
            if submit_task:
                st.session_state.task_queue.insert(0, {
                    "task_id": new_task_id, "priority": task_prio, "pickup": pickup_stn, "dropoff": drop_stn, "unit": assign_agv, "status": "Queued"
                })
                shoir_notices.success(f"Task **{new_task_id}** added.")
                st.rerun()

        st.markdown("##### Tasks")
        st.dataframe(df_tasks, use_container_width=True, hide_index=True)

    # TAB 4: Battery & Power Intelligence
    with tab_battery:
        st.markdown("#### 🔋 Battery Levels (simulated)")
        
        col_b1, col_b2 = st.columns([2, 1])
        with col_b1:
            if not df_fleet.empty:
                bat_fig = px.bar(
                    df_fleet, x="id", y="battery", color="battery",
                    text="battery", range_y=[0, 100],
                    color_continuous_scale=["#f43f5e", "#f97316", "#10b981"],
                    title="Battery Charge by Unit (%)"
                )
                bat_fig.update_layout(
                    plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=340,
                    margin=dict(l=10, r=10, t=35, b=10)
                )
                st.plotly_chart(bat_fig, use_container_width=True)
        
        with col_b2:
            st.markdown("##### 🔌 Power Parameters")
            st.metric("Charge at or below", "20% battery", "Simulation setting", delta_color="off")
            st.metric("Charging Bays", f"{sum(1 for s in st.session_state.facility_stations if s['type']=='Charging')}")
            st.markdown("<div style='margin-top: 10px;'></div>", unsafe_allow_html=True)
            if st.button("⚡ Set All Simulated Units to Charging", use_container_width=True):
                for r in st.session_state.agv_fleet:
                    r["status"] = "CHARGING"
                    r["destination"] = "Charging Bay"
                st.rerun()

    # TAB 5: Robust Simulation & Disruption Handling
    with tab_sim:
        st.markdown("#### 🚧 Blocked Cells and Simulation Pause")
        
        c_d1, c_d2 = st.columns(2)
        with c_d1:
            st.markdown("##### Mark a Cell as Blocked")
            st.caption("Blocked cells are drawn on the map only.")
            obs_x = st.number_input("Hazard Grid X", 0, st.session_state.grid_size_x-1, 3)
            obs_y = st.number_input("Hazard Grid Y", 0, st.session_state.grid_size_y-1, 3)
            col_btn1, col_btn2 = st.columns(2)
            with col_btn1:
                if st.button("🚧 Block Node", use_container_width=True):
                    if {"x": obs_x, "y": obs_y} not in st.session_state.restricted_nodes:
                        st.session_state.restricted_nodes.append({"x": obs_x, "y": obs_y})
                        shoir_notices.success(f"Blocked node ({obs_x}, {obs_y}).")
                        st.rerun()
            with col_btn2:
                if st.button("🧹 Clear All", use_container_width=True):
                    st.session_state.restricted_nodes = []
                    shoir_notices.success("Cleared obstacles.")
                    st.rerun()

        with c_d2:
            st.markdown("##### Pause the Simulation")
            st.error("There is no emergency stop here. This button only changes the simulated units on this page. For a real vehicle, use its physical emergency stop.")
            if st.button("Set All Simulated Units to Idle", use_container_width=True, key="agv_simulation_idle_btn"):
                for r in st.session_state.agv_fleet:
                    r["status"] = "IDLE"
                st.info("The simulated units are now idle. No vehicle received a command.")

    # TAB 6: Advanced Warehouse Analytics
    with tab_analytics:
        st.markdown("#### 📊 Fleet Summary (simulated)")
        
        col_a1, col_a2 = st.columns(2)
        with col_a1:
            if not df_fleet.empty and "dist_traveled" in df_fleet.columns:
                dist_fig = px.pie(
                    df_fleet, names="id", values="dist_traveled",
                    title="Distance Traveled by Unit (meters)",
                    color_discrete_sequence=px.colors.qualitative.Pastel
                )
                dist_fig.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=340)
                st.plotly_chart(dist_fig, use_container_width=True)
            
        with col_a2:
            st.markdown("##### 📈 Overall Equipment Effectiveness (OEE)")
            st.info(
                "Fleet OEE is not available here because the page has no planned time, stops or completed moves. "
                "Take these from your fleet control system and enter them in Lean Manufacturing & Shop Floor Operations to calculate OEE."
            )

    # Stop execution so the rest of the page underneath doesn't overwrite
    _shoir_module_stop()

# ==============================================================================
# SHOIR-IE: ELITE GEOSPATIAL NETWORK DESIGNER & FACILITY OPTIMIZER (V2.2 FIXED)
# ==============================================================================
if selected_module == "Geospatial Network Designer":
    
    # 1. Initialize Geospatial Session State
    if "geo_network_name" not in st.session_state:
        st.session_state.geo_network_name = "Kingdom-Wide Logistics & Distribution Network (KSA)"
    
    if "supply_nodes" not in st.session_state:
        st.session_state.supply_nodes = [
            {"id": "WH-Riyadh", "name": "Riyadh Central Hub", "type": "Distribution Center", "lat": 24.7136, "lon": 46.6753, "capacity_tons": 5000},
            {"id": "WH-Jeddah", "name": "Jeddah Port Gateway", "type": "Port Hub", "lat": 21.5433, "lon": 39.1728, "capacity_tons": 7500},
            {"id": "WH-Dammam", "name": "Dammam Industrial DC", "type": "Manufacturing Plant", "lat": 26.4207, "lon": 50.0888, "capacity_tons": 6000},
            {"id": "DC-Medina", "name": "Medina Regional Depot", "type": "Regional DC", "lat": 24.5247, "lon": 39.5692, "capacity_tons": 2500}
        ]

    if "demand_markets" not in st.session_state:
        st.session_state.demand_markets = [
            {"market": "Riyadh Metro Sector", "lat": 24.6333, "lon": 46.7167, "demand_tons_yr": 1850, "priority": "Tier 1"},
            {"market": "Jeddah Coastal Zone", "lat": 21.4858, "lon": 39.1925, "demand_tons_yr": 1420, "priority": "Tier 1"},
            {"market": "Dammam / Khobar Corridor", "lat": 26.3927, "lon": 49.9777, "demand_tons_yr": 1600, "priority": "Tier 1"},
            {"market": "Mecca Sector", "lat": 21.3891, "lon": 39.8579, "demand_tons_yr": 950, "priority": "Tier 2"},
            {"market": "Tabuk North Hub", "lat": 28.3835, "lon": 36.5662, "demand_tons_yr": 680, "priority": "Tier 2"}
        ]

    if "freight_rate_per_ton_km" not in st.session_state:
        st.session_state.freight_rate_per_ton_km = 0.18 # USD / ton-km

    # 2. Astonishing Glassmorphism Header Banner
    network_title = html.escape(str(st.session_state.geo_network_name))
    st.markdown(f"""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #312e81 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(99, 102, 241, 0.25); color: #818cf8; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Supply Chain Optimization Suite</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">🌍 Geospatial Network & Facility Optimizer</h1>
                <p style="margin:0; color: #9ca3af; font-size: 13px;">Active Network: <b style="color: #f3f4f6;">{network_title}</b> &bull; Center of Gravity & Multi-Echelon Routing</p>
            </div>
            <div style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); padding: 8px 16px; border-radius: 30px; color: #34d399; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #34d399; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #34d399;"></span> Starts with sample data
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 3. Executive KPI Cards Row
    nodes = st.session_state.supply_nodes
    markets = st.session_state.demand_markets
    total_capacity = sum(n.get('capacity_tons', 0) for n in nodes)
    total_demand = sum(m.get('demand_tons_yr', 0) for m in markets)
    freight_rate = st.session_state.get("geo_freight_rate", st.session_state.freight_rate_per_ton_km)
    st.session_state.freight_rate_per_ton_km = freight_rate
    try:
        freight = calc.freight_plan(nodes, markets, freight_rate)
        freight_error = ""
    except (KeyError, TypeError, ValueError) as exc:
        freight, freight_error = None, str(exc)

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric(label="Network Hubs", value=f"{len(nodes)} Facilities")
    with col2:
        st.metric(label="Total Annual Demand", value=f"{total_demand:,} Tons")
    with col3:
        st.metric(label="Facility Capacity", value=f"{total_capacity:,} Tons", delta=f"{total_capacity - total_demand:,} T more than demand")
    with col4:
        st.metric(label="Demand / Hub Capacity", value=f"{100 * total_demand / total_capacity:.1f}%" if total_capacity else "Not available")

    st.markdown("<div style='margin: 16px 0;'></div>", unsafe_allow_html=True)

    # 4. Multi-Tab Navigation Architecture
    tab_map, tab_cog, tab_nodes, tab_freight, tab_analytics = st.tabs([
        "🗺️ Interactive Network Map",
        "🏭 Center of Gravity Optimizer",
        "🏢 Facility Node Manager",
        "🚚 Freight & Transport Matrix",
        "📊 Demand & Flow Analytics"
    ])

    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import math

    df_nodes = pd.DataFrame(nodes)
    df_markets = pd.DataFrame(markets)

    # TAB 1: Interactive Network Map
    with tab_map:
        st.markdown("#### 🌐 Spatial Supply Chain Network Topology (KSA Corridor)")
        
        c_m1, c_m2 = st.columns([3, 1])
        with c_m2:
            st.markdown("<div style='padding-top: 10px;'></div>", unsafe_allow_html=True)
            map_style = st.selectbox("Map Theme", ["carto-darkmatter", "carto-positron", "open-street-map"], index=0)
            show_connections = st.checkbox("Render Flow Vectors", value=True)
            st.info("Lines show which hub serves which market in the lowest-cost freight plan.")

        fig_map = go.Figure()

        if hasattr(go, "Scattermap"):
            _MapTrace, _map_mode = go.Scattermap, "map"
        elif hasattr(go, "Scattermapbox"):
            _MapTrace, _map_mode = go.Scattermapbox, "mapbox"
        else:
            _MapTrace, _map_mode = go.Scattergeo, "geo"

        # Add Demand Markets
        if not df_markets.empty:
            fig_map.add_trace(_MapTrace(
                lat=df_markets["lat"],
                lon=df_markets["lon"],
                mode="text+markers",
                text=df_markets["market"],
                textposition="top right",
                marker=dict(size=12, color="#38bdf8", symbol="circle"),
                name="Demand Markets",
                hovertemplate="<b>%{text}</b><br>Demand: %{customdata[0]} Tons/yr<br>Priority: %{customdata[1]}<extra></extra>",
                customdata=df_markets[["demand_tons_yr", "priority"]].values
            ))

        # Add Supply Hubs
        if not df_nodes.empty:
            fig_map.add_trace(_MapTrace(
                lat=df_nodes["lat"],
                lon=df_nodes["lon"],
                mode="text+markers",
                text=df_nodes["name"],
                textposition="bottom left",
                marker=dict(size=18, color="#f59e0b", symbol="star"),
                name="Supply Hubs / DCs",
                hovertemplate="<b>%{text}</b><br>Type: %{customdata[0]}<br>Capacity: %{customdata[1]} Tons<extra></extra>",
                customdata=df_nodes[["type", "capacity_tons"]].values
            ))

        # Draw routing lines if checked
        served_lanes = set() if freight is None or freight["lanes"].empty else set(zip(freight["lanes"]["Origin Hub"], freight["lanes"]["Destination Market"]))
        if show_connections and served_lanes:
            for _, node in df_nodes.iterrows():
                for _, mkt in df_markets.iterrows():
                    if (node["name"], mkt["market"]) not in served_lanes:
                        continue
                    fig_map.add_trace(_MapTrace(
                        lat=[node["lat"], mkt["lat"]],
                        lon=[node["lon"], mkt["lon"]],
                        mode="lines",
                        line=dict(width=1.5, color="rgba(99, 102, 241, 0.35)"),
                        showlegend=False,
                        hoverinfo="none"
                    ))

        _layout_common = dict(height=500, margin=dict(l=0,r=0,t=0,b=0), paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), legend=dict(orientation="h", yanchor="bottom", y=0.02, xanchor="left", x=0.02, bgcolor="rgba(15,23,42,0.8)"))
        if _map_mode == "map":
            fig_map.update_layout(map=dict(style=map_style,center=dict(lat=24.0,lon=44.0),zoom=4.8),**_layout_common)
        elif _map_mode == "mapbox":
            fig_map.update_layout(mapbox=dict(style=map_style,center=dict(lat=24.0,lon=44.0),zoom=4.8),**_layout_common)
        else:
            fig_map.update_layout(geo=dict(scope="world",projection_type="equirectangular",center=dict(lat=24.0,lon=44.0),lataxis=dict(range=[16,32]),lonaxis=dict(range=[34,56]),showland=True,showcountries=True),**_layout_common)
        st.plotly_chart(fig_map, use_container_width=True)

    # TAB 2: Center of Gravity (CoG) Facility Location Optimizer
    with tab_cog:
        st.markdown("#### 🏭 Single-Warehouse Location: Center of Gravity and Lowest Ton-Kilometers")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 14px; border-radius: 10px; border-left: 3px solid #f59e0b; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Two answers:</b> The center of gravity is the demand-weighted average of the market coordinates. It is a quick estimate and is not the lowest-cost point. The lowest ton-kilometer location comes from Weiszfeld's method, using straight-line (great-circle) distance. Neither one considers roads, land, rent or labor.
        </div>
        """, unsafe_allow_html=True)

        c_cog1, c_cog2 = st.columns([1, 1])
        
        with c_cog1:
            st.markdown("##### ⚙️ Markets to Include")
            include_tier2 = st.checkbox("Include Tier-2 Markets in Calculation", value=True)
            
            if st.button("🚀 Calculate Warehouse Location", type="primary", use_container_width=True):
                filtered_mkt = df_markets if include_tier2 else df_markets[df_markets["priority"] == "Tier 1"]
                points = filtered_mkt[["lat", "lon", "demand_tons_yr"]].values.tolist()
                try:
                    centroid, best_site = calc.demand_weighted_centroid(points), calc.lowest_tonne_km_site(points)
                    st.session_state.warehouse_location_result = {
                        "centroid": centroid, "centroid_tkm": calc.tonne_km(*centroid, points),
                        "best": best_site, "best_tkm": calc.tonne_km(*best_site, points),
                        "volume": float(filtered_mkt["demand_tons_yr"].sum()),
                    }
                except ValueError as exc:
                    st.session_state.pop("warehouse_location_result", None)
                    st.error(str(exc))

        with c_cog2:
            st.markdown("##### 📍 Results")
            if "warehouse_location_result" in st.session_state:
                res = st.session_state.warehouse_location_result
                st.dataframe(pd.DataFrame([
                    {"Method": "Lowest ton-kilometers", "Latitude": round(res["best"][0], 4), "Longitude": round(res["best"][1], 4), "Ton-km per year": round(res["best_tkm"])},
                    {"Method": "Center of gravity (estimate)", "Latitude": round(res["centroid"][0], 4), "Longitude": round(res["centroid"][1], 4), "Ton-km per year": round(res["centroid_tkm"])},
                ]), use_container_width=True, hide_index=True)
                extra = 100 * (res["centroid_tkm"] / res["best_tkm"] - 1) if res["best_tkm"] > 0 else 0.0
                st.metric("Extra ton-km at the center of gravity", f"{extra:.1f}%")
                nearest = df_markets.assign(km=[calc.haversine_km(*res["best"], lat, lon) for lat, lon in df_markets[["lat", "lon"]].values.tolist()]).nsmallest(1, "km").iloc[0]
                st.caption(f"Covers {res['volume']:,.0f} tons a year. The lowest-ton-kilometer point is {nearest['km']:.0f} km from {nearest['market']}.")
            else:
                st.info("Click 'Calculate Warehouse Location' to compare both methods.")

    # TAB 3: Facility Node Manager
    with tab_nodes:
        st.markdown("#### 🏢 Supply Chain Facility & Node Registry Studio")
        
        c_n1, c_n2 = st.columns(2)
        with c_n1:
            st.markdown("##### Add New Supply Hub / DC")
            with st.form("add_supply_node_form"):
                nh_id = st.text_input("Facility ID", value=f"DC-HUB-0{len(nodes)+1}")
                nh_name = st.text_input("Facility Name", value="Qassim Logistics Center")
                nh_type = st.selectbox("Facility Type", ["Distribution Center", "Manufacturing Plant", "Port Hub", "Regional DC"])
                nh_lat = st.number_input("Latitude", 16.0, 32.0, 26.3260, format="%.4f")
                nh_lon = st.number_input("Longitude", 34.0, 56.0, 43.9750, format="%.4f")
                nh_cap = st.number_input("Annual Capacity (Tons)", 500, 20000, 4000, step=500)
                
                if st.form_submit_button("➕ Register Facility Hub", use_container_width=True):
                    st.session_state.supply_nodes.append({
                        "id": nh_id, "name": nh_name, "type": nh_type, 
                        "lat": float(nh_lat), "lon": float(nh_lon), 
                        "capacity_tons": int(nh_cap)
                    })
                    shoir_notices.success(f"Facility **{nh_name}** successfully added to the network!")
                    st.rerun()

        with c_n2:
            st.markdown("##### Active Facility Hub Registry")
            st.dataframe(df_nodes.drop(columns=["utilization"], errors="ignore"), use_container_width=True, hide_index=True)

    # TAB 4: Freight & Transport Matrix
    with tab_freight:
        st.markdown("#### 🚚 Freight Cost Estimation & Distance Matrix")
        
        col_f1, col_f2 = st.columns([2, 1])
        with col_f1:
            st.markdown("##### Lowest-Cost Freight Plan")
            st.number_input("Freight Rate ($ / Ton-Kilometer)", min_value=0.01, max_value=5.0, value=float(freight_rate), step=0.01, key="geo_freight_rate")
            if freight is None:
                st.error(freight_error)
            else:
                st.dataframe(freight["lanes"].round({"Distance (km)": 1, "Annual Flow (Tons)": 1, "Annual Freight Cost ($)": 2}), use_container_width=True, hide_index=True)
                if freight["unmet_tons"] > 1e-6:
                    st.error(f"The hubs cannot carry {freight['unmet_tons']:,.0f} tons of the demand. The cost below leaves that demand out.")
            st.caption(
                "Each market is served from the hubs at the lowest total freight cost, within hub capacity. "
                "Cost = distance x tons x rate. Distance is the great-circle distance; roads are longer, so a real "
                "haul costs more. Fixed hub costs and inbound freight are not included."
            )

        with col_f2:
            if freight is not None and not freight["lanes"].empty:
                shipped = freight["lanes"]["Annual Flow (Tons)"]
                st.metric("Annual Freight Cost", f"${freight['total_cost']:,.0f}")
                st.metric("Average Haul", f"{(freight['lanes']['Distance (km)'] * shipped).sum() / shipped.sum():.1f} km", help="Weighted by tons.")

    # TAB 5: Demand & Flow Analytics
    with tab_analytics:
        st.markdown("#### 📊 Regional Demand Distribution & Facility Utilization")
        
        col_a1, col_a2 = st.columns(2)
        with col_a1:
            if not df_markets.empty:
                pie_mkt = px.pie(
                    df_markets, names="market", values="demand_tons_yr",
                    title="Demand Share by Regional Market (Tons/Yr)",
                    color_discrete_sequence=px.colors.qualitative.Pastel
                )
                pie_mkt.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=340)
                st.plotly_chart(pie_mkt, use_container_width=True)

        with col_a2:
            if not df_nodes.empty and freight is not None:
                shipped_by_hub = freight["lanes"].groupby("Origin Hub")["Annual Flow (Tons)"].sum() if not freight["lanes"].empty else {}
                hub_use = pd.DataFrame({
                    "Hub": df_nodes["name"],
                    "Capacity used (%)": [
                        round(100 * float(shipped_by_hub.get(name, 0.0)) / capacity, 1) if capacity else 0.0
                        for name, capacity in zip(df_nodes["name"], df_nodes["capacity_tons"])
                    ],
                })
                bar_cap = px.bar(
                    hub_use, x="Hub", y="Capacity used (%)", color="Capacity used (%)",
                    text="Capacity used (%)", range_y=[0, 100],
                    color_continuous_scale=["#38bdf8", "#f59e0b", "#f43f5e"],
                    title="Hub Capacity Used by the Freight Plan (%)"
                )
                bar_cap.update_layout(
                    plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=340,
                    margin=dict(l=10, r=10, t=35, b=10)
                )
                st.plotly_chart(bar_cap, use_container_width=True)

    _render_post_module_layers("Geospatial Network Designer")
    _shoir_module_stop()

# ==============================================================================
# PREDICTIVE MAINTENANCE HUB: readings typed in by the user, no sensor connection
# ==============================================================================
if selected_module == "Predictive Maintenance Hub":
    
    # 1. Initialize Asset Fleet Session State
    if "maintenance_assets" not in st.session_state:
        st.session_state.maintenance_assets = [
            {"asset_id": "CNC-01", "name": "5-Axis CNC Mill Alpha", "type": "Machining Center", "health": 88, "status": "Healthy", "vibration_mm_s": 2.1, "temp_c": 62.4, "rul_hours": 1450},
            {"asset_id": "AGV-04", "name": "Heavy Payload AGV Fleet Unit", "type": "Material Handling", "health": 64, "status": "Warning", "vibration_mm_s": 4.8, "temp_c": 78.1, "rul_hours": 320},
            {"asset_id": "CONV-12", "name": "Main Assembly Line Conveyor", "type": "Conveyor System", "health": 92, "status": "Optimal", "vibration_mm_s": 1.5, "temp_c": 54.0, "rul_hours": 2100},
            {"asset_id": "PUMP-02", "name": "Hydraulic Press Pump B", "type": "Fluid Power", "health": 41, "status": "Critical", "vibration_mm_s": 7.4, "temp_c": 89.5, "rul_hours": 85}
        ]

    if "maintenance_work_orders" not in st.session_state:
        st.session_state.maintenance_work_orders = [
            {"wo_id": "WO-1001", "asset": "Hydraulic Press Pump B", "type": "Urgent Overhaul", "priority": "Emergency (P1)", "status": "Dispatched"},
            {"wo_id": "WO-1002", "asset": "Heavy Payload AGV Fleet Unit", "type": "Component Replacement", "priority": "High (P2)", "status": "In Progress"}
        ]

    st.markdown("### 🛠️ Predictive Maintenance Hub")
    st.markdown("Keep an asset list, follow vibration readings toward an alarm limit, and record work orders.")
    st.info("No sensor is connected. Health scores, readings and remaining-life values are what you enter. The page starts with sample assets and readings.")

    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import numpy as np
    import datetime

    assets_df = pd.DataFrame(st.session_state.maintenance_assets, columns=None if st.session_state.maintenance_assets else ["asset_id", "name", "type", "health", "status", "vibration_mm_s", "temp_c", "rul_hours"])
    wo_df = pd.DataFrame(st.session_state.maintenance_work_orders)

    total_assets = len(assets_df)
    critical_count = len(assets_df[assets_df["status"] == "Critical"])
    warning_count = len(assets_df[assets_df["status"] == "Warning"])
    avg_health = int(assets_df["health"].mean()) if total_assets > 0 else 0

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric(label="Assets Listed", value=total_assets)
    with c2:
        st.metric(label="Average Health Score", value=f"{avg_health}%")
    with c3:
        st.metric(label="Status: Warning", value=warning_count)
    with c4:
        st.metric(label="Status: Critical", value=critical_count)

    st.markdown("<div style='margin: 16px 0;'></div>", unsafe_allow_html=True)

    # 4. Multi-Tab Advanced Navigation Architecture
    tab_dash, tab_telemetry, tab_rul, tab_scheduler, tab_registry = st.tabs([
        "📊 Asset Health Dashboard", 
        "📈 Vibration Trend", 
        "⏳ Remaining Life", 
        "📋 Maintenance Work Orders",
        "⚙️ Asset List"
    ])

    # TAB 1: Asset Health Dashboard
    with tab_dash:
        st.markdown("#### 🔍 Asset Condition")
        
        col_d1, col_d2 = st.columns([2, 1])
        with col_d1:
            st.dataframe(
                assets_df[["asset_id", "name", "type", "health", "status", "vibration_mm_s", "temp_c", "rul_hours"]], 
                use_container_width=True, 
                hide_index=True
            )
        with col_d2:
            fig_health = px.bar(
                assets_df, x="asset_id", y="health", color="status",
                color_discrete_map={"Healthy": "#34d399", "Optimal": "#38bdf8", "Warning": "#fbbf24", "Critical": "#f43f5e"},
                title="Health Score by Asset (%)"
            )
            fig_health.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=290, margin=dict(l=10, r=10, t=30, b=10))
            st.plotly_chart(fig_health, use_container_width=True)

    with tab_telemetry:
        st.markdown("#### 📉 Vibration Trend toward an Alarm Limit")
        st.markdown("Enter readings from your inspection rounds. The table starts with sample data.")
        reading_table = _editable_table(pd.DataFrame([
            ["PUMP-02", 0.0, 5.0], ["PUMP-02", 7.0, 5.7], ["PUMP-02", 14.0, 6.2], ["PUMP-02", 21.0, 7.0],
            ["CNC-01", 0.0, 2.1], ["CNC-01", 14.0, 2.0], ["CNC-01", 28.0, 2.1],
        ], columns=["Asset ID", "Day", "Vibration (mm/s)"]), "maintenance_readings")
        c_t1, c_t2 = st.columns([2, 1])
        with c_t1:
            selected_asset = st.selectbox("Asset", reading_table["Asset ID"].dropna().astype(str).unique().tolist(), key="maintenance_trend_asset")
        with c_t2:
            alarm_limit = st.number_input("Alarm Limit (mm/s)", 0.1, 100.0, 9.0, 0.1, key="maintenance_alarm_limit", help="Take it from the machine maker or from the ISO 20816 part for your machine type.")
        asset_readings = reading_table[reading_table["Asset ID"].astype(str) == str(selected_asset)]
        try:
            trend = calc.trend_to_limit(asset_readings["Day"], asset_readings["Vibration (mm/s)"], alarm_limit)
        except ValueError as exc:
            st.error(str(exc))
        else:
            trend_m1, trend_m2, trend_m3 = st.columns(3)
            trend_m1.metric("Rise per Day", f"{trend['rise_per_day']:.3f} mm/s")
            trend_m2.metric("Days until the Line Reaches the Limit", "Not reached" if trend["days_left"] is None else f"{trend['days_left']:.0f}")
            trend_m3.metric("Fit of the Line (R²)", f"{trend['r_squared']:.2f}")
            if trend["note"]:
                st.warning(trend["note"])
            fig_tele = px.scatter(asset_readings.sort_values("Day"), x="Day", y="Vibration (mm/s)", title=f"Vibration Readings, {selected_asset}")
            fig_tele.add_hline(y=alarm_limit, line_dash="dash", annotation_text="Alarm limit")
            st.plotly_chart(fig_tele, use_container_width=True)
            st.caption("The estimate continues a straight line. Bearings often get worse faster than that near failure, so inspect early and do not run a machine to the estimated day.")

    # TAB 3: Prognostic RUL & Degradation Analysis
    with tab_rul:
        st.markdown("#### ⏳ Remaining Life as Entered")
        st.caption("These hours are the values entered in the asset list. The app does not estimate them. To fit a Weibull life model to your failure times, use Quality Engineering & Reliability.")

        if not assets_df.empty:
            fig_rul = px.scatter(
                assets_df, x="rul_hours", y="health", size="vibration_mm_s", color="status",
                text="asset_id", color_discrete_map={"Healthy": "#34d399", "Optimal": "#38bdf8", "Warning": "#fbbf24", "Critical": "#f43f5e"},
                title="Remaining Life (hours, as entered) and Health Score (%)"
            )
            fig_rul.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=380)
            st.plotly_chart(fig_rul, use_container_width=True)

    # TAB 4: Maintenance Work Orders
    with tab_scheduler:
        st.markdown("#### 📋 Work Orders")
        st.caption("A list kept in your workspace. Adding an order does not notify anyone.")
        
        col_w1, col_w2 = st.columns([1, 1])
        with col_w1:
            st.markdown("##### Create New Work Order")
            with st.form("wo_form_elite"):
                wo_asset = st.selectbox("Target Equipment", assets_df["name"].tolist())
                wo_type = st.selectbox("Action Required", ["Urgent Overhaul", "Component Replacement", "Lubrication & Alignment", "Vibration Sensor Calibration"])
                wo_priority = st.selectbox("Priority Ranking", ["Emergency (P1)", "High (P2)", "Medium (P3)", "Routine (P4)"])
                wo_notes = st.text_area("Technician Instructions", value="Inspect bearing housing for thermal fatigue and verify backlash tolerances.")
                
                if st.form_submit_button("➕ Add Work Order", use_container_width=True):
                    new_wo = {
                        "wo_id": f"WO-{1001 + len(st.session_state.maintenance_work_orders)}",
                        "asset": wo_asset,
                        "type": wo_type,
                        "priority": wo_priority,
                        "status": "Open"
                    }
                    st.session_state.maintenance_work_orders.append(new_wo)
                    shoir_notices.success(f"Work order added for **{wo_asset}**.")
                    st.rerun()

        with col_w2:
            st.markdown("##### Work Order List")
            if not wo_df.empty:
                st.dataframe(wo_df, use_container_width=True, hide_index=True)
            else:
                st.info("No active work orders currently logged.")

    # TAB 5: Asset Registry Studio
    with tab_registry:
        st.markdown("#### ⚙️ Asset List")
        
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            st.markdown("##### Add an Asset")
            with st.form("add_asset_form"):
                new_id = st.text_input("Asset ID Tag", value=f"EQ-{len(assets_df)+10}")
                new_name = st.text_input("Asset Name", value="Hydraulic Stamping Press C")
                new_type = st.selectbox("Machine Category", ["Machining Center", "Material Handling", "Conveyor System", "Fluid Power", "Robotic Arm"])
                new_health = st.slider("Current Health Score (%)", 10, 100, 85)
                new_vibe = st.number_input("Vibration Baseline (mm/s)", 0.5, 10.0, 2.2, 0.1)
                new_temp = st.number_input("Operating Temperature (°C)", 30.0, 120.0, 60.0, 0.5)
                new_rul = st.number_input("Estimated RUL (Hours)", 50, 5000, 1800, 50)
                
                st.caption("The status follows the health score you enter. Vibration and temperature are stored but not judged here; compare them with your limits in Predictive Maintenance Digital Twin.")
                status_calc = "Critical" if new_health < 50 else ("Warning" if new_health < 70 else ("Optimal" if new_health > 90 else "Healthy"))
                
                if st.form_submit_button("➕ Add Asset", use_container_width=True):
                    st.session_state.maintenance_assets.append({
                        "asset_id": new_id, "name": new_name, "type": new_type,
                        "health": int(new_health), "status": status_calc,
                        "vibration_mm_s": float(new_vibe), "temp_c": float(new_temp),
                        "rul_hours": int(new_rul)
                    })
                    shoir_notices.success(f"Asset **{new_name}** added.")
                    st.rerun()

        with col_r2:
            st.markdown("##### Remove an Asset")
            selected_to_remove = st.selectbox("Asset to Remove", [a["name"] for a in st.session_state.maintenance_assets])
            if st.button("🗑️ Remove Asset", type="secondary"):
                st.session_state.maintenance_assets = [a for a in st.session_state.maintenance_assets if a["name"] != selected_to_remove]
                shoir_notices.success(f"Asset **{selected_to_remove}** removed.")
                st.rerun()

    _render_post_module_layers("Predictive Maintenance Hub")
    _shoir_module_stop()
# ==============================================================================
# SHOIR-IE: ELITE PRODUCTION PLANNING, SCHEDULING & CONTROL (PPC) SUITE (V2.2)
# ==============================================================================
if selected_module == "Production Planning & Control (PPC)":
    
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import numpy as np

    # 1. Initialize Session State for PPC Data
    if "mps_data" not in st.session_state:
        st.session_state.mps_data = [
            {"period": "W1", "forecast": 120, "orders": 130, "beginning_inv": 50, "mps_production": 100},
            {"period": "W2", "forecast": 150, "orders": 140, "beginning_inv": 30, "mps_production": 150},
            {"period": "W3", "forecast": 140, "orders": 110, "beginning_inv": 45, "mps_production": 130},
            {"period": "W4", "forecast": 180, "orders": 150, "beginning_inv": 35, "mps_production": 170},
            {"period": "W5", "forecast": 200, "orders": 160, "beginning_inv": 25, "mps_production": 200},
            {"period": "W6", "forecast": 220, "orders": 190, "beginning_inv": 40, "mps_production": 200}
        ]

    if "mrp_bom" not in st.session_state:
        st.session_state.mrp_bom = [
            {"component_id": "COMP-A01", "description": "Industrial Assembly X", "level": 0, "gross_req": 250, "on_hand": 40, "lead_time_wks": 1},
            {"component_id": "SUB-B02", "description": "Precision Gearbox Sub-assembly", "level": 1, "gross_req": 250, "on_hand": 15, "lead_time_wks": 2},
            {"component_id": "RAW-C03", "description": "Alloy Steel Bar Stock", "level": 2, "gross_req": 500, "on_hand": 120, "lead_time_wks": 1},
            {"component_id": "RAW-D04", "description": "High-Grade Ceramic Bearings", "level": 2, "gross_req": 750, "on_hand": 200, "lead_time_wks": 1}
        ]

    if "job_shop_tasks" not in st.session_state:
        st.session_state.job_shop_tasks = [
            {"task": "CNC Milling (Job #101)", "start": "2026-08-24 08:00", "finish": "2026-08-24 12:00", "machine": "CNC-01"},
            {"task": "Primary Assembly (Job #101)", "start": "2026-08-24 12:30", "finish": "2026-08-24 16:30", "machine": "Assembly Line A"},
            {"task": "Lathe Turning (Job #102)", "start": "2026-08-24 13:00", "finish": "2026-08-24 17:00", "machine": "CNC-02"},
            {"task": "Quality Assurance & Testing", "start": "2026-08-24 17:00", "finish": "2026-08-24 18:30", "machine": "QC Station"},
        ]

    # 2. Astonishing Glassmorphism Header Banner
    st.markdown("""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #312e81 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(56, 189, 248, 0.25); color: #38bdf8; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Tier 2: Production Systems</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">⚙️ Production Planning, Scheduling & Control (PPC)</h1>
                <p style="margin:0; color: #9ca3af; font-size: 13px;">Master Production Scheduling &bull; MRP II Net Requirements &bull; Job Shop Gantt &bull; Aggregate Planning</p>
            </div>
            <div style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); padding: 8px 16px; border-radius: 30px; color: #34d399; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #34d399; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #34d399;"></span> Starts with sample data
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    df_mps = pd.DataFrame(st.session_state.mps_data)
    df_mrp = pd.DataFrame(st.session_state.mrp_bom)
    df_gantt = pd.DataFrame(st.session_state.job_shop_tasks)

    # 3. Executive KPI Metrics Row
    total_planned = df_mps["mps_production"].sum() if not df_mps.empty else 0
    total_bom_items = len(df_mrp)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric(label="Total Scheduled Production", value=f"{total_planned:,} Units", delta="6-Week Horizon")
    with c2:
        net_requirement = int(np.maximum(0, df_mrp["gross_req"] - df_mrp["on_hand"]).sum()) if not df_mrp.empty else 0
        st.metric(label="Net Component Requirement", value=f"{net_requirement:,} Units", delta="Gross minus on hand", delta_color="off")
    with c3:
        st.metric(label="Active BOM Assemblies", value=f"{total_bom_items} Items", delta="From the BOM table", delta_color="off")
    with c4:
        planned_gap = int(total_planned - df_mps[["forecast", "orders"]].max(axis=1).sum()) if not df_mps.empty else 0
        st.metric(label="Planned Output vs Demand", value=f"{planned_gap:+,} Units", delta="Demand is the larger of forecast and orders", delta_color="off")

    st.markdown("<div style='margin: 16px 0;'></div>", unsafe_allow_html=True)

    # 4. Multi-Tab Navigation Architecture
    tab_mps, tab_mrp, tab_shop, tab_agg = st.tabs([
        "📅 Master Production Schedule (MPS)", 
        "📦 MRP & Bill of Materials Studio", 
        "⏳ Job Shop Scheduling & Gantt", 
        "📊 Aggregate Planning Strategies"
    ])

    # TAB 1: Master Production Schedule (MPS)
    with tab_mps:
        st.markdown("#### 📋 Rolling Horizon Master Production Schedule")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #38bdf8; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>MPS Controller:</b> Balance market demand forecasts with firm customer orders and available plant capacity across multi-period planning horizons.
        </div>
        """, unsafe_allow_html=True)

        col_m1, col_m2 = st.columns([2, 1])
        with col_m1:
            st.dataframe(df_mps.rename(columns={
                "period": "Period", "forecast": "Forecast Demand", 
                "orders": "Customer Orders", "beginning_inv": "Beginning Inv.", 
                "mps_production": "Scheduled MPS"
            }), use_container_width=True, hide_index=True)
            
        with col_m2:
            st.markdown("##### ⚙️ Adjust Period Production")
            with st.form("mps_adjust_form"):
                target_period = st.selectbox("Select Period", df_mps["period"].tolist())
                new_mps_val = st.number_input("New Scheduled Production", 50, 500, 150, 10)
                
                if st.form_submit_button("💾 Update MPS Allocation", use_container_width=True):
                    for row in st.session_state.mps_data:
                        if row["period"] == target_period:
                            row["mps_production"] = int(new_mps_val)
                    shoir_notices.success(f"MPS updated for **{target_period}**!")
                    st.rerun()

        # Visual Chart for MPS
        fig_mps = px.bar(
            df_mps, x="period", y=["forecast", "orders", "mps_production"],
            barmode="group", title="Demand Forecast vs Customer Orders vs MPS Production"
        )
        fig_mps.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=320)
        st.plotly_chart(fig_mps, use_container_width=True)

    # TAB 2: MRP & Bill of Materials Studio
    with tab_mrp:
        st.markdown("#### 🧩 Multi-Level Material Requirements Planning (MRP II) Engine")
        
        col_r1, col_r2 = st.columns([2, 1])
        with col_r1:
            st.markdown("##### Gross-to-Net Component Breakdown")
            # Calculate net requirement dynamically
            df_mrp["net_req"] = np.maximum(0, df_mrp["gross_req"] - df_mrp["on_hand"])
            
            st.dataframe(df_mrp.rename(columns={
                "component_id": "Part ID", "description": "Description", "level": "BOM Level",
                "gross_req": "Gross Req.", "on_hand": "On-Hand Stock", "net_req": "Net Req.", "lead_time_wks": "Lead Time (wks)"
            }), use_container_width=True, hide_index=True)
            
        with col_r2:
            st.markdown("##### ➕ Register New BOM Component")
            with st.form("add_bomp_form"):
                b_id = st.text_input("Component ID", value="SUB-E05")
                b_desc = st.text_input("Description", value="Hydraulic Actuator Unit")
                b_lvl = st.slider("BOM Tier Level", 0, 3, 1)
                b_gross = st.number_input("Gross Requirement", 50, 2000, 300, 50)
                b_stock = st.number_input("On-Hand Inventory", 0, 500, 50, 10)
                b_lt = st.number_input("Lead Time (Weeks)", 1, 5, 2)
                
                if st.form_submit_button("➕ Add Component to MRP", use_container_width=True):
                    st.session_state.mrp_bom.append({
                        "component_id": b_id, "description": b_desc, "level": int(b_lvl),
                        "gross_req": int(b_gross), "on_hand": int(b_stock), "lead_time_wks": int(b_lt)
                    })
                    shoir_notices.success(f"Component **{b_desc}** successfully added to BOM!")
                    st.rerun()

        fig_mrp = px.bar(
            df_mrp, x="component_id", y=["gross_req", "on_hand", "net_req"],
            barmode="stack", title="BOM Component Gross-to-Net Inventory Stock Analysis"
        )
        fig_mrp.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=320)
        st.plotly_chart(fig_mrp, use_container_width=True)

    # TAB 3: Job Shop Scheduling & Gantt
    with tab_shop:
        st.markdown("#### ⏳ Job Shop Dispatching & Workstation Gantt Studio")
        
        col_s1, col_s2 = st.columns([2, 1])
        with col_s1:
            if not df_gantt.empty:
                fig_gantt = px.timeline(
                    df_gantt, x_start="start", x_end="finish", y="machine", color="task",
                    title="Shop Floor Workstation Scheduling Timeline"
                )
                fig_gantt.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=350)
                st.plotly_chart(fig_gantt, use_container_width=True)
                
        with col_s2:
            st.markdown("##### ➕ Schedule New Machine Task")
            with st.form("add_gantt_form"):
                g_task = st.text_input("Task Name", value="Welding Sub-Assembly #103")
                g_machine = st.selectbox("Workstation / Machine", ["CNC-01", "CNC-02", "Assembly Line A", "Welding Bay", "QC Station"])
                g_start = st.text_input("Start Timestamp", value="2026-08-25 08:00")
                g_finish = st.text_input("Finish Timestamp", value="2026-08-25 14:00")
                
                if st.form_submit_button("🚀 Assign Task to Schedule", use_container_width=True):
                    st.session_state.job_shop_tasks.append({
                        "task": g_task, "start": g_start, "finish": g_finish, "machine": g_machine
                    })
                    shoir_notices.success("Task scheduled successfully!")
                    st.rerun()

    # TAB 4: Aggregate Planning Strategies
    with tab_agg:
        st.markdown("#### 📈 Aggregate Planning Strategy Comparison (Chase vs. Level)")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #34d399; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Operations Strategy Simulator:</b> Compare pure Chase production (matching workforce to fluctuating demand) against Level production (maintaining constant output with inventory buffers).
        </div>
        """, unsafe_allow_html=True)

        col_a1, col_a2 = st.columns([1, 2])
        with col_a1:
            st.markdown("##### Strategy Cost Parameters")
            holding_cost_rate = st.slider("Inventory Holding Cost ($/unit/mo)", 2, 20, 5)
            hiring_cost_rate = st.slider("Workforce Hiring Cost ($/worker)", 500, 3000, 1200)
            layoff_cost_rate = st.slider("Workforce Layoff Cost ($/worker)", 0, 3000, 800, 100, key="agg_layoff_cost")
            units_per_worker = st.number_input("Output per Worker (units/month)", 1.0, 1000.0, 10.0, 1.0, key="agg_units_per_worker")
            starting_workers = st.number_input("Workers at the Start", 0, 5000, 100, 5, key="agg_starting_workers")

        with col_a2:
            st.caption("Monthly demand starts with sample data. Type your own forecast over it.")
            agg_demand = _editable_table(
                pd.DataFrame({"Month": [f"Month {i}" for i in range(1, 7)], "Demand Forecast": [1000, 1200, 900, 1500, 1800, 1400]}),
                "agg_demand",
            )
            try:
                agg_plan = calc.aggregate_plan(agg_demand["Demand Forecast"].tolist(), units_per_worker, starting_workers, hiring_cost_rate, layoff_cost_rate, holding_cost_rate)
            except ValueError as exc:
                st.error(str(exc))
            else:
                chase, level = agg_plan["chase"], agg_plan["level"]
                k_chase, k_level = st.columns(2)
                k_chase.metric("Chase plan cost", f"${chase['cost']:,.0f}", delta=f"{chase['hired']} hired, {chase['laid_off']} laid off", delta_color="off")
                k_level.metric("Level plan cost", f"${level['cost']:,.0f}", delta=f"{level['hired']} hired, ${level['holding_cost']:,.0f} holding", delta_color="off")
                st.caption(
                    "Chase makes each month's demand and hires or lays off to match. Level makes the lowest constant output "
                    "that never runs short and stores the surplus. Only hiring, layoff and month-end holding costs are "
                    "counted. Regular pay, overtime and subcontracting are not."
                )
                df_agg = pd.DataFrame({
                    "Month": agg_demand["Month"],
                    "Demand Forecast": agg_demand["Demand Forecast"],
                    "Chase Strategy (Hiring/Firing)": agg_demand["Demand Forecast"],
                    "Level Strategy (Constant Output)": level["output"],
                    "Level Month-End Inventory": level["ending_inventory"],
                })

                fig_agg = px.line(
                    df_agg, x="Month", y=["Demand Forecast", "Chase Strategy (Hiring/Firing)", "Level Strategy (Constant Output)", "Level Month-End Inventory"],
                    markers=True, title="Monthly Output and Level-Plan Inventory"
                )
                fig_agg.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=340)
                st.plotly_chart(fig_agg, use_container_width=True)

    _shoir_module_stop()

# ==============================================================================
# SHOIR-IE: ELITE LEAN MANUFACTURING & SHOP FLOOR OPERATIONS SUITE (V2.4)
# ==============================================================================
if selected_module == "Lean Manufacturing & Shop Floor Operations":
    
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import numpy as np

    # 1. Initialize Session State for Lean Modules
    if "lean_elements" not in st.session_state:
        st.session_state.lean_elements = [
            {"element": "A - Frame Welding", "time_sec": 42, "station": "Station 1"},
            {"element": "B - Bracket Mounting", "time_sec": 38, "station": "Station 1"},
            {"element": "C - Wiring Harness", "time_sec": 55, "station": "Station 2"},
            {"element": "D - Hydraulic Fitting", "time_sec": 48, "station": "Station 2"},
            {"element": "E - Quality Test & Seal", "time_sec": 35, "station": "Station 3"}
        ]

    if "lean_oee" not in st.session_state:
        st.session_state.lean_oee = {"availability": 92.5, "performance": 88.0, "quality": 97.2}

    # 2. Astonishing Glassmorphism Header Banner
    st.markdown("""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #312e81 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(16, 185, 129, 0.25); color: #34d399; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Tier 2: Lean & Shop Floor Operations</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">⚡ Lean Manufacturing & Shop Floor Command</h1>
                <p style="margin:0; color: #9ca3af; font-size: 13px;">Assembly Line Balancing &bull; Kanban Pull Systems &bull; VSM Lead Time &bull; OEE &bull; 5S Audits</p>
            </div>
            <div style="background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.4); padding: 8px 16px; border-radius: 30px; color: #38bdf8; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #38bdf8; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #38bdf8;"></span> Starts with sample data
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    df_elements = pd.DataFrame(st.session_state.lean_elements)

    # 3. Executive KPI Metrics Row
    total_work_content = df_elements["time_sec"].sum() if not df_elements.empty else 0
    max_station_time = df_elements.groupby("station")["time_sec"].sum().max() if not df_elements.empty else 1
    num_stations = df_elements["station"].nunique() if not df_elements.empty else 1
    line_efficiency = (total_work_content / (max_station_time * num_stations)) * 100 if num_stations > 0 and max_station_time > 0 else 0
    
    oee_val = calc.oee_from_rates(st.session_state.lean_oee["availability"], st.session_state.lean_oee["performance"], st.session_state.lean_oee["quality"])

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric(label="Line Balancing Efficiency", value=f"{line_efficiency:.1f}%", delta="Common target: 85%", delta_color="off")
    with c2:
        st.metric(label="Overall Equipment Effectiveness (OEE)", value=f"{oee_val:.1f}%", delta="Common target: 85%", delta_color="off")
    with c3:
        st.metric(label="Slowest Station", value=f"{max_station_time:g} Sec", delta="Sets the pace of the line", delta_color="off")
    lean_flow_kpi = c4  # filled from the value-stream table further down

    st.markdown("<div style='margin: 16px 0;'></div>", unsafe_allow_html=True)

    # 4. Multi-Tab Navigation Architecture
    tab_line, tab_kanban, tab_vsm, tab_oee, tab_5s = st.tabs([
        "⚖️ Assembly Line Balancing", 
        "🎫 Kanban Pull-System Calculator", 
        "🔄 Value Stream Mapping (VSM)", 
        "📊 OEE & Six Big Losses", 
        "🧹 5S Workplace Audit Matrix"
    ])

    # TAB 1: Assembly Line Balancing (With Add, Delete Element & Decommission Station Controls)
    with tab_line:
        st.markdown("#### ⚖️ Workstation Assembly Line Balancing & Cycle Optimization")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #38bdf8; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Line Balancer:</b> Distribute work elements or manage active plant workstations. Use the control panel on the right to add elements, delete specific tasks, or <b>decommission entire workstations</b>.
        </div>
        """, unsafe_allow_html=True)

        col_l1, col_l2 = st.columns([2, 1])
        with col_l1:
            st.markdown("##### Current Work Elements Breakdown")
            if not df_elements.empty:
                st.dataframe(df_elements.rename(columns={
                    "element": "Work Element", "time_sec": "Time (Seconds)", "station": "Assigned Station"
                }), use_container_width=True, hide_index=True)
            else:
                st.info("No work elements registered. Line is currently empty.")
            
        with col_l2:
            action_tab_add, action_tab_del, action_tab_decom = st.tabs(["➕ Add Task", "🗑️ Del Task", "🚫 Decommission"])
            
            with action_tab_add:
                with st.form("add_element_form"):
                    el_name = st.text_input("Element Name / Description", value="F - Panel Riveting")
                    el_time = st.number_input("Element Time (Sec)", 5, 120, 40, 5)
                    el_station = st.selectbox("Assign Workstation", ["Station 1", "Station 2", "Station 3", "Station 4", "Station 5"])
                    
                    if st.form_submit_button("🚀 Add Element", use_container_width=True):
                        st.session_state.lean_elements.append({
                            "element": el_name, "time_sec": int(el_time), "station": el_station
                        })
                        shoir_notices.success("Work element added successfully!")
                        st.rerun()
                        
            with action_tab_del:
                with st.form("delete_element_form"):
                    element_options = [item["element"] for item in st.session_state.lean_elements] if st.session_state.lean_elements else []
                    target_to_delete = st.selectbox("Select Element", element_options if element_options else ["None Available"])
                    
                    if st.form_submit_button("🗑️ Remove Task", use_container_width=True):
                        if element_options and target_to_delete != "None Available":
                            st.session_state.lean_elements = [
                                item for item in st.session_state.lean_elements if item["element"] != target_to_delete
                            ]
                            shoir_notices.success(f"Successfully removed **{target_to_delete}**!")
                            st.rerun()
                        else:
                            st.warning("No tasks available to delete.")
                            
            with action_tab_decom:
                with st.form("decommission_station_form"):
                    active_stations = df_elements["station"].unique().tolist() if not df_elements.empty else []
                    target_station = st.selectbox("Select Station to Decommission", active_stations if active_stations else ["No Active Stations"])
                    
                    if st.form_submit_button("🚫 Decommission Station", use_container_width=True):
                        if active_stations and target_station != "No Active Stations":
                            # Remove all elements assigned to this station
                            st.session_state.lean_elements = [
                                item for item in st.session_state.lean_elements if item["station"] != target_station
                            ]
                            shoir_notices.success(f"Workstation **{target_station}** successfully decommissioned!")
                            st.rerun()
                        else:
                            st.warning("No active stations available to decommission.")

        # Station Workload Bar Chart
        if not df_elements.empty:
            station_loads = df_elements.groupby("station")["time_sec"].sum().reset_index()
            fig_line = px.bar(
                station_loads, x="station", y="time_sec", color="station",
                title="Workstation Total Cycle Time vs Bottleneck Pace"
            )
            fig_line.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=320)
            st.plotly_chart(fig_line, use_container_width=True)

    # TAB 2: Kanban Pull-System Calculator
    with tab_kanban:
        st.markdown("#### 🎫 Dynamic Kanban Card & WIP Inventory Calculator")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #34d399; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Pull Production Engine:</b> Computes precise Kanban card quantities required to sustain pull manufacturing without stockouts or excess WIP. Formula: $N = \\frac{DL(1 + S)}{C}$
        </div>
        """, unsafe_allow_html=True)

        col_k1, col_k2 = st.columns(2)
        with col_k1:
            st.markdown("##### Operating Parameters")
            daily_demand = st.slider("Daily Demand Rate (Units/Day)", 100, 5000, 1200, 100)
            lead_time_days = st.slider("Replenishment Lead Time (Days)", 0.5, 14.0, 3.0, 0.5)
            safety_factor = st.slider("Safety Stock Factor (%)", 0, 50, 20, 5) / 100.0
            container_capacity = st.slider("Kanban Container Capacity (Units)", 10, 200, 50, 10)
            
        with col_k2:
            st.markdown("##### Computed Kanban Results")
            total_cards = calc.kanban_cards(daily_demand, lead_time_days, safety_factor, container_capacity)
            total_wip_value = total_cards * container_capacity
            
            st.metric(label="Required Kanban Cards ($N$)", value=f"{total_cards} Cards", delta="From the formula above", delta_color="off")
            st.metric(label="Maximum Authorized WIP Inventory", value=f"{total_wip_value:,} Units", delta="Cards x container size", delta_color="off")
            
            st.markdown(f"""
            <div style="background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.4); padding: 14px; border-radius: 8px; color: #38bdf8; font-size: 12px; margin-top: 15px;">
                <b>Lean Rule of Thumb:</b> Maintaining strict adherence to these **{total_cards} cards** caps work in progress at {total_wip_value:,} units. The effect on lead time depends on your line and is not estimated here.
            </div>
            """, unsafe_allow_html=True)

    # TAB 3: Value Stream Mapping (VSM)
    with tab_vsm:
        st.markdown("#### 🔄 Value Stream Mapping (VSM) Lead Time & Process Efficiency")
        
        vsm_sample = pd.DataFrame({
            "Process Step": ["Stamping", "Welding", "Machining", "Assembly", "Packaging"],
            "Process Time (Sec)": [45, 60, 90, 75, 30],
            "Lead Time (Days)": [1.5, 2.0, 3.5, 2.5, 1.0],
            "Uptime (%)": [95, 90, 88, 92, 98]
        })
        st.caption("The table starts with sample data. Type your own steps and times over it.")

        col_v1, col_v2 = st.columns([2, 1])
        with col_v1:
            vsm_data = _editable_table(vsm_sample, "lean_vsm")
        with col_v2:
            vsm_hours = st.number_input("Working hours per day", 1.0, 24.0, 8.0, 0.5, key="lean_vsm_hours", help="Lead time in days is converted to working time with this value.")
            # A blank cell makes the total unknown; it does not count as zero.
            total_processing_mins = vsm_data["Process Time (Sec)"].sum(skipna=False) / 60
            total_lead_days = vsm_data["Lead Time (Days)"].sum(skipna=False)
            st.metric(label="Total Value-Add Time", value="Not available" if pd.isna(total_processing_mins) else f"{total_processing_mins:.1f} Mins", delta="Pure Processing")
            st.metric(label="Total Lead Time", value="Not available" if pd.isna(total_lead_days) else f"{total_lead_days:.1f} Days", delta="Queue & Wait Time")
            try:
                if pd.isna(total_processing_mins) or pd.isna(total_lead_days):
                    raise ValueError("Fill in every process time and lead time.")
                vsm_pce = f"{calc.process_cycle_efficiency(total_processing_mins * 60, total_lead_days, vsm_hours):.3f}%"
                vsm_pce_note = f"{total_processing_mins:.1f} min of work in {total_lead_days:.1f} days"
            except ValueError as exc:
                vsm_pce, vsm_pce_note = "Not available", str(exc)
            st.metric(label="Process Cycle Efficiency", value=vsm_pce, delta="Value-added time / lead time", delta_color="off")
        lean_flow_kpi.metric(label="Process Cycle Efficiency", value=vsm_pce, delta=vsm_pce_note, delta_color="off")

        fig_vsm = px.bar(
            vsm_data, x="Process Step", y=["Process Time (Sec)"],
            title="Value-Add Processing Time per Production Step"
        )
        fig_vsm.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=300)
        st.plotly_chart(fig_vsm, use_container_width=True)

    # TAB 4: OEE & Six Big Losses
    with tab_oee:
        st.markdown("#### 📊 Overall Equipment Effectiveness (OEE) & Loss Analyzer")
        
        col_o1, col_o2 = st.columns(2)
        with col_o1:
            st.markdown("##### Adjust OEE Parameters")
            avail = st.slider("Availability Rate (%)", 50.0, 100.0, st.session_state.lean_oee["availability"], 0.5)
            perf = st.slider("Performance Rate (%)", 50.0, 100.0, st.session_state.lean_oee["performance"], 0.5)
            qual = st.slider("Quality Rate (%)", 50.0, 100.0, st.session_state.lean_oee["quality"], 0.5)
            
            st.session_state.lean_oee = {"availability": avail, "performance": perf, "quality": qual}
            
        with col_o2:
            computed_oee = calc.oee_from_rates(avail, perf, qual)
            st.markdown("##### OEE Factor Breakdown")
            st.metric(label="Calculated OEE Score", value=f"{computed_oee:.2f}%", delta="Common target: 85%", delta_color="off")
            st.markdown("""
            <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #f43f5e; font-size: 12px; color: #d1d5db; margin-top: 10px;">
                <b>Six Big Losses Focus:</b> Focus plant-floor maintenance on reducing setup downtime (Availability loss) and minor stoppages (Performance loss).
            </div>
            """, unsafe_allow_html=True)

    # TAB 5: 5S Workplace Audit Matrix
    with tab_5s:
        st.markdown("#### 🧹 5S Workplace Organization Audit Scorecard")
        st.caption("Sample data. These scores do not come from an audit of your site.")

        audit_data = pd.DataFrame({
            "5S Pillar": ["Sort (Seiri)", "Set in Order (Seiton)", "Shine (Seiso)", "Standardize (Seiketsu)", "Sustain (Shitsuke)"],
            "Target Score": [5.0, 5.0, 5.0, 5.0, 5.0],
            "Actual Audit Score": [4.5, 4.2, 4.8, 3.9, 4.1],
        })
        # Worked out from the two scores. The status words that stood here were typed and did not follow the scores
        # (4.2 was "Needs Action" while 4.1 was "Compliant").
        audit_data["Gap to Target"] = (audit_data["Target Score"] - audit_data["Actual Audit Score"]).round(2)

        st.dataframe(audit_data, use_container_width=True, hide_index=True)
        
        fig_5s = px.bar(
            audit_data, x="5S Pillar", y=["Target Score", "Actual Audit Score"],
            barmode="group", title="5S Pillar Audit Scores (Max 5.0)"
        )
        fig_5s.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=320)
        st.plotly_chart(fig_5s, use_container_width=True)

    _shoir_module_stop()
# ==============================================================================
# SHOIR-IE: ELITE QUALITY CONTROL, SIX SIGMA & RELIABILITY SUITE (V2.6)
# ==============================================================================
if selected_module == "Quality Control, Six Sigma & Reliability":
    
    import streamlit as st
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import numpy as np

    # 1. Initialize Session State for Quality & Reliability Modules
    if "fmea_records" not in st.session_state:
        st.session_state.fmea_records = [
            {"process_step": "CNC Spindle Bearing Assembly", "failure_mode": "Bearing Seizure due to misaligned preload", "cause": "Improper torque calibration", "sev": 8, "occ": 4, "det": 3},
            {"process_step": "Hydraulic Pressure Testing", "failure_mode": "O-Ring Leakage under high load", "cause": "Substandard elastomer material batch", "sev": 7, "occ": 5, "det": 4},
            {"process_step": "PCB SMT Soldering", "failure_mode": "Cold solder joint / Bridging", "cause": "Reflow oven thermal profile deviation", "sev": 9, "occ": 3, "det": 5},
        ]

    if "spc_samples" not in st.session_state:
        np.random.seed(42)
        st.session_state.spc_samples = pd.DataFrame({
            "Subgroup": [f"SG-{i:02d}" for i in range(1, 16)],
            "Mean": np.random.normal(50.0, 1.2, 15),
            "Range": np.random.uniform(2.0, 5.5, 15)
        })

    # 2. Astonishing Glassmorphism Header Banner
    st.markdown("""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #312e81 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(239, 68, 68, 0.25); color: #f87171; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Tier 2: Quality & Reliability Engineering</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">🛡️ Quality Control, Six Sigma & Reliability SPC Suite</h1>
                <p style="margin:0; color: #9ca3af; font-size: 13px;">Statistical Process Control &bull; Process Capability ($C_{pk}$) &bull; FMEA RPN Matrix &bull; Reliability MTBF</p>
            </div>
            <div style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); padding: 8px 16px; border-radius: 30px; color: #34d399; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #34d399; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #34d399;"></span> Starts with sample data
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 3. Executive KPI Metrics Row
    c1, c2, c3, c4 = st.columns(4)
    kpi_cpk, kpi_ppm, kpi_reliability, kpi_rpn = c1, c2, c3, c4  # filled by the tabs below, from the values entered there

    st.markdown("<div style='margin: 16px 0;'></div>", unsafe_allow_html=True)

    # 4. Multi-Tab Navigation Architecture
    tab_spc, tab_six, tab_fmea, tab_rel, tab_pareto = st.tabs([
        "📈 Statistical Process Control (SPC)", 
        "🎯 Six Sigma & Process Capability", 
        "🛡️ FMEA & Risk Priority Number (RPN)", 
        "⏱️ Reliability Engineering & MTBF", 
        "📊 Pareto Defect Triage Analysis"
    ])

    # TAB 1: Statistical Process Control (SPC)
    with tab_spc:
        st.markdown("#### 📈 X-bar & R Control Charts for Variable Data")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #38bdf8; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>SPC Monitor:</b> Evaluates process stability by plotting subgroup means and ranges against statistical Upper Control Limits (UCL) and Lower Control Limits (LCL).
        </div>
        """, unsafe_allow_html=True)

        spc_left, spc_right = st.columns([2, 1])
        with spc_right:
            subgroup_size = st.selectbox("Measurements in each subgroup (n)", list(calc.XBAR_R_FACTORS), index=3, key="spc_subgroup_size", help="Sets the A2, D3 and D4 factors. The limits are wrong if this does not match how the data was collected.")
        with spc_left:
            st.caption("The table starts with sample data. Type your own subgroup means and ranges over it.")
            df_spc = _editable_table(st.session_state.spc_samples, "spc_subgroups", height=210)
        try:
            spc = calc.xbar_r_limits(df_spc["Mean"].tolist(), df_spc["Range"].tolist(), subgroup_size)
        except ValueError as exc:
            st.error(str(exc))
        else:
            for column, title, center, upper, lower in (
                ("Mean", "X-bar Control Chart (Subgroup Means)", spc["grand_mean"], spc["xbar_ucl"], spc["xbar_lcl"]),
                ("Range", "R Control Chart (Subgroup Ranges)", spc["mean_range"], spc["range_ucl"], spc["range_lcl"]),
            ):
                fig_spc = px.line(df_spc, x="Subgroup", y=column, markers=True, title=title)
                fig_spc.add_hline(y=upper, line_dash="dash", line_color="#ef4444", annotation_text=f"UCL {upper:.2f}")
                fig_spc.add_hline(y=center, line_dash="solid", line_color="#34d399", annotation_text=f"Center {center:.2f}")
                fig_spc.add_hline(y=lower, line_dash="dash", line_color="#ef4444", annotation_text=f"LCL {lower:.2f}")
                fig_spc.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=320)
                st.plotly_chart(fig_spc, use_container_width=True)
            flagged = sorted({*spc["xbar_signals"], *spc["range_signals"]})
            if flagged:
                names = ", ".join(str(df_spc["Subgroup"].iloc[i]) for i in flagged)
                st.warning(f"{len(flagged)} subgroup(s) outside the control limits: {names}. Look for a cause before using capability figures.")
            else:
                st.info("No subgroup is outside the control limits. Run rules and trends are not checked here.")

    # TAB 2: Six Sigma & Process Capability
    with tab_six:
        st.markdown("#### 🎯 Process Capability Index ($C_p$ and $C_{pk}$) Calculator")
        
        col_s1, col_s2 = st.columns(2)
        with col_s1:
            st.markdown("##### Specification Limits & Process Parameters")
            usl = st.number_input("Upper Specification Limit (USL)", 40.0, 60.0, 53.5, 0.1)
            lsl = st.number_input("Lower Specification Limit (LSL)", 30.0, 50.0, 46.5, 0.1)
            process_mean = st.number_input("Estimated Process Mean (mu)", 40.0, 60.0, 50.1, 0.1)
            process_std = st.number_input("Within-Subgroup Standard Deviation (sigma)", 0.1, 5.0, 1.2, 0.1, help="Short-term variation, for example from a control chart. With the overall standard deviation the results are Pp and Ppk, not Cp and Cpk.")
            
        with col_s2:
            try:
                capability = calc.capability_from_parameters(process_mean, process_std, lsl, usl)
            except ValueError as exc:
                st.error(str(exc))
                kpi_cpk.metric(label="Process Capability ($C_{pk}$)", value="Not available")
                kpi_ppm.metric(label="Expected Defect Rate", value="Not available")
            else:
                cpk = capability["cpk"]
                kpi_cpk.metric(label="Process Capability ($C_{pk}$)", value=f"{cpk:.2f}", delta="From the capability tab", delta_color="off")
                kpi_ppm.metric(label="Expected Defect Rate", value=f"{capability['expected_ppm']:,.0f} PPM", delta="If the process is normal and stable", delta_color="off")

                st.markdown("##### Computed Capability Metrics")
                st.metric(label="Process Potential ($C_p$)", value=f"{capability['cp']:.2f}", delta="Spread only", delta_color="off")
                st.metric(label="Process Capability ($C_{pk}$)", value=f"{cpk:.2f}", delta="Spread and centering", delta_color="off")
                if cpk >= 1.33:
                    st.success("Cpk meets the common minimum of 1.33. Check that the process is stable and normal before relying on it.")
                else:
                    st.warning("Cpk is below the common minimum of 1.33. Center the process or reduce its variation.")

    # TAB 3: FMEA & RPN Matrix (With Add & Delete Controls)
    with tab_fmea:
        st.markdown("#### 🛡️ Failure Mode & Effects Analysis (FMEA) & RPN Management Matrix")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #f43f5e; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>FMEA Risk Engine:</b> Evaluates Risk Priority Numbers ($RPN = Severity \\times Occurrence \\times Detection$). Use the controls on the right to log new failure risks or decommission resolved items.
        </div>
        """, unsafe_allow_html=True)

        df_fmea = pd.DataFrame(st.session_state.fmea_records)
        if not df_fmea.empty:
            df_fmea["RPN"] = df_fmea["sev"] * df_fmea["occ"] * df_fmea["det"]
            top_risk = df_fmea.loc[df_fmea["RPN"].idxmax()]
            kpi_rpn.metric(label="Highest RPN", value=f"{int(top_risk['RPN'])}", delta=str(top_risk["process_step"]), delta_color="off")
        else:
            kpi_rpn.metric(label="Highest RPN", value="No records")

        col_f1, col_f2 = st.columns([2, 1])
        with col_f1:
            st.markdown("##### Active FMEA Risk Register")
            if not df_fmea.empty:
                st.dataframe(df_fmea.rename(columns={
                    "process_step": "Process Step", "failure_mode": "Potential Failure Mode",
                    "cause": "Potential Cause", "sev": "Severity (S)", "occ": "Occur (O)", "det": "Detect (D)", "RPN": "Calculated RPN"
                }), use_container_width=True, hide_index=True)
            else:
                st.info("No FMEA records currently registered.")
                
        with col_f2:
            fmea_action_add, fmea_action_del = st.tabs(["➕ Add Risk", "🗑️ Resolve / Delete"])
            
            with fmea_action_add:
                with st.form("add_fmea_form"):
                    f_step = st.text_input("Process / Operation Step", value="Gearbox Housing Machining")
                    f_mode = st.text_input("Potential Failure Mode", value="Micro-cracking in casting flange")
                    f_cause = st.text_input("Potential Cause", value="Excessive cutting feed rate")
                    f_sev = st.slider("Severity (S, 1-10)", 1, 10, 8)
                    f_occ = st.slider("Occurrence (O, 1-10)", 1, 10, 3)
                    f_det = st.slider("Detection (D, 1-10)", 1, 10, 4)
                    
                    if st.form_submit_button("🚀 Register FMEA Risk", use_container_width=True):
                        st.session_state.fmea_records.append({
                            "process_step": f_step, "failure_mode": f_mode, "cause": f_cause,
                            "sev": int(f_sev), "occ": int(f_occ), "det": int(f_det)
                        })
                        shoir_notices.success("New FMEA risk registered successfully!")
                        st.rerun()
                        
            with fmea_action_del:
                with st.form("delete_fmea_form"):
                    fmea_options = [item["failure_mode"] for item in st.session_state.fmea_records] if st.session_state.fmea_records else []
                    target_fmea = st.selectbox("Select Failure Mode to Resolve", fmea_options if fmea_options else ["None Available"])
                    
                    if st.form_submit_button("🗑️ Remove Resolved Risk", use_container_width=True):
                        if fmea_options and target_fmea != "None Available":
                            st.session_state.fmea_records = [
                                item for item in st.session_state.fmea_records if item["failure_mode"] != target_fmea
                            ]
                            shoir_notices.success("Successfully resolved and removed risk!")
                            st.rerun()
                        else:
                            st.warning("No records available to remove.")

    # TAB 4: Reliability Engineering & MTBF
    with tab_rel:
        st.markdown("#### ⏱️ Reliability Engineering, MTBF & Exponential Survival Curve")
        
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            st.markdown("##### Operating Parameters")
            mtbf_val = st.slider("Mean Time Between Failures (MTBF in Hours)", 500, 10000, 4800, 200)
            operating_hrs = st.slider("Target Operating Mission Time (Hours)", 100, 2000, 500, 50)
            
        with col_r2:
            failure_rate = 1.0 / mtbf_val
            survival_prob = np.exp(-failure_rate * operating_hrs) * 100
            
            st.metric(label="Calculated Failure Rate (Lambda)", value=f"{failure_rate * 1000:.3f} per 1k Hrs", delta="Exponential Model")
            st.metric(label="Mission Reliability R(t)", value=f"{survival_prob:.2f}%", delta="Probability of Zero Failures")
            kpi_reliability.metric(label="Mission Reliability", value=f"{survival_prob:.1f}%", delta=f"{operating_hrs} h at {mtbf_val:,} h MTBF", delta_color="off")

        time_axis = np.linspace(0, 3000, 50)
        survival_curve = np.exp(-failure_rate * time_axis) * 100
        df_survival = pd.DataFrame({"Operating Hours": time_axis, "Reliability (%)": survival_curve})

        fig_surv = px.line(
            df_survival, x="Operating Hours", y="Reliability (%)",
            title="System Survival Probability Curve Over Time"
        )
        fig_surv.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=320)
        st.plotly_chart(fig_surv, use_container_width=True)

    # TAB 5: Pareto Defect Triage Analysis
    with tab_pareto:
        st.markdown("#### 📊 Pareto Chart: 80/20 Defect Cause Triage")
        
        pareto_data = pd.DataFrame({
            "Defect Category": ["Dimensional Variance", "Surface Scratching", "Porosity Defect", "Assembly Misalignment", "Electrical Fault"],
            "Defect Count": [142, 68, 35, 18, 12]
        }).sort_values(by="Defect Count", ascending=False)
        
        pareto_data["Cumulative %"] = (pareto_data["Defect Count"].cumsum() / pareto_data["Defect Count"].sum()) * 100

        fig_pareto = px.bar(
            pareto_data, x="Defect Category", y="Defect Count",
            title="Defect Frequency Pareto Analysis (80/20 Rule)"
        )
        fig_pareto.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=320)
        st.plotly_chart(fig_pareto, use_container_width=True)

    _shoir_module_stop()
# ==============================================================================
# SHOIR-IE: FACILITY LAYOUT, MATERIAL HANDLING & WAREHOUSING
# ==============================================================================
if selected_module in ["Facility Layout & Warehousing", "Facility Layout, Material Handling & Warehousing"]:
    from shoir_facility_layout import render_facility_layout
    try:
        render_facility_layout(
            str(st.session_state.get("user_tier", "Starter Tier")),
            str(st.session_state.get("current_user", "unknown")),
        )
    except Exception as exc:
        st.error("Facility Layout encountered a recoverable rendering issue.")
        with st.expander("Facility Layout diagnostic", expanded=False):
            st.code(failure_text("Facility Layout", exc))
    _shoir_module_stop()

# ==============================================================================
# SHOIR-IE: ELITE HUMAN FACTORS, ERGONOMICS & SAFETY ENGINEERING (V3.1)
# ==============================================================================
if selected_module in ["Human Factors & Ergonomics (NIOSH)", "Human Factors, Ergonomics, & Safety Engineering"]:
    
    import streamlit as st
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import numpy as np
    import uuid

    # 1. Initialize Dynamic Session States (Fully Customizable)
    if "ergonomic_tasks" not in st.session_state:
        st.session_state.ergonomic_tasks = []
        
    if "time_studies" not in st.session_state:
        st.session_state.time_studies = [
            {"study_id": "TS-01", "element": "Pick and Place Part", "observed_time_s": 12.5, "rating_pct": 110, "allowance_pct": 15, "standard_time_s": 15.8},
        ]

    # Dynamic MTM Library
    if "mtm_library" not in st.session_state:
        st.session_state.mtm_library = [
            {"id": "M1", "name": "Reach 30 cm (sample value)", "tmu": 16.5},
            {"id": "M2", "name": "Grasp (sample value)", "tmu": 5.6},
            {"id": "M3", "name": "Move 30 cm (sample value)", "tmu": 18.2},
            {"id": "M4", "name": "Position (sample value)", "tmu": 22.0},
            {"id": "M5", "name": "Release (sample value)", "tmu": 2.0}
        ]
        
    # Dynamic Sequence Builder Slots
    if "mtm_slots" not in st.session_state:
        st.session_state.mtm_slots = []

    # 2. Astonishing Glassmorphism Header Banner
    st.markdown("""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #312e81 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(244, 63, 94, 0.25); color: #f43f5e; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Tier 3: Safety, Ergonomics & Human Factors</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">🛡️ Human Factors & Ergonomics Suite</h1>
                <p style="margin:0; color: #9ca3af; font-size: 13px;">Dynamic Slots & CRUD Architecture &bull; NIOSH &bull; Time Study &bull; Custom MTM Builder &bull; Fatigue Modeler</p>
            </div>
            <div style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); padding: 8px 16px; border-radius: 30px; color: #34d399; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #34d399; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #34d399;"></span> Starts with sample data
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 3. Multi-Tab Navigation Architecture
    tab_pmts, tab_timestudy, tab_register, tab_niosh, tab_rula, tab_fatigue = st.tabs([
        "⚙️ Dynamic PMTS / MTM Builder", 
        "⏱️ Time Study Manager",
        "📋 Risk Task Register",
        "⚖️ NIOSH Lifting Calculator", 
        "🦴 RULA / REBA", 
        "🔋 Fatigue Modeler"
    ])

    # ----------------------------------------------------
    # TAB 1: DYNAMIC PMTS / MTM SEQUENCE BUILDER (SLOTS)
    # ----------------------------------------------------
    with tab_pmts:
        st.markdown("#### ⚙️ Custom PMTS Micro-Motion Sequence Builder")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #38bdf8; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Dynamic Slots Manager:</b> Build custom work instructions by adding or removing motion slots below. 1 TMU = 0.036 seconds.
        </div>
        """, unsafe_allow_html=True)

        st.warning("The TMU values below are sample data. They were not taken from the MTM-1 data card. Replace them with the values from your own card before you set a time standard.")
        with st.expander("Motion library: enter your TMU values", expanded=False):
            mtm_table = _editable_table(pd.DataFrame(st.session_state.mtm_library)[["id", "name", "tmu"]], "mtm_motion_values")
            usable_motions = mtm_table[mtm_table["name"].astype(str).str.strip().ne("") & mtm_table["name"].notna() & pd.to_numeric(mtm_table["tmu"], errors="coerce").gt(0)]
            if len(usable_motions):
                st.session_state.mtm_library = usable_motions.to_dict("records")

        col_m1, col_m2 = st.columns([1, 2])
        
        # Add a Slot Control
        with col_m1:
            st.markdown("##### ➕ Add Motion Slot")
            with st.form("add_slot_form"):
                motion_options = {m["name"]: m for m in st.session_state.mtm_library}
                selected_motion = st.selectbox("Select Motion from Library", list(motion_options.keys()))
                motion_qty = st.number_input("Quantity / Repetitions", min_value=1, max_value=50, value=1)
                
                if st.form_submit_button("📥 Add Slot to Sequence", use_container_width=True):
                    motion_data = motion_options[selected_motion]
                    slot_id = f"SLOT-{str(uuid.uuid4())[:6].upper()}"
                    
                    st.session_state.mtm_slots.append({
                        "slot_id": slot_id,
                        "motion_name": motion_data["name"],
                        "qty": motion_qty,
                        "base_tmu": motion_data["tmu"],
                        "total_tmu": motion_data["tmu"] * motion_qty,
                        "total_sec": (motion_data["tmu"] * motion_qty) * 0.036
                    })
                    st.rerun()
                    
            st.markdown("##### 🗑️ Remove Motion Slot")
            with st.form("remove_slot_form"):
                slot_ids = [s["slot_id"] for s in st.session_state.mtm_slots]
                slot_to_remove = st.selectbox("Select Slot to Remove", slot_ids if slot_ids else ["No slots available"])
                if st.form_submit_button("🗑️ Delete Selected Slot", use_container_width=True):
                    if slot_ids:
                        st.session_state.mtm_slots = [s for s in st.session_state.mtm_slots if s["slot_id"] != slot_to_remove]
                        st.rerun()

        # View and Analyze Slots
        with col_m2:
            st.markdown("##### 🧩 Active Sequence Layout")
            df_slots = pd.DataFrame(st.session_state.mtm_slots)
            if not df_slots.empty:
                st.dataframe(df_slots.rename(columns={
                    "slot_id": "Slot ID", "motion_name": "Motion", "qty": "Qty", 
                    "base_tmu": "Base TMU", "total_tmu": "Total TMU", "total_sec": "Total Sec"
                }), use_container_width=True, hide_index=True)
                
                total_seq_tmu = df_slots["total_tmu"].sum()
                total_seq_sec = df_slots["total_sec"].sum()
                
                c_sum1, c_sum2 = st.columns(2)
                c_sum1.metric("Total Sequence TMU", f"{total_seq_tmu:.1f} TMU")
                c_sum2.metric("Total Sequence Seconds", f"{total_seq_sec:.2f} s")
            else:
                st.info("Your sequence is currently empty. Add motion slots from the left panel.")

    # ----------------------------------------------------
    # TAB 2: TIME STUDY MANAGER (CRUD)
    # ----------------------------------------------------
    with tab_timestudy:
        st.markdown("#### ⏱️ Dynamic Time Study Manager")
        
        col_t1, col_t2 = st.columns([1, 2])
        
        with col_t1:
            st.markdown("##### ➕ Add Time Study")
            with st.form("time_study_form"):
                element_name = st.text_input("Work Element Name", value="Assembly Insertion")
                observed_time = st.number_input("Observed Time (s)", 1.0, 300.0, 14.5)
                rating_factor = st.slider("Rating Factor (%)", 70, 150, 110, 5)
                allowance_pct = st.slider("Allowance Factor (%)", 5, 30, 15)

                if st.form_submit_button("📐 Compute & Log Standard Time", use_container_width=True):
                    normal_time = observed_time * (rating_factor / 100.0)
                    standard_time = normal_time * (1.0 + (allowance_pct / 100.0))
                    new_id = f"TS-{str(uuid.uuid4())[:4].upper()}"
                    st.session_state.time_studies.append({
                        "study_id": new_id, "element": element_name, "observed_time_s": float(observed_time), 
                        "rating_pct": int(rating_factor), "allowance_pct": int(allowance_pct), "standard_time_s": round(standard_time, 2)
                    })
                    st.rerun()
                    
            st.markdown("##### 🗑️ Remove Time Study")
            with st.form("delete_ts_form"):
                ts_ids = [t["study_id"] for t in st.session_state.time_studies]
                del_ts = st.selectbox("Select Study to Delete", ts_ids if ts_ids else ["None"])
                if st.form_submit_button("Delete Study", use_container_width=True):
                    if ts_ids:
                        st.session_state.time_studies = [t for t in st.session_state.time_studies if t["study_id"] != del_ts]
                        st.rerun()

        with col_t2:
            st.markdown("##### 📊 Recorded Time Studies Database")
            df_ts = pd.DataFrame(st.session_state.time_studies)
            if not df_ts.empty:
                st.dataframe(df_ts.rename(columns={
                    "study_id": "ID", "element": "Work Element", "observed_time_s": "OT (s)",
                    "rating_pct": "Rating (%)", "allowance_pct": "Allow (%)", "standard_time_s": "Std Time (s)"
                }), use_container_width=True, hide_index=True)
            else:
                st.info("No time studies logged.")

    # ----------------------------------------------------
    # TAB 3: TASK RISK REGISTER (CRUD)
    # ----------------------------------------------------
    with tab_register:
        st.markdown("#### 📋 Active Ergonomic Risk Register")
        
        col_r1, col_r2 = st.columns([2, 1])
        with col_r1:
            df_erg = pd.DataFrame(st.session_state.ergonomic_tasks)
            if not df_erg.empty:
                if any(not task.get("method") for task in st.session_state.ergonomic_tasks):
                    st.warning(
                        "Rows with no method are samples or came from an earlier version of the lifting calculator, "
                        "which left out shift duration and could show a limit that was too high. Assess those lifts again."
                    )
                st.dataframe(df_erg.rename(columns={
                    "task_id": "Task ID", "station": "Workstation", "load_kg": "Load (kg)",
                    "rwl_kg": "RWL (kg)", "li": "Lifting Index", "risk": "Risk Status",
                    "frequency_per_min": "Lifts/min", "duration": "Duration",
                    "limiting_end": "Limiting end", "method": "Method",
                }), use_container_width=True, hide_index=True)
            else:
                st.info("No ergonomic tasks registered.")
                
        with col_r2:
            st.markdown("##### 🗑️ Remove Risk Task")
            with st.form("remove_erg_form"):
                task_ids = [t["task_id"] for t in st.session_state.ergonomic_tasks]
                del_task = st.selectbox("Select Task to Remove", task_ids if task_ids else ["None"])
                if st.form_submit_button("Delete Task Record", use_container_width=True):
                    if task_ids:
                        st.session_state.ergonomic_tasks = [t for t in st.session_state.ergonomic_tasks if t["task_id"] != del_task]
                        st.rerun()

    # ----------------------------------------------------
    # TAB 4: NIOSH LIFTING CALCULATOR (INTEGRATED)
    # ----------------------------------------------------
    with tab_niosh:
        from shoir_human_factors import render_lifting_calculator

        render_lifting_calculator()

    # ----------------------------------------------------
    # TAB 5: RULA / REBA POSTURAL SCORER
    # ----------------------------------------------------
    with tab_rula:
        from shoir_human_factors import render_posture_notice

        render_posture_notice()

    # ----------------------------------------------------
    # TAB 6: FATIGUE-RECOVERY MODELER
    # ----------------------------------------------------
    with tab_fatigue:
        st.markdown("#### 🔋 Metabolic Fatigue-Recovery Modeler")
        c1, c2 = st.columns(2)
        with c1:
            energy_exp = st.slider("Energy Expenditure ($E$ in kcal/min)", 2.5, 12.0, 6.5, 0.5)
            energy_limit = st.slider("Acceptable average over the shift (kcal/min)", 3.0, 6.0, 4.0, 0.5, help="Your own limit for the people who do this work. The value shown is a starting value, not a recommendation.")
            shift_hours = st.slider("Shift Duration (Hours)", 4, 12, 8)
        with c2:
            rest_mins_per_hour = calc.murrell_rest_minutes_per_hour(energy_exp, energy_limit)
            st.metric("Rest Allowance (Murrell)", f"{rest_mins_per_hour:.1f} mins / hour")
            st.metric("Total Shift Rest", f"{rest_mins_per_hour * shift_hours:.1f} minutes")
        st.caption(
            "Murrell's formula: rest = 60 (E - S) / (E - 1.5) minutes per hour, where E is the energy used while working, S the acceptable average "
            "and 1.5 kcal/min the rate at rest. It is a screening estimate. It does not cover heat, posture, repetition, age or fitness, "
            "and zero does not mean that breaks are not needed."
        )

    _render_post_module_layers("Human Factors & Ergonomics (NIOSH)")
    _shoir_module_stop()

# ==============================================================================
# SHOIR-IE: ELITE ENGINEERING ECONOMICS & FINANCIAL ANALYSIS SUITE (V3.3)
# ==============================================================================
if selected_module in ["Engineering Economics & Finance", "Engineering Economics & Financial Analysis"]:
    
    import streamlit as st
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import numpy as np
    import uuid

    # 1. Initialize Dynamic Session States (CRUD & Simulation Settings)
    if "fin_cash_flows" not in st.session_state:
        st.session_state.fin_cash_flows = [
            {"year": 0, "cash_flow": -100000.0},
            {"year": 1, "cash_flow": 25000.0},
            {"year": 2, "cash_flow": 35000.0},
            {"year": 3, "cash_flow": 45000.0},
            {"year": 4, "cash_flow": 55000.0},
        ]

    if "cvp_products" not in st.session_state:
        st.session_state.cvp_products = [
            {"id": "P1", "name": "Precision CNC Valve", "price": 120.0, "vc": 45.0, "mix_pct": 50.0},
            {"id": "P2", "name": "Automated Actuator Unit", "price": 250.0, "vc": 110.0, "mix_pct": 30.0},
            {"id": "P3", "name": "Industrial Sensor Module", "price": 85.0, "vc": 25.0, "mix_pct": 20.0},
        ]

    def calculate_npv(rate, cash_flows):
        return sum(cf / ((1 + rate) ** t) for t, cf in cash_flows)

    # 2. Glassmorphism Header Banner
    st.markdown("""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #312e81 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(16, 185, 129, 0.25); color: #34d399; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Tier 2: Engineering Economics & Financial Optimization</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">💰 Engineering Economics & Financial Analysis Suite (V3.3)</h1>
                <p style="margin:0; color: #9ca3af; font-size: 13px;">Capital Budgeting &bull; Machine Replacement EUAW &bull; Tax Depreciation &bull; Multi-Product CVP &bull; Monte Carlo Risk &bull; Loan Amortization</p>
            </div>
            <div style="background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.4); padding: 8px 16px; border-radius: 30px; color: #38bdf8; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #38bdf8; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #38bdf8;"></span> Starts with sample data
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 3. Multi-Tab Navigation Architecture (6 Elite Tabs)
    tab_cap, tab_rep, tab_dep, tab_cvp, tab_mc, tab_loan = st.tabs([
        "📈 Capital Budgeting", 
        "🔄 Machine Replacement", 
        "📉 Tax Depreciation", 
        "📊 Multi-Product CVP",
        "🎲 Monte Carlo Risk",
        "💳 Loan Amortization"
    ])

    # ----------------------------------------------------
    # TAB 1: CAPITAL BUDGETING ENGINE
    # ----------------------------------------------------
    with tab_cap:
        st.markdown("#### 📈 Capital Budgeting Engine (NPV, IRR, MIRR & Payback)")
        col_c1, col_c2 = st.columns([1, 2])

        with col_c1:
            st.markdown("##### ⚙️ Financial Parameters & CF Manager")
            discount_rate = st.slider("Discount Rate / Cost of Capital (%)", 1.0, 25.0, 10.0, 0.5, key="cap_disc") / 100.0

            st.markdown("##### ➕ Add Cash Flow Year")
            with st.form("add_cf_form"):
                new_year = st.number_input("Year Number", min_value=0, max_value=30, value=len(st.session_state.fin_cash_flows))
                new_cf = st.number_input("Cash Flow Amount ($)", value=15000.0, step=1000.0)
                if st.form_submit_button("📥 Add / Update Cash Flow", use_container_width=True):
                    existing = next((item for item in st.session_state.fin_cash_flows if item["year"] == new_year), None)
                    if existing:
                        existing["cash_flow"] = new_cf
                    else:
                        st.session_state.fin_cash_flows.append({"year": int(new_year), "cash_flow": float(new_cf)})
                        st.session_state.fin_cash_flows = sorted(st.session_state.fin_cash_flows, key=lambda x: x["year"])
                    st.rerun()

            st.markdown("##### 🗑️ Remove Cash Flow Year")
            with st.form("remove_cf_form"):
                cf_years = [item["year"] for item in st.session_state.fin_cash_flows if item["year"] > 0]
                rem_year = st.selectbox("Select Year to Remove", cf_years if cf_years else ["No removable years"])
                if st.form_submit_button("🗑️ Delete Year", use_container_width=True):
                    if cf_years and rem_year != "No removable years":
                        st.session_state.fin_cash_flows = [item for item in st.session_state.fin_cash_flows if item["year"] != rem_year]
                        st.rerun()

        with col_c2:
            st.markdown("##### 📊 Cash Flow Register & Metrics")
            df_cf = pd.DataFrame(st.session_state.fin_cash_flows)
            st.dataframe(df_cf.rename(columns={"year": "Project Year", "cash_flow": "Net Cash Flow ($)"}), use_container_width=True, hide_index=True)

            try:
                measures = calc.investment_measures(st.session_state.fin_cash_flows, discount_rate * 100)
            except ValueError as exc:
                st.error(str(exc))
            else:
                irr_val, mirr_val, payback_val = measures["irr_pct"], measures["mirr_pct"], measures["discounted_payback_years"]
                mc1, mc2 = st.columns(2)
                mc3, mc4 = st.columns(2)
                mc1.metric("Net Present Value (NPV)", f"${measures['npv']:,.2f}")
                mc2.metric("Internal Rate of Return", "Not defined" if irr_val is None else f"{irr_val:.2f}%")
                mc3.metric("Modified IRR", "Not defined" if mirr_val is None else f"{mirr_val:.2f}%", help="Uses the discount rate above both to finance outflows and to reinvest inflows.")
                mc4.metric("Discounted Payback", "Not reached" if payback_val is None else f"{payback_val:.2f} Yrs")
                for note in filter(None, (measures["irr_note"], measures["payback_note"])):
                    st.warning(note)

            fig_cf = px.bar(df_cf, x="year", y="cash_flow", title="Project Net Cash Flow Timeline")
            fig_cf.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=260)
            st.plotly_chart(fig_cf, use_container_width=True)

    # ----------------------------------------------------
    # TAB 2: MACHINE REPLACEMENT (EUAW)
    # ----------------------------------------------------
    with tab_rep:
        st.markdown("#### 🔄 Machine Replacement Analysis & EUAW")
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            init_cost = st.number_input("Challenger Initial Investment ($)", 10000, 500000, 120000, 5000)
            interest_r = st.slider("Interest Rate for EUAW (%)", 2.0, 20.0, 10.0, 0.5, key="rep_int") / 100.0
            salvage_yr1 = st.number_input("Year 1 Salvage Value ($)", 5000, 200000, 80000, 5000)
            salvage_decline = st.slider("Annual Salvage Value Decline Rate (%)", 5.0, 30.0, 15.0, 1.0) / 100.0
            base_om = st.number_input("Year 1 O&M Cost ($)", 1000, 50000, 12000, 1000)
            om_escalation = st.slider("O&M Escalation Rate (%)", 1.0, 25.0, 8.0, 1.0) / 100.0

        with col_r2:
            years_list = list(range(1, 9))
            eua_list = []
            for yr in years_list:
                crf = (interest_r * ((1 + interest_r)**yr)) / (((1 + interest_r)**yr) - 1)
                salvage_val = salvage_yr1 * ((1 - salvage_decline)**(yr - 1))
                capital_recovery = (init_cost - salvage_val * ((1/(1+interest_r))**yr)) * crf
                total_om_pv = sum((base_om * ((1 + om_escalation)**(t-1))) / ((1 + interest_r)**t) for t in range(1, yr+1))
                annual_om_equivalent = total_om_pv * crf
                total_euaW = capital_recovery + annual_om_equivalent
                eua_list.append({"Year": yr, "Total EUAW": total_euaW})

            df_eua = pd.DataFrame(eua_list)
            optimal_row = df_eua.loc[df_eua["Total EUAW"].idxmin()]
            life_at_limit = int(optimal_row["Year"]) == years_list[-1]
            st.metric(label="Lowest-Cost Economic Life", value=f"{int(optimal_row['Year'])} Years" + (" or more" if life_at_limit else ""), delta=f"EUAW ${optimal_row['Total EUAW']:,.2f} / yr", delta_color="off")
            if life_at_limit:
                st.caption(f"Cost is still falling in year {years_list[-1]}, the last year compared, so the true minimum may be later.")
            
            fig_eua = px.line(df_eua, x="Year", y="Total EUAW", markers=True, title="EUAW Economic Life Curve")
            fig_eua.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=260)
            st.plotly_chart(fig_eua, use_container_width=True)

    # ----------------------------------------------------
    # TAB 3: TAX DEPRECIATION
    # ----------------------------------------------------
    with tab_dep:
        st.markdown("#### 📉 Tax Depreciation Models (SL, DB, MACRS)")
        col_d1, col_d2 = st.columns(2)
        with col_d1:
            asset_cost = st.number_input("Initial Asset Cost Basis ($)", 10000, 1000000, 150000, 10000)
            salvage_val_dep = st.number_input("Estimated Salvage Value ($)", 0, 100000, 15000, 1000)
            useful_life = st.slider("Useful Recovery Life (Years)", 3, 15, 5, 1, help="Used for straight-line and double-declining balance.")
            macrs_class = st.selectbox("MACRS Property Class (years)", list(calc.MACRS_HALF_YEAR_PCT), index=1, key="macrs_property_class", help="Set by US tax rules for the asset type, not by its useful life.")
            st.caption("MACRS uses the IRS half-year table (Publication 946, Table A-1). It ignores salvage value and runs one year longer than the class. Mid-quarter, bonus and Section 179 rules are not applied.")
        with col_d2:
            dep_rows = []
            sl_annual = (asset_cost - salvage_val_dep) / useful_life
            db_rate = 2.0 / useful_life
            sl_book, db_book = asset_cost, asset_cost
            macrs = calc.macrs_schedule(asset_cost, macrs_class)

            for yr in range(1, max(useful_life, len(macrs)) + 1):
                sl_dep = sl_annual if sl_book - sl_annual >= salvage_val_dep else max(0.0, sl_book - salvage_val_dep)
                sl_book = max(salvage_val_dep, sl_book - sl_dep)
                db_dep = db_book * db_rate
                if db_book - db_dep < salvage_val_dep:
                    db_dep = max(0.0, db_book - salvage_val_dep)
                db_book = max(salvage_val_dep, db_book - db_dep)
                macrs_dep = macrs[yr - 1] if yr <= len(macrs) else 0.0
                dep_rows.append({"Year": yr, "Straight-Line": sl_dep, "Declining Balance": db_dep, "MACRS": macrs_dep})

            df_dep = pd.DataFrame(dep_rows)
            st.dataframe(df_dep.style.format("${:,.2f}", subset=["Straight-Line", "Declining Balance", "MACRS"]), use_container_width=True, hide_index=True)

    # ----------------------------------------------------
    # TAB 4: MULTI-PRODUCT CVP
    # ----------------------------------------------------
    with tab_cvp:
        st.markdown("#### 📊 Multi-Product CVP & Break-Even Analysis")
        col_v1, col_v2 = st.columns([1, 2])
        with col_v1:
            total_fixed_costs = st.number_input("Total Monthly Fixed Costs ($)", 10000, 500000, 85000, 5000)
            with st.form("add_cvp_form"):
                p_name = st.text_input("Product Name", value="Industrial Robot Arm")
                p_price = st.number_input("Selling Price ($)", 10.0, 5000.0, 450.0, 10.0)
                p_vc = st.number_input("Unit Variable Cost ($)", 5.0, 4000.0, 180.0, 10.0)
                p_mix = st.slider("Sales Mix Share (%)", 5.0, 100.0, 25.0, 5.0)
                if st.form_submit_button("📥 Add Product", use_container_width=True):
                    st.session_state.cvp_products.append({"id": f"P-{str(uuid.uuid4())[:4].upper()}", "name": p_name, "price": float(p_price), "vc": float(p_vc), "mix_pct": float(p_mix)})
                    st.rerun()
        with col_v2:
            df_cvp = pd.DataFrame(st.session_state.cvp_products)
            if not df_cvp.empty:
                total_mix = df_cvp["mix_pct"].sum()
                df_cvp["normalized_mix"] = df_cvp["mix_pct"] / total_mix if total_mix > 0 else 1.0 / len(df_cvp)
                df_cvp["unit_cm"] = df_cvp["price"] - df_cvp["vc"]
                weighted_cm = (df_cvp["unit_cm"] * df_cvp["normalized_mix"]).sum()
                break_even = calc.break_even_units(total_fixed_costs, weighted_cm)
                if break_even is None:
                    st.metric("Total Break-Even Sales Volume", "No break-even")
                    st.error(f"This mix loses money on every unit (weighted margin ${weighted_cm:,.2f}), so no volume covers the fixed costs.")
                else:
                    st.metric("Total Break-Even Sales Volume", f"{math.ceil(break_even - 1e-9):,} Units")
                st.dataframe(df_cvp[["name", "price", "vc", "mix_pct", "unit_cm"]].rename(columns={"name": "Product", "price": "Price", "vc": "VC", "mix_pct": "Mix", "unit_cm": "CM"}), use_container_width=True, hide_index=True)

    # ----------------------------------------------------
    # TAB 5: MONTE CARLO RISK SIMULATION (NEW IN V3.3)
    # ----------------------------------------------------
    with tab_mc:
        st.markdown("#### 🎲 Monte Carlo NPV Risk & Uncertainty Simulation")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #f43f5e; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Probabilistic Risk Modeler:</b> Simulates 1,000 randomized project futures by adding Gaussian noise ($\\pm 15\\%$) to annual cash flows to calculate the probability of a positive NPV.
        </div>
        """, unsafe_allow_html=True)

        mc_col1, mc_col2 = st.columns([1, 2])
        with mc_col1:
            sim_runs = st.slider("Simulation Iterations", 500, 5000, 1000, 500)
            volatility = st.slider("Cash Flow Volatility / Uncertainty (%)", 5.0, 40.0, 15.0, 2.5) / 100.0
            run_sim_btn = st.button("🚀 Run Monte Carlo Simulation", use_container_width=True)

        with mc_col2:
            if run_sim_btn or "mc_results" in st.session_state:
                npv_sims = []
                base_cfs = [(item["year"], item["cash_flow"]) for item in st.session_state.fin_cash_flows]
                base_rate = discount_rate

                np.random.seed(42)
                for _ in range(sim_runs):
                    sim_cfs = []
                    for t, cf in base_cfs:
                        if t == 0:
                            sim_cfs.append((t, cf)) # Initial outlay is fixed
                        else:
                            perturbed_cf = cf * np.random.normal(1.0, volatility)
                            sim_cfs.append((t, perturbed_cf))
                    npv_sims.append(calculate_npv(base_rate, sim_cfs))

                st.session_state.mc_results = npv_sims
                df_mc = pd.DataFrame({"NPV": npv_sims})
                
                prob_positive = (sum(1 for x in npv_sims if x > 0) / len(npv_sims)) * 100
                mean_npv = np.mean(npv_sims)

                m1, m2 = st.columns(2)
                m1.metric("Probability of Positive NPV", f"{prob_positive:.1f}%", delta="Share of simulated runs", delta_color="off")
                m2.metric("Mean Simulated NPV", f"${mean_npv:,.2f}")

                fig_mc = px.histogram(df_mc, x="NPV", nbins=40, title="Monte Carlo NPV Distribution Curve", color_discrete_sequence=["#f43f5e"])
                fig_mc.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=280)
                st.plotly_chart(fig_mc, use_container_width=True)
            else:
                st.info("Click **Run Monte Carlo Simulation** to generate probabilistic risk profiles.")

    # ----------------------------------------------------
    # TAB 6: LOAN AMORTIZATION & FINANCING (NEW IN V3.3)
    # ----------------------------------------------------
    with tab_loan:
        st.markdown("#### 💳 Equipment Loan Amortization & Financing Modeler")
        col_l1, col_l2 = st.columns(2)
        with col_l1:
            loan_amount = st.number_input("Equipment Loan Principal ($)", 10000, 1000000, 80000, 10000)
            loan_rate = st.slider("Annual Loan Interest Rate (%)", 1.0, 18.0, 6.5, 0.5) / 100.0
            loan_terms = st.slider("Loan Term (Years)", 1, 10, 5, 1)
            corp_tax_rate = st.slider("Corporate Tax Rate (%)", 0.0, 40.0, 20.0, 5.0) / 100.0

        with col_l2:
            # Amortization calculation
            r = loan_rate
            n = loan_terms
            annual_payment = loan_amount * (r * (1 + r)**n) / ((1 + r)**n - 1) if r > 0 else loan_amount / n

            balance = loan_amount
            amort_rows = []
            for yr in range(1, n + 1):
                interest_payment = balance * r
                principal_payment = annual_payment - interest_payment
                balance -= principal_payment
                tax_shield = interest_payment * corp_tax_rate
                
                amort_rows.append({
                    "Year": yr,
                    "Payment": annual_payment,
                    "Principal": principal_payment,
                    "Interest": interest_payment,
                    "Interest Tax Shield": tax_shield,
                    "Ending Balance": max(0.0, balance)
                })

            df_amort = pd.DataFrame(amort_rows)
            st.metric("Annual Debt Service Payment", f"${annual_payment:,.2f} / yr")
            st.dataframe(df_amort.style.format({
                "Payment": "${:,.2f}", "Principal": "${:,.2f}", "Interest": "${:,.2f}",
                "Interest Tax Shield": "${:,.2f}", "Ending Balance": "${:,.2f}"
            }), use_container_width=True, hide_index=True)

    _render_post_module_layers("Engineering Economics & Finance")
    _shoir_module_stop()

# ==============================================================================
# SHOIR-IE: ELITE DIGITAL TWIN, DES & MES CONTROL TOWER (V3.8 - FULL CRUD)
# ==============================================================================
if selected_module in ["Digital Twin & Discrete-Event Simulation", "Digital Twin & DES"]:
    
    import streamlit as st
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import numpy as np
    import uuid
    import datetime

    # 1. Initialize Dynamic Session States
    if "dt_workstations" not in st.session_state:
        st.session_state.dt_workstations = [
            {"id": "WS-01", "name": "CNC Milling Center A", "type": "Machining", "status": "Running", "x": 15, "y": 20},
            {"id": "WS-02", "name": "Automated Stamping Press", "type": "Fabrication", "status": "Idle", "x": 45, "y": 20},
            {"id": "WS-03", "name": "Robotic Welding Cell", "type": "Assembly", "status": "Running", "x": 75, "y": 20},
            {"id": "WS-04", "name": "Quality Vision Inspection", "type": "Inspection", "status": "Maintenance", "x": 45, "y": 70},
        ]

    if "agv_fleet" not in st.session_state:
        st.session_state.agv_fleet = [
            {"agv_id": "AGV-01", "task": "Transporting Part #104", "battery": 88.0, "status": "Moving", "x": 30, "y": 20},
            {"agv_id": "AGV-02", "task": "Returning to Charging Dock", "battery": 24.5, "status": "Charging", "x": 60, "y": 70},
        ]

    from industrial_platform import _known_number
    # Normalize legacy AGV state so old browser sessions cannot crash when a
    # newer screen expects the canonical agv_id schema.
    _fleet = st.session_state.get("agv_fleet", [])
    _normalized = []
    _used = set()
    for _i, _item in enumerate(_fleet if isinstance(_fleet, list) else []):
        if not isinstance(_item, dict):
            continue
        _id = str(_item.get("agv_id") or _item.get("id") or _item.get("ID") or f"AGV-{_i+1:02d}").strip()
        if not _id or _id in _used:
            _id = f"AGV-{_i+1:02d}"
        _used.add(_id)
        # An unknown battery level stays unknown. It is never shown as full.
        try: _battery = max(0.0, min(100.0, float(_item.get("battery", _item.get("battery_pct")))))
        except (TypeError, ValueError): _battery = None
        if _battery is not None and _battery != _battery: _battery = None
        _place = [_known_number(_item.get(_axis)) for _axis in ("x", "y")]  # None when nobody entered it.
        _normalized.append({**_item,"agv_id":_id,"task":str(_item.get("task") or _item.get("mission") or "Unassigned"),"battery":_battery,"status":str(_item.get("status") or "Idle"),"x":_place[0],"y":_place[1]})
    st.session_state.agv_fleet = _normalized

    if "des_queues" not in st.session_state:
        st.session_state.des_queues = [
            {"queue_id": "Q-101", "station": "CNC Milling Center A", "arrival_rate": 12.0, "service_rate": 15.0, "capacity": 25},
            {"queue_id": "Q-102", "station": "Robotic Welding Cell", "arrival_rate": 10.0, "service_rate": 11.5, "capacity": 20},
        ]

    if "iot_sensors" not in st.session_state:
        st.session_state.iot_sensors = [
            {"sensor_id": "SNS-901", "name": "Spindle Vibration (CNC A)", "type": "Vibration (mm/s)", "reading": 2.45, "threshold": 4.5, "status": "Normal"},
            {"sensor_id": "SNS-902", "name": "Hydraulic Pressure (Press)", "type": "Pressure (Bar)", "reading": 182.1, "threshold": 210.0, "status": "Normal"},
            {"sensor_id": "SNS-903", "name": "Thermal Core (Welding Cell)", "type": "Temperature (°C)", "reading": 78.4, "threshold": 85.0, "status": "Warning"},
        ]

    if "kanban_buffers" not in st.session_state:
        st.session_state.kanban_buffers = [
            {"buffer_id": "BUF-01", "from_ws": "CNC Milling Center A", "to_ws": "Automated Stamping Press", "current_wip": 18, "max_capacity": 20, "state": "Near Capacity"},
            {"buffer_id": "BUF-02", "from_ws": "Automated Stamping Press", "to_ws": "Robotic Welding Cell", "current_wip": 4, "max_capacity": 25, "state": "Starved"},
        ]

    if "reliability_data" not in st.session_state:
        st.session_state.reliability_data = [
            {"machine_id": "WS-01", "mtbf_hrs": 350.0, "mttr_hrs": 2.5, "availability_pct": 99.29, "failure_risk": "Low"},
            {"machine_id": "WS-02", "mtbf_hrs": 120.0, "mttr_hrs": 4.0, "availability_pct": 96.8, "failure_risk": "Moderate"},
            {"machine_id": "WS-03", "mtbf_hrs": 85.0, "mttr_hrs": 6.0, "availability_pct": 93.4, "failure_risk": "High"},
        ]

    if "event_logs" not in st.session_state:
        st.session_state.event_logs = []  # Only what is done here is listed.

    # 2. Glassmorphism Header Banner
    st.markdown("""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #312e81 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(56, 189, 248, 0.25); color: #38bdf8; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Tier 3: Advanced Digital Twin & MES Operations</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">🌐 Digital Twin, DES & MES Control Tower (V3.8)</h1>
                <p style="margin:0; color: #9ca3af; font-size: 13px;">Factory Floor &bull; AGV Fleet &bull; DES Queues &bull; IoT Hub &bull; Kanban Buffers &bull; MTBF Reliability &bull; Full CRUD ID Management</p>
            </div>
            <div style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); padding: 8px 16px; border-radius: 30px; color: #34d399; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #34d399; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #34d399;"></span> Starts with sample data, no live MES feed
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 3. Multi-Tab Navigation Architecture (6 Elite Tabs)
    tab_floor, tab_des, tab_iot, tab_kanban, tab_rel, tab_logs = st.tabs([
        "🏭 Factory Floor & AGVs", 
        "⚙️ DES Queues", 
        "📡 IoT Telemetry",
        "📦 Kanban WIP & Buffers",
        "🛠️ Reliability & MTBF",
        "📜 Audit Event Stream"
    ])

    # ----------------------------------------------------
    # TAB 1: INTERACTIVE FACTORY FLOOR & AGV TRACKER
    # ----------------------------------------------------
    with tab_floor:
        st.markdown("#### 🏭 Interactive SVG Factory Floor & AGV Fleet Canvas")
        col_f1, col_f2 = st.columns([1, 2])

        with col_f1:
            st.markdown("##### ➕ Add Workstation Slot")
            with st.form("add_ws_form"):
                ws_name = st.text_input("Workstation Name", value="Laser Cutter B")
                ws_type = st.selectbox("Operation Category", ["Machining", "Fabrication", "Assembly", "Inspection", "Packaging"])
                ws_status = st.selectbox("Operational Status", ["Running", "Idle", "Maintenance"])
                pos_x = st.slider("X Position (%)", 5, 90, 30)
                pos_y = st.slider("Y Position (%)", 5, 90, 50)

                if st.form_submit_button("📥 Deploy Workstation", use_container_width=True):
                    new_id = f"WS-{str(uuid.uuid4())[:4].upper()}"
                    st.session_state.dt_workstations.append({
                        "id": new_id, "name": ws_name, "type": ws_type, "status": ws_status, "x": pos_x, "y": pos_y
                    })
                    st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Factory Floor", "message": f"Deployed new workstation {new_id} ({ws_name})."})
                    st.rerun()

            if st.session_state.dt_workstations:
                with st.form("del_ws_form"):
                    ws_to_del = st.selectbox("🗑️ Remove Workstation by ID", [w["id"] for w in st.session_state.dt_workstations])
                    if st.form_submit_button("Delete Workstation", use_container_width=True):
                        st.session_state.dt_workstations = [w for w in st.session_state.dt_workstations if w["id"] != ws_to_del]
                        st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Factory Floor", "message": f"Removed workstation {ws_to_del}."})
                        st.rerun()

            st.markdown("##### 🤖 Register New AGV Unit")
            with st.form("add_agv_form"):
                agv_name = st.text_input("AGV Identifier", value="AGV-03")
                agv_task = st.text_input("Current Mission", value="Staging Raw Materials")
                agv_batt = st.slider("Battery Level (%)", 10.0, 100.0, 95.0, 5.0)
                agv_x = st.slider("X Position (%)", 5, 90, 50, key="agv_new_x")
                agv_y = st.slider("Y Position (%)", 5, 90, 45, key="agv_new_y")
                if st.form_submit_button("📥 Dispatch AGV", use_container_width=True):
                    st.session_state.agv_fleet.append({"agv_id": agv_name, "task": agv_task, "battery": float(agv_batt), "status": "Active", "x": agv_x, "y": agv_y})
                    st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "AGV Fleet", "message": f"Dispatched {agv_name} for mission: {agv_task}."})
                    st.rerun()

            if st.session_state.agv_fleet:
                with st.form("del_agv_form"):
                    agv_to_del = st.selectbox("🗑️ Remove AGV by ID", [a["agv_id"] for a in st.session_state.agv_fleet])
                    if st.form_submit_button("Delete AGV Unit", use_container_width=True):
                        st.session_state.agv_fleet = [a for a in st.session_state.agv_fleet if a["agv_id"] != agv_to_del]
                        st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "AGV Fleet", "message": f"Removed AGV {agv_to_del}."})
                        st.rerun()

        with col_f2:
            st.markdown("##### 🖥️ Plant Floor & AGV Layout")
            st.caption("Drawn from the workstations and AGVs entered on this page. It is not a live view of a plant.")
            svg_content = f"""
            <svg width="100%" height="340" style="background: #090d16; border-radius: 12px; border: 1px solid rgba(255,255,255,0.1);">
                <defs>
                    <pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse">
                        <path d="M 30 0 L 0 0 0 30" fill="none" stroke="rgba(255,255,255,0.03)" stroke-width="1"/>
                    </pattern>
                </defs>
                <rect width="100%" height="100%" fill="url(#grid)" />
            """
            for ws in st.session_state.dt_workstations:
                color = "#34d399" if ws["status"] == "Running" else ("#f59e0b" if ws["status"] == "Idle" else "#f43f5e")
                svg_content += f"""
                <g transform="translate({ws['x']*6.5}, {ws['y']*2.8})">
                    <rect x="0" y="0" width="125" height="50" rx="6" fill="#1e293b" stroke="{color}" stroke-width="2"/>
                    <circle cx="12" cy="12" r="5" fill="{color}"/>
                    <text x="24" y="15" fill="#ffffff" font-family="sans-serif" font-size="10" font-weight="bold">{html.escape(str(ws['id']))}</text>
                    <text x="10" y="32" fill="#94a3b8" font-family="sans-serif" font-size="8">{html.escape(str(ws['name'])[:16])}</text>
                    <text x="10" y="42" fill="{color}" font-family="sans-serif" font-size="7" font-weight="600">{html.escape(str(ws['status']).upper())}</text>
                </g>
                """
            unplaced_agvs = [str(agv["agv_id"]) for agv in st.session_state.agv_fleet if agv["x"] is None or agv["y"] is None]
            if unplaced_agvs:
                st.caption(f"Not drawn, because no position is entered: {', '.join(unplaced_agvs)}.")
            for agv in st.session_state.agv_fleet:
                if agv["x"] is None or agv["y"] is None:
                    continue
                svg_content += f"""
                <g transform="translate({agv['x']*6.5}, {agv['y']*2.8})">
                    <rect x="0" y="0" width="95" height="36" rx="18" fill="#38bdf8" stroke="#ffffff" stroke-width="1.5"/>
                    <circle cx="12" cy="18" r="4" fill="#0f172a"/>
                    <text x="22" y="16" fill="#0f172a" font-family="sans-serif" font-size="9" font-weight="bold">{html.escape(str(agv['agv_id']))}</text>
                    <text x="22" y="27" fill="#0f172a" font-family="sans-serif" font-size="7">{"Battery not known" if agv['battery'] is None else f"{int(agv['battery'])}% Batt"}</text>
                </g>
                """
            svg_content += "</svg>"
            st.markdown(svg_content, unsafe_allow_html=True)
            df_agv = pd.DataFrame(st.session_state.agv_fleet)
            st.dataframe(df_agv.rename(columns={"agv_id": "AGV Unit", "task": "Current Mission", "battery": "Battery (%)", "status": "Status"}), use_container_width=True, hide_index=True)

    # ----------------------------------------------------
    # TAB 2: DISCRETE-EVENT SIMULATION (DES) ENGINE
    # ----------------------------------------------------
    with tab_des:
        st.markdown("#### ⚙️ Queue Analysis and Discrete-Event Simulation")
        st.caption("Each station is treated as one server with random (Poisson) arrivals, exponential service times and unlimited waiting space. The buffer capacity is recorded but is not part of this model.")
        col_d1, col_d2 = st.columns([1, 2])
        with col_d1:
            with st.form("add_queue_form"):
                q_id = f"Q-{str(uuid.uuid4())[:4].upper()}"
                q_station = st.text_input("Queue / Station Name", value="Assembly Line Staging")
                arr_rate = st.number_input("Arrival Rate ($\\lambda$ parts/hr)", 1.0, 50.0, 14.0, 0.5)
                srv_rate = st.number_input("Service Rate ($\\mu$ parts/hr)", 1.0, 60.0, 18.0, 0.5)
                q_cap = st.number_input("Max Queue Buffer Capacity", 5, 100, 30)

                if st.form_submit_button("📥 Add Queue Slot", use_container_width=True):
                    st.session_state.des_queues.append({
                        "queue_id": q_id, "station": q_station, "arrival_rate": float(arr_rate),
                        "service_rate": float(srv_rate), "capacity": int(q_cap)
                    })
                    st.rerun()

            if st.session_state.des_queues:
                with st.form("del_queue_form"):
                    q_to_del = st.selectbox("🗑️ Remove Queue by ID", [q["queue_id"] for q in st.session_state.des_queues])
                    if st.form_submit_button("Delete Queue Slot", use_container_width=True):
                        st.session_state.des_queues = [q for q in st.session_state.des_queues if q["queue_id"] != q_to_del]
                        st.rerun()

        with col_d2:
            df_q = pd.DataFrame(st.session_state.des_queues)
            if not df_q.empty:
                queue_rows, unstable = [], []
                for q in st.session_state.des_queues:
                    try:
                        steady = analyze_mm1_queue(q["arrival_rate"], q["service_rate"], time_unit="hours")
                        waiting, minutes = steady["mean_customers_waiting"], steady["mean_waiting_time_in_queue"] * 60
                    except ValueError:
                        waiting, minutes = None, None
                        unstable.append(str(q["station"]))
                    queue_rows.append({"Mean Parts Waiting": waiting, "Mean Wait (min)": minutes})
                df_q["Utilization (%)"] = (df_q["arrival_rate"] / df_q["service_rate"]) * 100
                df_q = pd.concat([df_q.reset_index(drop=True), pd.DataFrame(queue_rows).astype(float)], axis=1)
                st.dataframe(df_q.rename(columns={"queue_id": "ID", "station": "Workstation", "arrival_rate": "Arrivals per hour", "service_rate": "Service per hour", "capacity": "Buffer Capacity"}).round(2), use_container_width=True, hide_index=True)
                if unstable:
                    st.error(f"No steady state for {', '.join(unstable)}: parts arrive at least as fast as they are served, so the queue keeps growing.")

                des_choice = st.selectbox("Queue to simulate", df_q["queue_id"].tolist(), key="des_queue_to_simulate")
                if st.button("Run discrete-event simulation", key="run_des_queue_btn"):
                    q = next(item for item in st.session_state.des_queues if item["queue_id"] == des_choice)
                    des_run = simulate_mm1_discrete_event(q["arrival_rate"], q["service_rate"], jobs=2000, replications=10, seed=42, time_unit="hours")
                    st.session_state.des_simulation_result = {"queue": f"{des_choice}, {q['station']}", "summary": des_run["metric_summary"], "note": des_run["warning"]}
                if "des_simulation_result" in st.session_state:
                    des_shown = st.session_state.des_simulation_result
                    st.markdown(f"**Simulated result for {des_shown['queue']}** (10 runs of 2,000 parts, seed 42)")
                    st.dataframe(des_shown["summary"].round(3), use_container_width=True, hide_index=True)
                    st.caption(des_shown["note"])
                fig_des = px.bar(df_q, x="station", y=["Utilization (%)"], title="Workstation Server Utilization (%)")
                fig_des.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=260)
                st.plotly_chart(fig_des, use_container_width=True)

    # ----------------------------------------------------
    # TAB 3: IOT TELEMETRY WEBHOOK HUB
    # ----------------------------------------------------
    with tab_iot:
        st.markdown("#### 📡 IoT & Telemetry Webhook Ingestion Hub")
        col_i1, col_i2 = st.columns([1, 2])
        with col_i1:
            with st.form("add_sensor_form"):
                s_name = st.text_input("Sensor Asset Name", value="Conveyor Motor RPM")
                s_type = st.selectbox("Telemetry Metric", ["Vibration (mm/s)", "Pressure (Bar)", "Temperature (°C)", "Speed (RPM)"])
                s_val = st.number_input("Reading", 0.0, 5000.0, 1450.0, 10.0)
                s_thresh = st.number_input("Alarm Threshold", 0.0, 5000.0, 1800.0, 10.0)

                if st.form_submit_button("📥 Register IoT Sensor", use_container_width=True):
                    new_sid = f"SNS-{str(uuid.uuid4())[:4].upper()}"
                    status_lbl = "Normal" if s_val < s_thresh else "Warning"
                    st.session_state.iot_sensors.append({"sensor_id": new_sid, "name": s_name, "type": s_type, "reading": float(s_val), "threshold": float(s_thresh), "status": status_lbl})
                    st.rerun()

            if st.session_state.iot_sensors:
                with st.form("del_sensor_form"):
                    sns_to_del = st.selectbox("🗑️ Remove Sensor by ID", [s["sensor_id"] for s in st.session_state.iot_sensors])
                    if st.form_submit_button("Delete IoT Sensor", use_container_width=True):
                        st.session_state.iot_sensors = [s for s in st.session_state.iot_sensors if s["sensor_id"] != sns_to_del]
                        st.rerun()

        with col_i2:
            df_iot = pd.DataFrame(st.session_state.iot_sensors)
            if not df_iot.empty:
                st.caption("Readings typed in on this page. No sensor is connected.")
                if {"SNS-901", "SNS-902", "SNS-903"} & set(df_iot["sensor_id"].astype(str)):
                    st.caption("SNS-901 to SNS-903 are example readings that come with this screen, not data from your plant. Remove them or add your own.")
                st.dataframe(df_iot.rename(columns={"sensor_id": "ID", "name": "Sensor", "type": "Metric", "reading": "Reading", "status": "Status"}), use_container_width=True, hide_index=True)
                fig_iot = px.bar(df_iot, x="name", y="reading", color="status", color_discrete_map={"Normal": "#34d399", "Warning": "#f59e0b"}, title="Entered Readings by Sensor")
                fig_iot.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=280)
                st.plotly_chart(fig_iot, use_container_width=True)

        st.divider()
        render_realtime_monitoring_extension(module="Digital Twin & DES", series_hint=("name", "type"))  # Each sensor is checked against its own readings: "sensor_id" is new on every entry, so it is not used.

    # ----------------------------------------------------
    # TAB 4: KANBAN WIP & BUFFERS
    # ----------------------------------------------------
    with tab_kanban:
        st.markdown("#### 📦 Kanban WIP Buffer & Starvation / Blocking Engine")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #38bdf8; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Lean Production Buffers:</b> Tracks WIP inventory between successive workstations to monitor line balancing, upstream blockages, and downstream starvation risks.
        </div>
        """, unsafe_allow_html=True)

        k_col1, k_col2 = st.columns([1, 2])
        with k_col1:
            with st.form("add_kanban_form"):
                buf_name = st.text_input("Buffer Identifier", value="BUF-03")
                from_w = st.text_input("Upstream Station", value="Robotic Welding")
                to_w = st.text_input("Downstream Station", value="Inspection Cell")
                wip_qty = st.number_input("Current WIP Units", 0, 100, 12)
                max_cap = st.number_input("Max Buffer Capacity", 5, 150, 30)

                if st.form_submit_button("📥 Add Kanban Buffer", use_container_width=True):
                    util_ratio = wip_qty / max_cap
                    state_lbl = "Balanced" if 0.3 <= util_ratio <= 0.8 else ("Starved" if util_ratio < 0.3 else "Near Capacity")
                    st.session_state.kanban_buffers.append({
                        "buffer_id": buf_name, "from_ws": from_w, "to_ws": to_w,
                        "current_wip": int(wip_qty), "max_capacity": int(max_cap), "state": state_lbl
                    })
                    st.rerun()

            if st.session_state.kanban_buffers:
                with st.form("del_kanban_form"):
                    buf_to_del = st.selectbox("🗑️ Remove Buffer by ID", [b["buffer_id"] for b in st.session_state.kanban_buffers])
                    if st.form_submit_button("Delete Kanban Buffer", use_container_width=True):
                        st.session_state.kanban_buffers = [b for b in st.session_state.kanban_buffers if b["buffer_id"] != buf_to_del]
                        st.rerun()

        with k_col2:
            df_kb = pd.DataFrame(st.session_state.kanban_buffers)
            if not df_kb.empty:
                df_kb["Fill Rate (%)"] = (df_kb["current_wip"] / df_kb["max_capacity"]) * 100
                st.dataframe(df_kb.rename(columns={"buffer_id": "Buffer ID", "from_ws": "From", "to_ws": "To", "current_wip": "WIP", "max_capacity": "Capacity", "state": "Status"}), use_container_width=True, hide_index=True)
                fig_kb = px.bar(df_kb, x="buffer_id", y="Fill Rate (%)", color="state", color_discrete_map={"Balanced": "#34d399", "Starved": "#f43f5e", "Near Capacity": "#f59e0b"}, title="Kanban Buffer Fill Rates (%)")
                fig_kb.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=280)
                st.plotly_chart(fig_kb, use_container_width=True)

    # ----------------------------------------------------
    # TAB 5: RELIABILITY & MTBF ENGINE
    # ----------------------------------------------------
    with tab_rel:
        st.markdown("#### 🛠️ Machine Reliability, MTBF & Availability Modeler")
        st.markdown("""
        <div style="background: rgba(31, 41, 55, 0.5); padding: 12px; border-radius: 8px; border-left: 3px solid #f59e0b; font-size: 12px; color: #d1d5db; margin-bottom: 16px;">
            <b>Reliability Engineering:</b> Calculates system availability based on Mean Time Between Failures (MTBF) and Mean Time To Repair (MTTR).
        </div>
        """, unsafe_allow_html=True)

        r_col1, r_col2 = st.columns([1, 2])
        with r_col1:
            with st.form("add_rel_form"):
                m_id = st.text_input("Machine ID", value="WS-04")
                mtbf_val = st.number_input("MTBF (Hours)", 10.0, 2000.0, 200.0, 10.0)
                mttr_val = st.number_input("MTTR (Hours)", 0.5, 48.0, 3.0, 0.5)

                if st.form_submit_button("📥 Calculate & Add Asset", use_container_width=True):
                    avail = (mtbf_val / (mtbf_val + mttr_val)) * 100.0
                    risk = "Low" if avail >= 98.0 else ("Moderate" if avail >= 95.0 else "High")
                    st.session_state.reliability_data.append({
                        "machine_id": m_id, "mtbf_hrs": float(mtbf_val), "mttr_hrs": float(mttr_val),
                        "availability_pct": round(avail, 2), "failure_risk": risk
                    })
                    st.rerun()

            if st.session_state.reliability_data:
                with st.form("del_rel_form"):
                    rel_to_del = st.selectbox("🗑️ Remove Asset by ID", [r["machine_id"] for r in st.session_state.reliability_data])
                    if st.form_submit_button("Delete Reliability Record", use_container_width=True):
                        st.session_state.reliability_data = [r for r in st.session_state.reliability_data if r["machine_id"] != rel_to_del]
                        st.rerun()

        with r_col2:
            df_rel = pd.DataFrame(st.session_state.reliability_data)
            if not df_rel.empty:
                st.dataframe(df_rel.rename(columns={"machine_id": "Asset ID", "mtbf_hrs": "MTBF (hrs)", "mttr_hrs": "MTTR (hrs)", "availability_pct": "Availability (%)", "failure_risk": "Risk Level"}), use_container_width=True, hide_index=True)
                fig_rel = px.bar(df_rel, x="machine_id", y="availability_pct", color="failure_risk", color_discrete_map={"Low": "#34d399", "Moderate": "#f59e0b", "High": "#f43f5e"}, title="Asset Availability (%) vs Failure Risk")
                fig_rel.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=280)
                st.plotly_chart(fig_rel, use_container_width=True)

    # ----------------------------------------------------
    # TAB 6: LIVE EVENT STREAM & AUDIT LOG
    # ----------------------------------------------------
    with tab_logs:
        st.markdown("#### 📜 Event Log")
        st.caption("Actions taken on this page in this session. It is not a feed from a plant and not a protected audit record.")
        df_logs = pd.DataFrame(st.session_state.event_logs, columns=["timestamp", "category", "message"])
        st.dataframe(df_logs.rename(columns={"timestamp": "Time", "category": "Module", "message": "Event Description"}), use_container_width=True, hide_index=True)

        if st.button("🗑️ Clear Event Log"):
            st.session_state.event_logs = []
            st.rerun()

    _render_post_module_layers("Digital Twin & Discrete-Event Simulation")
    _shoir_module_stop()

# ==============================================================================
# SHOIR-IE: GREEN IE, SUSTAINABILITY & CIRCULAR ECONOMY SUITE (V3.9)
# ==============================================================================
if selected_module in ["Green IE & Sustainability", "Sustainability & Circular Economy", "Green IE"]:
    
    import streamlit as st
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import uuid
    import datetime

    # 1. Initialize Sustainability Session States
    if "carbon_sources" not in st.session_state:
        st.session_state.carbon_sources = [
            {"source_id": "CARB-01", "facility": "Main Assembly Plant A", "scope_1_tco2": 145.2, "scope_2_tco2": 310.5, "scope_3_tco2": 89.0},
            {"source_id": "CARB-02", "facility": "CNC Machining Center B", "scope_1_tco2": 62.8, "scope_2_tco2": 184.0, "scope_3_tco2": 45.5},
            {"source_id": "CARB-03", "facility": "Stamping & Press Facility", "scope_1_tco2": 98.4, "scope_2_tco2": 215.2, "scope_3_tco2": 72.1},
        ]

    if "energy_units" not in st.session_state:
        st.session_state.energy_units = [
            {"unit_id": "ENG-101", "machine": "CNC Mill Matrix 01", "kwh_per_hr": 42.5, "iso_50001_compliant": "Compliant", "daily_load_factor": 0.82},
            {"unit_id": "ENG-102", "machine": "Hydraulic Stamping Press", "kwh_per_hr": 78.0, "iso_50001_compliant": "Review Required", "daily_load_factor": 0.91},
            {"unit_id": "ENG-103", "machine": "Laser Cutting Cell C", "kwh_per_hr": 55.2, "iso_50001_compliant": "Compliant", "daily_load_factor": 0.76},
        ]

    if "lca_materials" not in st.session_state:
        st.session_state.lca_materials = [
            {"mat_id": "LCA-501", "component": "Aluminum Chassis 6061", "circularity_score": 85.0, "recycling_rate": 92.0, "eol_impact": "Low"},
            {"mat_id": "LCA-502", "component": "Injection Molded Polymer ABS", "circularity_score": 52.0, "recycling_rate": 40.0, "eol_impact": "Moderate"},
            {"mat_id": "LCA-503", "component": "Structural Steel Beam Q235", "circularity_score": 91.0, "recycling_rate": 95.0, "eol_impact": "Negligible"},
        ]

    if "event_logs" not in st.session_state:
        st.session_state.event_logs = []

    # 2. Glassmorphism Header Banner
    st.markdown("""
    <div style="background: linear-gradient(135deg, #064e3b 0%, #065f46 50%, #022c22 100%); padding: 30px; border-radius: 16px; color: white; margin-bottom: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.08);">
        <div style="display: flex; align-items: center; justify-content: space-between;">
            <div>
                <span style="background: rgba(52, 211, 153, 0.25); color: #34d399; padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase;">Tier 4: Green Industrial Engineering & ESG</span>
                <h1 style="margin:8px 0 4px 0; color: #ffffff; font-size: 26px; font-weight: 800; letter-spacing: -0.025em;">🌱 Sustainability: Carbon, Energy & Materials Register (V3.9)</h1>
                <p style="margin:0; color: #a7f3d0; font-size: 13px;">Emissions by scope &bull; Energy use per machine &bull; Material circularity &bull; Add and remove your own rows</p>
            </div>
            <div style="background: rgba(16, 185, 129, 0.2); border: 1px solid rgba(52, 211, 153, 0.4); padding: 8px 16px; border-radius: 30px; color: #6ee7b7; font-weight: 600; font-size: 12px; display: flex; align-items: center; gap: 6px;">
                <span style="width: 8px; height: 8px; background: #34d399; border-radius: 50%; display: inline-block; box-shadow: 0 0 8px #34d399;"></span> Starts with sample data
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 3. Multi-Tab Navigation Architecture
    st.caption(
        "This page keeps the values you type in and charts them. It does not work out emissions from activity data or emission factors, "
        "it does not assess ISO 50001, and it is not a life cycle assessment as ISO 14040 and ISO 14044 define one. "
        "The status words are your own labels."
    )
    tab_carbon, tab_energy, tab_lca = st.tabs([
        "🌍 Carbon Footprint (Scope 1-3)", 
        "⚡ Energy Use", 
        "♻️ Material Circularity"
    ])

    # ----------------------------------------------------
    # TAB 1: CARBON FOOTPRINT CALCULATOR (SCOPE 1, 2, 3)
    # ----------------------------------------------------
    with tab_carbon:
        st.markdown("#### 🌍 Greenhouse Gas (GHG) Emissions by Scope")
        col_c1, col_c2 = st.columns([1, 2])

        with col_c1:
            st.markdown("##### ➕ Register / Add Emission Source")
            with st.form("add_carbon_form"):
                fac_name = st.text_input("Facility / Production Line", value="Assembly Line C")
                s1 = st.number_input("Scope 1 Direct (tCO2e)", 0.0, 1000.0, 75.0, 5.0)
                s2 = st.number_input("Scope 2 Indirect Energy (tCO2e)", 0.0, 2000.0, 160.0, 5.0)
                s3 = st.number_input("Scope 3 Value Chain (tCO2e)", 0.0, 2000.0, 50.0, 5.0)

                if st.form_submit_button("📥 Add Carbon Audit Record", use_container_width=True):
                    new_cid = f"CARB-{str(uuid.uuid4())[:4].upper()}"
                    st.session_state.carbon_sources.append({
                        "source_id": new_cid, "facility": fac_name, "scope_1_tco2": float(s1), "scope_2_tco2": float(s2), "scope_3_tco2": float(s3)
                    })
                    st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Green IE", "message": f"Added carbon emission record for {fac_name} ({new_cid})."})
                    st.rerun()

            if st.session_state.carbon_sources:
                with st.form("del_carbon_form"):
                    carb_to_del = st.selectbox("🗑️ Remove Record by ID", [c["source_id"] for c in st.session_state.carbon_sources])
                    if st.form_submit_button("Delete Emission Source", use_container_width=True):
                        st.session_state.carbon_sources = [c for c in st.session_state.carbon_sources if c["source_id"] != carb_to_del]
                        st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Green IE", "message": f"Removed carbon record {carb_to_del}."})
                        st.rerun()

        with col_c2:
            df_carb = pd.DataFrame(st.session_state.carbon_sources)
            if not df_carb.empty:
                df_carb["Total tCO2e"] = df_carb["scope_1_tco2"] + df_carb["scope_2_tco2"] + df_carb["scope_3_tco2"]
                st.dataframe(df_carb.rename(columns={"source_id": "ID", "facility": "Facility / Line", "scope_1_tco2": "Scope 1", "scope_2_tco2": "Scope 2", "scope_3_tco2": "Scope 3"}), use_container_width=True, hide_index=True)
                
                # Plotly stacked bar chart
                fig_carb = px.bar(df_carb, x="facility", y=["scope_1_tco2", "scope_2_tco2", "scope_3_tco2"], 
                                  title="Carbon Emissions Breakdown by Scope (tCO2e)",
                                  color_discrete_map={"scope_1_tco2": "#f43f5e", "scope_2_tco2": "#f59e0b", "scope_3_tco2": "#38bdf8"})
                fig_carb.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=290, legend_title="GHG Scopes")
                st.plotly_chart(fig_carb, use_container_width=True)

    # ----------------------------------------------------
    # TAB 2: ENERGY MANAGEMENT & ISO 50001 TRACKER
    # ----------------------------------------------------
    with tab_energy:
        st.markdown("#### ⚡ Energy Use per Machine")
        col_e1, col_e2 = st.columns([1, 2])

        with col_e1:
            st.markdown("##### ➕ Add Machine Energy Unit")
            with st.form("add_energy_form"):
                mach_name = st.text_input("Machine / Asset Unit", value="Hydraulic Extruder B")
                kwh_rate = st.number_input("Power Consumption (kWh / hr)", 1.0, 500.0, 64.5, 1.0)
                iso_status = st.selectbox("Your Review Status", ["Compliant", "Review Required", "Non-Compliant"], help="Your own label for tracking. The page does not check any standard.")
                load_factor = st.slider("Daily Load Factor", 0.1, 1.0, 0.85, 0.05)

                if st.form_submit_button("📥 Register Energy Profile", use_container_width=True):
                    new_eid = f"ENG-{str(uuid.uuid4())[:4].upper()}"
                    st.session_state.energy_units.append({
                        "unit_id": new_eid, "machine": mach_name, "kwh_per_hr": float(kwh_rate),
                        "iso_50001_compliant": iso_status, "daily_load_factor": float(load_factor)
                    })
                    st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Energy Management", "message": f"Added energy profile for {mach_name} ({new_eid})."})
                    st.rerun()

            if st.session_state.energy_units:
                with st.form("del_energy_form"):
                    eng_to_del = st.selectbox("🗑️ Remove Unit by ID", [e["unit_id"] for e in st.session_state.energy_units])
                    if st.form_submit_button("Delete Energy Unit", use_container_width=True):
                        st.session_state.energy_units = [e for e in st.session_state.energy_units if e["unit_id"] != eng_to_del]
                        st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Energy Management", "message": f"Removed energy unit {eng_to_del}."})
                        st.rerun()

        with col_e2:
            df_eng = pd.DataFrame(st.session_state.energy_units)
            if not df_eng.empty:
                df_eng["Daily kWh (24h)"] = df_eng["kwh_per_hr"] * 24 * df_eng["daily_load_factor"]
                st.dataframe(df_eng.rename(columns={"unit_id": "ID", "machine": "Machine Unit", "kwh_per_hr": "kWh/hr", "iso_50001_compliant": "Review Status", "daily_load_factor": "Load Factor"}), use_container_width=True, hide_index=True)
                
                fig_eng = px.bar(df_eng, x="machine", y="Daily kWh (24h)", color="iso_50001_compliant",
                                 color_discrete_map={"Compliant": "#34d399", "Review Required": "#f59e0b", "Non-Compliant": "#f43f5e"},
                                 title="Daily Energy Use (kWh) = kWh per hour x 24 x load factor, by your review status")
                fig_eng.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=290)
                st.plotly_chart(fig_eng, use_container_width=True)

    # ----------------------------------------------------
    # TAB 3: LIFE CYCLE ASSESSMENT (LCA) TOOL
    # ----------------------------------------------------
    with tab_lca:
        st.markdown("#### ♻️ Material Circularity Register")
        col_l1, col_l2 = st.columns([1, 2])

        with col_l1:
            st.markdown("##### ➕ Add Material / Component")
            with st.form("add_lca_form"):
                comp_name = st.text_input("Material / Component Name", value="Recycled Polymer Blend")
                circ_score = st.slider("Material Circularity Score (%)", 0.0, 100.0, 78.0, 1.0)
                rec_rate = st.slider("Recycling Rate (%)", 0.0, 100.0, 88.0, 1.0)
                eol_impact = st.selectbox("End-of-Life Environmental Impact", ["Negligible", "Low", "Moderate", "High"])

                if st.form_submit_button("📥 Register Component", use_container_width=True):
                    new_lid = f"LCA-{str(uuid.uuid4())[:4].upper()}"
                    st.session_state.lca_materials.append({
                        "mat_id": new_lid, "component": comp_name, "circularity_score": float(circ_score),
                        "recycling_rate": float(rec_rate), "eol_impact": eol_impact
                    })
                    st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Materials", "message": f"Added material record for {comp_name} ({new_lid})."})
                    st.rerun()

            if st.session_state.lca_materials:
                with st.form("del_lca_form"):
                    lca_to_del = st.selectbox("🗑️ Remove Component by ID", [l["mat_id"] for l in st.session_state.lca_materials])
                    if st.form_submit_button("Delete Component", use_container_width=True):
                        st.session_state.lca_materials = [l for l in st.session_state.lca_materials if l["mat_id"] != lca_to_del]
                        st.session_state.event_logs.insert(0, {"timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "category": "Materials", "message": f"Removed material record {lca_to_del}."})
                        st.rerun()

        with col_l2:
            df_lca = pd.DataFrame(st.session_state.lca_materials)
            if not df_lca.empty:
                st.dataframe(df_lca.rename(columns={"mat_id": "ID", "component": "Component", "circularity_score": "Circularity (%)", "recycling_rate": "Recycling (%)", "eol_impact": "EoL Impact"}), use_container_width=True, hide_index=True)
                
                fig_lca = px.scatter(df_lca, x="circularity_score", y="recycling_rate", size="circularity_score", color="eol_impact",
                                     hover_name="component", text="component",
                                     color_discrete_map={"Negligible": "#34d399", "Low": "#38bdf8", "Moderate": "#f59e0b", "High": "#f43f5e"},
                                     title="Circularity Score vs Recycling Rate (%) Matrix")
                fig_lca.update_traces(textposition='top center')
                fig_lca.update_layout(plot_bgcolor="#0b0f19", paper_bgcolor="#0b0f19", font=dict(color="#f3f4f6"), height=290)
                st.plotly_chart(fig_lca, use_container_width=True)

    _render_post_module_layers("Green IE & Sustainability")
    _shoir_module_stop()

# ==============================================================================
# SHOIR-IE: ENTERPRISE INTEGRATION & COLLABORATION
# ==============================================================================
if selected_module in ["Enterprise Integration & Collaboration", "Enterprise Integration", "Collaboration Suite"]:
    from shoir_enterprise_integration import render_enterprise_integration
    try:
        render_enterprise_integration(
            str(st.session_state.get("user_tier", "Starter Tier")),
            str(st.session_state.get("current_user", "unknown")),
        )
    except Exception as exc:
        st.error("Enterprise Integration & Collaboration encountered a recoverable rendering issue.")
        with st.expander("Enterprise Integration diagnostic", expanded=False):
            st.code(failure_text("Enterprise Integration", exc))
    _shoir_module_stop()

def render_data_editor(df, key_name):
    if hasattr(st, "data_editor"):
        return st.data_editor(df, num_rows="dynamic", use_container_width=True, key=key_name)
    elif hasattr(st, "experimental_data_editor"):
        return st.experimental_data_editor(df, num_rows="dynamic", use_container_width=True, key=key_name)
    else:
        return st.dataframe(df, use_container_width=True)

# =====================================================================
# SOLVER & SIMULATION HELPER FUNCTIONS
# =====================================================================
@st.cache_data
def cached_milp_plan(customers_tuple, warehouses_tuple, w_cost, w_carbon, cost_per_unit_km=1.25, kg_per_unit_km=0.22):
    """Cached by the full input data, so one customer can only ever get a result for identical inputs."""
    return calc.solve_warehouse_plan(
        [dict(c) for c in customers_tuple], [dict(w) for w in warehouses_tuple], w_cost, w_carbon,
        cost_per_unit_km=cost_per_unit_km, kg_co2e_per_unit_km=kg_per_unit_km,
    )


def solve_network_for_copilot(customers_tuple, warehouses_tuple, w_cost, w_carbon):
    """(status, cost, kg CO2e, rows) for the Copilot. Raises when there is no plan, so no zero cost is reported."""
    plan = cached_milp_plan(customers_tuple, warehouses_tuple, w_cost, w_carbon)
    if plan["total_cost"] is None:
        raise ValueError(NO_NETWORK_PLAN[plan["status"]])
    return plan["status"], plan["total_cost"], plan["total_carbon_kg"], plan["rows"]


NO_NETWORK_PLAN = {
    "Infeasible": "No plan exists: the warehouses cannot hold the demand when each customer is served by one warehouse. Raise capacity, lower demand or add a warehouse.",
    "Not solved": "The solver found no plan within its time limit. Reduce the number of customers or warehouses.",
}


def validate_network_inputs(customers, warehouses):
    for rows, label, name_key, fields in (
        (customers, "Customer", "Customer", ("Demand", "lat", "lon")),
        (warehouses, "Warehouse", "name", ("capacity", "fixed_cost", "lat", "lon")),
    ):
        for row in rows:
            missing = [field for field in fields if pd.isna(pd.to_numeric(row.get(field), errors="coerce"))]
            if missing:
                return False, f"{label} {row.get(name_key) or '(no name)'} needs a number for: {', '.join(missing)}"
    for cust in customers:
        if not (-90 <= cust['lat'] <= 90) or not (-180 <= cust['lon'] <= 180):
            return False, f"Invalid coordinates for customer: {cust['Customer']}"
        if cust['Demand'] < 0:
            return False, f"Negative demand detected for customer: {cust['Customer']}"
            
    for wh in warehouses:
        if not (-90 <= wh['lat'] <= 90) or not (-180 <= wh['lon'] <= 180):
            return False, f"Invalid coordinates for warehouse: {wh['name']}"
        if wh['capacity'] <= 0:
            return False, f"Warehouse capacity must be greater than zero for: {wh['name']}"
            
    return True, "Validation passed"

# =====================================================================
# MAIN ROUTING & DISPLAY LOGIC
# =====================================================================
current_view = st.session_state.selected_nav
mod = ""  # No specialist module runs behind the account page.

if current_view == "Edit Account":
    st.header("👤 Profile Setup & Edit Account")
    st.markdown("Update your professional profile details, GitHub repository link, LinkedIn profile, and About Me section.")
    
    with st.form("edit_profile_form"):
        new_linkedin = st.text_input("LinkedIn Profile URL", value=st.session_state.get("user_linkedin", ""))
        new_github = st.text_input("GitHub Profile URL", value=st.session_state.get("user_github", ""))
        new_about = st.text_area("About Me", value=st.session_state.get("user_about", ""))
        
        submitted_profile = st.form_submit_button("Save Profile Updates")
        if submitted_profile:
            st.session_state.user_linkedin = new_linkedin
            st.session_state.user_github = new_github
            st.session_state.user_about = new_about
            
            conn = sqlite3.connect("enterprise_full_workspace.db")
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE enterprise_users 
                SET linkedin = ?, github = ?, about_me = ? 
                WHERE username = ?
            """, (new_linkedin, new_github, new_about, st.session_state.current_user))
            conn.commit()
            conn.close()
            
            log_audit(st.session_state.current_user, "Updated User Profile")
            st.success("Profile successfully updated!")

    st.subheader("Password")
    with st.form("change_password_form", clear_on_submit=True):
        current_password = st.text_input("Current password", type="password", key="change_password_current")
        new_password = st.text_input("New password (8 to 128 characters)", type="password", key="change_password_new")
        repeated_password = st.text_input("New password again", type="password", key="change_password_repeat")
        change_password = st.form_submit_button("Change password")
    if change_password:
        if not 8 <= len(new_password) <= 128:
            st.error("The new password needs 8 to 128 characters. Nothing was changed.")
        elif new_password != repeated_password:
            st.error("The two new passwords are not the same. Nothing was changed.")
        else:
            try:
                changed = edge_change_password(
                    str(st.session_state.get("current_user", "")), str(st.session_state.get("remote_session_token", "")),
                    current_password, new_password,
                )
            except Exception as password_error:
                if "Unknown action" in str(password_error):
                    st.error("This version of the account service cannot change passwords yet. Contact the administrator. Nothing was changed.")
                elif getattr(password_error, "status", None) in (400, 403, 429):
                    st.error(f"{password_error} Nothing was changed.")
                else:
                    st.error("The account service did not confirm the change. Use the new password at your next sign-in; if it is refused, use the old one.")
            else:
                log_audit(st.session_state.current_user, "Changed password")
                st.success("Your password was changed." + (
                    " Other devices were signed out." if changed.get("other_sessions_ended")
                    else " Other devices could not be signed out. Change it again if someone else may have used your account."
                ))

    render_earlier_versions()
    render_data_export()
    render_data_import()

elif current_view == "Become an affiliate":
    st.header("🤝 Referral Program — Beta")
    st.markdown(
        "Share your referral code with colleagues who may genuinely benefit from testing Shoir-IE. "
        "Codes are used to attribute sign-ups and, after manual payment approval, track completed referrals."
    )
    st.warning(
        "Referral tracking is in beta. No discount, free month, commission, cash payment or other reward is currently offered or guaranteed. "
        "A reward may only be introduced through separate, current, published program terms."
    )

    _referral_counts = {"Pending": 0, "Qualified": 0, "Declined": 0}
    _referral_summary = None
    _referral_service_error = None
    if _durable_accounts_ready:
        try:
            _referral_summary = edge_referral_summary(
                str(st.session_state.get("current_user", "")),
                str(st.session_state.get("remote_session_token", "")),
            )
        except Exception as _referral_exc:
            _referral_service_error = type(_referral_exc).__name__
            st.error("The connected account service has not confirmed referral tracking is enabled in this deployment. Do not rely on referral attribution until the server migration and function update are deployed.")
            _fallback_code = str(st.session_state.get("user_affiliate", "") or "")
            if _fallback_code:
                st.code(_fallback_code, language="text")
            st.caption("No reward is active. This fallback code display is informational and may not be accepted by the connected registration service.")
    else:
        with sqlite3.connect("enterprise_full_workspace.db") as _ref_conn:
            _ref_conn.execute("INSERT OR IGNORE INTO enterprise_users (username) VALUES (?)", (st.session_state.current_user,))
            _code_row = _ref_conn.execute(
                "SELECT affiliate_code FROM enterprise_users WHERE LOWER(username)=LOWER(?)",
                (st.session_state.current_user,),
            ).fetchone()
            _local_code = str(_code_row[0] or "").strip() if _code_row else ""
            if not _local_code or _local_code.upper().startswith("AFF-"):
                _local_code = "SHR-" + os.urandom(6).hex().upper()
                _ref_conn.execute(
                    "UPDATE enterprise_users SET affiliate_code=? WHERE LOWER(username)=LOWER(?)",
                    (_local_code, st.session_state.current_user),
                )
            _counts = _ref_conn.execute(
                "SELECT status, COUNT(*) FROM affiliate_referrals WHERE LOWER(referrer)=LOWER(?) GROUP BY status",
                (st.session_state.current_user,),
            ).fetchall()
        _referral_counts.update({str(status): int(count) for status, count in _counts})
        _referral_summary = {"referral_code": _local_code}

    if _referral_summary:
        my_code = str(_referral_summary.get("referral_code") or "").strip()
        if my_code:
            st.session_state.user_affiliate = my_code
            st.subheader("Your referral code")
            st.code(my_code, language="text")
            st.caption("Share this code. The invited person enters it in the optional Referral code field during registration.")
        if _referral_service_error is None:
            _referral_counts["Pending"] = int(_referral_summary.get("pending_count", _referral_counts["Pending"]) or 0)
            _referral_counts["Qualified"] = int(_referral_summary.get("qualified_count", _referral_counts["Qualified"]) or 0)
            _referral_counts["Declined"] = int(_referral_summary.get("declined_count", _referral_counts["Declined"]) or 0)
            col_r1, col_r2, col_r3 = st.columns(3)
            col_r1.metric("Awaiting payment approval", _referral_counts["Pending"])
            col_r2.metric("Approved referrals", _referral_counts["Qualified"])
            col_r3.metric("Declined referrals", _referral_counts["Declined"])
    st.caption("Self-referrals, duplicate/fraudulent accounts, misleading claims and unsolicited spam are prohibited. Referral status is based on recorded attribution and manual account approval; it is not a promise of savings, revenue or a reward.")

elif current_view == "Feedback":
    st.header("💬 Feedback & Support")
    st.markdown(f"Write to **{SUPPORT_EMAIL}** with feedback, a feature request or a problem. The app does not keep or send messages itself.")
    feedback_text = st.text_area("Your message", key="shoir_shell_feedback", max_chars=1500, help="Leave out passwords and confidential customer data.")
    feedback_query = urlencode({
        "subject": "Shoir-IE feedback",
        "body": f"{feedback_text.strip()}\n\nPlan: {st.session_state.get('user_tier', '')}",
    }, quote_via=quote)
    st.link_button("Open in my email program", f"mailto:{SUPPORT_EMAIL}?{feedback_query}", type="primary", disabled=not feedback_text.strip())

else:
    # Dashboard / Modules View
    
    st.title("Enterprise Operations & Cognitive Logistics Suite")
    st.caption("Evidence-first mode · operational metrics, savings and performance claims are shown only when supported by connected data or recorded benchmark runs.")
    # SECURITY FIX: this line renders with unsafe_allow_html=True while
    # interpolating the username directly. Since registration now restricts
    # usernames to a safe character set (see is_valid_username), this is
    # closed at the source for every account created from here on - but
    # html.escape() is added here too as defense-in-depth for any account
    # that predates that restriction.
    st.markdown(f"Active User: **{html.escape(st.session_state.current_user)}** | Tier: <span class='blue-metric'>{html.escape(st.session_state.user_tier)}</span>", unsafe_allow_html=True)
    
    render_first_steps(allowed_modules)

    mod = selected_module
    
    if mod == "Subscriptions":
        st.header("💳 Subscriptions & Ticket Management")
        st.caption("Prices are in US dollars for 30 days. Each plan includes the one before it. The Research Pack is added to any plan.")
        for _plan_row in (list(TIER_BENEFITS)[:3], list(TIER_BENEFITS)[3:]):
            for _plan_column, _plan in zip(st.columns(3), _plan_row):
                with _plan_column.container(border=True):
                    st.markdown(f"### {_plan}")
                    st.markdown(f"**{TIER_BENEFITS[_plan]['price']}**")
                    st.markdown(TIER_BENEFITS[_plan]["pitch"])
                
    elif mod == "AI Copilot":
        if not tier_allows(tier_val, "Starter"):
            st.warning("🔒 AI Copilot is not included in this package.")
            _shoir_module_stop()
        st.header("🤖 Natural Language AI Copilot")
        st.caption("Upload a workbook, ask Copilot to clean or analyze it, apply Excel-style transformations, and download the improved workbook. Recommendations are grounded in the available modules and your current tier.")

        st.markdown("## 🧠 Engineering Copilot Orchestrator")
        st.caption("Give Shoir-IE an engineering goal. Copilot will inspect the selected module data, route the request, choose a compatible method, execute read-only analysis, generate evidence-backed visuals, compare scenarios when available, explain the result, and prepare an export.")

        available_modules = [str(m) for m in allowed_modules if str(m) != "AI Copilot"]
        o1, o2 = st.columns([1.6, 1], gap="large")
        with o1:
            workflow_prompt = st.text_area(
                "🎯 Engineering goal",
                placeholder="Example: Forecast SKU demand, show the uncertainty, and compare the current plan with the scenario in my data.",
                height=95,
                key="copilot_orchestrator_goal",
            )
        with o2:
            route_choices = ["🤖 Auto-route from goal"] + available_modules
            route_label = st.selectbox("🧭 Target module", route_choices, key="copilot_orchestrator_target")
            requested_module = None if route_label.startswith("🤖") else route_label

        candidate_module = requested_module or (available_modules[0] if available_modules else "")
        source_tables = discover_visual_tables(candidate_module) if candidate_module else []

        upload_override = st.file_uploader(
            "📤 Optional data override (Excel / CSV)",
            type=["xlsx", "xlsm", "xls", "csv", "tsv", "txt"],
            key="copilot_orchestrator_upload",
            help="Leave empty to let Copilot inspect the selected module's existing workspace data.",
        )

        source_df = pd.DataFrame()
        source_name = "No dataset"
        if upload_override is not None:
            try:
                imported_books = read_uploaded_workbook(upload_override.getvalue(), upload_override.name)
                imported_sheets = list(imported_books.keys())
                selected_import_sheet = st.selectbox("Imported sheet", imported_sheets, key="copilot_orchestrator_import_sheet")
                source_df = imported_books[selected_import_sheet].copy(deep=True)
                source_name = f"{upload_override.name} · {selected_import_sheet}"
            except Exception as exc:
                st.error(f"Copilot could not read the uploaded dataset: {plain_reason(exc)}")
        elif source_tables:
            source_labels = [label for label, _, _ in source_tables]
            selected_source = st.selectbox("📚 Workspace data source", source_labels, key="copilot_orchestrator_source")
            source_df = source_tables[source_labels.index(selected_source)][2].copy(deep=True)
            source_name = selected_source
        else:
            st.info("No existing table was found for this target module. Upload a dataset above to activate orchestration.")

        routed_module = candidate_module
        route_reason = "Manual module selection."
        if workflow_prompt and available_modules:
            routed_module, route_reason = recommend_module(workflow_prompt, available_modules, requested_module)
            if routed_module is None:
                st.info(route_reason)
            elif routed_module != candidate_module and requested_module is None:
                st.info(f"🤖 Auto-routing: **{routed_module}** · {route_reason}")
                routed_tables = discover_visual_tables(routed_module)
                if routed_tables and not upload_override:
                    source_labels = [label for label, _, _ in routed_tables]
                    routed_source = st.selectbox("Routed module data source", source_labels, key="copilot_orchestrator_routed_source")
                    source_df = routed_tables[source_labels.index(routed_source)][2].copy(deep=True)
                    source_name = routed_source

        if workflow_prompt and not source_df.empty:
            try:
                from shoir_enterprise_services import knowledge_context
                linked_knowledge = knowledge_context()
                linked_knowledge_count = len(st.session_state.get("knowledge_documents", []))
            except Exception:
                linked_knowledge = ""
                linked_knowledge_count = 0
            plan = build_workflow_plan(workflow_prompt, routed_module, source_df, linked_knowledge_count)
            st.markdown("### 🗺️ Proposed engineering workflow")
            st.caption(f"Source: **{source_name}** · Module: **{plan['module']}**")
            plan_df = pd.DataFrame([
                {"Step": item["step"], "Status": item["status"], "What Copilot will do": item["detail"]}
                for item in plan["steps"]
            ])
            st.dataframe(plan_df, use_container_width=True, hide_index=True)

            p1, p2, p3, p4 = st.columns(4)
            p1.metric("Rows inspected", f'{plan["inspection"]["rows"]:,}')
            p2.metric("Columns", f'{plan["inspection"]["columns"]:,}')
            p3.metric("Missing cells", f'{plan["inspection"]["missing_cells"]:,}')
            p4.metric("Selected method", plan["method"].get("method", "Profile"))

            approve = st.checkbox(
                "I approve this read-only workflow to execute against the selected dataset.",
                key="copilot_orchestrator_approval",
            )
            run_workflow = st.button(
                "🚀 Execute Engineering Workflow",
                type="primary",
                use_container_width=True,
                disabled=not approve,
                key="copilot_orchestrator_run_button",
            )

            if run_workflow:
                started_ns = time.perf_counter_ns()
                try:
                    with st.spinner("Copilot is executing the engineering workflow..."):
                        run = run_orchestration(
                            workflow_prompt,
                            routed_module,
                            source_df,
                            context={
                                "customers": st.session_state.get("customers_list", []),
                                "warehouses": st.session_state.get("warehouses_list", []),
                                "milp_solver": solve_network_for_copilot,
                                "validate_network_inputs": validate_network_inputs,
                                "knowledge_context": linked_knowledge,
                                "knowledge_documents": linked_knowledge_count,
                            },
                        )
                    run_id = run["run_id"]
                    remember_run(st.session_state, run)

                    evidence = {
                        "intent": run["intent"],
                        "method": run["method"],
                        "source": source_name,
                        "rows": run["inspection"].get("rows", 0),
                        "result_rows": len(run["result"]),
                        "analysis_type": run["analysis_meta"].get("type"),
                    }
                    not_run = {
                        "Compare scenarios": run["comparison"].empty,
                        "Generate graph": run.get("figure") is None,
                    }
                    for step in plan["steps"]:
                        log_copilot_action(
                            run["module"],
                            step["step"],
                            st.session_state.get("current_user", "unknown"),
                            requires_approval=False,
                            status="Not run" if not_run.get(step["step"]) else "Completed",
                            evidence=evidence,
                            run_id=run_id,
                        )
                    benchmark_duration(run["module"], started_ns, st.session_state.get("current_user", "unknown"), len(source_df), event="copilot_orchestration")
                    st.success(f"Workflow completed · **{run_id}**")
                except Exception as exc:
                    st.error(f"Copilot workflow stopped before it was finished: {plain_reason(exc)}")

        saved_run = st.session_state.get("copilot_orchestrator_run")
        if isinstance(saved_run, dict):
            st.markdown("---")
            st.markdown("## 📊 Engineering Decision Package")
            meta = saved_run.get("analysis_meta", {}) or {}
            rr1, rr2, rr3 = st.columns(3)
            rr1.metric("Workflow", saved_run.get("run_id", "—"))
            rr2.metric("Module", saved_run.get("module", "—"))
            rr3.metric("Analysis", str(meta.get("type", "analysis")).replace("_", " ").title())

            result_df = saved_run.get("result", pd.DataFrame())
            if isinstance(result_df, pd.DataFrame) and not result_df.empty:
                show_first(result_df, 500, use_container_width=True, hide_index=True)
            explanation = str(saved_run.get("explanation", ""))
            if explanation:
                st.markdown("### 🧩 Explanation")
                st.markdown(explanation)

            comparison = saved_run.get("comparison", pd.DataFrame())
            comparison_meta = saved_run.get("comparison_meta", {}) or {}
            if isinstance(comparison, pd.DataFrame) and not comparison.empty and comparison_meta.get("mode") != "unavailable":
                st.markdown("### 🔄 Scenario comparison")
                show_first(comparison, 500, use_container_width=True, hide_index=True)

            figure_json = st.session_state.get("copilot_orchestrator_figure_json")
            if isinstance(figure_json, str) and figure_json:
                try:
                    st.markdown("### 📈 Primary analysis graph")
                    orchestrator_fig = go.Figure(json.loads(figure_json))
                    st.plotly_chart(orchestrator_fig, use_container_width=True)
                except Exception:
                    st.info("The primary graph was generated but could not be reconstructed in this view.")

            visual_suite = saved_run.get("visual_suite") or []
            if visual_suite:
                st.markdown("### 📊 Engineering evidence graph suite")
                for idx, item in enumerate(visual_suite, 1):
                    try:
                        label, payload = item
                        fig = payload if isinstance(payload, go.Figure) else go.Figure(payload)
                        st.markdown(f"**{idx}. {label}**")
                        st.plotly_chart(fig, use_container_width=True)
                    except Exception:
                        continue

            manifest = saved_run.get("evidence_manifest") or {}
            if manifest:
                st.markdown("### 🔎 Evidence & reproducibility")
                em1, em2, em3, em4 = st.columns(4)
                em1.metric("Input rows", f"{int(manifest.get('data_rows', 0)):,}")
                em2.metric("Data hash", str(manifest.get("data_hash", ""))[:12] + "…" if manifest.get("data_hash") else "—")
                em3.metric("Figures", f"{len(manifest.get('figure_hashes', [])):,}")
                em4.metric("Knowledge docs", f"{int(manifest.get('knowledge_documents', 0)):,}")
                st.json({
                    "method": manifest.get("method"),
                    "analysis_type": manifest.get("analysis_type"),
                    "model_version": manifest.get("model_version"),
                    "assumptions": manifest.get("assumptions", {}),
                    "figure_hashes": manifest.get("figure_hashes", []),
                })

            st.markdown("### ✅ Decision governance")
            stage_key = "copilot_stage_decision_" + str(saved_run.get("run_id", "run"))
            approve_stage = st.checkbox(
                "I approve staging this completed Copilot run as a Proposed Decision Card.",
                key=stage_key + "_approval",
            )
            if st.button(
                "📝 Stage Proposed Decision Card",
                type="primary",
                use_container_width=True,
                disabled=not approve_stage,
                key=stage_key + "_button",
            ):
                try:
                    st.session_state["current_action_approved"] = True
                    decision_id = stage_copilot_decision(
                        saved_run,
                        st.session_state.get("current_user", "unknown"),
                        workspace=str(
                            st.session_state.get("shoir_workspace_name")
                            or st.session_state.get("workspace")
                            or st.session_state.get("active_workspace_name")
                            or "default"
                        ),
                    )
                    st.session_state["current_action_approved"] = False
                    st.session_state["copilot_staged_decision_id"] = decision_id
                    st.success(f"Decision Card staged · **{decision_id}**")
                except Exception as exc:
                    st.session_state["current_action_approved"] = False
                    st.error(f"Decision Card staging was blocked: {plain_reason(exc)}")
            if st.session_state.get("copilot_staged_decision_id"):
                st.info("Proposed decision: " + str(st.session_state["copilot_staged_decision_id"]) + " · approval/implementation remains governed by the Decision Center.")

            # Made when the button is clicked. The package holds plotly.js; kept in the session it would be saved with
            # the workspace and could push a customer's table out of it. The run and its graph are bound now (as the
            # evidence bundle of a module page does), so the click packages what this page shows and does not look up
            # a name when it is clicked.
            package_run, package_figure = dict(saved_run), st.session_state.get("copilot_orchestrator_figure_json")
            if isinstance(package_run.get("result"), pd.DataFrame):
                st.download_button(
                    "📦 Download Copilot Engineering Evidence Package",
                    data=partial(export_package_for_run, package_run, package_figure),
                    file_name=f"shoir_ie_copilot_{saved_run.get('run_id','workflow').lower()}.zip",
                    mime="application/zip",
                    type="primary",
                    use_container_width=True,
                    key="copilot_orchestrator_export_download",
                )

        st.markdown("---")
        with st.expander("💬 Conversational Copilot & Excel Cleaning (secondary)", expanded=False):
            cp1, cp2 = st.columns([2, 1], gap="large")
            with cp1:
                uploaded = st.file_uploader("📤 Upload Excel / CSV for Copilot", type=["xlsx", "csv"], key="copilot_workbook_upload")
                if uploaded is not None:
                    signature = hashlib.sha256(uploaded.getvalue()).hexdigest()
                    if st.session_state.get("copilot_workbook_signature") != signature:
                        try:
                            st.session_state.copilot_workbook = read_uploaded_workbook(uploaded.getvalue(), uploaded.name)
                            st.session_state.copilot_workbook_signature = signature
                            st.session_state.copilot_workbook_name = uploaded.name
                            st.session_state.copilot_workbook_original = {k:v.copy(deep=True) for k,v in st.session_state.copilot_workbook.items()}
                            st.session_state.copilot_clean_audit = []
                            st.success(f"Loaded {uploaded.name} with {len(st.session_state.copilot_workbook)} sheet(s).")
                        except Exception as exc:
                            st.error(f"Could not read the workbook: {exc}")
    
            workbook = st.session_state.get("copilot_workbook", {})
            if workbook:
                sheets=list(workbook.keys())
                selected_sheet=st.selectbox("Workbook sheet", sheets, key="copilot_sheet")
                df=workbook[selected_sheet]
                st.markdown("### 🧹 Excel Data Cleaning Studio")
                st.caption("These controls implement the 12 cleaning operations shown in your reference image.")
                fn_names=[x[0] for x in EXCEL_FUNCTIONS]
                function=st.selectbox("Choose an Excel cleaning function", fn_names, key="copilot_excel_function")
                all_cols=list(df.columns)
                cols=st.multiselect("Columns", all_cols, default=all_cols if function not in ("TEXTSPLIT","TEXTJOIN") else [], key="copilot_function_columns")
                c1,c2,c3=st.columns(3)
                with c1:
                    delimiter=st.text_input("Delimiter", value=",", key="copilot_delimiter")
                    find_text=st.text_input("Find", key="copilot_find")
                with c2:
                    replace_text=st.text_input("Replace with", key="copilot_replace")
                    split_col=st.selectbox("TEXTSPLIT column", all_cols, key="copilot_split_col") if all_cols else None
                with c3:
                    output_col=st.text_input("TEXTJOIN output column", value="Joined", key="copilot_output_col")
                    join_cols=st.multiselect("TEXTJOIN columns", all_cols, key="copilot_join_cols")
    
                a,b,d=st.columns(3)
                with a:
                    if st.button("✨ Auto Clean 12 checks", type="primary", use_container_width=True, key="copilot_auto_clean"):
                        cleaned,audit=clean_dataframe(df)
                        workbook[selected_sheet]=cleaned
                        st.session_state.copilot_clean_audit.extend(audit)
                        shoir_notices.success("Automatic cleaning completed.")
                        st.rerun()
                with b:
                    if st.button("▶ Apply Function", use_container_width=True, key="copilot_apply_function"):
                        try:
                            kwargs={"columns":cols}
                            if function=="TEXTSPLIT": kwargs.update(column=split_col,delimiter=delimiter)
                            elif function=="TEXTJOIN": kwargs.update(columns=join_cols,delimiter=delimiter,output_column=output_col)
                            elif function in ("SUBSTITUTE","FIND & REPLACE"):
                                kwargs.update(old=find_text, new=replace_text, find_text=find_text, replace_text=replace_text)
                            new_df,message=apply_excel_function(df,function,**kwargs)
                            workbook[selected_sheet]=new_df
                            st.session_state.copilot_clean_audit.append({"function":function,"details":message,"sheet":selected_sheet})
                            shoir_notices.success(message)
                            st.rerun()
                        except Exception as exc:
                            st.error(f"{function} could not be applied: {exc}")
                with d:
                    if st.button("↩️ Reset Workbook", use_container_width=True, key="copilot_reset_workbook"):
                        st.session_state.copilot_workbook={k:v.copy(deep=True) for k,v in st.session_state.copilot_workbook_original.items()}
                        st.session_state.copilot_clean_audit=[]
                        st.rerun()
    
                st.dataframe(workbook[selected_sheet], use_container_width=True, hide_index=True)
                numeric=[x for x in workbook[selected_sheet].columns if pd.api.types.is_numeric_dtype(workbook[selected_sheet][x])]
                if numeric and len(workbook[selected_sheet])>0:
                    chart_col=st.selectbox("📊 Preview chart",numeric,key="copilot_chart_column")
                    chart_df=workbook[selected_sheet]
                    x_col=next((x for x in chart_df.columns if x != chart_col and not pd.api.types.is_numeric_dtype(chart_df[x])), chart_df.columns[0])
                    fig=px.bar(chart_df,x=x_col,y=chart_col,title=f"{selected_sheet}: {chart_col}")
                    st.plotly_chart(fig,use_container_width=True)
                else:
                    fig=None
    
                export_tables=[(name,data) for name,data in workbook.items()]
                excel_bytes=build_excel_report("Shoir-IE Copilot Cleaned Workbook",export_tables,audit=st.session_state.get("copilot_clean_audit",[]))
                st.download_button("📥 Download Cleaned & Formatted Excel",excel_bytes,"shoir_ie_copilot_cleaned.xlsx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",use_container_width=True)
                copilot_audit=st.session_state.get("copilot_clean_audit",[])
                # Made when the button is clicked: the chart pictures start a browser and the pages carry plotly.js.
                st.download_button("📦 Download Workbook + Chart Package",lambda: build_workbook_bundle("Shoir-IE Copilot Cleaned Workbook",export_tables,figures=[(selected_sheet,fig)] if fig is not None else [],audit=copilot_audit),"shoir_ie_copilot_package.zip","application/zip",use_container_width=True)
    
                with st.expander("🔎 Cleaning audit"):
                    audit_df=pd.DataFrame(st.session_state.get("copilot_clean_audit",[]))
                    st.dataframe(audit_df if not audit_df.empty else pd.DataFrame({"Status":["No transformations applied yet."]}),use_container_width=True,hide_index=True)
    
            with cp2:
                st.markdown("### 🧭 Ask what to use")
                recommendation_prompt=st.text_area("What result do you want?", placeholder="e.g. I need to forecast SKU demand using weather and promotions", key="copilot_recommendation_prompt")
                if st.button("Recommend Module", use_container_width=True, key="copilot_recommend"):
                    recommendation=copilot_module_recommendation(recommendation_prompt)
                    st.info(recommendation)
                    current_tier=str(st.session_state.get("user_tier","Starter Tier"))
                    if "Required tier:" in recommendation:
                        required_tier=recommendation.split("Required tier:",1)[1].strip().rstrip(".")
                        if not platform_tier_allows(current_tier, required_tier):
                            st.warning(f"🔒 This module requires **{required_tier}**. Your current tier is **{current_tier}**. Upgrade in Subscriptions to unlock it.")
                st.markdown("### 💬 Copilot")
                # Chat is also a module-navigation entry point. The resolver is
                # deterministic and uses the canonical tool registry + tier gate;
                # it never executes a calculation merely because a user typed it.
                with st.expander("🧭 Browse modules and engineering tools in your package", expanded=False):
                    from shoir_tool_registry import find_tool, tier_allows_tool

                    _chat_current_tier = str(st.session_state.get("user_tier", tier_val))
                    _chat_module_query = st.text_input(
                        "Search modules and tools",
                        key="copilot_chat_module_search",
                        placeholder="Try bottleneck, T025, OEE, simulation, inventory, quality...",
                    )
                    _chat_modules = (
                        find_modules(_chat_module_query, allowed_modules)
                        if _chat_module_query.strip() else sorted(map(str, allowed_modules))
                    )
                    # Best match first. Without a search this is the whole list, in registry order.
                    _chat_tools = [item for item in find_tool(_chat_module_query) if tier_allows_tool(_chat_current_tier, item["tool_id"])]

                    st.caption(
                        f"{len(_chat_modules)} package-available module(s) · "
                        f"{len(_chat_tools)} entitled specialist tool target(s)."
                    )

                    if _chat_modules:
                        _chat_selected_module = st.selectbox(
                            "Open a module",
                            _chat_modules,
                            key="copilot_chat_module_choice",
                        )
                        if st.button(
                            "Open selected module",
                            use_container_width=True,
                            key="copilot_chat_open_selected_module",
                        ):
                            if _chat_selected_module in allowed_modules:
                                open_module(_chat_selected_module)
                    else:
                        st.info("No package-available module matches this search.")

                    if _chat_tools:
                        _chat_tool_options = {
                            f'{item["tool_id"]} · {item["canonical_name"]} — {item["implementation_status"]}': item
                            for item in _chat_tools
                        }
                        _chat_selected_tool_label = st.selectbox(
                            "Open a specialist tool target",
                            list(_chat_tool_options),
                            key="copilot_chat_tool_choice",
                        )
                        _chat_selected_tool = _chat_tool_options[_chat_selected_tool_label]
                        st.caption(
                            f"Workbench: {_chat_selected_tool['workbench']} · "
                            f"Mapped route: {_chat_selected_tool['existing_module_or_route']}"
                        )
                        if st.button(
                            "Open selected tool in Industrial Engineering Workbench",
                            use_container_width=True,
                            key="copilot_chat_open_selected_tool",
                        ):
                            st.session_state["shoir_100_tool_query"] = _chat_selected_tool["canonical_name"]
                            st.session_state["shoir_100_tool_inspector"] = (
                                f'{_chat_selected_tool["tool_id"]} · {_chat_selected_tool["canonical_name"]}'
                            )
                            st.switch_page("pages/Industrial_Engineering_Workbench.py")
                    else:
                        st.info("No entitled specialist tool matches this search. Restricted targets are hidden.")

                for msg in st.session_state.copilot_messages:
                    with st.chat_message(msg["role"]):
                        st.markdown(msg["content"])
                if prompt := st.chat_input("Ask about a module or engineering task — e.g. bottleneck, OEE, value stream mapping, supplier scorecard"):
                    st.session_state["copilot_chat_route"] = None
                    st.session_state.copilot_messages.append({"role":"user","content":prompt})
                    with st.chat_message("user"):
                        st.markdown(prompt)
                    with st.chat_message("assistant"):
                        with st.spinner("Copilot is checking the module catalogue and your package access..."):
                            try:
                                _chat_route = resolve_chat_tool_route(
                                    prompt,
                                    str(st.session_state.get("user_tier", tier_val)),
                                    [str(item) for item in allowed_modules],
                                )
                            except Exception:
                                _chat_route = None

                            if _chat_route and _chat_route.get("status") == "locked":
                                reply = (
                                    f"🔒 **{_chat_route['tool_label']}** requires the **{_chat_route['required_tier']}** package. "
                                    f"Your current package is **{st.session_state.get('user_tier', tier_val)}**. "
                                    "I have not opened or executed this tool. You can still browse modules included in your current package."
                                )
                            elif _chat_route and _chat_route.get("status") == "available":
                                st.session_state["copilot_chat_route"] = _chat_route
                                reply = (
                                    f"**I found the matching engineering tool: {_chat_route['tool_label']}**\n\n"
                                    f"**Minimum package:** {_chat_route['required_tier']}\n\n"
                                    f"**Current readiness:** {_chat_route['implementation_status']}\n\n"
                                    f"**Mapped route:** {_chat_route['mapped_route']}\n\n"
                                    "Use the navigation button below to open the real module or focused Workbench form. "
                                    "Chat has only found the route; it has **not** run the calculation."
                                )
                            else:
                                reply=get_copilot_response(prompt,st.session_state.copilot_messages)
                        st.markdown(reply)
                    st.session_state.copilot_messages.append({"role":"assistant","content":reply})

                _active_chat_route = st.session_state.get("copilot_chat_route")
                if isinstance(_active_chat_route, dict) and _active_chat_route.get("status") == "available":
                    with st.container(border=True):
                        st.markdown(f"**Open {_active_chat_route['tool_label']}**")
                        st.caption(_active_chat_route.get("readiness_note", "Check the target readiness and assumptions before relying on it."))
                        _route_left, _route_right = st.columns(2 if _active_chat_route.get("route_kind") == "module" else 1)
                        if _active_chat_route.get("route_kind") == "module":
                            with _route_left:
                                if st.button(
                                    f"Open {_active_chat_route['module_name']}",
                                    type="primary",
                                    use_container_width=True,
                                    key="copilot_chat_open_module_" + _active_chat_route["tool_id"],
                                ):
                                    open_module(_active_chat_route["module_name"])
                            with _route_right:
                                if st.button(
                                    f"Open {_active_chat_route['tool_id']} in Workbench",
                                    use_container_width=True,
                                    key="copilot_chat_open_tool_" + _active_chat_route["tool_id"],
                                ):
                                    st.session_state["shoir_100_tool_query"] = _active_chat_route["canonical_name"]
                                    st.session_state["shoir_100_tool_inspector"] = _active_chat_route["tool_label"]
                                    st.switch_page("pages/Industrial_Engineering_Workbench.py")
                        else:
                            if st.button(
                                f"Open {_active_chat_route['tool_id']} in Industrial Engineering Workbench",
                                type="primary",
                                use_container_width=True,
                                key="copilot_chat_open_tool_" + _active_chat_route["tool_id"],
                            ):
                                st.session_state["shoir_100_tool_query"] = _active_chat_route["canonical_name"]
                                st.session_state["shoir_100_tool_inspector"] = _active_chat_route["tool_label"]
                                st.switch_page("pages/Industrial_Engineering_Workbench.py")


    # Shared enterprise capability surfaces are integrated after native module rendering.
    # They consume existing module state and never replace domain-specific engines.
    try:
        from shoir_enterprise_layer import render_enterprise_integration_surface
        render_enterprise_integration_surface(str(mod), st.session_state.get("current_user", "unknown"), tier_val)
    except Exception as exc:
        st.warning("Shared enterprise integration surface is temporarily unavailable; native module results remain available.")
        with st.expander("Enterprise integration diagnostic"):
            st.code(failure_text("Enterprise integration", exc))

    # New unified Industrial Operating System renders as a first-class platform workspace.
    if mod == "Venture Studio":
        try:
            render_venture_studio(tier_val, st.session_state.get("current_user", "unknown"), mod)
        except Exception as exc:
            st.error("Venture Studio encountered a recoverable rendering issue. Your existing engineering workspace remains available.")
            with st.expander("Technical diagnostic"):
                st.code(failure_text("Venture Studio", exc))
        _shoir_module_stop()
    elif mod == "Industrial Operating System":
        if platform_tier_allows(tier_val, "Enterprise"):
            try:
                render_industrial_operating_system(tier_val, st.session_state.get("current_user", "unknown"))
            except Exception as exc:
                # Last-resort UI boundary: never expose a Streamlit traceback to an end user.
                # The module itself uses defensive validation; this boundary protects the whole app
                # from a future unexpected renderer failure and preserves a diagnostic for support.
                st.error("The Industrial Operating System encountered a recoverable rendering issue. Your workspace data was not discarded.")
                with st.expander("Technical diagnostic"):
                    st.code(failure_text("Industrial Operating System", exc))
        else:
            st.warning("Industrial Operating System requires the Enterprise tier.")
    # Global Project + Digital Thread is cross-module and therefore uses its
    # dedicated graph workspace rather than a single domain renderer.
    elif mod == "Global Project & Digital Thread":
        try:
            render_global_project_digital_thread(mod, st.session_state.get("current_user", "unknown"))
        except Exception as exc:
            st.error("The Global Project & Digital Thread encountered a recoverable rendering issue.")
            with st.expander("Technical diagnostic"):
                st.code(failure_text("Global Project & Digital Thread", exc))
    # New unified industrial platform modules render through the existing service layer.
    elif mod in {x["name"] for x in PLATFORM_CATALOG}:
        try:
            render_industrial_module(mod, tier_val, st.session_state.get("current_user", "unknown"))
        except Exception as exc:
            st.error(f"{mod} encountered a recoverable rendering issue. The rest of Shoir-IE remains available.")
            with st.expander("Technical diagnostic"):
                st.code(failure_text("Platform module", exc))

    # =========================================================
# CARBON ACCOUNTING
# =========================================================
if mod == "Carbon Accounting":
    st.header("🌱 Carbon Accounting (Scopes 1 to 3)")
    st.markdown("Enter each activity with its emission factor. Emissions = amount x factor.")
    st.caption("The table starts with sample data, including the factors. Before you report anything, replace them with your own amounts and with factors from a published source such as your national inventory, DEFRA or the EPA.")

    carbon_scopes = ["Scope 1", "Scope 2", "Scope 3"]
    carbon_inputs = _editable_table(pd.DataFrame([
        ["Scope 1", "Natural gas boilers", 250000.0, "kWh", 0.18, "Sample value", "2026-01-01"],
        ["Scope 1", "Company diesel vehicles", 30000.0, "litre", 2.7, "Sample value", "2026-01-01"],
        ["Scope 2", "Purchased electricity", 900000.0, "kWh", 0.55, "Sample value", "2026-01-01"],
        ["Scope 3", "Contracted road freight", 1200000.0, "tonne-km", 0.1, "Sample value", "2026-01-01"],
        ["Scope 3", "Purchased steel", 150.0, "tonne", 1900.0, "Sample value", "2026-01-01"],
    ], columns=["Scope", "Activity", "Amount", "Unit", "Factor (kg CO2e per unit)", "Factor source", "Factor date"]), "carbon_activities",
        column_config={"Scope": st.column_config.SelectboxColumn(options=carbon_scopes, required=True),
                       "Factor date": st.column_config.TextColumn(help="YYYY-MM-DD")})

    try:
        carbon_result = calc.emissions_table(carbon_inputs.to_dict("records"))
    except ValueError as exc:
        carbon_result = None
        st.session_state.pop("carbon_latest_df", None)
        st.error(f"No total is shown yet. {exc}")

    if carbon_result is not None:
        st.session_state["carbon_latest_df"] = carbon_result.copy(deep=True)
        carb_tab1, carb_tab2, carb_tab3 = st.tabs(["📊 Emissions", "🔄 Reduction Scenario", "📋 Export"])
        carbon_total = carbon_result["Emissions (t CO2e)"].sum()

        with carb_tab1:
            by_scope = carbon_result.groupby("Scope")["Emissions (t CO2e)"].sum()
            carbon_columns = st.columns(4)
            carbon_columns[0].metric("Total Emissions", f"{carbon_total:,.1f} t CO2e")
            for column, scope in zip(carbon_columns[1:], carbon_scopes):
                column.metric(scope, f"{by_scope.get(scope, 0.0):,.1f} t CO2e")

            fig_carbon = px.bar(
                carbon_result, x="Activity", y="Emissions (t CO2e)", color="Scope",
                color_discrete_map={"Scope 1": "#EF4444", "Scope 2": "#F59E0B", "Scope 3": "#3B82F6"},
                title="Emissions by Activity", template="plotly_white"
            )
            st.plotly_chart(fig_carbon, use_container_width=True)
            if carbon_total > 0:
                largest_source = carbon_result.loc[carbon_result["Emissions (t CO2e)"].idxmax()]
                st.info(f"Largest source: {largest_source['Activity']}, {100 * largest_source['Emissions (t CO2e)'] / carbon_total:.1f}% of the total.")

        with carb_tab2:
            st.markdown("Enter the cut you expect for each activity. The page applies your percentages. It does not predict whether they can be reached.")
            reduction_table = st.data_editor(
                carbon_result[["Scope", "Activity", "Emissions (t CO2e)"]].assign(**{"Expected cut (%)": 0.0}),
                disabled=["Scope", "Activity", "Emissions (t CO2e)"], hide_index=True, use_container_width=True,
                column_config={"Expected cut (%)": st.column_config.NumberColumn(min_value=0.0, max_value=100.0)},
                key="carbon_cut_editor",
            )
            carbon_saved = (reduction_table["Emissions (t CO2e)"] * reduction_table["Expected cut (%)"].fillna(0) / 100).sum()
            carbon_price = st.number_input("Carbon Price ($ per t CO2e)", 0.0, 1000.0, 0.0, 5.0, key="carbon_price", help="Leave at zero if you pay no carbon price.")
            cut_col1, cut_col2 = st.columns(2)
            cut_col1.metric("Emissions after the Cuts", f"{carbon_total - carbon_saved:,.1f} t CO2e", delta=f"{-carbon_saved:,.1f} t" if carbon_saved else None, delta_color="inverse")
            cut_col2.metric("Carbon Cost Avoided", f"${carbon_saved * carbon_price:,.0f}")

        with carb_tab3:
            st.markdown("This table is your own calculation. No outside body has checked it. For assurance, give it to an accredited verifier with your meter readings, invoices and factor sources.")
            st.dataframe(carbon_result, use_container_width=True, hide_index=True)
            st.download_button("📥 Download Emissions Table (CSV)", safe_csv(carbon_result, index=False).encode("utf-8"), release_file_name("emissions_table.csv"), "text/csv", use_container_width=True, key="carbon_csv_btn")

# =========================================================
# IOT DIGITAL TWIN: a register of hand-entered readings, no device connection
# =========================================================
elif mod == "IoT Digital Twin":
    st.header("🌐 IoT Digital Twin: Sensor Register")
    st.markdown("List your sensors, enter readings and see which ones are outside their limits.")
    st.info(
        "No sensor is connected to this page. It does not receive live readings and it cannot send commands to a device. "
        "Enter readings by hand or paste them from your own system. Restart, calibrate and configure devices with the maker's own tool."
    )
    st.caption("The table starts with sample data.")

    sensor_table = _editable_table(pd.DataFrame([
        ["IOT-NODE-001", "WH Alpha, Zone A", "Temperature", 21.5, "C", 15.0, 25.0],
        ["IOT-NODE-002", "WH Alpha, Zone B", "Vibration", 0.42, "g", 0.0, 1.0],
        ["IOT-NODE-003", "WH Beta, Rack 12", "Power draw", 14.2, "kW", 0.0, 20.0],
        ["IOT-NODE-004", "WH Beta, Cold Storage", "Temperature", -14.0, "C", -25.0, -18.0],
        ["IOT-NODE-005", "WH Gamma, Hub", "Conveyor speed", 1.8, "m/s", 1.5, 2.2],
    ], columns=["Sensor", "Location", "Measures", "Reading", "Unit", "Low limit", "High limit"]), "iot_sensor_register")

    sensor_values = sensor_table[["Reading", "Low limit", "High limit"]].apply(pd.to_numeric, errors="coerce")
    sensor_complete = sensor_values.notna().all(axis=1)
    sensor_outside = sensor_complete & ((sensor_values["Reading"] < sensor_values["Low limit"]) | (sensor_values["Reading"] > sensor_values["High limit"]))
    sensor_status = sensor_table.assign(Status=np.select([~sensor_complete, sensor_outside], ["Reading or limit missing", "Outside limits"], "Within limits"))

    col_i1, col_i2, col_i3 = st.columns(3)
    col_i1.metric("Sensors Listed", len(sensor_table))
    col_i2.metric("Outside Limits", int(sensor_outside.sum()))
    col_i3.metric("Reading or Limit Missing", int((~sensor_complete).sum()))
    st.dataframe(sensor_status, use_container_width=True, hide_index=True)
    st.download_button("📥 Download Sensor Table (CSV)", safe_csv(sensor_status, index=False).encode("utf-8"), release_file_name("sensor_register.csv"), "text/csv", key="iot_register_csv_btn")

# =========================================================
# WAREHOUSE ASSIGNMENT OPTIMIZER (MILP)
# =========================================================
elif mod == "MILP Solvers":
    st.markdown("<h1 style='text-align: center; color: #1E3ABA;'>⚡ Warehouse Assignment Optimizer (MILP)</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: #6474BB;'>Choose which warehouses to open and which one serves each customer, within capacity. Each customer is served by one warehouse.</p>", unsafe_allow_html=True)
    st.markdown("---")

    milp_tab1, milp_tab2, milp_tab3 = st.tabs([
        "📦 Network Demand & Warehouse Config",
        "⚙️ Weights & Rates",
        "📊 Results"
    ])

    with milp_tab1:
        st.subheader("📋 Customer Demand & Warehouse Nodes Registry")
        col_m1, col_m2 = st.columns(2)
        with col_m1:
            st.markdown("##### **Customer Demands Matrix**")
            cust_df = render_data_editor(pd.DataFrame(st.session_state.customers_list), "cust_editor")
        with col_m2:
            st.markdown("##### **Candidate Warehouses Database**")
            wh_display_df = pd.DataFrame(st.session_state.warehouses_list)
            st.dataframe(wh_display_df, use_container_width=True)
        
        st.markdown("---")
        run_solver = st.button("🚀 Solve", type="primary", use_container_width=True, key="run_milp_solver_btn_tab1")
        if run_solver:
            st.session_state["milp_show_results"] = True
            st.info("Open the Results tab. It updates when you change the data, weights or rates.")

    with milp_tab2:
        st.subheader("🎯 Weights and Rates")
        st.markdown("Dollars and kilograms cannot be added, so cost and carbon are each compared with the lowest value they can reach on their own. With equal weights, 1% above the lowest cost counts the same as 1% above the lowest emissions.")

        col_w1, col_w2 = st.columns(2)
        with col_w1:
            w_cost = st.slider("Cost Weight", 0.0, 1.0, 0.5, help="Weight on fixed warehouse cost plus transport cost.")
            cost_rate = st.number_input("Transport Cost ($ per unit-km)", 0.0, 1000.0, 1.25, 0.05, key="milp_cost_per_unit_km")
        with col_w2:
            w_carbon = st.slider("Carbon Weight", 0.0, 1.0, 0.3, help="Weight on transport emissions.", key="exec_mlp_solver_main")
            carbon_rate = st.number_input("Emission Factor (kg CO2e per unit-km)", 0.0, 100.0, 0.22, 0.01, key="milp_kg_per_unit_km", help="A sample value. Replace it with a factor for your vehicle and load.")

    with milp_tab3:
        st.subheader("📊 Results")
        
        if st.session_state.get("milp_show_results"):
            is_valid, msg = validate_network_inputs(cust_df.to_dict('records'), st.session_state.warehouses_list)
            if not is_valid:
                st.error(f"Validation Error: {msg}")
            else:
                customers_tuple = tuple(tuple(sorted(d.items())) for d in cust_df.to_dict('records'))
                warehouses_tuple = tuple(tuple(sorted(w.items())) for w in st.session_state.warehouses_list)
                
                try:
                    with st.spinner("Solving..."):
                        plan = cached_milp_plan(customers_tuple, warehouses_tuple, w_cost, w_carbon, cost_rate, carbon_rate)
                except ValueError as exc:
                    plan = None
                    st.error(str(exc))

                if plan is not None and plan["total_cost"] is None:
                    st.error(NO_NETWORK_PLAN[plan["status"]])
                elif plan is not None:
                    status, total_cost_val, total_carbon_val = plan["status"], plan["total_cost"], plan["total_carbon_kg"]
                    if status == "Optimal":
                        st.success("Solved. The solver proved that no other plan scores better with these weights.")
                    else:
                        st.warning("This is the best plan found within the time limit. It is not proven to be the best possible.")

                    res_metric1, res_metric2, res_metric3 = st.columns(3)
                    extra_cost = total_cost_val - plan["minimum_cost"]
                    res_metric1.metric("Total Cost of This Plan", f"${total_cost_val:,.2f}", delta=f"${extra_cost:,.2f} above the lowest cost" if extra_cost > 0.005 else "The lowest possible cost" if status == "Optimal" else "The lowest cost found", delta_color="off")
                    res_metric2.metric("Transport Emissions", f"{total_carbon_val:,.1f} kg CO2e")
                    res_metric3.metric("Warehouses Open", f"{len(plan['warehouses_open'])} of {len(warehouses_tuple)}", delta=", ".join(plan["warehouses_open"]), delta_color="off")
                    st.caption(f"Cost = fixed cost of open warehouses + great-circle km x demand x ${cost_rate:g}. Emissions = km x demand x {carbon_rate:g} kg CO2e. Road distances are longer.")

                    st.markdown("---")
                    st.markdown("##### **Which Warehouse Serves Each Customer**")
                    raw_res_df = pd.DataFrame(plan["rows"])
                    # Hand exact solver evidence to the universal visualization
                    # layer instead of keeping it local to the MILP tab.
                    st.session_state["milp_result_df"] = raw_res_df.copy(deep=True)
                    st.session_state["milp_summary_df"] = pd.DataFrame([{
                        "Status": status,
                        "Total Cost": float(total_cost_val),
                        "Total Carbon": float(total_carbon_val),
                        "Allocation Rows": int(len(raw_res_df)),
                    }])

                    flow_df = raw_res_df[raw_res_df["Demand"] > 0].rename(columns={"Assigned Warehouse": "Warehouse", "Demand": "Quantity"})[["Customer", "Warehouse", "Quantity"]]
                    st.session_state["milp_allocation_flow_df"] = flow_df
                    st.dataframe(raw_res_df, use_container_width=True, hide_index=True)

                    if not flow_df.empty:
                        st.markdown("---")
                        fig_milp = px.bar(
                            flow_df, x="Customer", y="Quantity", color="Warehouse",
                            title="Demand Served by Each Warehouse", template="plotly_white",
                            labels={"Quantity": "Demand (units)"}, color_discrete_sequence=px.colors.qualitative.Bold,
                        )
                        st.plotly_chart(fig_milp, use_container_width=True)
                        fig_pie = px.pie(
                            flow_df, names="Warehouse", values="Quantity", hole=0.4,
                            title="Share of Demand by Warehouse", template="plotly_white",
                            color_discrete_sequence=px.colors.qualitative.Pastel,
                        )
                        st.plotly_chart(fig_pie, use_container_width=True)

                    st.markdown("---")
                    st.download_button(
                        label="📥 Download Plan (CSV)",
                        data=safe_csv(raw_res_df, index=False).encode('utf-8'),
                        file_name=release_file_name("milp_optimization_report.csv"),
                        mime="text/csv",
                        use_container_width=True,
                        key="download_csv_cost_breakdown"
                    )
        else:
            st.info("Select **Solve** in the first tab.")

if mod == "Inventory Playback":
    st.markdown("<h1 style='text-align: center; color: #1E3ABA;'>📈 Stochastic Inventory Simulation & Playback</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: #6474BB;'>Simulate daily stock, orders and shortages for one item at one location under a reorder-point policy.</p>", unsafe_allow_html=True)
    st.markdown("---")

    # Simulation Parameter Controls in Columns
    st.markdown("##### **⚙️ Simulation Parameter Controls**")
    col_p1, col_p2, col_p3, col_p4 = st.columns(4)
    with col_p1:
        sim_days = st.slider("Horizon (Days)", 10, 90, 30, key="inv_sim_days")
    with col_p2:
        initial_stock = st.number_input("Initial Stock (Units)", 100, 2000, 800, step=50, key="inv_init_stock")
    with col_p3:
        daily_demand = st.slider("Avg Daily Demand", 5, 50, 20, key="inv_daily_demand")
    with col_p4:
        safety_stock = st.slider("Safety Stock Threshold", 50, 300, 150, key="inv_safety_stock")

    col_p5, col_p6 = st.columns(2)
    with col_p5:
        reorder_point = st.slider("Reorder Point (ROP)", 100, 500, 250, key="inv_rop")
    with col_p6:
        replenish_qty = st.slider("Replenishment Batch Size", 200, 1000, 500, key="inv_replen_qty")
    col_p7, col_p8, col_p9 = st.columns(3)
    with col_p7:
        demand_sd = st.number_input("Daily Demand Standard Deviation", 0.0, 100.0, 4.0, 0.5, key="inv_demand_sd")
    with col_p8:
        lead_time_days = st.number_input("Lead Time (Days)", 1, 60, 3, key="inv_lead_time")
    with col_p9:
        playback_seed = st.number_input("Random Seed", 0, 999999, 42, key="inv_seed", help="The same seed and inputs give the same run. Change it to see another possible run.")

    st.markdown("---")

    stock_run = calc.simulate_reorder_point_stock(
        sim_days, initial_stock, daily_demand, demand_sd, reorder_point, replenish_qty, lead_time_days, playback_seed,
    )
    sim_df = pd.DataFrame({
        "Day": "Day " + stock_run["Day"].astype(str),
        "Day_Num": stock_run["Day"],
        "Inventory Level": stock_run["Closing stock"],
        "Daily Demand": stock_run["Demand"],
        "Unmet Demand": stock_run["Demand"] - stock_run["Demand met"],
        "Replenishment Arrived": stock_run["Order arrived"],
    })

    # Executive KPI Row
    m1, m2, m3, m4 = st.columns(4)
    min_stock = sim_df["Inventory Level"].min()
    final_stock = sim_df["Inventory Level"].iloc[-1]
    stockout_days = int((sim_df["Unmet Demand"] > 0).sum())
    total_demand_units = sim_df["Daily Demand"].sum()
    fill_rate = 100.0 * (1 - sim_df["Unmet Demand"].sum() / total_demand_units) if total_demand_units else 100.0

    m1.metric("📉 Minimum Stock Reached", f"{min_stock:,.0f} Units", delta="Below safety stock" if min_stock < safety_stock else "At or above safety stock", delta_color="off")
    m2.metric("⚠️ Days with a Shortage", f"{stockout_days} of {sim_days}")
    m3.metric("🎯 Demand Met from Stock", f"{fill_rate:.1f}%", delta="This simulated run", delta_color="off")
    m4.metric("📦 Ending Inventory", f"{final_stock:,.0f} Units")
    st.caption("One simulated run, not a forecast. Demand is normal, rounded to whole units and never below zero. Demand that cannot be met is lost.")

    st.markdown("---")
    st.markdown("##### **📊 Advanced Inventory Depletion & Safety Threshold Playback**")

    # Stunning Plotly Figure
    fig_inv = px.line(
        sim_df, 
        x="Day_Num", 
        y="Inventory Level", 
        markers=True,
        title="Multi-Day Stochastic Inventory Simulation & Threshold Monitoring",
        template="plotly_white"
    )
    fig_inv.update_traces(line=dict(color="#1E3ABA", width=3), marker=dict(size=8))
    
    # Add Safety Stock Line
    fig_inv.add_hline(
        y=safety_stock, 
        line_dash="dash", 
        line_color="crimson", 
        annotation_text=f"Safety Stock Threshold ({safety_stock}u)", 
        annotation_position="bottom right"
    )
    
    # Add Reorder Point Line
    fig_inv.add_hline(
        y=reorder_point, 
        line_dash="dot", 
        line_color="orange", 
        annotation_text=f"Reorder Point ({reorder_point}u)", 
        annotation_position="top right"
    )

    fig_inv.update_layout(
        xaxis_title="Simulation Timeline (Days)",
        yaxis_title="Stock Level (Units)",
        title_font=dict(size=18, family="sans-serif", color="#1E3ABA")
    )
    st.plotly_chart(fig_inv, use_container_width=True)

    # Simulation Daily Log Table & Export
    st.markdown("---")
    st.markdown("##### **📋 Simulated Days and Data Export**")
    st.dataframe(sim_df[["Day", "Inventory Level", "Daily Demand", "Unmet Demand", "Replenishment Arrived"]], use_container_width=True)

    csv_inv_data = safe_csv(sim_df, index=False).encode('utf-8')
    st.download_button(
        label="📥 Download Inventory Simulation CSV",
        data=csv_inv_data,
        file_name=release_file_name("inventory_simulation_playback.csv"),
        mime="text/csv",
        use_container_width=True,
        key="download_inventory_csv_btn"
    )

# =========================================================
# MULTI-ECHELON INVENTORY OPTIMIZATION (MEIO) MATRIX MODULE (Fixed & Enhanced)
# =========================================================
if mod == "MEIO Matrix":
    st.header("🌐 Safety Stock by Supply Chain Echelon (MEIO)")
    st.markdown("Calculate the safety stock each node needs to cover demand variation over its own lead time: z x weekly demand standard deviation x square root of the lead time in weeks.")
    st.info("Each echelon is sized on its own. This is not a joint multi-echelon optimization: it does not pool stock between tiers or minimize holding cost across the network.")

    st.subheader("📋 Echelon Data")
    st.caption("The table starts with sample data. Replace it with your own echelons, then select Calculate. Use the standard deviation of one node's demand per week.")

    # A workspace saved by an earlier version has no demand column. Leave it blank for the user to fill in.
    meio_columns = ["Supply Chain Echelon", "Nodes Count", "Echelon Lead Time (wks)", "Weekly Demand SD / Node"]
    edited_meio = _editable_table(pd.DataFrame(st.session_state.meio_data).reindex(columns=meio_columns), "meio_echelons")
    st.session_state.meio_data = edited_meio.to_dict("records")
    meio_service = st.slider("Target service level per order cycle (%)", 50.0, 99.9, 95.0, 0.1, key="meio_service_level")

    # Action Button to run MEIO optimization
    if st.button("Calculate Safety Stock", type="primary", key="run_meio_opt_btn"):
        try:
            st.session_state.meio_safety_stock = {
                "service_level": meio_service,
                "rows": calc.echelon_safety_stock(st.session_state.meio_data, meio_service),
            }
            log_audit(st.session_state.current_user, "Calculated echelon safety stock")
        except ValueError as exc:
            st.session_state.pop("meio_safety_stock", None)
            st.error(str(exc))

    # Display optimized results and visual analytics if available
    if "meio_safety_stock" in st.session_state:
        st.markdown("---")
        st.subheader("📊 Safety Stock Results")

        res_df = st.session_state.meio_safety_stock["rows"].round({"Safety Stock / Node": 1, "Safety Stock, all nodes": 1})

        m1, m2, m3 = st.columns(3)
        m1.metric("Total Nodes", f"{res_df['Nodes Count'].sum():,}")
        m2.metric("Safety Stock, all nodes", f"{res_df['Safety Stock, all nodes'].sum():,.0f} units")
        m3.metric("Service Level Used", f"{st.session_state.meio_safety_stock['service_level']:.1f}%")
        st.caption("Assumes normal, independent weekly demand and a fixed lead time.")

        st.dataframe(res_df, use_container_width=True, hide_index=True)

        # Plotly Bar Chart with guaranteed column mapping
        fig_meio = px.bar(
            res_df,
            x="Supply Chain Echelon",
            y="Safety Stock / Node",
            color="Echelon Lead Time (wks)",
            text="Safety Stock / Node",
            title="<b>Safety Stock per Node by Echelon</b>",
            color_continuous_scale="Viridis",
            labels={"Safety Stock / Node": "Safety Stock (Units)", "Supply Chain Echelon": "Echelon Tier"}
        )

        fig_meio.update_traces(texttemplate='%{text} units', textposition='outside')
        fig_meio.update_layout(
            template="plotly_white",
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(family="sans-serif", size=12),
            margin=dict(t=60, b=40, l=40, r=40),
            hovermode="x unified"
        )

        st.plotly_chart(fig_meio, use_container_width=True)

        csv_meio = safe_csv(res_df, index=False).encode('utf-8')
        st.download_button(
            label="📥 Download Safety Stock Table (CSV)",
            data=csv_meio,
            file_name=release_file_name("echelon_safety_stock.csv"),
            mime="text/csv",
            key="download_meio_csv_btn"
        )

    # =========================================================
# WAREHOUSE SLOTTING & PROJECT GANTT SUITE (Fixed & Enhanced)
# =========================================================
elif mod == "Slotting & Gantt":
    st.header("🗂️ Warehouse Slotting & Project Gantt Suite")
    st.markdown("Optimize SKU placement velocity and track multi-phase warehouse automation deployment schedules.")

    # 1. Robust Session State Initialization for Slotting Data
    if "slotting_data" not in st.session_state:
        st.session_state.slotting_data = [
            {"SKU": "SKU-A101", "Description": "High-Velocity Fast-Mover", "Pallets": 120, "Velocity (picks/wk)": 850, "Zone": "Zone A - Front Staging"},
            {"SKU": "SKU-B204", "Description": "Medium-Velocity Standard", "Pallets": 75, "Velocity (picks/wk)": 320, "Zone": "Zone B - Mid Aisle"},
            {"SKU": "SKU-C309", "Description": "Bulk Seasonal Stock", "Pallets": 200, "Velocity (picks/wk)": 95, "Zone": "Zone C - High Bay Storage"},
            {"SKU": "SKU-D412", "Description": "Fast-Moving Electronics", "Pallets": 60, "Velocity (picks/wk)": 620, "Zone": "Zone A - Front Staging"}
        ]

    # Create Tabs for Separation of Concerns
    slot_tab1, slot_tab2 = st.tabs(["📊 Warehouse Slotting Optimization", "📅 Project Gantt Schedule"])

    # ---------------------------------------------------------
    # TAB 1: WAREHOUSE SLOTTING OPTIMIZATION
    # ---------------------------------------------------------
    with slot_tab1:
        st.subheader("📋 SKU Velocity & Zone Slotting Matrix")
        st.markdown("Edit inventory attributes directly in the table to evaluate the storage layout.")

        # Use native st.data_editor for reliable, interactive data modification
        slot_df_input = pd.DataFrame(st.session_state.slotting_data)
        # Older saved tables lack some columns. Show them empty for the user to
        # fill in; an assumed velocity or pallet count would look like real data.
        for _slot_column in ("SKU", "Description", "Pallets", "Velocity (picks/wk)", "Zone"):
            if _slot_column not in slot_df_input.columns:
                slot_df_input[_slot_column] = None
        for _slot_column in ("Pallets", "Velocity (picks/wk)"):
            slot_df_input[_slot_column] = pd.to_numeric(slot_df_input[_slot_column], errors="coerce")
        slot_df = keeping_editor(
            slot_df_input,
            use_container_width=True,
            num_rows="dynamic",
            key="native_slotting_data_editor"
        )
        st.session_state.slotting_data = slot_df.to_dict("records")

        # Executive Metrics Summary
        total_pallets = int(slot_df["Pallets"].sum()) if not slot_df.empty else 0
        total_skus = len(slot_df)
        avg_velocity = slot_df["Velocity (picks/wk)"].mean()

        m1, m2, m3 = st.columns(3)
        m1.metric("Active Tracked SKUs", f"{total_skus} Items", delta="Inventory Catalog")
        m2.metric("Total Stored Pallets", f"{total_pallets:,} units", delta="Warehouse Capacity")
        m3.metric("Avg SKU Pick Velocity", f"{avg_velocity:.1f} picks/wk" if pd.notna(avg_velocity) else "Not entered")

        st.markdown("---")

        if st.button("🚀 Calculate Slotting Efficiency", type="primary", key="btn_run_slotting_opt"):
            with st.spinner("Comparing each SKU's zone with its pick velocity..."):
                try:
                    slotting_result = slotting_velocity_match(slot_df)
                except ValueError as exc:
                    st.error(f"Slotting match not calculated. {exc}")
                else:
                    st.metric("Weekly picks already in the velocity-ranked zone", f"{slotting_result['match_pct']:.1f}%")
                    st.caption(slotting_result["method"])
                    st.dataframe(slotting_result["table"], use_container_width=True, hide_index=True)

                fig_slot = px.bar(
                    slot_df,
                    x="SKU",
                    y="Pallets",
                    color="Zone",
                    text="Velocity (picks/wk)",
                    title="<b>Pallet Distribution by SKU and Current Zone</b>",
                    color_discrete_sequence=px.colors.qualitative.Prism
                )
                fig_slot.update_traces(texttemplate='%{text} picks/wk', textposition='outside')
                fig_slot.update_layout(
                    template="plotly_white",
                    plot_bgcolor="rgba(0,0,0,0)",
                    paper_bgcolor="rgba(0,0,0,0)",
                    font=dict(family="sans-serif", size=12),
                    margin=dict(t=50, b=40, l=40, r=40)
                )
                st.plotly_chart(fig_slot, use_container_width=True)

        # CSV Export for Slotting Report
        csv_slot = safe_csv(slot_df, index=False).encode('utf-8')
        st.download_button(
            label="📥 Download Slotting Optimization Report (CSV)",
            data=csv_slot,
            file_name=release_file_name("warehouse_slotting_report.csv"),
            mime="text/csv",
            key="download_slotting_csv_btn"
        )

    # ---------------------------------------------------------
    # TAB 2: PROJECT GANTT SCHEDULE
    # ---------------------------------------------------------
    with slot_tab2:
        st.subheader("📅 Enterprise Automation Deployment Gantt Timeline")
        st.markdown("Track milestone progress, task dependencies, and resource allocations across ongoing facility upgrade phases.")

        if "gantt_data" not in st.session_state:
            st.session_state.gantt_data = [
                {"Task": "Zone A Pick Slotting Upgrade", "Start": "2026-08-10", "Finish": "2026-08-14", "Resource": "Automation Engineering", "Completion": 95},
                {"Task": "Zone B Replenishment Workflow", "Start": "2026-08-12", "Finish": "2026-08-17", "Resource": "Forklift Operations Team", "Completion": 60},
                {"Task": "WMS & ERP API Integration", "Start": "2026-08-15", "Finish": "2026-08-22", "Resource": "Software Architecture Unit", "Completion": 30},
                {"Task": "Full Facility Stress Testing", "Start": "2026-08-23", "Finish": "2026-08-28", "Resource": "Quality Assurance & QA", "Completion": 10}
            ]

        gantt_input_df = pd.DataFrame(st.session_state.gantt_data)
        edited_gantt = keeping_editor(
            gantt_input_df,
            use_container_width=True,
            num_rows="dynamic",
            key="gantt_tasks_editor"
        )

        if isinstance(edited_gantt, pd.DataFrame):
            st.session_state.gantt_data = edited_gantt.to_dict('records')

        if st.button("📈 Render Gantt Timeline", type="primary", key="btn_render_gantt"):
            gantt_df = pd.DataFrame(st.session_state.gantt_data)

            fig_gantt = px.timeline(
                gantt_df,
                x_start="Start",
                x_end="Finish",
                y="Task",
                color="Resource",
                text="Completion",
                title="<b>Project Deployment Timeline & Resource Allocation</b>",
                color_discrete_sequence=px.colors.qualitative.Bold
            )
            fig_gantt.update_yaxes(categoryorder="total ascending")
            fig_gantt.update_layout(
                template="plotly_white",
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(family="sans-serif", size=12),
                margin=dict(t=50, b=40, l=40, r=40)
            )
            st.plotly_chart(fig_gantt, use_container_width=True)


    # =========================================================
# FLEET ROUTING & ACTIVE VEHICLES MANAGEMENT (Fixed & Enhanced)
# =========================================================
elif mod == "Fleet Routing":
    st.header("🚚 Fleet Routing & Vehicle List")
    st.markdown("Keep a list of your vehicles, their capacity and status, and a map of your depots and hubs.")
    st.caption("The first entries are sample data. You enter each status yourself: there is no live vehicle feed, and this module does not calculate routes.")

    # 1. Robust Session State Initialization
    if "fleet_list" not in st.session_state:
        st.session_state.fleet_list = [
            {"id": "TRK-101", "capacity": 500, "type": "Heavy Freight", "status": "En Route", "driver": "Ahmed K."},
            {"id": "TRK-102", "capacity": 300, "type": "Medium Delivery", "status": "Dispatched", "driver": "Fahad M."},
            {"id": "TRK-103", "capacity": 150, "type": "Electric Van", "status": "Idle", "driver": "Saeed R."}
        ]
    if "warehouses_list" not in st.session_state:
        st.session_state.warehouses_list = [
            {"name": "Riyadh Central Hub", "lat": 24.7136, "lon": 46.6753},
            {"name": "Al-Kharj Distribution Depot", "lat": 24.1500, "lon": 47.3000}
        ]
    if "landmarks_list" not in st.session_state:
        st.session_state.landmarks_list = [
            {"name": "North Logistics Park", "lat": 24.8500, "lon": 46.7000},
            {"name": "King Fahd Terminal", "lat": 24.7500, "lon": 46.8500}
        ]

    # Import folium dependencies safely
    try:
        import folium
        from streamlit_folium import st_folium
        HAS_FOLIUM = True
    except ImportError:
        HAS_FOLIUM = False

    # 2. Executive Fleet Metrics Summary Cards
    fleet_df = pd.DataFrame(st.session_state.fleet_list)
    total_vehicles = len(fleet_df)
    en_route_count = len(fleet_df[fleet_df["status"] == "En Route"]) if "status" in fleet_df.columns else 0
    total_capacity = int(fleet_df["capacity"].sum()) if "capacity" in fleet_df.columns else 0

    m1, m2, m3 = st.columns(3)
    m1.metric("Vehicles", f"{total_vehicles}")
    m2.metric("En route", f"{en_route_count}")
    m3.metric("Total capacity", f"{total_capacity:,} kg")

    st.markdown("---")

    # Main Two-Column Layout
    col_f1, col_f2 = st.columns([1.2, 1])

    with col_f1:
        st.subheader("📋 Vehicle Status")
        st.dataframe(fleet_df, use_container_width=True)

        if not fleet_df.empty:
            selected_truck = st.selectbox("Select Vehicle ID for Status Update", fleet_df["id"].tolist(), key="select_truck_status")
            new_status = st.selectbox("Update Operational Status", ["Dispatched", "Idle", "Maintenance", "En Route"], key="new_status_box")
            
            if st.button("🔄 Update Vehicle Status", type="primary", key="update_status_btn"):
                for f in st.session_state.fleet_list:
                    if f["id"] == selected_truck:
                        f["status"] = new_status
                st.toast(f"Vehicle {selected_truck} status updated to {new_status}!", icon="✨")
                st.rerun()

    with col_f2:
        st.subheader("🗺️ Depots and Hubs")
        if HAS_FOLIUM:
            # Create Dark Matter Folium Map centered around Riyadh
            m = folium.Map(location=[24.7136, 46.6753], zoom_start=11, tiles="CartoDB dark_matter")
            
            # Plot Warehouses
            for wh in st.session_state.warehouses_list:
                folium.Marker(
                    location=[wh['lat'], wh['lon']],
                    popup=folium.Popup(f"<b>Warehouse:</b> {wh['name']}", max_width=300),
                    icon=folium.Icon(color="blue", icon="building", prefix="fa")
                ).add_to(m)
                
            # Plot Landmarks / Hubs
            for lm in st.session_state.landmarks_list:
                folium.Marker(
                    location=[lm['lat'], lm['lon']],
                    popup=folium.Popup(f"<b>Hub/Landmark:</b> {lm['name']}", max_width=300),
                    icon=folium.Icon(color="orange", icon="star", prefix="fa")
                ).add_to(m)
                
            st_folium(m, width=500, height=380, key="fleet_gis_interactive_map")
        else:
            st.warning("⚠️ `streamlit_folium` package is missing. Please run `pip install streamlit-folium` in your terminal environment.")

    st.markdown("---")

    # 3. Fleet & Landmark Management Control Center (Clean Expanders)
    st.subheader("⚙️ Fleet & Infrastructure Control Panel")
    
    tab_trucks, tab_landmarks = st.tabs(["🚛 Manage Fleet Trucks", "📍 Manage Warehouses & Hubs"])

    with tab_trucks:
        col_add_t, col_rem_t = st.columns(2)
        with col_add_t:
            st.markdown("#### Add New Fleet Unit")
            new_t_id = st.text_input("Truck ID", value="TRK-104", key="input_new_truck_id")
            new_t_cap = st.number_input("Payload Capacity (kg)", min_value=50, max_value=5000, value=300, step=50, key="input_new_truck_cap")
            new_t_type = st.selectbox("Vehicle Type", ["Heavy Freight", "Medium Delivery", "Electric Van"], key="input_new_truck_type")
            
            if st.button("➕ Add Truck to Fleet", key="btn_add_truck"):
                st.session_state.fleet_list.append({"id": new_t_id, "capacity": new_t_cap, "type": new_t_type, "status": "Idle", "driver": "Assigned Driver"})
                shoir_notices.success(f"Successfully added truck {new_t_id}!")
                st.rerun()

        with col_rem_t:
            st.markdown("#### Remove Fleet Unit")
            if fleet_df.empty:
                st.info("No vehicles available for removal.")
            else:
                rem_t_id = st.selectbox("Select Truck ID to Remove", fleet_df["id"].tolist(), key="select_remove_truck_id")
                if st.button("🗑️ Remove Selected Truck", key="btn_remove_truck"):
                    st.session_state.fleet_list = [f for f in st.session_state.fleet_list if f["id"] != rem_t_id]
                    shoir_notices.success(f"Successfully removed truck {rem_t_id}!")
                    st.rerun()

    with tab_landmarks:
        col_add_l, col_rem_l = st.columns(2)
        with col_add_l:
            st.markdown("#### Add Logistics Landmark")
            new_l_name = st.text_input("Landmark Name", value="New Expansion Hub", key="input_new_landmark_name")
            new_l_lat = st.number_input("Latitude", value=24.7200, format="%.4f", key="input_new_landmark_lat")
            new_l_lon = st.number_input("Longitude", value=46.6500, format="%.4f", key="input_new_landmark_lon")
            
            if st.button("➕ Add Landmark Location", key="btn_add_landmark"):
                st.session_state.landmarks_list.append({"name": new_l_name, "lat": new_l_lat, "lon": new_l_lon})
                shoir_notices.success(f"Successfully added landmark {new_l_name}!")
                st.rerun()

        with col_rem_l:
            st.markdown("#### Remove Landmark")
            if not st.session_state.landmarks_list:
                st.info("No custom landmarks available.")
            else:
                landmark_names = [l["name"] for l in st.session_state.landmarks_list]
                rem_l_name = st.selectbox("Select Landmark to Remove", landmark_names, key="select_remove_landmark_name")
                if st.button("🗑️ Remove Selected Landmark", key="btn_remove_landmark"):
                    st.session_state.landmarks_list = [l for l in st.session_state.landmarks_list if l["name"] != rem_l_name]
                    shoir_notices.success(f"Successfully removed landmark {rem_l_name}!")
                    st.rerun()

    # =====================================================================
    # NEW MODULE 1: STOCHASTIC MONTE CARLO SIMULATION
    # =====================================================================

if mod == "Monte Carlo Sim":
    st.header("🎲 Monte Carlo Simulation of Lead-Time Demand")
    st.markdown("Simulate total demand over a fixed lead time to see how much stock covers it, and how often.")

    # Input controls organized cleanly in styled columns
    col_mc1, col_mc2 = st.columns(2)
    with col_mc1:
        trials = st.slider("Number of Simulation Trials", 500, 10000, 2000, 500, key="mc_trials_slider")
        mean_demand = st.number_input("Mean Daily Demand", value=150.0, step=5.0, key="mc_mean_demand")
    with col_mc2:
        std_demand = st.number_input("Demand Standard Deviation", value=25.0, step=1.0, key="mc_std_demand")
        lead_time_days = st.number_input("Average Lead Time (Days)", value=4.0, step=0.5, key="mc_lead_time", help="Treated as fixed. If your lead time varies, real demand over it is more spread out than shown here.")
    mc_seed = st.number_input("Random Seed", 0, 999999, 42, key="mc_seed", help="The same seed and inputs give the same result.")

    if st.button("Run Monte Carlo Simulation", type="primary", key="run_monte_carlo_btn"):
        try:
            st.session_state.mc_lead_time_run = {
                "demand": calc.simulate_lead_time_demand(mean_demand, std_demand, lead_time_days, trials, mc_seed),
                "exact_p95": calc.lead_time_demand_level(mean_demand, std_demand, lead_time_days, 95),
                "inputs": f"{trials:,} trials, mean {mean_demand:g} and SD {std_demand:g} units a day, lead time {lead_time_days:g} days, seed {mc_seed}",
            }
            log_audit(st.session_state.current_user, "Executed Monte Carlo Simulation")
        except ValueError as exc:
            st.session_state.pop("mc_lead_time_run", None)
            st.error(str(exc))

    if "mc_lead_time_run" in st.session_state:
        simulated_demands = st.session_state.mc_lead_time_run["demand"]
        p95, p99 = np.percentile(simulated_demands, 95), np.percentile(simulated_demands, 99)
        mean_val, std_val = np.mean(simulated_demands), np.std(simulated_demands, ddof=1)
        st.caption(f"Simulated: {st.session_state.mc_lead_time_run['inputs']}.")

        m_col1, m_col2, m_col3, m_col4 = st.columns(4)
        m_col1.metric("Mean Demand over Lead Time", f"{mean_val:,.1f} units")
        m_col2.metric("Standard Deviation", f"{std_val:,.1f} units")
        m_col3.metric("Reorder Point for 95% Cover", f"{p95:,.1f} units", delta=f"Safety stock {p95 - mean_val:,.1f}", delta_color="off")
        m_col4.metric("Reorder Point for 99% Cover", f"{p99:,.1f} units", delta=f"Safety stock {p99 - mean_val:,.1f}", delta_color="off")
        st.caption(f"Daily demand is treated as normal and independent, so the spread grows with the square root of the lead time. The exact 95% value under those assumptions is {st.session_state.mc_lead_time_run['exact_p95']:,.1f} units.")

        st.markdown("---")

        fig_mc = px.histogram(
            x=simulated_demands,
            nbins=60,
            marginal="box", 
            color_discrete_sequence=["#1f77b4"],
            title=f"<b>Simulated Demand over the Lead Time ({len(simulated_demands):,} trials)</b>",
            labels={"x": "Total Demand over Lead Time (Units)", "y": "Frequency Count"}
        )

        # Add visual reference lines for key risk thresholds
        fig_mc.add_vline(x=p95, line_dash="dash", line_color="#ff7f0e", annotation_text=f"95th Pct: {p95:.1f}", annotation_position="top right")
        fig_mc.add_vline(x=p99, line_dash="dash", line_color="#d62728", annotation_text=f"99th Pct: {p99:.1f}", annotation_position="top left")
        fig_mc.add_vline(x=mean_val, line_dash="solid", line_color="#2ca02c", annotation_text=f"Mean: {mean_val:.1f}", annotation_position="top")

        fig_mc.update_layout(
            template="plotly_white",
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(family="sans-serif", size=12),
            margin=dict(t=50, b=30, l=40, r=40),
            hovermode="x unified"
        )

        st.plotly_chart(fig_mc, use_container_width=True)

        # Download option for the simulation dataset
        sim_df = pd.DataFrame({"Simulated_Demand_Units": simulated_demands})
        csv_data = safe_csv(sim_df, index=False).encode('utf-8')
        st.download_button(
            label="📥 Download Full Monte Carlo Simulation Dataset (CSV)",
            data=csv_data,
            file_name=release_file_name("monte_carlo_demand_simulation.csv"),
            mime="text/csv",
            key="download_mc_csv_btn"
        )

# =========================================================
# INTERACTIVE WAREHOUSE HEATMAP & PICK-PATH GRID (Fixed & Enhanced)
# =========================================================
elif mod == "Warehouse Heatmap":
    st.header("🗄️ Warehouse Pick Heatmap")
    st.markdown("See which aisles and racks take the most picks. The grid starts with simulated picks. Type or paste your own counts over them for a real picture.")

    # Control panel for customizing heatmap simulation parameters
    h_col1, h_col2, h_col3 = st.columns(3)
    with h_col1:
        lam_val = st.slider("Mean Simulated Picks per Location", 5, 40, 18, 1, key="wh_lambda_slider")
    with h_col3:
        heat_seed = st.number_input("Random Seed", 0, 999999, 42, key="wh_heat_seed")
    with h_col2:
        color_theme = st.selectbox("Heatmap Color Theme", ["Viridis", "Plasma", "Turbo", "Cividis", "Inferno"], key="wh_color_theme")

    # Safely execute audit logging if available
    if "log_audit" in globals() and "current_user" in st.session_state:
        try:
            log_audit(st.session_state.current_user, "Viewed Warehouse Heatmap Matrix")
        except Exception:
            pass

    simulated_picks = np.random.default_rng(int(heat_seed)).poisson(lam=lam_val, size=(10, 10))
    pivot_df = st.data_editor(
        pd.DataFrame(simulated_picks, index=[f"Rack {i}" for i in range(10)], columns=[f"Aisle {i}" for i in range(10)]),
        use_container_width=True, key=f"wh_pick_grid_{lam_val}_{heat_seed}",
    ).apply(pd.to_numeric, errors="coerce").fillna(0)
    picks_are_simulated = bool((pivot_df.to_numpy() == simulated_picks).all())
    data_note = "Simulated picks" if picks_are_simulated else "Your picks, with simulated values where you left them"
    grid_df = pivot_df.rename_axis("Rack").reset_index().melt(id_vars="Rack", var_name="Aisle", value_name="Picks")[["Aisle", "Rack", "Picks"]]

    peak = grid_df.loc[grid_df["Picks"].idxmax()]
    m1, m2, m3 = st.columns(3)
    m1.metric("Total Picks", f"{grid_df['Picks'].sum():,.0f}", delta=data_note, delta_color="off")
    m2.metric("Busiest Location", f"{peak['Aisle']}, {peak['Rack']}", delta=f"{peak['Picks']:,.0f} picks", delta_color="off")
    m3.metric("Average per Location", f"{grid_df['Picks'].mean():.1f} picks")

    st.markdown("---")

    # Stunning Matrix Heatmap using Plotly imshow for precise grid mapping
    fig_heat = px.imshow(
        pivot_df,
        labels=dict(x="Warehouse Aisle Index", y="Rack Vertical Level", color="Pick Frequency"),
        color_continuous_scale=color_theme,
        aspect="auto",
        title=f"<b>Picks by Aisle and Rack ({data_note})</b>"
    )

    fig_heat.update_traces(hovertemplate="<b>%{x}</b><br><b>%{y}</b><br>Pick Frequency: <b>%{z}</b> operations<extra></extra>")
    fig_heat.update_layout(
        template="plotly_white",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="sans-serif", size=12),
        margin=dict(t=50, b=30, l=40, r=40),
        coloraxis_colorbar=dict(title="Pick Volume")
    )

    st.plotly_chart(fig_heat, use_container_width=True)

    top_locations = grid_df.nlargest(3, "Picks")
    st.info("Busiest locations: " + "; ".join(f"{row['Aisle']}, {row['Rack']} ({row['Picks']:,.0f})" for _, row in top_locations.iterrows()) + ". Travel distance and congestion are not modelled.")

    # CSV Dataset Download Button
    csv_heat = safe_csv(grid_df, index=False).encode('utf-8')
    st.download_button(
        label="📥 Download Pick Grid (CSV)",
        data=csv_heat,
        file_name=release_file_name("warehouse_pick_heatmap_data.csv"),
        mime="text/csv",
        key="download_heatmap_csv_btn"
    )

# =====================================================================
# NEW MODULE 3: AUTOMATED SENSITIVITY ANALYSIS (TORNADO CHARTS)
# =====================================================================

if mod == "Sensitivity Analysis":
    st.header("🌪️ Cost Sensitivity (Tornado Chart)")
    st.markdown("See how much your total cost changes when one cost driver moves and the others stay the same.")
    st.caption("The table starts with sample data. Enter your own annual costs, how far each could swing, and how much of it moves with volume.")

    cost_table = _editable_table(pd.DataFrame([
        {"Cost component": "Transport", "Annual cost ($)": 50000.0, "Swing (+/- %)": 20.0, "Moves with volume (%)": 100.0},
        {"Cost component": "Labor", "Annual cost ($)": 35000.0, "Swing (+/- %)": 10.0, "Moves with volume (%)": 60.0},
        {"Cost component": "Warehouse", "Annual cost ($)": 40000.0, "Swing (+/- %)": 15.0, "Moves with volume (%)": 0.0},
        {"Cost component": "Packaging and other", "Annual cost ($)": 20000.0, "Swing (+/- %)": 10.0, "Moves with volume (%)": 80.0},
    ]), "sensitivity_costs")
    demand_swing = st.slider("Demand Volume Swing (+/- %)", 0, 50, 15, key="sensitivity_demand_swing")

    try:
        sensitivity = calc.cost_sensitivity(cost_table.to_dict("records"), demand_swing)
    except ValueError as exc:
        st.error(str(exc))
    else:
        base_cost = float(cost_table["Annual cost ($)"].sum())
        largest = sensitivity.iloc[-1]
        m_s1, m_s2, m_s3 = st.columns(3)
        m_s1.metric("Baseline Annual Cost", f"${base_cost:,.0f}")
        m_s2.metric("Largest Driver", str(largest["Driver"]), delta=f"+/- ${largest['Cost change ($)']:,.0f}", delta_color="off")
        m_s3.metric("As a Share of Baseline", f"{100 * largest['Cost change ($)'] / base_cost:.1f}%" if base_cost else "Not available")

        st.markdown("---")
        tornado_df = pd.concat([
            sensitivity.assign(Direction="Increase"),
            sensitivity.assign(Direction="Decrease", **{"Cost change ($)": -sensitivity["Cost change ($)"]}),
        ], ignore_index=True)
        fig_tornado = px.bar(
            tornado_df, x="Cost change ($)", y="Driver", color="Direction", orientation="h", barmode="relative",
            title="Change in Annual Cost, One Driver at a Time",
            category_orders={"Driver": sensitivity["Driver"].tolist()[::-1]},
        )
        fig_tornado.update_layout(height=480, margin=dict(l=20, r=20, t=40, b=20))
        st.plotly_chart(fig_tornado, use_container_width=True)
        st.caption("Each change is a straight percentage of the cost entered. Drivers moving together, step costs and price breaks are not modelled.")

        with st.expander("📋 View the numbers behind the chart"):
            st.dataframe(sensitivity, use_container_width=True, hide_index=True)
# =========================================================
# MODULE: WEBHOOK & SLACK/TEAMS ALERT INTEGRATION
# =========================================================
if mod == "Webhook Alerts":
    st.header("🔔 Webhook Alert Builder")
    st.markdown("Build the message for a Slack, Microsoft Teams or other webhook, then copy it into your own tool.")
    st.info("Shoir-IE does not send webhooks. Nothing on this page leaves the app, and no alert is triggered automatically.")

    col_wh1, col_wh2 = st.columns(2)
    with col_wh1:
        channel_type = st.selectbox("Message Format", ["Slack", "Microsoft Teams", "Plain JSON"], key="webhook_format")
        alert_trigger = st.selectbox("Event", ["Stockout Risk Breached", "Critical Route Delayed", "Inventory Threshold Exceeded", "Sensor Alert"], key="webhook_event")
        payload_priority = st.select_slider("Priority", options=["Low", "Medium", "High", "Critical"], value="High", key="webhook_priority")
        alert_details = st.text_area("Details", placeholder="What happened, where, and who should act", key="webhook_details")

    with col_wh2:
        alert_text = f"[{payload_priority}] {alert_trigger}" + (f": {alert_details.strip()}" if alert_details.strip() else "")
        if channel_type == "Plain JSON":
            webhook_payload = {"event": alert_trigger, "priority": payload_priority, "details": alert_details.strip(), "created_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")}
        else:
            webhook_payload = {"text": alert_text}
        payload_text = json.dumps(webhook_payload, indent=2, ensure_ascii=False)
        st.markdown("**JSON body to copy**")
        st.code(payload_text, language="json")
        st.download_button("📥 Download JSON", payload_text.encode("utf-8"), "webhook_payload.json", "application/json", key="webhook_json_btn")
        st.caption("Send it as an HTTP POST with the header Content-Type: application/json. Keep your webhook address private: anyone who has it can post to your channel.")

# =========================================================
# MODULE 5: MULTI-CRITERIA SUPPLIER RISK SCORING MATRIX
# =========================================================
elif mod == "Supplier Risk Matrix":
    st.markdown("<h1 style='text-align: center; color: #1E3ABA;'>🛡️ Supplier Comparison Matrix</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: #6474BB;'>Rank suppliers on unit cost, lead time, carbon and geopolitical risk with weights that you set.</p>", unsafe_allow_html=True)
    st.markdown("---")

    # Initialize session state for suppliers if not present
    if "supplier_list_state" not in st.session_state:
        st.session_state.supplier_list_state = [
            {"Supplier": "Global Minerals Ltd", "Unit Cost ($)": 45.0, "Lead Time (Days)": 5, "Carbon Score (kg CO2)": 120, "Geopolitical Risk (1-10)": 2},
            {"Supplier": "Apex Logistics Hub", "Unit Cost ($)": 52.5, "Lead Time (Days)": 3, "Carbon Score (kg CO2)": 95, "Geopolitical Risk (1-10)": 4},
            {"Supplier": "Delta Freight Corp", "Unit Cost ($)": 41.0, "Lead Time (Days)": 7, "Carbon Score (kg CO2)": 140, "Geopolitical Risk (1-10)": 1},
            {"Supplier": "Omega Industrial Co", "Unit Cost ($)": 48.0, "Lead Time (Days)": 4, "Carbon Score (kg CO2)": 110, "Geopolitical Risk (1-10)": 3}
        ]

    # Dynamic Weight Sliders
    st.markdown("##### **⚙️ Dynamic Scoring Weight Customization**")
    col_sw1, col_sw2, col_sw3, col_sw4 = st.columns(4)
    with col_sw1:
        w_cost_val = st.slider("Cost Weight", 0, 100, 40, step=5, key="supplier_weight_cost")
    with col_sw2:
        w_lead_val = st.slider("Lead Time Weight", 0, 100, 25, step=5, key="supplier_weight_lead")
    with col_sw3:
        w_carbon_val = st.slider("Carbon Weight", 0, 100, 15, step=5, key="supplier_weight_carbon")
    with col_sw4:
        w_geo_val = st.slider("Geopolitical Weight", 0, 100, 20, step=5, key="supplier_weight_geo")
    st.caption(
        "On each criterion the best supplier in this list scores 100 and the worst scores 0; lower is better for all four. "
        "The result is the weighted average. Scores compare the suppliers listed here with each other, so adding or removing one can change them all."
    )

    st.markdown("---")
    st.markdown("##### **📝 Suppliers** (starts with sample data; type your own values over it)")
    
    edited_supp_df = _editable_table(pd.DataFrame(st.session_state.supplier_list_state), "supplier_records")
    st.session_state.supplier_list_state = edited_supp_df.to_dict('records')

    work_df = None
    if not edited_supp_df.empty:
        try:
            work_df = calc.rank_suppliers(
                edited_supp_df.to_dict("records"),
                dict(zip(calc.SUPPLIER_CRITERIA, (w_cost_val, w_lead_val, w_carbon_val, w_geo_val))),
            )
            work_df["Weighted Score"] = work_df["Weighted Score"].round(1)
        except ValueError as exc:
            st.error(str(exc))

    if work_df is not None:
        # Executive KPI Metrics Row
        st.markdown("---")
        m1, m2, m3, m4 = st.columns(4)
        top_supplier = work_df.iloc[0]["Supplier"] if len(work_df) > 0 else "N/A"
        top_score = work_df.iloc[0]["Weighted Score"] if len(work_df) > 0 else 0
        avg_score = work_df["Weighted Score"].mean() if len(work_df) > 0 else 0
        best_cost = work_df["Unit Cost ($)"].min() if len(work_df) > 0 else 0

        m1.metric("🏆 Highest Score", top_supplier, delta=f"Score {top_score:.1f} of 100", delta_color="off")
        m2.metric("📊 Average Composite Score", f"{avg_score:.1f}", delta="This list", delta_color="off")
        m3.metric("💲 Lowest Unit Cost", f"${best_cost:,.2f}", delta=str(work_df.loc[work_df["Unit Cost ($)"].idxmin(), "Supplier"]), delta_color="off")
        m4.metric("🏢 Suppliers Compared", len(work_df))

        st.markdown("---")
        st.markdown("##### **📊 Comprehensive Supplier Evaluation & Ranking Visualizer**")

        # Stunning Plotly Bar Chart
        fig_sup = px.bar(
            work_df, 
            x="Supplier", 
            y="Weighted Score", 
            color="Weighted Score",
            text="Weighted Score",
            title="Weighted Supplier Score (0-100, higher is better)", 
            color_continuous_scale="Viridis",
            template="plotly_white"
        )
        fig_sup.update_traces(texttemplate='%{text:.1f}', textposition='outside')
        fig_sup.update_layout(
            xaxis_title="Supplier Entity",
            yaxis_title="Composite Weighted Score",
            uniformtext_minsize=8, 
            uniformtext_mode='hide',
            title_font=dict(size=18, family="sans-serif", color="#1E3ABA")
        )
        st.plotly_chart(fig_sup, use_container_width=True)

        # Secondary Advanced Analytics Chart (Cost vs Carbon with Sizing)
        fig_scatter = px.scatter(
            work_df, 
            x="Unit Cost ($)", 
            y="Carbon Score (kg CO2)", 
            size=work_df["Weighted Score"] + 5,
            color="Supplier",
            hover_name="Supplier",
            title="Unit Cost and Carbon (larger bubble = higher score)",
            template="plotly_white"
        )
        st.plotly_chart(fig_scatter, use_container_width=True)
    elif edited_supp_df.empty:
        st.warning("Please add at least one supplier entry in the data editor above.")

elif mod == "FastAPI Gateway":
    st.header("🔌 FastAPI Request Builder")
    st.markdown("Build a request for your own FastAPI service and copy it.")
    st.info("Shoir-IE does not run this API and sends no request from this page, so there is no response to show. Run the command against your own service. To solve a network here, use MILP Solvers.")

    col_api1, col_api2 = st.columns(2)
    with col_api1:
        api_base = st.text_input("Base Address of Your Service", value="http://localhost:8000", key="api_base_address")
        endpoint_url = st.selectbox("Example Endpoint", ["POST /api/v1/optimize", "GET /api/v1/status", "POST /api/v1/simulate-disruption"], key="api_example_endpoint")
        if "optimize" in endpoint_url:
            api_supply_a = st.number_input("Supply Node A Capacity", value=1200.0, step=50.0)
            api_supply_b = st.number_input("Supply Node B Capacity", value=1800.0, step=50.0)
            request_body = {"supply_a": api_supply_a, "supply_b": api_supply_b}
        elif "status" in endpoint_url:
            request_body = None
        else:
            disruption_severity = st.slider("Disruption Severity (1-10)", 1, 10, 5)
            request_body = {"disruption_level": disruption_severity, "target_region": "Sector-7"}

    with col_api2:
        api_method, api_path = endpoint_url.split()
        api_command = f"curl -X {api_method} {shlex.quote(api_base.rstrip('/') + api_path)}"
        if request_body is not None:
            api_command += f" \\\n  -H 'Content-Type: application/json' \\\n  -d {shlex.quote(json.dumps(request_body))}"
        st.markdown("**Command to copy**")
        st.code(api_command, language="bash")
        st.caption("The endpoint names and fields are examples. Use the ones that your service defines.")

if mod == "Scenarios":
    st.header("🔀 What-If Scenario Comparison")
    st.markdown("Compare a scenario with your baseline. All results come from the values you enter. Nothing here predicts whether a target can be reached.")
    st.caption("The starting numbers are sample data. Replace them with your own.")

    score_columns = ["Metric", "Weight", "Baseline score (0-100)", "Scenario score (0-100)"]
    score_table = _editable_table(pd.DataFrame([
        ["Cost efficiency", 25.0, 75.0, 88.0],
        ["Carbon performance", 20.0, 60.0, 79.0],
        ["Risk mitigation", 20.0, 65.0, 73.0],
        ["Service level", 20.0, 85.0, 94.0],
        ["Lead time", 15.0, 70.0, 91.0],
    ], columns=score_columns), "scenario_scores")

    col_s1, col_s2 = st.columns(2)
    with col_s1:
        base_annual_cost = st.number_input("Baseline Annual Cost ($)", 0.0, value=1000000.0, step=10000.0, key="scenario_base_cost")
        cost_reduction = st.number_input("Expected Cost Change (%)", -100.0, 100.0, -5.0, 0.5, key="scenario_cost_change", help="Negative means cheaper than the baseline.")
    with col_s2:
        base_annual_carbon = st.number_input("Baseline Emissions (t CO2e a year)", 0.0, value=1500.0, step=10.0, key="scenario_base_carbon")
        carbon_change = st.number_input("Expected Emissions Change (%)", -100.0, 100.0, -10.0, 0.5, key="scenario_carbon_change", help="Negative means lower than the baseline.")

    st.markdown("---")
    st.subheader("📊 Scenario against Baseline")
    m1, m2, m3 = st.columns(3)
    score_values = score_table[score_columns[1:]].apply(pd.to_numeric, errors="coerce")
    if score_values.empty or score_values.isna().any().any() or score_values.lt(0).any().any() or score_values.iloc[:, 1:].gt(100).any().any() or score_values["Weight"].sum() <= 0:
        st.error("Give every row a weight of zero or more and two scores from 0 to 100, with at least one weight above zero.")
    else:
        base_index, scenario_index = (float((score_values["Weight"] * score_values[column]).sum() / score_values["Weight"].sum()) for column in score_columns[2:])
        m1.metric("Weighted Score", f"{scenario_index:.1f} / 100", delta=f"{scenario_index - base_index:+.1f} against {base_index:.1f}")
        comparison_df = score_table.rename(columns={score_columns[2]: "Baseline", score_columns[3]: "Scenario"})
        fig_scen = px.bar(
            comparison_df, x="Metric", y=["Baseline", "Scenario"],
            barmode="group", title="Baseline and Scenario Scores", labels={"value": "Score (0-100)", "variable": ""},
            color_discrete_sequence=["#6c757d", "#1f77b4"]
        )
        st.plotly_chart(fig_scen, use_container_width=True)
    m2.metric("Annual Cost", f"${base_annual_cost * (1 + cost_reduction / 100):,.0f}", delta=f"{base_annual_cost * cost_reduction / 100:+,.0f} $", delta_color="inverse")
    m3.metric("Annual Emissions", f"{base_annual_carbon * (1 + carbon_change / 100):,.1f} t CO2e", delta=f"{base_annual_carbon * carbon_change / 100:+,.1f} t", delta_color="inverse")

    # =========================================================
# CORE INDUSTRIAL ENGINEERING SUITE (Stunning & Enhanced)
# =========================================================
if mod == "Core IE Tools":
  st.markdown(
      "<h1 style='text-align: center; color:"
      " #1E3A8A;'>⚙️ Advanced Core Industrial Engineering Suite</h1>",
      unsafe_allow_html=True,
  )
  st.markdown(
      "<p style='text-align: center; color: #64748B;'>Precision modeling for"
      " inventory optimization and manufacturing asset performance.</p>",
      unsafe_allow_html=True,
  )
  st.markdown("---")

  ie_sub1, ie_sub2 = st.tabs([
      "📊 Economic Order Quantity (EOQ) Engine",
      "⚡ Overall Equipment Effectiveness (OEE)",
  ])

  with ie_sub1:
    st.subheader("📦 Inventory Optimization & EOQ Modeling")
    col1, col2 = st.columns([1, 1], gap="large")

    with col1:
      st.markdown("##### **Input Parameters**")
      eoq_d = st.number_input(
          "Annual Demand ($D$ - units/yr)",
          min_value=1.0,
          value=12000.0,
          step=500.0,
      )
      eoq_s = st.number_input(
          "Ordering Cost per Order ($S$ - $)",
          min_value=0.1,
          value=55.0,
          step=5.0,
      )
      eoq_h = st.number_input(
          "Holding Cost per Unit/Year ($H$ - $)",
          min_value=0.01,
          value=3.25,
          step=0.25,
      )
      calc_eoq = st.button(
          "🚀 Calculate Optimal Batch Size",
          type="primary",
          use_container_width=True,
      )

    with col2:
      st.markdown("##### **Optimization Analytics & Results**")
      # Compute EOQ metrics
      eoq_val = math.sqrt((2 * eoq_d * eoq_s) / eoq_h)
      optimal_orders = eoq_d / eoq_val
      total_annual_cost = (eoq_d / eoq_val) * eoq_s + (eoq_val / 2) * eoq_h
      cycle_time = 365 / optimal_orders

      m1, m2 = st.columns(2)
      m1.metric(
          "Optimal Order Quantity",
          f"{eoq_val:,.1f} units",
          delta="Min Cost Point",
      )
      m2.metric(
          "Total Annual Cost",
          f"${total_annual_cost:,.2f}",
          delta="Holding + Ordering",
          delta_color="inverse",
      )

      m3, m4 = st.columns(2)
      m3.metric(
          "Orders / Year", f"{optimal_orders:.1f} orders", delta="Frequency"
      )
      m4.metric(
          "Cycle Time", f"{cycle_time:.1f} days", delta="Replenishment"
      )

      # Generate EOQ Cost Trade-off Curve
      import numpy as np
      import plotly.express as px

      order_sizes = np.linspace(max(100, eoq_val * 0.2), eoq_val * 2.5, 100)
      holding_costs = (order_sizes / 2) * eoq_h
      ordering_costs = (eoq_d / order_sizes) * eoq_s
      total_costs = holding_costs + ordering_costs

      cost_df = pd.DataFrame({
          "Order Quantity": order_sizes,
          "Holding Cost": holding_costs,
          "Ordering Cost": ordering_costs,
          "Total Cost": total_costs,
      })

      fig_eoq = px.line(
          cost_df,
          x="Order Quantity",
          y=["Holding Cost", "Ordering Cost", "Total Cost"],
          title="<b>EOQ Cost Trade-off Curve</b>",
          labels={"value": "Cost ($)", "variable": "Cost Component"},
      )
      fig_eoq.add_vline(
          x=eoq_val,
          line_dash="dash",
          line_color="red",
          annotation_text=f"EOQ: {eoq_val:.1f}",
      )
      fig_eoq.update_layout(
          template="plotly_white",
          plot_bgcolor="rgba(0,0,0,0)",
          paper_bgcolor="rgba(0,0,0,0)",
          margin=dict(t=40, b=20, l=20, r=20),
      )
      st.plotly_chart(fig_eoq, use_container_width=True)

  with ie_sub2:
    st.subheader("⚡ Overall Equipment Effectiveness (OEE)")
    col_a, col_b = st.columns([1, 1], gap="large")

    with col_a:
      st.markdown("##### **Manufacturing Loss Parameters**")
      avail = st.slider(
          "Availability (%)", 50.0, 100.0, 92.5, format="%.1f%%"
      )
      perf = st.slider("Performance (%)", 50.0, 100.0, 88.0, format="%.1f%%")
      qual = st.slider("Quality (%)", 50.0, 100.0, 96.5, format="%.1f%%")

      st.info(
          "💡 **OEE Standard Formula:** $\\text{Availability} \\times"
          " \\text{Performance} \\times \\text{Quality}$"
      )

    with col_b:
      oee_val = (avail / 100.0) * (perf / 100.0) * (qual / 100.0) * 100.0

      st.markdown("##### **OEE Scorecard & Benchmark**")
      delta_color = "normal" if oee_val >= 85 else "inverse"
      st.metric(
          "Overall Equipment Effectiveness",
          f"{oee_val:.2f}%",
          delta=f"{oee_val - 85:+.1f}% vs World Class (85%)",
          delta_color=delta_color,
      )

      sub1, sub2, sub3 = st.columns(3)
      sub1.metric("Availability", f"{avail:.1f}%")
      sub2.metric("Performance", f"{perf:.1f}%")
      sub3.metric("Quality", f"{qual:.1f}%")

      # Plotly Astonishing Gauge Chart for OEE
      import plotly.graph_objects as go

      fig_gauge = go.Figure(
          go.Indicator(
              mode="gauge+number+delta",
              value=oee_val,
              domain={"x": [0, 1], "y": [0, 1]},
              title={
                  "text": "<b>Plant OEE Performance Index</b>",
                  "font": {"size": 18},
              },
              delta={"reference": 85.0, "increasing": {"color": "green"}},
              gauge={
                  "axis": {
                      "range": [0, 100],
                      "tickwidth": 1,
                      "tickcolor": "darkblue",
                  },
                  "bar": {"color": "#1E3A8A"},
                  "bgcolor": "white",
                  "borderwidth": 2,
                  "bordercolor": "gray",
                  "steps": [
                      {"range": [0, 60], "color": "#FEE2E2"},
                      {"range": [60, 85], "color": "#FEF3C7"},
                      {"range": [85, 100], "color": "#DCFCE7"},
                  ],
                  "threshold": {
                      "line": {"color": "red", "width": 4},
                      "thickness": 0.75,
                      "value": 85,
                  },
              },
          )
      )
      fig_gauge.update_layout(
          height=260,
          margin=dict(t=30, b=10, l=20, r=20),
          paper_bgcolor="rgba(0,0,0,0)",
      )
      st.plotly_chart(fig_gauge, use_container_width=True)

# =========================================================
# ENTERPRISE STATE & DATA PERSISTENCE SUITE
# =========================================================
elif mod == "Persistence":
    st.header("💾 Saved Workspace")
    st.markdown("Save your workspace, open the last saved version, and see what you have done in this app.")
    render_persistence_extension(st.session_state.current_user)

    st.markdown("---")
    st.subheader("📜 Your Recent Activity")
    try:
        with sqlite3.connect("enterprise_full_workspace.db") as audit_conn:
            own_activity = pd.read_sql_query(
                "SELECT timestamp AS 'Time (UTC)', action AS 'Action' FROM audit_trail WHERE user = ? ORDER BY id DESC LIMIT 200",
                audit_conn, params=(st.session_state.current_user,),
            )
    except (sqlite3.Error, pd.errors.DatabaseError):
        own_activity = pd.DataFrame()
    if own_activity.empty:
        st.info("No activity is recorded for your account since the app last restarted.")
    else:
        st.dataframe(own_activity, use_container_width=True, hide_index=True)
        st.download_button("📥 Download Activity (CSV)", safe_csv(own_activity, index=False).encode("utf-8"), release_file_name("my_activity.csv"), "text/csv", key="download_audit_csv_btn")
    st.caption("The list shows your own actions only, newest first, up to 200. It is kept on this server and is cleared when the app is redeployed, so download it if you need a record.")

# =========================================================
# AGENTIC WORKFLOWS: a workflow plan to export, nothing runs
# =========================================================
elif mod == "Agentic Workflows":
    st.header("🤖 Agentic Workflow Planner")
    st.markdown("Write down a multi-step workflow: what each step does, which module it uses and who approves it.")
    st.info("No agent runs from this page, and saving a plan changes nothing in your data. To run steps on your data now, use AI Copilot, or open the module named in each step.")

    workflow_name = st.text_input("Workflow Name", value="Safety stock review", key="agentic_workflow_name")
    workflow_goal = st.text_area("Goal", value="Check safety stock by warehouse and flag items with long lead times.", key="agentic_workflow_goal")
    workflow_rule = st.selectbox("Approval Rule", ["A person approves every step", "A person approves steps that change data", "A person reviews the result at the end"], key="agentic_workflow_rule")

    st.markdown("**Steps** (starts with sample steps)")
    workflow_steps = _editable_table(pd.DataFrame([
        ["Clean the demand file", "Excel Data Cleaning & Import", "Planner"],
        ["Calculate safety stock", "MEIO Matrix", "Planner"],
        ["Review the results and update the plan", "Inventory Playback", "Supply chain manager"],
    ], columns=["Step", "Module", "Approved by"]), "agentic_workflow_steps")

    workflow_plan = {
        "name": workflow_name, "goal": workflow_goal, "approval_rule": workflow_rule,
        "steps": workflow_steps.fillna("").to_dict("records"),
        "status": "Plan only. No step has been run.",
    }
    st.download_button("📥 Download Workflow Plan (JSON)", json.dumps(workflow_plan, indent=2, ensure_ascii=False).encode("utf-8"), "workflow_plan.json", "application/json", key="agentic_plan_btn")

# =========================================================
# ADMIN PANEL MODULE (Inside main workspace, after authentication)
# =========================================================
if mod == "Admin Panel":
    st.header("🔒 Security Admin Panel & Ticket Management")
    
    if not st.session_state.get("authenticated", False) or not is_admin:
        st.error("Access Denied: The Admin Panel is exclusively restricted to administrator 'sho'.")
    else:
        st.success("Welcome, Administrator sho! Full administrative controls unlocked.")
        from shoir_operations import render_operations_panel
        render_operations_panel()

        def _shoir_force_admin_relogin() -> None:
            # A stale server token must never be retried from a cached admin panel.
            # Preserve the in-memory workspace, but remove only authentication identity.
            st.session_state["_shoir_admin_session_expired_notice"] = True
            st.session_state.pop("_shoir_notices", None)  # What was said to the administrator is not for the next sign-in.
            for _auth_key in (
                "authenticated",
                "current_user",
                "user_role",
                "user_tier",
                "user_email",
                "subscription_expires_at",
                "remote_session_token",
            ):
                st.session_state.pop(_auth_key, None)
            st.rerun()

        st.subheader("📥 Pending Payment & Ticket Requests")
        
        # Connect to database and load pending payments
        conn = sqlite3.connect("enterprise_full_workspace.db")
        cursor = conn.cursor()
        
        # Ensure pending_payments table exists
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pending_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                password TEXT,
                email TEXT,
                tier TEXT,
                payment_method TEXT,
                transaction_id TEXT,
                screenshot_path TEXT,
                status TEXT,
                timestamp TEXT
            )
        ''')

        # Auto-migrate: add password column if this table pre-dates it
        try:
            cursor.execute("ALTER TABLE pending_payments ADD COLUMN password TEXT")
        except sqlite3.OperationalError:
            pass
        for _column, _definition in (
            ("request_type", "TEXT DEFAULT 'New'"),
            ("terms_accepted", "INTEGER NOT NULL DEFAULT 0"),
            ("terms_version", "TEXT"),
            ("privacy_policy_version", "TEXT"),
            ("refund_policy_version", "TEXT"),
            ("cookie_policy_version", "TEXT"),
            ("accepted_at", "TEXT"),
            ("remote_request_id", "INTEGER"),
            ("referral_code", "TEXT"),
        ):
            try:
                cursor.execute(f"ALTER TABLE pending_payments ADD COLUMN {_column} {_definition}")
            except sqlite3.OperationalError:
                pass
        
        # Robust migration check for license_codes: Drop and recreate cleanly if 'id' column is missing
        cursor.execute("PRAGMA table_info(license_codes);")
        columns = [col[1] for col in cursor.fetchall()]
        if columns and 'id' not in columns:
            cursor.execute("DROP TABLE license_codes;")
            conn.commit()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS license_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE,
                tier TEXT,
                duration_days INTEGER DEFAULT 30,
                is_used INTEGER DEFAULT 0,
                created_at TEXT
            )
        ''')
        conn.commit()
        
        if _durable_accounts_ready and st.session_state.get("current_user","").lower() == "sho":
            try:
                remote_pending = edge_admin_list_requests(
                    st.session_state.get("current_user",""),
                    st.session_state.get("remote_session_token",""),
                )
                _remote_queue_request_ids = []
                for _remote_queue_item in remote_pending:
                    try:
                        _remote_queue_id = int(_remote_queue_item.get("id"))
                    except (TypeError, ValueError):
                        continue
                    if _remote_queue_id > 0:
                        _remote_queue_request_ids.append(_remote_queue_id)
            except Exception as _queue_exc:
                if "unauthorized session" in str(_queue_exc).casefold():
                    _shoir_force_admin_relogin()
                st.error(
                    "The live administrator queue could not be verified. "
                    "Cached requests are hidden and no approval action is available."
                )
                st.caption(f"Queue service diagnostic: {str(_queue_exc)[:180]}")
                conn.close()
                st.stop()

            try:
                for rp in remote_pending:
                    _remote_id = int(rp.get("id")) if rp.get("id") is not None else None
                    _existing_pending = cursor.execute(
                        "SELECT id, remote_request_id FROM pending_payments WHERE LOWER(username)=? AND COALESCE(transaction_id,'')=COALESCE(?, '') AND COALESCE(request_type,'New')=? AND status='Pending' LIMIT 1",
                        (str(rp.get("username","")).lower(), rp.get("transaction_id"), rp.get("request_type","New")),
                    ).fetchone()
                    _remote_terms_accepted = 1 if rp.get("terms_accepted") is True else 0
                    if not _existing_pending:
                        cursor.execute(
                            """
                            INSERT INTO pending_payments
                            (username,password,email,tier,payment_method,transaction_id,screenshot_path,status,timestamp,
                             request_type,terms_accepted,remote_request_id,terms_version,privacy_policy_version,
                             refund_policy_version,cookie_policy_version,accepted_at)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                rp.get("username",""),
                                "",
                                rp.get("email",""),
                                rp.get("tier",""),
                                rp.get("payment_method",""),
                                rp.get("transaction_id"),
                                rp.get("screenshot_path") or "",
                                "Pending",
                                str(rp.get("requested_at") or datetime.datetime.now(datetime.timezone.utc).isoformat()),
                                rp.get("request_type","New"),
                                _remote_terms_accepted,
                                _remote_id,
                                rp.get("terms_version"),
                                rp.get("privacy_policy_version"),
                                rp.get("refund_policy_version"),
                                rp.get("cookie_policy_version"),
                                rp.get("accepted_at"),
                            ),
                        )
                    else:
                        # Populate the exact server request id and consent metadata
                        # on legacy local mirrors without overwriting a newer local value.
                        cursor.execute(
                            """
                            UPDATE pending_payments
                               SET remote_request_id=COALESCE(remote_request_id, ?),
                                   terms_accepted=CASE WHEN ? = 1 THEN 1 ELSE terms_accepted END,
                                   terms_version=COALESCE(terms_version, ?),
                                   privacy_policy_version=COALESCE(privacy_policy_version, ?),
                                   refund_policy_version=COALESCE(refund_policy_version, ?),
                                   cookie_policy_version=COALESCE(cookie_policy_version, ?),
                                   accepted_at=COALESCE(accepted_at, ?)
                             WHERE id=?
                            """,
                            (
                                _remote_id,
                                _remote_terms_accepted,
                                rp.get("terms_version"),
                                rp.get("privacy_policy_version"),
                                rp.get("refund_policy_version"),
                                rp.get("cookie_policy_version"),
                                rp.get("accepted_at"),
                                int(_existing_pending[0]),
                            ),
                        )
                conn.commit()
            except Exception as _queue_sync_exc:
                st.error("The live request list was received but could not be synchronized locally. No approval actions are available until the queue refresh succeeds.")
                st.caption(f"Queue synchronization diagnostic: {str(_queue_sync_exc)[:180]}")
                conn.close()
                st.stop()

        if _durable_accounts_ready and st.session_state.get("current_user", "").strip().lower() == "sho":
            # The Edge queue is authoritative. Never show an old SQLite mirror
            # unless its exact server request ID is still Pending right now.
            if _remote_queue_request_ids:
                _remote_queue_placeholders = ",".join("?" for _ in _remote_queue_request_ids)
                pending_df = pd.read_sql(
                    f"SELECT * FROM pending_payments WHERE status='Pending' AND remote_request_id IN ({_remote_queue_placeholders})",
                    conn,
                    params=_remote_queue_request_ids,
                )
            else:
                pending_df = pd.DataFrame()
        else:
            pending_df = pd.read_sql("SELECT * FROM pending_payments WHERE status = 'Pending'", conn)
        conn.close()
        
        if pending_df.empty:
            st.info("No pending payment verification requests at this time.")
        else:
            for idx, row in pending_df.iterrows():
                with st.expander(f"Request #{row['id']} - User: {row['username']} ({row['tier']})"):
                    col_p1, col_p2 = st.columns(2)
                    
                    with col_p1:
                        st.write(f"**Username:** {row['username']}")
                        st.write(f"**Email:** {row['email']}")
                        st.write(f"**Tier Requested:** {row['tier']}")
                        if normalize_tier(row["tier"]) == RESEARCH_PACK:
                            st.warning(
                                "This request names the Research Pack without a base plan, as earlier releases did. Approving it "
                                "opens everything up to Enterprise until it expires. Ask the customer to renew and choose a base "
                                "plan instead, unless that is what you agreed."
                            )
                        st.write(f"**Payment Method:** {row['payment_method']}")
                        st.write(f"**Submitted At:** {row['timestamp']}")
                        _request_reference = str(row.get("transaction_id") or "").strip()
                        st.write("**Transaction / Payment Reference:**")
                        if _request_reference:
                            st.code(_request_reference)
                        else:
                            st.warning("No transaction reference was recorded. Verify durable payment evidence before approval.")
                        
                        _proof_location = str(row.get("screenshot_path") or "").strip()
                        if _proof_location.startswith("storage://subscription-payment-proofs/"):
                            try:
                                _signed_proof = edge_admin_payment_proof_url(
                                    st.session_state.get("current_user", ""),
                                    st.session_state.get("remote_session_token", ""),
                                    _proof_location,
                                )
                                _proof_url = str(_signed_proof.get("signed_url") or "")
                                if not _proof_url:
                                    st.warning("Private payment receipt could not be previewed. Use the durable transaction reference above.")
                                elif _proof_location.lower().endswith(".pdf"):
                                    st.link_button("Open private payment receipt (expires in 5 minutes)", _proof_url)
                                else:
                                    st.image(_proof_url, caption="Private payment proof", width=250)
                            except Exception as _proof_exc:
                                st.warning("Private payment receipt could not be loaded for review.")
                                st.caption(f"Receipt access diagnostic: {type(_proof_exc).__name__}: {_proof_exc}")
                        elif _proof_location and is_receipt_file(_proof_location):
                            if os.path.splitext(_proof_location)[1].lower() == ".pdf":
                                try:
                                    with open(_proof_location, "rb") as _local_proof_file:
                                        _local_proof_bytes = _local_proof_file.read()
                                    st.download_button(
                                        "Download payment receipt",
                                        data=_local_proof_bytes,
                                        file_name=os.path.basename(_proof_location),
                                        mime="application/pdf",
                                        key=f"payment_proof_download_{row['id']}_{idx}",
                                    )
                                except OSError:
                                    st.warning("Local payment receipt could not be read.")
                            else:
                                try:
                                    st.image(_proof_location, caption="Uploaded Payment Proof", width=250)
                                except Exception:
                                    st.warning("The local payment receipt is not a readable image.")
                        elif _proof_location.startswith(("https://", "http://")):
                            if _proof_location.lower().split("?", 1)[0].endswith(".pdf"):
                                st.link_button("Open payment receipt", _proof_location)
                            else:
                                try:
                                    st.image(_proof_location, caption="Uploaded Payment Proof", width=250)
                                except Exception:
                                    st.warning("The linked payment receipt could not be previewed.")
                        elif _request_reference:
                            st.info("Receipt file is not available in this runtime; use the transaction reference above for manual verification.")
                        else:
                            st.warning("Payment screenshot file not found on disk.")
                    
                    with col_p2:
                        st.markdown("### Action Controls")
                        if st.button(f"✅ Approve & Send Code", key=f"approve_{row['id']}_{idx}"):
                            login_username = str(row["username"]).strip()
                            request_type = str(row.get("request_type", "New") or "New")
                            request_type = request_type if request_type in {"New", "Renewal"} else "New"
                            _remote_approval_result = None

                            if _durable_accounts_ready:
                                # The Edge Function is authoritative. Confirm the
                                # exact request is approved before making any local
                                # account changes or emailing a ticket code.
                                _remote_request_id_value = row.get("remote_request_id")
                                _approval_request_id = None
                                try:
                                    if _remote_request_id_value is not None and not pd.isna(_remote_request_id_value) and str(_remote_request_id_value).strip():
                                        _approval_request_id = int(_remote_request_id_value)
                                    _remote_approval_result = edge_admin_approve(
                                        str(st.session_state.get("current_user", "")),
                                        str(st.session_state.get("remote_session_token", "")),
                                        request_id=_approval_request_id,
                                        target_username=None if _approval_request_id is not None else login_username,
                                        request_type=request_type,
                                    )
                                    if (
                                        _remote_approval_result.get("ok") is not True
                                        or _remote_approval_result.get("status") != "Approved"
                                    ):
                                        st.error("The account service did not confirm approval. No local activation or ticket email was completed.")
                                        st.stop()
                                except Exception as _approval_exc:
                                    if "unauthorized session" in str(_approval_exc).casefold():
                                        _shoir_force_admin_relogin()
                                    st.error("The account service rejected or could not confirm approval. No local activation or ticket email was completed.")
                                    st.caption(f"Approval diagnostic: {str(_approval_exc)[:180]}")
                                    st.stop()
                            elif request_type == "New":
                                # Local-only fallback must obey the same current
                                # acceptance contract when no Edge backend is configured.
                                _local_acceptance_is_current = (
                                    row.get("terms_accepted") in (True, 1)
                                    and str(row.get("terms_version") or "") == TERMS_VERSION
                                    and str(row.get("privacy_policy_version") or "") == PRIVACY_POLICY_VERSION
                                    and str(row.get("refund_policy_version") or "") == REFUND_POLICY_VERSION
                                    and str(row.get("cookie_policy_version") or "") == COOKIE_POLICY_VERSION
                                    and bool(str(row.get("accepted_at") or "").strip())
                                )
                                if not _local_acceptance_is_current:
                                    st.error("This registration cannot be approved because current beta Terms and policy acceptance is missing. Ask the user to resubmit after reviewing the notices.")
                                    st.stop()

                            t_code = "SUB-" + "-".join("".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6)) for _ in range(3))
                            
                            conn = sqlite3.connect("enterprise_full_workspace.db")
                            cursor = conn.cursor()
                            cursor.execute("INSERT OR IGNORE INTO license_codes (code, tier, duration_days, is_used, created_at) VALUES (?, ?, 30, 0, datetime('now'))", (t_code, row['tier']))
                            # FIX: this used to be "INSERT OR REPLACE INTO enterprise_users
                            # (username, role, tier, email)". INSERT OR REPLACE deletes the
                            # whole existing row first, so re-approving (or approving a user
                            # who already had a profile row) silently wiped out their
                            # linkedin/github/about_me/affiliate_code columns. Upsert instead.
                            cursor.execute("INSERT OR IGNORE INTO enterprise_users (username) VALUES (?)", (row['username'],))
                            cursor.execute("""
                                UPDATE enterprise_users SET role = 'User', tier = ?, email = ?
                                WHERE username = ?
                            """, (row['tier'], row['email'], row['username']))
                            
                            # Create or renew the local mirror only after the authoritative
                            # remote request was approved above, if Edge mode is enabled.
                            login_password = str(row.get("password") or "")
                            now_dt = datetime.datetime.now(datetime.timezone.utc)

                            existing_local = cursor.execute(
                                "SELECT username,password,role,tier,email,created_at,subscription_expires_at FROM users WHERE LOWER(username)=? LIMIT 1",
                                (login_username.lower(),),
                            ).fetchone()

                            if request_type == "Renewal" and existing_local:
                                new_expiry = renewed_expiry(existing_local[6], 30, now_dt).isoformat()
                                if not login_password:
                                    login_password = existing_local[1]
                                cursor.execute(
                                    """
                                    UPDATE users
                                    SET role='User', tier=?, email=?, subscription_expires_at=?
                                    WHERE LOWER(username)=?
                                    """,
                                    (row["tier"], row["email"], new_expiry, login_username.lower()),
                                )
                            else:
                                new_expiry = (now_dt + datetime.timedelta(days=30)).isoformat()
                                if existing_local and not login_password:
                                    login_password = existing_local[1]
                                if existing_local:
                                    cursor.execute(
                                        """
                                        UPDATE users
                                        SET password=?, role='User', tier=?, email=?, subscription_expires_at=?
                                        WHERE LOWER(username)=?
                                        """,
                                        (login_password, row["tier"], row["email"], new_expiry, login_username.lower()),
                                    )
                                else:
                                    cursor.execute(
                                        """
                                        INSERT INTO users
                                        (username,password,role,tier,email,created_at,subscription_expires_at)
                                        VALUES (?,?,?,?,?,?,?)
                                        """,
                                        (login_username, login_password, "User", row["tier"], row["email"],
                                         now_dt.isoformat(), new_expiry),
                                    )

                            # Preserve the existing enterprise profile/workspace.
                            cursor.execute(
                                "INSERT OR IGNORE INTO enterprise_users (username) VALUES (?)",
                                (login_username,),
                            )
                            cursor.execute(
                                """
                                UPDATE enterprise_users
                                SET role='User', tier=?, email=?, ticket_expiry=?
                                WHERE LOWER(username)=?
                                """,
                                (row["tier"], row["email"], new_expiry, login_username.lower()),
                            )
                            cursor.execute("UPDATE pending_payments SET status='Approved' WHERE id=?", (row["id"],))
                            cursor.execute(
                                "INSERT INTO audit_trail (timestamp,user,action) VALUES (datetime('now'),?,?)",
                                ("sho", f"Approved {request_type.lower()} for {login_username}; subscription through {new_expiry}")
                            )
                            conn.commit()
                            conn.close()

                            # Remote approval already succeeded before local activation.
                            # Do not call the pending-request approval endpoint twice.

                            email_success = send_tier_email(row['email'], row['username'], t_code, row['tier'])
                            if email_success:
                                shoir_notices.success(f"Payment approved! Code **{t_code}** generated and successfully emailed to **{row['email']}**.")
                                st.balloons()
                                st.rerun()
                            else:
                                st.warning(f"The subscription of {row['username']} is active, but the email was not sent. Please tell the customer yourself.")

                        # ADDED: there was no way to decline a request at all before -
                        # only "Approve" existed anywhere in the file, even though you
                        # described needing to accept OR decline. This marks the request
                        # as Declined (so it drops out of the Pending list below) and logs
                        # who declined it, without creating any account or emailing anyone.
                        if st.button("❌ Decline Request", key=f"decline_{row['id']}_{idx}"):
                            if _durable_accounts_ready:
                                _decline_id_value = row.get("remote_request_id")
                                _decline_request_id = None
                                try:
                                    if _decline_id_value is not None and not pd.isna(_decline_id_value) and str(_decline_id_value).strip():
                                        _decline_request_id = int(_decline_id_value)
                                    if _decline_request_id is None:
                                        st.error("The exact server request ID is missing. Refresh the administrator queue before declining; no local status was changed.")
                                        st.stop()
                                    _remote_decline_result = edge_admin_decline(
                                        str(st.session_state.get("current_user", "")),
                                        str(st.session_state.get("remote_session_token", "")),
                                        _decline_request_id,
                                    )
                                    if _remote_decline_result.get("ok") is not True or _remote_decline_result.get("status") != "Declined":
                                        st.error("The account service did not confirm the decline. No local status was changed.")
                                        st.stop()
                                except Exception as _decline_exc:
                                    if "unauthorized session" in str(_decline_exc).casefold():
                                        _shoir_force_admin_relogin()
                                    st.error("The account service rejected or could not confirm the decline. No local status was changed.")
                                    st.caption(f"Decline diagnostic: {str(_decline_exc)[:180]}")
                                    st.stop()
                            conn = sqlite3.connect("enterprise_full_workspace.db")
                            cursor = conn.cursor()
                            cursor.execute("UPDATE pending_payments SET status = 'Declined' WHERE id = ?", (row['id'],))
                            cursor.execute(
                                "INSERT INTO audit_trail (timestamp, user, action) VALUES (datetime('now'), ?, ?)",
                                ("sho", f"Declined payment request from user {row['username']} ({row['tier']})")
                            )
                            conn.commit()
                            conn.close()
                            shoir_notices.warning(f"Request from **{row['username']}** has been declined.")
                            st.rerun()

        def _record_receipt_action(action: str) -> None:
            conn = sqlite3.connect("enterprise_full_workspace.db")
            with conn:
                conn.execute(
                    "INSERT INTO audit_trail (timestamp, user, action) VALUES (datetime('now'), ?, ?)",
                    (str(st.session_state.get("current_user", "")), action),
                )
            conn.close()

        conn = sqlite3.connect("enterprise_full_workspace.db")
        _receipt_requests = [
            dict(zip(("id", "username", "status", "screenshot_path"), _request_row))
            for _request_row in conn.execute("SELECT id, username, status, screenshot_path FROM pending_payments")
        ]
        conn.close()
        render_receipts_panel(_receipt_requests, _record_receipt_action)

        st.markdown("---")
        st.subheader("📈 Owner Usage & Module Trends")
        conn = sqlite3.connect("enterprise_full_workspace.db")
        usage_df = pd.read_sql("SELECT date(timestamp) AS Day, action AS Action, COUNT(*) AS Events FROM audit_trail GROUP BY date(timestamp), action ORDER BY Day", conn)
        conn.close()
        if usage_df.empty:
            st.info("Usage trends will appear after real user actions are recorded.")
        else:
            u1,u2=st.columns(2)
            with u1:
                st.plotly_chart(px.line(usage_df.groupby("Day",as_index=False)["Events"].sum(),x="Day",y="Events",title="Activity Over Time"),use_container_width=True)
            with u2:
                top_actions=usage_df.groupby("Action",as_index=False)["Events"].sum().sort_values("Events",ascending=False).head(15)
                st.plotly_chart(px.bar(top_actions,x="Action",y="Events",title="Most Used Actions"),use_container_width=True)
            st.dataframe(usage_df,use_container_width=True,hide_index=True)

        st.markdown("---")
        # FIX: everything from here down through the license-codes table
        # below used to sit at the top level of the file (outside this
        # if/else), so it rendered on every page for every signed-in user -
        # not just admin 'sho' on the Admin Panel. That's the leak that let
        # any user see the full user list/audit log, and even mint their own
        # license codes via the 'Manual Ticket / Free Trial Code Generator'
        # form. It's now indented so it's only reachable here.
        # --- INITIALIZE DATABASE TABLES ---
        def init_workspace_db():
            conn = sqlite3.connect("enterprise_full_workspace.db")
            cursor = conn.cursor()

            # 1. Enterprise Users Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS enterprise_users (
                    username TEXT PRIMARY KEY,
                    role TEXT,
                    tier TEXT,
                    email TEXT
                )
            """)

            # 2. Audit Trail Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS audit_trail (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    user TEXT,
                    action TEXT
                )
            """)

            # 3. License Codes Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS license_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT UNIQUE,
                    tier TEXT,
                    duration_days INTEGER,
                    is_used INTEGER,
                    created_at TEXT
                )
            """)

            # Safely add any missing columns to existing tables
            try:
                cursor.execute("ALTER TABLE license_codes ADD COLUMN duration_days INTEGER")
            except sqlite3.OperationalError:
                pass  # Column already exists

            try:
                cursor.execute("ALTER TABLE license_codes ADD COLUMN is_used INTEGER")
            except sqlite3.OperationalError:
                pass

            try:
                cursor.execute("ALTER TABLE license_codes ADD COLUMN created_at TEXT")
            except sqlite3.OperationalError:
                pass

            conn.commit()
            conn.close()

        # Run initialization
        init_workspace_db()

        # --- REGISTERED USERS & AUDIT LOGS ---
        col_m1, col_m2 = st.columns(2)

        with col_m1:
            st.subheader("👥 Registered Enterprise Users")
            conn = sqlite3.connect("enterprise_full_workspace.db")
            users_df = pd.read_sql("SELECT username, role, tier, email FROM enterprise_users", conn)
            conn.close()
            st.dataframe(users_df, use_container_width=True)

        with col_m2:
            st.subheader("📊 Security Audit Log")
            conn = sqlite3.connect("enterprise_full_workspace.db")
            audit_df = pd.read_sql("SELECT * FROM audit_trail ORDER BY id DESC LIMIT 20", conn)
            conn.close()
            st.dataframe(audit_df, use_container_width=True)

        st.markdown("---")

        # --- MANUAL TICKET & FREE TRIAL CODE GENERATOR WITH DURATION ---
        st.subheader("🎟️ Manual Ticket / Free Trial Code Generator")
        st.info("These codes are a record only. No screen accepts a code yet, so sharing one does not open or extend an account.")

        with st.form("manual_code_form"):
            col_g1, col_g2, col_g3 = st.columns(3)
            with col_g1:
                gen_tier = st.selectbox("Select Tier for Code", ["Free Trial", *PLAN_LABELS.values()], key="gen_tier_box")
            with col_g2:
                default_code = "TRIAL-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(12))
                custom_code_input = st.text_input("Ticket / Promo Code", value=default_code, key="custom_code_box")
            with col_g3:
                duration_days = st.number_input("Validity (Days)", min_value=1, max_value=365, value=7, step=1, key="gen_duration_box")

            submit_gen_code = st.form_submit_button("🎟️ Create and Save Code", type="primary")

        if submit_gen_code:
            if custom_code_input.strip():
                try:
                    conn = sqlite3.connect("enterprise_full_workspace.db")
                    cursor = conn.cursor()
                    cursor.execute("""
                        INSERT OR REPLACE INTO license_codes (code, tier, duration_days, is_used, created_at)
                        VALUES (?, ?, ?, 0, datetime('now'))
                    """, (custom_code_input.strip().upper(), gen_tier, duration_days))
                    cursor.execute("INSERT INTO audit_trail (timestamp, user, action) VALUES (datetime('now'), ?, ?)",
                                   ("sho", f"Manually created code {custom_code_input.strip().upper()} for tier {gen_tier} ({duration_days} days)"))
                    conn.commit()
                    conn.close()
                    shoir_notices.success(f"Successfully generated code: **{custom_code_input.strip().upper()}** for **{gen_tier}** valid for **{duration_days} days**!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error creating code: {e}")
            else:
                st.warning("Please enter a valid code.")

        # Display existing active/unused codes table including duration
        st.markdown("### 📋 Existing Active License / Trial Codes")
        conn = sqlite3.connect("enterprise_full_workspace.db")
        codes_df = pd.read_sql("SELECT id, code, tier, duration_days, is_used, created_at FROM license_codes ORDER BY id DESC", conn)
        conn.close()
        st.dataframe(codes_df, use_container_width=True)

# FIX: this whole "Enterprise Copilot AI Assistant" block used to sit here
# unindented, meaning it rendered a full second chat widget underneath
# EVERY module for EVERY signed-in user - including Starter tier accounts,
# even though "AI Copilot" is supposed to be an Enterprise-only feature.
# It also shared the same session key as the real, tier-gated copilot
# below, so switching pages mixed two different conversations together.
# It's been removed as a duplicate; the one real copilot now lives only
# in the "AI Copilot" module, where it belongs. See get_copilot_response()
# and the "AI Copilot" module for the consolidated, upgraded version.

# =========================================================
# MODULE: CONTROL TOWER
# =========================================================
if mod == "Control Tower":
    # Canonical Control Tower: no hard-coded shipment, alert or weather claims.
    render_control_tower_extension()
    st.markdown("### 🔗 Decision Operating Loop")
    try:
        from shoir_enterprise_layer import canonical_state_manifest
        manifest = canonical_state_manifest(
            st.session_state.get("current_user", "unknown"),
            str(
                st.session_state.get("shoir_workspace_name")
                or st.session_state.get("workspace")
                or st.session_state.get("active_workspace_name")
                or "default"
            ),
        )
        observed = manifest.get("entity_types", {}) or {}
    except Exception:
        observed = {}
    flow = [
        ("Control Tower", "KPI" in observed or "Process" in observed),
        ("Digital Twin", "Asset" in observed),
        ("Copilot", "Model" in observed or "Experiment" in observed),
        ("Simulation", "Experiment" in observed),
        ("Optimization", "Model" in observed),
        ("Economics", "Cost" in observed),
        ("Sustainability", "Energy" in observed),
        ("Decision", "Decision" in observed),
        ("Outcome", "Outcome" in observed),
    ]
    cols = st.columns(len(flow))
    for idx, (label, available) in enumerate(flow):
        cols[idx].markdown(
            f'<div style="padding:12px 8px;border:1px solid #dbe4f0;border-radius:14px;background:#fff;text-align:center;min-height:78px">'
            f'<div style="font-size:20px">{"✓" if available else "○"}</div>'
            f'<div style="font-weight:800;font-size:11px">{html.escape(label)}</div>'
            f'<div style="font-size:10px;color:#64748b">{"Observed" if available else "Ready"}</div></div>',
            unsafe_allow_html=True,
        )
        if idx < len(flow) - 1:
            pass
    st.caption("The loop reflects observed canonical entities. A Ready stage is not treated as a completed or live measurement.")
    _shoir_module_stop()

if mod == "Cryptographic Ledger":
    st.header("🔐 Product Record Chain (SHA-256)")
    st.markdown("Record batches and their suppliers in a chain. Each record's SHA-256 hash covers the record before it, so a later change to any record can be detected.")
    st.warning(
        "This shows whether the list was changed after it was written. It does not show that an entry is true: origin and ESG scores are what you type, and nobody has audited them. "
        "The list is part of your workspace, not a public or permanent ledger, and it can still be deleted."
    )

    # Entries from an earlier version have shortened hashes that cannot be checked. Keep them apart.
    if any("SHA-256" not in row for row in st.session_state.get("ledger_history", [])):
        st.session_state.ledger_earlier_entries = [row for row in st.session_state.ledger_history if row.get("SHA-256 Hash") != "a3f8b92c...e41d"]
        st.session_state.ledger_history = []
    ledger = st.session_state.setdefault("ledger_history", [])

    col_cl1, col_cl2 = st.columns(2)
    with col_cl1:
        batch_id = st.text_input("Batch / SKU ID", placeholder="For example BATCH-2026-99", key="ledger_batch_id")
        supplier_name = st.text_input("Supplier Name", key="ledger_supplier")
    with col_cl2:
        esg_score = st.number_input("ESG Score (your own rating, 0-100)", 0, 100, None, key="ledger_esg_score")
        ledger_note = st.text_input("Note or Document Reference", key="ledger_note")

    if st.button("Add Record", type="primary", key="ledger_add_btn"):
        if not batch_id.strip() or not supplier_name.strip():
            st.error("Enter a batch ID and a supplier name.")
        else:
            entry = f"Batch {batch_id.strip()}; supplier {supplier_name.strip()}"
            if esg_score is not None:
                entry += f"; ESG score {esg_score} (self-declared)"
            if ledger_note.strip():
                entry += f"; {ledger_note.strip()}"
            ledger = st.session_state.ledger_history = calc.add_chain_record(
                ledger, timestamp=pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
                user=st.session_state.current_user, entry=entry,
            )
            log_audit(st.session_state.current_user, f"Added product record for {batch_id.strip()}")

    st.markdown("---")
    if ledger:
        broken_at = calc.first_broken_record(ledger)
        if broken_at is None:
            st.success(f"All {len(ledger)} hashes match. No record has been changed since it was added.")
        else:
            st.error(f"Record {broken_at} does not match its hash. It or a record before it was changed.")
        ledger_df = pd.DataFrame(ledger)
        st.dataframe(ledger_df, use_container_width=True, hide_index=True)
        st.download_button("📥 Download Records (CSV)", safe_csv(ledger_df, index=False).encode("utf-8"), release_file_name("product_record_chain.csv"), "text/csv", key="ledger_csv_btn")
        st.caption("Keep a copy of the last hash somewhere else. Someone who can rewrite the whole list could also recalculate every hash.")
    else:
        st.info("No records yet. Add the first one above.")

    if st.session_state.get("ledger_earlier_entries"):
        with st.expander("Entries from an earlier version (shortened hashes, cannot be checked)"):
            st.dataframe(pd.DataFrame(st.session_state.ledger_earlier_entries), use_container_width=True, hide_index=True)

# =====================================================================
# UNIVERSAL MODULE PARITY — RESULTS / LIVE GRAPHS / EXPORT
# ---------------------------------------------------------------------
# This runs after the specialized module renderer so actual module result
# tables are discoverable by the shared evidence and visualization layer.
# =====================================================================
if (
    st.session_state.get("authenticated")
    and st.session_state.get("current_user")
    and "mod" in globals()
    and "allowed_modules" in globals()
    and st.session_state.get("selected_nav", "Dashboard") == "Dashboard"
    and str(mod) in set(map(str, allowed_modules))
):
    try:
        render_universal_module_parity(str(mod), phase="results")
    except Exception as exc:
        st.warning("Universal Module Studio could not render the results surface; the module's native results remain available.")
        with st.expander("Module parity diagnostic"):
            st.code(failure_text("Module parity", exc))

if (
    st.session_state.get("authenticated")
    and st.session_state.get("current_user")
    and "mod" in globals()
    and "allowed_modules" in globals()
    and st.session_state.get("selected_nav", "Dashboard") == "Dashboard"
    and str(mod) in set(map(str, allowed_modules))
):
    try:
        render_enterprise_bridge(str(mod), tier_val, st.session_state.get("current_user", "unknown"))
    except Exception as exc:
        st.warning("Enterprise capability layer encountered a recoverable issue; the native module remains available.")
        with st.expander("Enterprise layer diagnostic"):
            st.code(failure_text("Enterprise layer", exc))

# Universal Industrial Engine — one calm adoption layer around every module.
# It consumes the same discovered tables as parity/visualization and never
# replaces a module's native renderer.
if (
    st.session_state.get("authenticated")
    and st.session_state.get("current_user")
    and st.session_state.get("selected_nav", "Dashboard") == "Dashboard"
    and "selected_module" in globals()
):
    try:
        _universal_postflight = postflight_contract(
            str(selected_module),
            st.session_state.get("current_user", "unknown"),
        )
        st.session_state["shoir_universal_postflight"] = _universal_postflight
    except Exception:
        _universal_postflight = None
    try:
        render_universal_engine_surface(
            str(selected_module),
            str(tier_val),
            st.session_state.get("current_user", "unknown"),
        )
    except Exception as exc:
        st.warning("Universal Industrial Engine is temporarily unavailable; native module results remain available.")
        with st.expander("Universal Engine diagnostic"):
            st.code(failure_text("Universal Engine", exc))

# Capture module calculations and parity edits after the selected module has rendered.
save_and_report(_workspace_ribbon)
