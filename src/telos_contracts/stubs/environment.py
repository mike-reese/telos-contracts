"""The environment stub: `catalog`, one page at `/`, the health route, and the record file.

The startup script of the image gives it the flags. It serves one port. It has no `/control`
route. `GET /health` is the probe: it replies 200 and leaves no record. Through the library
`Telemetry` it writes one `request` record per request, the `progress` measurement its
catalog declares, and a `terminal` after each request of the agent and at stop. Failure modes:
`--mode keep-example-key` keys every record with the example key; `--mode record-health`
records the probe as a request.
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
parser.add_argument("--mode", choices=["ok", "keep-example-key", "record-health"], default="ok")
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
        if self.path == "/health":
            if args.mode == "record-health":
                # The failure mode: a probe recorded as a request of the agent.
                with lock:
                    telemetry.emit("request", {"method": "GET", "path": self.path, "status": 200})
            return self.reply(200, b"ok\n", "text/plain; charset=utf-8")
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


def stop(signum: int, frame: object) -> None:
    # The stop writes the final terminal. Then the process ends.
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
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
