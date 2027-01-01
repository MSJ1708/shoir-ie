"""The refusals of the REST connector that keep a request away from internal networks. Stand-ins only, no network."""
import http.client
import ipaddress
import json
import socket
import ssl

import pytest

import shoir_rest_connector as connector


def refused(call, status, *args, **kwargs):
    with pytest.raises(connector.ConnectorFailure) as raised:
        call(*args, **kwargs)
    assert raised.value.status == status, raised.value.remediation
    return raised.value


# --- names of the settings -------------------------------------------------------------


@pytest.mark.parametrize("endpoint_env, credential_env, text", [
    ("PLANT_ENDPOINT", "PLANT_TOKEN", "server-side SHOIR_CONNECTOR_<NAME>_ENDPOINT"),
    ("SHOIR_CONNECTOR_plant_ENDPOINT", "SHOIR_CONNECTOR_plant_TOKEN", "server-side SHOIR_CONNECTOR_<NAME>_ENDPOINT"),
    ("SHOIR_CONNECTOR_PLANT_ENDPOINT", "SHOIR_CONNECTOR_OTHER_TOKEN", "matching SHOIR_CONNECTOR_<NAME>_TOKEN"),
    ("SHOIR_CONNECTOR_PLANT_ENDPOINT", "", "matching SHOIR_CONNECTOR_<NAME>_TOKEN"),
])
def test_a_profile_may_only_name_its_own_settings(endpoint_env, credential_env, text):
    error = refused(connector._profile_env_names, "CONFIGURATION_INVALID", {"name": "P", "endpoint_env": endpoint_env, "credential_env": credential_env})
    assert text in error.remediation
    assert connector._profile_env_names({"name": "  P  ", "endpoint_env": "SHOIR_CONNECTOR_PLANT_ENDPOINT", "credential_env": "SHOIR_CONNECTOR_PLANT_TOKEN"}) == ("P", "SHOIR_CONNECTOR_PLANT", "SHOIR_CONNECTOR_PLANT_TOKEN")


# --- list of approved hosts ------------------------------------------------------------


def test_the_host_list_is_exact_and_normalised():
    # "Example.Test." is the same host as "example.test"; the default port is 443; "münchen.test" is written in IDNA.
    assert connector._parse_allowlisted_hosts("Example.Test., a.test:8443 ,\nb.test") == {("example.test", 443), ("a.test", 8443), ("b.test", 443)}
    assert connector._parse_allowlisted_hosts("münchen.test") == {("xn--mnchen-3ya.test", 443)}
    assert connector._parse_allowlisted_hosts("203.0.113.9:444") == {("203.0.113.9", 444)}


@pytest.mark.parametrize("raw, text", [
    ("", "explicit comma-separated"), (" , ", "explicit comma-separated"),
    ("*.example.test", "not wildcards or URLs"), ("https://a.test", "not wildcards or URLs"), ("a.test/path", "not wildcards or URLs"), ("user@a.test", "not wildcards or URLs"),
    ("a.test:99999", "invalid host or port"), ("a.test:0", "port is invalid"), ("a.test:x", "invalid host or port"),
    (":443", "without a path or credentials"), ("a.test?x=1", "without a path or credentials"), ("a.test#top", "without a path or credentials"),
    (("a" * 64) + ".test", "not valid IDNA"),
])
def test_a_host_list_that_is_not_exact_is_refused(raw, text):
    assert text in refused(connector._parse_allowlisted_hosts, "CONFIGURATION_INVALID", raw).remediation


# --- approved private networks ---------------------------------------------------------


