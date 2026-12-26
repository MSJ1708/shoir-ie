"""The app and its account service are deployed apart. What the app sends must be what the service in this repository reads."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
SERVICE = (ROOT / "supabase" / "functions" / "shoir-persistence" / "index.ts").read_text(encoding="utf-8")


def requests_of_the_app() -> dict[str, set[str]]:
    """Each action that the app asks for by name, with the fields that it sends."""
    found: dict[str, set[str]] = {}
    for path in ROOT.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "_edge_call(" not in text:
            continue
        for function in [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.FunctionDef)]:
            texts = {node.targets[0].id: node.value for node in ast.walk(function)
                     if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)}
            for node in ast.walk(function):
                if not (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "_edge_call" and node.args):
                    continue
                name, sent = node.args[0], node.args[1] if len(node.args) > 1 else None
                sent = texts.get(sent.id) if isinstance(sent, ast.Name) else sent
                names = [one.value for one in ast.walk(texts.get(name.id) if isinstance(name, ast.Name) and name.id in texts else name)
                         if isinstance(one, ast.Constant) and isinstance(one.value, str) and re.fullmatch(r"[a-z]+(?:_[a-z]+)*", one.value)]
                fields = {key.value for key in sent.keys if isinstance(key, ast.Constant)} if isinstance(sent, ast.Dict) else set()
                for one in names:
                    found.setdefault(one, set()).update(fields)
    return found


def test_the_service_knows_every_action_of_the_app_and_reads_its_fields():
    asked, known = requests_of_the_app(), set(re.findall(r'action === "([a-z_]+)"', SERVICE))
    assert len(asked) >= 10 and {"login", "workspace_save", "workspace_load", "register_request"} <= set(asked)
    assert set(asked) <= known
    read = set(re.findall(r"\bbody\.([a-z0-9_]+)", SERVICE))
    assert {action: sorted(fields - read) for action, fields in asked.items() if fields - read} == {}


def test_both_sides_mean_the_same_version_of_each_policy():
    app = "\n".join(path.read_text(encoding="utf-8") for path in ROOT.glob("*.py"))
    for name in ("TERMS_VERSION", "PRIVACY_POLICY_VERSION", "REFUND_POLICY_VERSION", "COOKIE_POLICY_VERSION"):
        service = re.search(rf'const {name} = "([^"]+)"', SERVICE)
        ours = set(re.findall(rf'^{name}(?:: str)? = "([^"]+)"', app, re.M))
        assert service and ours == {service[1]}, name
