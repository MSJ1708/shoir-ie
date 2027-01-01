"""Failures can be found again by their reference, and neither the log nor the figures hold anything of a customer."""
from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import pytest
import requests
from streamlit.testing.v1 import AppTest

import durable_account_store as accounts
import shoir_operations as operations

PRIVATE = "Secret furnace of tenant-a"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(operations, "_figures", operations._Figures())


def failed(text=PRIVATE):
    try:
        raise ValueError(text)
    except ValueError as exc:
        return exc


def test_the_reference_on_the_screen_is_in_the_log_and_the_data_is_not(caplog):
    with caplog.at_level(logging.ERROR, "shoir.operations"):
        shown = operations.failure_text("Facility Layout", failed())
    assert PRIVATE in shown, "the customer sees the text of their own error"
    line = json.loads(caplog.records[0].getMessage())
    assert shown.endswith(line["reference"]) and line["place"] == "Facility Layout" and line["error"] == "ValueError"
    assert line["code"][-1].startswith("tests/test_operations.py:") and line["release"]
    assert PRIVATE not in caplog.text and PRIVATE not in str(operations.summary())


def test_a_failure_on_every_click_is_counted_but_logged_once(caplog):
    with caplog.at_level(logging.ERROR, "shoir.operations"):
        texts = [operations.failure_text("Module", failed()) for _ in range(50)]
    assert len(caplog.records) == 1
    line = json.loads(caplog.records[0].getMessage())
    assert line["logger"] == "shoir.operations" and all(text.endswith(line["reference"]) for text in texts), "each customer can be helped"
    assert operations.summary()["failures"]["Times"].tolist() == [50]


def test_the_memory_for_kinds_of_failures_is_bounded():
    for number in range(operations._MAX_KINDS + 50):
        operations.record_failure(f"place {number}", failed())
    failures = operations.summary()["failures"]
    assert len(failures) == operations._MAX_KINDS + 1 and failures["Times"].sum() == operations._MAX_KINDS + 50


@pytest.mark.parametrize("status, answer, column", [
    (200, {"ok": True}, "Answered"), (401, {"error": "wrong"}, "Refused"), (200, {"error": "SUBSCRIPTION_EXPIRED"}, "Refused"),
    (503, {"error": "down"}, "Failed"), (None, None, "Failed"),
])
def test_calls_to_the_account_service_are_counted_by_what_came_of_them(monkeypatch, status, answer, column):
    def post(*_, **__):
        if status is None:
            raise requests.ConnectionError("no route")
        return SimpleNamespace(status_code=status, json=lambda: answer, text="")

    monkeypatch.setattr(requests, "post", post)
    try:
        accounts._edge_call("sign_in", {"username": "tenant-a", "password": "made-up"})
    except (accounts.EdgeError, requests.ConnectionError):
        pass
    row = operations.summary()["calls"].iloc[0]
    assert row["Call"] == "sign_in" and row[column] == 1 and row[["Answered", "Refused", "Failed"]].sum() == 1
    assert "tenant-a" not in str(operations.summary()) and "made-up" not in str(operations.summary())


def test_the_panel_shows_the_figures_and_what_they_do_not_show():
    operations.record_failure("Facility Layout", failed())
    at = AppTest.from_function(_page).run()
    assert not at.exception and at.dataframe[0].value["Place"].tolist() == ["Facility Layout"]
    assert any("lost at a restart" in item.value for item in at.caption) and any(item.value == "No call yet." for item in at.markdown)


def _page():
    from shoir_operations import render_operations_panel

    render_operations_panel()


def test_failures_beyond_the_limit_are_told_apart(monkeypatch, caplog):
    monkeypatch.setattr(operations, "_figures", operations._Figures())
    monkeypatch.setattr(operations, "_MAX_KINDS", 1)
    clock = iter(range(0, 100, 2))
    monkeypatch.setattr(operations.time, "monotonic", lambda: next(clock))
    references = [operations.record_failure(place, ValueError("x")) for place in ("a", "b", "c")]
    assert len(set(references)) == 3
    assert [json.loads(record.getMessage())["place"] for record in caplog.records] == ["a", "b", "c"]