@pytest.mark.parametrize("raw, text", [
    ("10.0.0.1/8", "invalid CIDR"), ("not-a-network", "invalid CIDR"),
    ("127.0.0.0/8", "loopback, link-local, multicast and reserved ranges are prohibited"),
    ("8.8.8.0/24", "loopback, link-local, multicast and reserved ranges are prohibited"),
    ("0.0.0.0/8", "overlaps a prohibited network range"),
    ("fd00:ec2::/32", "includes a prohibited cloud-metadata address"),
])
def test_a_private_network_list_that_could_reach_a_cloud_service_is_refused(raw, text):
    assert text in refused(connector._parse_approved_private_cidrs, "CONFIGURATION_INVALID", raw).remediation


def test_a_private_network_that_is_approved_by_name_is_kept():
    assert connector._parse_approved_private_cidrs("10.1.0.0/16, 192.168.5.0/24 fd12:3456::/48") == tuple(
        ipaddress.ip_network(text) for text in ("10.1.0.0/16", "192.168.5.0/24", "fd12:3456::/48"))
    assert connector._parse_approved_private_cidrs("  ") == ()


# --- addresses ---------------------------------------------------------------------------


@pytest.mark.parametrize("address, allowed", [
    ("8.8.8.8", True), ("2001:4860:4860::8888", True),
    ("169.254.169.254", False), ("100.100.100.200", False), ("168.63.129.16", False), ("fd00:ec2::254", False),
    ("127.0.0.1", False), ("0.0.0.0", False), ("224.0.0.1", False), ("fe80::1", False), ("::1", False),
    ("100.64.0.1", False),  # Shared address space is neither public nor private.
    ("fec0::1", False),  # Site-local IPv6 is counted as global by the standard library, so it has its own check.
    ("10.0.0.5", False), ("fd12:3456::5", False),
    # An IPv4 address inside an IPv6 one is the IPv4 address.
    ("::ffff:169.254.169.254", False), ("::ffff:127.0.0.1", False), ("::ffff:8.8.8.8", True),
    ("64:ff9b::a9fe:a9fe", False), ("64:ff9b::7f00:1", False), ("64:ff9b::808:808", True),
    ("2002:a9fe:a9fe::", False), ("2002:808:808::", True),
])
def test_which_addresses_a_request_may_reach(address, allowed):
    assert connector._ip_permitted(ipaddress.ip_address(address), ()) is allowed


def test_a_private_address_needs_a_network_that_was_approved_for_that_kind():
    approved = connector._parse_approved_private_cidrs("10.1.0.0/16")
    assert connector._ip_permitted(ipaddress.ip_address("10.1.2.3"), approved)
    assert not connector._ip_permitted(ipaddress.ip_address("10.2.0.1"), approved)
    assert not connector._ip_permitted(ipaddress.ip_address("fd12:3456::5"), approved), "an IPv4 network does not approve IPv6"
    assert connector._ip_permitted(ipaddress.ip_address("::ffff:10.1.2.3"), approved)


def record(address):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))


def test_names_are_resolved_once_and_checked_as_a_whole():
    def known(*addresses):
        return lambda *a, **k: [record(address) for address in addresses]

    pin = connector._resolve_pinned_ip
    refused(pin, "DESTINATION_BLOCKED", "203.0.113.9", 443, ())  # Documentation space is not a public address, and no network was approved for it.
    refused(pin, "DESTINATION_BLOCKED", "169.254.169.254", 443, ())
    assert pin("203.0.113.9", 443, (ipaddress.ip_network("203.0.113.0/24"),)) == "203.0.113.9"
    assert pin("8.8.4.4", 443, ()) == "8.8.4.4", "an address written as the host is used as it is"
    assert pin("h.test", 443, (), resolver=known("8.8.8.8", "8.8.8.8", "1.1.1.1")) == "8.8.8.8", "the first address is used; repeats count once"
    assert pin("h.test", 443, (), resolver=lambda *a, **k: [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:4860:4860::8888%eth0", 443, 0, 0))]) == "2001:4860:4860::8888"
    # One bad address among good ones blocks the name.
    refused(pin, "DESTINATION_BLOCKED", "h.test", 443, (), resolver=known("8.8.8.8", "169.254.169.254"))
    # Records that are not addresses are left out; if nothing is left the name is refused.
    junk = lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("not-an-address", 443)), (socket.AF_INET, 0, 0, "", ()), (socket.AF_INET, 0, 0, "")]  # noqa: E731
    assert "no usable addresses" in refused(pin, "DESTINATION_BLOCKED", "h.test", 443, (), resolver=junk).remediation
    mixed = lambda *a, **k: [(socket.AF_INET, 0, 0, "", ("nope", 443)), record("8.8.8.8")]  # noqa: E731
    assert pin("h.test", 443, (), resolver=mixed) == "8.8.8.8"
    # Sixteen addresses are allowed, seventeen are too many.
    many = lambda count: known(*[f"8.8.{n // 200}.{n % 200 + 1}" for n in range(count)])  # noqa: E731
    assert pin("h.test", 443, (), resolver=many(16)) == "8.8.0.1"
    refused(pin, "DESTINATION_BLOCKED", "h.test", 443, (), resolver=many(17))
    refused(pin, "DESTINATION_BLOCKED", "h.test", 443, (), resolver=known())


