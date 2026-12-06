"""Direct-route access tests for the customer-facing add-on workbenches."""
from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest


MODULES = [
    ("shoir_supply_chain_workbench", "render_supply_chain_workbench", "T055"),
    ("shoir_simulation_companion", "render_simulation_companion", "T071"),
    ("shoir_research_poster_studio", "render_research_poster_studio", "T090"),
]


class StopSignal(Exception):
    pass


@pytest.mark.parametrize("module_name,renderer_name,tool_id", MODULES)
def test_guest_cannot_open_workbench_by_direct_renderer_call(
    monkeypatch, module_name, renderer_name, tool_id
):
    module = importlib.import_module(module_name)
    messages = []
    fake_st = SimpleNamespace(
        session_state={"authenticated": False, "current_user": "Guest Visitor", "user_tier": "Starter"},
        error=lambda value: messages.append(("error", str(value))),
        caption=lambda value: messages.append(("caption", str(value))),
        stop=lambda: (_ for _ in ()).throw(StopSignal()),
    )
    monkeypatch.setattr(module, "st", fake_st)
    with pytest.raises(StopSignal):
        getattr(module, renderer_name)()
    assert any("Sign in" in message for _kind, message in messages)


@pytest.mark.parametrize("module_name,renderer_name,tool_id", MODULES)
def test_starter_cannot_bypass_existing_tool_entitlement_by_direct_renderer_call(
    monkeypatch, module_name, renderer_name, tool_id
):
    module = importlib.import_module(module_name)
    messages = []
    fake_st = SimpleNamespace(
        session_state={"authenticated": True, "current_user": "student-a", "user_tier": "Starter"},
        error=lambda value: messages.append(("error", str(value))),
        caption=lambda value: messages.append(("caption", str(value))),
        stop=lambda: (_ for _ in ()).throw(StopSignal()),
    )
    monkeypatch.setattr(module, "st", fake_st)
    monkeypatch.setattr(
        module,
        "require_tool_access",
        lambda tier, requested: (_ for _ in ()).throw(PermissionError(f"{requested} required")),
    )
    with pytest.raises(StopSignal):
        getattr(module, renderer_name)()
    assert any(tool_id in message for _kind, message in messages)


def test_advanced_replenishment_rechecks_t060_when_action_runs(monkeypatch):
    from streamlit.testing.v1 import AppTest

    module = importlib.import_module("shoir_supply_chain_workbench")
    monkeypatch.setattr(module, "tier_allows_tool", lambda _tier, _tool: True)
    app = AppTest.from_string(
        "from shoir_supply_chain_workbench import render_supply_chain_workbench\n"
        "render_supply_chain_workbench()",
        default_timeout=20,
    )
    app.session_state["authenticated"] = True
    app.session_state["current_user"] = "student-a"
    app.session_state["user_tier"] = "Mid-Tier Pro"
    app.run()

    action = next(button for button in app.button if button.key == "sc_milp_run")
    action.click()
    app.run()
    assert any("T060" in element.value for element in app.error)


def test_enterprise_account_can_open_supply_chain_workbench_and_t060_controls():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(
        "from shoir_supply_chain_workbench import render_supply_chain_workbench\n"
        "render_supply_chain_workbench()",
        default_timeout=20,
    )
    app.session_state["authenticated"] = True
    app.session_state["current_user"] = "student-enterprise"
    app.session_state["user_tier"] = "Enterprise Plus"
    app.run()

    action = next(button for button in app.button if button.key == "sc_milp_run")
    assert action.disabled is False
    assert not app.error
