"""The conformance test: what a mountable system image or environment image must do.

`conform_system(image)` and `conform_environment(image)` each return a list of checks. A check
is `(name, passed, detail)`. The check names are the items of the two requirement lists in
`CONTRACTS.md`. Each launches the image with the variables of its contract, as the harness
does, and stops the container at the end. No check calls a model.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

from telos_contracts import (
    CONTRACT_VERSION,
    CatalogError,
    _package_or_source,
    examples_dir,
    validate,
    validate_catalog,
)

EMBEDDED = ("work_order", "work_result")
START_TIMEOUT_S = 30.0
POLL_INTERVAL_S = 0.2
FRONT_PORT = 8090
ENVIRONMENT_PORT = 8000
CONFIG_PATH = "/etc/telos/config.json"
PROBE_IMAGE = "python:3.12-slim"
STUB_IMAGES = {
    "system": f"telos-contracts-stub-system:{CONTRACT_VERSION}",
    "environment": f"telos-contracts-stub-environment:{CONTRACT_VERSION}",
}
# A small HTTP client that runs in the network namespace of a container. It prints one JSON
# object: the status (0 when there is no reply) and the body.
PROBE = """
import json, sys, urllib.request, urllib.error
method, url = sys.argv[1], sys.argv[2]
try:
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=10) as r:
        print(json.dumps({"status": r.status, "body": r.read().decode("utf-8", "replace")}))
except urllib.error.HTTPError as e:
    print(json.dumps({"status": e.code, "body": e.read().decode("utf-8", "replace")}))
except Exception as e:
    print(json.dumps({"status": 0, "body": str(e)}))