@pytest.mark.parametrize("failure", [socket.gaierror("no such name"), TimeoutError("slow"), OSError("down")])
def test_a_name_that_cannot_be_resolved_is_a_failed_connection(failure):
    def lookup(*a, **k):
        raise failure

    assert "could not be resolved" in refused(connector._resolve_pinned_ip, "CONNECTION_FAILED", "h.test", 443, (), resolver=lookup).remediation


# --- paths and endpoint ------------------------------------------------------------------


@pytest.mark.parametrize("path", ["", "  ", "/abs", "\\win", "a?x=1", "a#b", "a//b", "../x", "a/../b", "a/./b", "a b", "ä", "x" * 257, "a\nb"])
def test_a_path_must_be_short_and_relative(path):
    assert "short, relative path" in refused(connector._validated_path, "CONFIGURATION_INVALID", path, "read path").remediation


def test_a_good_path_is_kept():
    assert connector._validated_path(" api/v1/items.json ", "read path") == "api/v1/items.json"
    assert connector._validated_path("x" * 256, "read path") == "x" * 256


HOSTS = {("plant.example.test", 443), ("plant.example.test", 8443), ("xn--mnchen-3ya.test", 443)}


@pytest.mark.parametrize("raw, status, text", [
    ("", "CONFIGURATION_INVALID", "missing or exceeds"),
    ("https://plant.example.test/" + "a" * 2050, "CONFIGURATION_INVALID", "missing or exceeds"),
    ("https://plant.example.test:99999/", "CONFIGURATION_INVALID", "invalid hostname or port"),
    ("http://plant.example.test/", "CONFIGURATION_INVALID", "requires an HTTPS endpoint"),
    ("https://user:pw@plant.example.test/", "CONFIGURATION_INVALID", "requires an HTTPS endpoint"),
    ("https://plant.example.test/?x=1", "CONFIGURATION_INVALID", "requires an HTTPS endpoint"),
    ("https://plant.example.test/#x", "CONFIGURATION_INVALID", "requires an HTTPS endpoint"),
    ("https:///path", "CONFIGURATION_INVALID", "requires an HTTPS endpoint"),
    ("https://" + "a" * 64 + ".test/", "CONFIGURATION_INVALID", "not valid IDNA"),
    ("https://other.example.test/", "DESTINATION_BLOCKED", "exactly match"),
    ("https://plant.example.test:444/", "DESTINATION_BLOCKED", "exactly match"),
    ("https://plant.example.test/a//b", "CONFIGURATION_INVALID", "traversal syntax"),
    ("https://plant.example.test/a/../b", "CONFIGURATION_INVALID", "traversal syntax"),
    ("https://plant.example.test/a b", "CONFIGURATION_INVALID", "traversal syntax"),
])
def test_an_endpoint_must_be_exactly_the_approved_one(raw, status, text):
    assert text in refused(connector._safe_endpoint, status, raw, HOSTS).remediation


