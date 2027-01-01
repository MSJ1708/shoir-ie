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


def label(text: str) -> str:
    """A label without its icon, Markdown marks or closing punctuation."""
    return re.sub(r"^[^\w(]+|[\s:.]+$", "", " ".join(text.split()).replace("**", ""))


def not_in_the_application(names: set[str]) -> list[str]:
    """The names that are neither a whole string of the application nor the text of one of its HTML elements."""
    texts = texts_in_the_app()
    labels = {label(text) for text in texts}
    return sorted(name for name in names
                  if label(name) not in labels and not any(f">{label(name)}<" in text for text in texts))


def test_every_name_in_bold_is_in_the_application():
    names = set(re.findall(r"\*\*(.+?)\*\*", GUIDE.read_text(encoding="utf-8"), flags=re.S))
    assert len(names) > 60
    assert not_in_the_application(names) == []


def test_a_name_that_is_only_part_of_a_longer_text_is_not_accepted():
    assert not_in_the_application({"Open study", "Open stud", "Save the"}) == ["Open stud", "Save the"]


def test_the_guide_is_linked_from_the_readme():
    assert "(docs/USER_GUIDE.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
