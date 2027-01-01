"""Open every app module the way a customer does and read what each one says. A local check that needs no network.

    PYTHONPATH=. python scripts/scan_modules_through_search.py --all --out <folder> [--jobs 3]
    PYTHONPATH=. python scripts/scan_modules_through_search.py --index 12 --out <folder>

For each module in the module register the script signs in a made-up account on the most generous plan, types the module's name
into the global search, clicks the result and runs the page a second time. It records whether the search offered the module,
whether the click and the second run kept it selected, which exceptions the page showed, and the text of the page. A module is
reported when any of those fails, or when its text matches a claim pattern of tests/test_no_fixed_time_saving_claims.py (a fixed
time saving, or a claim to replace a named simulation package).

It runs the app in Streamlit's AppTest on this machine. The account service is replaced by a stand-in, so no request leaves the
machine, nothing is signed in anywhere and no customer data is read. It is not a browser: it shows nothing about layout, colour,
keyboard use or a phone-size screen, it presses nothing inside a module, and it checks no number against a reference.
scripts/authenticated_module_matrix.py is the browser run against a deployed copy.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
TIER = "Enterprise Plus Tier + Research Pack"
SIGNED_IN = {
    "authenticated": True, "current_user": "synthetic-user", "user_role": "User",
    "remote_session_token": "synthetic-token", "subscription_expires_at": "2099-01-01T00:00:00+00:00",
}
TEXT_KINDS = ("title", "header", "subheader", "markdown", "caption", "info", "success", "warning", "error", "code", "json", "text")
WIDGET_KINDS = ("selectbox", "radio", "multiselect", "checkbox", "number_input", "slider", "text_input", "text_area", "toggle")


REMOTE_DATABASE_VARIABLES = ("SHOIR_DATABASE_URL", "SUPABASE_DB_URL", "DATABASE_URL")


def refusal_reason(environ: Any = None, home: Path | None = None) -> str | None:
    """Why the scan must not run here, or ``None``. Opening 96 modules runs their set-up and writes. If the app finds a PostgreSQL
    address, it does that on the real database. Only the account service is replaced by the stand-in, so a database address is
    not allowed to be there at all."""
    environ = os.environ if environ is None else environ
    named = [name for name in REMOTE_DATABASE_VARIABLES if str(environ.get(name, "")).strip()]
    if named:
        return "Not run: " + ", ".join(named) + " is set, and the app would use that database. Unset it first."
    # Streamlit reads secrets from the home folder, from the folder it is started in, and from the folder of the app.
    for folder in (home or Path.home(), ROOT):
        secrets = folder / ".streamlit" / "secrets.toml"
        if secrets.is_file():
            return f"Not run: {secrets} exists and may name a database. Move it away for the scan."
    try:  # a secrets file named by the option ``secrets.files`` (config file or STREAMLIT_SECRETS_FILES) can be anywhere
        from streamlit import config

        named_files = [str(f) for f in (config.get_option("secrets.files") or [])]
    except Exception:  # the option does not exist in this Streamlit version: nothing more to check
        named_files = []
    for name in named_files:
        if Path(name).expanduser().is_file():
            return f"Not run: {name} is named by the Streamlit option secrets.files and may name a database."
    return None


def _paths() -> None:
    for folder in (ROOT, ROOT / "scripts"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))


def module_names() -> list[str]:
    """The names of the app modules, in the order of the module register."""
    _paths()
    import build_module_register as register

    return [row["name"] for row in register.rows() if row["kind"] == "App module"]


def stand_in_for_the_account_service(action: str, payload: Any = None) -> dict[str, Any]:
    """Answers every call of the app to the account service. Nothing is sent anywhere."""
    if action == "workspace_load":
        return {"ok": True, "state_json": None, "updated_at": None}
    return {"ok": True}


def readable(at: Any) -> str:
    """The text that a person reads on the page: messages, labels of widgets and buttons, metrics and the cells of tables."""
    parts = [str(element.value) for kind in TEXT_KINDS for element in getattr(at, kind)]
    parts += [f"{m.label} | {m.value} | {m.delta}" for m in at.metric]
    parts += [f"[button] {b.label}" for b in at.button]
    parts += [f"[tab] {t.label}" for t in at.tabs]
    parts += [f"[expander] {x.label}" for x in at.expander]
    for kind in WIDGET_KINDS:
        parts += [f"[{kind}] {getattr(widget, 'label', '')}" for widget in getattr(at, kind, [])]
    parts += [d.value.to_string() for d in at.dataframe if hasattr(d.value, "to_string")]
    parts += [t.value.to_string() for t in at.table if hasattr(t.value, "to_string")]
    return re.sub(r"<style>.*?</style>", "", "\n".join(parts), flags=re.DOTALL)


def scan_one(index: int, tier: str = TIER) -> dict[str, Any]:
    """Open module number ``index`` through the global search and read it. Call it with the stand-in already installed."""
    _paths()
    import durable_account_store
    from streamlit.testing.v1 import AppTest
    from shoir_application_shell import _global_module_button_key

    if durable_account_store._edge_call.__module__ == durable_account_store.__name__:
        raise RuntimeError("The account service is the real one. Replace durable_account_store._edge_call before a scan.")
    name = module_names()[index]
    record: dict[str, Any] = {"index": index, "module": name, "tier": tier}
    try:
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        for key, value in {**SIGNED_IN, "user_tier": tier}.items():
            at.session_state[key] = value
        at.run()
        record["start_exceptions"] = [str(e.value)[:300] for e in at.exception]
        at.text_input(key="shoir_shell_global_search").set_value(name).run()
        buttons = [b for b in at.button if b.key == _global_module_button_key(name)]
        record["result_button_found"] = bool(buttons)
        if buttons:
            buttons[0].click().run()
            record["selected_after_click"] = at.session_state["selected_module"]
            record["exceptions"] = [str(e.value)[:300] for e in at.exception]
            first = readable(at)
            at.run()
            record["selected_after_rerun"] = at.session_state["selected_module"]
            record["exceptions_after_rerun"] = [str(e.value)[:300] for e in at.exception]
            record["text"] = first + "\n" + readable(at)
            record["error_messages"] = [str(e.value)[:200] for e in at.error]  # shown by the module; a module may catch its own failure
        else:
            record["search_text"] = readable(at)[:3000]
    except Exception:  # a crash of the scan is a result, not a reason to stop the other modules
        record["crash"] = traceback.format_exc()[-1500:]
    return record


def claims_in(text: str) -> list[str]:
    """The claim patterns of the screen test that match ``text``. The patterns live in that test and nowhere else."""
    _paths()
    from tests.test_no_fixed_time_saving_claims import _found

    return _found(text)


def problems(record: dict[str, Any], find_claims: Callable[[str], list[str]] = claims_in) -> list[str]:
    """Why a module's record is not clean. An empty list means that it is."""
    if "crash" in record:
        return ["the scan stopped: " + (record["crash"].strip().splitlines() or ["no detail"])[-1][:200]]
    found = []
    if record.get("start_exceptions"):
        found.append("the page showed an exception before the search")
    if not record.get("result_button_found"):
        return found + ["the global search did not offer the module"]
    name = record["module"]
    if record.get("selected_after_click") != name:
        found.append(f"the click opened {record.get('selected_after_click')!r}")
    if record.get("selected_after_rerun") != name:
        found.append(f"after the second run the module was {record.get('selected_after_rerun')!r}")
    if record.get("exceptions") or record.get("exceptions_after_rerun"):
        found.append("the module showed an exception")
    found += [f"its text matches the claim pattern: {pattern}" for pattern in find_claims(record.get("text", ""))]
    return found