def test_an_approved_endpoint_is_normalised():
    assert connector._safe_endpoint("HTTPS://Plant.Example.Test./api/v1/", HOSTS)[1:] == ("plant.example.test", 443, "/api/v1")
    assert connector._safe_endpoint("https://plant.example.test:8443", HOSTS)[1:] == ("plant.example.test", 8443, "")
    assert connector._safe_endpoint("https://münchen.test/x", HOSTS)[1:] == ("xn--mnchen-3ya.test", 443, "/x")


# --- the request itself -------------------------------------------------------------------


class Answer:
    def __init__(self, status=200, headers=None, body=b"[]"):
        self.status, self.headers, self.body = status, headers or {}, body

    def getheader(self, name):
        return self.headers.get(name)

    def read(self, amount):
        return self.body[:amount]


def connection(answer=None, *, fail=None, seen=None):
    class Fake:
        closed = False

        def __init__(self, host, port, pinned_ip, timeout):
            self.args = (host, port, pinned_ip, timeout)
            if seen is not None:
                seen.append(self)

        def request(self, method, path, headers):
            self.sent = (method, path, headers)
            if fail:
                raise fail

        def getresponse(self):
            return answer

        def close(self):
            self.closed = True

    return Fake


def fetch(monkeypatch, answer=None, **how):
    monkeypatch.setattr(connector, "_PinnedHTTPSConnection", connection(answer, **how))
    return connector._get_response("plant.example.test", 443, "8.8.8.8", "/api/v1", "sample", "token-123", 5.0)


def test_a_request_is_a_get_with_the_token_and_the_answer_is_returned_as_it_is(monkeypatch):
    seen = []
    result = fetch(monkeypatch, Answer(200, {"Content-Type": " Application/JSON; charset=utf-8 ", "Content-Length": "2"}, b"[]"), seen=seen)
    assert result == (200, "application/json", b"[]")
    method, path, headers = seen[0].sent
    assert (method, path, headers["Authorization"], headers["Connection"]) == ("GET", "/api/v1/sample", "Bearer token-123", "close")
    assert seen[0].args == ("plant.example.test", 443, "8.8.8.8", 5.0) and seen[0].closed
    assert fetch(monkeypatch, Answer(204, {}, b""))[1:] == ("", b"")


@pytest.mark.parametrize("length", ["abc", "-5", "1.5", "1 000"])
def test_a_content_length_that_is_not_a_number_is_refused(monkeypatch, length):
    refused(fetch, "MALFORMED_RESPONSE", monkeypatch, Answer(200, {"Content-Length": length}))


def test_an_answer_that_is_too_large_is_refused_whatever_it_says_about_its_length(monkeypatch):
    limit = connector._MAX_RESPONSE_BYTES
    assert fetch(monkeypatch, Answer(200, {}, b"x" * limit))[2] == b"x" * limit
    refused(fetch, "RESPONSE_TOO_LARGE", monkeypatch, Answer(200, {}, b"x" * (limit + 1)))
    refused(fetch, "RESPONSE_TOO_LARGE", monkeypatch, Answer(200, {"Content-Length": "5"}, b"x" * (limit + 1)))
    refused(fetch, "RESPONSE_TOO_LARGE", monkeypatch, Answer(200, {"Content-Length": str(limit + 1)}, b"x"))


