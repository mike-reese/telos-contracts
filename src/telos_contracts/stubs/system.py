"""The system stub: `catalog`, the two `/interface` calls, the record file, and the workspace.

The startup script of the image gives it the flags. It reads no variable. It reads the
configuration file once at start. It writes `ready` after the bind. Each accepted prompt replays
the example records after the `ready` one through the library `Telemetry`, keyed by the arm key.
The failure modes are the `--mode` values.
"""

import argparse
import json
import os
import threading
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


def write_records() -> None:
    """Replay the example records through the library. The loop of the stub is instant."""
    records = [record for record in example_records() if record["event"] != "ready"]
    if args.mode == "exit-after-receipt":
        records = records[: len(records) // 2]  # no terminal
    for record in records:
        payload = record["payload"]
        if record["event"] == "measurement":
            telemetry.measure(payload["name"], payload["value"], payload["of"])
        elif record["event"] == "terminal":
            if args.mode == "failed-terminal":
                payload = {**payload, "status": "failed", "detail": {"stop_reason": "stub_failure"}}
            telemetry.terminal(**payload)
        else:
            telemetry.emit(record["event"], payload)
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
            submissions[submission_id] = {"key": body["key"], "polls": 0}
            write_records()
        self.reply(201, receipt(submission_id, body["key"]))
        if args.mode == "exit-after-receipt":
            os._exit(3)

    def do_GET(self) -> None:
        self.note()
        parts = self.path.split("/")
        if len(parts) != 5 or parts[1:3] != ["interface", "submissions"] or parts[4] != "result":
            return self.reply(404, {"error": "not found"})
        submission = submissions.get(parts[3])
        if submission is None:
            return self.reply(404, {"error": "unknown submission_id"})
        ids = receipt(parts[3], submission["key"])
        submission["polls"] += 1
        if submission["polls"] == 1 or args.mode == "never-end":
            return self.reply(200, {**ids, "state": "running"})
        self.reply(200, {**ids, "state": "ended"})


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
