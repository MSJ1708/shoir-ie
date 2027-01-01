"""The app and its account service are deployed apart. What the app sends must be what the service in this repository reads."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
STORE = (ROOT / "durable_account_store.py").read_text(encoding="utf-8")
SERVICE = (ROOT / "supabase" / "functions" / "shoir-persistence" / "index.ts").read_text(encoding="utf-8")
# Sent and not used by the service, on purpose: it answers without saying whether the name exists.
SENT_FOR_NOTHING = {"account_exists": {"username"}}


def words(node: ast.AST | None) -> set[str]:
    return {one.value for one in ast.walk(node) if isinstance(one, ast.Constant) and isinstance(one.value, str)} if node else set()


def sent_by_the_app(text: str) -> dict[str, set[str]]:
    """Each action of the account store with the fields that it can send."""
    found: dict[str, set[str]] = {}
    for function in [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.FunctionDef) and node.name != "_edge_call"]:
        named: dict[str, list[ast.AST]] = {}
        added: dict[str, set[str]] = {}
        for node in ast.walk(function):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []:
                if isinstance(target, ast.Name) and node.value:
                    named.setdefault(target.id, []).append(node.value)
                if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    added.setdefault(target.value.id, set()).update(words(target.slice))
        for node in ast.walk(function):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_edge_call"):
                continue
            action, sent = node.args
            actions = set().union(*(words(value) for value in named[action.id])) if isinstance(action, ast.Name) else words(action)
            known = isinstance(sent, ast.Name)
            fields = {key.value for value in (named[sent.id] if known else [sent]) for key in value.keys} | (added.get(sent.id, set()) if known else set())
            for one in actions:
                found.setdefault(one, set()).update(fields)
    return found


def read_by_the_service(text: str) -> dict[str, set[str]]:
    """Each action of the service with the fields that its own part reads, also through a function that gets the whole request."""
    helpers = {name: fields_of(part) for name, part in re.findall(r"^async function (\w+)\(\s*body: (.*?)^}", text, re.M | re.S)}
    found: dict[str, set[str]] = {}
    for part in re.split(r"(?m)^    (?=if \()", text):
        head = part.split(") {")[0]
        fields = fields_of(part).union(*(fields for name, fields in helpers.items() if f"{name}(body)" in part))
        for action in re.findall(r'action === "([a-z_]+)"', head):
            found[action] = fields
    return found


def fields_of(text: str) -> set[str]:
    return set(re.findall(r"\bbody\.([a-z0-9_]+)", text))


def differences(app: str, service: str) -> dict[str, list[str]]:
    sent, read = sent_by_the_app(app), read_by_the_service(service)
    return {action: sorted((sent.get(action, set()) - SENT_FOR_NOTHING.get(action, set())) ^ read.get(action, set()))
            for action in sent if action not in read or (sent[action] - SENT_FOR_NOTHING.get(action, set())) != read[action]}


def test_the_service_reads_what_the_app_sends_for_each_action():
    sent = sent_by_the_app(STORE)
    assert len(sent) >= 14 and "base_updated_at" in sent["workspace_save"]
    # The three ways to approve share one part of the service, so each is compared with the fields of all.
    assert {action for action in sent if action.startswith("admin_approve")} == {"admin_approve_session", "admin_approve_latest_session", "admin_approve_target_session"}
    assert differences(STORE, SERVICE) == {}


def test_fields_are_only_written_and_read_in_the_ways_that_this_test_sees():
    assert not re.search(r"\bbody\[|=\s*body\s*[;,]|\.\.\.body\b|\bbody\?\.", SERVICE)
    assert not re.search(r"\b(?:request|payload)\.(?:update|setdefault|pop)\(", STORE)
    assert not re.search(r"\b(?:request|payload)\s*\|=", STORE)


def test_a_difference_is_noticed():
    changes = [('action === "logout"', 'action === "sign_out"'), ("body.base_updated_at", "body.base_revision"), ("body.new_password", "body.next_password")]
    for old, new in changes:
        assert old in SERVICE and differences(STORE, SERVICE.replace(old, new)), old
    renew = SERVICE.index('action === "renew_request"')
    assert differences(STORE, SERVICE[:renew] + SERVICE[renew:].replace("body.transaction_id", "body.txn_id"))
    assert differences(STORE, SERVICE.replace('password = String(body.password || "")', 'password = String(body.password || ""), device = body.device_id', 1))


def test_both_sides_mean_the_same_version_of_each_policy():
    app = "\n".join(path.read_text(encoding="utf-8") for path in ROOT.glob("*.py"))
    for name in ("TERMS_VERSION", "PRIVACY_POLICY_VERSION", "REFUND_POLICY_VERSION", "COOKIE_POLICY_VERSION"):
        service = re.search(rf'const {name} = "([^"]+)"', SERVICE)
        ours = set(re.findall(rf'^{name}(?:: str)? = "([^"]+)"', app, re.M))
        assert service and ours == {service[1]}, name
