"""Write docs/enterprise/TRACEABILITY_MAP.csv and .md: every requirement and every defect, with the files and tests that back it.

One row for each of the 329 requirements and each of the 275 defects. Nothing is inferred from a name or a guess. A link is
listed only when it can be checked on disk:

* ``code_paths`` and ``doc_paths``: files that the register row names and that exist in the repository.
* ``named_tests``: test files that the row names (``tests/test_x.py`` or the bare ``test_x``) and that exist.
* ``named_scripts``: scripts and CI workflows that the row names as its check and that exist. A workflow counts as a check; a script counts
  only if it has a ``--check`` mode (or plants faults), because one that cannot fail proves nothing.
* ``derived_tests``: test files that import a module the row names, or read a document the row names. This says a test
  touches the code. It does not say that the test proves the requirement, so it never counts as a named test.
* ``unresolved``: names the row cites that match no file. They are listed, not dropped.

``claim_check`` says whether a row that calls itself finished has a named test. A named test does not count when the row's own text
uses one of the phrases in ``DENIES_TEST`` (a list: a row worded another way is not caught), when the file is a helper such as
``conftest.py``, or when a test function is named in a clause whose test files do not define it. ``--check`` fails when the files are out of date for the columns that depend only on the
registers and on the files they name. ``derived_tests`` follows the test files that exist and is refreshed by ``--write``; for the
same reason a row's level may move between ``DERIVED_ONLY`` and ``NO_TEST_LINK`` without ``--check`` calling that drift.

    python scripts/build_traceability_map.py --check
    python scripts/build_traceability_map.py --write
"""
from __future__ import annotations

import argparse
import ast
import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "enterprise"
GAP_CSV = DOCS / "ENTERPRISE_GAP_REGISTER.csv"
REQ_CSV = DOCS / "PROMPT_REQUIREMENTS_TRACEABILITY.csv"
MAP_CSV = DOCS / "TRACEABILITY_MAP.csv"
MAP_MD = DOCS / "TRACEABILITY_MAP.md"

COLUMNS = ("register", "id", "status", "summary", "trace_level", "claim_check", "code_paths", "doc_paths",
           "named_tests", "named_scripts", "derived_tests", "unresolved")
STABLE = tuple(c for c in COLUMNS if c != "derived_tests")
FINISHED_DEFECT = {"TEST_PASSED", "INDEPENDENTLY_VALIDATED", "CLOSED", "IMPLEMENTED"}
FINISHED_REQUIREMENT = {"IMPLEMENTED", "VERIFIED"}
CODE_SUFFIXES = (".py", ".ts", ".sql", ".yml", ".yaml")
DENO_TEST_SUFFIX = "_test.ts"
# A script or a CI workflow named as the check is an executable check, though it is not a test file.
CHECK_PREFIXES = ("scripts/", ".github/workflows/")
FILE_NAME = re.compile(r"\.?[A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:py|ts|sql|yml|yaml|md|csv|json|toml|txt|cfg|ini|sh)\b|\b(?:Dockerfile|Makefile)\b")
TEST_FUNCTION = re.compile(r"^\s*(?:async\s+)?def (test_[A-Za-z0-9_]+)", re.M)
TEST_NAME = re.compile(r"\btest_[A-Za-z0-9_]+")
# A clause is the text between ``;``, a line break or ``|``. A test function named in a clause that names test files must be defined in one of
# them (``tests/test_x.py::test_f``, ``tests/test_x.py: test_a, test_b``, ``test_x.py::TestX::test_f``, `` `test_x.py` `test_f` ``).
CLAUSE = re.compile(r"[;\n|]")
# Phrases that say a row has no test, or that one is only planned or only done by hand. A named test next to them proves nothing. This
# is a list of phrases, not a reading of the sentence: a row can still be worded in a way that is not listed, and ``OK`` never says that
# the test is the right one. "planned" counts only in the forms below, so "checks the planned dates" does not.
DENIES_TEST = re.compile(
    r"\bno\s+(?:(?:automated|unit|integration|regression|browser|end-to-end|e2e|manual|real|live)\s+){0,3}tests?\b"
    r"(?!\s+(?:(?:was|were|is|are|has|have)\s+)?(?:failed|fails|failures?|skipped)\b)"
    r"(?!\s+(?:databases?|db|data|fixtures?|accounts?|users?|environments?|servers?|harness)\s+(?:(?:is|are)\s+)?(?:needed|required|used)\b)"
    r"|\buntested\b(?!\s+(?:input|inputs|values?)\b)"
    r"|(?:\bnot|n['\u2019]t)\s+(?:yet\s+)?(?:automated|covered|tested|written)\b"
    r"|\b(?:does|did|do)(?:\s+not|n['\u2019]t)(?:\s+yet)?\s+(?:cover|test)\b|\bcan(?:not|['\u2019]t)\s+(?:cover|test)\b"
    r"|\b(?:lacks?|without)\s+(?:an?\s+|any\s+)?tests?\b(?!\s+(?:databases?|data|fixtures?|environments?|harness|servers?|db|accounts?|users?)\b)"
    r"|\btests?\s+(?:is\s+|are\s+)?missing\b(?!\s+(?!(?:for|in|from|on)\b)\w)|\bmissing\s+tests?\b(?!\s+(?:data|files?|fixtures?)\b)"
    r"|\b(?:manual|manually|by\s+hand)\s+(?:check|test|only)\b|\b(?:to|will|yet\s+to)\s+be\s+(?:written|added|done)\b"
    r"|\b(?:is|are|only|still)\s+planned\b|\bplanned\s*[:)]|\(\s*planned\b|\bplanned\s+(?:tests?|checks?)\b", re.I)
