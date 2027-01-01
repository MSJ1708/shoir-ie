"""Planned connector checks: what is tried again, and how a source that stays broken is asked less often."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

import shoir_enterprise_layer as ent

ADDRESS = "postgresql://reader@db.example.com/plant"


@pytest.fixture
def plan(tmp_path, monkeypatch):
    """Runs one due check with the answers given; tells the result, the tries, the pauses and the minutes until the next check."""
    monkeypatch.setattr(ent, "DEFAULT_DB", str(tmp_path / "enterprise.db"))
    monkeypatch.setattr(ent, "_remote", lambda: False)
    answers, pauses, tries = [("Healthy", 1.0, "ok", 1)], [], []

    def answer(_endpoint, _timeout):
        tries.append(1)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    monkeypatch.setattr(ent, "_connector_sql_test", answer)
    monkeypatch.setattr(ent, "_wait", pauses.append)
    connector = ent.test_connector_profile("alice", "Plant", "SQL", "SQL", ADDRESS, workspace="p")["connector_id"]
    schedule = ent.schedule_connector_sync("alice", connector, 60, "p", enabled=True)

    def database(sql, *values):
        with sqlite3.connect(str(ent.DEFAULT_DB)) as conn:
            conn.execute(sql, values)

    def run(*given, failing_for=None):
        database("DELETE FROM shoir_ent_connector_runs")
        if failing_for:
            start = datetime.now(timezone.utc) - timedelta(minutes=failing_for)
            ent._record_connector_run("alice", connector, "test", "Healthy", 1.0, "ok", 1, start - timedelta(hours=5), start, "p")
            ent._record_connector_run("alice", connector, "test", "Offline", 1.0, "no", 0, start, start, "p")
        database("UPDATE shoir_ent_connector_schedules SET next_run_at='2000-01-01T00:00:00+00:00'")
        answers[:] = given
        pauses.clear()
        tries.clear()
        row = ent.run_due_connector_syncs("alice", "p", require_approval=False).iloc[0]
        after = ent.connector_schedule_frame("alice", "p")
        following = pd.to_datetime(after.loc[after["schedule_id"] == schedule, "next_run_at"].iloc[0], utc=True)
        return row, len(tries), list(pauses), (following - datetime.now(timezone.utc)).total_seconds() / 60

    return run


@pytest.mark.parametrize("status, detail", [("Attention", "refused the user name"), ("Configuration Error", "blocked"), ("Attention", "HTTP 401"), ("Attention", "HTTP 429")])
def test_a_refusal_is_not_tried_again(plan, status, detail):
    row, tries, pauses, _ = plan((status, 1.0, detail, 0))
    assert (tries, pauses, row["Status"]) == (1, [], status)


def test_a_passing_failure_is_tried_again_after_a_growing_pause(plan):
    row, tries, pauses, following = plan(("Offline", 1.0, "no", 0), ("Attention", 1.0, "HTTP 503", 0), ("Healthy", 1.0, "ok", 1))
    assert (row["Status"], tries, len(pauses)) == ("Healthy", 3, 2)
    assert 0.5 <= pauses[0] <= 1.0 <= pauses[1] <= 1.5
    assert 58 < following < 61


def test_only_checks_of_this_connector_count(plan, monkeypatch):
    real = ent._minutes_until_next_check
    start = datetime.now(timezone.utc) - timedelta(hours=20)

    def with_other_runs(username, connector, workspace, interval):
        ent._record_connector_run(username, connector, "sample", "Attention", 1.0, "syntax", 0, start, start, workspace)
        first = real(username, connector, workspace, interval)
        ent._record_connector_run(username, connector, "test", "Offline", 1.0, "no", 0, start, start, workspace)
        now = datetime.now(timezone.utc)
        monkeypatch.setattr(ent, "connector_run_frame", lambda *a, real=ent.connector_run_frame: real(a[0], a[1], 5, *a[3:]))
        for _ in range(5):
            ent._record_connector_run(username, "OTHER", "test", "Healthy", 1.0, "ok", 1, now, now, workspace)
        waits.extend([first, real(username, connector, workspace, interval)])
        return interval

    waits = []
    monkeypatch.setattr(ent, "_minutes_until_next_check", with_other_runs)
    plan(("Offline", 1.0, "no", 0))
    assert waits[0] == 60 and 1_198 < waits[1] < 1_202


@pytest.mark.parametrize("text", ["no pg_hba.conf entry for host, SSL off", 'role "x" is not permitted to log in', "Tenant or user not found", "(BadUserAccessDenied)"])
def test_more_ways_to_refuse_a_user(text):
    assert "refused the user name" in ent._error_text(OSError(text))


@pytest.mark.parametrize("failing_for, expected", [(None, 60), (30, 60), (300, 300), (9000, 1440)])
def test_a_source_that_stays_broken_is_asked_less_often(plan, failing_for, expected):
    row, _, _, following = plan(("Offline", 1.0, "no", 0), failing_for=failing_for)
    assert expected - 2 < following < expected + 2
    assert ("keeps failing" in row["Detail"]) == (expected > 60)


def test_one_good_answer_brings_the_planned_interval_back(plan):
    _, _, _, following = plan(("Healthy", 1.0, "ok", 1), failing_for=9000)
    assert 58 < following < 61


def test_a_refused_password_is_not_called_offline(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise RuntimeError('connection failed: FATAL: password authentication failed for user "reader"')

    monkeypatch.setattr(ent.connector_guard, "connect_postgres_read_only", refuse)
    status, _, detail, records = ent._connector_sql_test(ADDRESS)
    assert (status, records) == ("Attention", 0) and "refused the user name or the password" in detail and "reader" not in detail
