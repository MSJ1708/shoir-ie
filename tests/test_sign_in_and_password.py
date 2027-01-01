"""Sign-in messages and limits, the password change, and what an administrator's approval stores."""
from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store as store
from fake_edge import FakeEdge

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def edge(monkeypatch, tmp_path):
    fake = FakeEdge()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(store, "_edge_call", fake)
    return fake


def open_app() -> AppTest:
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()


def sign_in(at: AppTest, user: str = "tenant-a") -> AppTest:
    at.text_input(key="signin_username_input").input(user)
    at.text_input(key="signin_password_input").input("synthetic-1")
    at.button(key="btn_sign_action").click().run()
    assert not at.exception
    return at


def errors(at: AppTest) -> str:
    return " ".join(item.value for item in at.error)


# --- sign-in ------------------------------------------------------------------------

def test_the_username_and_password_are_in_one_form_so_that_enter_signs_in(edge):
    """Enter in a field submits only inside a form; a bare button is reached by the mouse and Tab alone."""
    at = open_app()
    button = at.button(key="btn_sign_action")
    assert button.proto.form_id, "the Sign In button is not a form submit"
    assert at.text_input(key="signin_username_input").proto.form_id == at.text_input(key="signin_password_input").proto.form_id == button.proto.form_id


@pytest.mark.parametrize("error, shown", [
    (store.EdgeError("Invalid username or password.", 401), "Invalid username or password"),
    (store.EdgeError("Too many sign-in attempts.", 429), "Too many sign-in attempts"),
    (store.EdgeError("Authentication protection is temporarily unavailable.", 503), "your password was not checked"),
    (ConnectionError("no route"), "your password was not checked"),
])
def test_only_a_refused_password_is_called_a_wrong_password(error, shown):
    message = store.sign_in_problem(error)
    assert shown in message and (shown.startswith("Invalid") or "Invalid" not in message)


def test_an_outage_does_not_count_as_a_wrong_password(edge, monkeypatch):
    edge.fail.add("login")
    at = open_app()
    for _ in range(6):
        sign_in(at)
        assert "your password was not checked" in errors(at)
    edge.fail.clear()
    assert sign_in(at).session_state["authenticated"]


def test_wrong_passwords_from_one_address_do_not_lock_out_the_owner(edge, monkeypatch):
    def refuse(action, payload=None):
        if action == "login":
            raise store.EdgeError("Invalid username or password.", 401)
        return edge(action, payload)

    monkeypatch.setattr(store, "visitor_id", lambda: "guesser")
    monkeypatch.setattr(store, "_edge_call", refuse)
    at = open_app()
    for _ in range(6):
        sign_in(at)
    assert "Too many failed sign-in attempts" in errors(at)

    monkeypatch.setattr(store, "visitor_id", lambda: "owner")
    monkeypatch.setattr(store, "_edge_call", edge)
    assert sign_in(open_app()).session_state["authenticated"]


def visitor(monkeypatch, address, forwarded=None):
    headers = {"X-Forwarded-For": forwarded} if forwarded else {}
    monkeypatch.setattr(store, "st", SimpleNamespace(context=SimpleNamespace(ip_address=address, headers=headers)))
    return store.visitor_id()


def test_the_visitor_code_follows_the_public_address(monkeypatch):
    direct = visitor(monkeypatch, "8.8.8.8")
    assert len(direct) == 64 and "8.8.8.8" not in direct
    assert visitor(monkeypatch, "10.0.0.4", "8.8.8.8") == direct
    # The visitor can invent every entry except the last one, which the proxy adds.
    assert visitor(monkeypatch, "10.0.0.4", "1.1.1.1, 9.9.9.9, 8.8.8.8, 10.0.0.9") == direct
    assert visitor(monkeypatch, None) == visitor(monkeypatch, "10.0.0.4", "nonsense") == ""
    assert visitor(monkeypatch, "2a00:1450:4001:81b::1") == visitor(monkeypatch, "2a00:1450:4001:81b:ffff::2")


def test_the_visitor_is_sent_only_together_with_the_shared_secret(monkeypatch):
    monkeypatch.setattr(store, "visitor_id", lambda: "f" * 64)
    assert "X-Shoir-Visitor" not in store._edge_headers()
    monkeypatch.setattr(store, "_APP_SERVER_SECRET", "s" * 40)
    headers = store._edge_headers()
    assert headers["X-Shoir-Visitor"] == "f" * 64 and headers["X-Shoir-App-Secret"] == "s" * 40


