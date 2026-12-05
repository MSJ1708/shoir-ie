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
