"""Open a SHOIR-IE module in the real app, signed in as a synthetic user, with no network."""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import durable_account_store  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

CALLS: list[tuple[str, dict]] = []


def _fake_edge_call(action, payload=None):
    CALLS.append((action, dict(payload or {})))
    if action == "workspace_load":
        return {"ok": True, "state_json": None, "updated_at": None}
    return {"ok": True}


def open_module(name: str, tier: str = "Enterprise Plus Tier", user: str = "synthetic-user", section: str | None = None) -> AppTest:
    """Run app.py in a temporary directory with the named module open."""
    from shoir_application_shell import _module_target_section

    durable_account_store._edge_call = _fake_edge_call
    os.chdir(tempfile.mkdtemp(prefix="shoir-app-check-"))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    for key, value in {
        "authenticated": True, "current_user": user, "user_tier": tier, "user_role": "User",
        "remote_session_token": "synthetic-token", "subscription_expires_at": "2099-01-01T00:00:00+00:00",
        "_shoir_requested_module": name,
        "shoir_shell_section": section or _module_target_section(name),
    }.items():
        at.session_state[key] = value
    return at.run()


def report(at: AppTest) -> None:
    print("module:", at.session_state["selected_module"])
    print("exceptions:", [e.value for e in at.exception])
    for kind in ("error", "warning", "success"):
        print(f"{kind}:", [str(e.value)[:160] for e in getattr(at, kind)])
    print("metrics:", [(m.label, m.value) for m in at.metric])
    print("tabs:", [t.label for t in at.tabs])
    print("buttons:", [b.key or b.label for b in at.button if not str(b.key or "").startswith("shoir_")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module")
    parser.add_argument("--tier", default="Enterprise Plus Tier")
    parser.add_argument("--click", metavar="KEY", help="press this button, then report again")
    options = parser.parse_args()
    app = open_module(options.module, options.tier)
    report(app)
    if options.click:
        app.button(key=options.click).click().run()
        print("--- after", options.click)
        report(app)
