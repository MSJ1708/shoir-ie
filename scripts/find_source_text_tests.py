"""List the tests that look for text in the source of app.py instead of running the application (ARC-08).

Such a test fails when code moves out of app.py even though nothing changed for the customer, and it can pass while the
behaviour is broken. They stand in the way of splitting app.py, so they are counted, listed and not allowed to grow.

A test is counted when it compares against the text of app.py with ``in``, ``not in``, ``.count``, ``.index``, ``.find``,
``.startswith`` or ``re.search/match/findall/finditer``. The text may be read in the test, held by a module-level name,
or read through a path variable (``APP_PATH = ROOT / "app.py"``). A read of another file is not counted, even when it
starts from the path of app.py (``APP_PATH.parent / "other.py"``).

Not seen: a test that receives the text through a fixture or a helper function. The second list in the report
(files that read app.py and are not counted) is where those turn up, because it reads the file, not the comparison.

    python scripts/find_source_text_tests.py            # print the list
    python scripts/find_source_text_tests.py --write    # rewrite docs/enterprise/ARC08_SOURCE_TEXT_TESTS.md
    python scripts/find_source_text_tests.py --check    # fail when that file is out of date
"""
from __future__ import annotations

import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
REPORT = ROOT / "docs" / "enterprise" / "ARC08_SOURCE_TEXT_TESTS.md"
SEARCH_CALLS = re.compile(r"\.(count|index|find|startswith)\(|re\.(search|findall|match|finditer)\(")
APP = "app.py"


@dataclass(frozen=True)
class Found:
    file: str
    test: str
    comparisons: tuple[str, ...]
    absent_only: bool  # every comparison says the text must not be there

    @property
    def kind(self) -> str:
        return "absence" if self.absent_only else "presence"


