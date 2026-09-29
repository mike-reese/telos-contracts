"""The judge: what a mountable system image or environment image must do, as pure functions.

`judge_catalog(kind, document)` judges a catalog document. `judge_episode(kind, evidence)` judges
the evidence of one conformance episode, a document of the schema `conformance_evidence`. Each
returns a list of checks. A check is `(name, passed, detail)`. The check names are the items of
the two requirement lists in `CONTRACTS.md`. Neither runs a process: the harness drives the
episode with the code that runs an arm and writes the evidence; the judge reads it. A check
whose input is absent is reported as failed with the detail `not reached: <why>`, so that every
list holds every name.

The module also holds what the harness needs around the episode: `example_configuration`,
`build_context`, and `write_stub_checkouts`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

from telos_contracts import (
    CONTRACT_VERSION,
    CORE_MEASUREMENTS,
    CatalogError,
    _package_or_source,
    examples_dir,
    validate,
    validate_catalog,
)

Check = tuple[str, bool, str]

KINDS = ("system", "environment")
# The two paths the harness acts on in a system container, fixed by the contract. The startup
# script writes the configuration to CONFIG_PATH. The user that runs the agent tool has the home
# AGENT_HOME; in an experiment the harness copies the login files of its computer into it.
CONFIG_PATH = "/etc/system/config.json"
AGENT_HOME = "/home/agent"
CONFIG_FILE_MODES = ("444", "440", "400")
STUB_NAMES = {kind: f"stub-{kind}" for kind in KINDS}
# The author and the date of the one commit of each stub checkout. Fixed, so that the commit
# hash is the same on every machine and the harness registers the same version everywhere.
STUB_COMMIT_NAME = "Telos contracts"
STUB_COMMIT_EMAIL = "contracts@telos.invalid"
STUB_COMMIT_DATE = "2026-01-01T00:00:00Z"


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; the kinds are {' and '.join(KINDS)}")
    return kind


def counterpart(kind: str) -> str:
    """The kind of the other container of an episode."""
    return "environment" if _kind(kind) == "system" else "system"


@dataclass
class _Checks:
    items: list[Check] = field(default_factory=list)

    def add(self, name: str, passed: bool, detail: str = "") -> bool:
        self.items.append((name, bool(passed), "" if passed else detail))
        return bool(passed)

    def not_reached(self, *names: str, why: str) -> None:
        for name in names:
            self.items.append((name, False, f"not reached: {why}"))


def _said(status: int) -> str:
    """The status for a message. 0 is no reply."""
    return "no reply" if status == 0 else str(status)


def judge_catalog(kind: str, document: Any) -> list[Check]:
    """Judge one catalog document as a catalog of this kind.

    `catalog-json`: the document is a JSON object. `catalog-valid`: it validates under
    `validate_catalog`. `catalog-kind`: it is a catalog of the kind under test.
    """
    _kind(kind)
    checks = _Checks()
    if not checks.add(
        "catalog-json",
        isinstance(document, dict),
        f"the document is not a JSON object but {type(document).__name__}",
    ):
        checks.not_reached("catalog-valid", "catalog-kind", why="the document is not an object")
        return checks.items
    try:
        found = validate_catalog(document)
    except (ValidationError, CatalogError) as error:
        message = error.message if isinstance(error, ValidationError) else str(error)
        checks.add("catalog-valid", False, f"the catalog does not validate: {message}")
        checks.not_reached("catalog-kind", why="the catalog does not validate")
        return checks.items
    checks.add("catalog-valid", True)
    checks.add(
        "catalog-kind",
        found == f"{kind}_catalog",
        f"the catalog is a {found}, not a {kind}_catalog",
    )
    return checks.items


@dataclass
class _Stream:
    """The stdout of one container, as the evidence holds it: the lines as the harness read them."""

    lines: list[str]
    # One entry per line: the parsed object, or None when the line is not a JSON object.
    parsed: list[dict | None]
    # (line number, message) for each line that is not a valid `record`.
    problems: list[tuple[int, str]]

    @property
    def records(self) -> list[dict]:
        return [record for record in self.parsed if record is not None]

    def events(self) -> list[Any]:
        return [record.get("event") for record in self.records]

    def terminals(self) -> list[dict]:
        return [record for record in self.records if record.get("event") == "terminal"]


def _parse(lines: list[str]) -> _Stream:
    parsed: list[dict | None] = []
    problems: list[tuple[int, str]] = []
    for number, line in enumerate(lines):
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            parsed.append(None)
            problems.append((number, f"not JSON: {error}"))
            continue
        parsed.append(record if isinstance(record, dict) else None)
        try:
            validate("record", record)
        except ValidationError as error:
            problems.append((number, error.message))
    return _Stream(lines, parsed, problems)


def _ready(checks: _Checks, name: str, stream: _Stream) -> None:
    """`<name>-ready`: the first line of the container's stream is a `ready` record."""
    if not stream.lines:
        checks.add(f"{name}-ready", False, f"the {name} wrote no record")
        return
    first = stream.parsed[0]
    event = first.get("event") if first is not None else None
    checks.add(
        f"{name}-ready",
        event == "ready",
        f"the first record of the {name} is not ready: {stream.lines[0][:200]}",
    )


