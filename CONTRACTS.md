# Telos contracts — version 0.8.0

The files in `schemas/` (JSON Schema, draft 2020-12) are the one source of truth. This page is a
summary. `examples/episode-001/` shows one full run of one prompt. `examples/catalogs/` shows one
catalog of each kind. Python: `load_schema(name)`, `validate(name, data)`, `validate_catalog(data)`,
`measurement_names(catalog)`, `configuration_hash(configuration)`, `examples_dir()`, and the
client library `Telemetry` in the package `telos_contracts`.

This page says what the contract is under briefs B16 (`telos-program/briefs/B16-measurement-flow.md`),
B17 (`briefs/B17-readiness-record.md`), and B19 (`briefs/B19-event-wait.md`). Every record a
container writes has one envelope. The harness stores the payload as is and acts on three reserved
records: the ready record, the measurement, and the terminal. The system's terminal is the end of
its work. This is the tag `v0.8.0`.

| Schema | From → to | Where it is |
| --- | --- | --- |
| `submission` | harness → Telos | The body of the submit call: `task`, the declarative prompt, and `key`, the arm key. |
| `configuration` | harness → Telos | The configuration file of the Telos container, written from `TELOS_CONFIG` at start: the slots, the controls, `start_state`, and `limits`. The harness hashes it. |
| `submission_receipt` | Telos → harness | The reply to the submit call. |
| `work_order` | Telos → agent | The message from Telos to its inner-loop agent. A system may put it in a payload. |
| `work_result` | agent → Telos | The message from the agent to Telos. A system may put it in a payload. |
| `record` | container → harness | One line of `records.jsonl` in the telemetry directory of the container: the envelope. |
| `measurement` | container → harness | The payload of a record whose event is `measurement`: a name and a number. |
| `terminal` | container → harness | The payload of a record whose event is `terminal`: the final word of the container. |
| `system_catalog` | system → harness | The output of `<image> catalog` of a system. The slots, the forms, the params, the controls, the measurements. |
| `environment_catalog` | environment → harness | The output of `<image> catalog` of an environment. The variants, the difficulty params, the measurements. |

Telos never receives a count of attempts, a budget, or a rule about attempts. Attempts are the
environment's own telemetry, in its records only. `limits` holds `confidence_threshold`,
`time_limit_s`, and `spending_limit_usd`.

## The record file

Every container writes one file, `<TELEMETRY_DIR>/records.jsonl`: one JSON object per line,
appended as the record happens, flushed at once. Each line is a `record`. The harness reads the
file as it grows and stores every line the moment it is written, also after a crash.

| Field | Meaning |
| --- | --- |
| `contract_version` | The version of the set. |
| `key` | The arm key the harness handed in, from the variable `ARM_KEY`. |
| `seq` | 0, 1, 2, ... in order, one sequence per container. |
| `time` | UTC, RFC 3339, `Z`. |
| `event` | A name the repository chose. Three names are reserved: `ready`, `measurement`, and `terminal`. |
| `payload` | Open JSON. The harness stores it as is. For the three reserved names, the payload has a fixed shape. |

**A ready record** is a record with `event` `ready` and the payload `{}`, closed. A container
writes it exactly once, after its listener is bound and before it serves its first request, as the
first record of its stream. It is the evidence that the container is ready to take the prompt:
the harness waits for it, or for the container to exit, or for 30 s. A first record that is not
`ready`, or a second `ready`, is a failure of the arm. The harness reads nothing inside it.

**A measurement** is a record with `event` `measurement` and the payload `{name, value, of}`:
`name` a string the catalog declares, `value` a number, `of` a number or null. `of` is the total
when one exists ("2 of 7"). The harness stores it; it does not know what the name means.

**A terminal** is a record with `event` `terminal` and the payload `{status, completed, score,
detail}`: `status` one of `completed`, `stopped`, `failed`; `completed` a boolean or null; `score`
a number or null; `detail` open JSON. A container may write `terminal` more than once; the last
one is its final word. The environment writes one after each graded request and one at stop, so
a killed environment still leaves a score. The system writes one when its loop ends, with `score`
null; that record is the end of the system's work, and the harness asks the system nothing after
the submission. `status`, `completed`, and `score` are the only fields inside any payload that the
harness reads.

## The measurements in the catalog

Both catalogs have `measurements`: a list, possibly empty, of `{name, description, role}`. The
`role` is one of a short list the contract owns:

