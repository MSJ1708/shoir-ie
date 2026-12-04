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
    rendered = "\n".join(str(item.value) for item in at.markdown)
    assert "SHOIR-IE Competition Workbench" in rendered
    assert "Daikin Undergraduate Research" in rendered
    assert "Siemens Undergraduate Student Paper" in rendered
    assert "Supply Chain and Logistics" in rendered
    assert "Simul8" in rendered
    assert "Poster" in rendered
    assert any(button.key == "ieom_page_templates" for button in at.button)
    assert any(button.key == "ieom_simul8_companion_download" for button in at.button)
