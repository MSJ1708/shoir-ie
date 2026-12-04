"""Streamlit integration checks for the IEOM 2027 competition page."""
from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "pages" / "IEOM_2027_Competition_Workbench.py"


def test_ieom_competition_workbench_blocks_guest_access():
    at = AppTest.from_file(PAGE, default_timeout=90)
    at.run(timeout=90)
    assert not at.exception, "\n".join(str(error.value) for error in at.exception)
    assert any("Sign in with an active Shoir-IE account" in str(item.value) for item in at.error)


def test_ieom_competition_workbench_renders_for_research_pack_user():
    at = AppTest.from_file(PAGE, default_timeout=120)
    at.session_state["current_user"] = "ieom-research-checker"
    at.session_state["authenticated"] = True
    at.session_state["user_tier"] = "Research Pack"
    at.run(timeout=120)

    assert not at.exception, "\n".join(str(error.value) for error in at.exception)
    headings = [str(item.value) for item in at.subheader]
    assert any("Daikin Undergraduate Research" in item for item in headings)
    assert any("University inventory" in item for item in headings)
    assert any("Multi-period replenishment" in item for item in headings)
    assert any("Simulation Competition software compliance" in item for item in headings)
    assert any("research poster" in item.lower() for item in headings)
    assert not any("requires the Research Pack" in str(item.value) for item in at.error)