"""SEC-34: files that hold customer data must not be committable.

The app writes one record file per customer under ``shoir_records.RECORDS_DIR`` and uploaded payment
receipts under ``payment_proofs``. Both folders, the SQLite files and the local secrets file have to be
named in ``.gitignore``.

The check asks git itself (``git check-ignore``) in a scratch repository that holds a copy of the
checked-in ``.gitignore``, so a wrong pattern fails here and the test does not depend on what is in the
working tree. Two control paths that must stay trackable show that the check is able to say "not ignored".
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import shoir_records

ROOT = Path(__file__).resolve().parents[1]
GIT = "git"  # not found on PATH: the first test fails with FileNotFoundError, it is not skipped


def _ignored(rules: str, paths: list[str], tmp_path: Path) -> dict[str, bool]:
    """Which of ``paths`` git would ignore in a scratch repository whose .gitignore is ``rules``."""
    repo = tmp_path / "scratch"
    repo.mkdir()
    subprocess.run([GIT, "init", "-q"], cwd=repo, check=True)
    (repo / ".gitignore").write_text(rules, encoding="utf-8")
    answers = {}
    for path in paths:
        # Exit status 0: ignored. 1: not ignored. Anything else is a failure of git, not an answer.
        result = subprocess.run([GIT, "check-ignore", "-q", "--", path], cwd=repo, capture_output=True)
        assert result.returncode in (0, 1), result.stderr.decode(errors="replace")
        answers[path] = result.returncode == 0
    return answers


CUSTOMER_PATHS = [
    f"{shoir_records.RECORDS_DIR}/someone.db",
    f"{shoir_records.RECORDS_DIR}/someone/records.csv",
    "payment_proofs/ada_receipt.png",
    "enterprise_full_workspace.db",
    "enterprise_full_workspace.db-wal",
    ".streamlit/secrets.toml",
    ".env",
]
CONTROL_PATHS = ["app.py", "docs/enterprise/ENTERPRISE_GAP_REGISTER.csv"]


def test_customer_record_receipt_database_and_secret_paths_are_ignored(tmp_path):
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8")
    answers = _ignored(rules, CUSTOMER_PATHS, tmp_path)
    assert {path: hit for path, hit in answers.items() if not hit} == {}


def test_source_and_documents_stay_trackable(tmp_path):
    """Control: a rule that ignored everything would pass the test above, so this must report False."""
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8")
    answers = _ignored(rules, CONTROL_PATHS, tmp_path)
    assert answers == {path: False for path in CONTROL_PATHS}


def test_dropping_the_receipt_rule_is_noticed(tmp_path):
    """Planted fault: the real rules minus the receipt folder must make the receipt path report False."""
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8")
    broken = "\n".join(line for line in rules.splitlines() if line.strip() != "/payment_proofs/")
    assert broken != rules.rstrip("\n")
    assert _ignored(broken, ["payment_proofs/ada_receipt.png"], tmp_path) == {"payment_proofs/ada_receipt.png": False}


def test_dropping_the_customer_record_rule_is_noticed(tmp_path):
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8")
    broken = "\n".join(line for line in rules.splitlines() if line.strip() != "/customer_records/")
    assert broken != rules.rstrip("\n")
    # A bare folder holds .csv files, which no other rule covers; the .db rule would still hide the .db file.
    path = f"{shoir_records.RECORDS_DIR}/someone/records.csv"
    assert _ignored(broken, [path], tmp_path) == {path: False}
