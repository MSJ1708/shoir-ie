"""Authentication boundary tests for the Research Quality Center page."""
from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "pages" / "Research_Quality_Center.py"


def test_anonymous_visitor_is_stopped_before_research_workspace_initializes():
    at = AppTest.from_file(PAGE, default_timeout=45).run(timeout=45)

    assert not at.exception, "\n".join(str(error.value) for error in at.exception)
    assert any(
        "Sign in with an authenticated SHOIR-IE account" in str(item.value)
        for item in at.error
    )
    assert "rq_test" not in at.session_state
    assert "rq_reg" not in at.session_state



def test_authenticated_starter_is_denied_research_pack_workspace():
    at = AppTest.from_file(PAGE, default_timeout=60)
    at.session_state["current_user"] = "starter-research-test"
    at.session_state["authenticated"] = True
    at.session_state["user_tier"] = "Starter"
    at.run(timeout=60)

    assert not at.exception, "\n".join(str(error.value) for error in at.exception)
    assert any(
        "requires the existing Research Pack entitlement" in str(item.value)
        for item in at.error
    )
    assert "shoir_research_workspace_projects" not in at.session_state


def test_authenticated_research_pack_can_open_research_workspace_empty_state():
    at = AppTest.from_file(PAGE, default_timeout=60)
    at.session_state["current_user"] = "research-pack-test"
    at.session_state["authenticated"] = True
    at.session_state["user_tier"] = "Research Pack ($30 add-on)"
    at.run(timeout=60)

    assert not at.exception, "\n".join(str(error.value) for error in at.exception)
    assert any("Research Projects & Linked Data" in str(item.value) for item in at.subheader)
    assert "shoir_research_workspace_projects" in at.session_state
    assert at.session_state["_shoir_research_project_loaded_user"] == "research-pack-test"
