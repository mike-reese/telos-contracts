"""The environment stub as a process: the grade signal. No Docker.

The stub is started with `python -m` as the startup script of its image starts it, on a free
port. The test sends it `SIGUSR1` as the harness does with `docker kill --signal=USR1`, and reads
its stdout line by line as the harness does.
"""

from __future__ import annotations

import json
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Stdout:
    """The stub's stdout, read on a thread as it comes: one record per line."""

    def __init__(self, pipe) -> None:
        self.lines: list[str] = []
        self.thread = threading.Thread(target=self._read, args=(pipe,), daemon=True)
        self.thread.start()

    def _read(self, pipe) -> None:
        for line in pipe:
            self.lines.append(line.decode("utf-8"))

    def records(self) -> list[dict]:
        return [json.loads(line) for line in list(self.lines)]


def wait_until(condition, timeout_s: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "the stub did not do it within the timeout"
        time.sleep(0.05)


@pytest.fixture
def stub():
    port = free_port()
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "telos_contracts.stubs.environment",
            "serve",
            "--config",
            "{}",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],  # fmt: skip
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    stdout = Stdout(process.stdout)
    try:
        wait_until(lambda: any(r["event"] == "ready" for r in stdout.records()))
        yield process, stdout, port
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def test_the_stub_writes_a_terminal_on_the_grade_signal_and_still_serves_after_it(stub):
    process, stdout, port = stub
    assert [r["event"] for r in stdout.records()] == ["ready"]
    process.send_signal(signal.SIGUSR1)
    wait_until(lambda: any(r["event"] == "terminal" for r in stdout.records()))
    terminal = [r for r in stdout.records() if r["event"] == "terminal"][-1]
    assert terminal["payload"]["status"] == "completed"
    assert terminal["payload"]["score"] == 0.9302
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as reply:
        assert reply.status == 200
    assert process.poll() is None


def test_the_stop_after_the_grade_writes_one_more_terminal_and_the_process_exits_0(stub):
    process, stdout, port = stub
    process.send_signal(signal.SIGUSR1)
    wait_until(lambda: any(r["event"] == "terminal" for r in stdout.records()))
    process.terminate()
    assert process.wait(timeout=10) == 0
    stdout.thread.join(timeout=10)
    assert [r["event"] for r in stdout.records()] == ["ready", "terminal", "terminal"]
