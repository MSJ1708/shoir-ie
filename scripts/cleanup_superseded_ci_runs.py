#!/usr/bin/env python3
"""Dry-run-first cleanup for superseded queued GitHub Actions runs."""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime


def api(path: str, token: str, method: str = "GET") -> dict:
    request = urllib.request.Request(
        "https://api.github.com" + path,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "shoir-ie-queue-guard",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:800]
        raise RuntimeError(f"GitHub API HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API connection failed: {exc}") from exc


def timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main() -> int:
    if os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch":
        raise RuntimeError("This tool runs only from the manual workflow_dispatch workflow.")
    repo = os.getenv("GITHUB_REPOSITORY", "")
    token = os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
    branch = os.getenv("CANDIDATE_BRANCH", "").strip()
    expected = os.getenv("EXPECTED_CANDIDATE_SHA", "").strip().lower()
    confirm = os.getenv("CONFIRM_CANCEL", "false").lower() == "true"

    if not repo or "/" not in repo or not token:
        raise RuntimeError("Repository context or GitHub token is unavailable.")
    if not (branch.startswith("feat/") or branch.startswith("feature/")):
        raise RuntimeError("Refusing cleanup: only feat/* or feature/* branches are allowed.")
    if branch in {"main", "master", "staging-e2e-20261019"}:
        raise RuntimeError("Refusing cleanup on a protected or staging branch.")
    if len(expected) != 40 or any(ch not in "0123456789abcdef" for ch in expected):
        raise RuntimeError("Expected SHA must be a full 40-character commit SHA.")

    owner, name = repo.split("/", 1)
    ref = urllib.parse.quote(branch, safe="/")
    current = api(f"/repos/{owner}/{name}/git/ref/heads/{ref}", token)
    actual = (current.get("object") or {}).get("sha", "").lower()
    if actual != expected:
        raise RuntimeError(f"Branch moved: expected {expected}, found {actual}. Nothing cancelled.")

    runs = []
    for page in range(1, 21):
        query = urllib.parse.urlencode({"branch": branch, "per_page": 100, "page": page})
        batch = api(f"/repos/{owner}/{name}/actions/runs?{query}", token).get("workflow_runs", [])
        runs.extend(batch)
        if len(batch) < 100:
            break

    # A push run is never treated as a replacement for a pull_request run.
    groups = defaultdict(list)
    for run in runs:
        if run.get("head_branch") != branch:
            continue
        key = (run.get("workflow_id") or run.get("name"), run.get("event"), branch)
        groups[key].append(run)

    candidates = []
    current_runs = 0
    protected_queued = 0
    for group in groups.values():
        current_head_runs = [
            run for run in group
            if str(run.get("head_sha", "")).lower() == expected
        ]
        if not current_head_runs:
            protected_queued += sum(run.get("status") == "queued" for run in group)
            continue
        current_runs += len(current_head_runs)
        baseline = max(timestamp(run["created_at"]) for run in current_head_runs)
        for run in group:
            if str(run.get("head_sha", "")).lower() == expected:
                continue
            if run.get("status") != "queued" or not run.get("created_at"):
                continue
            if timestamp(run["created_at"]) < baseline:
                candidates.append(run)

    candidates.sort(key=lambda run: (run.get("created_at", ""), int(run.get("id", 0))))
    print(f"Repository: {repo}")
    print(f"Branch: {branch}")
    print(f"Verified current SHA: {actual}")
    print(f"Mode: {'CONFIRMED' if confirm else 'DRY RUN'}")
    print(f"Runs inspected: {len(runs)}")
    print(f"Current-head runs preserved: {current_runs}")
    print(f"Queued runs with no same-workflow/event baseline preserved: {protected_queued}")
    print(f"Superseded queued runs identified: {len(candidates)}")
    for run in candidates:
        print(
            f"run={run.get('id')} event={run.get('event')} workflow={run.get('name')} "
            f"sha={run.get('head_sha')} url={run.get('html_url')}"
        )

    if not confirm:
        print("No runs cancelled. Re-dispatch with the confirmation input enabled to cancel only this listed set.")
        return 0

    cancelled = 0
    for run in candidates:
        run_id = int(run["id"])
        api(f"/repos/{owner}/{name}/actions/runs/{run_id}/cancel", token, method="POST")
        print(f"CANCEL REQUESTED: {run_id}")
        cancelled += 1
    print(f"Cancellation requests accepted: {cancelled}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, KeyError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