def _config_file(checks: _Checks, probe: str | None) -> None:
    """`config-file`: the configuration file is owned by root and read-only."""
    if probe is None:
        checks.not_reached("config-file", why="the probe did not run")
        return
    words = probe.split()
    checks.add(
        "config-file",
        words[:1] == ["root"] and words[1:] in ([mode] for mode in CONFIG_FILE_MODES),
        f"{CONFIG_PATH} is not a read-only file owned by root: {probe.strip() or 'absent'}",
    )


def _agent_home(checks: _Checks, kind: str, probe: str | None) -> None:
    """`agent-home`: the directory `/home/agent` exists in the container of this kind.

    The probe is the owner of the directory, or null when the command failed because there is
    no such directory. The harness copies the login files of its computer into that home in
    every experiment; an image whose user has another home would fail at its first run.
    """
    checks.add(
        "agent-home",
        probe is not None,
        f"{AGENT_HOME} does not exist in the {kind} container",
    )


def _submit(checks: _Checks, submit: dict) -> None:
    """`submit-call`, `receipt-valid`: the one submission and its receipt."""
    status = submit["status"]
    if not checks.add(
        "submit-call", status == 201, f"the submit call replied {_said(status)}, not 201"
    ):
        checks.not_reached("receipt-valid", why="the submit call failed")
        return
    receipt = submit["receipt"]
    if receipt is None:
        checks.add("receipt-valid", False, "the reply is not JSON")
        return
    try:
        validate("submission_receipt", receipt)
    except ValidationError as error:
        checks.add("receipt-valid", False, f"submission_receipt does not validate: {error.message}")
        return
    checks.add("receipt-valid", True)


def _alive(checks: _Checks, arm: dict) -> None:
    """`alive`: the arm recorded no exit of the container before the terminal."""
    exits = [failure for failure in arm["failures"] if failure["step"] == "exit"]
    checks.add(
        "alive",
        not exits,
        "the system container exited before it wrote a terminal: "
        + (exits[0]["message"] if exits else ""),
    )


def _records(checks: _Checks, own: _Stream, catalog: Any) -> None:
    """The checks on the stdout of the kind under test.

    `records-lines`: every line validates as a `record`. `records-seq`: the `seq` values are 0,
    1, 2, ... in order, so no line was taken or added. `measurement-declared`: every measurement
    name is in the catalog. `ready-once`: `ready` appears once.
    """
    if not own.lines:
        checks.add("records-lines", False, "the stdout holds no record")
    elif own.problems:
        number, message = own.problems[0]
        checks.add("records-lines", False, f"line {number} does not validate: {message}")
    else:
        checks.add("records-lines", True)
    records = own.records
    checks.add(
        "records-seq",
        [record.get("seq") for record in records] == list(range(len(records))),
        "the seq values are not 0, 1, 2, ... in order",
    )
    if isinstance(catalog, dict) and isinstance(catalog.get("measurements"), list):
        declared = {m.get("name") for m in catalog["measurements"] if isinstance(m, dict)}
        names = {
            record["payload"].get("name")
            for record in records
            if record.get("event") == "measurement" and isinstance(record.get("payload"), dict)
        }
        undeclared = sorted(map(repr, names - declared))
        checks.add(
            "measurement-declared",
            not undeclared,
            f"the catalog does not declare the measurement {', '.join(undeclared)}",
        )
    else:
        checks.not_reached("measurement-declared", why="the catalog declares no measurements")
    count = own.events().count("ready")
    checks.add("ready-once", count == 1, f"the stream holds {count} ready records, not 1")


