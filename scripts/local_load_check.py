"""Measure how the app answers when several people use it at once, on this machine only.

    python scripts/local_load_check.py --people 1 5 10 20

It starts the real app on 127.0.0.1 with an in-memory account service, so no request leaves the machine. Each person has
an own account, opens the app and then triggers reruns with a short pause between them. The script reports the time to
finish a run, the memory of the server and whether any person received text that belongs to another. The numbers describe
this machine and the start page after sign-in. They are not a promise about the hosted app.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_WRAPPER = '''
import sys
sys.path[:0] = [{root!r}, {tests!r}]
import streamlit as st
import durable_account_store
from fake_edge import FakeEdge
if not isinstance(durable_account_store._edge_call, FakeEdge):
    durable_account_store._edge_call = FakeEdge()
person = st.query_params.get("person")
if person and "_seeded" not in st.session_state:
    token = durable_account_store._edge_call("login", {{"username": person, "password": "synthetic"}})["token"]
    st.session_state.update(_seeded=True, authenticated=True, current_user=person, user_tier="Enterprise Plus Tier", user_role="User",
        remote_session_token=token, subscription_expires_at="2099-01-01T00:00:00+00:00", user_email=person + "@example.test")
# A hosted server keeps the compiled script between reruns; runpy would compile the 11,000 lines again every time.
code = getattr(sys, "_load_check_code", None)
if code is None:
    code = sys._load_check_code = compile(open({app!r}, encoding="utf-8").read(), {app!r}, "exec")
exec(code, {{"__name__": "__main__", "__file__": {app!r}}})
'''


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _memory_mb(pid: int) -> float:
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS"):
            return int(line.split()[1]) / 1024
    return float("nan")


class Person:
    """One browser session, spoken to in Streamlit's own protocol."""

    def __init__(self, port: int, name: str, everyone: list[str]):
        self.port, self.name, self.others = port, name, [other for other in everyone if other != name]
        self.times: list[float] = []
        self.first = float("nan")
        self.problems: list[str] = []

    async def _run(self, connection) -> float:
        from streamlit.proto.BackMsg_pb2 import BackMsg
        from streamlit.proto.ForwardMsg_pb2 import ForwardMsg

        message = BackMsg()
        message.rerun_script.query_string = f"person={self.name}"
        started, messages, own = time.perf_counter(), 0, False
        await connection.send(message.SerializeToString())
        while True:
            raw = await asyncio.wait_for(connection.recv(), timeout=120)
            messages += 1
            own = own or self.name.encode() in raw
            self.problems += [f"{self.name} received {other}" for other in self.others if other.encode() in raw]
            answer = ForwardMsg()
            answer.ParseFromString(raw)
            if answer.WhichOneof("type") == "delta" and answer.delta.new_element.WhichOneof("type") == "exception":
                self.problems.append(f"{self.name}: {answer.delta.new_element.exception.type}")
            if answer.WhichOneof("type") == "script_finished":
                if answer.script_finished == ForwardMsg.FINISHED_EARLY_FOR_RERUN:
                    continue
                if not own or messages < 20:
                    self.problems.append(f"{self.name}: the page did not show the own account ({messages} messages)")
                return time.perf_counter() - started

    async def use(self, reruns: int) -> None:
        import websockets

        await asyncio.sleep(random.random())
        address = f"ws://127.0.0.1:{self.port}/_stcore/stream"
        async with websockets.connect(address, subprotocols=["streamlit"], max_size=None, origin=f"http://127.0.0.1:{self.port}") as connection:
            self.first = await self._run(connection)
            for _ in range(reruns):
                await asyncio.sleep(random.uniform(1, 3))
                self.times.append(await self._run(connection))


async def _level(port: int, count: int, reruns: int) -> list[Person]:
    names = [f"load-{count:03d}-{number:03d}-person" for number in range(count)]
    people = [Person(port, name, names) for name in names]
    results = await asyncio.gather(*(person.use(reruns) for person in people), return_exceptions=True)
    for person, result in zip(people, results):
        if isinstance(result, BaseException):
            person.problems.append(f"{person.name}: {type(result).__name__} {result}"[:200])
    return people


def main() -> int:
    options = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    options.add_argument("--people", type=int, nargs="+", default=[1, 5, 10, 20])
    options.add_argument("--reruns", type=int, default=4)
    chosen = options.parse_args()
    folder, port = Path(tempfile.mkdtemp(prefix="shoir_load_")), _free_port()
    (folder / "wrapper.py").write_text(_WRAPPER.format(root=str(ROOT), tests=str(ROOT / "tests"), app=str(ROOT / "app.py")), encoding="utf-8")
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("SHOIR_", "SUPABASE_", "ANTHROPIC_"))}
    server = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "wrapper.py", "--server.headless", "true", "--server.port", str(port),
         "--server.address", "127.0.0.1", "--browser.gatherUsageStats", "false"],
        cwd=folder, env=environment, stdout=subprocess.DEVNULL, stderr=(folder / "server.log").open("w"))
    failed = False
    try:
        for _ in range(120):
            try:
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/_stcore/health", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        asyncio.run(_level(port, 1, 1))  # The first visit loads every library. It is not part of the figures.
        for count in chosen.people:
            people = asyncio.run(_level(port, count, chosen.reruns))
            times = sorted(value for person in people for value in person.times)
            problems = [problem for person in people for problem in person.problems]
            failed = failed or bool(problems)
            print(json.dumps({
                "people": count, "reruns": len(times),
                "first_page_median_s": round(statistics.median(person.first for person in people), 2),
                "rerun_median_s": round(statistics.median(times), 2) if times else None,
                "rerun_95th_s": round(times[min(len(times) - 1, int(0.95 * len(times)))], 2) if times else None,
                "rerun_max_s": round(times[-1], 2) if times else None,
                "server_memory_mb": round(_memory_mb(server.pid)), "problems": problems[:5], "problem_count": len(problems),
            }), flush=True)
    finally:
        server.terminate()
        server.wait(20)
        shutil.rmtree(folder, ignore_errors=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