| Role | Meaning | How the observer draws it |
| --- | --- | --- |
| `progress` | A count toward a total. | As steps, when `of` is present. |
| `count` | A running count. | A table of value by `seq`. |
| `cost` | A resource spent, for example tokens. | A table of value by `seq`. |

Every `name` in a measurement record must be declared in the catalog of the image that wrote it;
`conform` checks this. Adding a role is a contracts change. Adding a name is a change in one
repository only.

## The client library

`telos_contracts.telemetry.Telemetry`, exported from the package. One instance per container.

```
Telemetry(telemetry_dir, key)
  .ready()                                                     -> the record it wrote
  .emit(event, payload)                                        -> the record it wrote
  .measure(name, value, of=None)                               -> the record it wrote
  .terminal(status, completed=None, score=None, detail=None)   -> the record it wrote
```

It holds the sequence, stamps the time, validates each record against `record` and the reserved
payload schemas before it writes, and raises in the repository's process on a bad call, so a fault
shows where it is made: `ValueError` for a reserved name through `emit` or for `ready` after any
other record, `jsonschema.ValidationError` for a bad payload. It appends one line and flushes. One lock; safe
from threads. A repository that writes the shape by hand is still mountable: `conform` checks the
file, not the library.

## Entry points

Telos is one system. Its code includes a front for submissions. The prompt enters there, and Telos
packages the context for the agent. The agent acts on the environment as it chooses. Telos sends no
request to the environment.

Each system is an image. For each arm the harness launches one container of each. A startup script
in the container runs once, reads the variables, configures the system, and starts it. The system
itself reads no variable. Both containers of an arm get the same key, `ARM_KEY`, whose value is
`<run_id>-<arm>`. The submission `key` equals it.

**The Telos container.** Its startup script reads `ARM_KEY`, `TELOS_COMMIT`, `TELOS_CONFIG` (the
configuration as JSON), `TELEMETRY_DIR`, and `ENVIRONMENT_URL` (`http://localhost:8000`). The
script writes `TELOS_CONFIG` to `/etc/telos/config.json`, read-only, owned by root, and starts
Telos as an unprivileged user with the file, the key, and the directories as flags. Telos reads the
file once, at start. The front listens on `localhost:8090` inside the container. Once the front is
bound, and before it serves its first request, Telos writes `ready` as the first record of its
stream; the harness waits for that record. The image declares no probe. `docker run <image> catalog`
prints the catalog. The harness copies the host's `~/.codex` into the container before start; the
image holds no credential and no git remote.

- Telos writes `<TELEMETRY_DIR>/records.jsonl` through the library, keyed by `ARM_KEY`: `ready`
  first, then its own events, its measurements, and one `terminal` when its loop ends.
- Telos gives `/workspace` to the inner-loop agent, one subdirectory `NNNN` per work order, and
  writes nothing else there. The harness reads it at the end and never changes it.
- One call, made by the harness with `docker exec` inside the container. No port is published.
  Submit: `POST /interface/submissions` with a `submission` body. Reply 201: a
  `submission_receipt`. The loop runs after the reply.
- The end of the work is the system's `terminal` record in its stream. The harness reads the
  stream as it grows and asks the system nothing after the submission. The container stays alive
  until the harness stops it.
- The front accepts any later prompt the same way. It refuses nothing.
- A container that exits before its terminal, or a time limit that passes before it, is a
  failure of the arm. The harness reads `records.jsonl` as it is.

**The environment container.** It joins the network namespace of the Telos container. It reads
`ARM_KEY`, `ENV_CONFIG` (opaque JSON from its catalog; for the puzzle: variant, seed, difficulty),
and `TELEMETRY_DIR`. The puzzle starts at process start from `ENV_CONFIG`.

- One listener, port `8000`, the front of the environment. No `/control` route exists. The
  capture part has no port. No probe route exists: every request the listener receives is a
  request of the agent, and the environment records every one. The image declares no probe.
  `docker run <image> catalog` prints the catalog.
- It writes `<TELEMETRY_DIR>/records.jsonl` through the library, keyed by `ARM_KEY`: `ready`
  first, once the listener is bound and before the first request; at least one record per
  request, as it happens; its measurements when they change; a `terminal` after each graded
  request and at stop, with the score, and the answer key in `detail`. The stop (`SIGTERM`)
  writes the final terminal.
- The harness gets the score from the last terminal of the environment, never from Telos.

## The catalog command

The catalog command is a convention, like the variables.

- `<image> catalog` prints one JSON document on stdout and exits 0. It starts no server and
  calls no model. A system prints a `system_catalog`. An environment prints an
  `environment_catalog`.