@pytest.mark.parametrize("failure, status", [
    (socket.timeout("slow"), "CONNECTION_FAILED_TIMEOUT"), (TimeoutError("slow"), "CONNECTION_FAILED_TIMEOUT"),
    (ssl.SSLCertVerificationError("bad certificate"), "TLS_VERIFICATION_FAILED"), (ssl.SSLError("handshake"), "TLS_VERIFICATION_FAILED"),
    (ConnectionResetError("reset"), "CONNECTION_FAILED"), (OSError("down"), "CONNECTION_FAILED"), (http.client.BadStatusLine("junk"), "CONNECTION_FAILED"),
])
def test_a_failed_request_gives_a_safe_status_and_closes_the_connection(monkeypatch, failure, status):
    seen = []
    error = refused(fetch, status, monkeypatch, Answer(), fail=failure, seen=seen)
    assert seen[0].closed and "token-123" not in error.remediation and str(failure) not in error.remediation


# --- what comes back to the screen ---------------------------------------------------------


def test_the_preview_is_short_and_hides_what_is_personal():
    deep = {"a": {"b": {"c": {"d": {"e": {"f": 1}}}}}}  # The value of "e" lies five levels down.
    assert connector._redacted_preview(deep) == {"a": {"b": {"c": {"d": {"e": "[TRUNCATED]"}}}}}
    assert connector._redacted_preview([1, 2, 3, 4, 5]) == [1, 2, 3]
    assert connector._redacted_preview("x" * 201) == "x" * 200 + "…" and connector._redacted_preview("x" * 200) == "x" * 200
    assert connector._redacted_preview({n: n for n in range(50)}).keys() == {str(n) for n in range(40)}
    assert connector._redacted_preview({"k" * 150: 1}) == {"k" * 100: 1}
    assert connector._redacted_preview({"station": object(), "ok": True, "n": None, "x": 1.5}) == {"station": "[UNSUPPORTED_VALUE]", "ok": True, "n": None, "x": 1.5}
    assert connector._redacted_preview({"Employee_Name": "x", "operator": "y", "lat": 1, "Latitude": 5, "Email": "e", "note": "n"}) == {
        "Employee_Name": "[REDACTED]", "operator": "[REDACTED]", "lat": 1, "Latitude": "[REDACTED]", "Email": "[REDACTED]", "note": "n"}
    assert connector._redacted_preview({"sensor": {"api_key": "k", "value": 3}}) == {"sensor": {"api_key": "[REDACTED]", "value": 3}}


# --- the whole check -----------------------------------------------------------------------


def settings(**more):
    values = {"SHOIR_CONNECTOR_PLANT_ENABLED": "yes", "SHOIR_CONNECTOR_PLANT_ENDPOINT": "https://plant.example.test/api/v1", "SHOIR_CONNECTOR_PLANT_TOKEN": "secret-token-never-return",
              "SHOIR_CONNECTOR_PLANT_HEALTH_PATH": "health", "SHOIR_CONNECTOR_PLANT_READ_PATH": "sample", "SHOIR_CONNECTOR_ALLOWED_HOSTS": "plant.example.test"}
    values.update(more)
    return lambda key: values.get(key, "")


PROFILE = {"name": "Synthetic", "protocol": "rest", "endpoint_env": "SHOIR_CONNECTOR_PLANT_ENDPOINT", "credential_env": "SHOIR_CONNECTOR_PLANT_TOKEN"}


def check(monkeypatch, config=None, **kwargs):
    monkeypatch.setattr(connector, "_resolve_pinned_ip", lambda *a, **k: "8.8.8.8")
    return connector.verify_readonly_rest_connector(PROFILE, config_reader=config or settings(), **kwargs)


@pytest.mark.parametrize("timeout, status, attempted", [("abc", "CONFIGURATION_INVALID", False), ("nan", "CONFIGURATION_INVALID", False), ("inf", "CONFIGURATION_INVALID", False),
                                                       ("0.4", "CONFIGURATION_INVALID", False), ("10.1", "CONFIGURATION_INVALID", False)])
