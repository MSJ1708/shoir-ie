from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_research_quality_center_renders_with_safe_demo_state():
    root = Path(__file__).resolve().parents[1]
    page = root / "pages" / "Research_Quality_Center.py"
    app = AppTest.from_file(page, default_timeout=120)
    app.run(timeout=120)
    assert not app.exception, "\\n".join(str(error.value) for error in app.exception)
    assert app.button(key="rq_t1").disabled
    assert app.button(key="rq_reg").disabled
    assert app.button(key="rq_surrogate").disabled
    assert app.button(key="rq_shock").disabled