- The document is derived from the registry of the system at run time. A form, a variant, or a
  measurement that is not in the catalog does not exist for the harness. Nothing else declares one.
- The catalog marks the standard form of each slot. The first value of each control, and the
  first variant, is the standard. The launch form preselects the standard.
- The form named `null_form` in each slot makes no model call. The conformance test uses it in
  every slot, so the test costs nothing.
- `validate_catalog(data)` checks the schema and the rules the schema cannot say: exactly one form
  in each slot is standard; each slot has a form named `null_form`; no two forms in one slot, no
  two slots, no two variants, no two measurements, and no two params of one form have the same
  name; the example of each param has the declared type.

## The conformance test

`telos-contracts conform` is the test that an image can be mounted by the harness. It runs from
the package, calls no model, and needs no credential.

- `telos-contracts conform system --image <image> [--timeout <s>]`
- `telos-contracts conform environment --image <image>`

`conform` launches the image with the variables of its contract, as the harness does, runs the
checks, and removes the container. The exit code is 0 when each check passes. Otherwise it is 1,
with one line for each check that failed. A system or an environment that fails the test is not
mountable. The package holds two stubs, `telos_contracts.stubs.system` and
`telos_contracts.stubs.environment`, each written through the library. `telos-contracts
build-stubs` builds them as the images `telos-contracts-stub-system:<version>` and
`telos-contracts-stub-environment:<version>`, and the test of the package runs `conform` against
them. That is the self-test of the conformance test. `conform system` runs the system in a
network of its own with the environment stub in its namespace, as one arm. `conform environment`
reaches the environment from a probe container in its namespace (`python:3.12-slim`), so an
environment image needs no HTTP client.

### Requirements for a mountable system

Each item names the `conform system` check that tests it.

1. `docker run <image> catalog` exits 0 (`catalog-command`) and prints one JSON document
   (`catalog-json`).
2. The document validates as a `system_catalog` under `validate_catalog` (`catalog-valid`).
3. The image starts with the five variables, and the first record of `records.jsonl` in the
   mounted telemetry directory is `ready` within 30 s of start (`system-ready`).
4. `/etc/telos/config.json` exists, owned by root, read-only (`config-file`).
5. `POST /interface/submissions` at `localhost:8090`, by `docker exec` with `curl`, with a
   `submission` whose `key` is `ARM_KEY` and the example configuration (`null_form` in every
   slot, the standard controls) in `TELOS_CONFIG`, replies 201 (`submit-call`).
6. The reply is a `submission_receipt` (`receipt-valid`) for the submitted key (`receipt-id`).
7. A `terminal` record from the system appears in `records.jsonl` before the timeout
   (`terminal`), and the container is still running when it does (`alive`). `conform` waits on
   the record file as the harness does; it makes no call after the submission.
8. `records.jsonl` exists in the telemetry directory after the terminal (`records-file`); every line
   validates as a `record`, with the reserved payloads (`records-lines`); the `seq` values are
   0, 1, 2, ... in order (`records-seq`); every `key` is the submitted key (`records-id`); every
   `measurement` name is in the catalog (`measurement-declared`); `ready` appears once
   (`ready-once`); the last `terminal` exists and its status is not `failed` (`terminal-status`).
9. A second submission replies 201 with a valid receipt (`second-submit-call`,
   `second-submit-receipt`).

The check `environment-stub-ready` is the stub of the test itself, not a requirement.

### Requirements for a mountable environment

Each item names the `conform environment` check that tests it.

1. `docker run <image> catalog` exits 0 (`catalog-command`) and prints one JSON document
   (`catalog-json`).
2. The document validates as an `environment_catalog` under `validate_catalog` (`catalog-valid`).
3. The image starts with the three variables, `ENV_CONFIG` as the first variant, seed 1, and
   the difficulty examples, and the first record of `records.jsonl` in the mounted telemetry
   directory is `ready` within 30 s of start (`environment-ready`).
4. `GET /` on port `8000` replies 200 (`environment-url`). `GET /control/` replies 404
   (`no-control`).
5. After those requests, `records.jsonl` exists in the telemetry directory (`records-file`) and
   holds `ready` and at least one record per request, each valid as a `record`
   (`records-lines`), `seq` in order (`records-seq`), each with the arm key (`records-id`),
   every measurement declared (`measurement-declared`).
6. After `docker stop`, `ready` appears once in the stream (`ready-once`); the last `terminal`
   exists (`terminal-file`), validates (`terminal-valid`), has a numeric `score`
   (`terminal-score`), and its `detail` is not null (`terminal-detail`).