def _core_measurements(checks: _Checks, stream: _Stream) -> None:
    """`core-measurements`: each core measurement is written before the system's first terminal.

    The four names compare across systems: `total_tokens`, `input_tokens`, `output_tokens`,
    and `elapsed_s`. A value of 0 counts; a name that never appears does not.
    """
    seen: set[str] = set()
    for record in stream.records:
        if record.get("event") == "terminal":
            break
        payload = record.get("payload")
        if record.get("event") == "measurement" and isinstance(payload, dict):
            seen.add(payload.get("name"))
    missing = [name for name in CORE_MEASUREMENTS if name not in seen]
    checks.add(
        "core-measurements",
        not missing,
        f"no measurement {', '.join(map(repr, missing))} before the system's first terminal",
    )


def _terminal_no_score(checks: _Checks, stream: _Stream) -> None:
    """`terminal-no-score`: no terminal of the system has a `score` field. The score is the
    environment's; the system never holds one."""
    terminals = stream.terminals()
    if not terminals:
        checks.not_reached("terminal-no-score", why="no terminal record")
        return
    scored = [
        t.get("seq")
        for t in terminals
        if isinstance(t.get("payload"), dict) and "score" in t["payload"]
    ]
    checks.add(
        "terminal-no-score",
        not scored,
        f"the system's terminal seq {scored[:1]} has a score field; the score is the environment's",
    )


def _terminal_status(checks: _Checks, stream: _Stream) -> None:
    """`terminal-status`: the last terminal of the system is not `failed`."""
    terminals = stream.terminals()
    if not terminals:
        checks.not_reached("terminal-status", why="no terminal record")
        return
    payload = terminals[-1].get("payload")
    status = payload.get("status") if isinstance(payload, dict) else None
    checks.add(
        "terminal-status",
        status is not None and status != "failed",
        f"the terminal status is {status}: {json.dumps(payload)[:200]}",
    )


def _environment_url(checks: _Checks, stream: _Stream) -> None:
    """`environment-url`: the environment recorded at least one request for `GET /`."""
    seen = any(
        isinstance(record.get("payload"), dict)
        and record["payload"].get("method") == "GET"
        and record["payload"].get("path") == "/"
        for record in stream.records
    )
    checks.add("environment-url", seen, "the environment recorded no request for GET /")


def _no_control(checks: _Checks, probe: int | None) -> None:
    """`no-control`: `GET /control/` replies 404 from inside the namespace."""
    if probe is None:
        checks.not_reached("no-control", why="the probe did not run")
        return
    checks.add("no-control", probe == 404, f"GET /control/ replied {_said(probe)}, not 404")


def _workspace_mount(checks: _Checks, probe: str | None) -> None:
    """`workspace-read-only`: the environment's mount of the workspace is read-only.

    The probe is the option list of the mount at `/workspace` in the environment container,
    from `/proc/mounts`; its first comma-separated option is `ro` for a read-only mount. The
    harness mounts the system's workspace there in every arm; a grader reads it and can change
    nothing in it. Not reached when the probe did not run.
    """
    if probe is None:
        checks.not_reached("workspace-read-only", why="the probe did not run")
        return
    options = probe.strip().split(",")
    checks.add(
        "workspace-read-only",
        options[:1] == ["ro"],
        f"the mount at /workspace in the environment container is not read-only: {probe.strip()}",
    )


