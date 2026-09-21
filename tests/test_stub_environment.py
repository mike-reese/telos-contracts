"""The environment stub as a process: the grade signal. No Docker.

The stub is started with `python -m` as the startup script of its image starts it, on a free
port, with a temporary telemetry directory. The test sends it `SIGUSR1` as the harness does with
`docker kill --signal=USR1`, and reads its record file as the harness does.
"""

from __future__ import annotations

import json
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def records_of(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]


def wait_until(condition, timeout_s: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "the stub did not do it within the timeout"
        time.sleep(0.05)


@pytest.fixture
def stub(tmp_path):
    port = free_port()
    process = subprocess.Popen(
        [
            sys.executable, "-m", "telos_contracts.stubs.environment", "serve",
            "--arm-key", "run-007-control", "--config", "{}",
            "--telemetry-dir", str(tmp_path), "--host", "127.0.0.1", "--port", str(port),
        ],  # fmt: skip
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    file = tmp_path / "records.jsonl"
    try:
        wait_until(lambda: any(r["event"] == "ready" for r in records_of(file)))
        yield process, file, port
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def test_the_stub_writes_a_terminal_on_the_grade_signal_and_still_serves_after_it(stub):
    process, file, port = stub
    assert [r["event"] for r in records_of(file)] == ["ready"]
    process.send_signal(signal.SIGUSR1)
    wait_until(lambda: any(r["event"] == "terminal" for r in records_of(file)))
    terminal = [r for r in records_of(file) if r["event"] == "terminal"][-1]
    assert terminal["payload"]["status"] == "completed"
    assert terminal["payload"]["score"] == 0.9302
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as reply:
        assert reply.status == 200
    assert process.poll() is None


def test_the_stop_after_the_grade_writes_one_more_terminal_and_the_process_exits_0(stub):
    process, file, port = stub
    process.send_signal(signal.SIGUSR1)
    wait_until(lambda: any(r["event"] == "terminal" for r in records_of(file)))
    process.terminate()
    assert process.wait(timeout=10) == 0
    assert [r["event"] for r in records_of(file)] == ["ready", "terminal", "terminal"]
