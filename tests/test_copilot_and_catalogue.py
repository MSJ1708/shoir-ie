"""The Copilot, the catalogue and the Workbench open what they name, and plan texts match what the app does."""
from __future__ import annotations

import pandas as pd
import pytest

from streamlit.testing.v1 import AppTest

from shoir_tier_capabilities import PLAN_PRICES
from test_customer_records import NEVER, ROOT, edge, open_module, sign_in  # noqa: F401


def text(at) -> str:
    return "\n".join(str(item.value) for kind in ("markdown", "caption", "info", "success", "error") for item in getattr(at, kind))


def test_an_approved_copilot_workflow_runs_and_its_result_stays(edge):  # noqa: F811
    at = open_module(sign_in("tenant-a"), "AI Copilot")
    at.session_state["customers_list"] = [{"Customer": "C1", "lat": 24.7, "lon": 46.7, "Demand": 10}]
    at.text_area(key="copilot_orchestrator_goal").input("Summarise the downtime by machine").run()
    at.checkbox(key="copilot_orchestrator_approval").check().run()
    at.button(key="copilot_orchestrator_run_button").click().run()
    assert not at.exception
    assert "Workflow completed" in text(at)
    assert isinstance(at.session_state["copilot_orchestrator_run"], dict)
    at.run()
    assert not at.exception and "Engineering Decision Package" in text(at)


def test_a_copilot_workflow_waits_for_the_persons_approval(edge):  # noqa: F811
    """V7-127: nothing runs until the person ticks the approval."""
    at = open_module(sign_in("tenant-a"), "AI Copilot")
    at.session_state["customers_list"] = [{"Customer": "C1", "lat": 24.7, "lon": 46.7, "Demand": 10}]
    at.text_area(key="copilot_orchestrator_goal").input("Summarise the downtime by machine").run()
    assert at.button(key="copilot_orchestrator_run_button").disabled
    assert not at.exception and "Workflow completed" not in text(at)
    assert "copilot_orchestrator_run" not in at.session_state


def test_a_module_opened_from_the_copilot_stays_open(edge):  # noqa: F811
    at = open_module(sign_in("tenant-a"), "AI Copilot")
    at.text_input(key="copilot_chat_module_search").input("machine downtime").run()
    assert any("T026" in option for option in at.selectbox(key="copilot_chat_tool_choice").options)
    at.text_input(key="copilot_chat_module_search").input("monte carlo").run()
    assert at.selectbox(key="copilot_chat_module_choice").value == "Monte Carlo Sim"
    at.button(key="copilot_chat_open_selected_module").click().run()
    assert at.session_state["selected_module"] == "Monte Carlo Sim"
    at.run()
    assert at.session_state["selected_module"] == "Monte Carlo Sim" and not at.exception


def workbench(name: str, **state) -> AppTest:
    at = AppTest.from_file(str(ROOT / "pages" / "Industrial_Engineering_Workbench.py"), default_timeout=90)
    for key, value in {
        "authenticated": True, "current_user": "tenant-a", "user_tier": "Enterprise Plus Tier ($399)",
        "subscription_expires_at": NEVER, **state,
    }.items():
        at.session_state[key] = value
    at.run()
    menu = at.selectbox(key="workbench_module_selector")
    menu.select(next(option for option in menu.options if option.endswith(f"· {name}"))).run()
    return at


@pytest.mark.parametrize("name", ["MILP Solvers", "Fleet Routing", "AI Copilot"])
def test_a_workbench_entry_without_a_screen_offers_the_main_application(edge, name):  # noqa: F811
    at = workbench(name)
    assert not at.exception
    assert at.button(key="workbench_open_app_module").label == f"Open {name}"


def test_results_of_another_tool_do_not_break_the_export_buttons(edge):  # noqa: F811
    at = workbench("Scenario Versioning & Comparison", wb_pareto=pd.DataFrame({"Scenario": ["A"], "Cost": [1.0]}))
    assert not at.exception


def test_plan_cards_show_every_plan_at_its_real_price(edge):  # noqa: F811
    shown = text(open_module(sign_in("tenant-a"), "Subscriptions"))
    for plan, price in PLAN_PRICES.items():
        assert f"### {plan}" in shown and f"**${price}**" in shown
    assert "**+$30 add-on**" in shown
