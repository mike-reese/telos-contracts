"""The client library: one class that writes the record envelope to stdout.

A repository calls `ready` once, then `emit`, `measure`, and `terminal`. The library stamps
the sequence number and the time; validates each record against `record` and the reserved
payload schemas; writes one line to stdout; and flushes. The container does not know where its
stdout goes: the harness reads it and keeps the lines. A bad call raises in the repository's
process, before anything is written, so a fault shows where it is made. One instance per
container: it holds the one sequence. Nothing else in the process may write to stdout.
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import UTC, datetime
from typing import Any, TextIO

from telos_contracts import CONTRACT_VERSION, validate

RESERVED_EVENTS = ("ready", "measurement", "terminal")
NO_SCORE = object()  # the default of `terminal`: the record has no `score` field


class Telemetry:
    """The writer of one container's records, one JSON line each on stdout.

    `stream` is for tests and tools that run a server in their own process; a container passes
    nothing and gets `sys.stdout` at the moment of each write.
    """

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream
        self._seq = 0
        self._lock = threading.Lock()

    @property
    def stream(self) -> TextIO:
        return self._stream if self._stream is not None else sys.stdout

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
        score: float | None | object = NO_SCORE,
        detail: Any = None,
    ) -> dict[str, Any]:
        """Write one `terminal` record: the final word of the container, when its work has
        ended and never before. The last one is final.

        An environment passes `score`, a number or None: the grade. A system passes none, and
        its terminal has no `score` field. A score held while the work goes on is a
        measurement, `score`, not a terminal.
        """
        payload: dict[str, Any] = {"status": status, "completed": completed}
        if score is not NO_SCORE:
            payload["score"] = score
        payload["detail"] = detail
        with self._lock:
            return self._write("terminal", payload)

    def _write(self, event: str, payload: Any) -> dict[str, Any]:
        # The caller holds the lock.
        record = {
            "contract_version": CONTRACT_VERSION,
            "seq": self._seq,
            "time": utc_now(),
            "event": event,
            "payload": payload,
        }
        validate("record", record)
        line = json.dumps(record, ensure_ascii=False, allow_nan=False)
        stream = self.stream
        stream.write(line + "\n")
        stream.flush()
        self._seq += 1
        return record


def utc_now() -> str:
    """The time now: UTC, RFC 3339, with the letter Z."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
