"""The client library writes the envelope. Each test reads the file it wrote."""

from __future__ import annotations

import json
import threading

import pytest
from jsonschema import ValidationError

from telos_contracts import Telemetry, validate
from telos_contracts.telemetry import RECORD_FILE


def records(telemetry: Telemetry) -> list[dict]:
    text = telemetry.path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def test_the_three_calls_write_one_file_that_validates(tmp_path):
    telemetry = Telemetry(tmp_path, "run-1-control")
    telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
    telemetry.measure("stages_completed", 2, of=7)
    telemetry.terminal("completed", completed=True, score=0.5, detail={"answer": "x"})
    written = records(telemetry)
    assert telemetry.path.name == RECORD_FILE
    for record in written:
        validate("record", record)
    assert [r["event"] for r in written] == ["request", "measurement", "terminal"]
    assert {r["key"] for r in written} == {"run-1-control"}
    assert written[1]["payload"] == {"name": "stages_completed", "value": 2, "of": 7}
    assert written[2]["payload"]["score"] == 0.5


def test_the_sequence_starts_at_zero_and_steps_by_one(tmp_path):
    telemetry = Telemetry(tmp_path, "k")
    for step in range(4):
        assert telemetry.emit("step", step)["seq"] == step
    assert [r["seq"] for r in records(telemetry)] == [0, 1, 2, 3]


def test_emit_refuses_a_reserved_event_name(tmp_path):
    telemetry = Telemetry(tmp_path, "k")
    with pytest.raises(ValueError, match="reserved"):
        telemetry.emit("ready", {})
    with pytest.raises(ValueError, match="reserved"):
        telemetry.emit("measurement", {"name": "x", "value": 1, "of": None})
    with pytest.raises(ValueError, match="reserved"):
        telemetry.emit("terminal", {"status": "completed"})
    assert not telemetry.path.exists()


def test_ready_writes_the_first_record_with_an_empty_payload(tmp_path):
    telemetry = Telemetry(tmp_path, "run-1-control")
    telemetry.ready()
    telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
    written = records(telemetry)
    validate("record", written[0])
    assert (written[0]["seq"], written[0]["event"], written[0]["payload"]) == (0, "ready", {})
    assert written[1]["event"] == "request"


def test_ready_after_another_record_raises_and_writes_nothing(tmp_path):
    telemetry = Telemetry(tmp_path, "k")
    telemetry.ready()
    telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
    with pytest.raises(ValueError, match="first"):
        telemetry.ready()
    assert [r["event"] for r in records(telemetry)] == ["ready", "request"]


def test_a_bad_payload_raises_before_anything_is_written(tmp_path):
    telemetry = Telemetry(tmp_path, "k")
    telemetry.emit("ok", 1)
    with pytest.raises(ValidationError):
        telemetry.measure("x", "two")
    with pytest.raises(ValidationError):
        telemetry.terminal("done")
    assert [r["seq"] for r in records(telemetry)] == [0]
    assert telemetry.emit("next", 2)["seq"] == 1


def test_the_terminal_defaults_are_null(tmp_path):
    record = Telemetry(tmp_path, "k").terminal("stopped")
    assert record["payload"] == {
        "status": "stopped",
        "completed": None,
        "score": None,
        "detail": None,
    }


def test_the_time_is_utc_with_the_letter_z(tmp_path):
    record = Telemetry(tmp_path, "k").emit("x", None)
    assert record["time"].endswith("Z")
    validate("record", record)


def test_writes_from_threads_keep_one_sequence(tmp_path):
    telemetry = Telemetry(tmp_path, "k")

    def write() -> None:
        for _ in range(25):
            telemetry.measure("n", 1)

    threads = [threading.Thread(target=write) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(r["seq"] for r in records(telemetry)) == list(range(100))
