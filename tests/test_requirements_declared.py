"""V11-05: a clean install from requirements.txt must be able to collect every test.

The test files imported ``hypothesis`` and nothing declared it, so five of them could not be collected. This reads the
imports of every test file (and of the helper modules in ``tests/``), drops the standard library and the project's own
modules, and requires each remaining package to be named in ``requirements.txt``.

Two packages are installed by something that is declared (``jsonschema`` and ``packaging`` come with streamlit and
altair) and are listed below, so that a new package with no declaration fails here instead of on someone's clean install.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Import name -> name in requirements.txt, where they differ.
DISTRIBUTION = {"pptx": "python-pptx", "psycopg2": "psycopg2-binary", "PIL": "pillow", "sklearn": "scikit-learn",
                "yaml": "pyyaml", "paho": "paho-mqtt"}
# Installed by a declared package: streamlit pulls in packaging; altair, which streamlit pulls in, pulls in jsonschema.
INSTALLED_BY_ANOTHER = {"jsonschema", "packaging"}


def declared(requirements: str) -> set[str]:
    """Package names in a requirements file, lower case, with ``_`` as ``-``, and without extras or version bounds."""
    names = set()
    for line in requirements.splitlines():
        line = line.split("#", 1)[0].strip()
        match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", line)
        if match:
            names.add(match.group(0).lower().replace("_", "-"))
    return names


def imported_packages(folder: Path, own: set[str]) -> dict[str, list[str]]:
    """Top-level packages that the ``*.py`` files in ``folder`` import and that are neither standard nor the project's own."""
    found: dict[str, list[str]] = {}
    for path in sorted(folder.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module.split(".")[0]]
            else:
                continue
            for name in names:
                if name not in sys.stdlib_module_names and name not in own:
                    found.setdefault(name, []).append(path.name)
    return found


def own_modules() -> set[str]:
    """Names the project itself provides: root modules, test helpers, folders, and the helper scripts of the project skills."""
    return ({p.stem for p in ROOT.glob("*.py")} | {p.stem for p in (ROOT / "tests").glob("*.py")}
            | {p.name for p in ROOT.iterdir() if p.is_dir()}
            | {p.stem for p in (ROOT / ".claude" / "skills").glob("*/scripts/*.py")})


def undeclared(imports: dict[str, list[str]], requirements: str) -> dict[str, list[str]]:
    have = declared(requirements)
    return {name: files for name, files in imports.items()
            if name not in INSTALLED_BY_ANOTHER and DISTRIBUTION.get(name, name).lower().replace("_", "-") not in have}


def test_every_package_the_tests_import_is_in_requirements_txt():
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    imports = imported_packages(ROOT / "tests", own_modules())
    assert "hypothesis" in imports  # The package that V11-05 was about: the scan does see the tests' imports.
    assert undeclared(imports, requirements) == {}


def test_a_package_missing_from_requirements_txt_is_reported():
    """Planted fault: the real requirements without the hypothesis line must report hypothesis, and only it."""
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    broken = "\n".join(line for line in requirements.splitlines() if not line.lower().startswith("hypothesis"))
    assert broken != requirements
    missing = undeclared(imported_packages(ROOT / "tests", own_modules()), broken)
    assert list(missing) == ["hypothesis"]
    assert all(name.endswith(".py") for name in missing["hypothesis"])


def test_the_declared_names_ignore_bounds_extras_and_comments():
    text = "streamlit\npulp[cbc]==3.3.2\n# a comment line\nhypothesis>=6,<7\npsycopg2-binary>=2.9,<3  # trailing\n\nPython_Pptx\n"
    assert declared(text) == {"streamlit", "pulp", "hypothesis", "psycopg2-binary", "python-pptx"}
