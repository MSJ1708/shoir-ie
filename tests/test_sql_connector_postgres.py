"""The SQL connector against a real, disposable PostgreSQL: it reads a bounded sample and cannot write.

Only the address and encryption rules are replaced, because the server is local. They have their own tests in
test_connector_tenant_isolation.py. A local server is a stand-in for a customer's database, so the connector stays at C2.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

import pytest

import shoir_connector_guard as guard
import shoir_enterprise_layer as ent

psycopg2 = pytest.importorskip("psycopg2")
URL = os.environ.get("SHOIR_TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="needs a disposable PostgreSQL in SHOIR_TEST_POSTGRES_URL")


@pytest.fixture
def orders(monkeypatch, tmp_path):
    parsed = urlparse(URL)
    assert parsed.hostname in {"localhost", "127.0.0.1", "::1"} and parsed.path == "/shoir_test", "only a disposable server"
    monkeypatch.chdir(tmp_path)
    real = guard.postgres_connect_arguments
    monkeypatch.setattr(guard, "postgres_connect_arguments", lambda dsn, **options: {
        **real(dsn, **{**options, "resolver": lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 5432))]}),
        "hostaddr": "127.0.0.1", "sslmode": "disable"})
    conn = psycopg2.connect(URL)
    conn.autocommit = True
    with conn.cursor() as cursor:
        cursor.execute("DROP TABLE IF EXISTS connector_orders")
        cursor.execute("CREATE TABLE connector_orders AS SELECT i AS order_no, i * 2 AS quantity FROM generate_series(1, 500) i")
        cursor.execute("CREATE OR REPLACE FUNCTION empty_orders() RETURNS int LANGUAGE sql AS 'DELETE FROM connector_orders; SELECT 1'")
        yield cursor
        cursor.execute("DROP FUNCTION empty_orders(); DROP TABLE connector_orders")
    conn.close()


def sample(query: str, **options) -> dict:
    return ent.fetch_connector_sample("tenant-a", "CONN-1", "SQL", URL.replace("127.0.0.1", "db.example.com"), query=query, **options)


def test_it_reads_a_bounded_sample(orders):
    result = sample("SELECT order_no, quantity FROM connector_orders ORDER BY order_no", limit=25)
    assert result["status"] == "Healthy", result["detail"]
    assert result["records"] == 25 and result["frame"]["quantity"].tolist() == [2 * i for i in range(1, 26)]


def test_a_function_that_deletes_is_stopped_by_the_database(orders):
    result = sample("SELECT empty_orders()")
    assert result["status"] == "Read Error" and "ReadOnlySqlTransaction" in result["detail"]
    orders.execute("SELECT count(*) FROM connector_orders")
    assert orders.fetchone()[0] == 500


def test_a_query_that_does_not_end_is_stopped(orders):
    result = sample("SELECT pg_sleep(30)", timeout=1.0)
    assert result["status"] == "Read Error" and "QueryCanceled" in result["detail"]


def test_a_limit_that_cuts_the_rows_is_named_and_an_exact_fit_is_not(orders):
    cut = sample("SELECT order_no FROM connector_orders", limit=499)
    assert cut["records"] == 499 and cut["complete"] is False and "more rows" in cut["detail"]
    exact = sample("SELECT order_no FROM connector_orders", limit=500)
    assert exact["records"] == 500 and exact["complete"] is True and "more rows" not in exact["detail"]
