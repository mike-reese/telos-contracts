"""The system stub: `catalog`, the three `/interface` calls, and one file in the workspace.

The startup script of the image gives it the flags. It reads no variable. It reads the
configuration file once at start. Each accepted prompt gets the example trace, keyed by the
prompt's key. The failure modes are the `--mode` values.
"""

import argparse
import json
import os
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from jsonschema import ValidationError

from telos_contracts import validate
from telos_contracts.stubs import JsonHandler, example

MODES = (
    "ok",
    "exit-after-receipt",
    "never-end",
    "invalid-line",
    "failed-report",
    "config-writable",
)
parser = argparse.ArgumentParser()
parser.add_argument("action", nargs="?", choices=["catalog", "serve"], default="serve")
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


def receipt(submission_id: str, key: str) -> dict:
    version = json.loads(example("episode-001", "receipt.json").read_text(encoding="utf-8"))
    return {**version, "submission_id": submission_id, "key": key}


def write_trace(key: str) -> None:
    path = example("episode-001", "telemetry", "system", "trace.jsonl")
    lines = path.read_text(encoding="utf-8").replace("prompt-001", key).splitlines()
    if args.mode == "exit-after-receipt":
        lines = lines[: len(lines) // 2]
    if args.mode == "invalid-line":
        lines[3] = json.dumps({**json.loads(lines[3]), "loop": "middle"})
    with (args.telemetry_dir / "trace.jsonl").open("a", encoding="utf-8") as trace:
        trace.write("\n".join(lines) + "\n")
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
            write_trace(body["key"])
        self.reply(201, receipt(submission_id, body["key"]))
        if args.mode == "exit-after-receipt":
            os._exit(3)

    def do_GET(self) -> None:
        self.note()
        parts = self.path.split("/")
        if len(parts) != 5 or parts[1:3] != ["interface", "submissions"]:
            return self.reply(404, {"error": "not found"})
        submission = submissions.get(parts[3])
        if submission is None:
            return self.reply(404, {"error": "unknown submission_id"})
        if parts[4] == "trace":
            body = (args.telemetry_dir / "trace.jsonl").read_bytes()
            return self.reply(200, body, "application/x-ndjson")
        ids = receipt(parts[3], submission["key"])
        submission["polls"] += 1
        if submission["polls"] == 1 or args.mode == "never-end":
            return self.reply(200, {**ids, "state": "running", "report": None})
        report = json.loads(example("episode-001", "report.json").read_text(encoding="utf-8"))
        report["key"] = submission["key"]
        if args.mode == "failed-report":
            report.update(status="failed", stop_reason="stub_failure")
        self.reply(200, {**ids, "state": "ended", "report": report})


if args.action == "catalog":
    print(example("catalogs", "system.json").read_text(encoding="utf-8"), end="")
else:
    for flag in ("config", "telemetry_dir", "workspace_dir", "environment_url"):
        if getattr(args, flag) is None:
            parser.error(f"--{flag.replace('_', '-')} is required")
    validate("configuration", json.loads(args.config.read_text(encoding="utf-8")))
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
