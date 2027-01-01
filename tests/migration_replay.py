"""Replay the tracked SQL migrations into a new, empty database on the disposable local PostgreSQL.

Supabase-managed Storage objects and the roles ``anon``, ``authenticated`` and ``service_role`` are represented by minimal
local stand-ins, as in ``test_full_migration_history_postgres.py``. This is migration-history evidence on a local server,
not a replay on a hosted Supabase project.
"""
from __future__ import annotations

import os
from pathlib import Path

from disposable_postgres import checked_parts

try:
    import psycopg2
except ImportError:  # pragma: no cover
    psycopg2 = None

DATABASE_URL = os.environ.get("SHOIR_TEST_POSTGRES_URL", "")
MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase" / "migrations"

_STORAGE_STAND_IN = """
CREATE SCHEMA storage;
CREATE TABLE storage.buckets (
    id text PRIMARY KEY, name text NOT NULL UNIQUE, public boolean NOT NULL DEFAULT false,
    file_size_limit bigint, allowed_mime_types text[]
);
CREATE TABLE storage.objects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bucket_id text NOT NULL, name text NOT NULL, owner_id text,
    created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (bucket_id, name)
);
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
GRANT USAGE, CREATE ON SCHEMA storage TO service_role;
GRANT ALL ON ALL TABLES IN SCHEMA storage TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA storage TO service_role;
GRANT USAGE, CREATE ON SCHEMA public TO service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON TABLES TO service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON SEQUENCES TO service_role;
"""


def drop(database: str) -> None:
    """Remove a throwaway database that ``replay`` made, so a run leaves nothing behind on the disposable server."""
    checked_parts(DATABASE_URL)
    assert database.startswith("shoir_") and database.endswith("_test"), "a throwaway database name only"
    base = psycopg2.connect(DATABASE_URL, connect_timeout=5)
    try:
        base.autocommit = True
        with base.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE);')
    finally:
        base.close()


def replay(database: str):
    """Make ``database`` from nothing, run every migration in order, and return an open connection to it."""
    parsed = checked_parts(DATABASE_URL)
    assert database.startswith("shoir_") and database.endswith("_test"), "a throwaway database name only"
    base = psycopg2.connect(DATABASE_URL, connect_timeout=5)
    try:
        base.autocommit = True
        with base.cursor() as cursor:
            for role in ("anon", "authenticated", "service_role"):
                cursor.execute(f"DO $$ BEGIN CREATE ROLE {role}; EXCEPTION WHEN duplicate_object THEN NULL; END $$;")
            cursor.execute("ALTER ROLE service_role BYPASSRLS;")  # as on the hosted platform; confined to this local server
            cursor.execute(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE);')
            cursor.execute(f'CREATE DATABASE "{database}";')
    finally:
        base.close()
    target = psycopg2.connect(parsed._replace(path=f"/{database}").geturl(), connect_timeout=5)
    with target.cursor() as cursor:
        cursor.execute(_STORAGE_STAND_IN)
    target.commit()
    for migration in sorted(MIGRATIONS.glob("*.sql")):
        with target.cursor() as cursor:
            cursor.execute(migration.read_text(encoding="utf-8"))
        target.commit()
    return target
