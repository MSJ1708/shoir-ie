"""Regression tests for specialist-tool Streamlit result rendering."""

from pathlib import Path


def test_t026_warning_is_rendered_without_a_bare_delta_generator_expression():
    source = (
        Path(__file__).resolve().parents[1] / "pages" / "Industrial_Engineering_Workbench.py"
    ).read_text(encoding="utf-8")

    unsafe_expression = (
        'st.warning(result["warning"]) if result["status"] != "CALCULATED" '
        'else st.caption(result["warning"])'
    )
    assert unsafe_expression not in source

    # The explicit branch displays the warning/caption but does not leave a
    # DeltaGenerator return value as a bare expression for Streamlit magic.
    assert 'if result["status"] != "CALCULATED":\n                                st.warning(result["warning"])' in source
    assert 'else:\n                                st.caption(result["warning"])' in source
