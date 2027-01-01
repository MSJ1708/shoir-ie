"""The dependency audit accepts one Pillow advisory (owner, 2027-01-01): CVE-2026-137940, no fixed release.

A divide or modulo in ``ImageMath`` can crash the process on a crafted image. The acceptance holds only while the app
does not use that module. When Pillow releases a fix, remove the exception from the workflow and this file.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_NOT_THE_APP = {"tests", "venv", "node_modules", "site-packages"}


def test_the_app_does_not_use_the_module_with_the_advisory():
    sources = [path for path in ROOT.rglob("*.py")
               if not any(part in _NOT_THE_APP or part.startswith(".") for part in path.relative_to(ROOT).parts)]
    assert ROOT / "app.py" in sources
    assert [str(p.relative_to(ROOT)) for p in sources if "ImageMath" in p.read_text(encoding="utf-8", errors="replace")] == []


def test_the_audit_accepts_this_advisory_and_no_other():
    text = (ROOT / ".github" / "workflows" / "security-quality.yml").read_text(encoding="utf-8")
    assert re.findall(r"--ignore-vuln[ =](\S+)", text) == ["CVE-2026-137940"]
