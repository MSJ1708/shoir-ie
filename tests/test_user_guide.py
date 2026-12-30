"""The user guide names screens and buttons. A rename must reach the guide too."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "USER_GUIDE.md"


def texts_in_the_app() -> list[str]:
    """Every string written in the application's code (comments and variable names do not count)."""
    found = []
    for path in [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")]:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        found += [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    return found


def test_every_name_in_bold_is_in_the_application():
    names = set(re.findall(r"\*\*(.+?)\*\*", GUIDE.read_text(encoding="utf-8"), flags=re.S))
    assert len(names) > 60
    texts = texts_in_the_app()
    assert sorted(name for name in names if not any(" ".join(name.split()) in text for text in texts)) == []


def test_the_guide_is_linked_from_the_readme():
    assert "(docs/USER_GUIDE.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
