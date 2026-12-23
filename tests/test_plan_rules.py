"""Plans: base plans are cumulative, the Research Pack is an add-on, and every screen uses the same rules."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import durable_account_store
from fake_edge import FakeEdge
from industrial_platform import tier_allows as platform_allows
from industrial_platform_excellence import MODULE_MATRIX, module_availability, tier_matrix
from industrial_platform_excellence import tier_allows as workbench_allows
from shoir_application_shell import _module_target_section
from shoir_tier_capabilities import (
    BASE_TIERS, MODULE_REQUIREMENTS, PLAN_LABELS, RESEARCH_PACK, available_modules, copilot_capabilities, copilot_gate,
    normalize_tier, plan_at_sign_in, plan_label, plan_parts, plan_price, tier_allows,
)
from shoir_universal_engine import action_gate

ROOT = Path(__file__).resolve().parents[1]
BARE = "Research Pack ($30 add-on)"


@pytest.fixture
def edge(monkeypatch, tmp_path):
    fake = FakeEdge()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(durable_account_store, "_edge_call", fake)
    return fake


# --- the rules ----------------------------------------------------------------------

@pytest.mark.parametrize("base", BASE_TIERS)
@pytest.mark.parametrize("pack", [False, True])
def test_the_research_pack_adds_research_tools_and_nothing_else(base, pack):
    plan = plan_label(base, pack)
    assert plan_parts(plan) == (base, pack)
    for required in BASE_TIERS:
        assert tier_allows(plan, required) == (BASE_TIERS.index(base) >= BASE_TIERS.index(required))
    assert tier_allows(plan, RESEARCH_PACK) is pack


def test_the_pack_alone_does_not_open_paid_plans():
    assert [tier_allows(BARE, required) for required in BASE_TIERS] == [True, False, False, False, False]
    assert tier_allows(BARE, RESEARCH_PACK)
    opened = available_modules(BARE, MODULE_REQUIREMENTS)
    assert {MODULE_REQUIREMENTS[name] for name in opened} == {"Starter", RESEARCH_PACK}


@pytest.mark.parametrize("label", [
    "Not Enterprise", "Expired Enterprise Tier", "Enterprise (Cancelled)", "Provisional", "Enterprise Tier + something", "Enterprise Tier + Starter Tier",
    "Research Pack (refunded)", "", None, "enterprise\nplus and more",
])
def test_a_label_that_is_not_a_plan_gives_starter(label):
    assert plan_parts(label) == ("Starter", False)


@pytest.mark.parametrize("label, plan", [
    ("enterprise tier", "Enterprise"), (" Mid-Tier  Pro ($79) ", "Mid-Tier Pro"), ("Industrial Enterprise", "Enterprise Plus"),
    ("Free Trial", "Mid-Tier Pro"), ("Enterprise + Research Pack", "Enterprise + Research Pack"), (BARE, "Research Pack"),
])
def test_known_spellings_are_recognised_and_stay_the_same_when_repeated(label, plan):
    assert normalize_tier(label) == plan == normalize_tier(plan)


def test_an_unknown_requirement_is_refused():
    assert not tier_allows("Enterprise Plus Tier ($399)", "Gold")
    assert not tier_allows("Enterprise Plus Tier ($399)", "")


def test_all_gates_use_one_rule():
    assert platform_allows is workbench_allows is tier_allows
    assert {name: tier for _, name, tier in MODULE_MATRIX} == {name: MODULE_REQUIREMENTS[name] for _, name, _ in MODULE_MATRIX}
    # The Workbench used to count a Mid-Tier plan as Professional.
    table = module_availability("Mid-Tier Pro ($79)").set_index("Module")["Available"]
    assert not table["Advanced Planning & Scheduling"] and not table["Capital Investment & Engineering Economics"]
    assert table["MEIO Matrix"] and table["AI Copilot"]
    assert list(tier_matrix()["Tier"]) == [*BASE_TIERS, RESEARCH_PACK]


def test_the_copilot_keeps_the_pack_of_a_combined_plan():
    plan = normalize_tier(plan_label("Mid-Tier Pro", True))
    assert copilot_gate("run hypothesis testing", plan) is None
    assert copilot_gate("run Monte Carlo simulation", plan)["required_tier"] == "Enterprise"
    assert copilot_capabilities(plan, ["Research AI", "Control Tower", "MEIO Matrix"])["modules"] == ["Research AI", "MEIO Matrix"]


def test_action_levels_do_not_match_words_in_a_label():
    assert action_gate("Prepare", "Enterprise Tier ($199)")["allowed"]
    for label in (BARE, "Not Enterprise", "Mid-Tier Pro ($79)"):
        assert not action_gate("Prepare", label)["allowed"]
        assert not action_gate("Execute", label, approved=True)["allowed"]


def test_an_account_from_before_the_rule_keeps_its_access_until_it_renews():
    kept = plan_at_sign_in(BARE)
    assert plan_parts(kept) == ("Enterprise", True) and not tier_allows(kept, "Enterprise Plus")
    for label in PLAN_LABELS.values():
        assert plan_at_sign_in(label) == label
    assert plan_price("Enterprise", True) == 229


def test_the_account_service_sells_the_same_plans():
    source = (ROOT / "supabase/functions/shoir-persistence/security.ts").read_text(encoding="utf-8")
    listed = re.findall(r'^  "(.+)",$', source[source.index("const BASE_PLANS"):source.index("const RESEARCH_PACK")], re.M)
    assert listed == list(PLAN_LABELS.values())
    assert f'const RESEARCH_PACK = "{BARE}";' in source


# --- the app ------------------------------------------------------------------------

def sign_in(edge, plan: str) -> AppTest:
    edge.account("tenant-a")["tier"] = plan
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    at.text_input(key="signin_username_input").input("tenant-a")
    at.text_input(key="signin_password_input").input("synthetic")
    at.button(key="btn_sign_action").click().run()
    assert not at.exception and at.session_state["authenticated"]
    return at


def go_to(at: AppTest, module: str) -> AppTest:
    at.session_state["_shoir_requested_module"] = module
    at.session_state["shoir_shell_section"] = _module_target_section(module)
    return at.run()


def test_a_small_plan_with_the_pack_opens_research_but_not_enterprise(edge):
    at = go_to(sign_in(edge, plan_label("Starter", True)), "Statistical Hypothesis Testing")
    assert not at.exception and at.session_state["selected_module"] == "Statistical Hypothesis Testing"
    go_to(at, "Monte Carlo Sim")
    assert at.session_state["selected_module"] != "Monte Carlo Sim"


def test_a_module_outside_the_plan_does_not_run_when_the_session_asks_for_it(edge, monkeypatch):
    at = sign_in(edge, "Starter Tier ($29)")
    import shoir_application_shell

    # Stands for any menu, saved session or link that returns a module it should not.
    monkeypatch.setattr(shoir_application_shell, "render_application_shell", lambda **_: ("Predictive Maintenance Hub", None))
    at.run()
    assert not at.exception
    assert "Predictive Maintenance Hub is not part of your plan (Starter)." in [w.value for w in at.warning]
    assert not any("Dispatch" in b.label for b in at.button)


def renewal(at: AppTest, key: str):
    return at.selectbox(key=f"{key}_plan"), at.checkbox(key=f"{key}_research")


def test_adding_the_pack_keeps_the_base_plan(edge):
    at = sign_in(edge, "Enterprise Plus Tier ($399)")
    plan, pack = renewal(at, "active_renewal")
    assert plan.value == "Enterprise Plus" and pack.value is False
    pack.check()
    at.text_input(key="active_renewal_reference").input("REF-1")
    next(b for b in at.button if b.label == "Request renewal review").click().run()
    sent = [body for action, body in edge.calls if action == "renew_request"]
    assert [body["tier"] for body in sent] == ["Enterprise Plus Tier ($399) + Research Pack ($30 add-on)"]


def test_an_older_research_account_is_asked_for_a_base_plan(edge):
    at = sign_in(edge, BARE)
    assert plan_parts(at.session_state["user_tier"]) == ("Enterprise", True)
    plan, pack = renewal(at, "active_renewal")
    assert plan.value is None and pack.value is True
    at.text_input(key="active_renewal_reference").input("REF-1")
    next(b for b in at.button if b.label == "Request renewal review").click().run()
    assert "Choose a base plan." in [w.value for w in at.warning]
    assert not [action for action, _ in edge.calls if action == "renew_request"]


def test_a_new_customer_chooses_a_base_plan(edge):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    choice = next(box for box in at.selectbox if box.label == "Choose Subscription Tier")
    assert list(choice.options) == list(PLAN_LABELS.values())


def test_the_account_page_opens_without_an_error(edge):
    at = sign_in(edge, "Starter Tier ($29)")
    at.session_state["shoir_shell_surface"] = "edit_account"
    at.run()
    assert not at.exception
    assert "👤 Profile Setup & Edit Account" in [h.value for h in at.header]
