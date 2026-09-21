"""Two stubs, the counterparts of the conformance episode. Each runs with `python -m`.

Neither calls a model. `write_stub_checkouts` in `judge.py` writes a repository for each from
`Dockerfile.checkout` and `start-checkout.sh` here.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from telos_contracts import examples_dir


def example(*parts: str) -> Path:
    """Return the path of one example file, for example `example("catalogs", "system.json")`."""
    return examples_dir().joinpath(*parts)


class JsonHandler(BaseHTTPRequestHandler):
    """A request handler with a JSON reply and an optional request log."""

    log_path: str | None = None

    def reply(self, status: int, data: object, content_type: str = "application/json") -> None:
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def note(self, body: str = "") -> None:
        # One line for each request. The harness tests read it.
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as log:
                line = {"method": self.command, "path": self.path, "body": body}
                log.write(json.dumps(line) + "\n")

    def log_message(self, *args: object) -> None:
        pass  # Keep stderr quiet.
