"""A real backup, a real loss and a real restore of the account database, on a disposable local PostgreSQL.

It shows that the schema with its access rules and every customer's workspace come back from ``pg_dump`` alone. It says
nothing about the backups that Supabase makes of the live project: only the owner can test those.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import pytest

import workspace_persistence as store
from workspace_snapshot import build_snapshot, read_snapshot

psycopg2 = pytest.importorskip("psycopg2")
URL = os.environ.get("SHOIR_TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(
    not URL or not shutil.which("pg_dump") or not shutil.which("pg_restore"),
    reason="needs a disposable PostgreSQL in SHOIR_TEST_POSTGRES_URL, pg_dump and pg_restore",
)
MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase" / "migrations"
LIVE, RESTORED = "shoir_drill_live", "shoir_drill_restored"
ACCOUNTS = 60
_SUPABASE_PARTS = """
CREATE SCHEMA storage;
CREATE TABLE storage.buckets (id text PRIMARY KEY, name text NOT NULL UNIQUE, public boolean NOT NULL DEFAULT false,
    file_size_limit bigint, allowed_mime_types text[]);
CREATE TABLE storage.objects (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bucket_id text NOT NULL, name text NOT NULL,
    owner_id text, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (bucket_id, name));
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
"""


def url(database: str) -> str:
    parsed = urlparse(URL)
    assert parsed.hostname in {"localhost", "127.0.0.1", "::1"} and parsed.path == "/shoir_test", "only a disposable server"
    return parsed._replace(path=f"/{database}").geturl()


def run_sql(database: str, *statements: str) -> list[tuple]:
    conn = psycopg2.connect(url(database), connect_timeout=5)
    try:
        conn.autocommit = True
        with conn.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
            return cursor.fetchall() if cursor.description else []
    finally:
        conn.close()


def drop(*databases: str) -> None:
    for database in databases:
        run_sql("shoir_test", f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")


def workspace(number: int) -> dict:
    """Synthetic work of one customer. No two customers have the same values."""
    return {
        "downtime_table": pd.DataFrame({"Machine": [f"M{number}-{i}" for i in range(400)], "Minutes": [number + i / 4 for i in range(400)]}),
        "study_note": f"Study of customer {number} – ünïcode ✓", "target_oee": number / 100,
    }


@pytest.fixture
def live():
    drop(LIVE, RESTORED)
    for role in ("anon", "authenticated", "service_role"):
        run_sql("shoir_test", f"DO $$ BEGIN CREATE ROLE {role}; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
    run_sql("shoir_test", f"CREATE DATABASE {LIVE}")
    run_sql(LIVE, _SUPABASE_PARTS, *(path.read_text(encoding="utf-8") for path in sorted(MIGRATIONS.glob("*.sql"))))
    conn = psycopg2.connect(url(LIVE))
    with conn, conn.cursor() as cursor:
        for number in range(ACCOUNTS):
            name = f"customer-{number}"
            cursor.execute(
                "INSERT INTO shoir_accounts (username, username_lc, password_hash, role, tier, created_at, subscription_expires_at)"
                " VALUES (%s, %s, 'synthetic$hash', 'User', 'Starter Tier ($29)', now(), now() + interval '30 days')", (name, name))
            cursor.execute("INSERT INTO shoir_workspace_states (username_lc, state_json) VALUES (%s, %s)",
                           (name, build_snapshot(workspace(number), store._excluded, 10_000_000)[0]))
    conn.close()
    yield
    drop(LIVE, RESTORED)


def contents(database: str) -> dict[str, tuple]:
    """Rows and a hash of the rows of every table."""
    tables = [row[0] for row in run_sql(database, "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'")]
    return {table: run_sql(database, f"SELECT count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM \"{table}\" t")[0] for table in tables}


def access_rules(database: str) -> dict[str, list]:
    return {
        "row security": run_sql(database, "SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r' ORDER BY 1"),
        "policies": run_sql(database, "SELECT schemaname, tablename, policyname, roles::text, qual, with_check FROM pg_policies ORDER BY 1, 2, 3"),
        "grants": run_sql(database, "SELECT grantee, table_name, privilege_type FROM information_schema.role_table_grants WHERE table_schema = 'public' ORDER BY 1, 2, 3"),
        "functions": run_sql(database, """SELECT p.oid::regprocedure::text, prosecdef, proconfig::text, md5(prosrc),
            has_function_privilege('anon', p.oid, 'EXECUTE'), has_function_privilege('service_role', p.oid, 'EXECUTE')
            FROM pg_proc p WHERE pronamespace = 'public'::regnamespace ORDER BY 1"""),
        "constraints": run_sql(database, "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2"),
    }


def restore(backup: Path) -> subprocess.CompletedProcess:
    drop(RESTORED)
    run_sql("shoir_test", f"CREATE DATABASE {RESTORED}")
    return subprocess.run(["pg_restore", "--exit-on-error", "--single-transaction", "-d", url(RESTORED), str(backup)], capture_output=True, text=True)


def test_everything_comes_back_after_the_database_is_lost(live, tmp_path, record_property):
    backup = tmp_path / "accounts.dump"
    started = time.perf_counter()
    subprocess.run(["pg_dump", "-Fc", "-f", str(backup), url(LIVE)], check=True, capture_output=True)
    dumped = time.perf_counter()
    before, rules = contents(LIVE), access_rules(LIVE)
    assert before["shoir_workspace_states"][0] == ACCOUNTS and any(row[1] for row in rules["row security"])

    # Work saved after the backup is lost. This is the recovery point, and the drill has to show it honestly.
    run_sql(LIVE, "UPDATE shoir_workspace_states SET state_json = '{}' WHERE username_lc = 'customer-7'")
    drop(LIVE)
    with pytest.raises(psycopg2.OperationalError):
        run_sql(LIVE, "SELECT 1")

    lost = time.perf_counter()
    result = restore(backup)
    assert result.returncode == 0, result.stderr
    after = contents(RESTORED)
    restored = time.perf_counter()
    assert after == before and access_rules(RESTORED) == rules

    # The app opens what came back, and each customer gets their own work.
    for number in (0, 7, ACCOUNTS - 1):
        state = run_sql(RESTORED, f"SELECT state_json FROM shoir_workspace_states WHERE username_lc = 'customer-{number}'")[0][0]
        values, unread = read_snapshot(json.loads(state), store._excluded)
        expected = workspace(number)
        assert not unread and values["study_note"] == expected["study_note"] and values["target_oee"] == expected["target_oee"]
        pd.testing.assert_frame_equal(values["downtime_table"], expected["downtime_table"])
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        run_sql(RESTORED, "SET ROLE anon", "SELECT * FROM shoir_workspace_states")
    record_property("backup_seconds", round(dumped - started, 2))
    record_property("restore_and_check_seconds", round(restored - lost, 2))
    record_property("backup_bytes", backup.stat().st_size)


@pytest.mark.parametrize("damage", ["cut short", "bytes changed", "empty"])
def test_a_damaged_backup_is_refused_and_leaves_nothing_half_restored(live, tmp_path, damage):
    backup = tmp_path / "accounts.dump"
    subprocess.run(["pg_dump", "-Fc", "-f", str(backup), url(LIVE)], check=True, capture_output=True)
    content = bytearray(backup.read_bytes())
    if damage == "cut short":
        content = content[: len(content) * 2 // 3]
    elif damage == "empty":
        content = bytearray()
    else:
        middle = len(content) // 2
        content[middle:middle + 2000] = bytes(2000)
    backup.write_bytes(bytes(content))
    assert restore(backup).returncode != 0
    assert contents(RESTORED) == {}