def test_a_timeout_outside_half_a_second_to_ten_is_refused_before_any_request(monkeypatch, timeout, status, attempted):
    monkeypatch.setattr(connector, "_get_response", lambda *a: pytest.fail("no request may be made"))
    out = check(monkeypatch, settings(SHOIR_CONNECTOR_TIMEOUT_SECONDS=timeout))
    assert (out["status"], out["attempted"], out["connection_verified"]) == (status, attempted, False) and "0.5" in out["remediation"]


@pytest.mark.parametrize("timeout, expected", [("0.5", 0.5), ("10", 10.0), ("", 5.0)])
def test_the_timeout_that_is_used_is_the_one_that_was_set(monkeypatch, timeout, expected):
    used = []

    def get(host, port, pinned, base, path, token, seconds):
        used.append(seconds)
        return 200, "application/json", b"[]" if path == "sample" else b"{}"

    monkeypatch.setattr(connector, "_get_response", get)
    assert check(monkeypatch, settings(SHOIR_CONNECTOR_TIMEOUT_SECONDS=timeout))["status"] == "DATA_RETRIEVAL_VERIFIED" and used == [expected, expected]


def test_a_token_that_is_too_long_or_has_control_characters_is_refused(monkeypatch):
    monkeypatch.setattr(connector, "_get_response", lambda *a: pytest.fail("no request may be made"))
    for token in ("x" * 4097, "ab\x00cd", "ab\ncd", "ab\x7fcd"):
        out = check(monkeypatch, settings(SHOIR_CONNECTOR_PLANT_TOKEN=token))
        assert out["status"] == "CONFIGURATION_INVALID" and "size limit" in out["remediation"] and token not in json.dumps(out)


def test_an_answer_that_is_not_a_list_or_an_object_is_refused(monkeypatch):
    for body in (b"5", b'"text"', b"null", b"true"):
        monkeypatch.setattr(connector, "_get_response", lambda host, port, pinned, base, path, token, seconds, body=body: (200, "application/json", b"{}" if path == "health" else body))
        out = check(monkeypatch)
        assert out["status"] == "MALFORMED_RESPONSE" and "object or list" in out["remediation"] and out["data_retrieval_verified"] is False
    monkeypatch.setattr(connector, "_get_response", lambda host, port, pinned, base, path, token, seconds: (200, "application/json", b"{}" if path == "health" else b"\xff\xfe"))
    assert check(monkeypatch)["status"] == "MALFORMED_RESPONSE"


def test_a_failure_nobody_expected_is_reported_by_its_kind_and_never_by_its_text(monkeypatch):
    def boom(*a):
        raise RuntimeError("secret-token-never-return at https://plant.example.test/api/v1")

    monkeypatch.setattr(connector, "_get_response", boom)
    out = check(monkeypatch)
    assert (out["status"], out["error_code"], out["connection_verified"], out["data_retrieval_verified"]) == ("CONNECTION_FAILED", "RuntimeError", False, False)
    assert out["attempted"] is True and "secret-token-never-return" not in json.dumps(out) and "plant.example.test" not in json.dumps(out)


def test_the_wrong_protocol_and_a_disabled_connector_make_no_request(monkeypatch):
    monkeypatch.setattr(connector, "_get_response", lambda *a: pytest.fail("no request may be made"))
    assert connector.verify_readonly_rest_connector({**PROFILE, "protocol": "OPC-UA"}, config_reader=settings())["status"] == "CONFIGURATION_INVALID"
    for flag in ("", "no", "false", "0", "disabled"):
        out = connector.verify_readonly_rest_connector(PROFILE, config_reader=settings(SHOIR_CONNECTOR_PLANT_ENABLED=flag))
        assert (out["status"], out["attempted"]) == ("DISABLED_OR_REVOKED", False)
    for flag in ("TRUE", " 1 ", "Enabled"):
        assert connector.verify_readonly_rest_connector(PROFILE, config_reader=settings(SHOIR_CONNECTOR_PLANT_ENABLED=flag, SHOIR_CONNECTOR_PLANT_TOKEN=""))["status"] == "NOT_CONFIGURED"
