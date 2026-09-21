"""The system stub: `catalog`, the one `/interface` call, the record file, and the workspace.

The startup script of the image gives it the flags. It reads no variable. It reads the
configuration file once at start. It writes `ready` after the bind. Each accepted prompt replays
the example records after the `ready` one through the library `Telemetry`, keyed by the arm key,
and makes one `GET /` on the environment before its terminal, as an agent would, so that an
environment under test records one request. Its `terminal` is the end of its work; it serves no
result call. The failure modes are the `--mode` values: `never-end` writes every record but the
terminal.
"""

import argparse
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from jsonschema import ValidationError

from telos_contracts import Telemetry, validate
from telos_contracts.stubs import JsonHandler, example

MODES = (
    "ok",
    "exit-after-receipt",
    "never-end",
    "invalid-line",
    "failed-terminal",
    "config-writable",
    "no-ready",
    "ready-twice",
)
parser = argparse.ArgumentParser()
parser.add_argument("action", nargs="?", choices=["catalog", "serve"], default="serve")
parser.add_argument("--arm-key", help="the key of every record")
parser.add_argument("--config", type=Path, help="the configuration file, read once at start")
parser.add_argument("--telemetry-dir", type=Path)
parser.add_argument("--workspace-dir", type=Path)
parser.add_argument("--environment-url")
parser.add_argument("--host", default="0.0.0.0")
parser.add_argument("--port", type=int, default=8090)
parser.add_argument("--log", help="each request goes here, one JSON line")
parser.add_argument("--mode", choices=MODES, default="ok")
args = parser.parse_args()
submissions: dict[str, dict] = {}
lock = threading.Lock()
telemetry: Telemetry | None = None


def receipt(submission_id: str, key: str) -> dict:
    version = json.loads(example("episode-001", "receipt.json").read_text(encoding="utf-8"))
    return {**version, "submission_id": submission_id, "key": key}


def example_records() -> list[dict]:
    path = example("episode-001", "telemetry", "system", "records.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def visit_environment() -> None:
    """One `GET /` on the environment, as an agent would. A missing environment is no fault of
    the stub: the reply is not read."""
    try:
        with urllib.request.urlopen(args.environment_url.rstrip("/") + "/", timeout=10):
            pass
    except (OSError, urllib.error.URLError):
        pass


def write_records() -> None:
    """Replay the example records through the library. The loop of the stub is instant."""
    records = [record for record in example_records() if record["event"] != "ready"]
    if args.mode == "exit-after-receipt":
        records = records[: len(records) // 2]  # no terminal
    if args.mode == "never-end":
        records = [record for record in records if record["event"] != "terminal"]
    for record in records:
        payload = record["payload"]
        if record["event"] == "measurement":
            telemetry.measure(payload["name"], payload["value"], payload["of"])
        elif record["event"] == "terminal":
            visit_environment()
            if args.mode == "failed-terminal":
                payload = {**payload, "status": "failed", "detail": {"stop_reason": "stub_failure"}}
            telemetry.terminal(**payload)
        else:
            telemetry.emit(record["event"], payload)
    if not any(record["event"] == "terminal" for record in records):
        visit_environment()
    if args.mode == "invalid-line":
        # A system that writes the file by hand and gets one line wrong: no time.
        broken = {k: v for k, v in records[3].items() if k != "time"}
        with telemetry.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(broken) + "\n")
    number = f"{len(submissions):04d}"
    workspace = args.workspace_dir / number
    workspace.mkdir(exist_ok=True)
    (workspace / "notes.txt").write_text("The agent wrote this file.\n", encoding="utf-8")


class Handler(JsonHandler):
    log_path = args.log

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        self.note(raw)
        try:
            body = json.loads(raw)
            validate("submission", body)
        except (json.JSONDecodeError, ValidationError) as error:
            return self.reply(400, {"error": getattr(error, "message", str(error))})
        with lock:
            submission_id = f"submission-{len(submissions) + 1:03d}"
            submissions[submission_id] = {"key": body["key"]}
            write_records()
        self.reply(201, receipt(submission_id, body["key"]))
        if args.mode == "exit-after-receipt":
            os._exit(3)


if args.action == "catalog":
    print(example("catalogs", "system.json").read_text(encoding="utf-8"), end="")
else:
    for flag in ("arm_key", "config", "telemetry_dir", "workspace_dir", "environment_url"):
        if getattr(args, flag) is None:
            parser.error(f"--{flag.replace('_', '-')} is required")
    validate("configuration", json.loads(args.config.read_text(encoding="utf-8")))
    telemetry = Telemetry(args.telemetry_dir, args.arm_key)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    if args.mode != "no-ready":
        telemetry.ready()
    if args.mode == "ready-twice":
        # A system that writes the shape by hand and says ready a second time.
        telemetry._write("ready", {})
    server.serve_forever()