TEST_FILE = re.compile(r"tests/test_[A-Za-z0-9_]+\.py")
FOLDERS = ("", "pages", "scripts", "tests", "docs", "docs/enterprise", "docs/release", "supabase/functions/shoir-persistence",
           "supabase/migrations", ".github/workflows", ".claude/rules")


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def repository_files(root: Path) -> dict[str, list[str]]:
    """File name -> repository paths, for the folders that hold code, tests, scripts and documents."""
    found: dict[str, list[str]] = {}
    for folder in FOLDERS:
        base = root / folder if folder else root
        if base.is_dir():
            for path in sorted(base.glob("*")):
                if path.is_file():
                    found.setdefault(path.name, []).append(path.relative_to(root).as_posix())
    return found


def resolve(text: str, files: dict[str, list[str]], root: Path) -> tuple[list[str], list[str]]:
    """The existing files that ``text`` names, and the names that match no file or more than three."""
    paths: list[str] = []
    unresolved: list[str] = []
    for token in dict.fromkeys(FILE_NAME.findall(text)):
        token = token.removeprefix("./").strip("/")
        if "/" in token and (root / token).is_file():
            paths.append(token)
            continue
        matches = files.get(token.rsplit("/", 1)[-1], [])
        wanted = [m for m in matches if m.endswith(token)] if "/" in token else matches
        if 0 < len(wanted) <= 3:
            paths.extend(wanted)
        else:
            unresolved.append(token)
    return list(dict.fromkeys(paths)), unresolved


def test_functions(root: Path) -> dict[str, list[str]]:
    """Test function name -> the test files that define it."""
    found: dict[str, list[str]] = {}
    for path in sorted((root / "tests").glob("test_*.py")):
        for name in TEST_FUNCTION.findall(path.read_text(encoding="utf-8", errors="replace")):
            found.setdefault(name, []).append(path.relative_to(root).as_posix())
    return found


def named_tests(text: str, root: Path, functions: dict[str, list[str]] | None = None) -> tuple[list[str], list[str]]:
    """Test files named in ``text``: as ``tests/test_x.py``, as the bare file name ``test_x``, or by a test function in the file.

    A function named beside a file (``tests/test_x.py::test_f``) counts only when that file defines it. Returns the files, and
    the test names that match neither a file nor a function, or that are not in the file named beside them.
    """
    functions = test_functions(root) if functions is None else functions
    # For each test function name: the test files named in the clauses where it appears.
    beside: dict[str, set[str]] = {}
    for clause in CLAUSE.split(text):
        plain = re.sub(r"(?:tests/)?(test_[A-Za-z0-9_]+)\.py", r"\1", clause)
        names = TEST_NAME.findall(plain)
        files = {f"tests/{n}.py" for n in names if (root / "tests" / f"{n}.py").is_file()}
        for name in names:
            if files and name not in {n for n in names if (root / "tests" / f"{n}.py").is_file()}:
                beside.setdefault(name, set()).update(files)
    found: list[str] = []
    missing: list[str] = []
    for name in dict.fromkeys(TEST_NAME.findall(re.sub(r"(?:tests/)?(test_[A-Za-z0-9_]+)\.py", r"\1", text))):
        if (root / "tests" / f"{name}.py").is_file():
            found.append(f"tests/{name}.py")
        elif name in functions and name in beside and not beside[name] & set(functions[name]):
            missing.append(f"{name} (not in {', '.join(sorted(beside[name]))})")
        elif name in functions:
            found.extend(functions[name])
        else:
            missing.append(name)
    return list(dict.fromkeys(found)), missing


