"""The client library: one class that writes the record envelope.

A repository calls `ready` once, then `emit`, `measure`, and `terminal`. The library stamps
the key the harness handed in, the sequence number, and the time; validates each record against
`record` and the reserved payload schemas; appends one line to `records.jsonl`; and flushes. A
bad call raises in the repository's process, before anything is written, so a fault shows where
it is made. One instance per container: it holds the one sequence.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from telos_contracts import CONTRACT_VERSION, validate

RECORD_FILE = "records.jsonl"
RESERVED_EVENTS = ("ready", "measurement", "terminal")


class Telemetry:
    """The writer of `<telemetry_dir>/records.jsonl` for one container, keyed by the arm key."""

    def __init__(self, telemetry_dir: str | Path, key: str) -> None:
        self.path = Path(telemetry_dir) / RECORD_FILE
        self.key = key
        self._seq = 0
        self._lock = threading.Lock()

    def ready(self) -> dict[str, Any]:
        """Write the `ready` record: the first record of the stream, once, after the bind.

        Call it after the listener is bound and before the first request is served. A call
        after any other record raises: `ready` is the first record or it is a fault.
        """
        with self._lock:
            if self._seq != 0:
                raise ValueError(
                    f"`ready` must be the first record; {self._seq} record(s) are written"
                )
            return self._write("ready", {})

    def emit(self, event: str, payload: Any) -> dict[str, Any]:
        """Write one record with an event name the repository chose. Return the record."""
        if event in RESERVED_EVENTS:
            raise ValueError(
                f"{event!r} is a reserved event name; "
                "call `ready`, `measure`, or `terminal` instead"
            )
        with self._lock:
            return self._write(event, payload)

    def measure(self, name: str, value: float, of: float | None = None) -> dict[str, Any]:
        """Write one `measurement` record: a name the catalog declares, a number, and a total."""
        with self._lock:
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
        with self._lock:
            return self._write("terminal", payload)

    def _write(self, event: str, payload: Any) -> dict[str, Any]:
        # The caller holds the lock.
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
