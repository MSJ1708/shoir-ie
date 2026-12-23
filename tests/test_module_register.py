"""The published module register must say what the app does."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_module_register_matches_the_code():
    spec = importlib.util.spec_from_file_location("build_module_register", ROOT / "scripts" / "build_module_register.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert builder.OUTPUT.read_text(encoding="utf-8") == builder.as_csv(), (
        "Run: PYTHONPATH=. python scripts/build_module_register.py"
    )
