"""Tests for the private IEOM workspace entry point and admin access boundary."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "ieom_admin_workspace_smoke.py"
OLD_PUBLIC_PAGE = ROOT / "pages" / "IEOM_2027_Competition_Workbench.py"


def _run(state=None):
    at = AppTest.from_file(FIXTURE, default_timeout=120)
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run(timeout=120)
    assert not at.exception, "\n".join(str(error.value) for error in at.exception)
    return at


def test_ieom_workspace_is_not_a_customer_auto_discovered_page():
    assert not OLD_PUBLIC_PAGE.exists()


def test_ieom_workspace_blocks_guest_access():
    at = _run()
    assert any("Restricted workspace" in str(item.value) for item in at.error)


def test_ieom_workspace_blocks_non_admin_even_with_research_pack():
    at = _run({
        "current_user": "customer-research-user",
        "authenticated": True,
        "user_role": "Engineer",
        "user_tier": "Research Pack",
    })
    assert any("Restricted workspace" in str(item.value) for item in at.error)
    assert not any("Daikin Undergraduate Research" in str(item.value) for item in at.subheader)


def test_ieom_workspace_renders_for_authorized_admin_without_research_pack():
    at = _run({
        "current_user": "sho",
        "authenticated": True,
        "user_role": "Enterprise Admin",
        "user_tier": "Enterprise",
    })
    headings = [str(item.value) for item in at.subheader]
    assert any("Daikin Undergraduate Research" in item for item in headings)
    assert any("University inventory" in item for item in headings)
    assert any("Multi-period replenishment" in item for item in headings)
    assert any("Simulation Competition software compliance" in item for item in headings)
    assert any("research poster" in item.lower() for item in headings)
    assert not any("Restricted workspace" in str(item.value) for item in at.error)
