"""The one check that a PostgreSQL test may run: only the database "shoir_test" on this machine."""
from __future__ import annotations

import os
from urllib.parse import urlparse

# libpq reads these beside the address, and they can send the connection somewhere else.
_REDIRECTING = ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")


def checked_parts(url: str):
    """The parts of the address. Raises ``AssertionError`` when the connection could reach another server or database."""
    parts = urlparse(url)
    assert parts.scheme in {"postgresql", "postgres"}, "Refusing: not a PostgreSQL address."
    assert parts.hostname in {"localhost", "127.0.0.1", "::1"}, "Refusing: not a server on this machine."
    assert parts.path == "/shoir_test", "Refusing: not the disposable shoir_test database."
    # "?host=", "?hostaddr=", "?dbname=" and "?service=" win over the address in front of them.
    assert not (parts.query or parts.params or parts.fragment or "?" in url or "#" in url), "Refusing: options after the address can change the server."
    changed = [name for name in _REDIRECTING if os.environ.get(name)]
    assert not changed, f"Refusing: {', '.join(changed)} can change the server."
    return parts