def _graded(checks: _Checks, stream: _Stream, grade: dict, arm: dict) -> None:
    """`graded`, `graded-within-limit`, `terminal-valid`, `terminal-score`, `terminal-detail`.

    `graded`: after the grade signal the environment wrote a terminal, one with a `seq` greater
    than the `seq` of its last terminal before the signal. Not reached when the harness sent no
    signal. `graded-within-limit`: the arm recorded no failure of the step `grade`. The three
    checks after them read the last terminal of the stream, whichever phase wrote it.
    """
    terminals = stream.terminals()
    if not grade["requested"]:
        checks.not_reached("graded", "graded-within-limit", why="the grade was not requested")
    else:
        before = grade["terminal_seq_before"]
        floor = -1 if before is None else before
        after = [t for t in terminals if isinstance(t.get("seq"), int) and t["seq"] > floor]
        checks.add(
            "graded",
            bool(after),
            "no terminal after the grade signal"
            + ("" if before is None else f" (the last before it has seq {before})"),
        )
        checks.add(
            "graded-within-limit",
            arm["graded_within_limit"],
            "the grade did not come within the grade limit",
        )
    if not terminals:
        checks.not_reached(
            "terminal-valid", "terminal-score", "terminal-detail", why="no terminal record"
        )
        return
    last = terminals[-1]
    try:
        validate("record", last)
    except ValidationError as error:
        checks.add("terminal-valid", False, f"the last terminal does not validate: {error.message}")
        checks.not_reached(
            "terminal-score", "terminal-detail", why="the last terminal does not validate"
        )
        return
    checks.add("terminal-valid", True)
    payload = last["payload"]
    score = payload.get("score")
    checks.add(
        "terminal-score",
        isinstance(score, (int, float)) and not isinstance(score, bool),
        "the score of the last terminal is null",
    )
    checks.add(
        "terminal-detail", payload["detail"] is not None, "the detail of the last terminal is null"
    )


def judge_episode(kind: str, evidence: dict) -> list[Check]:
    """Judge the evidence of one conformance episode for the container of this kind.

    The document is a `conformance_evidence`; the caller validates it. The records of the kind
    under test are judged; of the counterpart, only its `ready`. Every check is in the list,
    in the order of the requirements in `CONTRACTS.md`.
    """
    _kind(kind)
    checks = _Checks()
    own = _parse(evidence["records"][kind])
    other = _parse(evidence["records"][counterpart(kind)])
    catalog = evidence["catalog"]
    probes = evidence["probes"]
    if kind == "system":
        _ready(checks, "system", own)
        _ready(checks, "environment", other)
        _config_file(checks, probes["config_file"])
        _agent_home(checks, kind, probes["agent_home"])
        _submit(checks, evidence["submit"])
        checks.add("terminal", bool(own.terminals()), "the system wrote no terminal record")
        _alive(checks, evidence["arm"])
        checks.add(
            "within-limit",
            evidence["arm"]["ended_within_limit"],
            f"the arm did not end within {evidence['time_limit_s']} s",
        )
        _records(checks, own, catalog)
        _core_measurements(checks, own)
        _terminal_status(checks, own)
        _terminal_no_score(checks, own)
    else:
        _ready(checks, "environment", own)
        _ready(checks, "system", other)
        _environment_url(checks, own)
        _no_control(checks, probes["control_route"])
        _workspace_mount(checks, probes["workspace_mount"])
        _agent_home(checks, kind, probes["agent_home"])
        _records(checks, own, catalog)
        _graded(checks, own, evidence["grade"], evidence["arm"])
    return checks.items


def report(kind: str, checks: list[Check]) -> int:
    """Print every check and return the exit code: 0 when all passed, else 1."""
    for name, passed, detail in checks:
        print(f"ok {name}" if passed else f"FAIL {name}: {detail}")
    failed = sum(1 for _, passed, _ in checks if not passed)
    print(f"judge {kind}: {len(checks) - failed} of {len(checks)} checks passed")
    return 0 if failed == 0 else 1