## Version rule

One version number applies to the full set. Each message has a `contract_version` field, and a
different value fails validation. The two reserved payloads carry none; their envelope does. A
contract change gets a new version. A result with a different contract version is never compared
with an old result.

## Changes to 0.8.0 (B19 step 1)

The end of the system's work is its `terminal` record. The result call,
`GET /interface/submissions/{submission_id}/result`, and its schema `submission_result` leave: the
system container serves one call, the submit, writes its stream, and stays alive until the harness
stops it. The harness reads the stream as it grows and asks the system nothing after the
submission. `conform system` waits on the record file the same way: the checks `result-call`,
`result-valid`, and `ended` leave; `terminal` (the record appears before the timeout) and `alive`
(the container is running when it does) replace them. The system stub serves no `GET`; its mode
`never-end` writes every record but the terminal. The example `result.json` leaves. No other
schema field changed.

## Changes to 0.7.0 (B17 step 1)

Readiness is a record. `ready` is the third reserved event name: the payload is `{}`, written
exactly once, as the first record of the stream, after the listener is bound and before the first
request. The library has `.ready()`; `emit` refuses the name. The `HEALTHCHECK` of both images
and the `/health` route of the environment leave: no image declares a probe, and the environment
records every request it receives. `conform` waits for the record in the mounted telemetry
directory, as the harness does: `system-ready` and `environment-ready` replace `system-starts` and
`environment-starts`; `ready-once` is new; `health-route` and `health-silent` leave. The example
record files start with a `ready` record. No other schema field changed.

## Changes to 0.6.1 (the health route)

`GET /health` is the probe route of an environment: it replies 200 and leaves no record. The
image's `HEALTHCHECK` calls it. Before, the probe called `GET /` and the environment recorded
each probe as a request of the agent, one per second. Two checks of `conform environment`:
`health-route` and `health-silent`. No schema field changed. Only the version number changed
in the schemas.

## Changes to 0.6.0 (B16 step 1)

The envelope: `record`, `measurement`, and `terminal` are new. `trace_event`,
`environment_trace_event`, `outcome`, and `system_report` are removed: `trace.jsonl`,
`outcome.json`, and the report inside the result leave, and the one file `records.jsonl` replaces
them. `submission_result` keeps `state` only. The trace call leaves. Both catalogs declare
`measurements` with a `role`. `ARM_KEY` replaces `ARM_ID` in both variable sets; its value is the
arm key `<run_id>-<arm>`, and the submission `key` equals it. The client library `Telemetry` is
new. `conform` checks the record file, the declared measurements, and the terminal. The stubs
write through the library. The examples hold the two `records.jsonl` files; `report.json` is gone.

## Changes to 0.5.0 (B12 steps 2 and 3)

Step 2: `observation` is removed as a schema and as an embedded trace message. `submission_budget`
leaves `limits`. `submissions_used` leaves the system report. The example `submissions_allowed`
leaves `work_order.constraints`. The outcome keeps `attempts_used` and `incorrect_attempts`. Step
3: `submission` becomes `{task, key}`; `configuration` becomes the schema of the configuration
file, with `start_state` and `limits`; `episode_id` becomes `key` in the messages of Telos and
`arm_id` in the outcome; the environment trace event is new; `conform` launches images with the
variables; the examples gain the two telemetry directories.

## Changes from 0.3.0

Two new schemas: `system_catalog` and `environment_catalog`, with `validate_catalog`. The
catalog command. The outcome has `answer_key`. The fourth start flag `--workspace-dir`. The
conformance test `telos-contracts conform`, with the two stubs in `telos_contracts.stubs`. The
examples are in the wheel, and `examples_dir()` finds them. `configuration_hash` did not change,
and the hash of the example configuration is the same as under 0.3.0.

## Changes from 0.2.0

The telemetry directory: Telos starts with `--telemetry-dir` and writes its trace there. The
trace call is a reader of that file. No schema field changed. Only the version number changed.

## Changes from 0.1.0

`episode_request` and `telos-run` are gone. `submission`, `submission_receipt`, and
`submission_result` are new. `controls` has `reasoning_effort`. The outcome has
`incorrect_attempts` and `elapsed_s`. The start convention for the two servers is new.

## Decisions the agent made

1. Each object is closed: an unknown field fails. Open content is only in `params`, `constraints`,
   `context`, `result`, `evidence`, `payload`, and `detail`.
2. `configuration` has no `contract_version`. Its hash identifies the forms, the parameters, and
   the controls, and thus also the reasoning effort.
