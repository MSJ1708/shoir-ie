"""The text of every module that makes up the application, for tests that must hold wherever the code lives.

A test that reads only ``app.py`` and demands that some text is absent stops guarding the moment that code moves to
another module, and it goes on passing. Reading every module closes that gap (ARC-08).

The application is every ``*.py`` file in the project root, plus the files in ``pages/``. Tests, scripts and
migrations are not part of it.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def application_paths(root: Path | None = None) -> list[Path]:
    """Every module of the application, in a fixed order. ``root`` is looked up when called, so a test can point it elsewhere."""
    root = ROOT if root is None else root
    return sorted(root.glob("*.py")) + sorted((root / "pages").glob("*.py"))


def application_text(root: Path | None = None) -> str:
    """The source of every module of the application in one string."""
    return "\n".join(path.read_text(encoding="utf-8") for path in application_paths(root))
