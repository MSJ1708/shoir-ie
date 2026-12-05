#!/usr/bin/env python3
"""Dry-run-first cleanup for superseded queued GitHub Actions runs."""
from __future__ import annotations

import base64
import fnmatch
import json
import os
import re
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


def _list_patterns(lines: list[str], key: str) -> tuple[bool, list[str], bool]:
    """Read a simple YAML string-list; return (found, patterns, parseable)."""
    key_re = re.compile(r"^ {4}" + re.escape(key) + r":(?:\s*(.*))?$")
    for index, line in enumerate(lines):
        match = key_re.match(line)
        if not match:
            continue
        inline = (match.group(1) or "").strip()
        if inline and not inline.startswith("#"):
            # Inline collections, anchors, and scalar forms are deliberately
            # treated as unknown; unknown means preserve the queued run.
            return True, [], False
        patterns: list[str] = []
        for child in lines[index + 1:]:
            if child.strip() and len(child) - len(child.lstrip(" ")) <= 4:
                break
            if not child.strip() or child.lstrip().startswith("#"):
                continue
            item = re.match(r"^ {6}-\s*(.+?)\s*(?:#.*)?$", child)
            if not item:
                return True, [], False
            value = item.group(1).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            if not value or value.startswith(("*", "&", "!<")):
                return True, [], False
            patterns.append(value)
        return True, patterns, bool(patterns)
    return False, [], True


def feature_push_is_enabled(workflow_text: str, branch: str) -> bool:
    """Conservatively decide whether the candidate workflow still runs on feature pushes.

    Returns True for an enabled or ambiguous push trigger. Returns False only
    when the workflow has no push trigger, or has a parseable explicit
    branches/branches-ignore list that excludes this exact candidate branch.
    """
    lines = workflow_text.splitlines()
    on_index = next(
        (i for i, line in enumerate(lines) if line.strip() in {"on:", "'on':", '"on":'}),
        None,
    )
    if on_index is None:
        return True

    trigger_lines: list[str] = []
    for line in lines[on_index + 1:]:
        if line.strip() and len(line) - len(line.lstrip(" ")) == 0:
            break
        trigger_lines.append(line)

    push_index = next(
        (i for i, line in enumerate(trigger_lines)
         if re.match(r"^ {2}push:", line)),
        None,
    )
    if push_index is None:
        # No push trigger in this supported block.
        return False
    push_line = trigger_lines[push_index]
    if push_line.strip() not in {"push:", "'push':", '"push":'}:
        return True

    push_lines: list[str] = []
    for line in trigger_lines[push_index + 1:]:
        if line.strip() and len(line) - len(line.lstrip(" ")) <= 2:
            break
        push_lines.append(line)

    has_branches, branches, branches_ok = _list_patterns(push_lines, "branches")
    has_ignored, ignored, ignored_ok = _list_patterns(push_lines, "branches-ignore")
    if not branches_ok or not ignored_ok or (has_branches and has_ignored):
        return True

    if has_branches:
        included = False
        for pattern in branches:
            if pattern.startswith("!"):
                if fnmatch.fnmatchcase(branch, pattern[1:]):
                    included = False
            elif fnmatch.fnmatchcase(branch, pattern):
                included = True
        return included

    if has_ignored:
        return not any(fnmatch.fnmatchcase(branch, pattern) for pattern in ignored)

    # No explicit branch restriction: keep all push runs.
    return True