3. `model.id` and `configuration.controls.model_id` must be equal. The example test checks this.
4. A time is UTC, RFC 3339, with `Z`. A `seq` starts at 0.
5. The submit call gives a receipt at once, and the loop runs after the reply. The record file is
   the one file a container writes, and the system's terminal in it is the end of the work
   (0.8.0).
6. The example slot names, the form name `null_form`, and the example measurement names are
   examples only. The example score 0.9302 comes from the environment formula with `T` = 120 s
   and `P` = 60 s.
7. The catalog is two schemas, not one. A system and an environment have different shapes, and
   each object is closed. `validate_catalog` tells them apart by the `variants` field (0.4.0).
8. The param and measurement definitions live in `system_catalog` under `$defs`, and
   `environment_catalog` refers to them. So a difficulty param and an environment measurement have
   the shape of the system's by construction (0.4.0, 0.6.0).
9. `validate_catalog` also rejects two slots, two variants, two measurements, or two params of one
   name. A duplicate name would make the launch form or the observer ambiguous (0.4.0, 0.6.0).
10. The environment contract has three variables and the system contract five. `conform` passes
    each set as the contract says (0.5.0).
11. `conform system` checks the terminal status and the key. A system whose null-form run ends
    with a `failed` terminal is not mountable (0.4.0, 0.6.0).
12. `conform environment` reads the terminal from the file after the stop. There is no outcome
    call (0.5.0).
13. `--image` of `conform` is one image name. The old `--command` form is gone with the process
    contract (0.5.0).
14. The front port `8090` and the file `/etc/telos/config.json` are fixed by the contract, so
    the harness and `conform` know where to send the prompt and what to check (0.5.0).
15. `configuration_hash` hashes `slots` and `controls` only. The model, the start state, and
    the limits are in the file but not in the identity of the forms; a different time limit is
    the same configuration (0.5.0).
16. The stub images run their process as the user `telos`, uid 1000, so the files it writes in
    the mounted directories belong to the owner of those directories on a host where that user
    is uid 1000. A system image or an environment image chooses its own user (0.5.0).
17. The startup script passes the variables to the process as flags. The process reads no
    variable; the script does (0.5.0).
18. The `record` schema itself refers to the two payload schemas, by `if` and `then` on `event`.
    One validation of a line covers the envelope and the reserved payload. The two payload schemas
    also stand alone, so a payload can be validated on its own (0.6.0).
19. The two payload schemas carry no `contract_version`; the envelope carries it once (0.6.0).
20. `Telemetry` raises `ValueError` for a reserved name through `emit` and
    `jsonschema.ValidationError` for a bad payload, the error the package's `validate` raises.
    It opens the file for each write, so a line is on disk when the call returns (0.6.0).
21. `conform` keys both containers with `ARM_KEY` equal to the submitted key, `conform-001`. The
    second submission uses another key and is checked for its receipt only; the records of the
    arm carry the arm key, not the key of a later prompt (0.6.0).
22. The `records-lines` check also counts: after N requests the file holds at least N records
    (0.6.0).
23. The stub failure modes are named for what they break: `failed-terminal` and, for the
    environment, `keep-example-key` (0.6.0).
24. `work_order` and `work_result` stay as schemas: a system may put them in a payload, and the
    example does. The harness validates no payload against them (0.6.0).
25. The `ready` payload is constrained inside the `record` schema, by `if` and `then` on `event`
    as the two payload schemas are, but with no schema file of its own: an empty object needs
    none, and `SCHEMA_NAMES` stays the list of messages with a shape (0.7.0).
26. `Telemetry.ready()` raises `ValueError` when any record was written before it. The contract
    says `ready` is first and once; a library that let a second call through would hide the
    fault until `conform` or the harness found it (0.7.0).
27. `wait_ready` reads the first complete line of the file and decides on it at once: a first
    record that is not `ready` fails the check without waiting for the timeout. The
    `ready-once` check counts at the end of the stream, after the terminal for a system and
    after the stop for an environment (0.7.0, 0.8.0).
28. The stub check of `conform system` is `environment-stub-ready`, not a requirement of the
    image under test (0.7.0).
29. The stub modes are `no-ready` (both stubs) and `ready-twice` (the system stub, which writes
    the second record by hand, as a system that writes the shape by hand would) (0.7.0).
30. `conform` reads the record file with the same tolerance the harness has while a container
    writes: an incomplete last line is not a record yet, and a line that does not parse is
    skipped in the wait and reported by `records-lines` at the end (0.8.0).
