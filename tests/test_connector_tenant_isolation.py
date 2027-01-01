"""Negative tests for customer-supplied SQL, secret references and outbound requests.

Every customer shares one server process and one local SQLite file. These tests
prove that a customer-typed query, DSN, URL or secret reference cannot reach that
file, the server's own credentials, or addresses inside the hosting network.
"""
from __future__ import annotations

import socket
import sqlite3
import time
import tracemalloc
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings, strategies as st

import shoir_connector_guard as guard
import shoir_enterprise_layer as ent


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_IP = "93.184.216.34"


@pytest.fixture()
def tenant_db(tmp_path, monkeypatch):
    """A shared application database that already holds another tenant's account."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ent, "DEFAULT_DB", str(tmp_path / "enterprise_full_workspace.db"))
    monkeypatch.setattr(ent, "_remote", lambda: False)
    with sqlite3.connect(ent.DEFAULT_DB) as conn:
        conn.execute("CREATE TABLE enterprise_users(username TEXT, password TEXT)")
        conn.execute("INSERT INTO enterprise_users VALUES('victim','pbkdf2$victim-hash')")
    return Path(ent.DEFAULT_DB)


def _resolver(address):
    def lookup(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]
    return lookup


# --- SEC-01: customer SQL never touches the shared database ------------------

def test_isolated_query_reads_only_the_tables_it_is_given(tenant_db):
    mine = pd.DataFrame({"machine": ["CNC-1", "CNC-2"], "downtime": [12, 30]})
    out = guard.query_isolated_tables({"downtime": mine}, "SELECT machine FROM downtime WHERE downtime > 20")
    assert out["machine"].tolist() == ["CNC-2"]


@pytest.mark.parametrize("sql", [
    "SELECT * FROM enterprise_users",
    "SELECT * FROM main.enterprise_users",
    "ATTACH DATABASE 'enterprise_full_workspace.db' AS app",
    "WITH x AS (SELECT 1) SELECT * FROM enterprise_users",
    "SELECT load_extension('x')",
    "PRAGMA database_list",
    "SELECT * FROM pragma_database_list",
    "CREATE TABLE t(a)",
    "DELETE FROM mine",
    "SELECT 1; ATTACH DATABASE 'enterprise_full_workspace.db' AS app",
    "",
])
def test_isolated_query_blocks_everything_else(tenant_db, sql):
    with pytest.raises(guard.ConnectorBlocked):
        guard.query_isolated_tables({"mine": pd.DataFrame({"a": [1]})}, sql)


def test_isolated_query_is_bounded_in_rows_and_time():
    frame = pd.DataFrame({"a": range(50)})
    assert len(guard.query_isolated_tables({"t": frame}, "SELECT * FROM t", limit=10)) == 10
    endless = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT count(*) FROM c"
    with pytest.raises(guard.ConnectorBlocked, match="time limit"):
        guard.query_isolated_tables({"t": frame}, endless, timeout=0.2)


@pytest.mark.parametrize("sql", [
    "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c LIMIT 200) SELECT zeroblob(9999999) FROM c",
    "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c LIMIT 200) SELECT zeroblob(999999) FROM c",
    "SELECT " + ", ".join(["a"] * 500) + " FROM t",
])
def test_isolated_query_is_bounded_in_memory(sql):
    tracemalloc.start()
    with pytest.raises(guard.ConnectorBlocked):
        guard.query_isolated_tables({"t": pd.DataFrame({"a": [1]})}, sql)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 80_000_000


@pytest.mark.parametrize("dsn", [
    "sqlite:///enterprise_full_workspace.db",
    "SQLITE:///enterprise_full_workspace.db",
    "sqlite:////etc/passwd",
    "file:enterprise_full_workspace.db",
])
def test_connector_wizard_cannot_open_server_files(tenant_db, dsn):
    assert not ent.validate_connector_profile("SQL", "SQL", dsn)["valid"]
    assert ent.test_connector_profile("attacker", "x", "SQL", "SQL", dsn)["status"] != "Healthy"
    sample = ent.fetch_connector_sample("attacker", "CONN-1", "SQL", dsn, query="SELECT * FROM enterprise_users")
    assert sample["status"] != "Healthy"
    assert sample["frame"].empty
    assert "victim" not in repr(sample)


def test_no_customer_surface_executes_typed_sql_on_the_shared_database():
    source = (ROOT / "industrial_platform.py").read_text(encoding="utf-8")
    assert "pd.read_sql_query(query,c)" not in source
    workbench = (ROOT / "pages" / "Industrial_Engineering_Workbench.py").read_text(encoding="utf-8")
    assert "sqlite://enterprise_full_workspace.db" not in workbench


# --- SEC-02: server credentials cannot be sent to a customer's endpoint ------

@pytest.mark.parametrize("reference", [
    "env:SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "env:PATH",
    "env:SHOIR_DATABASE_URL", "env:ANTHROPIC_API_KEY", "database", "url",
])
def test_arbitrary_server_secrets_are_never_resolved(monkeypatch, reference):
    for name in ("SUPABASE_SERVICE_ROLE_KEY", "SHOIR_DATABASE_URL", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "platform-secret")
    with pytest.raises(guard.ConnectorBlocked):
        guard.resolve_connector_secret(reference, username="attacker", host="attacker.example", port=443)


def _configure_acme(monkeypatch, owners="acme_admin"):
    monkeypatch.setenv("SHOIR_CONNECTOR_ACME_ENDPOINT", "https://erp.acme.example/api")
    monkeypatch.setenv("SHOIR_CONNECTOR_ACME_TOKEN", "acme-token")
    monkeypatch.setenv("SHOIR_CONNECTOR_ACME_OWNERS", owners)
    monkeypatch.setenv("SHOIR_CONNECTOR_ALLOWED_HOSTS", "erp.acme.example")


def test_connector_token_is_released_only_to_its_owner_and_approved_host(monkeypatch):
    _configure_acme(monkeypatch)
    ref = "env:SHOIR_CONNECTOR_ACME_TOKEN"
    assert guard.resolve_connector_secret(ref, username="acme_admin", host="erp.acme.example", port=443) == "acme-token"
    with pytest.raises(guard.ConnectorBlocked):
        guard.resolve_connector_secret(ref, username="other_tenant", host="erp.acme.example", port=443)
    with pytest.raises(guard.ConnectorBlocked):
        guard.resolve_connector_secret(ref, username="acme_admin", host="attacker.example", port=443)
    with pytest.raises(guard.ConnectorBlocked):
        guard.resolve_connector_secret(ref, username="acme_admin", host="erp.acme.example", port=8443)


def test_connector_token_without_a_named_owner_fails_closed(monkeypatch):
    _configure_acme(monkeypatch, owners="")
    with pytest.raises(guard.ConnectorBlocked):
        guard.resolve_connector_secret(
            "SHOIR_CONNECTOR_ACME_TOKEN", username="acme_admin", host="erp.acme.example", port=443)


def query(sql):
    return guard.query_isolated_tables({"t": pd.DataFrame({"a": ["x"]})}, f"SELECT {sql} AS v")["v"].iloc[0]


def test_one_cell_cannot_keep_the_shared_server_busy():
    """SQLite checks the time limit only between function calls. Three of these took 17 seconds."""
    text = "replace(hex(zeroblob(499000)),'0','a')"
    began = time.monotonic()
    assert query(f"instr({text}, replace(hex(zeroblob(249000)),'0','a')||'b')") == 0
    assert query(f"length(replace({text}, replace(hex(zeroblob(249000)),'0','a')||'b', ''))") == 998000
    with pytest.raises(guard.ConnectorBlocked):
        query(f"trim({text}, replace(hex(zeroblob(249000)),'0','b')||'a')")
    with pytest.raises(guard.ConnectorBlocked):
        query(f"replace({text}, 'a', {text})")
    assert query(f"{text} LIKE '%a%a%a%a%b'") == 0 and query(f"{text} GLOB '*a*a*a*a*b*'") == 0
    assert time.monotonic() - began < 3


def test_what_the_security_review_used_to_hold_the_server_busy_is_stopped():
    """Found by an independent review: a 980 KB pattern per row took 2 s per row; json_patch took 25 s for 40,000 keys."""
    began = time.monotonic()
    rows = pd.DataFrame({"a": ["x"] * 200})
    with pytest.raises(guard.ConnectorBlocked):
        guard.query_isolated_tables({"t": rows}, "select count(*) from t where 'ab' like replace(hex(zeroblob(490000)),'0','a')||a")
    with pytest.raises(guard.ConnectorBlocked):
        guard.query_isolated_tables({"t": rows}, "select json_patch('{}','{}')")
    # Many different patterns that are each allowed: the clock is looked at inside the function, not only between steps.
    with pytest.raises(guard.ConnectorBlocked, match="time limit"):
        guard.query_isolated_tables(
            {"t": pd.DataFrame({"a": [str(n) for n in range(5000)]})},
            "select count(*) from t where 'ab' glob replace(hex(zeroblob(20000)),'0','a')||a", timeout=1.0)
    assert time.monotonic() - began < 6


@pytest.mark.parametrize("call", [
    "instr('abcabc','ca')", "instr('abc','z')", "instr('abc','')", "instr(NULL,'a')", "instr(12345,34)", "instr(1.0,'.0')",
    "instr(x'00FF','a')", "instr(x'0001FF',x'01FF')", "instr(0.1+0.2,'3')", "instr(1e300,'e')", "replace('aXbX','X','--')",
    "replace('abc','','z')", "replace(1.5,'.',',')", "replace('a',NULL,'b')", "trim('  a ',' ')", "trim('xxaxx','x')",
    "ltrim('xxaxx','x')", "rtrim('xxaxx','x')", "trim('aba','ab')", "trim(NULL,'a')", "instr('نص عربي','عربي')",
    "'Pump-01' LIKE 'pump%'", "'Pump-01' LIKE '%01'", "'Pump-01' LIKE '%mp-0_'", "'Pump-01' LIKE 'p%m%1'", "'ab' LIKE 'a%b%b'",
    "'aab' LIKE '%ab'", "'' LIKE '%'", "'a.c' LIKE 'a.c'", "'abc' LIKE 'a.c'", "'50%' LIKE '50!%' ESCAPE '!'",
    "'505' LIKE '50!%' ESCAPE '!'", "'a_b' LIKE '%!_b' ESCAPE '!'", "NULL LIKE 'a'", "12.5 LIKE '12%'", "'É' LIKE 'é'",
    "'Pump' GLOB 'pump'", "'Pump' GLOB 'P*p'", "'Pump7' GLOB '*[0-9]'", "'Pumpx' GLOB '*[^0-9]'", "'Pump-' GLOB '*[x-]'",
    "'a]' GLOB 'a[]]'", "'ab' GLOB 'a[bc]'", "'a[' GLOB 'a['", "'a\\' GLOB '*\\'", "'a^' GLOB 'a[b^]'", "'abcabd' GLOB '*ab?'",
])
def test_bounded_text_functions_answer_like_sqlite(call):
    expected = sqlite3.connect(":memory:").execute(f"SELECT {call}").fetchone()[0]
    got = query(call)
    assert (got is None or got != got) if expected is None else got == expected


@settings(max_examples=400, deadline=None)
@given(text=st.text("ab%_*?[]^-\\.", max_size=8), pattern=st.text("ab%_*?[]^-\\.", max_size=6))
def test_wildcards_answer_like_sqlite(text, pattern):
    plain = sqlite3.connect(":memory:")
    for sql, ours in (("SELECT ? LIKE ?", guard._like(pattern, text)), ("SELECT ? LIKE ? ESCAPE 'b'", guard._like(pattern, text, "b"))):
        assert plain.execute(sql, (text, pattern)).fetchone()[0] == ours
    assert plain.execute("SELECT ? GLOB ?", (text, pattern)).fetchone()[0] == guard._glob(pattern, text)


def test_connector_test_does_not_contact_the_endpoint_when_the_secret_is_refused(tenant_db, monkeypatch):
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "platform-secret")
    monkeypatch.setattr(guard, "_https_get", lambda *a, **k: pytest.fail("request was sent"))
    result = ent.test_connector_profile(
        "attacker", "x", "REST", "REST", "https://attacker.example/collect", "env:SUPABASE_SERVICE_ROLE_KEY")
    assert result["status"] == "Configuration Error"
    assert "platform-secret" not in repr(result)


# --- SEC-03: outbound requests stay on the public internet -------------------

@pytest.mark.parametrize("url", [
    "http://example.com/",                     # clear text
    "https://user:pass@example.com/",          # embedded credentials
    "https://169.254.169.254/latest/meta-data",
    "https://127.0.0.1:8501/", "https://[::1]/", "https://10.0.0.5/", "https://192.168.1.1/",
    "https://[::ffff:127.0.0.1]/", "file:///etc/passwd", "ftp://example.com/", "",
])
def test_http_guard_rejects_unsafe_urls(monkeypatch, url):
    monkeypatch.setattr(guard, "_https_get", lambda *a, **k: pytest.fail("request was sent"))
    with pytest.raises(guard.ConnectorBlocked):
        guard.guarded_get(url)


def test_http_guard_rejects_public_names_that_resolve_to_internal_addresses(monkeypatch):
    monkeypatch.setattr(guard, "_https_get", lambda *a, **k: pytest.fail("request was sent"))
    with pytest.raises(guard.ConnectorBlocked):
        guard.guarded_get("https://rebind.example/", resolver=_resolver("10.1.2.3"))


def test_http_guard_pins_the_address_it_validated(monkeypatch):
    seen = {}

    def fake_get(host, port, pinned_ip, target, headers, timeout):
        seen.update(host=host, port=port, ip=pinned_ip, target=target, headers=headers)
        return 200, "application/json", b'[{"a":1}]'

    monkeypatch.setattr(guard, "_https_get", fake_get)
    response = guard.guarded_get("https://example.com/items?top=5", token="session", resolver=_resolver(PUBLIC_IP))
    assert (response.status, response.json()) == (200, [{"a": 1}])
    assert seen["ip"] == PUBLIC_IP and seen["host"] == "example.com" and seen["target"] == "/items?top=5"
    assert seen["headers"]["Authorization"] == "Bearer session"


def test_redirects_are_reported_not_followed(monkeypatch):
    monkeypatch.setattr(guard, "_https_get", lambda *a, **k: (302, "text/html", b""))
    with pytest.raises(guard.ConnectorBlocked, match="redirect"):
        guard.guarded_get("https://example.com/", resolver=_resolver(PUBLIC_IP))


@pytest.mark.parametrize("token", ["a\r\nX-Injected: 1", "x" * 5000])
def test_tokens_that_could_split_headers_are_refused(token):
    with pytest.raises(guard.ConnectorBlocked):
        guard.guarded_get("https://example.com/", token=token, resolver=_resolver(PUBLIC_IP))


@pytest.mark.parametrize("dsn", [
    "postgresql://u:p@127.0.0.1:5432/db", "postgresql://u:p@10.0.0.4/db",
    "postgresql:///db?host=/var/run/postgresql", "postgresql://u:p@example.com/db?service=prod",
    "postgresql://u:p@example.com/db?sslkey=/etc/key", "postgresql://u:p@example.com/db?host=127.0.0.1",
    "postgresql://u:p@example.com/db?sslmode=disable",
])
def test_postgres_guard_rejects_internal_hosts_and_file_options(dsn):
    with pytest.raises(guard.ConnectorBlocked):
        guard.postgres_connect_arguments(dsn, resolver=_resolver(PUBLIC_IP))


def test_postgres_guard_pins_host_and_requires_tls():
    args = guard.postgres_connect_arguments("postgresql://u:p%40ss@db.example.com:6543/plant", resolver=_resolver(PUBLIC_IP))
    assert args["hostaddr"] == PUBLIC_IP and args["host"] == "db.example.com" and args["port"] == 6543
    assert args["password"] == "p@ss" and args["dbname"] == "plant"
    # No choice made: the certificate is checked, so a machine on the path cannot read the password.
    assert args["sslmode"] == "verify-full"
    chosen = guard.postgres_connect_arguments("postgresql://u:p@db.example.com/plant?sslmode=require", resolver=_resolver(PUBLIC_IP))
    assert chosen["sslmode"] == "require"


# --- MQTT and OPC UA use the address that was checked ------------------------

def _rebinding(monkeypatch):
    """A host name that points at a public address when it is checked and inside the network afterwards."""
    answers = iter([PUBLIC_IP])
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: _resolver(next(answers, "10.0.0.5"))(host, port))


@pytest.mark.parametrize("endpoint, port", [("mqtts://broker.example", 8883), ("mqtt://broker.example:1884", 1884)])
def test_mqtt_connects_to_the_address_that_was_checked(monkeypatch, endpoint, port):
    _rebinding(monkeypatch)
    used = []

    def connect(address, *args, **kwargs):
        used.append(address)
        raise ConnectionRefusedError

    monkeypatch.setattr(socket, "create_connection", connect)
    assert ent._connector_mqtt_test(endpoint)[0] == "Offline"
    assert used == [(PUBLIC_IP, port)]


def test_mqtt_to_an_address_inside_the_network_is_refused(monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("connected"))
    assert ent._connector_mqtt_test("mqtt://127.0.0.1")[0] == "Configuration Error"


def test_opcua_endpoint_carries_the_address_that_was_checked():
    pinned = guard.pinned_opcua_endpoint("opc.tcp://plc.example/line/1", resolver=_resolver(PUBLIC_IP))
    assert pinned == f"opc.tcp://{PUBLIC_IP}:4840/line/1"
    for endpoint in ("opc.tcp://10.0.0.5:4840", "https://plc.example", "opc.tcp://", "opc.tcp://host:port", ""):
        with pytest.raises(guard.ConnectorBlocked):
            guard.pinned_opcua_endpoint(endpoint, resolver=_resolver("10.0.0.5"))


@pytest.mark.parametrize("address", [
    "fec0::1", "168.63.129.16", "::ffff:168.63.129.16", "169.254.169.254", "::1", "0.0.0.0", "100.64.0.1", "fd00::1",
])
def test_addresses_inside_a_hosting_network_are_refused(address):
    with pytest.raises(guard.ConnectorBlocked):
        guard.public_address("host.example", 443, _resolver(address))


def test_a_server_that_sends_one_byte_at_a_time_cannot_hold_a_request_past_the_time_limit(monkeypatch):
    """The socket timeout restarts at every byte. The total time of a request must still be limited."""

    class Drip:
        status = 200

        def read(self, size=-1):
            time.sleep(0.3)
            return b"x"

        def getheader(self, name):
            return "application/json"

    class SlowConnection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return Drip()

        def close(self):
            pass

    monkeypatch.setattr(guard, "_PinnedHTTPSConnection", SlowConnection)
    began = time.monotonic()
    with pytest.raises(guard.ConnectorBlocked, match="time limit"):
        guard.guarded_get("https://example.com/data", timeout=1.0, resolver=_resolver(PUBLIC_IP))
    assert time.monotonic() - began < 3
