"""V11A-12.35: Streamlit is removing ``use_container_width``. The app sets widths with ``width=`` instead."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).parents[1]
OLD = "use_container_width"


def passes_the_old_option(source: str) -> list[int]:
    """The lines at which a call gets the option, as a keyword or inside a dictionary of keywords."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.keyword) and node.arg == OLD:
            lines.append(node.value.lineno)
        if isinstance(node, ast.Dict) and any(isinstance(key, ast.Constant) and key.value == OLD for key in node.keys):
            lines.append(node.lineno)
    return lines


def test_the_check_finds_the_option_in_a_call_and_in_a_dictionary_but_not_in_a_comment():
    source = f"st.dataframe(t, {OLD}=True)\noptions = {{'{OLD}': False}}\n# {OLD}\nst.dataframe(t, width='stretch')\n"
    assert sorted(passes_the_old_option(source)) == [1, 2]


def test_no_app_file_passes_the_option_streamlit_is_removing():
    files = [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")]
    assert {"app.py", "industrial_platform.py"} <= {path.name for path in files}
    found = {str(path.relative_to(ROOT)): passes_the_old_option(path.read_text(encoding="utf-8")) for path in files}
    assert {name: lines for name, lines in found.items() if lines} == {}


def test_requirements_hold_streamlit_to_the_tested_minor_that_takes_the_new_option():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "streamlit>=1.69,<1.70" in lines