def _scan_and_save(index: int, out: Path, tier: str) -> int:
    import durable_account_store

    durable_account_store._edge_call = stand_in_for_the_account_service
    record = scan_one(index, tier)
    (out / f"{index:03d}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    why = problems(record)
    print(f"{index:3d} {record['module'][:58]:58} {'ok' if not why else '; '.join(why)}", flush=True)
    return 1 if why else 0  # a module that is reported must not look like a clean one to a caller that reads the exit code


def _scan_all(out: Path, jobs: int, tier: str) -> int:
    names = module_names()

    ended_badly: dict[int, str] = {}

    def run(index: int) -> None:
        # A record left in this folder by an earlier scan must not stand for this one: a module that now hangs or dies would keep
        # its old clean record. Without a fresh record the module is reported.
        (out / f"{index:03d}.json").unlink(missing_ok=True)
        try:
            done = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--index", str(index), "--out", str(out), "--tier", tier],
                                  env={**{k: v for k, v in os.environ.items() if k not in REMOTE_DATABASE_VARIABLES}, "PYTHONPATH": str(ROOT)},
                                  timeout=900, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        except subprocess.TimeoutExpired:
            ended_badly[index] = "no answer within 15 minutes"
            print(f"{index:3d} {names[index][:58]:58} {ended_badly[index]}", flush=True)
            return
        print(done.stdout.strip(), flush=True)  # the one line about this module; Streamlit's own warnings are not repeated
        # Code 1 with a saved record is a module that was reported; its reasons come from the record. Anything else is a dead process.
        if done.returncode not in (0, 1) or (done.returncode == 1 and not (out / f"{index:03d}.json").is_file()):
            last = " | ".join(done.stderr.strip().splitlines()[-3:])
            ended_badly[index] = f"the process ended with code {done.returncode}: {last}"
            print(f"{index:3d} {names[index][:58]:58} {ended_badly[index]}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        list(pool.map(run, range(len(names))))
    reported: dict[str, list[str]] = {}
    for index, name in enumerate(names):
        saved = out / f"{index:03d}.json"
        reported[name] = problems(json.loads(saved.read_text(encoding="utf-8"))) if saved.is_file() else ["no record was saved"]
        if index in ended_badly:
            reported[name].append(ended_badly[index])
    bad = {name: why for name, why in reported.items() if why}
    summary = {"modules": len(names), "clean": len(names) - len(bad), "reported": bad}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{summary['clean']} of {summary['modules']} modules opened through the global search without a report.")
    for name, why in bad.items():
        print(f"  {name}: {'; '.join(why)}")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Open every app module through the global search and read what it says.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--all", action="store_true", help="every module of the register, in separate processes")
    which.add_argument("--index", type=int, help="one module, by its position in the register")
    parser.add_argument("--out", type=Path, required=True, help="the folder for one JSON record per module")
    parser.add_argument("--jobs", type=int, default=3, help="processes at the same time with --all (default 3)")
    parser.add_argument("--tier", default=TIER, help=f"the plan of the made-up account (default {TIER!r})")
    args = parser.parse_args(argv)
    refusal = refusal_reason()
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    # Importing the app's modules, and running the app, create their record files in the folder they start in. That folder is a
    # temporary one, removed at the end, so a scan leaves nothing in the repository.
    with tempfile.TemporaryDirectory(prefix="shoir-scan-") as work:
        os.chdir(work)
        try:
            if args.index is not None:
                return _scan_and_save(args.index, out, args.tier)
            return _scan_all(out, args.jobs, args.tier)
        finally:
            os.chdir(out)  # leave the folder before it is removed


if __name__ == "__main__":
    sys.exit(main())
