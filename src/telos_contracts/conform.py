"""The conformance test: what a mountable system or environment must do.

`conform_system(command, cwd)` and `conform_environment(command, cwd)` each return a list
of checks. A check is `(name, passed, detail)`. The check names are the items of the two
requirement lists in `CONTRACTS.md`. No check calls a model.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

from telos_contracts import CONTRACT_VERSION, CatalogError, examples_dir, validate, validate_catalog

EMBEDDED = ("observation", "work_order", "work_result")
START_TIMEOUT_S = 10.0
POLL_INTERVAL_S = 0.2


class Stop(Exception):
    """A check failed, and the checks after it cannot run."""


@dataclass
class Checks:
    """The list of checks, and the processes to stop at the end."""

    items: list[tuple[str, bool, str]] = field(default_factory=list)
    processes: list[subprocess.Popen] = field(default_factory=list)

    def ok(self, name: str, detail: str = "") -> None:
        self.items.append((name, True, detail))

    def fail(self, name: str, detail: str) -> None:
        self.items.append((name, False, detail))
        raise Stop(name)

    def check(self, name: str, passed: bool, detail: str) -> None:
        if passed:
            self.ok(name)
        else:
            self.fail(name, detail)

    def valid(self, name: str, schema: str, data: Any) -> None:
        try:
            validate(schema, data)
        except ValidationError as error:
            self.fail(name, f"{schema} does not validate: {error.message}")
        self.ok(name)

    @property
    def passed(self) -> bool:
        return all(passed for _, passed, _ in self.items)

    def stop_processes(self) -> None:
        for process in self.processes:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(method: str, url: str, body: dict | None = None) -> tuple[int, str, bytes]:
    """Return the status, the content type, and the body.

    An HTTP error is not an exception. A connection error gives the status 0.
    """
    data = None if body is None else json.dumps(body).encode()
    headers = {} if body is None else {"Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as reply:
            return reply.status, reply.headers.get("Content-Type", ""), reply.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), error.read()
    except (urllib.error.URLError, OSError) as error:
        return 0, "", str(error).encode()


def said(status: int) -> str:
    """The status for a message. 0 is no reply."""
    return "no reply (connection error)" if status == 0 else str(status)


def run_catalog(checks: Checks, command: list[str], cwd: str | None, kind: str) -> dict:
    """Run `<command> catalog` and return the catalog. The catalog must be of this kind."""
    try:
        done = subprocess.run(
            [*command, "catalog"], cwd=cwd, capture_output=True, text=True, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        checks.fail("catalog-command", f"the catalog command did not run: {error}")
    checks.check(
        "catalog-command",
        done.returncode == 0,
        f"the catalog command exited {done.returncode}: {done.stderr.strip()[:300]}",
    )
    try:
        catalog = json.loads(done.stdout)
    except json.JSONDecodeError as error:
        checks.fail("catalog-json", f"stdout is not one JSON document: {error}")
    checks.ok("catalog-json")
    try:
        found = validate_catalog(catalog)
    except (ValidationError, CatalogError) as error:
        message = error.message if isinstance(error, ValidationError) else str(error)
        checks.fail("catalog-valid", f"the catalog does not validate: {message}")
    checks.check("catalog-valid", found == kind, f"the catalog is a {found}, not a {kind}")
    return catalog


def start(checks: Checks, name: str, command: list[str], cwd: str | None, port: int) -> None:
    """Start a server process and wait until it accepts a TCP connection."""
    try:
        process = subprocess.Popen(
            command, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
        )
    except OSError as error:
        checks.fail(f"{name}-starts", f"the {name} did not start: {error}")
    checks.processes.append(process)
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            stderr = process.stderr.read().strip().splitlines() if process.stderr else []
            last = stderr[-1] if stderr else ""
            checks.fail(
                f"{name}-starts",
                f"the {name} exited with code {process.returncode} before it accepted "
                f"a connection: {last[:200]}",
            )
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                checks.ok(f"{name}-starts")
                return
        except OSError:
            time.sleep(0.1)
    checks.fail(f"{name}-starts", f"the {name} accepted no connection in {START_TIMEOUT_S} s")


def start_episode(checks: Checks, base: str, episode_id: str, body: dict) -> dict:
    status, _, raw = request("POST", f"{base}/control/episodes", body)
    checks.check("start-call", status == 201, f"the start call replied {said(status)}, not 201")
    try:
        reply = json.loads(raw)
    except json.JSONDecodeError:
        checks.fail("start-reply", "the start reply is not JSON")
    checks.check(
        "start-reply",
        isinstance(reply, dict)
        and reply.get("episode_id") == episode_id
        and isinstance(reply.get("environment_url"), str)
        and bool(reply.get("environment_url")),
        f"the start reply is not {{episode_id, environment_url}} for {episode_id}: {raw[:200]!r}",
    )
    return reply


def get_outcome(checks: Checks, name: str, base: str, episode_id: str) -> dict:
    status, _, raw = request("GET", f"{base}/control/episodes/{episode_id}/outcome")
    checks.check(f"{name}-call", status == 200, f"the outcome call replied {said(status)}, not 200")
    try:
        outcome = json.loads(raw)
    except json.JSONDecodeError:
        checks.fail(f"{name}-valid", "the outcome is not JSON")
    checks.valid(f"{name}-valid", "outcome", outcome)
    checks.check(
        f"{name}-id",
        outcome["episode_id"] == episode_id,
        f"the outcome names {outcome['episode_id']!r}, not {episode_id!r}",
    )
    return outcome


def example_submission() -> dict:
    path = examples_dir() / "episode-001" / "submission.json"
    return json.loads(path.read_text(encoding="utf-8"))


def submission_from_catalog(catalog: dict, episode_id: str, environment_url: str) -> dict:
    """The example submission with `null_form` in every slot and the standard controls."""
    submission = example_submission()
    slots = {}
    for slot in catalog["slots"]:
        null_form = next(form for form in slot["forms"] if form["name"] == "null_form")
        params = {param["name"]: param["example"] for param in null_form["params"]}
        slots[slot["name"]] = {"form": "null_form", "params": params}
    controls = {name: values[0]["name"] for name, values in catalog["controls"].items()}
    episode = submission["episode"]
    episode["episode_id"] = episode_id
    episode["environment_url"] = environment_url
    episode["configuration"] = {"slots": slots, "controls": controls}
    episode["model"]["id"] = controls["model_id"]
    return submission


def check_trace(checks: Checks, lines: list[str], episode_id: str, prefix: str) -> None:
    events = []
    for number, line in enumerate(lines):
        try:
            event = json.loads(line)
            validate("trace_event", event)
        except (json.JSONDecodeError, ValidationError) as error:
            message = error.message if isinstance(error, ValidationError) else str(error)
            checks.fail(f"{prefix}-lines", f"line {number} does not validate: {message}")
        events.append(event)
    checks.check(f"{prefix}-lines", bool(events), "the trace has no line")
    for event in events:
        if event["event"] in EMBEDDED:
            try:
                validate(event["event"], event["output"])
            except ValidationError as error:
                checks.fail(
                    f"{prefix}-messages",
                    f"the {event['event']} at seq {event['seq']} does not validate: "
                    f"{error.message}",
                )
    checks.ok(f"{prefix}-messages")
    checks.check(
        f"{prefix}-seq",
        [event["seq"] for event in events] == list(range(len(events))),
        "the seq values are not 0, 1, 2, ... in order",
    )
    checks.check(
        f"{prefix}-id",
        {event["episode_id"] for event in events} == {episode_id},
        f"a trace line names an episode other than {episode_id!r}",
    )


def conform_system(command: list[str], cwd: str | None, timeout_s: float = 60.0) -> Checks:
    """Run the requirements for a mountable system. Return the checks."""
    checks = Checks()
    episode_id = "conform-001"
    stub = [sys.executable, "-m", "telos_contracts.stubs.environment"]
    with tempfile.TemporaryDirectory(prefix="telos-conform-") as run_dir:
        telemetry_dir = Path(run_dir, "telemetry")
        workspace_dir = Path(run_dir, "workspace")
        telemetry_dir.mkdir()
        workspace_dir.mkdir()
        try:
            catalog = run_catalog(checks, command, cwd, "system_catalog")
            env_port, sys_port = free_port(), free_port()
            env_base, sys_base = f"http://127.0.0.1:{env_port}", f"http://127.0.0.1:{sys_port}"
            start(
                checks,
                "environment-stub",
                [*stub, "--host", "127.0.0.1", "--port", str(env_port)],
                None,
                env_port,
            )
            flags = [
                "--host",
                "127.0.0.1",
                "--port",
                str(sys_port),
                "--telemetry-dir",
                str(telemetry_dir),
                "--workspace-dir",
                str(workspace_dir),
            ]
            start(checks, "system", [*command, *flags], cwd, sys_port)
            checks.ok("workspace-dir")
            body = {
                "contract_version": CONTRACT_VERSION,
                "episode_id": episode_id,
                "seed": 1,
                "variant": "word-on-page",
                "difficulty": {},
            }
            environment_url = start_episode(checks, env_base, episode_id, body)["environment_url"]
            submission = submission_from_catalog(catalog, episode_id, environment_url)
            validate("submission", submission)
            status, _, raw = request("POST", f"{sys_base}/interface/submissions", submission)
            checks.check(
                "submit-call", status == 201, f"the submit call replied {said(status)}, not 201"
            )
            try:
                receipt = json.loads(raw)
            except json.JSONDecodeError:
                checks.fail("receipt-valid", "the receipt is not JSON")
            checks.valid("receipt-valid", "submission_receipt", receipt)
            checks.check(
                "receipt-id",
                receipt["episode_id"] == episode_id,
                f"the receipt names {receipt['episode_id']!r}, not {episode_id!r}",
            )
            result_url = f"{sys_base}/interface/submissions/{receipt['submission_id']}/result"
            system = checks.processes[-1]
            deadline = time.monotonic() + timeout_s
            result = None
            while True:
                if system.poll() is not None:
                    checks.fail(
                        "alive",
                        f"the system exited with code {system.returncode} "
                        "before the result was ended",
                    )
                status, _, raw = request("GET", result_url)
                checks.check(
                    "result-call", status == 200, f"the result call replied {said(status)}, not 200"
                )
                try:
                    result = json.loads(raw)
                except json.JSONDecodeError:
                    checks.fail("result-valid", "the result is not JSON")
                checks.valid("result-valid", "submission_result", result)
                if result["state"] == "ended":
                    break
                if time.monotonic() > deadline:
                    checks.fail("ended", f"the result was not ended after {timeout_s} s")
                time.sleep(POLL_INTERVAL_S)
            checks.ok("alive")
            checks.ok("ended")
            report = result["report"]
            checks.valid("report-valid", "system_report", report)
            checks.check(
                "report-id",
                report["episode_id"] == episode_id,
                f"the report names {report['episode_id']!r}, not {episode_id!r}",
            )
            checks.check(
                "report-status",
                report["status"] != "failed",
                f"the report status is failed: {report['stop_reason']}",
            )
            trace_path = telemetry_dir / "trace.jsonl"
            checks.check(
                "trace-file", trace_path.is_file(), "no trace.jsonl in the telemetry directory"
            )
            lines = trace_path.read_text(encoding="utf-8").splitlines()
            check_trace(checks, lines, episode_id, "trace")
            trace_url = f"{sys_base}/interface/submissions/{receipt['submission_id']}/trace"
            status, content_type, raw = request("GET", trace_url)
            checks.check(
                "trace-call",
                status == 200 and "ndjson" in content_type,
                f"the trace call replied {said(status)} {content_type!r}",
            )
            checks.check(
                "trace-call-lines",
                raw.decode("utf-8").splitlines() == lines,
                "the trace call does not give the lines of trace.jsonl",
            )
        except Stop:
            pass
        finally:
            checks.stop_processes()
    return checks


def conform_environment(command: list[str], cwd: str | None) -> Checks:
    """Run the requirements for a mountable environment. Return the checks."""
    checks = Checks()
    episode_id = "conform-001"
    try:
        catalog = run_catalog(checks, command, cwd, "environment_catalog")
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        start(
            checks, "environment", [*command, "--host", "127.0.0.1", "--port", str(port)], cwd, port
        )
        difficulty = {param["name"]: param["example"] for param in catalog["difficulty"]}
        body = {
            "contract_version": CONTRACT_VERSION,
            "episode_id": episode_id,
            "seed": 1,
            "variant": catalog["variants"][0]["name"],
            "difficulty": difficulty,
        }
        reply = start_episode(checks, base, episode_id, body)
        outcome = get_outcome(checks, "outcome", base, episode_id)
        checks.check(
            "outcome-answer-key",
            outcome["answer_key"] is not None,
            "answer_key is null before completion",
        )
        checks.check(
            "outcome-elapsed-null",
            outcome["elapsed_s"] is None,
            f"elapsed_s is {outcome['elapsed_s']!r} before any agent request, not null",
        )
        status, _, _ = request("GET", reply["environment_url"])
        checks.check(
            "environment-url",
            status == 200,
            f"GET {reply['environment_url']} replied {said(status)}, not 200",
        )
        get_outcome(checks, "outcome-after", base, episode_id)
    except Stop:
        pass
    finally:
        checks.stop_processes()
    return checks


def report(kind: str, checks: Checks) -> int:
    """Print the result and return the exit code."""
    failed = [(name, detail) for name, passed, detail in checks.items if not passed]
    if not failed:
        print(f"conform {kind}: {len(checks.items)} checks passed")
        return 0
    for name, detail in failed:
        print(f"conform {kind}: FAIL {name}: {detail}")
    return 1