def test_an_end_date_that_cannot_be_read_gives_no_access():
    assert store.account_is_expired("next month")
    assert not store.account_is_expired(None) and not store.account_is_expired("2099-01-01T00:00:00Z")


def test_no_setting_opens_the_app_without_a_sign_in(edge, tmp_path):
    open_app()
    with sqlite3.connect(tmp_path / "enterprise_full_workspace.db") as conn:
        conn.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES ('free_mode', 'on')")
    at = open_app()
    assert "authenticated" not in at.session_state or not at.session_state["authenticated"]
    assert at.text_input(key="signin_username_input")


# --- password change ----------------------------------------------------------------

def change_password(edge, answer, new="new-synthetic-1", again=None) -> tuple[AppTest, list]:
    at = sign_in(open_app())
    at.session_state["shoir_shell_surface"] = "edit_account"
    at.run()
    sent = []

    def service(action, payload=None):
        if action != "change_password":
            return edge(action, payload)
        sent.append(payload)
        if isinstance(answer, Exception):
            raise answer
        return answer

    store._edge_call = service  # The fixture restores the original.
    at.text_input(key="change_password_current").input("synthetic-1")
    at.text_input(key="change_password_new").input(new)
    at.text_input(key="change_password_repeat").input(again or new)
    next(b for b in at.button if b.label == "Change password").click().run()
    assert not at.exception
    return at, sent


def test_a_password_change_is_reported_only_when_the_service_confirms_it(edge):
    at, sent = change_password(edge, {"ok": True, "other_sessions_ended": True})
    assert "Your password was changed. Other devices were signed out." in [item.value for item in at.success]
    assert sent[0]["password"] == "synthetic-1" and sent[0]["new_password"] == "new-synthetic-1"
    assert not any("synthetic-1" in body.get("state_json", "") for _, body in edge.calls)


@pytest.mark.parametrize("answer, shown", [
    (store.EdgeError("Unknown action.", 400), "cannot change passwords yet"),
    (store.EdgeError("The current password is not correct.", 403), "The current password is not correct. Nothing was changed."),
    (ConnectionError("Read timed out"), "did not confirm the change"),
    ({"ok": False}, "did not confirm the change"),
])
def test_a_failed_password_change_says_so(edge, answer, shown):
    at, _ = change_password(edge, answer)
    assert shown in errors(at) and not any("password was changed" in item.value for item in at.success)


@pytest.mark.parametrize("new, again", [("short", None), ("new-synthetic-1", "new-synthetic-2")])
def test_an_unusable_new_password_is_not_sent(edge, new, again):
    at, sent = change_password(edge, {"ok": True}, new, again)
    assert not sent and "Nothing was changed." in errors(at)


# --- approval -----------------------------------------------------------------------

def test_an_approval_keeps_the_customer_email(edge, monkeypatch, tmp_path):
    request = {
        "id": 7, "username": "new-customer", "email": "new@example.test", "tier": "Starter Tier ($29)", "status": "Pending",
        "request_type": "New", "payment_method": "STC Pay (QR)", "transaction_id": "REF-7", "screenshot_path": None,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }

    def service(action, payload=None):
        if action == "login":
            return {**edge(action, payload), "role": "Enterprise Admin"}
        if action == "admin_list_requests_session":
            return {"ok": True, "requests": [request]}
        if action in {"admin_approve_session", "admin_approve_target_session"}:
            return {"ok": True, "status": "Approved", "request_id": 7}
        return edge(action, payload)

    monkeypatch.setattr(store, "_edge_call", service)
    at = sign_in(open_app(), "sho")
    at.session_state["_shoir_requested_module"] = "Admin Panel"
    at.session_state["shoir_shell_section"] = "ADMIN"
    at.run()
    next(b for b in at.button if b.label.startswith("✅ Approve")).click().run()
    with sqlite3.connect(tmp_path / "enterprise_full_workspace.db") as conn:
        email, expiry = conn.execute("SELECT email, ticket_expiry FROM enterprise_users WHERE username='new-customer'").fetchone()
    assert email == "new@example.test" and expiry.startswith("20")
    assert "is active, but the email was not sent" in " ".join(item.value for item in at.warning)


