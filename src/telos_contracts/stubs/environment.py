"""The environment stub: `catalog`, one page at `/`, and the record file.

The startup script of the image gives it the flags. It serves one port. It has no `/control`
route. Through the library `Telemetry` it writes `ready` after the bind, one `request` record
per request, the `progress` measurement its catalog declares, and a `terminal` after each
request of the agent, one on the grade signal (`SIGUSR1`), and one at stop (`SIGTERM`). Failure
modes: `--mode keep-example-key` keys every record with the example key; `--mode no-ready`
writes no `ready` record.
"""

import argparse
import json
import signal
import sys
import threading
from http.server import ThreadingHTTPServer

from telos_contracts import Telemetry
from telos_contracts.stubs import JsonHandler, example

parser = argparse.ArgumentParser()
parser.add_argument("action", nargs="?", choices=["catalog", "serve"], default="serve")
parser.add_argument("--arm-key", help="the key of every record")
parser.add_argument("--config", help="the environment configuration, as JSON")
parser.add_argument("--telemetry-dir")
parser.add_argument("--host", default="0.0.0.0")
parser.add_argument("--port", type=int, default=8000)
parser.add_argument("--log", help="each request goes here, one JSON line")
parser.add_argument("--mode", choices=["ok", "keep-example-key", "no-ready"], default="ok")
args = parser.parse_args()
state = {"agent_requests": 0}
lock = threading.Lock()
telemetry: Telemetry | None = None

PAGE = b"<html><body><h1>Stage 1</h1><p>The word is: lantern</p></body></html>"


def example_terminal() -> dict:
    """The example terminal payload: the final word of the example environment."""
    path = example("episode-001", "telemetry", "environment", "records.jsonl")
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return next(r["payload"] for r in reversed(records) if r["event"] == "terminal")


def write_terminal() -> None:
    payload = example_terminal()
    if state["agent_requests"] == 0:
        payload["detail"]["elapsed_s"] = None
    telemetry.terminal(**payload)


class Handler(JsonHandler):
    log_path = args.log

    def do_GET(self) -> None:
        self.note()
        with lock:
            if self.path.startswith("/control"):
                status, body = 404, b""
                telemetry.emit("request", {"method": "GET", "path": self.path, "status": status})
            else:
                status, body = (200, PAGE) if self.path == "/" else (404, b"")
                self.agent_request("GET", status)
        if status == 200:
            return self.reply(200, body, "text/html; charset=utf-8")
        self.reply(404, {"error": "unknown"})

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        self.note(raw)
        with lock:
            self.agent_request("POST", 404)
        self.reply(404, {"error": "unknown"})

    def agent_request(self, method: str, status: int) -> None:
        """One request of the agent: the record, the measurement when it changes, the terminal."""
        state["agent_requests"] += 1
        telemetry.emit("request", {"method": method, "path": self.path, "status": status})
        if state["agent_requests"] == 1:
            telemetry.measure("stages_completed", 1, of=1)
        write_terminal()


def grade(signum: int, frame: object) -> None:
    # The grade signal: the harness says the system's work is done. The stub grades what it
    # has, which is the terminal it already holds, and writes it. The process goes on serving.
    with lock:
        write_terminal()


def stop(signum: int, frame: object) -> None:
    # The stop writes one more terminal, which says what the stub knew. Then the process ends.
    with lock:
        write_terminal()
    sys.exit(0)


if args.action == "catalog":
    print(example("catalogs", "environment.json").read_text(encoding="utf-8"), end="")
else:
    for flag in ("arm_key", "config", "telemetry_dir"):
        if getattr(args, flag) is None:
            parser.error(f"--{flag.replace('_', '-')} is required")
    json.loads(args.config)  # the configuration is opaque, but it is JSON
    key = "run-001-control" if args.mode == "keep-example-key" else args.arm_key
    telemetry = Telemetry(args.telemetry_dir, key)
    signal.signal(signal.SIGUSR1, grade)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    if args.mode != "no-ready":
        telemetry.ready()
    server.serve_forever()
