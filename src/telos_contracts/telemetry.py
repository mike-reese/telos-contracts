"""The client library: one class that writes the record envelope.

A repository calls `emit`, `measure`, and `terminal`. The library stamps the key the harness
handed in, the sequence number, and the time; validates each record against `record` and the
reserved payload schemas; appends one line to `records.jsonl`; and flushes. A bad call raises
in the repository's process, before anything is written, so a fault shows where it is made.
One instance per container: it holds the one sequence.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from telos_contracts import CONTRACT_VERSION, validate

RECORD_FILE = "records.jsonl"
RESERVED_EVENTS = ("measurement", "terminal")


class Telemetry:
    """The writer of `<telemetry_dir>/records.jsonl` for one container, keyed by the arm key."""

    def __init__(self, telemetry_dir: str | Path, key: str) -> None:
        self.path = Path(telemetry_dir) / RECORD_FILE
        self.key = key
        self._seq = 0
        self._lock = threading.Lock()

    def emit(self, event: str, payload: Any) -> dict[str, Any]:
        """Write one record with an event name the repository chose. Return the record."""
        if event in RESERVED_EVENTS:
            raise ValueError(
                f"{event!r} is a reserved event name; call `measure` or `terminal` instead"
            )
        return self._write(event, payload)

    def measure(self, name: str, value: float, of: float | None = None) -> dict[str, Any]:
        """Write one `measurement` record: a name the catalog declares, a number, and a total."""
        return self._write("measurement", {"name": name, "value": value, "of": of})

    def terminal(
        self,
        status: str,
        completed: bool | None = None,
        score: float | None = None,
        detail: Any = None,
    ) -> dict[str, Any]:
        """Write one `terminal` record: the final word of the container. The last one is final."""
        payload = {"status": status, "completed": completed, "score": score, "detail": detail}
        return self._write("terminal", payload)

    def _write(self, event: str, payload: Any) -> dict[str, Any]:
        with self._lock:
            record = {
                "contract_version": CONTRACT_VERSION,
                "key": self.key,
                "seq": self._seq,
                "time": utc_now(),
                "event": event,
                "payload": payload,
            }
            validate("record", record)
            line = json.dumps(record, ensure_ascii=False, allow_nan=False)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(line + "\n")
                file.flush()
            self._seq += 1
            return record


def utc_now() -> str:
    """The time now: UTC, RFC 3339, with the letter Z."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
