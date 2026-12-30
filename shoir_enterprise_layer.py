"""
Shoir-IE Enterprise Integration Layer.

Shared platform services for durable industrial artifacts, Digital Twin state,
connector health, jobs, collaboration, knowledge, monitoring, security-safe
file handling, reporting provenance, and data intelligence.

The layer is deliberately additive: existing Shoir-IE module engines remain
the owners of their domain calculations; this module provides the governed
cross-module infrastructure around them.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import random
import re
import sqlite3
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterator, Mapping, Optional, Sequence
from urllib.parse import urlparse

import numpy as np
import pandas as pd
from shoir_safe_archive import SafeZipFile, UnsafeArchive
from shoir_operations import failure_text
import streamlit as st
from shoir_data_dictionary import map_columns
from shoir_table_checks import different_values, duplicated_rows
from shoir_records import connect_records, keep_account

import shoir_connector_guard as connector_guard
from shoir_safe_export import safe_csv
from shoir_chart_image import chart_png, chart_png_later

try:
    from durable_account_store import _pg_connect, database_url, postgres_backend_configured
except Exception:  # local/unit-test safety
    _pg_connect = None
    database_url = lambda: ""
    postgres_backend_configured = lambda: False


DEFAULT_DB = "enterprise_full_workspace.db"
_PRIVATE_SCHEMA = "shoir_internal"
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shoir-job")
_FUTURES: dict[str, Any] = {}
_FUTURES_LOCK = threading.Lock()

ALLOWED_UPLOAD_EXTENSIONS = {
    ".csv", ".xlsx", ".xlsm", ".json", ".txt", ".md", ".pdf", ".docx", ".pptx"
}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def workspace_key(username: str, workspace: str = "default") -> str:
    # A colon cannot be in a name. If one ever were, "x::y" with "z" must not meet "x" with "y::z".
    raw = str(username or "").strip().lower().replace(":", "\0:") + "::" + str(workspace or "default").strip().lower()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _remote() -> bool:
    """Use direct PostgreSQL only when a real remote DSN is configured.

    Supabase Edge persistence is handled through its HTTP function and must not
    make the Streamlit process attempt psycopg2 against a local Unix socket.
    Local PostgreSQL is opt-in for development only.
    """
    try:
        if not postgres_backend_configured() or not _pg_connect:
            return False
        target = str(database_url() or "").strip()
        parsed = urlparse(target)
        if parsed.scheme.lower() not in {"postgres", "postgresql"} or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host in {"localhost", "127.0.0.1", "::1"}:
            raw = os.getenv("SHOIR_ALLOW_LOCAL_POSTGRES", "").strip().lower()
            return raw in {"1", "true", "yes", "on"}
        return True
    except Exception:
        return False


def _local_connect(db_path: Optional[str] = None):
    # Resolve DEFAULT_DB at call time so tests and local deployments can safely
    # override the enterprise store without relying on a stale default argument.
    target = str(db_path or DEFAULT_DB)
    conn = connect_records(target, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


LOCAL_DDL = [
    """CREATE TABLE IF NOT EXISTS shoir_ent_artifacts (
        artifact_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, artifact_type TEXT NOT NULL,
        name TEXT NOT NULL, payload_json TEXT NOT NULL, content_hash TEXT, owner TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_artifacts_ws
        ON shoir_ent_artifacts(workspace_id, artifact_type, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_twin_assets (
        workspace_id TEXT NOT NULL, asset_id TEXT NOT NULL, state_json TEXT NOT NULL,
        source TEXT, updated_at TEXT NOT NULL, PRIMARY KEY(workspace_id, asset_id))""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_twin_snapshots (
        snapshot_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, scenario_name TEXT NOT NULL,
        state_json TEXT NOT NULL, created_by TEXT, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_twin_scenarios (
        scenario_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL,
        parent_name TEXT, parameters_json TEXT NOT NULL, notes TEXT, created_by TEXT,
        created_at TEXT NOT NULL, UNIQUE(workspace_id, name))""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_connector_health (
        connector_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL,
        system_type TEXT NOT NULL, protocol TEXT NOT NULL, endpoint TEXT, status TEXT NOT NULL,
        latency_ms REAL, detail TEXT, checked_at TEXT NOT NULL, checked_by TEXT, secret_ref TEXT)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_connector_runs (
        run_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, connector_id TEXT NOT NULL,
        operation TEXT NOT NULL, status TEXT NOT NULL, latency_ms REAL, detail TEXT,
        records INTEGER NOT NULL DEFAULT 0, started_at TEXT NOT NULL, finished_at TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_connector_runs_ws
        ON shoir_ent_connector_runs(workspace_id, started_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_connector_schedules (
        schedule_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, connector_id TEXT NOT NULL,
        interval_minutes INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
        next_run_at TEXT, last_run_at TEXT, last_status TEXT, updated_at TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_connector_sched_ws
        ON shoir_ent_connector_schedules(workspace_id, next_run_at)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_connector_ws
        ON shoir_ent_connector_health(workspace_id, checked_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_jobs (
        job_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, module TEXT NOT NULL,
        job_type TEXT NOT NULL, status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0,
        message TEXT, payload_json TEXT, result_json TEXT, attempts INTEGER NOT NULL DEFAULT 0,
        cancel_requested INTEGER NOT NULL DEFAULT 0, pause_requested INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, updated_at TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_jobs_ws
        ON shoir_ent_jobs(workspace_id, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_collaboration (
        item_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, item_type TEXT NOT NULL,
        subject TEXT, body TEXT, actor TEXT NOT NULL, assignee TEXT, reviewer TEXT,
        status TEXT NOT NULL DEFAULT 'Open', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_collab_ws
        ON shoir_ent_collaboration(workspace_id, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_knowledge (
        doc_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL,
        content TEXT NOT NULL, source_type TEXT, tags_json TEXT, sha256 TEXT NOT NULL,
        created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_knowledge_ws
        ON shoir_ent_knowledge(workspace_id, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_monitoring_rules (
        rule_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL,
        metric TEXT NOT NULL, operator TEXT NOT NULL, threshold REAL NOT NULL,
        severity TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_monitoring_events (
        event_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, rule_id TEXT,
        asset_id TEXT, metric TEXT NOT NULL, value REAL NOT NULL, status TEXT NOT NULL,
        message TEXT, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_report_provenance (
        report_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, module TEXT NOT NULL,
        format TEXT NOT NULL, filename TEXT NOT NULL, source_hash TEXT,
        figure_hashes_json TEXT, artifact_ids_json TEXT, created_by TEXT,
        created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_security (
        workspace_id TEXT PRIMARY KEY, require_mfa INTEGER NOT NULL DEFAULT 0,
        oidc_provider TEXT, oidc_enabled INTEGER NOT NULL DEFAULT 0,
        retention_days INTEGER NOT NULL DEFAULT 365, updated_by TEXT, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_canonical_entities (
        entity_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, entity_type TEXT NOT NULL,
        name TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Observed',
        state_json TEXT NOT NULL, content_hash TEXT NOT NULL, created_by TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE(workspace_id,entity_type,name,source))""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_canonical_entities_ws
        ON shoir_ent_canonical_entities(workspace_id,entity_type,updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_canonical_relationships (
        relationship_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL,
        source_entity_id TEXT NOT NULL, target_entity_id TEXT NOT NULL,
        relation TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Linked',
        metadata_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE(workspace_id,source_entity_id,target_entity_id,relation))""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_canonical_relationships_ws
        ON shoir_ent_canonical_relationships(workspace_id,updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_ent_canonical_events (
        event_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, event_type TEXT NOT NULL,
        entity_id TEXT, relationship_id TEXT, payload_json TEXT NOT NULL, actor TEXT,
        created_at TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_ent_canonical_events_ws
        ON shoir_ent_canonical_events(workspace_id,created_at DESC)""",
]


REMOTE_DDL = [
    """CREATE SCHEMA IF NOT EXISTS shoir_internal""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.artifacts (
        artifact_id text PRIMARY KEY, workspace_id text NOT NULL, artifact_type text NOT NULL,
        name text NOT NULL, payload_json text NOT NULL, content_hash text, owner text,
        created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_artifacts_ws
        ON shoir_internal.artifacts(workspace_id, artifact_type, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.twin_assets (
        workspace_id text NOT NULL, asset_id text NOT NULL, state_json text NOT NULL,
        source text, updated_at timestamptz NOT NULL, PRIMARY KEY(workspace_id, asset_id))""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.twin_snapshots (
        snapshot_id text PRIMARY KEY, workspace_id text NOT NULL, scenario_name text NOT NULL,
        state_json text NOT NULL, created_by text, created_at timestamptz NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.twin_scenarios (
        scenario_id text PRIMARY KEY, workspace_id text NOT NULL, name text NOT NULL,
        parent_name text, parameters_json text NOT NULL, notes text, created_by text,
        created_at timestamptz NOT NULL, UNIQUE(workspace_id, name))""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.connector_health (
        connector_id text PRIMARY KEY, workspace_id text NOT NULL, name text NOT NULL,
        system_type text NOT NULL, protocol text NOT NULL, endpoint text, status text NOT NULL,
        latency_ms double precision, detail text, checked_at timestamptz NOT NULL, checked_by text, secret_ref text)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.connector_runs (
        run_id text PRIMARY KEY, workspace_id text NOT NULL, connector_id text NOT NULL,
        operation text NOT NULL, status text NOT NULL, latency_ms double precision,
        detail text, records integer NOT NULL DEFAULT 0, started_at timestamptz NOT NULL,
        finished_at timestamptz NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_connector_runs_ws
        ON shoir_internal.connector_runs(workspace_id, started_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.connector_schedules (
        schedule_id text PRIMARY KEY, workspace_id text NOT NULL, connector_id text NOT NULL,
        interval_minutes integer NOT NULL, enabled boolean NOT NULL DEFAULT true,
        next_run_at timestamptz, last_run_at timestamptz, last_status text, updated_at timestamptz NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_connector_sched_ws
        ON shoir_internal.connector_schedules(workspace_id, next_run_at)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_connector_ws
        ON shoir_internal.connector_health(workspace_id, checked_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.jobs (
        job_id text PRIMARY KEY, workspace_id text NOT NULL, module text NOT NULL,
        job_type text NOT NULL, status text NOT NULL, progress double precision NOT NULL DEFAULT 0,
        message text, payload_json text, result_json text, attempts integer NOT NULL DEFAULT 0,
        cancel_requested boolean NOT NULL DEFAULT false, pause_requested boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL, started_at timestamptz, finished_at timestamptz,
        updated_at timestamptz NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_jobs_ws
        ON shoir_internal.jobs(workspace_id, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.collaboration (
        item_id text PRIMARY KEY, workspace_id text NOT NULL, item_type text NOT NULL,
        subject text, body text, actor text NOT NULL, assignee text, reviewer text,
        status text NOT NULL DEFAULT 'Open', created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_collab_ws
        ON shoir_internal.collaboration(workspace_id, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.knowledge (
        doc_id text PRIMARY KEY, workspace_id text NOT NULL, name text NOT NULL,
        content text NOT NULL, source_type text, tags_json text, sha256 text NOT NULL,
        created_by text, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_knowledge_ws
        ON shoir_internal.knowledge(workspace_id, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.monitoring_rules (
        rule_id text PRIMARY KEY, workspace_id text NOT NULL, name text NOT NULL,
        metric text NOT NULL, operator text NOT NULL, threshold double precision NOT NULL,
        severity text NOT NULL, enabled boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.monitoring_events (
        event_id text PRIMARY KEY, workspace_id text NOT NULL, rule_id text,
        asset_id text, metric text NOT NULL, value double precision NOT NULL, status text NOT NULL,
        message text, created_at timestamptz NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.report_provenance (
        report_id text PRIMARY KEY, workspace_id text NOT NULL, module text NOT NULL,
        format text NOT NULL, filename text NOT NULL, source_hash text,
        figure_hashes_json text, artifact_ids_json text, created_by text,
        created_at timestamptz NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.security (
        workspace_id text PRIMARY KEY, require_mfa boolean NOT NULL DEFAULT false,
        oidc_provider text, oidc_enabled boolean NOT NULL DEFAULT false,
        retention_days integer NOT NULL DEFAULT 365, updated_by text, updated_at timestamptz NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.canonical_entities (
        entity_id text PRIMARY KEY, workspace_id text NOT NULL, entity_type text NOT NULL,
        name text NOT NULL, source text NOT NULL, status text NOT NULL DEFAULT 'Observed',
        state_json text NOT NULL, content_hash text NOT NULL, created_by text,
        created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
        UNIQUE(workspace_id,entity_type,name,source))""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_canonical_entities_ws
        ON shoir_internal.canonical_entities(workspace_id,entity_type,updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.canonical_relationships (
        relationship_id text PRIMARY KEY, workspace_id text NOT NULL,
        source_entity_id text NOT NULL, target_entity_id text NOT NULL,
        relation text NOT NULL, status text NOT NULL DEFAULT 'Linked',
        metadata_json text NOT NULL, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
        UNIQUE(workspace_id,source_entity_id,target_entity_id,relation))""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_canonical_relationships_ws
        ON shoir_internal.canonical_relationships(workspace_id,updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS shoir_internal.canonical_events (
        event_id text PRIMARY KEY, workspace_id text NOT NULL, event_type text NOT NULL,
        entity_id text, relationship_id text, payload_json text NOT NULL, actor text,
        created_at timestamptz NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS idx_shoir_internal_canonical_events_ws
        ON shoir_internal.canonical_events(workspace_id,created_at DESC)""",
]


def ensure_enterprise_schema(db_path: Optional[str] = None) -> None:
    """Create the additive enterprise layer in private schema/local tables."""
    db_path = str(db_path or DEFAULT_DB)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                for sql in REMOTE_DDL:
                    cur.execute(sql)
                cur.execute("ALTER TABLE IF EXISTS shoir_internal.connector_health ADD COLUMN IF NOT EXISTS secret_ref text")
                cur.execute("REVOKE ALL ON SCHEMA shoir_internal FROM anon, authenticated")
                cur.execute("REVOKE ALL ON ALL TABLES IN SCHEMA shoir_internal FROM anon, authenticated")
            conn.commit()
        return
    with _local_connect(db_path) as conn:
        for sql in LOCAL_DDL:
            conn.execute(sql)
        try:
            conn.execute("ALTER TABLE shoir_ent_connector_health ADD COLUMN secret_ref TEXT")
        except sqlite3.OperationalError:
            pass
        conn.commit()


def _artifact_hash(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


def record_artifact(
    username: str,
    artifact_type: str,
    name: str,
    payload: Mapping[str, Any] | Sequence[Any] | str,
    workspace: str = "default",
    artifact_id: Optional[str] = None,
    read_again: bool = False,
) -> str:
    """Store an artifact. With ``read_again`` unchanged content still gets the present time, so the newest reading is on top."""
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    aid = artifact_id or "ART-" + uuid.uuid4().hex[:14].upper()
    body = payload if isinstance(payload, (dict, list, tuple, str)) else {"value": payload}
    payload_json = _json(body)
    stamp = now_iso()
    content_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.artifacts
                    (artifact_id,workspace_id,artifact_type,name,payload_json,content_hash,owner,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (artifact_id) DO UPDATE SET
                      payload_json=EXCLUDED.payload_json,content_hash=EXCLUDED.content_hash,
                      updated_at=EXCLUDED.updated_at
                    WHERE artifacts.workspace_id=EXCLUDED.workspace_id
                      AND (artifacts.content_hash IS DISTINCT FROM EXCLUDED.content_hash OR %s)""",
                    (aid, wid, artifact_type, str(name), payload_json, content_hash, username, stamp, stamp, read_again),
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_artifacts
                (artifact_id,workspace_id,artifact_type,name,payload_json,content_hash,owner,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(artifact_id) DO UPDATE SET
                payload_json=excluded.payload_json,content_hash=excluded.content_hash,
                updated_at=excluded.updated_at
                WHERE workspace_id=excluded.workspace_id AND (content_hash IS NOT excluded.content_hash OR ?)""",
                (aid, wid, artifact_type, str(name), payload_json, content_hash, username, stamp, stamp, read_again),
            )
            conn.commit()
    return aid


_CANONICAL_PAYLOAD_LIMIT = 60000
_CANONICAL_SENSITIVE_KEYS = {
    "password", "token", "secret", "api_key", "apikey", "client_secret",
    "access_token", "refresh_token", "authorization", "otp",
}


def _canonical_safe(value: Any, depth: int = 0) -> Any:
    if depth > 5:
        return "[truncated]"
    if isinstance(value, Mapping):
        out = {}
        for key, item in value.items():
            if str(key).strip().lower() in _CANONICAL_SENSITIVE_KEYS:
                continue
            out[str(key)[:120]] = _canonical_safe(item, depth + 1)
            if len(out) >= 120:
                break
        return out
    if isinstance(value, pd.DataFrame):
        return {
            "__type__": "dataframe",
            "rows": int(len(value)),
            "columns": [str(x) for x in value.columns[:80]],
            "sha256": hashlib.sha256(value.to_csv(index=False).encode("utf-8")).hexdigest(),
        }
    if isinstance(value, pd.Series):
        return {"__type__": "series", "length": int(len(value))}
    if isinstance(value, (list, tuple)):
        return [_canonical_safe(x, depth + 1) for x in list(value)[:200]]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value[:4000] if isinstance(value, str) else value
    if isinstance(value, np.generic):
        return _canonical_safe(value.item(), depth + 1)
    return str(value)[:4000]


def _canonical_json(payload: Any) -> tuple[str, str]:
    safe = _canonical_safe(payload)
    raw = json.dumps(safe, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    if len(raw.encode("utf-8")) > _CANONICAL_PAYLOAD_LIMIT:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        safe = {"truncated": True, "sha256": digest, "preview": raw[:56000]}
        raw = json.dumps(safe, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return raw, hashlib.sha256(raw.encode("utf-8")).hexdigest()


def canonical_entity_id(username: str, workspace: str, entity_type: str, name: str, source: str = "") -> str:
    wid = workspace_key(username, workspace)
    raw = f"{wid}|{str(entity_type).strip()}|{str(name).strip()}|{str(source).strip()}"
    return "CEN-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()


def upsert_canonical_entity(
    username: str,
    entity_type: str,
    name: str,
    source: str = "",
    state: Any = None,
    status: str = "Observed",
    workspace: str = "default",
    secret_ref: str = "",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    safe_secret_ref = connector_guard.secret_reference_name(secret_ref)
    eid = canonical_entity_id(username, workspace, entity_type, name, source)
    payload_json, content_hash = _canonical_json(state or {})
    stamp = now_iso()
    values = (eid, wid, str(entity_type)[:100], str(name)[:240], str(source)[:300],
              str(status)[:80] or "Observed", payload_json, content_hash, username, stamp, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.canonical_entities
                    (entity_id,workspace_id,entity_type,name,source,status,state_json,content_hash,created_by,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (entity_id) DO UPDATE SET
                      status=EXCLUDED.status,state_json=EXCLUDED.state_json,
                      content_hash=EXCLUDED.content_hash,updated_at=EXCLUDED.updated_at""",
                    values,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_canonical_entities
                (entity_id,workspace_id,entity_type,name,source,status,state_json,content_hash,created_by,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(entity_id) DO UPDATE SET
                  status=excluded.status,state_json=excluded.state_json,
                  content_hash=excluded.content_hash,updated_at=excluded.updated_at""",
                values,
            )
            conn.commit()
    return eid


def canonical_relationship_id(username: str, workspace: str, source_entity_id: str, target_entity_id: str, relation: str) -> str:
    wid = workspace_key(username, workspace)
    raw = f"{wid}|{source_entity_id}|{target_entity_id}|{relation}"
    return "CREL-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()


def upsert_canonical_relationship(
    username: str,
    source_entity_id: str,
    target_entity_id: str,
    relation: str,
    status: str = "Linked",
    metadata: Any = None,
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    rid = canonical_relationship_id(username, workspace, source_entity_id, target_entity_id, relation)
    metadata_json, _ = _canonical_json(metadata or {})
    stamp = now_iso()
    values = (rid, wid, str(source_entity_id), str(target_entity_id), str(relation)[:180],
              str(status)[:80] or "Linked", metadata_json, stamp, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.canonical_relationships
                    (relationship_id,workspace_id,source_entity_id,target_entity_id,relation,status,metadata_json,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (relationship_id) DO UPDATE SET
                      status=EXCLUDED.status,metadata_json=EXCLUDED.metadata_json,updated_at=EXCLUDED.updated_at""",
                    values,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_canonical_relationships
                (relationship_id,workspace_id,source_entity_id,target_entity_id,relation,status,metadata_json,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(relationship_id) DO UPDATE SET
                  status=excluded.status,metadata_json=excluded.metadata_json,updated_at=excluded.updated_at""",
                values,
            )
            conn.commit()
    return rid


def record_canonical_event(
    username: str,
    event_type: str,
    payload: Any = None,
    entity_id: str = "",
    relationship_id: str = "",
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    event_id = "CEVT-" + uuid.uuid4().hex[:14].upper()
    payload_json, _ = _canonical_json(payload or {})
    stamp = now_iso()
    values = (event_id, wid, str(event_type)[:120], str(entity_id or "")[:80] or None,
              str(relationship_id or "")[:80] or None, payload_json, username, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.canonical_events
                    (event_id,workspace_id,event_type,entity_id,relationship_id,payload_json,actor,created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    values,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_canonical_events
                (event_id,workspace_id,event_type,entity_id,relationship_id,payload_json,actor,created_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                values,
            )
            conn.commit()
    return event_id


def canonical_entities_frame(username: str, workspace: str = "default", entity_type: str = "", limit: int = 2000, *, include_removed: bool = False, status: str = "") -> pd.DataFrame:
    """Entities of one workspace. Entries that the user removed keep their record and are left out here."""
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.canonical_entities" if _remote() else "shoir_ent_canonical_entities"
    sql = "SELECT entity_id,workspace_id,entity_type,name,source,status,state_json,content_hash,created_by,created_at,updated_at FROM " + table
    sql += " WHERE workspace_id=" + ("%s" if _remote() else "?")
    params = [wid]
    if not include_removed:
        sql += " AND status<>'Removed'"
    if status:
        sql += " AND status=" + ("%s" if _remote() else "?")
        params.append(status)
    if entity_type:
        sql += " AND entity_type=" + ("%s" if _remote() else "?")
        params.append(str(entity_type))
    sql += " ORDER BY updated_at DESC LIMIT " + str(max(1, min(5000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=params)


def canonical_relationships_frame(username: str, workspace: str = "default", limit: int = 5000, *, include_removed: bool = False, status: str = "") -> pd.DataFrame:
    """Links of one workspace, without those that the user removed or whose row is no longer in the table."""
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.canonical_relationships" if _remote() else "shoir_ent_canonical_relationships"
    sql = "SELECT * FROM " + table + " WHERE workspace_id=" + ("%s" if _remote() else "?") + " AND status<>'Outdated'" + ("" if include_removed else " AND status<>'Removed'") + ((" AND status=" + ("%s" if _remote() else "?")) if status else "") + " ORDER BY updated_at DESC LIMIT " + str(max(1, min(10000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid, *([status] if status else [])])


def canonical_events_frame(username: str, workspace: str = "default", limit: int = 5000) -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.canonical_events" if _remote() else "shoir_ent_canonical_events"
    sql = "SELECT * FROM " + table + " WHERE workspace_id=" + ("%s" if _remote() else "?") + " ORDER BY created_at DESC LIMIT " + str(max(1, min(10000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid])


def canonical_state_manifest(username: str, workspace: str = "default") -> dict[str, Any]:
    entities = canonical_entities_frame(username, workspace, limit=5000)
    relationships = canonical_relationships_frame(username, workspace, limit=10000)
    events = canonical_events_frame(username, workspace, limit=10000)
    combined = (
        entities.to_json(orient="records", date_format="iso")
        + relationships.to_json(orient="records", date_format="iso")
        + events.to_json(orient="records", date_format="iso")
    )
    return {
        "workspace_id": workspace_key(username, workspace),
        "workspace": str(workspace),
        "entity_count": int(len(entities)),
        "relationship_count": int(len(relationships)),
        "event_count": int(len(events)),
        "entity_types": entities["entity_type"].value_counts().to_dict() if not entities.empty else {},
        "last_entity_update": str(entities["updated_at"].max()) if not entities.empty else None,
        "last_event": str(events["created_at"].max()) if not events.empty else None,
        "content_hash": hashlib.sha256(combined.encode("utf-8")).hexdigest(),
    }


def canonical_health(username: str, workspace: str = "default") -> dict[str, Any]:
    manifest = canonical_state_manifest(username, workspace)
    required = 13
    observed_types = len([x for x in manifest["entity_types"] if x in {
        "Asset","Process","Product","Material","Order","Workforce",
        "Quality","Maintenance","Energy","Cost","Scenario","Decision","Outcome",
    }])
    return {
        # This says whether records exist. It says nothing about the condition of the plant.
        "status": "Records present" if manifest["entity_count"] > 0 else "No Data",
        "coverage": round(observed_types / required * 100.0, 1),
        **manifest,
    }


_FAULT_WORDS = frozenset(
    "critical failed failure failures fail failing fault faults faulted faulty down breakdown broken error errors "
    "offline alarm alarms emergency unhealthy abnormal inoperable stopped tripped collision attention".split()
)
_WARNING_WORDS = frozenset("warning warnings warn degraded review poor overdue marginal maintenance standby idle paused".split())
_HEALTHY_WORDS = frozenset("healthy normal ok okay good running operating operational optimal stable".split())
_NEGATIONS = frozenset("no not non without never zero 0".split())
_STATE_FIELDS = ("status", "state", "condition", "health", "health status", "alarm", "alarm state")
NO_HEALTH_DATA = "No health data"


def recorded_health_state(text: Any, extra_healthy: Sequence[str] = ()) -> Optional[str]:
    """Read a written state as "Attention", "Review" or "Healthy". Return None when it says nothing about health.

    Whole words are compared, so "abnormal" is not "normal". The worst word wins. "not running"
    counts as a fault, and "no fault" is left out because it does not say that the item is well.
    """
    words = re.findall(r"[a-z]+|\d+", str(text or "").casefold())
    healthy = _HEALTHY_WORDS | frozenset(extra_healthy)
    found: set[str] = set()
    for index, word in enumerate(words):
        negated = bool(_NEGATIONS & set(words[max(0, index - 2):index])) or words[index + 1:index + 2] == ["free"]
        if word in healthy:
            found.add("Attention" if negated else "Healthy")
        elif word in _FAULT_WORDS and not negated:
            found.add("Attention")
        elif word in _WARNING_WORDS and not negated:
            found.add("Review")
    return next((level for level in ("Attention", "Review", "Healthy") if level in found), None)


def _entity_health_state(record: Mapping[str, Any]) -> Optional[str]:
    """Worst state that a canonical record states about itself, in its status or its state fields."""
    texts = [record.get("status"), record.get("state")]
    payload = record.get("state_json")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            texts.append(payload)
    if isinstance(payload, str):
        texts.append(payload)
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            name = str(key).casefold().replace("_", " ").strip()
            if name in _STATE_FIELDS and isinstance(value, str):
                texts.append(value)
            elif name in {"alarm", "alarm state", "fault"} and value is True:
                texts.append("alarm")
    levels = {recorded_health_state(text) for text in texts if isinstance(text, str)}
    return next((level for level in ("Attention", "Review", "Healthy") if level in levels), None)


def build_control_tower_health_from_canonical(username: str, workspace: str = "default") -> pd.DataFrame:
    """Build the Control Tower from the state recorded for each item.

    "Health %" is the share of items with a recorded state that are in a healthy one. It is
    blank when no item states its condition: the absence of an alert is not evidence of health.
    """
    entities = canonical_entities_frame(username, workspace, limit=5000)
    events = canonical_events_frame(username, workspace, limit=10000)
    domain_types = {
        "Production": {"Process", "KPI"},
        "Supply": {"Order", "Material"},
        "Inventory": {"Material", "Product"},
        "Quality": {"Quality"},
        "Maintenance": {"Maintenance", "Asset"},
        "Transport": {"Transport", "Route"},
        "Workforce": {"Workforce"},
        "Energy": {"Energy"},
        "Carbon": {"Carbon"},
    }
    alert_events = (
        events[events["event_type"].astype(str).str.lower().str.contains("alert|anomaly|attention|error|offline", regex=True)]
        if not events.empty else pd.DataFrame()
    )
    rows = []
    for domain, types in domain_types.items():
        subset = entities[entities["entity_type"].isin(types)] if not entities.empty else pd.DataFrame()
        records = int(len(subset))
        related_ids = set(subset["entity_id"].astype(str)) if not subset.empty else set()
        domain_events = (
            alert_events[alert_events["entity_id"].astype(str).isin(related_ids)]
            if not alert_events.empty and related_ids else pd.DataFrame()
        )
        alerts = int(len(domain_events))
        states = [_entity_health_state(record) for record in subset.to_dict("records")]
        known = [state for state in states if state]
        counts = {level: known.count(level) for level in ("Attention", "Review", "Healthy")}
        score = counts["Healthy"] * 100.0 / len(known) if known else np.nan
        if records == 0:
            status = "No Data"
        elif alerts or counts["Attention"]:
            status = "Attention"
        elif not known:
            status = NO_HEALTH_DATA
        elif counts["Review"] or len(known) < records:
            status = "Review"
        else:
            status = "Healthy"
        signal = (
            f"{len(known)} of {records} records state their condition: {counts['Healthy']} healthy, "
            f"{counts['Review']} to review, {counts['Attention']} in fault."
            if known else f"{records} records, none states its condition."
        )
        rows.append({
            "Area": domain,
            "Status": status,
            "Health %": score,
            "Records": records,
            "Alerts": alerts,
            "Records with a stated condition": len(known),
            "Last Update": str(subset["updated_at"].max()) if not subset.empty else "—",
            "Signal": signal if records else "No canonical entity mapped",
        })
    return pd.DataFrame(rows)


def list_artifacts(username: str, artifact_type: Optional[str] = None, workspace: str = "default", limit: int = 200) -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.artifacts" if _remote() else "shoir_ent_artifacts"
    sql = "SELECT * FROM " + table + " WHERE workspace_id=%s" if _remote() else "SELECT * FROM " + table + " WHERE workspace_id=?"
    params: list[Any] = [wid]
    if artifact_type:
        sql += " AND artifact_type=" + ("%s" if _remote() else "?")
        params.append(artifact_type)
    sql += " ORDER BY updated_at DESC LIMIT " + str(max(1, min(1000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=params)


def _save_twin_asset(username: str, asset_id: str, state: Mapping[str, Any], source: str, workspace: str) -> None:
    wid = workspace_key(username, workspace)
    stamp = now_iso()
    body = _json(state)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.twin_assets
                    (workspace_id,asset_id,state_json,source,updated_at) VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT(workspace_id,asset_id) DO UPDATE SET
                    state_json=EXCLUDED.state_json,source=EXCLUDED.source,updated_at=EXCLUDED.updated_at""",
                    (wid, str(asset_id), body, source, stamp),
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_twin_assets
                (workspace_id,asset_id,state_json,source,updated_at) VALUES (?,?,?,?,?)
                ON CONFLICT(workspace_id,asset_id) DO UPDATE SET
                state_json=excluded.state_json,source=excluded.source,updated_at=excluded.updated_at""",
                (wid, str(asset_id), body, source, stamp),
            )
            conn.commit()


def save_twin_snapshot(
    username: str,
    states: pd.DataFrame | Sequence[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
    source: str = "manual",
    scenario_name: str = "Live",
    workspace: str = "default",
) -> str:
    """Update live asset state and append a replayable immutable snapshot."""
    ensure_enterprise_schema()
    if isinstance(states, pd.DataFrame):
        records = states.to_dict("records")
    elif isinstance(states, Mapping):
        records = [{"Asset": k, **dict(v)} for k, v in states.items()]
    else:
        records = [dict(x) for x in states]
    normalized: list[dict[str, Any]] = []
    for row in records:
        asset = str(row.get("Asset") or row.get("asset_id") or row.get("ID") or "").strip()
        if not asset:
            continue
        normalized.append(dict(row, Asset=asset))
        _save_twin_asset(username, asset, dict(row), source, workspace)
    wid = workspace_key(username, workspace)
    sid = "TWS-" + uuid.uuid4().hex[:14].upper()
    stamp = now_iso()
    body = _json(normalized)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.twin_snapshots
                    (snapshot_id,workspace_id,scenario_name,state_json,created_by,created_at)
                    VALUES (%s,%s,%s,%s,%s,%s)""",
                    (sid, wid, str(scenario_name), body, username, stamp),
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_twin_snapshots
                (snapshot_id,workspace_id,scenario_name,state_json,created_by,created_at)
                VALUES (?,?,?,?,?,?)""",
                (sid, wid, str(scenario_name), body, username, stamp),
            )
            conn.commit()
    record_artifact(username, "digital_twin_snapshot", scenario_name, {"snapshot_id": sid, "states": normalized}, workspace)
    return sid


def load_twin_state(username: str, workspace: str = "default", limit: int = 500) -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.twin_assets" if _remote() else "shoir_ent_twin_assets"
    sql = "SELECT asset_id,state_json,source,updated_at FROM " + table + (
        " WHERE workspace_id=%s ORDER BY updated_at DESC LIMIT " if _remote() else
        " WHERE workspace_id=? ORDER BY updated_at DESC LIMIT "
    ) + str(max(1, min(2000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        df = pd.read_sql_query(sql, conn, params=[wid])
    if df.empty:
        return df
    rows = []
    for r in df.to_dict("records"):
        try:
            payload = json.loads(r["state_json"])
        except Exception:
            payload = {"Asset": r["asset_id"], "State": r["state_json"]}
        payload = dict(payload)
        payload.setdefault("Asset", r["asset_id"])
        payload["Source"] = r["source"]
        payload["Updated At"] = r["updated_at"]
        rows.append(payload)
    return pd.DataFrame(rows)


def save_twin_scenario(
    username: str,
    name: str,
    parameters: Mapping[str, Any],
    parent_name: str = "Live",
    notes: str = "",
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    sid = "TWSCN-" + uuid.uuid4().hex[:12].upper()
    stamp = now_iso()
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.twin_scenarios
                    (scenario_id,workspace_id,name,parent_name,parameters_json,notes,created_by,created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(workspace_id,name) DO UPDATE SET
                    parent_name=EXCLUDED.parent_name,parameters_json=EXCLUDED.parameters_json,
                    notes=EXCLUDED.notes""",
                    (sid, wid, str(name), str(parent_name), _json(parameters), str(notes), username, stamp),
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_twin_scenarios
                (scenario_id,workspace_id,name,parent_name,parameters_json,notes,created_by,created_at)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(workspace_id,name) DO UPDATE SET
                parent_name=excluded.parent_name,parameters_json=excluded.parameters_json,notes=excluded.notes""",
                (sid, wid, str(name), str(parent_name), _json(parameters), str(notes), username, stamp),
            )
            conn.commit()
    return sid


def list_twin_scenarios(username: str, workspace: str = "default") -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.twin_scenarios" if _remote() else "shoir_ent_twin_scenarios"
    sql = "SELECT * FROM " + table + (" WHERE workspace_id=%s" if _remote() else " WHERE workspace_id=?") + " ORDER BY created_at DESC"
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid])


def twin_what_if(df: pd.DataFrame, changes: Mapping[str, float]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply explicit numeric deltas without mutating the live state."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("Digital Twin what-if input must be a DataFrame.")
    baseline = df.copy(deep=True)
    scenario = df.copy(deep=True)
    audit_rows: list[dict[str, Any]] = []
    for column, delta in changes.items():
        if column not in scenario.columns:
            continue
        values = pd.to_numeric(scenario[column], errors="coerce")
        if values.notna().any():
            before = values.copy()
            scenario[column] = values + float(delta)
            audit_rows.append({
                "Column": str(column),
                "Delta": float(delta),
                "Before Mean": float(before.mean()),
                "After Mean": float(scenario[column].mean()),
            })
    return scenario, pd.DataFrame(audit_rows)


def twin_replay(username: str, scenario_name: Optional[str] = None, workspace: str = "default", limit: int = 200) -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.twin_snapshots" if _remote() else "shoir_ent_twin_snapshots"
    sql = "SELECT snapshot_id,scenario_name,state_json,created_by,created_at FROM " + table + (
        " WHERE workspace_id=%s" if _remote() else " WHERE workspace_id=?"
    )
    params = [wid]
    if scenario_name:
        sql += " AND scenario_name=" + ("%s" if _remote() else "?")
        params.append(scenario_name)
    sql += " ORDER BY created_at DESC LIMIT " + str(max(1, min(2000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        df = pd.read_sql_query(sql, conn, params=params)
    return df


# The twin state is built from the readings an account stored on the Live Industrial Digital Twin screen. Nothing here reads a
# sensor, a controller or any other live source.
TWIN_READINGS_LIMIT = 50_000
_TWIN_FIXED_COLUMNS = ("Asset", "Source", "Updated At")  # the state table adds the last two to every row it returns


def _clean_text(series: pd.Series) -> pd.Series:
    return series.map(lambda value: "" if value is None or (not isinstance(value, str) and pd.isna(value)) else str(value).strip())


def _unused_name(name: str, taken: set[str]) -> str:
    candidate, number = name, 2
    while candidate in taken:
        candidate, number = f"{name} ({number})", number + 1
    taken.add(candidate)
    return candidate


def twin_state_from_readings(readings: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """The newest reading of each metric for each asset, one row per asset, and how many readings were left out and why.

    ``readings`` has the columns of the stored telemetry: ``id``, ``asset_id``, ``ts``, ``metric`` and ``value``, and may have
    ``source``. With ``source`` every value comes with its source in a column of its own, and a reading whose source says
    ``simulated`` or ``sample`` never takes the place of a reading from another source: a sample is shown only where nothing
    else was stored for that asset and metric, and it is labelled. A reading is
    used only when it names an asset and a metric, its time is written year-month-day (``2026-01-05 08:00``,
    ``2026-01-05T08:00:00``, or with an offset such as ``+02:00``) and its value is a finite number. A time without an offset
    is read as UTC. A time written another way, such as ``05/01/2026``, is left out, because the day and the month cannot be
    told apart. Of two readings of one asset and metric the later time wins; at the same time the one stored later (the
    higher ``id``) wins. A metric that an asset never had stays empty: it is not filled with zero. Each value comes with the
    time of the reading it came from, so an old reading shows its age.
    """
    needed = ("id", "asset_id", "ts", "metric", "value")
    if not isinstance(readings, pd.DataFrame):
        raise TypeError("Stored readings must be a table.")
    absent = [name for name in needed if name not in readings.columns]
    if absent:
        raise ValueError("Stored readings need the columns " + ", ".join(needed) + "; missing: " + ", ".join(absent) + ".")
    with_source = "source" in readings.columns
    frame = readings.loc[:, list(needed) + (["source"] if with_source else [])].copy()
    frame["source_text"] = _clean_text(frame["source"]) if with_source else ""
    # A sample reading ranks below every other one, whatever its time (False sorts first, so the last of a group is the winner).
    frame["not_sample"] = ~frame["source_text"].str.lower().str.contains(r"simulat|sample", regex=True)
    frame["asset"], frame["metric"], frame["ts_text"] = (_clean_text(frame[name]) for name in ("asset_id", "metric", "ts"))
    frame["number"] = pd.to_numeric(frame["value"], errors="coerce").astype(float)
    shaped = frame["ts_text"].str.match(r"\d{4}-\d{2}-\d{2}")
    frame["when"] = pd.to_datetime(frame["ts_text"].where(shaped, None), errors="coerce", utc=True, format="ISO8601")
    named = (frame["asset"] != "") & (frame["metric"] != "")
    timed = named & frame["when"].notna()
    usable = timed & np.isfinite(frame["number"])
    left_out = {
        "no asset or metric": int((~named).sum()),
        "a time that is not written year-month-day": int((named & ~timed).sum()),
        "a value that is not a finite number": int((timed & ~usable).sum()),
    }
    newest = frame.loc[usable].sort_values(["not_sample", "when", "id"], kind="mergesort").groupby(["asset", "metric"], sort=False).tail(1)
    metrics = sorted(newest["metric"].unique())
    taken = set(_TWIN_FIXED_COLUMNS)
    columns = {
        metric: (_unused_name(metric, taken), _unused_name(f"{metric} · time", taken))
        + ((_unused_name(f"{metric} · source", taken),) if with_source else ())
        for metric in metrics
    }
    rows: dict[str, dict[str, Any]] = {}
    for reading in newest.itertuples(index=False):
        value_column, time_column, *source_column = columns[reading.metric]
        row = rows.setdefault(reading.asset, {"Asset": reading.asset})
        row[value_column] = float(reading.number)
        row[time_column] = reading.when.strftime("%Y-%m-%d %H:%M:%S UTC")
        if source_column:
            row[source_column[0]] = reading.source_text or "not stated"
    order = ["Asset"] + [name for metric in metrics for name in columns[metric]]
    return pd.DataFrame([rows[asset] for asset in sorted(rows)], columns=order), left_out


def stored_twin_readings(limit: int = TWIN_READINGS_LIMIT) -> pd.DataFrame:
    """The newest ``limit`` readings the signed-in account stored on the Live Industrial Digital Twin screen, newest first."""
    connection = _local_connect()
    try:
        rows = connection.execute(
            "SELECT id, asset_id, ts, metric, value, source FROM telemetry_events ORDER BY id DESC LIMIT ?", (max(1, int(limit)),)
        ).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        rows = []  # No reading was ever stored, so the table was never made.
    finally:
        connection.close()
    return pd.DataFrame(rows, columns=["id", "asset_id", "ts", "metric", "value", "source"])


def update_twin_state_from_stored_readings(username: str, workspace: str = "default") -> dict[str, Any]:
    """Build the twin state from the readings this account stored, keep it as the twin state and add a replay snapshot.

    Nothing is written when no stored reading can be used, or when the twin state already holds what the stored readings give,
    so a snapshot always stands for readings that exist and pressing the button twice does not double the replay list. The
    check against the twin state looks at the 2,000 most recently updated assets (the most the loader returns); with more
    assets than that every press adds a snapshot. The assets that are already in the twin state are kept: an asset whose
    readings are all older than the newest ones read keeps the state it had. The
    result holds what the screen has to say: ``readings_read``, ``capped`` (older readings were not read), ``readings_used``,
    ``left_out`` (reason to count, only the reasons that happened), ``assets``, ``unchanged`` and ``snapshot_id`` (``None``
    when nothing was written).
    """
    readings = stored_twin_readings(TWIN_READINGS_LIMIT + 1)
    capped = len(readings) > TWIN_READINGS_LIMIT
    readings = readings.head(TWIN_READINGS_LIMIT)
    state, left_out = twin_state_from_readings(readings)
    result: dict[str, Any] = {
        "readings_read": len(readings), "capped": capped, "readings_used": len(readings) - sum(left_out.values()),
        "left_out": {reason: count for reason, count in left_out.items() if count}, "assets": len(state),
        "unchanged": False, "snapshot_id": None,
    }
    if state.empty:
        return result

    def present(row: Mapping[str, Any]) -> dict[str, Any]:
        return {name: value for name, value in row.items() if not (value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value)))}

    records = [present(row) for row in state.to_dict("records")]
    held = {str(row["Asset"]): present({name: value for name, value in row.items() if name not in ("Source", "Updated At")})
            for row in load_twin_state(username, workspace, limit=2000).to_dict("records")}
    if all(held.get(record["Asset"]) == record for record in records):
        result["unchanged"] = True
        return result
    result["snapshot_id"] = save_twin_snapshot(username, records, source="stored readings", scenario_name="Stored readings", workspace=workspace)
    return result


def _status_from_health(status: str, alerts: int = 0, records: int = 0) -> str:
    stated = recorded_health_state(status)
    if alerts > 0 or stated == "Attention":
        return "Attention"
    if stated == "Review":
        return "Review"
    if records <= 0:
        return "No Data"
    # "Ready" or "Connected" says that records exist, not that the area is healthy.
    return stated or NO_HEALTH_DATA


def build_control_tower_health(state: Mapping[str, Mapping[str, Any]]) -> pd.DataFrame:
    """Normalize disparate module states into one control-tower health map."""
    areas = [
        "Production", "Supply", "Inventory", "Quality", "Maintenance",
        "Transport", "Workforce", "Energy", "Carbon"
    ]
    rows = []
    for area in areas:
        item = dict(state.get(area, {}))
        records = int(item.get("records", 0) or 0)
        alerts = int(item.get("alerts", 0) or 0)
        rows.append({
            "Area": area,
            "Records": records,
            "Alerts": alerts,
            "Health": _status_from_health(str(item.get("status", "")), alerts, records),
            "KPI": item.get("kpi", "—"),
            "Last Update": item.get("last_update", "—"),
        })
    return pd.DataFrame(rows)


ADDRESS_NOT_KEPT = "(address not kept)"
ADDRESS_NOT_USABLE = (
    "The address was kept without its secret or unclear parts, so it cannot be used without you. Enter it and test the connection yourself.")
ADDRESS_SHORTENED = " (shortened)"  # Follows an address that is not the whole address that was typed.
_LABEL = r"[^\W_](?:[\w-]{0,62})"
_HOST = re.compile(rf"(?:\[[0-9a-fA-F:.]{{2,45}}\]|{_LABEL}(?:\.{_LABEL})*\.?)(?::[0-9]{{1,5}})?")
_PATH = re.compile(r"(?:[\w./~+,'()$:=*!-]|%(?!40|2[fF]|3[fFbB]|23)[0-9a-fA-F]{2}|;(?:v|mo|o)=[\w.]{1,12}(?=[/;]|$))*")
_USER = re.compile(r"[A-Za-z_][\w.-]{0,30}")
_NUMBER_SETTINGS = {"$top", "$skip", "limit", "offset", "page", "per_page", "page_size", "pagesize", "port", "sap-client"}
_WORD_SETTINGS = {
    "dbname", "database", "initial catalog", "databasename", "driver", "dsn", "sslmode", "encrypt", "application_name", "$select", "$orderby", "$format", "$count",
    "$expand", "format", "api-version", "sort", "order", "sap-language",
}
_USER_SETTINGS = {"user", "username", "user id", "uid"}
_HOST_SETTINGS = {"host", "hostaddr", "server", "data source", "datasource", "addr", "address"}
_SECRET_NAME = re.compile(r"pass|pwd|pin|code|key|token|secret|sig|auth|otp|cred|session|sas", re.I)


def _kept_setting(name: str, text: str) -> str:
    """The value of a setting when it cannot be a secret, otherwise "***"."""
    from urllib.parse import unquote_plus

    name, value = unquote_plus(name).strip().lower(), unquote_plus(text).strip()
    if name in _NUMBER_SETTINGS:
        kept = re.fullmatch(r"[0-9]{1,9}", value)
    elif name in _WORD_SETTINGS:
        kept = re.fullmatch(r"[\w .,/{}()-]{0,80}", value)
    elif name in _USER_SETTINGS:
        kept = _USER.fullmatch(value)
    elif name in _HOST_SETTINGS:
        kept = re.fullmatch(rf"(?:tcp:)?{_LABEL}(?:\.{_LABEL})*(?:\\[\w$]{{1,30}})?(?:,[0-9]{{1,5}})?", value)
    else:  # A plant number or a date, but not a PIN.
        kept = not _SECRET_NAME.search(name) and re.fullmatch(r"[0-9]{1,6}|[0-9]{4}-[0-9]{2}-[0-9]{2}|true|false", value)
    return text if kept else "***"


def redact_connector_endpoint(endpoint: str) -> str:
    """The address with only the parts that are known not to be a secret. Text that is no plain address is not kept.

    An address that lost a part ends with "(shortened)", so that nobody takes it, or uses it, for the whole address. A secret
    that is part of the path, as in some webhook addresses, or that looks like a user name cannot be recognised.
    """
    value = str(endpoint or "").strip().removesuffix(ADDRESS_SHORTENED)
    if not value.strip("\"' "):
        return ""
    quoted = re.fullmatch(r"""(["'])(.*)\1""", value, re.S)
    kept = _kept_address(quoted[2].strip() if quoted else value)
    whole = kept in (value, ADDRESS_NOT_KEPT) and value == str(endpoint or "").strip()
    return kept if whole or not value else kept + ADDRESS_SHORTENED


def connector_address_is_whole(kept: str) -> bool:
    """False for an address that lost a part when it was kept. It can lead to another server or page, so it is never used."""
    text = str(kept or "").strip()
    return bool(text) and "***" not in text and not text.endswith(ADDRESS_SHORTENED) and text != ADDRESS_NOT_KEPT


def _kept_address(value: str) -> str:
    if not value or re.fullmatch(rf"jdbc:oracle:thin:@(?://)?{_HOST.pattern}(?:[:/][\w.]{{1,40}})?", value, re.I):
        return value
    address = re.fullmatch(r"((?:jdbc:)?([a-z][a-z0-9+.-]*)://)([^/?#;]*)([^?#]*)(\?[^#]*)?(#.*)?", value, re.I | re.S)
    if address:
        start, scheme, front, path, query, _ = address.groups()
        login, _, host = front.rpartition("@")
        # "@" after the server is part of a password with "/" in it, or of a path. The two cannot be told apart.
        if not _HOST.fullmatch(host) or "@" in path + (query or ""):
            return ADDRESS_NOT_KEPT
        name, _, password = login.partition(":")
        database = scheme.lower().startswith(("postgres", "mysql", "mariadb", "mssql", "sqlserver", "oracle"))
        # Without a password beside it, and in a web address always, the user name is often itself a token.
        user = name + "@" if _USER.fullmatch(name) and scheme.lower() not in {"http", "https"} and (password or database) else ""
        if path.startswith(";"):
            path = ""
        elif not _PATH.fullmatch(path):
            return ADDRESS_NOT_KEPT
        settings = [_kept_pair(part) for part in (query or "")[1:].split("&") if part]
        return start + user + host + path + ("?" + "&".join(settings) if settings else "")
    if "://" in value:
        return ADDRESS_NOT_KEPT
    if "=" in value and len(value) > 4000:
        return ADDRESS_NOT_KEPT
    if "=" in value:  # A list of settings, such as "host=db user=u password=p" or "Server=db;Pwd=p".
        if value.count('"') % 2:
            return ADDRESS_NOT_KEPT
        if ";" in value:
            pairs, join = re.findall(r"""([^=;]+)=("(?:[^"]|"")*"|'(?:[^']|'')*'|[^;]*)""", value), ";"
        else:
            pairs, join = re.findall(r"""([\w$.-]+)\s*=\s*('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[^\s'"]\S*)""", value), " "
        return join.join(_kept_pair(f"{name.strip()}={text.strip()}") for name, text in pairs) or ADDRESS_NOT_KEPT
    host, slash, path = value.partition("/")
    # A token pasted alone looks like the name of a server, so a server needs a port, or a name such as "db.example.com".
    server = _HOST.fullmatch(host) and (re.search(r":[0-9]{1,5}$", host) or re.fullmatch(r"localhost|[0-9.]{7,15}|(?:[a-z0-9-]{1,30}\.){1,5}[a-z]{2,12}", host))
    return value if server and _PATH.fullmatch(slash + path) else ADDRESS_NOT_KEPT


def _kept_pair(part: str) -> str:
    name, equals, text = part.partition("=")
    if not equals or not re.fullmatch(r"[A-Za-z$_](?:[\w. $-]|%24|%5[bBdD]){0,30}", name) or re.search(r"\d{3}", name):
        return "***"  # "?abc" can be a token, and so can the name in "?abc=1".
    return f"{name}={_kept_setting(name, text)}"


def record_connector_health(
    username: str,
    name: str,
    system_type: str,
    protocol: str,
    endpoint: str,
    status: str,
    detail: str = "",
    latency_ms: Optional[float] = None,
    workspace: str = "default",
    secret_ref: str = "",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    cid = "CONN-" + hashlib.sha256((wid + "|" + name + "|" + system_type + "|" + protocol).encode()).hexdigest()[:14].upper()
    stamp = now_iso()
    safe_endpoint = redact_connector_endpoint(endpoint)
    safe_secret_ref = connector_guard.secret_reference_name(secret_ref)
    params = (
        cid, wid, name, system_type, protocol, safe_endpoint, status, latency_ms,
        detail, stamp, username, safe_secret_ref,
    )
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.connector_health
                    (connector_id,workspace_id,name,system_type,protocol,endpoint,status,latency_ms,detail,checked_at,checked_by,secret_ref)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(connector_id) DO UPDATE SET
                    status=EXCLUDED.status,latency_ms=EXCLUDED.latency_ms,detail=EXCLUDED.detail,
                    checked_at=EXCLUDED.checked_at,checked_by=EXCLUDED.checked_by,secret_ref=EXCLUDED.secret_ref""",
                    params,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_connector_health
                (connector_id,workspace_id,name,system_type,protocol,endpoint,status,latency_ms,detail,checked_at,checked_by,secret_ref)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(connector_id) DO UPDATE SET
                status=excluded.status,latency_ms=excluded.latency_ms,detail=excluded.detail,
                checked_at=excluded.checked_at,checked_by=excluded.checked_by,secret_ref=excluded.secret_ref""",
                params,
            )
            conn.commit()
    return cid


def connector_health_frame(username: str, workspace: str = "default") -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.connector_health" if _remote() else "shoir_ent_connector_health"
    sql = "SELECT * FROM " + table + (" WHERE workspace_id=%s" if _remote() else " WHERE workspace_id=?") + " ORDER BY checked_at DESC"
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid])


def check_rest_connector(url: str, token: str = "", timeout: float = 8.0) -> tuple[str, float, str]:
    started = datetime.now(timezone.utc)
    try:
        response = connector_guard.guarded_get(url, token=token, timeout=timeout)
        status, detail = ("Healthy" if 200 <= response.status < 300 else "Attention"), "HTTP " + str(response.status)
    except connector_guard.ConnectorBlocked as exc:
        status, detail = "Configuration Error", str(exc)
    except connector_guard.CONNECTION_ERRORS as exc:
        status, detail = "Offline", f"The endpoint could not be reached ({type(exc).__name__})."
    return status, round((datetime.now(timezone.utc) - started).total_seconds() * 1000.0, 1), detail


def validate_connector_profile(system_type: str, protocol: str, endpoint: str) -> dict[str, Any]:
    system = str(system_type or "").strip().upper()
    proto = str(protocol or "").strip().upper()
    ep = str(endpoint or "").strip()
    supported_systems = {"SAP", "ORACLE", "WMS", "MES", "ERP", "SQL", "REST", "MQTT", "OPC-UA"}
    supported_protocols = set(CONNECTOR_PROTOCOLS)
    errors = []
    if system not in supported_systems:
        errors.append("Unsupported system type.")
    if proto not in supported_protocols:
        errors.append("Unsupported protocol profile.")
    elif system in CONNECTOR_SYSTEM_PROTOCOLS and proto not in CONNECTOR_SYSTEM_PROTOCOLS[system]:
        errors.append(f"Protocol {proto} is not executable for system type {system} in the current adapter build.")
    if proto in {"REST", "ODATA", "HTTPS"} and ep and not re.match(r"^https://", ep, flags=re.I):
        errors.append("HTTP-based endpoints must use https://.")
    if proto == "MQTT" and ep and not re.match(r"^(mqtt|mqtts)://", ep, flags=re.I):
        errors.append("MQTT endpoints should use mqtt:// or mqtts://.")
    if proto == "OPC-UA" and ep and not re.match(r"^opc\.tcp://", ep, flags=re.I):
        errors.append("OPC-UA endpoints should use opc.tcp://.")
    if proto in {"SQL", "JDBC"} and ep and not re.match(r"^postgres(ql)?://", ep, flags=re.I):
        errors.append("The SQL adapter accepts PostgreSQL DSNs (postgresql://…).")
    return {"valid": not errors, "errors": errors, "system_type": system, "protocol": proto, "adapter": CONNECTOR_PROTOCOLS.get(proto, proto)}

CONNECTOR_SYSTEM_PROTOCOLS = {
    # These are executable transports in the current adapter build. A named
    # system is not treated as a native database driver unless the adapter
    # actually implements and tests that transport.
    "SAP": {"REST", "ODATA", "HTTPS"},
    "ORACLE": {"REST", "ODATA", "HTTPS"},
    "WMS": {"REST", "ODATA", "HTTPS"},
    "MES": {"REST", "ODATA", "HTTPS", "MQTT"},
    "ERP": {"REST", "ODATA", "HTTPS"},
    "SQL": {"SQL"},
    "REST": {"REST", "ODATA", "HTTPS"},
    "MQTT": {"MQTT"},
    "OPC-UA": {"OPC-UA"},
}


CONNECTOR_PROTOCOLS = {
    "REST": "HTTP(S) API",
    "ODATA": "OData / HTTP API",
    "HTTPS": "HTTP(S) API",
    "SQL": "Relational database",
    "JDBC": "JDBC-compatible database",
    "MQTT": "MQTT telemetry broker",
    "OPC-UA": "OPC-UA industrial endpoint",
}

CONNECTOR_LEVELS = {
    "C0": "Named only. Nothing was built for it.",
    "C1": "Written with its safety rules, but never exchanged data in a test.",
    "C2": "Tested against a stand-in, not against a real provider.",
    "C3": "Tested in the provider's own test environment.",
    "C4": "Accepted in a customer's live environment.",
}
# The level that the tests in this repository prove for each transport. Raise one only with the evidence named in
# docs/enterprise/API_ERP_MES_READINESS.md. C0 to C2 are never called connected or ready for production.
CONNECTOR_EVIDENCE = {"REST": "C2", "ODATA": "C2", "HTTPS": "C2", "SQL": "C2", "JDBC": "C0", "MQTT": "C1", "OPC-UA": "C1"}
_NAMED_PRODUCTS = {"SAP", "ORACLE", "WMS", "MES", "ERP"}


def connector_readiness(system_type: str, protocol: str) -> str:
    """One plain sentence on how far a connector has been proven."""
    system, transport = str(system_type).strip().upper(), str(protocol).strip().upper()
    level = CONNECTOR_EVIDENCE.get(transport, "C0")
    text = f"{transport} is at level {level}: {CONNECTOR_LEVELS[level][0].lower()}{CONNECTOR_LEVELS[level][1:]}"
    if system in _NAMED_PRODUCTS:
        text += f" Nothing here was tested with a real {system} system."
    return text


def _connector_target(protocol: str, endpoint: str) -> tuple[str, int]:
    """Return the host and port a connector secret would be sent to."""
    from urllib.parse import urlsplit
    defaults = {"https": 443, "mqtts": 8883, "mqtt": 1883, "opc.tcp": 4840, "postgresql": 5432, "postgres": 5432}
    try:
        parts = urlsplit(str(endpoint or "").strip())
        return (parts.hostname or "").lower(), int(parts.port or defaults.get(parts.scheme.lower(), 0))
    except ValueError:
        return "", 0


def _connector_secret(username: str, protocol: str, endpoint: str, secret_ref: str) -> str:
    host, port = _connector_target(protocol, endpoint)
    return connector_guard.resolve_connector_secret(secret_ref, username=username, host=host, port=port)


def _record_connector_run(
    username: str,
    connector_id: str,
    operation: str,
    status: str,
    latency_ms: float,
    detail: str,
    records: int,
    started: datetime,
    finished: datetime,
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    run_id = "CRUN-" + uuid.uuid4().hex[:12].upper()
    values = (
        run_id, wid, connector_id, str(operation), str(status),
        float(latency_ms), str(detail)[:500], int(max(0, records)),
        started.isoformat(), finished.isoformat(),
    )
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.connector_runs
                    (run_id,workspace_id,connector_id,operation,status,latency_ms,detail,records,started_at,finished_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    values,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_connector_runs
                (run_id,workspace_id,connector_id,operation,status,latency_ms,detail,records,started_at,finished_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                values,
            )
            conn.commit()
    return run_id


def connector_run_frame(username: str, workspace: str = "default", limit: int = 200, connector_id: str = "", operation: str = "") -> pd.DataFrame:
    """The newest runs, of one connector or of one kind if they are named."""
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.connector_runs" if _remote() else "shoir_ent_connector_runs"
    sql = (
        "SELECT * FROM " + table +
        " WHERE workspace_id=?" + (" AND connector_id=?" if connector_id else "") + (" AND operation=?" if operation else "") +
        " ORDER BY started_at DESC LIMIT " + str(max(1, min(1000, int(limit))))
    )
    if _remote():
        sql = sql.replace("?", "%s")
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid, *(value for value in (connector_id, operation) if value)])


def _connector_sql_test(endpoint: str, timeout: float = 8.0) -> tuple[str, float, str, int]:
    started = datetime.now(timezone.utc)
    records = 0
    try:
        conn = connector_guard.connect_postgres_read_only(endpoint, timeout=timeout)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                records = int(bool(cur.fetchone()))
        finally:
            conn.close()
        status, detail = "Healthy", "PostgreSQL connection validated in a read-only session."
    except connector_guard.ConnectorBlocked as exc:
        status, detail = "Configuration Error", str(exc)
    except Exception as exc:
        reason = _error_text(exc)
        # A refused password stays refused: it is not "Offline", so it is not tried again at once.
        status = "Attention" if "refused the user name" in reason else "Offline"
        detail = f"The database could not be reached or refused the login ({reason})"
    return status, (datetime.now(timezone.utc) - started).total_seconds() * 1000.0, detail, records


def _connector_mqtt_test(endpoint: str, username: str = "", password: str = "", timeout: float = 8.0) -> tuple[str, float, str, int]:
    started = datetime.now(timezone.utc)
    target = str(endpoint or "").strip()
    try:
        import paho.mqtt.client as mqtt
    except Exception:
        return "Dependency Missing", 0.0, "Install paho-mqtt to enable live MQTT adapter tests.", 0
    try:
        from urllib.parse import urlparse
        parsed = urlparse(target if "://" in target else "mqtt://" + target)
        host = parsed.hostname or ""
        port = parsed.port or (8883 if parsed.scheme == "mqtts" else 1883)
        if username and parsed.scheme != "mqtts":
            raise connector_guard.ConnectorBlocked("Use mqtts:// so the credential is sent over TLS.")
        client = connector_guard.pinned_mqtt_client(host, port, timeout=timeout)
        if parsed.scheme == "mqtts":
            client.tls_set()
        if username:
            client.username_pw_set(username, password or None)
        client.connect(host, port, keepalive=max(5, int(timeout)))
        # connect() only opens the socket; the broker accepts the session in its reply.
        deadline = started.timestamp() + max(1.0, float(timeout))
        while not client.is_connected() and datetime.now(timezone.utc).timestamp() < deadline:
            if client.loop(timeout=0.2) != mqtt.MQTT_ERR_SUCCESS:
                break
        accepted = client.is_connected()
        client.disconnect()
        elapsed = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
        if not accepted:
            return "Attention", elapsed, f"{host}:{port} is reachable but did not accept an MQTT session.", 0
        return "Healthy", elapsed, f"MQTT broker {host}:{port} accepted a session.", 1
    except connector_guard.ConnectorBlocked as exc:
        return "Configuration Error", 0.0, str(exc), 0
    except Exception as exc:
        elapsed = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
        return "Offline", elapsed, _error_text(exc), 0


def _connector_opcua_test(endpoint: str, timeout: float = 8.0) -> tuple[str, float, str, int]:
    started = datetime.now(timezone.utc)
    try:
        from opcua import Client
    except Exception:
        return "Dependency Missing", 0.0, "Install opcua to enable live OPC-UA adapter tests.", 0
    client = None
    try:
        client = Client(connector_guard.pinned_opcua_endpoint(endpoint), timeout=max(1.0, float(timeout)))
        client.connect()
        elapsed = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
        return "Healthy", elapsed, "OPC-UA session handshake validated.", 1
    except Exception as exc:
        elapsed = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
        reason = _error_text(exc)
        return ("Attention" if "refused the user name" in reason else "Offline"), elapsed, reason, 0
    finally:
        try:
            if client is not None:
                client.disconnect()
        except Exception:
            pass


def test_connector_profile(
    username: str,
    name: str,
    system_type: str,
    protocol: str,
    endpoint: str,
    secret_ref: str = "",
    workspace: str = "default",
    timeout: float = 8.0,
) -> dict[str, Any]:
    """Run one opt-in connector smoke test and persist the result."""
    validation = validate_connector_profile(system_type, protocol, endpoint)
    if not validation.get("valid"):
        connector_id = record_connector_health(
            username,
            name,
            system_type,
            protocol,
            endpoint,
            "Configuration Error",
            "; ".join(validation.get("errors", [])),
            0.0,
            workspace,
            secret_ref=secret_ref,
        )
        return {
            "connector_id": connector_id,
            "run_id": "",
            "status": "Configuration Error",
            "latency_ms": 0.0,
            "detail": "; ".join(validation.get("errors", [])),
            "records": 0,
        }

    started = datetime.now(timezone.utc)
    pr = str(protocol).strip().upper()
    secret, refusal = "", ""
    try:
        if not connector_address_is_whole(endpoint):
            raise connector_guard.ConnectorBlocked(ADDRESS_NOT_USABLE)
        secret = _connector_secret(username, pr, endpoint, secret_ref)
    except connector_guard.ConnectorBlocked as exc:
        refusal = str(exc)
    if refusal:
        status, latency, detail, records = "Configuration Error", 0.0, refusal, 0
    elif pr in {"REST", "ODATA", "HTTPS"}:
        status, latency, detail = check_rest_connector(endpoint, secret, timeout)
        records = 1 if status == "Healthy" else 0
    elif pr in {"SQL", "JDBC"}:
        status, latency, detail, records = _connector_sql_test(endpoint, timeout)
    elif pr == "MQTT":
        status, latency, detail, records = _connector_mqtt_test(endpoint, username if secret else "", secret, timeout)
    elif pr == "OPC-UA":
        status, latency, detail, records = _connector_opcua_test(endpoint, timeout)
    else:
        status, latency, detail, records = "Configuration Error", 0.0, "No executable adapter is registered for this protocol.", 0

    finished = datetime.now(timezone.utc)
    connector_id = record_connector_health(
        username, name, system_type, protocol, endpoint, status, detail,
        float(latency), workspace, secret_ref=secret_ref,
    )
    run_id = _record_connector_run(
        username, connector_id, "test", status, float(latency), detail,
        int(records), started, finished, workspace,
    )
    return {
        "connector_id": connector_id,
        "run_id": run_id,
        "status": status,
        "latency_ms": round(float(latency), 1),
        "detail": detail,
        "records": int(records),
        "adapter": CONNECTOR_PROTOCOLS.get(pr, pr),
        "secret_ref_used": bool(secret_ref),
    }


# The role names saved with connector samples, and the dictionary fields behind each. The first field with a match wins.
_SCHEMA_ROLES = {
    "asset_id": ("machine",), "product_id": ("sku",), "material_id": ("material", "batch"), "order_id": ("order_id",),
    "operator_id": ("operator",), "process": ("process",), "quality_metric": ("defect_qty", "quality_result"),
    "maintenance_metric": ("downtime", "failure", "mtbf", "mttr"), "energy_metric": ("energy", "power"),
    "cost_metric": ("unit_cost", "cost"), "scenario": ("scenario",),
}


def infer_canonical_schema(frame: pd.DataFrame) -> dict[str, str]:
    """Map source columns to industrial roles with the shared data dictionary. Nothing is renamed."""
    if not isinstance(frame, pd.DataFrame) or not len(frame.columns):
        return {}
    mapping = map_columns(list(frame.columns)).sort_values("Confidence", ascending=False, kind="stable")
    result = {}
    for role, fields in _SCHEMA_ROLES.items():
        for field in fields:
            found = mapping.loc[mapping["Canonical Field"] == field, "Original Column"]
            if len(found):
                result[role] = str(found.iloc[0])
                break
    return result


def _safe_read_sql_query(query: str) -> bool:
    normalized = re.sub(r"\s+", " ", str(query or "").strip().lower())
    if not re.match(r"^(select|with)\b", normalized):
        return False
    if ";" in normalized.rstrip(";"):
        return False
    return not bool(re.search(r"\b(insert|update|delete|drop|alter|create|truncate|attach|detach|pragma|vacuum|grant|revoke)\b", normalized))


_NEXT_PAGE_KEYS = {
    "odatanextlink", "next", "nextpage", "nextpagetoken", "nextpageurl", "nexttoken", "nextcursor", "nextrecordsurl", "nextlink",
    "nexturl", "nextoffset", "hasmore", "hasnext", "hasnextpage", "morerecords", "continuationtoken", "more",
}
_TOTAL_KEYS = {"odatacount", "count", "total", "totalcount", "totalsize", "totalrecords", "totalresults", "totalelements", "totalitems"}
_PAGE_COUNT_KEYS = {"totalpages", "pagecount", "numpages", "pages", "lastpage"}
_BEFORE_KEYS = {"page", "pagenumber", "pageindex", "currentpage", "offset", "skip", "startindex", "startat", "start", "from"}
_TROUBLE_KEYS = {"totalrecordcountlimitexceeded", "partialresult", "truncated", "istruncated", "error", "errors", "warnings", "partial", "timedout", "incompleteresults"}
_HARMLESS_KEYS = {
    "self", "href", "links", "url", "path", "firstpageurl", "lastpageurl", "firsturl", "lasturl", "object", "startcursor", "endcursor", "requestid",
    "traceid", "correlationid", "timestamp", "servertime", "apiversion",
}
_LAST_PAGE_KEYS = {"done", "last", "islast", "islastpage"}
_WRAPPER_KEYS = _NEXT_PAGE_KEYS | _TOTAL_KEYS | _LAST_PAGE_KEYS | {
    "meta", "metadata", "links", "pagination", "paging", "pageinfo", "info", "page", "pages", "totalpages", "pagenumber", "pagesize",
    "perpage", "limit", "offset", "size", "start", "type", "kind", "etag", "self", "href", "url", "first", "prev", "previous", "cursor",
    "cursors", "skip", "startindex", "startat", "currentpage", "pagecount", "numpages", "lastpage", "truncated", "istruncated", "crs", "bbox", "status", "success", "ok", "code", "message", "error", "errors", "warnings", "odatacontext", "odatametadata",
    "numberofelements", "requestid", "timestamp", "version",
}


def _plain_key(key: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def _whole_number(item: Any) -> int | None:
    stated = re.fullmatch(r"([0-9]+)(?:\.0+)?", str(item).replace(",", "").strip())
    return int(stated.group(1)) if stated and not isinstance(item, bool) else None


def _page_marks(value: Any, depth: int = 0) -> dict[str, Any]:
    """What an answer says about its own size, also inside "meta" or "pagination". Records are in lists and not read.

    A field that is not known here makes it unclear: it can say "remaining: 4" in words that nobody foresaw.
    """
    marks: dict[str, Any] = {"more": False, "end": False, "unclear": False, "next": False, "before": False, "apart": False, "second": False, "pages": [], "totals": [], "places": []}
    for key, item in value.items():
        name, number = "odatacount" if key == "__count" else _plain_key(key), _whole_number(item)
        note = str(key).lower().startswith(("@", "odata.", "__"))
        if note and not name.startswith("odata"):
            name = _plain_key(str(key).rpartition(".")[2])  # "@Microsoft.Dynamics.CRM.morerecords"
        if name in _NEXT_PAGE_KEYS:
            marks["more" if item else "end"] = True
            marks["next"] |= bool(item)
        elif name in _LAST_PAGE_KEYS and isinstance(item, bool):
            marks["end" if item else "more"] = True
            marks["next"] |= not item
        elif name in _TOTAL_KEYS and item is not None and not isinstance(item, (bool, list)):
            stated = _whole_number(item.get("value")) if isinstance(item, dict) else number
            if stated is None:
                marks["unclear"] = True
            else:
                marks["totals"].append((name, stated))
        elif name in {"last", "lastpageurl"} and isinstance(item, str) and any(value.get(other, item) != item for other in ("first", "first_page_url", "firstPageUrl", "self")):
            marks["apart"] = True  # There seems to be another page, so this one is not the first or not the last.
        elif item is None or item in ("", []) or item == {} or name == "jsonapi":  # The last one only names the format.
            pass
        elif name in {"previous", "prev", "hasprevious", "hasprev", "hasprevpage", "haspreviouspage", "previouspage", "prevpage", "prevpageurl", "previouspageurl", "prevurl", "previousurl", "prevcursor", "previouscursor", "prevpagetoken"}:
            marks["before"] |= bool(item)  # Earlier records are missing.
        elif name in _PAGE_COUNT_KEYS and number is not None:
            marks["pages"].append(number)
        elif name in _BEFORE_KEYS and number is not None:
            marks["before"] |= number > 1
            marks["places"].append((name, number))
            # Counted from 0 or 1? "from: 1, to: 5" counts from 1.
            marks["unclear"] |= number == 1 and name not in {"page", "pagenumber", "currentpage", "startindex"} and not (name == "from" and "to" in value)
        elif name == "number" and number is not None and {"size", "totalpages"} & {_plain_key(other) for other in value}:
            marks["before"] |= number > 1
            marks["second"] |= number == 1  # Spring counts pages from 0, others from 1.
            marks["places"].append(("pagenumber", number))
        elif name in {"numberofelements", "to"} and number is not None:
            marks["totals"].append((name, number))
        elif isinstance(item, dict):
            if depth < 5:
                inner = _page_marks(item, depth + 1)
                marks = {mark: found + inner[mark] if isinstance(found, list) else found or inner[mark] for mark, found in marks.items()}
        elif isinstance(item, list):
            marks["unclear"] |= name in _TROUBLE_KEYS
            marks["next"] |= any(isinstance(part, dict) and re.search(r"\bnext\b", f"{part.get('rel')} {part.get('relation')}", re.I) for part in item)
        elif not ((note and "error" not in name and name not in _TROUBLE_KEYS) or name in _HARMLESS_KEYS
                  or (name in {"first", "last"} and isinstance(item, str)) or (name == "took" and number is not None)
                  or (name == "number" and number == 0) or (name == "code" and number in (0, 200)) or (name == "message" and str(item).lower() in {"ok", "success"}) or (name in {"success", "ok"} and item is True)
                  or (name in {"limit", "size", "pagesize", "perpage"} and number is not None)
                  or (name in {"truncated", "istruncated", "partial", "timedout", "incompleteresults", "error", "errors"} and item is False)
                  or (name == "status" and str(item).lower() in {"ok", "success", "succeeded", "complete", "completed", "200", "true"})):
            marks["unclear"] = True
    return marks


def _tells_more_than_pages(name: str, item: Any) -> bool:
    if item is None or item in ("", []) or item == {} or name in _NEXT_PAGE_KEYS | _TOTAL_KEYS | _LAST_PAGE_KEYS | {"success", "ok", "self", "href", "links"}:
        return False
    return not name.startswith("odata") and (any(_page_marks(item)[mark] for mark in ("unclear", "apart")) if isinstance(item, dict) else True)


def _record_list(source: dict[str, Any], depth: int = 0) -> tuple[list[Any] | None, list[str]]:
    """The list that holds the records, or None when the object is itself one record, and the fields beside the list."""
    odata = any(str(key).startswith(("@odata.", "odata.")) for key in source)
    others = [str(key) for key in source if _plain_key(key) not in _WRAPPER_KEYS]
    # Such a field can also belong to a record that holds the list, so it is named, unless it only counts or links the pages.
    told = [str(key) for key, item in source.items() if _plain_key(key) in _WRAPPER_KEYS and _tells_more_than_pages(_plain_key(key), item)]
    empty: tuple[list[Any] | None, list[str]] = (None, [])
    for key in ("d", "data", "results", "value", "_embedded"):
        rows, beside = source.get(key), [name for name in others if name != key and source[name] != []] + told
        if isinstance(rows, dict) and depth < 5 and key != "value":
            rows, inner = _record_list(rows, depth + 1)
            beside = beside + inner
        # "value" is a list in OData. Elsewhere it can be one reading of a sensor, so it counts only when it holds records.
        if isinstance(rows, list) and (key != "value" or odata or (rows and isinstance(rows[0], dict))):
            if rows:
                return rows, beside
            empty = (rows, beside)
    # Any other name, such as "items", "orders" or "response", counts when the rest of the object only describes the answer.
    # An order with its lines also holds a list, but it is one record.
    if empty[0] is None and len(others) == 1:
        inside = source[others[0]]
        if isinstance(inside, list) and all(isinstance(row, dict) for row in inside):
            return inside, told
        if isinstance(inside, dict) and depth < 5:
            rows, inner = _record_list(inside, depth + 1)
            return rows, told + inner
    return empty


def _is_plain_record(payload: dict[str, Any]) -> bool:
    """One object with values only. Anything nested can be records in a layout that is not known here."""
    simple = all(not isinstance(item, dict) and not (isinstance(item, list) and any(isinstance(part, (dict, list)) for part in item)) for item in payload.values())
    return simple and any(_plain_key(key) not in _WRAPPER_KEYS | {"detail", "details", "title", "description", "instance", "reason", "fault", "d", "data", "results", "value", "embedded"} for key in payload)


_HARMLESS_QUESTIONS = {"$format", "format", "api-version", "$select", "fields", "$orderby", "sort", "order", "lang", "$expand", "$count"}
_PAGE_SIZE_QUESTIONS = {"limit", "per_page", "perpage", "page_size", "pagesize", "size", "$maxpagesize"}
_OF_ONE_PAGE = {"count", "numberofelements", "to"}  # These can count one page or everything.


def _asked_for(address: str) -> set[str]:
    """What the address asks for that can leave records out. "?$top=5" gives five, and no word about the rest."""
    from urllib.parse import parse_qsl, urlsplit

    return {name.lower() for name, _ in parse_qsl(urlsplit(str(address or "")).query, keep_blank_values=True)} - _HARMLESS_QUESTIONS


@dataclass(frozen=True)
class _Answer:
    rows: list[Any]
    beside: list[str]  # Fields of the answer that stand beside the records and are not in them.
    marks: dict[str, Any]
    listed: bool = True  # False when the answer is itself one record.
    odata: bool = False
    plain: bool = False
    next_named: bool = False
    next_address: str = ""
    last_address: str = ""
    place: tuple[str, ...] = ()  # Where in the answer the list of records is.


def _path_to(source: Any, rows: Any, depth: int = 0) -> tuple[str, ...]:
    for key, item in source.items():
        if item is rows:
            return (str(key),)
        if isinstance(item, dict) and depth < 6 and (inner := _path_to(item, rows, depth + 1)):
            return (str(key), *inner)
    return ()


def _joined(address: str, link: str) -> str:
    """The full address of a link in an answer. Empty when it is not a usable one."""
    from urllib.parse import urljoin

    try:
        return urljoin(address, link).partition("#")[0]
    except ValueError:
        return ""


def _next_addresses(value: Any, depth: int = 0) -> list[str]:
    """The addresses that an answer names as its next page. A page token is not an address: each service uses it differently."""
    found: list[str] = []
    for key, item in value.items():
        name = _plain_key(key)
        name = name if name.startswith("odata") else _plain_key(str(key).rpartition(".")[2])
        if name in {"odatanextlink", "next", "nextpage", "nextpageurl", "nexturl", "nextlink", "nextrecordsurl"}:
            item = item.get("href") if isinstance(item, dict) else item
            if isinstance(item, str) and (name == "odatanextlink" or re.match(r"https?://|[/?]", item, re.I)):
                found.append(item)
        elif isinstance(item, dict) and depth < 5:
            found += _next_addresses(item, depth + 1)
        elif isinstance(item, list) and "link" in name:
            found += [part["href"] for part in item if isinstance(part, dict) and isinstance(part.get("href"), str)
                      and re.search(r"\bnext\b", f"{part.get('rel')} {part.get('relation')}", re.I)]
    return found


def _read_answer(payload: Any, link_header: str = "", address: str = "") -> _Answer:
    """The records in one JSON answer, and what it says about further ones."""
    header = str(link_header or "")[:8000]
    linked = bool(re.search(r"rel\s*=\s*[\"']?[^\"';,]*\bnext\b", header, re.I))
    links, ends = ([match[1] for match in re.finditer(r"<([^<>]*)>([^<]*)", header) if re.search(rf"\brel\s*=\s*(?:\"[^\"]*\b{word}\b[^\"]*\"|'?{word}\b)", match[2], re.I)]
                   for word in ("next", "last"))
    if isinstance(payload, list):
        rows, beside, marks, listed, odata, plain, place = payload, [], _page_marks({}), True, False, False, ()
    elif isinstance(payload, dict):
        found, beside = _record_list(payload)
        described = all(_plain_key(key) in _WRAPPER_KEYS for key in payload)  # {"machine": "M1", "errors": 3} is a record.
        if payload and not found and (found is not None or described) and any(payload.get(key) for key in ("error", "errors", "Error")):
            raise ValueError("The endpoint answered with an error message instead of records.")
        marks, listed = _page_marks(payload), found is not None or not payload
        rows, beside = ([] if found is None else found, beside) if listed else ([payload], [])
        place = _path_to(payload, rows)
        ends += _last_addresses(payload) if listed else []
        odata = listed and "value" in payload and any(str(key).startswith(("@odata.", "odata.")) for key in payload)
        plain = not listed and _is_plain_record(payload)
    else:
        raise ValueError("Response body is not JSON object/array data.")
    links = links or (_next_addresses(payload) if listed and isinstance(payload, dict) else [])
    marks["unclear"] |= len(str(link_header or "")) > len(header)
    following = {_joined(address, link) for link in links}
    return _Answer(rows, beside, marks, listed, odata, plain, linked or (listed and marks["next"]), following.pop() if len(following) == 1 else "",
                   _joined(address, ends[0]) if ends else "", place)


def _last_addresses(value: Any, depth: int = 0) -> list[str]:
    found: list[str] = []
    for key, item in value.items():
        name = _plain_key(key)
        if name in {"last", "lastpageurl", "lasturl", "lastpage"}:
            item = item.get("href") if isinstance(item, dict) else item
            found += [item] if isinstance(item, str) and item else []
        elif isinstance(item, dict) and depth < 5:
            found += _last_addresses(item, depth + 1)
        elif isinstance(item, list) and "link" in name:
            found += [part["href"] for part in item if isinstance(part, dict) and isinstance(part.get("href"), str) and str(part.get("rel")).lower() == "last"]
    return found


def _plain_address(address: str) -> str:
    from urllib.parse import unquote

    return unquote(address)  # "page[number]" and "page%5Bnumber%5D" are the same.


def _pages_follow(answers: list[_Answer]) -> bool:
    """Whether page numbers and offsets, where the source states them, leave no gap between the pages that were read."""
    for before, after in zip(answers, answers[1:]):
        earlier, later = dict(before.marks["places"]), dict(after.marks["places"])
        for name in earlier.keys() & later.keys():
            step = 1 if "page" in name else len(before.rows)
            if later[name] - earlier[name] != step:
                return False
    return True


def _is_whole(answers: list[_Answer], address: str, received: int, read: set[str]) -> bool | None:
    """Whether the pages that were read hold every record: yes, no, or None when the source does not say."""
    first, last, several = answers[0], answers[-1], len(answers) > 1
    totals = [(name, total, len(answer.rows)) for answer in answers for name, total in answer.marks["totals"]]
    asked = _asked_for(address)
    if not first.listed:
        # One record. Records inside it, or a stated total, can mean a layout that is not known here.
        return True if not first.next_named and not asked and not totals and first.plain else None
    pages = {number for answer in answers for number in answer.marks["pages"]}
    if last.next_named or first.marks["before"] or any(number > len(answers) for number in pages):
        return False
    if any(total > received for name, total, _ in totals):
        return False
    if first.marks["more"] and not several:
        return False
    # A plain "count" can be the size of one page. OData version 4 must send a link when more rows follow, and a source that
    # linked its pages stops doing so at the last one. A list alone proves nothing: many services cut it without a word.
    counted = any(name not in _OF_ONE_PAGE and total == received for name, total, _ in totals)
    counts = [total for name, total, rows in totals if name == "count" and total > rows]
    counted |= several and len(counts) == len(answers) and set(counts) == {received}  # Larger than each page, so it counts them all.
    denied = any(name not in _OF_ONE_PAGE and total != received for name, total, _ in totals if several) or any(
        name == "numberofelements" and total != rows for name, total, rows in totals)
    unclear = any(answer.marks["unclear"] for answer in answers) or (first.marks["apart"] and not several) or first.marks["second"]
    if several and (not _pages_follow(answers) or any(answer.last_address and _plain_address(answer.last_address) not in {_plain_address(one) for one in read} for answer in answers)):
        return None  # A page between them, or the page that the source calls its last, was not read.
    if asked and not (several and counted and asked <= _PAGE_SIZE_QUESTIONS):
        return None
    return True if (last.marks["end"] or counted or last.odata or several) and not denied and not unclear else None


MAX_PAGES = 50
MAX_READ_SECONDS = 60.0
MAX_READ_BYTES = 25 * 1024 * 1024
MAX_READ_VALUES = 1_500_000  # Small JSON values need over twenty times the memory of their text.
MAX_TABLE_CELLS = 5_000_000
_TRY_AGAIN = {429, 502, 503, 504}
_wait = time.sleep


def _get_page(address: str, token: str, timeout: float, until: float) -> Any:
    """One page. A read changes nothing at the source, so a passing failure is tried again, at most twice."""
    for attempt in range(3):
        left = until - time.monotonic()
        if left <= 0:
            raise ValueError(f"the time limit of {MAX_READ_SECONDS:.0f} seconds was reached.")
        pause = 0.5 * 2 ** attempt + random.random() / 2  # Not all customers at the same moment.
        try:
            response = connector_guard.guarded_get(address, token=token, timeout=min(timeout, max(1.0, left)))
        except connector_guard.CONNECTION_ERRORS:
            if attempt == 2 or time.monotonic() + pause >= until:
                raise
        else:
            asked = str(getattr(response, "retry_after", "") or "")
            pause = max(pause, float(asked)) if re.fullmatch(r"[0-9]{1,6}", asked) else pause
            if response.status not in _TRY_AGAIN or attempt == 2 or pause > 10 or time.monotonic() + pause >= until:
                return response
        _wait(pause)
    raise AssertionError("not reached")


def _count_values(body: bytes) -> int:
    return sum(body.count(mark) for mark in (b",", b"[", b"{"))


def _without_texts(body: bytes) -> bytes:
    """The JSON without its texts. One pass, whatever the answer holds: a search with a pattern can take hours on a text that never ends."""
    marks = np.frombuffer(body.replace(rb"\\", b"").replace(rb'\"', b""), dtype=np.uint8)
    inside = np.logical_xor.accumulate(marks == ord('"'))
    return marks[~inside].tobytes()


def _read_pages(address: str, token: str, limit: int, timeout: float) -> tuple[list[_Answer], str, bool, set[str]]:
    """The answer of a source and the pages after it, why the reading stopped early, and whether the source called an answer a part.

    A page is followed only on the same server and port: the key of the customer is for that server.
    """
    until = time.monotonic() + max(MAX_READ_SECONDS, float(timeout))
    home = connector_guard.parse_https_url(address)[:2]
    answers: list[_Answer] = []
    seen: set[str] = set()
    contents: set[str] = set()
    current, received, size, values, part = address, 0, 0, 0, False
    while True:
        try:
            response = _get_page(current, token, timeout, until)
            if not 200 <= response.status < 300:
                raise ValueError(f"The endpoint returned HTTP {response.status}.")
            body = getattr(response, "body", b"")
            more = _count_values(body)
            if values + more > MAX_READ_VALUES:
                more = _count_values(_without_texts(body))  # Commas inside texts are no values.
            values += more
            if values > MAX_READ_VALUES:
                raise ValueError("the answer holds too many values. Ask the source for fewer records or fields.")
            answer = _read_answer(response.json(), getattr(response, "link", ""), current)
            if answers and (not answer.listed or answer.place != answers[0].place):
                raise ValueError("it has another layout.")
        except (ValueError, RecursionError, *connector_guard.CONNECTION_ERRORS) as exc:
            if not answers:
                raise
            reason = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, (json.JSONDecodeError, UnicodeError)) else "the endpoint could not be read."
            return answers, f"Page {len(answers) + 1} could not be read: {reason[:1].lower()}{reason[1:200]}", part, seen
        content = hashlib.sha256(_json(answer.rows).encode("utf-8", "replace")).hexdigest()
        if answers and answer.rows and content in contents:
            return answers, "The next page was the same as one before.", part, seen
        contents.add(content)
        seen.add(current)
        answers.append(answer)
        received, size, part = received + len(answer.rows), size + len(getattr(response, "body", b"")), part or response.status == 206
        if not answer.next_address or received >= limit:
            return answers, "The sample limit was reached." if answer.next_address and received == limit else "", part, seen
        current = answer.next_address
        try:
            if connector_guard.parse_https_url(current)[:2] != home:
                raise connector_guard.ConnectorBlocked("another server")
        except connector_guard.ConnectorBlocked:
            return answers, "The next page is at another address, so it was not followed.", part, seen
        if current in seen:
            return answers, "The next page was the same as one before.", part, seen
        if len(answers) >= MAX_PAGES:
            return answers, f"At most {MAX_PAGES} pages are read.", part, seen
        if size >= MAX_READ_BYTES:
            return answers, f"At most {MAX_READ_BYTES // 1024 // 1024} MB are read.", part, seen


def _field_names(row: dict[str, Any], before: str = "", depth: int = 0) -> Iterator[str]:
    """The columns that pandas makes of a record: one for each value, also inside other objects."""
    for key, item in row.items():
        if isinstance(item, dict) and item and depth < 100:
            yield from _field_names(item, f"{before}{key}.", depth + 1)
        else:
            yield f"{before}{key}"


def _on_two_pages(answers: list[_Answer]) -> int:
    """How many records of a page were already on a page before it."""
    before: set[int] = set()
    found = 0
    for answer in answers:
        keys = [hash(_json(row)) for row in answer.rows]
        found += sum(1 for key in keys if key in before)
        before.update(keys)
    return found


def _read_records(address: str, token: str, limit: int, timeout: float) -> tuple[pd.DataFrame, str, bool]:
    """The records of a REST source up to ``limit``, what to tell about them, and whether they are all of its records."""
    answers, stopped, part, read = _read_pages(address, token, limit, timeout)
    rows = [row if isinstance(row, dict) else {"value": row} for answer in answers for row in answer.rows]
    whole = _is_whole(answers, address, len(rows), read)
    if part and whole:
        whole = None  # The server calls its own answer a part.
    fields: set[str] = set()
    for row in rows[:limit]:
        fields.update(_field_names(row))
        if len(fields) * min(limit, len(rows)) > MAX_TABLE_CELLS:
            raise ValueError("The records have too many different fields for one table. Lower the sample limit, or ask the source for fewer fields.")
    frame = pd.json_normalize(rows[:limit])
    detail = f"Fetched {len(frame):,} record(s) from the REST endpoint" + (f", from {len(answers)} pages." if len(answers) > 1 else ".")
    if len(rows) > limit:
        detail += f" The answer held {len(rows):,}; the rest was left out because of the sample limit."
    if whole is False:
        detail += " The source has more pages. Only the first " + (f"{len(answers)} pages were read." if len(answers) > 1 else "page was read.")
    elif whole is None:
        detail += " The source does not say whether these are all its records."
    detail += f" {stopped}" if stopped else ""
    stated = [total for name, total in answers[-1].marks["totals"] if name not in _OF_ONE_PAGE]
    if answers[0].listed and stated and stated[-1] != len(rows):
        detail += f" The source states {stated[-1]:,} records in all, and {len(rows):,} were received."
    twice = _on_two_pages(answers) if len(answers) > 1 else 0
    if twice:
        whole = None
        detail += f" {twice:,} record(s) stand on more than one page in the same form. They were kept. If the data changed while it was read, others can be missing."
    beside = list(dict.fromkeys(name for answer in answers for name in answer.beside))
    if beside:
        detail += f" These fields of the answer are not in the table: {', '.join(beside[:8])}{' and more' if len(beside) > 8 else ''}."
    return frame, detail, len(rows) <= limit and whole is True and not stopped


_DRIVER_ERRORS = (
    (r"statement timeout", "The query took too long. Read fewer rows or ask for a smaller table."),
    (r"canceling statement", "The query was stopped on the server."),
    (r"too many (?:connections|clients)", "The server has no free connection. Try again later."),
    (r"out of memory", "The server ran out of memory for this query."),
    (r"(?:function|operator) .*does not exist", "The query uses a function, or compares two kinds of values, that the server does not know."),
    (r"translate host name|name or service not known|nodename nor servname|getaddrinfo|name resolution|resolve (?:the )?host", "The name of the server was not found."),
    (r"password authentication|authentication failed|not authori[sz]ed|bad user ?name|access denied|login failed|no password supplied|role .* does not exist|no pg_hba\.conf entry"
     r"|not permitted to log ?in|tenant or user not found|BadUserAccessDenied|BadIdentityToken",
     "The server refused the user name or the password."),
    (r"database .* does not exist", "The server has no database of that name."),
    (r"certificate|ssl|tls", "The secure connection failed. Check the certificate settings of the server."),
    (r"timed? ?out|connection refused|unreachable|no route", "The server did not answer. Check the address, the port and the firewall."),
    (r"permission denied", "The user of this connection may not read this table."),
    (r"syntax error", "The server did not understand the query. Check how it is written."),
)


def _error_text(exc: Exception) -> str:
    """What went wrong, in fixed words. The text of a driver can repeat a part of the address, with the password in it."""
    text = str(exc)[:2000]
    missing = re.search(r"\b(column|relation|table|schema) (?:\"([^\"@:/]{1,60})\"|([^\W\d][\w.]{0,60})) does not exist", text)
    if missing:
        return f"{type(exc).__name__}: There is no {'table' if missing[1] == 'relation' else missing[1]} \"{missing[2] or missing[3]}\"."
    return f"{type(exc).__name__}: " + next(
        (words for pattern, words in _DRIVER_ERRORS if re.search(pattern, text, re.I)), "No more is shown, because the error text can hold a part of the address.")


def fetch_connector_sample(
    username: str,
    connector_id: str,
    protocol: str,
    endpoint: str,
    secret_ref: str = "",
    query: str = "",
    workspace: str = "default",
    limit: int = 1000,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Read a bounded sample from supported REST/SQL connectors and persist it with lineage."""
    limit = max(1, min(10000, int(limit)))
    started = datetime.now(timezone.utc)
    proto = str(protocol or "").strip().upper()
    frame = pd.DataFrame()
    detail = ""
    status = "Configuration Error"
    complete = False
    if proto in {"REST", "ODATA", "HTTPS"}:
        try:
            frame, detail, complete = _read_records(endpoint, _connector_secret(username, proto, endpoint, secret_ref), limit, timeout)
            status = "Healthy"
        except Exception as exc:
            detail = str(exc)[:300] if isinstance(exc, ValueError) else f"The endpoint could not be read ({type(exc).__name__})."
            status = "Offline" if isinstance(exc, connector_guard.CONNECTION_ERRORS) else "Read Error"
    elif proto in {"SQL", "JDBC"}:
        if not _safe_read_sql_query(query):
            detail = "Only a single read-only SELECT/WITH query is allowed for connector samples."
        else:
            bounded_query = "SELECT * FROM (" + str(query).strip().rstrip(";") + f") AS shoir_sample LIMIT {limit + 1}"
            try:
                conn = connector_guard.connect_postgres_read_only(endpoint, timeout=timeout)
                try:
                    with conn.cursor() as cur:
                        cur.execute(bounded_query)
                        frame = pd.DataFrame(cur.fetchall(), columns=[item[0] for item in cur.description])
                finally:
                    conn.close()
                status = "Healthy"
                complete = len(frame) <= limit
                frame = frame.head(limit)
                detail = f"Fetched {len(frame):,} record(s) from the SQL source."
                if not complete:
                    detail += " The source has more rows. They were left out because of the sample limit."
            except Exception as exc:
                detail = _error_text(exc)
                status = "Read Error"
    else:
        detail = "Sample reads are currently supported for REST/ODATA/HTTPS and SQL/JDBC adapters."
    finished = datetime.now(timezone.utc)
    mapping = infer_canonical_schema(frame)
    artifact_id = ""
    if status == "Healthy" and not frame.empty:
        artifact_id = persist_dataframe_artifact(username, "Industrial Connectivity Hub", "connector_sample_"+connector_id, frame, workspace, limit, once=True)
        layout = {"connector_id":connector_id, "mapping":mapping, "columns":[str(x) for x in frame.columns], "artifact_id":artifact_id, "complete":complete}
        record_artifact(username, "connector_schema_mapping", connector_id, layout, workspace, _content_id(username, workspace, "mapping", layout), True)
    _record_connector_run(username, connector_id, "sample_read", status, (finished-started).total_seconds()*1000.0, detail, len(frame), started, finished, workspace)
    return {
        "status": status,
        "detail": detail,
        "records": int(len(frame)),
        "complete": complete,
        "artifact_id": artifact_id,
        "schema_mapping": mapping,
        "frame": frame,
    }

def schedule_connector_sync(
    username: str,
    connector_id: str,
    interval_minutes: int,
    workspace: str = "default",
    enabled: bool = True,
) -> str:
    """Persist connector synchronization cadence; execution is handled by the job backend."""
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    known = connector_health_frame(username, workspace)
    if enabled and not known.empty and not all(
            map(connector_address_is_whole, known.loc[known["connector_id"].astype(str) == str(connector_id), "endpoint"].astype(str))):
        raise ValueError("This connection cannot run on a schedule. " + ADDRESS_NOT_USABLE)
    schedule_id = "CSCH-" + uuid.uuid4().hex[:12].upper()
    interval = max(1, int(interval_minutes))
    now = datetime.now(timezone.utc)
    next_run = now + pd.Timedelta(minutes=interval) if enabled else None
    values = (
        schedule_id, wid, connector_id, interval, bool(enabled),
        next_run.isoformat() if next_run is not None else None,
        None, "Scheduled" if enabled else "Disabled", now_iso(),
    )
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.connector_schedules
                    (schedule_id,workspace_id,connector_id,interval_minutes,enabled,next_run_at,last_run_at,last_status,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    values,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_connector_schedules
                (schedule_id,workspace_id,connector_id,interval_minutes,enabled,next_run_at,last_run_at,last_status,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                values,
            )
            conn.commit()
    return schedule_id


def connector_schedule_frame(username: str, workspace: str = "default") -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.connector_schedules" if _remote() else "shoir_ent_connector_schedules"
    sql = "SELECT * FROM " + table + " WHERE workspace_id=" + ("%s" if _remote() else "?") + " ORDER BY next_run_at ASC"
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid])


def _update_connector_schedule_after_run(
    schedule_id: str,
    username: str,
    status: str,
    workspace: str = "default",
    interval_minutes: int = 60,
) -> None:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    next_run = (datetime.now(timezone.utc) + pd.Timedelta(minutes=max(1, int(interval_minutes)))).isoformat()
    table = "shoir_internal.connector_schedules" if _remote() else "shoir_ent_connector_schedules"
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""UPDATE {table}
                    SET last_run_at=%s,last_status=%s,next_run_at=CASE WHEN enabled THEN %s::timestamptz ELSE NULL END,updated_at=%s
                    WHERE schedule_id=%s AND workspace_id=%s""",
                    (now_iso(), str(status)[:120], next_run, now_iso(), schedule_id, wid),
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """UPDATE shoir_ent_connector_schedules
                SET last_run_at=?,last_status=?,next_run_at=?,updated_at=?
                WHERE schedule_id=? AND workspace_id=?""",
                (now_iso(), str(status)[:120], next_run, now_iso(), schedule_id, wid),
            )
            conn.commit()


def _minutes_until_next_check(username: str, connector_id: str, workspace: str, interval: int) -> int:
    """The planned interval, or for a source that keeps failing the time it has failed so far, at most a day.

    Only checks of the connection count. A sample can also fail because of its own query.
    Each wait doubles the time of failure, so a broken source is asked less and less often. One good answer ends this.
    """
    runs = connector_run_frame(username, workspace, 1000, connector_id, "test")
    times = pd.to_datetime(runs["started_at"], errors="coerce", utc=True) if len(runs) else pd.Series(dtype="datetime64[ns, UTC]")
    good = times[runs["status"].astype(str).eq("Healthy")] if len(runs) else times
    failing = times[times > good.max()] if good.notna().any() else times
    if not failing.notna().any():
        return interval
    failed_for = (datetime.now(timezone.utc) - failing.min()).total_seconds() / 60
    return max(interval, int(min(failed_for, 24 * 60)))


def run_due_connector_syncs(
    username: str,
    workspace: str = "default",
    max_attempts: int = 3,
    require_approval: bool = True,
) -> pd.DataFrame:
    """Check the connectors that are due. No secret is stored.

    Only a failure that can pass by itself is tried again, after a pause. A refused password or address is not: repeated
    sign-ins can lock the account at the source.
    """
    if require_approval:
        enforce_action_gate(username, "connector_sync", workspace, require_approval=True)
    schedules = connector_schedule_frame(username, workspace)
    if schedules.empty:
        return pd.DataFrame(columns=["Schedule ID","Connector ID","Status","Attempts","Detail"])
    now = datetime.now(timezone.utc)
    due = schedules[
        schedules["enabled"].astype(bool)
        & pd.to_datetime(schedules["next_run_at"], errors="coerce", utc=True).le(now)
    ].copy()
    results = []
    for _, row in due.iterrows():
        connector_id = str(row["connector_id"])
        health = connector_health_frame(username, workspace)
        connector = health[health["connector_id"].astype(str).eq(connector_id)] if "connector_id" in health.columns else pd.DataFrame()
        if connector.empty:
            results.append({"Schedule ID":row["schedule_id"],"Connector ID":connector_id,"Status":"Review","Attempts":0,"Detail":"Connector health record not found."})
            continue
        record = connector.iloc[0]
        attempts = 0
        status = "Offline"
        detail = "No attempt completed."
        for attempt in range(1, max(1, int(max_attempts)) + 1):
            attempts = attempt
            result = test_connector_profile(
                username,
                str(record.get("name","Connector")),
                str(record.get("system_type","REST")),
                str(record.get("protocol","REST")),
                str(record.get("endpoint","")),
                str(record.get("secret_ref","")),
                workspace,
                8.0,
            )
            status = str(result.get("status","Review"))
            detail = str(result.get("detail",""))
            if status != "Offline" and detail not in {"HTTP 500", "HTTP 502", "HTTP 503", "HTTP 504"}:
                break
            if attempt < max(1, int(max_attempts)):
                _wait(0.5 * 2 ** (attempt - 1) + random.random() / 2)
        interval = int(row.get("interval_minutes", 60) or 60)
        wait = interval if status == "Healthy" else _minutes_until_next_check(username, connector_id, workspace, interval)
        if wait > interval:
            detail += f" The source keeps failing, so its check is due again after {wait} minutes in place of {interval}."
        _update_connector_schedule_after_run(str(row["schedule_id"]), username, status, workspace, wait)
        record_canonical_event(
            username, "connector_sync",
            {"schedule_id":str(row["schedule_id"]),"connector_id":connector_id,"status":status,"attempts":attempts,"detail":detail[:300]},
            workspace=workspace,
        )
        results.append({"Schedule ID":row["schedule_id"],"Connector ID":connector_id,"Status":status,"Attempts":attempts,"Detail":detail})
    return pd.DataFrame(results, columns=["Schedule ID","Connector ID","Status","Attempts","Detail"])


def create_job_record(username: str, module: str, job_type: str, payload: Mapping[str, Any], workspace: str = "default") -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    jid = "JOB-" + uuid.uuid4().hex[:12].upper()
    stamp = now_iso()
    params = (jid, wid, str(module), str(job_type), "Queued", 0.0, "Queued", _json(payload), None, 0, False, False, stamp, None, None, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.jobs
                    (job_id,workspace_id,module,job_type,status,progress,message,payload_json,result_json,attempts,
                     cancel_requested,pause_requested,created_at,started_at,finished_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    params,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_jobs
                (job_id,workspace_id,module,job_type,status,progress,message,payload_json,result_json,attempts,
                 cancel_requested,pause_requested,created_at,started_at,finished_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                params,
            )
            conn.commit()
    return jid


def update_job_record(username: str, job_id: str, status: Optional[str] = None, progress: Optional[float] = None, message: Optional[str] = None, result: Any = None, workspace: str = "default") -> None:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    fields: list[str] = []
    values: list[Any] = []
    if status is not None:
        fields.append("status=" + ("%s" if _remote() else "?")); values.append(status)
    if progress is not None:
        fields.append("progress=" + ("%s" if _remote() else "?")); values.append(float(max(0, min(100, progress))))
    if message is not None:
        fields.append("message=" + ("%s" if _remote() else "?")); values.append(message)
    if result is not None:
        fields.append("result_json=" + ("%s" if _remote() else "?")); values.append(_json(result))
    if status == "Running":
        fields.append("started_at=COALESCE(started_at," + ("%s" if _remote() else "?") + ")"); values.append(now_iso())
    if status in {"Completed", "Failed", "Cancelled"}:
        fields.append("finished_at=" + ("%s" if _remote() else "?")); values.append(now_iso())
    fields.append("updated_at=" + ("%s" if _remote() else "?")); values.append(now_iso())
    if not fields:
        return
    values.extend([job_id, wid])
    table = "shoir_internal.jobs" if _remote() else "shoir_ent_jobs"
    where = "job_id=" + ("%s" if _remote() else "?") + " AND workspace_id=" + ("%s" if _remote() else "?")
    sql = "UPDATE " + table + " SET " + ",".join(fields) + " WHERE " + where
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        if _remote():
            with conn.cursor() as cur:
                cur.execute(sql, values)
            conn.commit()
        else:
            conn.execute(sql, values)
            conn.commit()


def _serialize_job_result(result: Any) -> Any:
    if isinstance(result, pd.DataFrame):
        return {"__type__": "dataframe", "value": result.to_json(orient="split", date_format="iso")}
    if isinstance(result, pd.Series):
        return {"__type__": "series", "value": result.to_json(date_format="iso")}
    return result


def _run_job_worker(username: str, job_id: str, task: Callable[[], Any], workspace: str) -> None:
    try:
        update_job_record(username, job_id, status="Running", progress=5, message="Worker started.", workspace=workspace)
        with _FUTURES_LOCK:
            future = _FUTURES.get(job_id)
        result = task()
        # A worker can still be completed deterministically even when cancel was
        # requested too late to interrupt a domain solver. We preserve the fact in
        # the message and expose a Cancelled state only before execution starts.
        update_job_record(
            username, job_id, status="Completed", progress=100,
            message="Worker completed." if result is not None else "Worker completed with no result.",
            result=_serialize_job_result(result), workspace=workspace
        )
    except Exception as exc:
        update_job_record(username, job_id, status="Failed", progress=100, message=type(exc).__name__ + ": " + str(exc)[:500], workspace=workspace)


def submit_background_job(username: str, module: str, job_type: str, payload: Mapping[str, Any], task: Callable[[], Any], workspace: str = "default") -> str:
    jid = create_job_record(username, module, job_type, payload, workspace)
    with _FUTURES_LOCK:
        _FUTURES[jid] = _EXECUTOR.submit(keep_account(_run_job_worker), username, jid, task, workspace)
    return jid


def request_job_action(username: str, job_id: str, action: str, workspace: str = "default") -> bool:
    action = str(action).strip().lower()
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.jobs" if _remote() else "shoir_ent_jobs"
    if action not in {"cancel", "pause", "resume", "retry"}:
        return False
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        where = "job_id=" + ("%s" if _remote() else "?") + " AND workspace_id=" + ("%s" if _remote() else "?")
        if action in {"cancel", "pause"}:
            sets = "cancel_requested=" + ("%s" if _remote() else "?") + ",pause_requested=" + ("%s" if _remote() else "?") + ",updated_at=" + ("CURRENT_TIMESTAMP" if _remote() else "?")
            vals = [action == "cancel", action == "pause", job_id, wid]
            if not _remote():
                vals[2] = job_id
                vals[3] = wid
                vals[2:] = [job_id, wid]
            sql = "UPDATE " + table + " SET " + sets + " WHERE " + where
            if _remote():
                with conn.cursor() as cur: cur.execute(sql, vals)
                conn.commit()
            else:
                conn.execute(sql, [int(vals[0]), int(vals[1]), job_id, wid] if "CURRENT_TIMESTAMP" not in sql else [int(vals[0]), int(vals[1]), job_id, wid])
                conn.commit()
            return True
        if action == "resume":
            sql = "UPDATE " + table + " SET pause_requested=" + ("false" if _remote() else "0") + ",status=" + ("%s" if _remote() else "?") + ",updated_at=" + ("CURRENT_TIMESTAMP" if _remote() else "?") + " WHERE " + where
            vals = ["Running", job_id, wid] if _remote() else ["Running", now_iso(), job_id, wid]
            if _remote():
                with conn.cursor() as cur: cur.execute(sql, vals)
                conn.commit()
            else:
                conn.execute(sql, vals)
                conn.commit()
            return True
        if action == "retry":
            sql = "UPDATE " + table + " SET status=" + ("%s" if _remote() else "?") + ",progress=0,message=" + ("%s" if _remote() else "?") + ",attempts=attempts+1,cancel_requested=" + ("false" if _remote() else "0") + ",pause_requested=" + ("false" if _remote() else "0") + ",updated_at=" + ("CURRENT_TIMESTAMP" if _remote() else "?") + " WHERE " + where
            vals = ["Queued", "Retry requested", job_id, wid] if _remote() else ["Queued", "Retry requested", now_iso(), job_id, wid]
            if _remote():
                with conn.cursor() as cur: cur.execute(sql, vals)
                conn.commit()
            else:
                conn.execute(sql, vals)
                conn.commit()
            return True
    return False


def list_jobs(username: str, workspace: str = "default", limit: int = 200) -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.jobs" if _remote() else "shoir_ent_jobs"
    sql = "SELECT * FROM " + table + (" WHERE workspace_id=%s" if _remote() else " WHERE workspace_id=?") + " ORDER BY updated_at DESC LIMIT " + str(max(1, min(1000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid])


def add_collaboration_item(
    username: str,
    item_type: str,
    body: str,
    subject: str = "",
    assignee: str = "",
    reviewer: str = "",
    status: str = "Open",
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    iid = "COL-" + uuid.uuid4().hex[:12].upper()
    stamp = now_iso()
    params = (iid, wid, item_type, subject, body, username, assignee, reviewer, status, stamp, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.collaboration
                    (item_id,workspace_id,item_type,subject,body,actor,assignee,reviewer,status,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", params)
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_collaboration
                (item_id,workspace_id,item_type,subject,body,actor,assignee,reviewer,status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""", params)
            conn.commit()
    return iid


def collaboration_frame(username: str, workspace: str = "default") -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.collaboration" if _remote() else "shoir_ent_collaboration"
    sql = "SELECT * FROM " + table + (" WHERE workspace_id=%s" if _remote() else " WHERE workspace_id=?") + " ORDER BY updated_at DESC"
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid])


def inspect_upload(filename: str, data: bytes, content_type: str = "") -> dict[str, Any]:
    """Static security scan for uploaded artifacts; never stores the raw bytes."""
    name = os.path.basename(str(filename or "")).strip()
    lower = name.lower()
    ext = os.path.splitext(lower)[1]
    reasons: list[str] = []
    if not name or name in {".", ".."}:
        reasons.append("Missing filename.")
    if any(token in str(filename) for token in ("\\x00", ".." + os.sep, "..\\", "../")):
        reasons.append("Path traversal characters detected.")
    if len(data) > MAX_UPLOAD_BYTES:
        reasons.append("File exceeds the 50 MB upload limit.")
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        reasons.append("File type is not allowed.")
    if any(part.startswith(".") and len(part) > 1 for part in name.split(".")[:-1]):
        reasons.append("Suspicious multi-extension filename.")
    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        reasons.append("PDF signature is invalid.")
    if ext in {".xlsx", ".xlsm", ".docx", ".pptx"}:
        try:
            with SafeZipFile(io.BytesIO(data)) as zf:
                for item in zf.infolist():
                    member = item.filename.replace("\\", "/")
                    if member.startswith("/") or "../" in member.split("/"):
                        reasons.append("Archive contains unsafe member path.")
                        break
        except UnsafeArchive as exc:
            reasons.append(str(exc))
        except zipfile.BadZipFile:
            reasons.append("Office container is not a valid ZIP package.")
    safe = not reasons
    return {
        "safe": safe,
        "filename": name,
        "content_type": content_type,
        "bytes": int(len(data)),
        "sha256": hashlib.sha256(data).hexdigest(),
        "reasons": reasons,
    }


def upsert_security_policy(
    username: str,
    require_mfa: bool,
    oidc_provider: str = "",
    oidc_enabled: bool = False,
    retention_days: int = 365,
    workspace: str = "default",
) -> None:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    stamp = now_iso()
    vals = (wid, require_mfa, oidc_provider or None, oidc_enabled, int(max(1, retention_days)), username, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.security
                    (workspace_id,require_mfa,oidc_provider,oidc_enabled,retention_days,updated_by,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(workspace_id) DO UPDATE SET
                    require_mfa=EXCLUDED.require_mfa,oidc_provider=EXCLUDED.oidc_provider,
                    oidc_enabled=EXCLUDED.oidc_enabled,retention_days=EXCLUDED.retention_days,
                    updated_by=EXCLUDED.updated_by,updated_at=EXCLUDED.updated_at""",
                    vals,
                )
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_security
                (workspace_id,require_mfa,oidc_provider,oidc_enabled,retention_days,updated_by,updated_at)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(workspace_id) DO UPDATE SET
                require_mfa=excluded.require_mfa,oidc_provider=excluded.oidc_provider,
                oidc_enabled=excluded.oidc_enabled,retention_days=excluded.retention_days,
                updated_by=excluded.updated_by,updated_at=excluded.updated_at""",
                vals,
            )
            conn.commit()


def security_access_check(username: str, action: str, workspace: str = "default", require_approval: bool = False) -> dict[str, Any]:
    """Return a fail-closed authorization decision for the authenticated account.

    Subscription tier and account role are different concepts. The application
    stores the signed-in account role in user_role; a missing role must never
    be promoted to Owner as a convenience fallback.
    """
    requested_user = str(username or "").strip()
    requested_action = re.sub(r"[^a-z0-9]+", "_", str(action or "").strip().casefold()).strip("_")
    workspace_id = workspace_key(requested_user, workspace)

    reasons: list[str] = []
    role = ""
    mfa_verified = False
    approved = False
    authenticated = False
    session_user = ""

    try:
        state = st.session_state
        session_user = str(state.get("current_user") or "").strip()
        authenticated = bool(state.get("authenticated"))
        # user_role is the account role written by the authoritative login flow.
        # Do not let a secondary/stale role field override it.
        # The login flow writes the canonical account role to user_role.
        # Legacy/secondary role fields are not authoritative and cannot be
        # used to grant privileges when the canonical value is missing.
        role = str(state.get("user_role") or "").strip()
        mfa_verified = bool(
            state.get("mfa_verified")
            or state.get("auth_mfa_verified")
            or state.get("mfa_challenge_verified")
        )
        approved = bool(state.get("decision_approved") or state.get("current_action_approved"))
    except Exception:
        reasons.append("The authenticated session state is unavailable.")

    if not authenticated:
        reasons.append("An authenticated session is required.")
    if not session_user:
        reasons.append("No signed-in account identity is available.")
    elif session_user.casefold() != requested_user.casefold():
        reasons.append("The requested account does not match the signed-in account.")
    if not role:
        reasons.append("No active account role is available.")

    # Fail closed if the workspace policy cannot be loaded. Otherwise a
    # database outage could accidentally disable a configured MFA requirement.
    policy: dict[str, Any] = {}
    try:
        policy = security_policy(requested_user, workspace)
    except Exception:
        reasons.append("The workspace security policy could not be loaded.")

    mfa_required = bool(policy.get("require_mfa"))
    if mfa_required and not mfa_verified:
        reasons.append("Workspace policy requires MFA verification.")

    admin_roles = {
        "admin", "administrator", "enterprise admin", "system admin",
        "super admin", "owner", "workspace owner",
    }
    read_only_roles = {
        "viewer", "read only", "read-only", "readonly", "observer",
        "auditor", "guest", "guest visitor",
    }
    read_actions = {"read", "view", "list", "query", "export", "report_export"}
    write_actions = {"write", "edit", "save", "import", "execute", "run", "connector_sync"}
    admin_actions = {
        "approve", "manage_users", "manage_roles", "change_permissions",
        "security_policy", "admin", "delete_user", "delete_workspace",
        "manage_workspace_members", "view_audit_log",
    }

    normalized_role = re.sub(r"\s+", " ", role.casefold()).strip()
    is_admin = normalized_role in admin_roles
    if requested_action not in read_actions | write_actions | admin_actions:
        reasons.append("The requested action is not defined by the authorization policy.")
    elif requested_action in admin_actions and not is_admin:
        reasons.append("This action requires a workspace administrator or owner.")
    elif requested_action in write_actions and normalized_role in read_only_roles:
        reasons.append("This role is read-only and cannot modify or execute workspace actions.")

    if require_approval and requested_action in {"execute", "write", "approve", "connector_sync"} and not approved:
        reasons.append("Explicit human approval is required before this action.")

    return {
        "allowed": not reasons,
        "action": requested_action,
        "role": role,
        "workspace_id": workspace_id,
        "mfa_required": mfa_required,
        "mfa_verified": mfa_verified,
        "reasons": reasons,
    }

def enforce_action_gate(
    username: str,
    action: str,
    workspace: str = "default",
    require_approval: bool = False,
) -> None:
    decision = security_access_check(username, action, workspace, require_approval=require_approval)
    if not decision.get("allowed"):
        raise PermissionError("Action blocked: " + " ".join(decision.get("reasons", [])))


def security_maturity_status(username: str, workspace: str = "default") -> pd.DataFrame:
    """Summarize configured controls without presenting configuration as verification."""
    policy_available = True
    try:
        policy = security_policy(username, workspace)
    except Exception:
        policy = {}
        policy_available = False

    try:
        state = st.session_state
        session_user = str(state.get("current_user") or "").strip()
        authenticated = bool(state.get("authenticated")) and bool(session_user)
        role_present = bool(state.get("user_role"))
        mfa_verified = bool(
            state.get("mfa_verified")
            or state.get("auth_mfa_verified")
            or state.get("mfa_challenge_verified")
        )
    except Exception:
        authenticated = False
        role_present = False
        mfa_verified = False

    try:
        from durable_account_store import durable_backend_configured
        cloud_configured = bool(durable_backend_configured() or postgres_backend_configured())
    except Exception:
        try:
            cloud_configured = bool(postgres_backend_configured())
        except Exception:
            cloud_configured = False

    if not policy_available:
        oidc_state = "Policy unavailable"
        mfa_state = "Policy unavailable"
    else:
        oidc_state = "Configured" if bool(policy.get("oidc_enabled")) else "Not configured"
        if not bool(policy.get("require_mfa")):
            mfa_state = "Not configured"
        elif authenticated and mfa_verified:
            mfa_state = "Session flag set"
        else:
            mfa_state = "Required / unverified"

    rows = [
        {
            "Control": "RBAC",
            "State": "Session role present" if authenticated and role_present else "Not verified",
            "Evidence": "Account role exists in the current authenticated session; complete per-route enforcement remains separately unverified.",
        },
        {
            "Control": "Workspace isolation",
            "State": "Partial",
            "Evidence": "Records use a user + workspace key. Exhaustive cross-user/cross-workspace negative authorization tests and shared-workspace membership enforcement are not established by this status check.",
        },
        {
            "Control": "Audit / artifacts",
            "State": "Available",
            "Evidence": "Artifact and audit store functions are present; durable-backend recovery, write authorization and retention behavior are not independently verified here.",
        },
        {
            "Control": "Cloud persistence",
            "State": "Configured" if cloud_configured else "Local only",
            "Evidence": "Backend configuration is detected; a successful live write/read and restart-recovery check is not performed by this status check.",
        },
        {
            "Control": "SSO / OIDC",
            "State": oidc_state,
            "Evidence": "The workspace policy flag is configuration only; identity-provider handshake and enforcement are external and have not been verified here.",
        },
        {
            "Control": "MFA",
            "State": mfa_state,
            "Evidence": "The current session flag is observed; this status does not independently validate a second-factor provider or replay resistance.",
        },
        {
            "Control": "Secure uploads",
            "State": "Checks present",
            "Evidence": "Extension, size, archive/path and signature checks exist; this is not a complete upload-security audit or certification.",
        },
        {
            "Control": "Secrets",
            "State": "Configured",
            "Evidence": "Some connector flows use credential references; comprehensive storage, access, rotation and redaction verification remains open.",
        },
    ]
    return pd.DataFrame(rows)

def security_policy(username: str, workspace: str = "default") -> dict[str, Any]:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.security" if _remote() else "shoir_ent_security"
    sql = "SELECT * FROM " + table + (" WHERE workspace_id=%s" if _remote() else " WHERE workspace_id=?")
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        row = pd.read_sql_query(sql, conn, params=[wid])
    if row.empty:
        return {"workspace_id": wid, "require_mfa": False, "oidc_provider": "", "oidc_enabled": False, "retention_days": 365}
    return row.iloc[0].to_dict()


def add_knowledge_document(
    username: str,
    name: str,
    content: str,
    source_type: str = "text",
    tags: Sequence[str] = (),
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    clean = str(content or "")
    if len(clean) > 2_000_000:
        raise ValueError("Knowledge document is larger than the 2 MB text limit.")
    did = "KN-" + uuid.uuid4().hex[:12].upper()
    stamp = now_iso()
    digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()
    vals = (did, wid, str(name), clean, source_type, _json(list(tags)), digest, username, stamp, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.knowledge
                    (doc_id,workspace_id,name,content,source_type,tags_json,sha256,created_by,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", vals)
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_knowledge
                (doc_id,workspace_id,name,content,source_type,tags_json,sha256,created_by,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""", vals)
            conn.commit()
    record_artifact(username, "knowledge_document", name, {"doc_id": did, "sha256": digest, "source_type": source_type}, workspace)
    return did


def search_knowledge(username: str, query: str, workspace: str = "default", limit: int = 20) -> pd.DataFrame:
    ensure_enterprise_schema()
    q = str(query or "").strip()
    if not q:
        return pd.DataFrame()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.knowledge" if _remote() else "shoir_ent_knowledge"
    if _remote():
        sql = "SELECT doc_id,name,source_type,tags_json,sha256,created_by,created_at,updated_at FROM " + table + " WHERE workspace_id=%s AND content ILIKE %s ORDER BY updated_at DESC LIMIT " + str(max(1,min(100,int(limit))))
        params = [wid, "%" + q + "%"]
    else:
        sql = "SELECT doc_id,name,source_type,tags_json,sha256,created_by,created_at,updated_at FROM " + table + " WHERE workspace_id=? AND content LIKE ? ORDER BY updated_at DESC LIMIT " + str(max(1,min(100,int(limit))))
        params = [wid, "%" + q + "%"]
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=params)


def profile_data_intelligence(df: pd.DataFrame, reference: Optional[pd.DataFrame] = None) -> dict[str, Any]:
    """Comprehensive deterministic profiling for Excel-first industrial data."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("Data Intelligence expects a pandas DataFrame.")
    rows, cols = df.shape
    numeric = [str(c) for i, c in enumerate(df.columns) if pd.api.types.is_numeric_dtype(df.iloc[:, i])]
    date_like: list[str] = []
    ids: list[str] = []
    units: dict[str, str] = {}
    missing = int(df.isna().sum().sum()) if rows else 0
    duplicate_rows = int(duplicated_rows(df).sum()) if rows else 0
    duplicate_columns = int(len(df.columns) - len(set(map(str, df.columns))))

    for position, column in enumerate(df.columns):
        name = str(column)
        lname = name.lower()
        unit_match = re.search(r"(?:^|[ _])(?:unit|units)\s*[:=]\s*([^,]+)$|\(([^()]+)\)$", name[-200:])
        if unit_match:
            units[name] = str(unit_match.group(1) or unit_match.group(2) or "").strip()
        series = df.iloc[:, position]
        if pd.api.types.is_datetime64_any_dtype(series):
            date_like.append(name)
        elif series.dtype == object:
            sample = series.dropna().astype(str).head(50)
            if len(sample) >= 5:
                parsed = pd.to_datetime(sample, errors="coerce")
                if float(parsed.notna().mean()) >= 0.8:
                    date_like.append(name)
        if rows:
            uniqueness = float(different_values(series)) / max(1, int(series.notna().sum()))
            if uniqueness >= 0.98 and ("id" in lname or "code" in lname or "sku" in lname or "key" in lname):
                ids.append(name)
    from shoir_series_identity import fenced_outliers

    outliers, unknown_series = fenced_outliers(df)

    missing_pct = (missing / max(1, rows * max(1, cols))) * 100
    duplicate_pct = (duplicate_rows / max(1, rows)) * 100
    outlier_cells = sum(outliers.values())
    score = max(0.0, min(100.0, 100 - min(30, missing_pct * 0.8) - min(20, duplicate_pct * 0.6) - min(20, outlier_cells / max(1, rows) * 2) - min(10, duplicate_columns * 5)))

    drift: dict[str, float] = {}
    if isinstance(reference, pd.DataFrame) and not reference.empty and not df.empty:
        shared = [c for c in df.columns if c in reference.columns and pd.api.types.is_numeric_dtype(df[c]) and pd.api.types.is_numeric_dtype(reference[c])]
        for c in shared:
            a = pd.to_numeric(reference[c], errors="coerce").dropna().to_numpy(dtype=float)
            b = pd.to_numeric(df[c], errors="coerce").dropna().to_numpy(dtype=float)
            if len(a) >= 10 and len(b) >= 10:
                edges = np.unique(np.quantile(a, np.linspace(0, 1, 11)))
                if len(edges) >= 3:
                    edges[0] = -np.inf; edges[-1] = np.inf
                    pa = np.histogram(a, bins=edges)[0].astype(float); pb = np.histogram(b, bins=edges)[0].astype(float)
                    pa = pa / max(pa.sum(), 1); pb = pb / max(pb.sum(), 1)
                    pa = np.clip(pa, 1e-6, None); pb = np.clip(pb, 1e-6, None)
                    drift[c] = float(np.sum((pb - pa) * np.log(pb / pa)))
    return {
        "rows": int(rows), "columns": int(cols), "numeric_columns": numeric,
        "date_like_columns": date_like, "id_columns": ids, "units": units,
        "missing_cells": missing, "missing_pct": round(missing_pct, 3),
        "duplicate_rows": duplicate_rows, "duplicate_row_pct": round(duplicate_pct, 3),
        "duplicate_columns": duplicate_columns, "outlier_counts": outliers, "outliers_not_checked": unknown_series,
        "drift_psi": {k: round(v, 6) for k, v in drift.items()},
        "data_quality_score": round(score, 1),
    }


def save_report_provenance(
    username: str,
    module: str,
    report_format: str,
    filename: str,
    source_hash: str = "",
    figure_hashes: Sequence[str] = (),
    artifact_ids: Sequence[str] = (),
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    rid = "REP-" + uuid.uuid4().hex[:12].upper()
    stamp = now_iso()
    vals = (rid, wid, str(module), str(report_format).upper(), str(filename), source_hash, _json(list(figure_hashes)), _json(list(artifact_ids)), username, stamp)
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO shoir_internal.report_provenance
                    (report_id,workspace_id,module,format,filename,source_hash,figure_hashes_json,artifact_ids_json,created_by,created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", vals)
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                """INSERT INTO shoir_ent_report_provenance
                (report_id,workspace_id,module,format,filename,source_hash,figure_hashes_json,artifact_ids_json,created_by,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""", vals)
            conn.commit()
    return rid


def build_research_paper_bundle(
    title: str,
    module: str,
    tables: Sequence[tuple[str, pd.DataFrame]],
    figures: Sequence[tuple[str, Any]] = (),
    provenance: Sequence[str] = (),
) -> bytes:
    """Build a reproducible LaTeX research bundle with chart images and tables."""
    safe_module = re.sub(r"[^A-Za-z0-9]+", "_", str(module)).strip("_").lower() or "module"
    buf = io.BytesIO()
    figure_names: list[str] = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        latex: list[str] = [
            r"\documentclass[11pt]{article}",
            r"\usepackage[margin=1in]{geometry}",
            r"\usepackage{graphicx}",
            r"\usepackage{booktabs}",
            r"\usepackage{hyperref}",
            r"\title{" + str(title).replace("&", r"\&") + r"}",
            r"\date{" + now_iso().replace("+00:00", " UTC") + r"}",
            r"\begin{document}",
            r"\maketitle",
            r"\section*{Shoir-IE Research/Engineering Export}",
            "Module: " + str(module).replace("_", r"\_") + r"\\",
        ]
        if provenance:
            latex.append("Provenance: " + ", ".join(map(str, provenance)).replace("_", r"\_") + r"\\")
        for label, frame in tables:
            csv_name = safe_module + "_" + re.sub(r"[^A-Za-z0-9]+", "_", str(label)).strip("_").lower() + ".csv"
            data = frame.copy() if isinstance(frame, pd.DataFrame) else pd.DataFrame()
            zf.writestr(csv_name, safe_csv(data, index=False).encode("utf-8"))
            latex.append(r"\subsection*{" + str(label).replace("&", r"\&") + r"}")
            latex.append(r"Source table: \texttt{" + csv_name.replace("_", r"\_") + r"}\\")
            latex.append("Rows: " + str(len(data)) + r"\\")
        for idx, (label, fig) in enumerate(figures, 1):
            try:
                png = chart_png(fig, width=1400, height=800, scale=2)
                fname = safe_module + "_figure_" + str(idx) + ".png"
                zf.writestr(fname, png)
                figure_names.append(fname)
                latex.extend([
                    r"\begin{figure}[htbp]",
                    r"\centering",
                    r"\includegraphics[width=0.96\linewidth]{" + fname + "}",
                    r"\caption{" + str(label).replace("&", r"\&") + r"}",
                    r"\end{figure}",
                ])
            except Exception:
                pass
        latex.extend([r"\section*{Reproducibility}", r"All data tables and successfully rendered figures are included in this bundle.", r"\end{document}"])
        zf.writestr(safe_module + "_research_paper.tex", "\n".join(latex).encode("utf-8"))
        manifest = {
            "module": module,
            "title": title,
            "generated_at": now_iso(),
            "provenance": list(provenance),
            "tables": [label for label, _ in tables],
            "figures": figure_names,
        }
        zf.writestr("provenance_manifest.json", _json(manifest).encode("utf-8"))
    return buf.getvalue()


def create_generic_audit_event(username: str, event_type: str, detail: str, workspace: str = "default") -> str:
    return record_artifact(username, "audit_event", event_type, {"detail": detail, "timestamp": now_iso()}, workspace)


def _render_enterprise_integration_surface_base(module: str, username: str, tier: str) -> None:
    """Render the established enterprise capabilities for the selected module."""
    import streamlit as st
    import plotly.express as px

    workspace = str(
        st.session_state.get("shoir_workspace_name")
        or st.session_state.get("workspace")
        or st.session_state.get("active_workspace_name")
        or "default"
    )
    module = str(module)

    # Digital Twin: the state this account stored, with replay and what-if. Nothing here is a live feed.
    if module in {"Live Industrial Digital Twin", "Digital Twin & Discrete-Event Simulation", "Predictive Maintenance Digital Twin", "Industrial Simulation Lab"}:
        st.markdown("### 🗂️ Stored twin state")
        st.caption("No live source is connected. The twin state is the newest stored reading of each metric for each asset, and it changes only when you press the button.")
        if st.button("🔄 Update twin state from stored readings", key="ent_twin_sync"):
            update = update_twin_state_from_stored_readings(username, workspace)
            if update["snapshot_id"]:
                st.success(f"Twin state updated: {update['assets']:,} asset(s) from {update['readings_used']:,} stored reading(s). Snapshot {update['snapshot_id']} was added to the replay list.")
            elif update["unchanged"]:
                st.info(f"The twin state already matches the {update['readings_used']:,} usable stored reading(s). No snapshot was added.")
            elif not update["readings_read"]:
                st.warning("Nothing was updated: no readings are stored yet.")
            else:
                st.warning("Nothing was updated: none of the stored readings could be used.")
            if update["left_out"]:
                reasons = "; ".join(f"{count:,} with {reason}" for reason, count in update["left_out"].items())
                st.warning(f"Not used: {reasons}. A time is read when it is written year-month-day, for example 2026-01-05 08:00; a time without an offset is read as UTC.")
            if update["capped"]:
                st.info(f"Only the {TWIN_READINGS_LIMIT:,} most recently stored readings were read. An asset whose readings are all older keeps the state it already had; an asset with some newer readings is rebuilt from those only.")
        twin = load_twin_state(username, workspace)
        if len(twin) >= 500:
            st.caption("The table shows the 500 most recently updated assets.")
        if twin.empty:
            st.info("No twin state is stored yet. Readings are stored on the Live Industrial Digital Twin screen (Enterprise Plus); then press the button above.")
        t1,t2,t3,t4 = st.tabs(["Stored State","What-if","Scenario Replay","Scenarios"])
        with t1:
            st.dataframe(twin, use_container_width=True, hide_index=True)
        with t2:
            numeric=[c for c in twin.columns if pd.api.types.is_numeric_dtype(twin[c])]
            if numeric:
                changes={}
                cols=st.columns(min(3,max(1,len(numeric))))
                for i,c in enumerate(numeric[:6]):
                    with cols[i%len(cols)]:
                        changes[c]=st.number_input(f"Δ {c}",value=0.0,key=f"ent_twin_delta_{i}")
                if st.button("🧪 Run what-if",key="ent_twin_whatif"):
                    scenario,audit=twin_what_if(twin,changes)
                    st.dataframe(scenario,use_container_width=True,hide_index=True)
                    if not audit.empty: st.dataframe(audit,use_container_width=True,hide_index=True)
                    record_artifact(username,"digital_twin_what_if",module,{"changes":changes,"audit":audit.to_dict("records")},workspace)
            else:
                st.info("The what-if changes stored numeric readings, and none are in the twin state yet. Update the twin state first.")
        with t3:
            replay=twin_replay(username,workspace=workspace)
            if replay.empty:
                st.info("No snapshot has been added yet. One is added each time the twin state is updated.")
            else:
                st.caption("Each row is a snapshot added when the twin state was updated. The scenario name is a label, not a feed.")
                st.dataframe(replay,use_container_width=True,hide_index=True)
        with t4:
            scenario_name=st.text_input("Scenario name","Capacity Shock",key="ent_twin_scenario_name")
            params=st.text_area("Scenario parameters JSON",'{"capacity_delta":-10}',key="ent_twin_scenario_params")
            if st.button("💾 Save twin scenario",key="ent_twin_save_scenario"):
                try:
                    save_twin_scenario(username,scenario_name,json.loads(params),parent_name="Stored readings",workspace=workspace)
                    st.success("Scenario saved.")
                except Exception as exc: st.error(f"Scenario could not be saved: {exc}")
            st.dataframe(list_twin_scenarios(username,workspace),use_container_width=True,hide_index=True)

    # Control Tower: consume existing module/session state instead of duplicating it.
    if module in {"Industrial Control Center","Control Tower","Industrial Operating System"}:
        st.markdown("### 🛰️ Unified Industrial Control Tower")
        state={
            "Production":{"records":len(st.session_state.get("mes_wo_df",[])),"status":"Ready","kpi":"Production"},
            "Supply":{"records":len(st.session_state.get("customers_list",[])),"status":"Ready","kpi":"Demand nodes"},
            "Inventory":{"records":len(st.session_state.get("meio_data",[])) if isinstance(st.session_state.get("meio_data"),list) else 0,"status":"Ready","kpi":"MEIO"},
            "Quality":{"records":len(st.session_state.get("quality_df",[])) if isinstance(st.session_state.get("quality_df"),pd.DataFrame) else 0,"status":"Ready","kpi":"Quality"},
            "Maintenance":{"records":len(st.session_state.get("maint_df",[])) if isinstance(st.session_state.get("maint_df"),pd.DataFrame) else 0,"status":"Ready","kpi":"Maintenance"},
            "Transport":{"records":len(st.session_state.get("fleet_list",[])),"status":"Ready","kpi":"Fleet"},
            "Workforce":{"records":len(st.session_state.get("work_elements",[])) if isinstance(st.session_state.get("work_elements"),pd.DataFrame) else 0,"status":"Ready","kpi":"Work elements"},
            "Energy":{"records":len(st.session_state.get("energy_units",[])) if isinstance(st.session_state.get("energy_units"),pd.DataFrame) else 0,"status":"Ready","kpi":"Energy"},
            "Carbon":{"records":len(st.session_state.get("sustain_df",[])) if isinstance(st.session_state.get("sustain_df"),pd.DataFrame) else 0,"status":"Ready","kpi":"Carbon"},
        }
        health=build_control_tower_health(state)
        st.dataframe(health,use_container_width=True,hide_index=True)
        st.plotly_chart(px.bar(health,x="Area",y="Records",color="Health",title="Unified industrial health map"),use_container_width=True)

    # Connectivity: replace simulated success with explicit health state.
    if module == "Industrial Connectivity Hub":
        st.markdown("### 🔌 Connector Health & Governance")
        ch=connector_health_frame(username,workspace)
        st.dataframe(ch,use_container_width=True,hide_index=True)
        st.caption("Credentials are never persisted by this surface.")
        record_artifact(username,"connector_catalog",module,{"supported_systems":["SAP","Oracle","WMS","MES","ERP","SQL","REST","MQTT","OPC-UA"]},workspace)

    # Security: show real configuration state rather than claiming SSO/MFA is already active.
    if module == "Enterprise Security & Governance":
        st.markdown("### 🔐 Workspace Security Policy")
        policy=security_policy(username,workspace)
        st.json(policy)
        require=st.checkbox("Require MFA for this workspace",value=bool(policy.get("require_mfa")),key="ent_security_mfa")
        oidc=st.checkbox("Enable OIDC configuration",value=bool(policy.get("oidc_enabled")),key="ent_security_oidc")
        provider=st.text_input("OIDC provider identifier",value=str(policy.get("oidc_provider") or ""),key="ent_security_provider")
        if st.button("💾 Save security policy",key="ent_security_save"):
            upsert_security_policy(username,require,provider,oidc,int(policy.get("retention_days",365)),workspace)
            create_generic_audit_event(username,"security_policy_update","Enterprise security policy changed.",workspace)
            st.success("Security policy saved.")

    # Collaboration: shared comments, assignments and reviewer records.
    if module in {"Team Workspaces & RBAC","Enterprise Integration & Collaboration","Enterprise Integration","Collaboration Suite"}:
        st.markdown("### 👥 Collaboration & Review")
        c1,c2=st.columns(2)
        with c1:
            subject=st.text_input("Subject",key="ent_collab_subject")
            body=st.text_area("Comment / assignment",key="ent_collab_body")
            assignee=st.text_input("Assignee",key="ent_collab_assignee")
            reviewer=st.text_input("Reviewer",key="ent_collab_reviewer")
            if st.button("💬 Add collaboration item",key="ent_collab_add"):
                if body.strip():
                    add_collaboration_item(username,"comment",body,subject,assignee,reviewer,workspace=workspace)
                    st.success("Collaboration item saved.")
        with c2:
            st.dataframe(collaboration_frame(username,workspace),use_container_width=True,hide_index=True)

    # Knowledge layer: organizational context for Copilot and engineering modules.
    if module in {"AI Copilot","Advanced Engineering Copilot","Engineering Decision Center","Global Project & Digital Thread"}:
        st.markdown("### 📚 Engineering Knowledge Layer")
        query=st.text_input("Search SOPs, standards, manuals and engineering notes",key="ent_knowledge_query")
        if query.strip():
            st.dataframe(search_knowledge(username,query,workspace),use_container_width=True,hide_index=True)
        with st.expander("Add knowledge source"):
            name=st.text_input("Document name",key="ent_knowledge_name")
            content=st.text_area("Text / extracted content",key="ent_knowledge_content")
            tags=st.text_input("Tags",key="ent_knowledge_tags")
            if st.button("📚 Register knowledge",key="ent_knowledge_add"):
                if name.strip() and content.strip():
                    add_knowledge_document(username,name,content,"text",[x.strip() for x in tags.split(",") if x.strip()],workspace)
                    st.success("Knowledge source registered.")

    # Data intelligence is shared with Excel-first and data-platform workflows.
    if module in {"Industrial Data Platform","Engineering Validation Center","AI Copilot","Industrial Data Model & Digital Thread"}:
        df=st.session_state.get("data_platform_latest_df")
        if isinstance(df,pd.DataFrame) and not df.empty:
            st.markdown("### 🔍 Data Intelligence")
            reference=st.session_state.get("data_intelligence_reference")
            report=profile_data_intelligence(df,reference if isinstance(reference,pd.DataFrame) else None)
            if report["outliers_not_checked"]:
                from shoir_series_identity import not_checked_text

                st.warning(not_checked_text(report["outliers_not_checked"]))
            a,b,c,d=st.columns(4)
            a.metric("Quality score",f'{report["data_quality_score"]:.1f}')
            b.metric("Missing cells",f'{report["missing_cells"]:,}')
            c.metric("Duplicates",f'{report["duplicate_rows"]:,}')
            d.metric("Outlier cells",f'{sum(report["outlier_counts"].values()):,}' if report["outlier_counts"] else "n/a")
            st.json({"IDs":report["id_columns"],"Dates":report["date_like_columns"],"Units":report["units"],"Drift PSI":report["drift_psi"]})

    # Jobs: expose durable job history wherever long-running engineering work is managed.
    if module in {"Industrial Simulation Lab","Experiment Lab","Engineering Model Registry","Advanced Planning & Scheduling","AI Copilot"}:
        jobs=list_jobs(username,workspace)
        if not jobs.empty:
            with st.expander("🕐 Background Jobs & History",expanded=False):
                st.dataframe(jobs,use_container_width=True,hide_index=True)

    # Research Studio: preserve the existing Research Workspace and add reproducible paper packaging.
    if module in {"Experiment Lab","Statistical Hypothesis Testing","Literature & Citation Matrix","LaTeX Document Formatter"}:
        with st.expander("📝 Reproducible Research Package",expanded=False):
            st.caption("Uses the existing research protocol/run records; this adds a single provenance-aware package surface.")
            tables=[]
            for key,label in [("experiment_results","Experiment Results"),("experiment_df","Experiment Inputs"),("stats_result_df","Statistics")]:
                value=st.session_state.get(key)
                if isinstance(value,pd.DataFrame) and not value.empty: tables.append((label,value))
            if tables and st.button("📦 Build research-paper bundle",key="ent_research_bundle"):
                bundle=build_research_paper_bundle("Shoir-IE Research Export",module,tables,provenance=[str(st.session_state.get("sx_research_study_id","active-study"))])
                st.download_button("Download reproducible research bundle",bundle,"shoir_ie_research_bundle.zip","application/zip",key="ent_research_bundle_download")




_BASE_CONTROL_TOWER_HEALTH = build_control_tower_health


def build_control_tower_health(state: Mapping[str, Mapping[str, Any]]) -> pd.DataFrame:
    df = _BASE_CONTROL_TOWER_HEALTH(state)
    # An area with no data or no stated condition has no score, so it stays blank.
    score_map = {"Healthy": 100, "Review": 65, "Attention": 35}
    df.insert(len(df.columns), "Health Score", df["Health"].map(score_map).astype(float))
    return df

# ---------------------------------------------------------------------------
# Enterprise Platform v2: orchestration, monitoring, evidence and integration
# ---------------------------------------------------------------------------
import inspect as _inspect
import time as _time


class JobCancelled(Exception):
    """Raised by cooperative background jobs when cancellation is requested."""


class JobContext:
    """Cooperative control channel for long-running Shoir-IE work."""

    def __init__(self, username: str, job_id: str, workspace: str = "default") -> None:
        self.username = username
        self.job_id = job_id
        self.workspace = workspace

    def _state(self) -> dict[str, Any]:
        frame = list_jobs(self.username, self.workspace, limit=20)
        if frame.empty or "job_id" not in frame.columns:
            return {}
        hit = frame.loc[frame["job_id"].astype(str).eq(self.job_id)]
        return hit.iloc[0].to_dict() if not hit.empty else {}

    @property
    def cancelled(self) -> bool:
        state = self._state()
        return bool(state.get("cancel_requested"))

    @property
    def paused(self) -> bool:
        state = self._state()
        return bool(state.get("pause_requested"))

    def checkpoint(self, message: str = "") -> None:
        state = self._state()
        if bool(state.get("cancel_requested")):
            raise JobCancelled("Cancellation requested by the workspace operator.")
        while bool(state.get("pause_requested")) and not bool(state.get("cancel_requested")):
            update_job_record(self.username, self.job_id, status="Paused", message=message or "Paused by operator.", workspace=self.workspace)
            _time.sleep(0.5)
            state = self._state()
        if bool(state.get("cancel_requested")):
            raise JobCancelled("Cancellation requested while the job was paused.")

    def progress(self, value: float, message: str = "") -> None:
        self.checkpoint(message)
        update_job_record(self.username, self.job_id, progress=float(value), message=message or None, workspace=self.workspace)


_BASE_RUN_JOB_WORKER = _run_job_worker
_JOB_TASKS: dict[str, Callable[..., Any]] = {}


def _run_job_worker_v2(username: str, job_id: str, task: Callable[..., Any], workspace: str) -> None:
    context = JobContext(username, job_id, workspace)
    try:
        context.checkpoint("Worker accepted.")
        update_job_record(username, job_id, status="Running", progress=5, message="Worker started.", workspace=workspace)
        with _FUTURES_LOCK:
            _FUTURES[job_id] = _FUTURES.get(job_id)
        try:
            signature = _inspect.signature(task)
            accepts_context = len([
                p for p in signature.parameters.values()
                if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
            ]) >= 1
        except (TypeError, ValueError):
            accepts_context = False
        result = task(context) if accepts_context else task()
        context.checkpoint("Finalizing.")
        update_job_record(
            username,
            job_id,
            status="Completed",
            progress=100,
            message="Worker completed." if result is not None else "Worker completed with no result.",
            result=_serialize_job_result(result),
            workspace=workspace,
        )
    except JobCancelled as exc:
        update_job_record(username, job_id, status="Cancelled", progress=0, message=str(exc), workspace=workspace)
    except Exception as exc:
        update_job_record(
            username, job_id, status="Failed", progress=100,
            message=type(exc).__name__ + ": " + str(exc)[:500],
            workspace=workspace,
        )
    finally:
        with _FUTURES_LOCK:
            _FUTURES.pop(job_id, None)
            _JOB_TASKS.pop(job_id, None)


def submit_background_job(
    username: str,
    module: str,
    job_type: str,
    payload: Mapping[str, Any],
    task: Callable[..., Any],
    workspace: str = "default",
) -> str:
    jid = create_job_record(username, module, job_type, payload, workspace)
    with _FUTURES_LOCK:
        _JOB_TASKS[jid] = task
        _FUTURES[jid] = _EXECUTOR.submit(keep_account(_run_job_worker_v2), username, jid, task, workspace)
    return jid


def request_job_action(
    username: str,
    job_id: str,
    action: str,
    workspace: str = "default",
) -> bool:
    """Perform a real cooperative job action and preserve the audit state."""
    normalized = str(action or "").strip().lower()
    if normalized not in {"cancel", "pause", "resume", "retry"}:
        return False

    frame = list_jobs(username, workspace, limit=1000)
    if frame.empty:
        return False
    hit = frame.loc[frame["job_id"].astype(str).eq(str(job_id))]
    if hit.empty:
        return False
    row = hit.iloc[0].to_dict()
    table = "shoir_internal.jobs" if _remote() else "shoir_ent_jobs"
    wid = workspace_key(username, workspace)

    def execute(sql: str, vals: list[Any]) -> None:
        with (_pg_connect() if _remote() else _local_connect()) as conn:
            if _remote():
                with conn.cursor() as cur:
                    cur.execute(sql, vals)
                conn.commit()
            else:
                conn.execute(sql, vals)
                conn.commit()

    placeholder = "%s" if _remote() else "?"
    where = f"job_id={placeholder} AND workspace_id={placeholder}"

    if normalized == "cancel":
        if str(row.get("status")) == "Queued":
            sql = f"UPDATE {table} SET status={placeholder},progress={placeholder},message={placeholder},cancel_requested={placeholder},updated_at={placeholder} WHERE {where}"
            vals = ["Cancelled", 0.0, "Cancelled before execution.", True, now_iso(), job_id, wid]
        else:
            sql = f"UPDATE {table} SET cancel_requested={placeholder},updated_at={placeholder} WHERE {where}"
            vals = [True, now_iso(), job_id, wid]
        execute(sql, vals)
        return True

    if normalized == "pause":
        sql = f"UPDATE {table} SET pause_requested={placeholder},status={placeholder},message={placeholder},updated_at={placeholder} WHERE {where}"
        vals = [True, "Paused", "Pause requested by operator.", now_iso(), job_id, wid]
        execute(sql, vals)
        return True

    if normalized == "resume":
        sql = f"UPDATE {table} SET pause_requested={placeholder},status={placeholder},message={placeholder},updated_at={placeholder} WHERE {where}"
        vals = [False, "Running", "Resume requested by operator.", now_iso(), job_id, wid]
        execute(sql, vals)
        return True

    task = _JOB_TASKS.get(str(job_id))
    if task is None:
        # The job may have survived a process restart; preserve the retry state
        # without pretending that an in-memory callable still exists.
        sql = f"UPDATE {table} SET status={placeholder},progress=0,message={placeholder},attempts=attempts+1,cancel_requested={placeholder},pause_requested={placeholder},updated_at={placeholder} WHERE {where}"
        execute(sql, vals=["Queued", "Retry queued; task will be re-submitted by the owning worker.", False, False, job_id, wid])
        return True

    sql = f"UPDATE {table} SET status={placeholder},progress=0,message={placeholder},attempts=attempts+1,cancel_requested={placeholder},pause_requested={placeholder},updated_at={placeholder} WHERE {where}"
    execute(sql, ["Queued", "Retry requested.", False, False, job_id, wid])
    with _FUTURES_LOCK:
        _FUTURES[job_id] = _EXECUTOR.submit(keep_account(_run_job_worker_v2), username, job_id, task, workspace)
    return True


# Monitoring / streaming-style ingestion ------------------------------------------------

def record_monitoring_event(
    username: str,
    metric: str,
    value: float,
    status: str = "Normal",
    asset_id: str = "",
    rule_id: str = "",
    message: str = "",
    workspace: str = "default",
) -> str:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    eid = "MON-" + uuid.uuid4().hex[:12].upper()
    stamp = now_iso()
    vals = (eid, wid, rule_id or None, asset_id or None, str(metric), float(value), str(status), str(message), stamp)
    table = "shoir_internal.monitoring_events" if _remote() else "shoir_ent_monitoring_events"
    if _remote():
        with _pg_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""INSERT INTO {table}
                    (event_id,workspace_id,rule_id,asset_id,metric,value,status,message,created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", vals)
            conn.commit()
    else:
        with _local_connect() as conn:
            conn.execute(
                f"""INSERT INTO {table}
                (event_id,workspace_id,rule_id,asset_id,metric,value,status,message,created_at)
                VALUES (?,?,?,?,?,?,?,?,?)""", vals)
            conn.commit()
    return eid


def monitoring_events_frame(username: str, workspace: str = "default", limit: int = 2000) -> pd.DataFrame:
    ensure_enterprise_schema()
    wid = workspace_key(username, workspace)
    table = "shoir_internal.monitoring_events" if _remote() else "shoir_ent_monitoring_events"
    placeholder = "%s" if _remote() else "?"
    sql = f"SELECT * FROM {table} WHERE workspace_id={placeholder} ORDER BY created_at DESC LIMIT " + str(max(1, min(5000, int(limit))))
    with (_pg_connect() if _remote() else _local_connect()) as conn:
        return pd.read_sql_query(sql, conn, params=[wid])


def analyze_telemetry(
    df: pd.DataFrame,
    timestamp_col: str = "",
    value_col: str = "",
    group_col: str = "",
    window: int = 20,
    z_threshold: float = 3.0,
) -> pd.DataFrame:
    """Detect deterministic rolling anomalies without dropping observations.

    A stable/zero-variance baseline is handled explicitly: a material change
    from that baseline is still an anomaly instead of becoming NaN and then
    being silently converted to zero.
    """
    if not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()

    work = df.copy()
    timestamp_col = (
        timestamp_col
        if timestamp_col in work.columns
        else next(iter(_find_columns_like(work, ("timestamp", "time", "date"))), "")
    )
    value_col = (
        value_col
        if value_col in work.columns
        else next(iter(_find_columns_like(work, ("value", "reading", "measurement", "metric"))), "")
    )
    if not value_col:
        numeric = [c for c in work.columns if pd.api.types.is_numeric_dtype(work[c])]
        value_col = numeric[0] if numeric else ""
    if not value_col:
        return pd.DataFrame()

    if timestamp_col:
        work[timestamp_col] = pd.to_datetime(work[timestamp_col], errors="coerce")
        work = work.dropna(subset=[timestamp_col]).sort_values(timestamp_col)
    work[value_col] = pd.to_numeric(work[value_col], errors="coerce")
    work = work.dropna(subset=[value_col])

    def score_frame(frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        prior = out[value_col].shift(1)
        size = max(3, int(window))
        roll_mean = prior.rolling(size, min_periods=3).mean()
        roll_std = prior.rolling(size, min_periods=3).std(ddof=1)

        out["Rolling Mean"] = roll_mean
        out["Rolling Std"] = roll_std

        eps = 1e-12
        std_ok = roll_std > eps
        raw_z = (out[value_col] - roll_mean) / roll_std.where(std_ok)
        raw_z = raw_z.replace([np.inf, -np.inf], np.nan)

        stable_baseline = (
            roll_mean.notna()
            & (~std_ok | roll_std.isna())
            & ((out[value_col] - roll_mean).abs() > np.maximum(eps, roll_mean.abs() * 1e-9))
        )
        z = raw_z.fillna(0.0)
        z = z.mask(stable_baseline, np.sign(out[value_col] - roll_mean) * (float(z_threshold) + 1.0))

        out["Z Score"] = z
        out["Anomaly"] = out["Z Score"].abs() >= float(z_threshold)
        return out

    group_key = group_col if group_col in work.columns else None
    if group_key:
        pieces = [score_frame(g) for _, g in work.groupby(group_key, dropna=False)]
        return pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame()
    return score_frame(work)




def _find_columns_like(df: pd.DataFrame, tokens: Sequence[str]) -> list[str]:
    out=[]
    for col in df.columns:
        lowered=str(col).lower().replace("_"," ")
        if any(t in lowered for t in tokens):
            out.append(str(col))
    return out


def evaluate_monitoring_rule(df: pd.DataFrame, metric_col: str, operator: str, threshold: float) -> pd.DataFrame:
    """Evaluate an explicit threshold rule and append a stable alert status."""
    if metric_col not in df.columns:
        raise ValueError(f"Metric column '{metric_col}' was not found.")
    out=df.copy()
    values=pd.to_numeric(out[metric_col],errors="coerce")
    op=str(operator).strip()
    if op==">": mask=values>float(threshold)
    elif op==">=": mask=values>=float(threshold)
    elif op=="<": mask=values<float(threshold)
    elif op=="<=": mask=values<=float(threshold)
    elif op=="==": mask=values==float(threshold)
    else: raise ValueError("Unsupported monitoring operator.")
    out["Alert"]=mask.fillna(False)
    out["Threshold"]=float(threshold)
    out["Rule Status"]=np.where(out["Alert"],"Attention","Normal")
    return out


def build_enterprise_visual_frames(module: str, username: str, workspace: str = "default") -> list[tuple[str, pd.DataFrame]]:
    """Collect enterprise-facing frames while reusing native module datasets."""
    import streamlit as st
    frames: list[tuple[str, pd.DataFrame]] = []
    m = str(module)

    try:
        if m in {"Live Industrial Digital Twin", "Digital Twin & Discrete-Event Simulation", "Predictive Maintenance Digital Twin", "Industrial Simulation Lab"}:
            twin = load_twin_state(username, workspace)
            if not twin.empty:
                frames.append(("Digital Twin Stored State", twin))
            replay = twin_replay(username, workspace=workspace, limit=200)
            if not replay.empty:
                frames.append(("Digital Twin Replay", replay))

        if m in {"Industrial Control Center", "Control Tower", "Industrial Operating System"}:
            health_state = {
                "Production":{"records":len(st.session_state.get("mes_wo_df",[])),"status":"Ready","kpi":"Production"},
                "Supply":{"records":len(st.session_state.get("customers_list",[])),"status":"Ready","kpi":"Supply"},
                "Inventory":{"records":len(st.session_state.get("meio_data",[])) if isinstance(st.session_state.get("meio_data"),list) else 0,"status":"Ready","kpi":"Inventory"},
                "Quality":{"records":len(st.session_state.get("quality_df",[])) if isinstance(st.session_state.get("quality_df"),pd.DataFrame) else 0,"status":"Ready","kpi":"Quality"},
                "Maintenance":{"records":len(st.session_state.get("maint_df",[])) if isinstance(st.session_state.get("maint_df"),pd.DataFrame) else 0,"status":"Ready","kpi":"Maintenance"},
                "Transport":{"records":len(st.session_state.get("fleet_list",[])),"status":"Ready","kpi":"Transport"},
                "Workforce":{"records":len(st.session_state.get("work_elements",[])) if isinstance(st.session_state.get("work_elements"),pd.DataFrame) else 0,"status":"Ready","kpi":"Workforce"},
                "Energy":{"records":len(st.session_state.get("energy_units",[])) if isinstance(st.session_state.get("energy_units"),pd.DataFrame) else 0,"status":"Ready","kpi":"Energy"},
                "Carbon":{"records":len(st.session_state.get("sustain_df",[])) if isinstance(st.session_state.get("sustain_df"),pd.DataFrame) else 0,"status":"Ready","kpi":"Carbon"},
            }
            frames.append(("Control Tower Health", build_control_tower_health(health_state)))

        if m == "Industrial Connectivity Hub":
            frame = connector_health_frame(username, workspace)
            if not frame.empty:
                frames.append(("Connector Health", frame))

        if m in {"Team Workspaces & RBAC","Enterprise Integration & Collaboration","Enterprise Integration","Collaboration Suite"}:
            frame = collaboration_frame(username, workspace)
            if not frame.empty:
                frames.append(("Collaboration Activity", frame))

        if m in {"Enterprise Security & Governance"}:
            policy = security_policy(username, workspace)
            frames.append(("Security Policy", pd.DataFrame([policy])))

        if m in {"Industrial Data Platform","Engineering Validation Center","AI Copilot","Industrial Data Model & Digital Thread"}:
            df = st.session_state.get("data_platform_latest_df")
            if isinstance(df, pd.DataFrame) and not df.empty:
                report=profile_data_intelligence(df, st.session_state.get("data_intelligence_reference") if isinstance(st.session_state.get("data_intelligence_reference"),pd.DataFrame) else None)
                quality=pd.DataFrame([
                    {"Metric":"Data Quality Score","Value":report["data_quality_score"]},
                    {"Metric":"Missing %","Value":report["missing_pct"]},
                    {"Metric":"Duplicate Rows","Value":report["duplicate_rows"]},
                    {"Metric":"Outlier Cells","Value":sum(report["outlier_counts"].values()) if report["outlier_counts"] else None},
                    {"Metric":"Duplicate Columns","Value":report["duplicate_columns"]},
                ])
                frames.append(("Data Intelligence Profile", quality))

        if m in {"Industrial Simulation Lab","Experiment Lab","Engineering Model Registry","Advanced Planning & Scheduling","AI Copilot"}:
            jobs=list_jobs(username,workspace)
            if not jobs.empty:
                frames.append(("Background Jobs", jobs))

        if m in {"Experiment Lab","Statistical Hypothesis Testing","Literature & Citation Matrix","LaTeX Document Formatter"}:
            for key,label in [("experiment_results","Research Results"),("experiment_factorial_effects","Factor Effects"),("experiment_mc_results","Monte Carlo Results"),("stats_result_df","Statistics")]:
                value=st.session_state.get(key)
                if isinstance(value,pd.DataFrame) and not value.empty:
                    frames.append((label,value))

        if m in {"Capital Investment & Engineering Economics","Engineering Economics & Finance","Engineering Economics & Financial Analysis"}:
            for key,label in [("fin_cash_flows","Cash Flows"),("df_cf","Cash Flow Result"),("df_eua","Economic Life"),("df_dep","Depreciation")]:
                value=st.session_state.get(key)
                if isinstance(value,pd.DataFrame) and not value.empty:
                    frames.append((label,value))

        if m in {"Industrial Sustainability & LCA","Carbon Accounting"}:
            for key,label in [("sustain_df","Sustainability Inputs"),("sustain_result","Sustainability Result"),("carbon_latest_df","Carbon Metrics")]:
                value=st.session_state.get(key)
                if isinstance(value,pd.DataFrame) and not value.empty:
                    frames.append((label,value))

        if m in {"Workforce Engineering","Human Factors & Ergonomics","Human Factors"}:
            value=st.session_state.get("work_elements")
            if isinstance(value,pd.DataFrame) and not value.empty:
                frames.append(("Workforce / Human Factors", value))
            tasks=st.session_state.get("ergonomic_tasks")
            if isinstance(tasks,list) and tasks:
                frames.append(("Ergonomic Risk Register", pd.DataFrame(tasks)))

        if m == "Engineering Model Registry":
            registry=st.session_state.get("model_registry_df")
            if isinstance(registry,pd.DataFrame) and not registry.empty:
                frames.append(("Model Registry",registry))

        if m in {"Industrial Data Platform","Global Project & Digital Thread"}:
            artifacts=list_artifacts(username,workspace=workspace,limit=200)
            if not artifacts.empty:
                frames.append(("Persistent Artifacts",artifacts))
    except Exception:
        # Visualization is observational infrastructure; a visualization error
        # must never prevent the underlying engineering module from rendering.
        return frames
    return frames


def _render_enterprise_visual_evidence(module: str, username: str, workspace: str = "default") -> None:
    import streamlit as st
    try:
        from shoir_live_visuals import build_visualization_suite
    except Exception as exc:
        st.caption(f"Universal visualization engine unavailable: {type(exc).__name__}")
        return

    frames = build_enterprise_visual_frames(module, username, workspace)
    if not frames:
        return

    rendered = 0
    with st.expander("📈 Enterprise Evidence Graphs", expanded=False):
        st.caption("These views are generated from the existing module/enterprise datasets. No presentation-only observations are created.")
        for label, frame in frames:
            suite = build_visualization_suite(frame, context=label, max_figures=3)
            if not suite:
                continue
            st.markdown(f"#### {label}")
            for title, fig in suite:
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": True, "displaylogo": False, "responsive": True})
                try:
                    fp = figure_hash(fig)
                    record_artifact(
                        username,
                        "figure_provenance",
                        title,
                        {"module": module, "dataset": label, "figure_hash": fp, "figure_json_sha256": fp},
                        workspace,
                        # The same figure is one record, however often the page is drawn.
                        artifact_id="FIG-" + hashlib.sha256("|".join(
                            (workspace_key(username, workspace), module, label, title, fp)).encode()).hexdigest()[:20].upper(),
                    )
                except Exception:
                    pass
                try:
                    st.download_button(
                        "📥 Download exact figure · PNG",
                        # Drawn when it is clicked: each image starts a browser and takes seconds.
                        data=chart_png_later(fig, width=1600, height=900, scale=2),
                        file_name=re.sub(r"[^A-Za-z0-9]+","_",title).strip("_").lower()+".png",
                        mime="image/png",
                        key="ent_fig_png_"+hashlib.sha1((module+"|"+label+"|"+title).encode()).hexdigest()[:12],
                    )
                except Exception:
                    pass
                rendered += 1
                if rendered >= 15:
                    break
            if rendered >= 15:
                break


_BASE_ENTERPRISE_RENDER = _render_enterprise_integration_surface_base


def render_enterprise_integration_surface(module: str, username: str, tier: str) -> None:
    """Render the shared enterprise layer without allowing one overlay to break the module."""
    workspace = str(
        st.session_state.get("shoir_workspace_name")
        or st.session_state.get("workspace")
        or st.session_state.get("active_workspace_name")
        or "default"
    )

    # Fault isolation: native enterprise controls and evidence graphs are independent.
    # A visualization, optional dependency or remote integration failure must not
    # suppress the other enterprise tools or the module's own renderer.
    try:
        _BASE_ENTERPRISE_RENDER(str(module), str(username or "unknown"), str(tier or "Starter Tier"))
    except Exception as exc:
        st.warning(
            "Some enterprise controls are temporarily unavailable; the core module and "
            "remaining enterprise capabilities are still available."
        )
        with st.expander("Enterprise layer diagnostic", expanded=False):
            st.code(failure_text("Enterprise layer", exc))

    try:
        _render_enterprise_visual_evidence(str(module), str(username or "unknown"), workspace)
    except Exception as exc:
        st.info("Enterprise evidence graphs are temporarily unavailable; native results remain available.")
        with st.expander("Evidence graph diagnostic", expanded=False):
            st.code(failure_text("Evidence graph", exc))


def _content_id(username: str, workspace: str, name: str, payload: Any) -> str:
    """The same content in the same workspace has the same number, so reading a source twice does not store it twice."""
    return "ART-" + hashlib.sha256(_json([workspace_key(username, workspace), name, payload]).encode("utf-8")).hexdigest()[:20].upper()


def persist_dataframe_artifact(
    username: str,
    module: str,
    name: str,
    frame: pd.DataFrame,
    workspace: str = "default",
    max_rows: int = 10000,
    once: bool = False,
) -> str:
    """Persist a bounded dataframe snapshot as a governed artifact. With ``once`` the same content is kept one time."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("frame must be a pandas DataFrame")
    bounded = frame.head(max(1, min(10000, int(max_rows)))).copy()
    payload = {
        "module": str(module),
        "columns": [str(c) for c in bounded.columns],
        "rows": bounded.to_dict("records"),
        "row_count": int(len(bounded)),
    }
    return record_artifact(username, "dataset_snapshot", name, payload, workspace, _content_id(username, workspace, name, payload) if once else None, once)


def data_intelligence_frame(report: Mapping[str, Any]) -> pd.DataFrame:
    """Convert the deterministic data-quality profile into chart-ready rows."""
    rows = [
        {"Metric": "Data Quality Score", "Value": float(report.get("data_quality_score", 0.0))},
        {"Metric": "Missing %", "Value": float(report.get("missing_pct", 0.0))},
        {"Metric": "Duplicate Row %", "Value": float(report.get("duplicate_row_pct", 0.0))},
        {"Metric": "Duplicate Columns", "Value": float(report.get("duplicate_columns", 0))},
        {"Metric": "Outlier Cells", "Value": float(sum(report["outlier_counts"].values())) if report.get("outlier_counts") else None},
    ]
    for col, drift in dict(report.get("drift_psi", {})).items():
        rows.append({"Metric": f"Drift PSI · {col}", "Value": float(drift)})
    return pd.DataFrame(rows)


def figure_hash(fig: Any) -> str:
    try:
        return hashlib.sha256(fig.to_json().encode("utf-8")).hexdigest()
    except Exception:
        return hashlib.sha256(str(fig).encode("utf-8")).hexdigest()