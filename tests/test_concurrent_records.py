"""REQ-036: writes of several processes to one account's records at once are all kept.

The app runs one process, but a second one on the same disk (two servers during a redeploy, or a job) must not lose rows.
"""
from __future__ import annotations

import contextlib
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

import shoir_records as records

ROOT = Path(__file__).resolve().parents[1]
WRITER = """
import sys
from pathlib import Path
from industrial_platform import save_scenario
path, prefix, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
number = 0
while number < count or (count == 0 and not Path("stop").exists()):  # With no count: until the test says stop.
    save_scenario(f"{prefix}-{number}", "Baseline", {"budget": number}, {"cost": number}, "synthetic-user", db_path=path)
    number += 1
    Path(f"written-{prefix}").write_text(str(number))
"""


@pytest.fixture
def account(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with records.acting_for("synthetic-user"):
        records.create_record_tables()
    return records.records_path_for("synthetic-user")


def writer(path: str, prefix: str, count: int) -> subprocess.Popen:
    environment = os.environ | {"PYTHONPATH": str(ROOT)}
    return subprocess.Popen([sys.executable, "-c", WRITER, os.path.abspath(path), prefix, str(count)],
                            env=environment, stderr=subprocess.PIPE, text=True)


def finish(*processes: subprocess.Popen) -> None:
    for process in processes:
        _, errors = process.communicate(timeout=60)
        assert process.returncode == 0, errors[-2000:]


def names(path: str) -> list[str]:
    with contextlib.closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return sorted(row[0] for row in conn.execute("SELECT name FROM platform_scenarios"))


def test_four_processes_writing_at_once_lose_nothing(account):
    finish(*[writer(account, f"p{number}", 60) for number in range(4)])
    assert names(account) == sorted(f"p{number}-{row}" for number in range(4) for row in range(60))


def test_a_restore_while_another_process_writes_keeps_the_rows_of_both(account):
    with records.acting_for("synthetic-donor"):
        records.create_record_tables()
    donor = records.records_path_for("synthetic-donor")
    finish(writer(donor, "stored", 25))
    stored, too_large = records.export_records("synthetic-donor")
    assert not too_large and "platform_scenarios" in stored

    other = writer(account, "live", 0)

    def written_at_least(number: int) -> int:
        deadline = time.monotonic() + 30
        while True:
            with contextlib.suppress(OSError, ValueError):
                if (found := int(Path("written-live").read_text())) >= number:
                    return found
            assert other.poll() is None and time.monotonic() < deadline, "the writer stopped writing"
            time.sleep(0.005)

    before = written_at_least(5)
    result = records.import_records("synthetic-user", stored)
    written_at_least(before + 5)  # It goes on writing after the restore.
    Path("stop").touch()
    finish(other)

    assert not result.unread
    live = int(Path("written-live").read_text())
    assert names(account) == sorted([f"live-{row}" for row in range(live)] + [f"stored-{row}" for row in range(25)])
