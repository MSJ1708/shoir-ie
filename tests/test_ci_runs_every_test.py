"""The workflows run the suite in two steps. A file left out of the parallel step must be run in the other."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ("platform-tests", "security-quality", "shoir-ie-tests", "shoir-validation")


@pytest.mark.parametrize("name", WORKFLOWS)
def test_the_files_left_out_of_the_parallel_run_are_run_on_one_process(name):
    text = (ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8")
    parallel = [line for line in text.splitlines() if "pytest -q tests " in line]
    assert len(parallel) == 1 and " -n " in parallel[0]
    left_out = set(re.findall(r"--ignore=(\S+)", parallel[0]))
    serial = [line for line in text.splitlines() if "pytest -q tests/" in line]
    assert len(serial) == 1 and " -n " not in serial[0]
    assert left_out == set(re.findall(r"tests/\S+\.py", serial[0]))
    assert all((ROOT / path).is_file() for path in left_out)