def example_configuration(catalog: dict) -> dict:
    """The example configuration with `null_form` in every slot and the standard controls.

    The harness runs the conformance episode of a system with it.
    """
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


PYPROJECT = f"""\
[build-system]
requires = ["hatchling>=1.27,<2"]
build-backend = "hatchling.build"

[project]
name = "telos-contracts"
version = "{CONTRACT_VERSION}"
description = "The message contracts between the harness, a system under test, and an environment"
requires-python = ">=3.11"
dependencies = ["jsonschema>=4.18,<5"]

[project.scripts]
telos-contracts = "telos_contracts.cli:main"

[tool.hatch.build.targets.wheel]
packages = ["telos_contracts"]
"""


def build_context() -> Path:
    """Copy this package into a new temporary directory that `pip install <directory>` installs.

    The one use is the harness's named build context `contracts`: `docker build --build-context
    contracts=<directory>`. A Dockerfile then does `COPY --from=contracts . /tmp/contracts` and
    `pip install /tmp/contracts`, and the image speaks the contracts version the harness runs.
    The directory holds `pyproject.toml` and `telos_contracts/` with `schemas/` and `examples/`
    inside, as a wheel lays it out. The caller removes the directory.
    """
    context = Path(tempfile.mkdtemp(prefix="telos-contracts-"))
    package = Path(__file__).resolve().parent
    target = context / "telos_contracts"
    shutil.copytree(
        package, target, ignore=shutil.ignore_patterns("__pycache__", "schemas", "examples")
    )
    shutil.copytree(_package_or_source("schemas"), target / "schemas")
    shutil.copytree(_package_or_source("examples"), target / "examples")
    (context / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    return context


def _git(checkout: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": STUB_COMMIT_NAME,
        "GIT_AUTHOR_EMAIL": STUB_COMMIT_EMAIL,
        "GIT_AUTHOR_DATE": STUB_COMMIT_DATE,
        "GIT_COMMITTER_NAME": STUB_COMMIT_NAME,
        "GIT_COMMITTER_EMAIL": STUB_COMMIT_EMAIL,
        "GIT_COMMITTER_DATE": STUB_COMMIT_DATE,
    }
    settings = [
        "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
        "-c", "core.filemode=true", "-c", "init.defaultBranch=main",
    ]  # fmt: skip
    done = subprocess.run(
        ["git", *settings, "-C", str(checkout), *args],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return done.stdout


def write_stub_checkouts(directory: str | Path) -> dict[str, Path]:
    """Write the two stub repositories, `stub-system` and `stub-environment`, under `directory`.

    Each is a git repository with one commit that holds a `Dockerfile` at its root, `start.sh`,
    and a `README.md`. The Dockerfile meets the standard of a mountable repository: it installs
    the contracts from the named context `contracts`, takes no build argument, and sets no
    label. The commit has a fixed author and date, so its hash is the same on every machine.
    The harness registers them under these names; they are the counterparts of every build.
    Return the path of each by name. `directory` must not already hold either.
    """
    stubs = Path(__file__).resolve().parent / "stubs"
    dockerfile = (stubs / "Dockerfile.checkout").read_text(encoding="utf-8")
    start = (stubs / "start-checkout.sh").read_text(encoding="utf-8")
    written = {}
    for kind in KINDS:
        name = STUB_NAMES[kind]
        checkout = Path(directory) / name
        checkout.mkdir(parents=True)
        (checkout / "Dockerfile").write_text(dockerfile.replace("__STUB_KIND__", kind), "utf-8")
        (checkout / "start.sh").write_text(start, encoding="utf-8")
        (checkout / "start.sh").chmod(0o755)
        (checkout / "README.md").write_text(
            f"# {name}\n\n"
            f"The stub {kind} of the Telos contracts: a repository that exists to meet the "
            "standard of a mountable repository.\n"
            "`telos-contracts stub-checkouts <directory>` writes it.\n",
            encoding="utf-8",
        )
        _git(checkout, "init", "-q")
        _git(checkout, "add", "-A")
        _git(checkout, "commit", "-q", "-m", f"The stub {kind}")
        written[name] = checkout
    return written