# --- the payment receipt that an administrator reads (REQ-043) -------------------------

BUCKET = "storage://subscription-payment-proofs/"
SIGNED = "https://storage.example.test/signed/receipt?token=synthetic"


def admin_reading(edge, monkeypatch, proof_path, signed):
    """An administrator with one pending request that names ``proof_path``. ``signed`` is what the service answers to a link request."""
    request = {
        "id": 8, "username": "new-customer", "email": "new@example.test", "tier": "Starter Tier ($29)", "status": "Pending",
        "request_type": "New", "payment_method": "STC Pay (QR)", "transaction_id": "REF-8", "screenshot_path": proof_path,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    asked: list[dict] = []

    def service(action, payload=None):
        if action == "login":
            return {**edge(action, payload), "role": "Enterprise Admin"}
        if action == "admin_list_requests_session":
            return {"ok": True, "requests": [request]}
        if action == "admin_payment_proof_url_session":
            asked.append(dict(payload))
            if isinstance(signed, Exception):
                raise signed
            return signed
        return edge(action, payload)

    monkeypatch.setattr(store, "_edge_call", service)
    at = sign_in(open_app(), "sho")
    at.session_state["_shoir_requested_module"] = "Admin Panel"
    at.session_state["shoir_shell_section"] = "ADMIN"
    at.run()
    assert not at.exception
    return at, asked


def receipt_images(at):
    return [(image.proto.imgs[0].url, image.proto.imgs[0].caption) for image in at.get("image")
            if image.proto.imgs[0].caption in {"Private payment proof", "Uploaded Payment Proof"}]


def warnings(at):
    return " ".join(item.value for item in at.warning)


def test_the_administrator_sees_a_receipt_from_the_private_store_through_a_link_for_this_session(edge, monkeypatch):
    path = BUCKET + "new-customer/receipt.png"
    at, asked = admin_reading(edge, monkeypatch, path, {"ok": True, "signed_url": SIGNED})
    assert receipt_images(at) == [(SIGNED, "Private payment proof")]
    # The service is asked for the stored path and nothing else, with the administrator's own session.
    assert len(asked) == 1 and asked[0]["screenshot_path"] == path
    assert asked[0]["username"] == "sho" and asked[0]["token"] in edge.sessions


def test_a_pdf_receipt_opens_through_the_link_that_expires(edge, monkeypatch):
    at, asked = admin_reading(edge, monkeypatch, BUCKET + "new-customer/receipt.pdf", {"ok": True, "signed_url": SIGNED})
    links = [(link.proto.label, link.proto.url) for link in at.get("link_button") if "receipt" in link.proto.label]
    assert links == [("Open private payment receipt (expires in 5 minutes)", SIGNED)]
    assert not receipt_images(at) and len(asked) == 1


def test_when_the_service_gives_no_link_the_administrator_is_told_and_keeps_the_reference(edge, monkeypatch):
    at, _ = admin_reading(edge, monkeypatch, BUCKET + "new-customer/receipt.png", {"ok": True})
    assert "Private payment receipt could not be previewed. Use the durable transaction reference above." in warnings(at)
    assert [code.value for code in at.code] == ["REF-8"] and not receipt_images(at)


def test_when_the_service_cannot_be_reached_for_the_receipt_the_administrator_is_told(edge, monkeypatch):
    at, _ = admin_reading(edge, monkeypatch, BUCKET + "new-customer/receipt.png", ConnectionError("Read timed out"))
    assert "Private payment receipt could not be loaded for review." in warnings(at) and not receipt_images(at)


def test_a_request_that_names_a_file_outside_the_receipts_folder_opens_no_file(edge, monkeypatch, tmp_path):
    outside = tmp_path / "not-a-receipt.pdf"
    outside.write_bytes(b"%PDF-1.4 something else that the server holds")
    for named in (str(outside), "../not-a-receipt.pdf", "payment_proofs/../not-a-receipt.pdf"):
        at, asked = admin_reading(edge, monkeypatch, named, {"ok": True})
        assert not [b for b in at.get("download_button") if b.proto.label == "Download payment receipt"], named
        assert not receipt_images(at) and not asked, named


def test_a_receipt_in_the_receipts_folder_is_still_offered(edge, monkeypatch, tmp_path):
    (tmp_path / "payment_proofs").mkdir()
    (tmp_path / "payment_proofs" / "new-customer_receipt.pdf").write_bytes(b"%PDF-1.4 receipt")
    at, asked = admin_reading(edge, monkeypatch, "payment_proofs/new-customer_receipt.pdf", {"ok": True})
    assert [b.proto.label for b in at.get("download_button") if b.proto.label == "Download payment receipt"] == ["Download payment receipt"]
    assert not asked


def test_an_expired_administrator_session_leaves_no_message_for_the_next_sign_in(edge, monkeypatch):
    """The administrator is sent back to sign-in; what was said to them must not appear on the screen of the next person."""
    import shoir_notices
    import shoir_operations

    def service(action, payload=None):
        if action == "login":
            return {**edge(action, payload), "role": "Enterprise Admin"}
        if action == "admin_list_requests_session":
            raise RuntimeError("Unauthorized session.")
        return edge(action, payload)

    monkeypatch.setattr(store, "_edge_call", service)
    queued = []

    def panel():
        shoir_notices.warning("Admin-only: the backup is late.")
        queued.append(True)

    monkeypatch.setattr(shoir_operations, "render_operations_panel", panel)
    at = sign_in(open_app(), "sho")
    at.session_state["_shoir_requested_module"] = "Admin Panel"
    at.session_state["shoir_shell_section"] = "ADMIN"
    at.run()  # One run: the screen drawn right after the sign-out is the one that would show a leftover message.
    assert queued, "the message was queued before the expired session was found"
    assert not at.exception and not at.session_state["current_user"], "sent back to sign-in"
    assert "Admin-only" not in " ".join(item.value for item in [*at.warning, *at.info, *at.success])


# --- the owner account ---------------------------------------------------------------

@pytest.mark.parametrize("role, opens", [("Enterprise Admin", True), ("", False), (None, False), ("User", False)])
def test_only_the_role_from_the_account_service_opens_the_admin_panel(edge, monkeypatch, role, opens):
    """A missing role was looked up in a row that the app writes itself, which always says administrator."""
    def service(action, payload=None):
        answer = edge(action, payload)
        return {**answer, "role": role} if action == "login" else answer

    monkeypatch.setattr(store, "_edge_call", service)
    at = sign_in(open_app(), "sho")
    # What the sign-in stores for a missing role is its own matter; here it is truly missing.
    if not role:
        at.session_state["user_role"] = ""
    at.session_state["_shoir_requested_module"] = "Admin Panel"
    at.session_state["shoir_shell_section"] = "ADMIN"
    at.run()
    text = " ".join(item.value for item in [*at.subheader, *at.title, *at.header, *at.markdown])
    assert ("Registered Enterprise Users" in text) is opens
    assert ("Server health since the last restart" in [item.label for item in at.expander]) is opens


def test_the_shared_file_holds_no_administrator_password_or_address(edge, monkeypatch, tmp_path):
    monkeypatch.setenv("SHOIR_ADMIN_PASSWORD", "synthetic-owner-password")
    open_app()
    with sqlite3.connect(tmp_path / "enterprise_full_workspace.db") as conn:
        rows = conn.execute("SELECT role, password_hash, email FROM enterprise_users WHERE username='sho'").fetchall()
        assert rows == [("Enterprise Admin", None, None)]
        assert conn.execute("SELECT COUNT(*) FROM users WHERE username='sho'").fetchone() == (0,)


def test_the_support_address_is_the_only_mailbox_in_the_public_source():
    import re
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    support = re.search(r'^SUPPORT_EMAIL = "([^"]+)"', source, re.M).group(1)
    for path in [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py"), *ROOT.glob("scripts/*.py"), *ROOT.glob("supabase/**/*.*")]:
        found = set(re.findall(r"[\w.+-]+@(?:gmail|outlook|hotmail|yahoo|icloud)\.com", path.read_text(encoding="utf-8")))
        assert found <= {support}, path.name


def test_no_folder_for_payment_receipts_is_made_on_the_server(edge, tmp_path):
    """The account service stores receipts privately. Copies on the app server had no reader and were never deleted."""
    open_app()
    assert not (tmp_path / "payment_proofs").exists()


def test_a_registration_sends_the_receipt_to_the_service_and_leaves_no_copy(edge, tmp_path):
    import base64

    receipt = b"\x89PNG\r\n\x1a\nmade-up receipt"
    at = open_app()
    at.text_input(key="reg_name").input("new-tenant")
    at.text_input(key="reg_email").input("new-tenant@example.test")
    at.text_input(key="reg_pass").input("synthetic-pass-1")
    at.checkbox(key="reg_chk").check().run()
    at.button(key="btn_confirm_pay").click().run()
    at.file_uploader(key="payment_screenshot_upload").upload("receipt.png", receipt, "image/png")
    at.checkbox(key="reg_confirm_delivery").check().run()
    at.button(key="btn_send_request").click().run()
    assert not at.exception
    sent = [body for _, body in edge.calls if body.get("proof_base64")]
    assert len(sent) == 1
    assert base64.b64decode(sent[0]["proof_base64"]) == receipt and sent[0]["proof_content_type"] == "image/png"
    # Neither the receipt nor the password may stay on the shared server.
    for path in [item for item in tmp_path.rglob("*") if item.is_file()]:
        content = path.read_bytes()
        assert b"made-up receipt" not in content and b"synthetic-pass-1" not in content, path.name


# --- an account with no end date (QA-N7, owner decision D-05) -------------------------

@pytest.mark.parametrize("ends, user, expected", [
    (None, "tenant-a", "no_end_date"), ("", "tenant-a", "no_end_date"), (None, "sho", "ok"), (None, " SHO ", "ok"),
    ("2099-01-01T00:00:00Z", "tenant-a", "ok"), ("2001-01-01T00:00:00Z", "tenant-a", "ended"),
    ("next month", "tenant-a", "ended"),
])
def test_one_rule_decides_what_an_end_date_allows(ends, user, expected):
    assert store.subscription_state(ends, user) == expected


def test_an_account_with_no_end_date_is_not_signed_in_and_its_session_is_ended(edge):
    edge.account("nodate")["expires_at"] = None
    at = sign_in(open_app(), "nodate")
    assert not at.session_state["authenticated"] if "authenticated" in at.session_state else True
    assert store.no_end_date_message() in errors(at)
    assert [action for action, _ in edge.calls if action == "logout"], "the session the service opened was left running"
    assert not edge.sessions, "the token must not stay valid"


def test_the_owner_account_needs_no_end_date(edge):
    edge.account("sho")["expires_at"] = None
    at = sign_in(open_app(), "sho")
    assert at.session_state["authenticated"] is True and at.session_state["current_user"] == "sho"


def test_a_signed_in_session_that_loses_its_end_date_is_sent_back_with_the_reason(edge, tmp_path):
    at = sign_in(open_app(), "tenant-a")
    assert at.session_state["authenticated"] is True
    with sqlite3.connect(tmp_path / "enterprise_full_workspace.db") as conn:
        conn.execute("UPDATE users SET subscription_expires_at = NULL WHERE LOWER(username) = 'tenant-a'")
    at.session_state["subscription_expires_at"] = None
    at.run()
    assert not at.exception
    assert not at.session_state["current_user"] if "current_user" in at.session_state else True
    assert store.no_end_date_message() in " ".join(item.value for item in at.warning)


def test_a_page_says_the_same_thing_as_the_main_screen():
    import shoir_page_access as access

    assert access.no_end_date_message is store.no_end_date_message


# --- which service this copy talks to (ARC-07, owner decision D-04 C) -------------------

def test_the_admin_panel_says_when_the_app_uses_the_address_built_into_the_code(edge, monkeypatch):
    def service(action, payload=None):
        answer = edge(action, payload)
        return {**answer, "role": "Enterprise Admin"} if action == "login" else answer

    monkeypatch.setattr(store, "_edge_call", service)
    monkeypatch.setattr(store, "_CONFIGURED_EDGE_URL", "")
    monkeypatch.setattr(store, "_CONFIGURED_EDGE_KEY", "")
    assert store.account_service_source() == {"environment": "production", "uses_built_in_default": True, "source": "built-in default"}
    at = sign_in(open_app(), "sho")
    at.session_state["_shoir_requested_module"] = "Admin Panel"
    at.session_state["shoir_shell_section"] = "ADMIN"
    at.run()
    assert any("uses the address built into the code: the live service" in item.value for item in at.warning)


def test_a_copy_with_its_own_settings_is_not_reported_as_the_built_in_default(monkeypatch):
    monkeypatch.setattr(store, "_CONFIGURED_EDGE_URL", "https://example.supabase.co/functions/v1/shoir-persistence")
    monkeypatch.setattr(store, "_CONFIGURED_EDGE_KEY", "sb_publishable_synthetic")
    assert store.account_service_source()["uses_built_in_default"] is False
    assert store.account_service_source()["source"] == "settings"
    monkeypatch.setattr(store, "APP_ENVIRONMENT", "staging")
    monkeypatch.setattr(store, "_CONFIGURED_EDGE_URL", "")
    assert store.account_service_source()["uses_built_in_default"] is False, "staging has no built-in fallback"


# --- the payment reference of a new account -----------------------------------------


def filled_registration() -> AppTest:
    at = open_app()
    at.text_input(key="reg_name").input("new-tenant")
    at.text_input(key="reg_email").input("new-tenant@example.test")
    at.text_input(key="reg_pass").input("synthetic-pass-1")
    at.checkbox(key="reg_chk").check().run()
    at.button(key="btn_confirm_pay").click().run()
    return at


def send_request(at: AppTest) -> AppTest:
    at.checkbox(key="reg_confirm_delivery").check().run()
    at.button(key="btn_send_request").click().run()
    assert not at.exception
    return at


def requests_sent(edge: FakeEdge) -> list:
    return [body for action, body in edge.calls if action == "register_request"]


@pytest.mark.parametrize("reference, ticket, sent", [
    ("STC-000123", "", "STC-000123"),
    ("", "TICKET-9", "TICKET-9"),
    ("STC-000123", "TICKET-9", "STC-000123 / ticket TICKET-9"),
])
def test_a_new_account_request_carries_the_payment_reference(edge, reference, ticket, sent):
    at = filled_registration()
    at.text_input(key="reg_payment_reference").input(reference)
    at.text_input(key="reg_ticket").input(ticket)
    send_request(at)
    assert [body["transaction_id"] for body in requests_sent(edge)] == [sent]


def test_the_second_tick_box_promises_an_email_and_no_code(edge):
    # The approval e-mail says the account is active and that no code has to be typed anywhere.
    label = filled_registration().checkbox(key="reg_confirm_delivery").label
    assert "e-mails me" in label and "code" not in label.lower()


def test_the_longest_reference_and_ticket_fit_what_the_service_accepts(edge):
    at = filled_registration()
    for key, letter in (("reg_payment_reference", "R"), ("reg_ticket", "T")):
        field = at.text_input(key=key)
        field.input(letter * field.max_chars)
    send_request(at)
    sent = requests_sent(edge)[0]["transaction_id"]
    assert len(sent) <= 128  # register_request in the account service refuses a longer one
    assert sent.startswith("RRRR") and sent.endswith("TTTT")


def test_a_request_with_neither_a_reference_nor_a_receipt_is_not_sent(edge):
    # The account service refuses such a request, so the screen says what is missing instead of sending it.
    at = send_request(filled_registration())
    assert "Enter the payment reference, or upload the receipt. Nothing was sent." in " ".join(item.value for item in at.warning)
    assert requests_sent(edge) == []


@pytest.mark.parametrize("failure, shown", [
    (store.EdgeError("This username is not available.", 409), "This username is not available. Nothing was stored."),
    (ConnectionError("no route"), "Your request was not confirmed. Contact support before you pay again."),
])
def test_a_request_that_fails_says_whether_anything_was_stored(edge, monkeypatch, failure, shown):
    def fail(action, payload=None):
        if action == "register_request":
            raise failure
        return edge(action, payload)

    monkeypatch.setattr(store, "_edge_call", fail)
    at = filled_registration()
    at.text_input(key="reg_payment_reference").input("STC-000123")
    send_request(at)
    assert shown in errors(at) and "Request received" not in " ".join(item.value for item in at.success)
