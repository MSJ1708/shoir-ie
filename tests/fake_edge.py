"""An in-memory stand-in for the persistence edge function.

It follows the rules of ``supabase/functions/shoir-persistence/index.ts``:
tokens stop working at sign-out, an expired subscription is refused, state must
be a JSON object, and a save that names an old revision is a conflict.
"""
from __future__ import annotations

import datetime as dt
import json
import secrets

NEVER = "2099-01-01T00:00:00+00:00"


class FakeEdge:
    def __init__(self) -> None:
        self.sessions: dict[str, str] = {}
        self.stored: dict[str, tuple[str, str]] = {}
        self.accounts: dict[str, dict] = {}
        self.calls: list[tuple[str, dict]] = []
        self.fail: set[str] = set()
        self.lose_answer: set[str] = set()
        self.supports_revisions = True
        self._clock = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)

    def account(self, username: str) -> dict:
        return self.accounts.setdefault(
            username.lower(), {"tier": "Enterprise Plus Tier ($399)", "expires_at": NEVER, "expired": False}
        )

    def state(self, username: str) -> dict:
        return json.loads(self.stored[username.lower()][0])

    def __call__(self, action: str, payload: dict | None = None) -> dict:
        body = dict(payload or {})
        self.calls.append((action, body))
        if action in self.fail:
            raise RuntimeError("Read timed out")
        user = str(body.get("username", "")).strip().lower()
        if action == "login":
            account, token = self.account(user), "tok-" + secrets.token_hex(8)
            self.sessions[token] = user
            return {"ok": True, "token": token, "username": body["username"], "role": "User",
                    "tier": account["tier"], "email": f"{user}@example.test", "expires_at": account["expires_at"]}
        if action == "logout":
            return {"ok": True, "revoked": self.sessions.pop(str(body.get("token")), None) == user}
        if action not in {"workspace_load", "workspace_save"}:
            return {"ok": True}
        if self.sessions.get(str(body.get("token"))) != user:
            raise RuntimeError("Unauthorized session.")
        if self.account(user)["expired"]:
            return {"error": "SUBSCRIPTION_EXPIRED"}
        current = self.stored.get(user)
        if action == "workspace_load":
            return {"ok": True, "state_json": current and current[0], "updated_at": current and current[1]}
        if not isinstance(json.loads(body["state_json"]), dict):
            raise RuntimeError("Workspace state must be a JSON object.")
        base = body.get("base_updated_at")
        if self.supports_revisions and base and (not current or current[1] != base):
            raise RuntimeError("WORKSPACE_CONFLICT")
        self._clock += dt.timedelta(seconds=1)
        self.stored[user] = (body["state_json"], self._clock.isoformat())
        if action in self.lose_answer:
            raise RuntimeError("Read timed out")
        return {"ok": True, **({"updated_at": self._clock.isoformat()} if self.supports_revisions else {})}
