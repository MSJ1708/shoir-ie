"""REST and OData connectors against a real HTTPS server on this machine: a real socket, certificate and answer.

Only the look-up of the public address is replaced, because the connector rightly refuses an address on this machine.
"""
from __future__ import annotations

import http.server
import json
import shutil
import ssl
import subprocess
import threading

import pytest

import shoir_connector_guard as guard
import shoir_enterprise_layer as ent

HOST = "api.example.com"
ROWS = [{"Order": number, "Qty": 10 * number} for number in range(1, 6)]
ANSWERS = {
    "/orders": (200, {}, ROWS),
    "/counted": (200, {}, {"data": ROWS, "total": 5}),
    "/paged": (200, {"Link": '</paged?page=2>; rel="next"'}, ROWS),
    "/odata/Orders": (200, {}, {"@odata.context": "$metadata#Orders", "value": ROWS}),
    "/odata/Many": (200, {}, {"@odata.context": "$metadata#Orders", "value": ROWS, "@odata.nextLink": "Many?$skip=5"}),
    "/moved": (302, {"Location": "https://elsewhere.example.com/"}, {}),
    "/broken": (500, {}, {"error": "no"}),
}
pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl to make a certificate")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.seen.append((self.path, self.headers.get("Host"), self.headers.get("Authorization")))
        status, headers, answer = ANSWERS[self.path]
        body = json.dumps(answer).encode()
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", "Content-Length": str(len(body)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, *_):
        """A refused certificate ends the handshake. That is what one test is about, so it is not printed."""


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    folder = tmp_path_factory.mktemp("certificate")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={HOST}", "-addext", f"subjectAltName=DNS:{HOST}",
                    "-keyout", str(folder / "key.pem"), "-out", str(folder / "cert.pem")], check=True, capture_output=True)
    return folder


@pytest.fixture
def server(certificate, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate / "cert.pem", certificate / "key.pem")
    running = Server(("127.0.0.1", 0), Handler)
    running.seen = []
    running.socket = context.wrap_socket(running.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    monkeypatch.setattr(guard, "public_address", lambda *_, **__: "127.0.0.1")
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate / "cert.pem"))
    yield running
    running.shutdown()
    running.server_close()


def sample(server, path, protocol="REST", host=HOST, **options):
    return ent.fetch_connector_sample("tenant-a", "CONN-1", protocol, f"https://{host}:{server.server_port}{path}", timeout=5, **options)


@pytest.mark.parametrize("path, protocol, whole", [
    ("/orders", "REST", False), ("/orders", "HTTPS", False), ("/counted", "REST", True), ("/paged", "REST", False), ("/odata/Orders", "ODATA", True), ("/odata/Many", "ODATA", False),
])
def test_records_are_read_and_a_first_page_is_named(server, path, protocol, whole):
    result = sample(server, path, protocol)
    assert result["status"] == "Healthy", result["detail"]
    assert result["frame"]["Qty"].tolist() == [10, 20, 30, 40, 50] and result["complete"] is whole
    assert server.seen[0][:2] == (path, f"{HOST}:{server.server_port}")


@pytest.mark.parametrize("path, word", [("/moved", "redirect"), ("/broken", "500")])
def test_a_redirect_and_a_failure_give_no_data(server, path, word):
    result = sample(server, path)
    assert result["status"] == "Read Error" and result["records"] == 0 and word in result["detail"] and len(server.seen) == 1


def test_a_certificate_of_another_name_is_refused(server):
    result = sample(server, "/orders", host="other.example.com")
    assert result["records"] == 0 and "certificate" in result["detail"] and not server.seen


def test_an_unknown_issuer_is_refused(server, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE")
    result = sample(server, "/orders")
    assert result["records"] == 0 and "certificate" in result["detail"] and not server.seen
