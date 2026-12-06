"""Fail-closed runtime Git build identity for staging acceptance."""
from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path


_FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


@lru_cache(maxsize=1)
def get_deployed_commit_sha() -> str | None:
    """Return the exact checked-out Git commit, or None when it cannot be proven."""
    repository_root = Path(__file__).resolve().parent
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=repository_root,
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    sha = completed.stdout.strip().lower()
    return sha if _FULL_SHA.fullmatch(sha) else None
