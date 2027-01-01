"""Which lines of the critical modules the tests run. Uses only the standard library (Python 3.12 or newer).

PYTHONPATH=.:scripts python -m pytest -q -p line_coverage -p no:cacheprovider -n 4 tests/test_record_exchange.py
PYTHONPATH=.:scripts python scripts/line_coverage.py

A line that ran is not a line that was checked. The numbers show where no test goes at all.
Every measurement in the folder is added up: empty it before a new one.
Lines run by a second process that a test starts itself are not seen.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from types import CodeType

ROOT = Path(__file__).resolve().parent.parent
FOLDER = Path(os.environ.get("SHOIR_COVERAGE_DIR", "/tmp/shoir_line_coverage"))
CRITICAL = (
    "durable_account_store", "workspace_persistence", "workspace_snapshot", "workspace_recovery", "shoir_records", "shoir_page_access",
    "shoir_workspace_rbac", "shoir_connector_guard", "shoir_rest_connector", "shoir_enterprise_integration", "shoir_safe_archive", "shoir_safe_export",
    "shoir_record_exchange", "shoir_record_analysis", "shoir_digital_thread", "shoir_model_registry", "shoir_lineage", "shoir_data_dictionary",
    "shoir_tier_capabilities", "shoir_app_calculations", "shoir_target_engines", "shoir_remaining_tool_engines", "shoir_operations", "shoir_optimization",
    "shoir_forecasting", "shoir_ergonomics", "shoir_human_factors", "shoir_numbers", "research_statistics", "research_quality", "shoir_value_evidence",
)
WANTED = {str(ROOT / f"{name}.py"): name for name in CRITICAL}
seen: dict[str, set[int]] = {}


def _line(code: CodeType, line: int) -> object:
    if code.co_filename in WANTED:
        seen.setdefault(WANTED[code.co_filename], set()).add(line)
    return sys.monitoring.DISABLE  # Each line is reported once, so the tests stay fast.


def pytest_configure() -> None:
    tool = sys.monitoring.COVERAGE_ID
    sys.monitoring.use_tool_id(tool, "shoir")
    sys.monitoring.register_callback(tool, sys.monitoring.events.LINE, _line)
    sys.monitoring.set_events(tool, sys.monitoring.events.LINE)


def pytest_unconfigure() -> None:
    sys.monitoring.set_events(sys.monitoring.COVERAGE_ID, 0)
    sys.monitoring.free_tool_id(sys.monitoring.COVERAGE_ID)
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / f"{os.getpid()}.json").write_text(json.dumps({name: [_mark(name), sorted(lines)] for name, lines in seen.items()}))


def _mark(name: str) -> str:
    return hashlib.sha256((ROOT / f"{name}.py").read_bytes()).hexdigest()


def executable_lines(path: Path) -> set[int]:
    """The lines that hold a statement, without the first line of a module and lines of docstrings."""
    found: set[int] = set()
    waiting = [compile(path.read_text(encoding="utf-8"), str(path), "exec")]
    while waiting:
        code = waiting.pop()
        found |= {line for *_, line in code.co_lines() if line and (line != code.co_firstlineno or code.co_name == "<lambda>")}
        waiting += [part for part in code.co_consts if isinstance(part, CodeType)]
    return found


def ranges(lines: set[int]) -> str:
    parts: list[list[int]] = []
    for line in sorted(lines):
        if parts and line == parts[-1][1] + 1:
            parts[-1][1] = line
        else:
            parts.append([line, line])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in parts)


def main() -> None:
    ran: dict[str, set[int]] = {}
    for path in FOLDER.glob("*.json"):
        for name, (mark, lines) in json.loads(path.read_text()).items():
            if mark != _mark(name):
                raise SystemExit(f"{name}.py changed since a measurement in {FOLDER}. Empty that folder and measure again.")
            ran.setdefault(name, set()).update(lines)
    if not ran:
        raise SystemExit(f"No measurement in {FOLDER}. Run the tests with -p line_coverage first.")
    print("| Module | Lines | Run by a test | Share | Not run |\n| --- | --- | --- | --- | --- |")
    every = hit = 0
    for name in CRITICAL:
        lines = executable_lines(ROOT / f"{name}.py")
        done = lines & ran.get(name, set())
        every, hit = every + len(lines), hit + len(done)
        print(f"| {name} | {len(lines)} | {len(done)} | {100 * len(done) / len(lines):.1f} % | {ranges(lines - done)} |")
    print(f"| All | {every} | {hit} | {100 * hit / every:.1f} % | |")


if __name__ == "__main__":
    main()
