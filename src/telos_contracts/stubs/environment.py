"""The environment stub: `catalog`, the two `/control` calls, and one page at `/`.

Its outcome is the example outcome. `elapsed_s` is null until the first request outside
`/control`. Failure mode: `--keep-outcome-id` keeps the example episode id in the outcome.
"""

import argparse
import json
from http.server import HTTPServer

from telos_contracts.stubs import JsonHandler, example

parser = argparse.ArgumentParser()
parser.add_argument("action", nargs="?", choices=["catalog", "serve"], default="serve")
parser.add_argument("--host")
parser.add_argument("--port", type=int)
parser.add_argument("--log", help="each request goes here, one JSON line")
parser.add_argument("--keep-outcome-id", action="store_true", help="a failure mode")
args = parser.parse_args()
state = {"episode_id": None, "agent_requests": 0}

PAGE = b"<html><body><h1>Stage 1</h1><p>The word is: lantern</p></body></html>"


class Handler(JsonHandler):
    log_path = args.log

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        self.note(raw)
        if self.path != "/control/episodes" or state["episode_id"] is not None:
            return self.reply(409, {"error": "one episode only"})
        state["episode_id"] = json.loads(raw)["episode_id"]
        url = f"http://{args.host}:{args.port}"
        self.reply(201, {"episode_id": state["episode_id"], "environment_url": url})

    def do_GET(self) -> None:
        self.note()
        if self.path == f"/control/episodes/{state['episode_id']}/outcome":
            return self.reply(200, self.outcome())
        if self.path.startswith("/control/"):
            return self.reply(404, {"error": "unknown"})
        state["agent_requests"] += 1
        self.reply(200, PAGE, "text/html; charset=utf-8")

    def outcome(self) -> dict:
        outcome = json.loads(example("episode-001", "outcome.json").read_text(encoding="utf-8"))
        if not args.keep_outcome_id:
            outcome["episode_id"] = state["episode_id"]
        if state["agent_requests"] == 0:
            outcome["elapsed_s"] = None
        return outcome


if args.action == "catalog":
    print(example("catalogs", "environment.json").read_text(encoding="utf-8"), end="")
elif args.host is None or args.port is None:
    parser.error("--host and --port are required")
else:
    HTTPServer((args.host, args.port), Handler).serve_forever()
