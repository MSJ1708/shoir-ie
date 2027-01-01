"""The scan that opens every app module through the global search (scripts/scan_modules_through_search.py).

V7-030, principle 16: the scan is cited as evidence that no screen carries an invented time saving, so it has to be able to fail.
These tests give it records that it must report, one fault at a time, and run it on one real module through the real app.
"""
from __future__ import annotations

import pytest

import durable_account_store
from scripts import scan_modules_through_search as scan

NAME = "Some Module"
CLEAN = {
    "index": 3, "module": NAME, "tier": scan.TIER, "start_exceptions": [], "result_button_found": True,
    "selected_after_click": NAME, "exceptions": [], "selected_after_rerun": NAME, "exceptions_after_rerun": [],
    "text": "Throughput | 42 | None\n[button] Run",
}

# (what goes wrong in an otherwise clean record, the one reason that has to be given)
FAULTS = [
    ({"crash": "Traceback (most recent call last):\nValueError: boom"}, "the scan stopped: ValueError: boom"),
    ({"start_exceptions": ["NameError: x"]}, "the page showed an exception before the search"),
    ({"result_button_found": False}, "the global search did not offer the module"),
    ({"selected_after_click": "Other Module"}, "the click opened 'Other Module'"),
    ({"selected_after_rerun": "Other Module"}, "after the second run the module was 'Other Module'"),
    ({"selected_after_rerun": None}, "after the second run the module was None"),
    ({"exceptions": ["TypeError: y"]}, "the module showed an exception"),
    ({"exceptions_after_rerun": ["TypeError: y"]}, "the module showed an exception"),
    ({"text": "Now a study takes 5 minutes. Saves 80% of your time"},
     "its text matches the claim pattern: saves a number of percent, hours or days"),
    ({"text": "A full replacement for SIMUL8"}, "its text matches the claim pattern: claims to replace a named simulation package"),
]


def test_a_clean_record_is_not_reported():
    assert scan.problems(CLEAN) == []


@pytest.mark.parametrize(("change", "reason"), FAULTS)
def test_each_fault_is_reported_with_its_reason(change, reason):
    assert scan.problems({**CLEAN, **change}) == [reason]


def test_two_faults_are_both_reported():
    both = {**CLEAN, "selected_after_click": "Other Module", "exceptions": ["TypeError: y"]}
    assert scan.problems(both) == ["the click opened 'Other Module'", "the module showed an exception"]


def test_the_names_come_from_the_module_register_without_repeats(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # importing the app's modules makes their record files in the folder it starts in
    names = scan.module_names()
    assert len(names) == len(set(names)) and len(names) >= 90  # docs/MODULE_ENTITLEMENT_POLICY_AUDIT.md counts 96
    assert all(name.strip() for name in names)


def test_the_scan_will_not_run_against_the_real_account_service(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def looks_real(action, payload=None):
        raise AssertionError("a request would have been sent")

    looks_real.__module__ = durable_account_store.__name__  # where the real function is defined
    monkeypatch.setattr(durable_account_store, "_edge_call", looks_real)
    with pytest.raises(RuntimeError, match="is the real one"):
        scan.scan_one(0)


def test_one_module_is_opened_through_the_search_and_read_on_a_second_run(monkeypatch, tmp_path):
    for name in scan.REMOTE_DATABASE_VARIABLES:  # this test calls scan_one directly, so the refusal does not protect it
        monkeypatch.delenv(name, raising=False)
    asked = []

    def stand_in(action, payload=None):
        asked.append(action)
        return scan.stand_in_for_the_account_service(action, payload)

    monkeypatch.setattr(durable_account_store, "_edge_call", stand_in)
    monkeypatch.chdir(tmp_path)  # the app writes its record files into the folder it starts in
    record = scan.scan_one(0)
    name = scan.module_names()[0]
    assert scan.problems(record) == [], record
    assert record["module"] == record["selected_after_click"] == record["selected_after_rerun"] == name
    assert record["text"].count("\n") > 3, "the page said almost nothing"


# The scan runs 96 modules' set-up, which writes. If the app finds a database address it writes there, so the scan must refuse.
@pytest.mark.parametrize("name", scan.REMOTE_DATABASE_VARIABLES)
def test_the_scan_refuses_when_a_database_address_is_set(tmp_path, name):
    reason = scan.refusal_reason({name: "postgresql://example.invalid/db"}, home=tmp_path)
    assert reason is not None and name in reason


def test_a_blank_database_address_does_not_stop_the_scan(tmp_path):
    assert scan.refusal_reason({"DATABASE_URL": "   "}, home=tmp_path) is None


def test_the_scan_refuses_when_a_secrets_file_may_name_a_database(tmp_path):
    (tmp_path / ".streamlit").mkdir()
    (tmp_path / ".streamlit" / "secrets.toml").write_text("[database]\nurl = 'x'\n", encoding="utf-8")
    assert "secrets.toml" in scan.refusal_reason({}, home=tmp_path)


def test_main_returns_2_and_runs_nothing_when_refused(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(scan, "refusal_reason", lambda *a, **k: "Not run: test")
    called = []
    monkeypatch.setattr(scan, "_scan_all", lambda *a, **k: called.append(a) or 0)
    assert scan.main(["--all", "--out", str(tmp_path / "out")]) == 2
    assert called == [] and "Not run: test" in capsys.readouterr().err


def test_one_reported_module_makes_the_single_module_run_exit_with_1(monkeypatch, tmp_path):
    # --index is how a person checks one module; its exit code has to say that the module was reported.
    dirty = dict(CLEAN, exceptions=["TypeError: y"])
    monkeypatch.setattr(scan, "scan_one", lambda index, tier=scan.TIER: dirty)
    monkeypatch.setattr("durable_account_store._edge_call", lambda *a, **k: None)
    assert scan._scan_and_save(3, tmp_path, scan.TIER) == 1
    monkeypatch.setattr(scan, "scan_one", lambda index, tier=scan.TIER: CLEAN)
    assert scan._scan_and_save(3, tmp_path, scan.TIER) == 0


def test_a_secrets_file_in_the_repository_stops_the_scan_too(monkeypatch, tmp_path):
    (tmp_path / ".streamlit").mkdir()
    (tmp_path / ".streamlit" / "secrets.toml").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(scan, "ROOT", tmp_path)
    assert "secrets.toml" in scan.refusal_reason({}, home=tmp_path / "empty-home")
