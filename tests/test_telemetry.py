"""The client library writes the envelope. Each test reads the lines it wrote."""

from __future__ import annotations

import io
import json
import threading

import pytest
from jsonschema import ValidationError

from telos_contracts import Telemetry, validate


def records(stream: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_the_three_calls_write_lines_that_validate():
    stream = io.StringIO()
    telemetry = Telemetry(stream)
    telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
    telemetry.measure("stages_completed", 2, of=7)
    telemetry.terminal("completed", completed=True, score=0.5, detail={"answer": "x"})
    written = records(stream)
    for record in written:
        validate("record", record)
    assert [r["event"] for r in written] == ["request", "measurement", "terminal"]
    assert written[1]["payload"] == {"name": "stages_completed", "value": 2, "of": 7}
    assert written[2]["payload"]["score"] == 0.5


def test_a_record_carries_no_key():
    record = Telemetry(io.StringIO()).emit("step", 1)
    assert set(record) == {"contract_version", "seq", "time", "event", "payload"}


def test_a_container_writes_to_its_stdout(capsys):
    Telemetry().emit("step", 1)
    line = capsys.readouterr().out
    assert json.loads(line)["event"] == "step" and line.endswith("\n")


def test_the_sequence_starts_at_zero_and_steps_by_one():
    stream = io.StringIO()
    telemetry = Telemetry(stream)
    for step in range(4):
        assert telemetry.emit("step", step)["seq"] == step
    assert [r["seq"] for r in records(stream)] == [0, 1, 2, 3]


def test_emit_refuses_a_reserved_event_name():
    stream = io.StringIO()
    telemetry = Telemetry(stream)
    with pytest.raises(ValueError, match="reserved"):
        telemetry.emit("ready", {})
    with pytest.raises(ValueError, match="reserved"):
        telemetry.emit("measurement", {"name": "x", "value": 1, "of": None})
    with pytest.raises(ValueError, match="reserved"):
        telemetry.emit("terminal", {"status": "completed"})
    assert stream.getvalue() == ""


def test_ready_writes_the_first_record_with_an_empty_payload():
    stream = io.StringIO()
    telemetry = Telemetry(stream)
    telemetry.ready()
    telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
    written = records(stream)
    validate("record", written[0])
    assert (written[0]["seq"], written[0]["event"], written[0]["payload"]) == (0, "ready", {})
    assert written[1]["event"] == "request"


def test_ready_after_another_record_raises_and_writes_nothing():
    stream = io.StringIO()
    telemetry = Telemetry(stream)
    telemetry.ready()
    telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
    with pytest.raises(ValueError, match="first"):
        telemetry.ready()
    assert [r["event"] for r in records(stream)] == ["ready", "request"]


def test_a_bad_payload_raises_before_anything_is_written():
    stream = io.StringIO()
    telemetry = Telemetry(stream)
    telemetry.emit("ok", 1)
    with pytest.raises(ValidationError):
        telemetry.measure("x", "two")
    with pytest.raises(ValidationError):
        telemetry.terminal("done")
    assert [r["seq"] for r in records(stream)] == [0]
    assert telemetry.emit("next", 2)["seq"] == 1


def test_a_system_terminal_has_no_score_field():
    record = Telemetry(io.StringIO()).terminal("truncated")
    assert record["payload"] == {"status": "truncated", "completed": None, "detail": None}


def test_an_environment_terminal_carries_its_score_even_when_null():
    record = Telemetry(io.StringIO()).terminal("truncated", score=None)
    assert "score" in record["payload"] and record["payload"]["score"] is None


def test_the_time_is_utc_with_the_letter_z():
    record = Telemetry(io.StringIO()).emit("x", None)
    assert record["time"].endswith("Z")
    validate("record", record)


def test_writes_from_threads_keep_one_sequence():
    stream = io.StringIO()
    telemetry = Telemetry(stream)

    def write() -> None:
        for _ in range(25):
            telemetry.measure("n", 1)

    threads = [threading.Thread(target=write) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(r["seq"] for r in records(stream)) == list(range(100))