def _strings(node: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _mentions(text: str, names: set[str] | frozenset[str]) -> bool:
    return any(re.search(rf"\b{re.escape(name)}\b", text) for name in names)


def path_names(nodes: list[ast.AST]) -> set[str]:
    """Names that hold the path of app.py (``APP_PATH = ROOT / "app.py"``), not its text."""
    names: set[str] = set()
    for root in nodes:
        for node in ast.walk(root):
            if isinstance(node, ast.Assign) and APP in _strings(node.value) and "read_text" not in ast.unparse(node.value):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def reads_app_text(node: ast.AST, paths: set[str] | frozenset[str] = frozenset()) -> bool:
    """True when ``node`` reads the text of app.py itself, by its name or through a path variable."""
    text = ast.unparse(node)
    if "read_text" not in text:
        return False
    strings = _strings(node)
    if any(s.endswith(".py") and s != APP for s in strings):
        return False  # starts from app.py's folder or path, but reads another module
    return APP in strings or _mentions(text, paths)


def _text_names(nodes: list[ast.AST], paths: set[str]) -> set[str]:
    names: set[str] = set()
    for root in nodes:
        for node in ast.walk(root):
            if isinstance(node, ast.Assign) and reads_app_text(node.value, paths):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def _comparisons(func: ast.FunctionDef, names: set[str], paths: set[str]) -> list[tuple[str, bool]]:
    """(source of the comparison, True when it demands the text is absent) for each text search in ``func``."""
    paths = paths | path_names([func])
    local = names | _text_names([func], paths)
    found: list[tuple[str, bool]] = []
    for node in ast.walk(func):
        if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
            right = node.comparators[-1]
            if _mentions(ast.unparse(right), local) or reads_app_text(right, paths):
                found.append((ast.unparse(node), all(isinstance(op, ast.NotIn) for op in node.ops)))
        elif isinstance(node, ast.Call):
            text = ast.unparse(node)
            if (_mentions(text, local) or reads_app_text(node, paths)) and SEARCH_CALLS.search(text):
                found.append((text, False))
    return found


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def find_source_text_tests(tests_dir: Path = TESTS) -> list[Found]:
    result: list[Found] = []
    for path in sorted(tests_dir.glob("test_*.py")):
        tree = _parse(path)
        # Names set at the top of the file serve every test; a name set inside one test serves that test only.
        top = [stmt for stmt in tree.body if isinstance(stmt, ast.Assign)]
        paths = path_names(top)
        names = _text_names(top, paths)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                hits = _comparisons(node, names, paths)
                if hits:
                    result.append(Found(path.name, node.name, tuple(h[0] for h in hits), all(h[1] for h in hits)))
    return result


def other_readers(found: list[Found], tests_dir: Path = TESTS) -> list[str]:
    """Test files that read app.py and are not in ``found``: they parse it, or pass it to a helper.

    Listed because they read the file, not because they were shown to break when code moves.
    """
    counted = {item.file for item in found}
    result = []
    for path in sorted(tests_dir.glob("test_*.py")):
        if path.name in counted:
            continue
        tree = _parse(path)
        paths = path_names([tree])
        reads = any(isinstance(n, ast.Call) and reads_app_text(n, paths) for n in ast.walk(tree))
        # A path of app.py held in a table or set and read in a loop (``{label: ROOT / "app.py"}``) is not seen above.
        # A path handed to ``AppTest.from_file`` runs the application, which is the behavioural way, so it does not count.
        tabled = any(_is_app_path(item) for n in ast.walk(tree) for item in _items(n))
        if reads or (tabled and "read_text" in path.read_text(encoding="utf-8")):
            result.append(path.name)
    return result


def _items(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.Dict):
        return [v for v in node.values if v is not None]
    if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
        return list(node.elts)
    return []


def _is_app_path(node: ast.AST) -> bool:
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and isinstance(node.right, ast.Constant) and node.right.value == APP


def _cell(text: str, width: int = 90) -> str:
    text = " ".join(text.split())
    return (text[: width - 1] + "…" if len(text) > width else text).replace("|", "\\|")


def report(found: list[Found], others: list[str]) -> str:
    files = len({item.file for item in found})
    absent = sum(item.absent_only for item in found)
    lines = [
        "# Tests that search the text of app.py (ARC-08)",
        "",
        "Generated by `scripts/find_source_text_tests.py`; do not edit by hand. `tests/test_source_text_ratchet.py` fails when "
        "this file is out of date or when the number of these tests changes without the ceiling in that file.",
        "",
        f"{len(found)} tests in {files} files compare against the text of `app.py`: {len(found) - absent} demand that some text is "
        f"present and {absent} that some text is absent.",
        "",
        "Why they matter: each one fails when code moves out of `app.py` although nothing changed for the customer, and each "
        "can pass while the behaviour is broken. Splitting `app.py` (ARC-08) needs them replaced first.",
        "",
        "| Test | Text searches | Kind | First search |",
        "|---|---|---|---|",
    ]
    for item in found:
        lines.append(f"| `{item.file}::{item.test}` | {len(item.comparisons)} | {item.kind} | `{_cell(item.comparisons[0])}` |")
    lines += [
        "",
        "## Other test files that read app.py",
        "",
        f"{len(others)} more files read `app.py` without a text search the script can see: they parse it with `ast` or pass "
        "it to a helper. Splitting `app.py` can break them too (for example a test that looks for `MODULE_CATALOG` or "
        "`_EMAIL_RE` in the file). They are listed because they read the file, not because each was shown to break.",
        "",
    ]
    lines += [f"- `{name}`" for name in others]
    lines += [
        "",
        "## What was already done, and what is left",
        "",
        "- **Two absence tests** now scan every module of the application (`tests/application_text.py`: the root `*.py` "
        "files and `pages/`): `test_data_export.py::test_the_regression_table_is_saved_with_the_workspace` and "
        "`test_engineering_calculation_corrections.py::test_the_invented_results_are_gone_from_the_application`. Moving code "
        "can no longer hide a forbidden string. They still search source text; they no longer depend on where it lives, so "
        "they are not in the list above.",
        "- **Presence tests** (a route, a widget key, a function exists): run the application with `AppTest` and assert what "
        "the customer sees or what the session holds, or import the extracted function and call it. This needs the code to be "
        "reachable without running the whole script, so it goes together with the first extraction. None is replaced yet.",
        "- No code was moved out of `app.py` as part of this groundwork. ARC-08 stays open; the file is still about 11,000 lines.",
        "",
        "Count the tests again with `python scripts/find_source_text_tests.py`.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    found = find_source_text_tests()
    others = other_readers(found)
    text = report(found, others)
    if "--write" in argv:
        REPORT.write_text(text, encoding="utf-8")
        print(f"wrote {REPORT.relative_to(ROOT)}: {len(found)} tests, {len(others)} other files")
        return 0
    if "--check" in argv:
        current = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
        if current != text:
            print(f"{REPORT.relative_to(ROOT)} is out of date; run with --write", file=sys.stderr)
            return 1
        print(f"{len(found)} tests; the report is up to date")
        return 0
    for item in found:
        print(f"{item.file}::{item.test}  {len(item.comparisons)} searches  {item.kind}")
    print(f"{len(found)} tests in {len({item.file for item in found})} files; {len(others)} other files read app.py")
    for name in others:
        print(f"  other: {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