def test_imports(root: Path) -> dict[str, tuple[set[str], str]]:
    """For each test file: the top-level modules it imports, and its text (to find the documents it reads)."""
    result = {}
    for path in sorted((root / "tests").glob("test_*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        modules: set[str] = set()
        try:
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.Import):
                    modules.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    modules.add(node.module.split(".")[0])
        except SyntaxError:
            pass
        result[path.relative_to(root).as_posix()] = (modules, text)
    return result


def _exits_with_failure(node: ast.AST) -> bool:
    """A call such as ``sys.exit(1)`` or ``sys.exit(main())``: an exit call whose argument is not the constant 0 or None."""
    if not isinstance(node, ast.Call) or getattr(node.func, "attr", getattr(node.func, "id", "")) not in ("exit", "_exit", "SystemExit"):
        return False
    return not (not node.args or (isinstance(node.args[0], ast.Constant) and node.args[0].value in (0, None)))


def is_check(root: Path, path: str) -> bool:
    """A CI workflow is an executable check. A script is one only when it has a ``--check`` mode (or is named ``plant_*``) and can fail.

    Python scripts are read as code: ``--check`` counts only as a string in the program (``add_argument("--check")``, ``"--check" in
    sys.argv``, ``startswith("--check=")``), not in a comment or a docstring, and the script must contain a way to fail (``assert``,
    ``raise`` or an exit call with an argument other than 0). Other scripts count when a line that is not a comment contains
    ``--check``. Known limits: a script that only runs ``git diff --check`` and has an unrelated ``raise`` counts, and so does a shell
    script that only echoes ``--check``; a person has to judge whether the check is the right one.
    """
    if path.startswith(".github/workflows/"):
        return True
    name = path.rsplit("/", 1)[-1]
    text = (root / path).read_text(encoding="utf-8", errors="replace")
    if name.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return False
        has_mode = name.startswith("plant_") or any(isinstance(n, ast.Constant) and isinstance(n.value, str) and (n.value == "--check" or n.value.startswith("--check="))
            for n in ast.walk(tree))
        return has_mode and any(isinstance(n, (ast.Assert, ast.Raise)) or _exits_with_failure(n) for n in ast.walk(tree))
    return any("--check" in line for line in text.splitlines() if not line.lstrip().startswith("#")) or name.startswith("plant_")


def derive(paths: list[str], tests: dict[str, tuple[set[str], str]]) -> list[str]:
    """Test files that import a module in ``paths`` (except app.py, which nearly every test runs) or read a document in it."""
    out = []
    for test, (modules, text) in tests.items():
        for path in paths:
            name = path.rsplit("/", 1)[-1]
            if path.endswith(".py") and "/" not in path and name != "app.py" and path[:-3] in modules:
                out.append(test)
            elif path.endswith((".md", ".csv")) and name in text:
                out.append(test)
    return sorted(dict.fromkeys(out))


def row_for(register: str, row: dict[str, str], root: Path, files, tests, functions) -> dict[str, str]:
    if register == "defect":
        ident, status, summary = row["id"], row["status"], f"{row['component']}: {row['evidence']}"
        cited, check = f"{row['component']} {row['solution']} {row['evidence']}", row["test_method"]
        finished = status in FINISHED_DEFECT
    else:
        ident, status, summary = row["requirement_id"], row["status"], row["requirement_summary"]
        cited = f"{row['implementation_location']} {row['destination_section']}"
        check = f"{row['tests']} {row['expected_evidence']}"
        finished = status in FINISHED_REQUIREMENT
    paths, unresolved = resolve(cited, files, root)
    check_paths, check_unresolved = resolve(check, files, root)
    tests_named, tests_missing = named_tests(check, root, functions)
    scripts = [p for p in check_paths if p.startswith(CHECK_PREFIXES)]
    checking = [p for p in scripts if is_check(root, p)]
    # A Deno test file (``*_test.ts``) is a test when the row names it as its check, and never counts as implementation.
    deno_tests = [p for p in check_paths if p.endswith(DENO_TEST_SUFFIX)]
    paths = [p for p in dict.fromkeys(paths + [p for p in check_paths if not p.startswith(("tests/",) + CHECK_PREFIXES)])
             if not p.endswith(DENO_TEST_SUFFIX)]
    code = [p for p in paths if p.endswith(CODE_SUFFIXES) and not p.startswith(("tests/",) + CHECK_PREFIXES)]
    docs = [p for p in paths if not p.endswith(CODE_SUFFIXES)]
    named = sorted(dict.fromkeys(tests_named + [p for p in check_paths if TEST_FILE.fullmatch(p)] + deno_tests))  # not conftest.py or a helper
    derived = [t for t in derive(code + docs, tests) if t not in named]
    unresolved = sorted(dict.fromkeys(unresolved + check_unresolved + tests_missing))
    if register == "requirement" and status == "PROCESS_RULE":
        level = "PROCESS_RULE"
    elif named:
        level = "NAMED_TEST"
    elif checking:
        level = "NAMED_SCRIPT_ONLY"
    elif derived:
        level = "DERIVED_ONLY"
    elif code or docs:
        level = "NO_TEST_LINK"
    else:
        level = "NO_IMPLEMENTATION_POINTER"
    if not finished:
        claim = "NOT_CLAIMED"
    elif (named or checking) and DENIES_TEST.search(check):
        claim = "TEXT_DENIES_TEST"
    elif named or checking:
        claim = "UNRESOLVED_REFERENCE" if unresolved else "OK"
    elif scripts:
        claim = "SCRIPT_WITHOUT_CHECK_MODE"
    elif docs and not code:
        claim = "DOCUMENT_ONLY"
    else:
        claim = "NO_NAMED_TEST"
    return {"register": register, "id": ident, "status": status, "summary": " ".join(summary.split())[:160],
            "trace_level": level, "claim_check": claim, "code_paths": "; ".join(code), "doc_paths": "; ".join(docs),
            "named_tests": "; ".join(named), "named_scripts": "; ".join(scripts), "derived_tests": "; ".join(derived[:3]) + (f" (+{len(derived) - 3})" if len(derived) > 3 else ""),
            "unresolved": "; ".join(unresolved)}


def build(root: Path = ROOT, gap_csv: Path | None = None, req_csv: Path | None = None) -> list[dict[str, str]]:
    files, tests, functions = repository_files(root), test_imports(root), test_functions(root)
    gaps, reqs = read(gap_csv or GAP_CSV), read(req_csv or REQ_CSV)
    return ([row_for("requirement", r, root, files, tests, functions) for r in reqs]
            + [row_for("defect", g, root, files, tests, functions) for g in gaps])


def render_summary(rows: list[dict[str, str]]) -> str:
    levels = ("NAMED_TEST", "NAMED_SCRIPT_ONLY", "DERIVED_ONLY", "NO_TEST_LINK", "NO_IMPLEMENTATION_POINTER", "PROCESS_RULE")
    by = Counter((r["register"], r["trace_level"]) for r in rows)
    claims = Counter((r["register"], r["claim_check"]) for r in rows)
    lines = [
        "# Traceability map", "",
        "Generated by `scripts/build_traceability_map.py` from the two registers and the files they name. Do not edit by hand.",
        "`TRACEABILITY_MAP.csv` has one row for each requirement and each defect. A link is listed only when it can be checked on",
        "disk. A test that merely imports a module the row names is shown as `derived_tests` and never counts as proof.", "",
        f"Rows: {sum(1 for r in rows if r['register'] == 'requirement')} requirements and {sum(1 for r in rows if r['register'] == 'defect')} defects.", "",
        "## What backs each row", "", "| Trace level | Requirements | Defects |", "|---|---:|---:|",
        *[f"| {level} | {by[('requirement', level)]} | {by[('defect', level)]} |" for level in levels], "",
        "- `NAMED_TEST`: the row names a test file that exists.",
        "- `NAMED_SCRIPT_ONLY`: the row names a script or a CI workflow as its check, and no test file.",
        "- `DERIVED_ONLY`: no named test, but a test imports the code or reads the document the row names.",
        "- `NO_TEST_LINK`: files exist, and nothing tests them by name or import.",
        "- `NO_IMPLEMENTATION_POINTER`: the row names no file that exists.",
        "- `PROCESS_RULE`: a rule about how work is done; evidence is that the process was followed.", "",
        "## Rows that call themselves finished", "", "| Claim check | Requirements | Defects |", "|---|---:|---:|",
        *[f"| {c} | {claims[('requirement', c)]} | {claims[('defect', c)]} |" for c in ("OK", "DOCUMENT_ONLY", "NO_NAMED_TEST", "TEXT_DENIES_TEST", "SCRIPT_WITHOUT_CHECK_MODE", "UNRESOLVED_REFERENCE", "NOT_CLAIMED")], "",
        "- `OK`: finished, and a named test or script exists. It does not say that the test is the right one for the row: whether it proves the requirement is a person's judgement.",
        "- `DOCUMENT_ONLY`: finished, and the row names documents and no code and no test. Whether a test applies is not decided here; each row is listed below.",
        "- `NO_NAMED_TEST`: **finished on paper, with no named test.** Each is listed below and is work to do or to explain.",
        "- `TEXT_DENIES_TEST`: finished, and the row names a test but its own text says there is none, or that one is only planned.",
        "- `SCRIPT_WITHOUT_CHECK_MODE`: finished, and the only check named is a script that has no `--check` mode, so it cannot fail.",
        "- `UNRESOLVED_REFERENCE`: finished, but the row names a test or file that does not exist, or a test function that is not in the file named beside it.",
        "- `NOT_CLAIMED`: the row does not say it is finished.", "",
    ]
    flagged = [r for r in rows if r["claim_check"] in ("NO_NAMED_TEST", "TEXT_DENIES_TEST", "SCRIPT_WITHOUT_CHECK_MODE", "UNRESOLVED_REFERENCE")]
    lines += [f"## Finished without a named test, or naming a file that does not exist ({len(flagged)})", ""]
    lines += ["| Register | ID | Status | Claim check | Unresolved |", "|---|---|---|---|---|"]
    lines += [f"| {r['register']} | {r['id']} | {r['status']} | {r['claim_check']} | {r['unresolved'] or '—'} |" for r in flagged]
    document_only = [r for r in rows if r["claim_check"] == "DOCUMENT_ONLY"]
    lines += ["", f"## Finished with a document as the only evidence ({len(document_only)})", "",
              "Each of these may need a test. This list does not say that none applies.", "",
              "| Register | ID | Status | Document |", "|---|---|---|---|"]
    lines += [f"| {r['register']} | {r['id']} | {r['status']} | {r['doc_paths'] or '—'} |" for r in document_only]
    return "\n".join(lines) + "\n"


def write(rows: list[dict[str, str]]) -> None:
    with MAP_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
    MAP_MD.write_text(render_summary(rows), encoding="utf-8", newline="\n")


def problems(rows: list[dict[str, str]], stored: list[dict[str, str]], gaps: list[dict[str, str]], reqs: list[dict[str, str]]) -> list[str]:
    found = []
    if len(rows) != len(gaps) + len(reqs):
        found.append(f"{len(rows)} rows for {len(gaps)} defects and {len(reqs)} requirements")
    if {(r["register"], r["id"]) for r in rows if r["register"] == "defect"} != {("defect", g["id"]) for g in gaps}:
        found.append("the defects of the map are not the defects of the register")
    for needed in ("V11-15", "V11-16"):
        if ("defect", needed) not in {(r["register"], r["id"]) for r in rows}:
            found.append(f"defect {needed} is not in the map")
    if [(r["register"], r["id"]) for r in stored] != [(r["register"], r["id"]) for r in rows]:
        found.append("TRACEABILITY_MAP.csv does not list the same rows, in the same order; run --write")
    else:
        for have, want in zip(stored, rows):
            for column in STABLE:
                if column == "trace_level" and {have.get(column), want[column]} <= {"DERIVED_ONLY", "NO_TEST_LINK"}:
                    continue  # which of these two it is follows the test files that exist; --write refreshes it
                if have.get(column) != want[column]:
                    found.append(f"{want['id']}: column {column} is out of date; run --write")
    return found


_FOLLOWS_TEST_FILES = re.compile(r"^\| (?:DERIVED_ONLY|NO_TEST_LINK) \|.*$", re.M)


def summary_is_current(stored: str, rows: list[dict[str, str]]) -> bool:
    """Whether the stored summary is the one ``rows`` produce, apart from the two lines that follow which test files exist.

    A new test file that only mentions a report moves a row between ``DERIVED_ONLY`` and ``NO_TEST_LINK``, which is not drift in the
    registers (``problems`` does not call it drift in the CSV either); ``--write`` refreshes those two lines.
    """
    def masked(text: str) -> str:
        return _FOLLOWS_TEST_FILES.sub("| (follows the test files) |", text)
    return masked(stored) == masked(render_summary(rows))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    rows = build()
    if args.write:
        write(rows)
        print(f"{len(rows)} rows written")
        return 0
    stored = read(MAP_CSV) if MAP_CSV.exists() else []
    found = problems(rows, stored, read(GAP_CSV), read(REQ_CSV))
    if not MAP_MD.exists() or not summary_is_current(MAP_MD.read_text(encoding="utf-8"), rows):
        found.append("TRACEABILITY_MAP.md is missing or out of date; run --write")
    print(f"{len(rows)} rows; {len(found)} problem(s)")
    for line in found[:20]:
        print("  " + line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