"""


class Stop(Exception):
    """A check failed, and the checks after it cannot run."""


@dataclass
class Checks:
    """The list of checks, and the containers and networks to remove at the end."""

    items: list[tuple[str, bool, str]] = field(default_factory=list)
    containers: list[str] = field(default_factory=list)
    networks: list[str] = field(default_factory=list)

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

    def clean_up(self) -> None:
        for container in self.containers:
            docker("rm", "-f", container, check=False)
        for network in self.networks:
            docker("network", "rm", network, check=False)


def docker(*args: str, check: bool = True, timeout: float = 120, stdin: str | None = None) -> str:
    """Run one docker command and return its stdout."""
    done = subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        input=stdin,
    )
    if check and done.returncode != 0:
        raise RuntimeError(f"docker {args[0]} failed: {done.stderr.strip()[:300]}")
    return done.stdout


def said(status: int) -> str:
    """The status for a message. 0 is no reply."""
    return "no reply (connection error)" if status == 0 else str(status)


def run_catalog(checks: Checks, image: str, kind: str) -> dict:
    """Run `docker run <image> catalog` and return the catalog. The catalog must be of this kind."""
    try:
        done = subprocess.run(
            ["docker", "run", "--rm", image, "catalog"], capture_output=True, text=True, timeout=120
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


def container_state(container: str) -> tuple[str, str]:
    """The status of the container and of its healthcheck (empty when it has none)."""
    out = docker(
        "inspect", "-f", "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}",
        container,
    )  # fmt: skip
    parts = out.split()
    return parts[0], parts[1] if len(parts) > 1 else ""


def wait_healthy(checks: Checks, name: str, container: str) -> None:
    """Wait until the healthcheck of the container says healthy."""
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        status, health = container_state(container)
        if status == "exited":
            logs = docker("logs", "--tail", "5", container, check=False).strip().splitlines()
            last = logs[-1] if logs else ""
            checks.fail(f"{name}-starts", f"the {name} exited before it was healthy: {last[:200]}")
        if status == "running" and not health:
            checks.fail(f"{name}-starts", f"the {name} image has no HEALTHCHECK")
        if health == "healthy":
            checks.ok(f"{name}-starts")
            return
        time.sleep(POLL_INTERVAL_S)
    checks.fail(f"{name}-starts", f"the {name} was not healthy after {START_TIMEOUT_S} s")


def exec_http(
    container: str, method: str, url: str, body: dict | None = None
) -> tuple[int, str, str]:
    """One HTTP call by `docker exec` with curl inside the container: status, content type, body."""
    data = None if body is None else json.dumps(body)
    args = [
        "exec",
        "-i",
        container,
        "curl",
        "-s",
        "-S",
        "-X",
        method,
        "-w",
        "\n%{http_code}\n%{content_type}",
    ]
    if data is not None:
        args += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
    args.append(url)
    done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60, input=data)
    if done.returncode != 0:
        return 0, "", done.stderr.strip()
    *body_lines, status, content_type = done.stdout.split("\n")
    return int(status or 0), content_type, "\n".join(body_lines)


def probe_http(container: str, method: str, url: str) -> tuple[int, str]:
    """One HTTP call from a probe container in the network namespace of `container`."""
    out = docker(
        "run", "--rm", "--network", f"container:{container}", PROBE_IMAGE,
        "python", "-c", PROBE, method, url,
    )  # fmt: skip
    reply = json.loads(out.strip().splitlines()[-1])
    return reply["status"], reply["body"]


def example_configuration(catalog: dict) -> dict:
    """The example configuration with `null_form` in every slot and the standard controls."""
    path = examples_dir() / "episode-001" / "configuration.json"
    configuration = json.loads(path.read_text(encoding="utf-8"))
    slots = {}
    for slot in catalog["slots"]:
        null_form = next(form for form in slot["forms"] if form["name"] == "null_form")
        params = {param["name"]: param["example"] for param in null_form["params"]}
        slots[slot["name"]] = {"form": "null_form", "params": params}
    controls = {name: values[0]["name"] for name, values in catalog["controls"].items()}
    configuration["slots"] = slots
    configuration["controls"] = controls
    configuration["model"]["id"] = controls["model_id"]
    return configuration


def check_trace(checks: Checks, lines: list[str], key: str) -> None:
    events = []
    for number, line in enumerate(lines):
        try:
            event = json.loads(line)
            validate("trace_event", event)
        except (json.JSONDecodeError, ValidationError) as error:
            message = error.message if isinstance(error, ValidationError) else str(error)
            checks.fail("trace-lines", f"line {number} does not validate: {message}")
        events.append(event)
    checks.check("trace-lines", bool(events), "the trace has no line")
    for event in events:
        if event["event"] in EMBEDDED:
            try:
                validate(event["event"], event["output"])
            except ValidationError as error:
                checks.fail(
                    "trace-messages",
                    f"the {event['event']} at seq {event['seq']} does not validate: "
                    f"{error.message}",
                )
    checks.ok("trace-messages")
    checks.check(
        "trace-seq",
        [event["seq"] for event in events] == list(range(len(events))),
        "the seq values are not 0, 1, 2, ... in order",
    )
    checks.check(
        "trace-id",
        {event["key"] for event in events} == {key},
        f"a trace line names a key other than {key!r}",
    )


def check_environment_trace(checks: Checks, lines: list[str], arm_id: str) -> None:
    events = []
    for number, line in enumerate(lines):
        try:
            event = json.loads(line)
            validate("environment_trace_event", event)
        except (json.JSONDecodeError, ValidationError) as error:
            message = error.message if isinstance(error, ValidationError) else str(error)
            checks.fail("trace-lines", f"line {number} does not validate: {message}")
        events.append(event)
    checks.check("trace-lines", bool(events), "the trace has no line")
    checks.check(
        "trace-seq",
        [event["seq"] for event in events] == list(range(len(events))),
        "the seq values are not 0, 1, 2, ... in order",
    )
    checks.check(
        "trace-id",
        {event["arm_id"] for event in events} == {arm_id},
        f"a trace line names an arm other than {arm_id!r}",
    )


def submit(checks: Checks, container: str, base: str, key: str, name: str) -> dict:
    body = {"contract_version": CONTRACT_VERSION, "task": "Solve the puzzle.", "key": key}
    validate("submission", body)
    status, _, raw = exec_http(container, "POST", f"{base}/interface/submissions", body)
    checks.check(f"{name}-call", status == 201, f"the submit call replied {said(status)}, not 201")
    try:
        receipt = json.loads(raw)
    except json.JSONDecodeError:
        checks.fail("receipt-valid", "the receipt is not JSON")
    checks.valid(
        "receipt-valid" if name == "submit" else f"{name}-receipt", "submission_receipt", receipt
    )
    if name == "submit":
        checks.check(
            "receipt-id",
            receipt["key"] == key,
            f"the receipt names {receipt['key']!r}, not {key!r}",
        )
    return receipt


def conform_system(
    image: str, timeout_s: float = 60.0, environment_image: str | None = None
) -> Checks:
    """Run the requirements for a mountable system image. Return the checks."""
    checks = Checks()
    key = "conform-001"
    arm_id = "conform"
    run_id = uuid.uuid4().hex[:8]
    environment_image = environment_image or STUB_IMAGES["environment"]
    base = f"http://localhost:{FRONT_PORT}"
    with tempfile.TemporaryDirectory(prefix="telos-conform-") as run_dir:
        telemetry_dir = Path(run_dir, "telemetry")
        workspace_dir = Path(run_dir, "workspace")
        environment_dir = Path(run_dir, "environment")
        for directory in (telemetry_dir, workspace_dir, environment_dir):
            directory.mkdir()
        try:
            catalog = run_catalog(checks, image, "system_catalog")
            configuration = example_configuration(catalog)
            network = f"conform-{run_id}"
            docker("network", "create", network)
            checks.networks.append(network)
            system = f"conform-system-{run_id}"
            checks.containers.append(system)
            docker(
                "create", "--name", system, "--network", network,
                "-e", f"ARM_ID={arm_id}",
                "-e", "TELOS_COMMIT=conform",
                "-e", f"TELOS_CONFIG={json.dumps(configuration)}",
                "-e", "TELEMETRY_DIR=/telemetry",
                "-e", f"ENVIRONMENT_URL=http://localhost:{ENVIRONMENT_PORT}",
                "-v", f"{telemetry_dir}:/telemetry",
                "-v", f"{workspace_dir}:/workspace",
                image,
            )  # fmt: skip
            docker("start", system)
            environment = f"conform-environment-{run_id}"
            checks.containers.append(environment)
            docker(
                "run", "-d", "--name", environment, "--network", f"container:{system}",
                "-e", f"ARM_ID={arm_id}",
                "-e", 'ENV_CONFIG={"variant": "word-on-page", "seed": 1, "difficulty": {}}',
                "-e", "TELEMETRY_DIR=/telemetry",
                "-v", f"{environment_dir}:/telemetry",
                environment_image,
            )  # fmt: skip
            wait_healthy(checks, "environment-stub", environment)
            wait_healthy(checks, "system", system)
            stat = docker("exec", system, "stat", "-c", "%U %a", CONFIG_PATH, check=False).split()
            checks.check(
                "config-file",
                stat[:1] == ["root"] and stat[1:] in (["444"], ["440"], ["400"]),
                f"{CONFIG_PATH} is not a read-only file owned by root: "
                f"{' '.join(stat) or 'absent'}",
            )
            receipt = submit(checks, system, base, key, "submit")
            result_url = f"{base}/interface/submissions/{receipt['submission_id']}/result"
            deadline = time.monotonic() + timeout_s
            result = None
            while True:
                if container_state(system)[0] != "running":
                    checks.fail("alive", "the system container exited before the result was ended")
                status, _, raw = exec_http(system, "GET", result_url)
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
                report["key"] == key,
                f"the report names {report['key']!r}, not {key!r}",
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
            check_trace(checks, lines, key)
            trace_url = f"{base}/interface/submissions/{receipt['submission_id']}/trace"
            status, content_type, raw = exec_http(system, "GET", trace_url)
            checks.check(
                "trace-call",
                status == 200 and "ndjson" in content_type,
                f"the trace call replied {said(status)} {content_type!r}",
            )
            checks.check(
                "trace-call-lines",
                raw.splitlines() == lines,
                "the trace call does not give the lines of trace.jsonl",
            )
            submit(checks, system, base, "conform-002", "second-submit")
        except Stop:
            pass
        except RuntimeError as error:
            checks.items.append(("docker", False, str(error)))
        finally:
            checks.clean_up()
    return checks


def conform_environment(image: str) -> Checks:
    """Run the requirements for a mountable environment image. Return the checks."""
    checks = Checks()
    arm_id = "conform"
    run_id = uuid.uuid4().hex[:8]
    base = f"http://localhost:{ENVIRONMENT_PORT}"
    with tempfile.TemporaryDirectory(prefix="telos-conform-") as run_dir:
        telemetry_dir = Path(run_dir, "telemetry")
        telemetry_dir.mkdir()
        try:
            catalog = run_catalog(checks, image, "environment_catalog")
            difficulty = {param["name"]: param["example"] for param in catalog["difficulty"]}
            config = {
                "variant": catalog["variants"][0]["name"],
                "seed": 1,
                "difficulty": difficulty,
            }
            environment = f"conform-environment-{run_id}"
            checks.containers.append(environment)
            docker(
                "run", "-d", "--name", environment,
                "-e", f"ARM_ID={arm_id}",
                "-e", f"ENV_CONFIG={json.dumps(config)}",
                "-e", "TELEMETRY_DIR=/telemetry",
                "-v", f"{telemetry_dir}:/telemetry",
                image,
            )  # fmt: skip
            wait_healthy(checks, "environment", environment)
            status, _ = probe_http(environment, "GET", f"{base}/")
            checks.check("environment-url", status == 200, f"GET / replied {said(status)}, not 200")
            status, _ = probe_http(environment, "GET", f"{base}/control/")
            checks.check(
                "no-control", status == 404, f"GET /control/ replied {said(status)}, not 404"
            )
            trace_path = telemetry_dir / "trace.jsonl"
            checks.check(
                "trace-file", trace_path.is_file(), "no trace.jsonl in the telemetry directory"
            )
            check_environment_trace(
                checks, trace_path.read_text(encoding="utf-8").splitlines(), arm_id
            )
            docker("stop", "-t", "10", environment)
            outcome_path = telemetry_dir / "outcome.json"
            checks.check("outcome-file", outcome_path.is_file(), "no outcome.json after the stop")
            try:
                outcome = json.loads(outcome_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                checks.fail("outcome-valid", "outcome.json is not JSON")
            checks.valid("outcome-valid", "outcome", outcome)
            checks.check(
                "outcome-id",
                outcome["arm_id"] == arm_id,
                f"the outcome names {outcome['arm_id']!r}, not {arm_id!r}",
            )
            checks.check(
                "outcome-answer-key", outcome["answer_key"] is not None, "answer_key is null"
            )
        except Stop:
            pass
        except RuntimeError as error:
            checks.items.append(("docker", False, str(error)))
        finally:
            checks.clean_up()
    return checks


def build_context() -> Path:
    """Make a build context for the stub images: `telos_contracts/` with the schemas and the
    examples inside it, as a wheel lays it out. The caller removes the directory."""
    context = Path(tempfile.mkdtemp(prefix="telos-stubs-"))
    package = Path(__file__).resolve().parent
    target = context / "telos_contracts"
    shutil.copytree(
        package, target, ignore=shutil.ignore_patterns("__pycache__", "schemas", "examples")
    )
    shutil.copytree(_package_or_source("schemas"), target / "schemas")
    shutil.copytree(_package_or_source("examples"), target / "examples")
    return context


def build_stubs(mode: str = "ok", tag_suffix: str = "") -> dict[str, str]:
    """Build the two stub images. Return their tags."""
    context = build_context()
    tags = {}
    try:
        for kind, tag in STUB_IMAGES.items():
            tag = tag + tag_suffix
            dockerfile = context / "telos_contracts" / "stubs" / f"Dockerfile.{kind}"
            docker(
                "build", "-q", "-t", tag, "--build-arg", f"MODE={mode}",
                "-f", str(dockerfile), str(context), timeout=900,
            )  # fmt: skip
            tags[kind] = tag
    finally:
        shutil.rmtree(context, ignore_errors=True)
    return tags


def report(kind: str, checks: Checks) -> int:
    """Print the result and return the exit code."""
    failed = [(name, detail) for name, passed, detail in checks.items if not passed]
    if not failed:
        print(f"conform {kind}: {len(checks.items)} checks passed")
        return 0
    for name, detail in failed:
        print(f"conform {kind}: FAIL {name}: {detail}")
    return 1
