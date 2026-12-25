"""The one check that a PostgreSQL test may run: only the database "shoir_test" on this machine."""
from __future__ import annotations

import os
import re
from urllib.parse import urlparse

_ALLOWED = re.compile(r"postgres(?:ql)?://(?:[^/@?#,\s:]+(?::[^/@?#,\s:]*)?@)?(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?/shoir_test")
# libpq reads these beside the address, and they can send the connection somewhere else.
_REDIRECTING = ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")


def checked_parts(url: str):
    """The parts of the address. Raises ``AssertionError`` when the connection could reach another server or database."""
    # Exactly one server and no options. libpq also takes a list of servers, and "?host=" wins over the address before it.
    assert _ALLOWED.fullmatch(url), "Refusing: only postgresql://user:password@localhost:port/shoir_test on this machine."
    changed = [name for name in _REDIRECTING if os.environ.get(name)]
    assert not changed, f"Refusing: {', '.join(changed)} can change the server."
    return urlparse(url)
