"""The system stub: `catalog`, the three `/interface` calls, and one file in the workspace.

It writes the example trace after the submit call. The failure modes are the `--mode` values.
`reject-workspace-dir` makes the stub refuse the fourth start flag, as an old system would.
"""

import argparse
import json
import os
from http.server import HTTPServer
from pathlib import Path

from telos_contracts.stubs import JsonHandler, example

MODES = (
    "ok",
    "exit-after-receipt",
    "never-end",
    "invalid-line",
    "failed-report",
    "reject-workspace-dir",
)
FLAGS = ("host", "port", "telemetry_dir", "workspace_dir")
parser = argparse.ArgumentParser()
parser.add_argument("action", nargs="?", choices=["catalog", "serve"], default="serve")
parser.add_argument("--host")
parser.add_argument("--port", type=int)
parser.add_argument("--telemetry-dir", type=Path)
parser.add_argument("--workspace-dir", type=Path)
parser.add_argument("--log", help="each request goes here, one JSON line")
parser.add_argument("--mode", choices=MODES, default="ok")
args = parser.parse_args()
state = {"episode_id": None, "polls": 0}


def ids() -> dict:
    version = json.loads(example("episode-001", "receipt.json").read_text(encoding="utf-8"))
    return {**version, "episode_id": state["episode_id"]}


def write_trace() -> None:
    text = example("episode-001", "trace.jsonl").read_text(encoding="utf-8")
    lines = text.replace("episode-001", state["episode_id"]).splitlines()
    if args.mode == "exit-after-receipt":
        lines = lines[: len(lines) // 2]
    if args.mode == "invalid-line":
        lines[3] = json.dumps({**json.loads(lines[3]), "loop": "middle"})
    with (args.telemetry_dir / "trace.jsonl").open("a", encoding="utf-8") as trace:
        trace.write("\n".join(lines) + "\n")
    (args.workspace_dir / "notes.txt").write_text("The agent wrote this file.\n", encoding="utf-8")


class Handler(JsonHandler):
    log_path = args.log

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        self.note(raw)
        state["episode_id"] = json.loads(raw)["episode"]["episode_id"]
        self.reply(201, ids())
        write_trace()
        if args.mode == "exit-after-receipt":
            os._exit(3)

    def do_GET(self) -> None:
        self.note()
        if self.path.endswith("/trace"):
            body = (args.telemetry_dir / "trace.jsonl").read_bytes()
            return self.reply(200, body, "application/x-ndjson")
        state["polls"] += 1
        if state["polls"] == 1 or args.mode == "never-end":
            return self.reply(200, {**ids(), "state": "running", "report": None})
        report = json.loads(example("episode-001", "report.json").read_text(encoding="utf-8"))
        report["episode_id"] = state["episode_id"]
        if args.mode == "failed-report":
            report.update(status="failed", stop_reason="stub_failure")
        self.reply(200, {**ids(), "state": "ended", "report": report})


if args.action == "catalog":
    print(example("catalogs", "system.json").read_text(encoding="utf-8"), end="")
elif args.mode == "reject-workspace-dir" and args.workspace_dir is not None:
    parser.error("unrecognized arguments: --workspace-dir")
elif any(getattr(args, flag) is None for flag in FLAGS):
    parser.error("--host, --port, --telemetry-dir, and --workspace-dir are required")
else:
    HTTPServer((args.host, args.port), Handler).serve_forever()
