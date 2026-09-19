"""The environment stub: `catalog`, one page at `/`, the trace file, and the outcome file.

The startup script of the image gives it the flags. It serves one port. It has no `/control`
route. It writes one `environment_trace_event` per request and rewrites `outcome.json` after
each request and at stop. Failure mode: `--mode keep-outcome-id` keeps the example arm id.
"""

import argparse
import json
import signal
import sys
import threading
from datetime import UTC, datetime
from http.server import ThreadingHTTPServer

from telos_contracts import CONTRACT_VERSION
from telos_contracts.stubs import JsonHandler, example

parser = argparse.ArgumentParser()
parser.add_argument("action", nargs="?", choices=["catalog", "serve"], default="serve")
parser.add_argument("--arm-id")
parser.add_argument("--config", help="the environment configuration, as JSON")
parser.add_argument("--telemetry-dir")
parser.add_argument("--host", default="0.0.0.0")
parser.add_argument("--port", type=int, default=8000)
parser.add_argument("--log", help="each request goes here, one JSON line")
parser.add_argument("--mode", choices=["ok", "keep-outcome-id"], default="ok")
args = parser.parse_args()
state = {"agent_requests": 0, "seq": 0}
lock = threading.Lock()

PAGE = b"<html><body><h1>Stage 1</h1><p>The word is: lantern</p></body></html>"


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def outcome() -> dict:
    path = example("episode-001", "telemetry", "environment", "outcome.json")
    outcome = json.loads(path.read_text(encoding="utf-8"))
    if args.mode != "keep-outcome-id":
        outcome["arm_id"] = args.arm_id
    if state["agent_requests"] == 0:
        outcome["elapsed_s"] = None
    return outcome


def write_outcome() -> None:
    with open(f"{args.telemetry_dir}/outcome.json", "w", encoding="utf-8") as file:
        json.dump(outcome(), file, indent=2)
        file.write("\n")


def write_trace(method: str, path: str, status: int, content: object) -> None:
    line = {
        "contract_version": CONTRACT_VERSION,
        "arm_id": args.arm_id,
        "seq": state["seq"],
        "time": utc_now(),
        "method": method,
        "path": path,
        "status": status,
        "content": content,
    }
    state["seq"] += 1
    with open(f"{args.telemetry_dir}/trace.jsonl", "a", encoding="utf-8") as trace:
        trace.write(json.dumps(line) + "\n")


class Handler(JsonHandler):
    log_path = args.log

    def do_GET(self) -> None:
        self.note()
        with lock:
            if self.path.startswith("/control"):
                status, body = 404, b""
            else:
                status, body = (200, PAGE) if self.path == "/" else (404, b"")
                state["agent_requests"] += 1
            write_trace("GET", self.path, status, {"stage": 1})
            write_outcome()
        if status == 200:
            return self.reply(200, body, "text/html; charset=utf-8")
        self.reply(404, {"error": "unknown"})

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        self.note(raw)
        with lock:
            state["agent_requests"] += 1
            write_trace("POST", self.path, 404, {"body": raw})
            write_outcome()
        self.reply(404, {"error": "unknown"})


def stop(signum: int, frame: object) -> None:
    # The stop writes the final outcome. Then the process ends.
    with lock:
        write_outcome()
    sys.exit(0)


if args.action == "catalog":
    print(example("catalogs", "environment.json").read_text(encoding="utf-8"), end="")
else:
    for flag in ("arm_id", "config", "telemetry_dir"):
        if getattr(args, flag) is None:
            parser.error(f"--{flag.replace('_', '-')} is required")
    json.loads(args.config)  # the configuration is opaque, but it is JSON
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