def candidate_feature_push_is_enabled(
    owner: str,
    name: str,
    branch: str,
    workflow_path: str,
    token: str,
    cache: dict[str, bool | None],
) -> bool | None:
    """Read the candidate branch's workflow source; None means fail-safe preserve."""
    if not workflow_path.startswith(".github/workflows/"):
        return None
    if workflow_path in cache:
        return cache[workflow_path]
    encoded_path = urllib.parse.quote(workflow_path, safe="/")
    encoded_branch = urllib.parse.quote(branch, safe="")
    try:
        content_record = api(
            f"/repos/{owner}/{name}/contents/{encoded_path}?ref={encoded_branch}",
            token,
        )
        if content_record.get("encoding") != "base64":
            cache[workflow_path] = None
            return None
        raw = base64.b64decode(content_record.get("content", ""), validate=False)
        workflow_text = raw.decode("utf-8")
        cache[workflow_path] = feature_push_is_enabled(workflow_text, branch)
        return cache[workflow_path]
    except (RuntimeError, ValueError, UnicodeDecodeError):
        cache[workflow_path] = None
        return None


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

    runs: list[dict] = []
    for page in range(1, 21):
        query = urllib.parse.urlencode({"branch": branch, "per_page": 100, "page": page})
        batch = api(f"/repos/{owner}/{name}/actions/runs?{query}", token).get("workflow_runs", [])
        runs.extend(batch)
        if len(batch) < 100:
            break

    groups: dict[tuple, list[dict]] = defaultdict(list)
    for run in runs:
        if run.get("head_branch") != branch:
            continue
        key = (run.get("workflow_id") or run.get("path") or run.get("name"),
               run.get("event"), branch)
        groups[key].append(run)

    candidates: list[dict] = []
    current_runs = 0
    protected_queued = 0
    obsolete_push_runs = 0
    workflow_cache: dict[str, bool | None] = {}

    for key, group in groups.items():
        workflow_id, event, _ = key
        current_head_runs = [
            run for run in group
            if str(run.get("head_sha", "")).lower() == expected
        ]

        baseline_runs = current_head_runs
        obsolete_push_cleanup = False

        if event == "push" and not current_head_runs:
            # A current pull_request check can replace an old feature-branch
            # push run only when the exact candidate branch's workflow file
            # explicitly excludes this branch from its push trigger.
            pr_group = groups.get((workflow_id, "pull_request", branch), [])
            current_pr_runs = [
                run for run in pr_group
                if str(run.get("head_sha", "")).lower() == expected
            ]
            if current_pr_runs:
                workflow_path = (group[0].get("path") or current_pr_runs[0].get("path") or "")
                push_enabled = candidate_feature_push_is_enabled(
                    owner, name, branch, workflow_path, token, workflow_cache
                )
                if push_enabled is False:
                    baseline_runs = current_pr_runs
                    obsolete_push_cleanup = True

        if not baseline_runs:
            protected_queued += sum(run.get("status") == "queued" for run in group)
            continue

        current_runs += len(baseline_runs)
        baseline = max(timestamp(run["created_at"]) for run in baseline_runs)
        for run in group:
            if str(run.get("head_sha", "")).lower() == expected:
                continue
            if run.get("status") != "queued" or not run.get("created_at"):
                continue
            if timestamp(run["created_at"]) < baseline:
                candidates.append(run)
                if obsolete_push_cleanup:
                    obsolete_push_runs += 1

    candidates.sort(key=lambda run: (run.get("created_at", ""), int(run.get("id", 0))))
    print(f"Repository: {repo}")
    print(f"Branch: {branch}")
    print(f"Verified current SHA: {actual}")
    print(f"Mode: {'CONFIRMED' if confirm else 'DRY RUN'}")
    print(f"Runs inspected: {len(runs)}")
    print(f"Current-head/event replacement runs preserved: {current_runs}")
    print(f"Queued runs with no safe same-workflow replacement preserved: {protected_queued}")
    print(f"Superseded queued runs identified: {len(candidates)}")
    print(f"Obsolete feature-push runs replaced by current PR checks: {obsolete_push_runs}")
    for run in candidates:
        print(
            f"run={run.get('id')} event={run.get('event')} workflow={run.get('name')} "
            f"sha={run.get('head_sha')} url={run.get('html_url')}"
        )

    if not confirm:
        print("Dry run only. No runs cancelled. Review the exact list before enabling confirmation.")
        return 0

    # Re-check the branch immediately before sending any cancellation request.
    current = api(f"/repos/{owner}/{name}/git/ref/heads/{ref}", token)
    actual_before_cancel = (current.get("object") or {}).get("sha", "").lower()
    if actual_before_cancel != expected:
        raise RuntimeError(
            f"Branch moved before cancellation: expected {expected}, found {actual_before_cancel}. Nothing cancelled."
        )

    cancelled = 0
    skipped_changed = 0
    for candidate in candidates:
        run_id = int(candidate["id"])
        fresh = api(f"/repos/{owner}/{name}/actions/runs/{run_id}", token)
        if (
            fresh.get("status") != "queued"
            or fresh.get("head_branch") != branch
            or str(fresh.get("head_sha", "")).lower() != str(candidate.get("head_sha", "")).lower()
            or fresh.get("event") != candidate.get("event")
        ):
            print(f"SKIPPED changed/non-queued run: {run_id}")
            skipped_changed += 1
            continue
        api(f"/repos/{owner}/{name}/actions/runs/{run_id}/cancel", token, method="POST")
        print(f"CANCEL REQUEST ACCEPTED: {run_id}")
        cancelled += 1

    print(f"Cancellation requests accepted: {cancelled}")
    print(f"Candidates skipped after recheck: {skipped_changed}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, KeyError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
