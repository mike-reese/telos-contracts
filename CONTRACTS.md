# Telos contracts — version 0.5.0

The files in `schemas/` (JSON Schema, draft 2020-12) are the one source of truth. This page is a
summary. `examples/episode-001/` shows one full run of one prompt. `examples/catalogs/` shows one
catalog of each kind. Python: `load_schema(name)`, `validate(name, data)`, `validate_catalog(data)`,
`configuration_hash(configuration)`, and `examples_dir()` in the package `telos_contracts`.

This page says what the contract is under brief B12 (`telos-program/briefs/B12-container-run.md`).
B12 step 2 removed the act slot and the gate from the schemas. Step 3 made the contract of
images, variables, and files, and `conform` launches images. This is the tag `v0.5.0`.

| Schema | From → to | Where it is |
| --- | --- | --- |
| `submission` | harness → Telos | The body of the submit call: `task`, the declarative prompt, and `key`, an opaque key the harness gives the prompt. |
| `configuration` | harness → Telos | The configuration file of the Telos container, written from `TELOS_CONFIG` at start: the slots, the controls, `start_state`, and `limits`. The harness hashes it. |
| `submission_receipt` | Telos → harness | The reply to the submit call. |
| `submission_result` | Telos → harness | The reply to the result call. It holds the `system_report` when the loop has ended. |
| `work_order` | Telos → agent | Trace `output`. |
| `work_result` | agent → Telos | Trace `output`. Its `new_observations` hold what the agent saw. |
| `trace_event` | Telos → harness | One line of `trace.jsonl`. Telos writes the file in its telemetry directory. Each line names the `key` of the prompt. |
| `system_report` | Telos → harness | Inside the result. The harness writes `report.json`. It is a report, not a score. |
| `outcome` | environment → harness | `outcome.json` in the environment's telemetry directory. Telos never sees it. It holds the `answer_key`, the score, and the attempts. |
| `environment_trace_event` | environment → harness | One line of the environment's `trace.jsonl`: `arm_id`, `seq`, `time`, the request method and path, the status, and open content. |
| `system_catalog` | system → harness | The output of `<command> catalog` of a system. The slots, the forms, the params, the controls. |
| `environment_catalog` | environment → harness | The output of `<command> catalog` of an environment. The variants and the difficulty params. |

Telos never receives a count of attempts, a budget, or a rule about attempts. Attempts are the
environment's own telemetry, recorded in `outcome` only. `limits` holds `confidence_threshold`,
`time_limit_s`, and `spending_limit_usd`.

## Entry points

Telos is one system. Its code includes a front for submissions. The prompt enters there, and Telos
packages the context for the agent. The agent acts on the environment as it chooses. Telos sends no
request to the environment.

Each system is an image. For each arm the harness launches one container of each. A startup script
in the container runs once, reads the variables, configures the system, and starts it. The system
itself reads no variable.

**The Telos container.** Its startup script reads `ARM_ID`, `TELOS_COMMIT`, `TELOS_CONFIG` (the
configuration as JSON), `TELEMETRY_DIR`, and `ENVIRONMENT_URL` (`http://localhost:8000`). The
script writes `TELOS_CONFIG` to `/etc/telos/config.json`, read-only, owned by root, and starts
Telos as an unprivileged user with the file and the directories as flags. Telos reads the file
once, at start. The front listens on `localhost:8090` inside the container. The image declares a
`HEALTHCHECK` that passes when the front accepts a connection. `docker run <image> catalog` prints
the catalog. The harness copies the host's `~/.codex` into the container before start; the image
holds no credential and no git remote.

- Telos appends each `trace_event` to `<TELEMETRY_DIR>/trace.jsonl` as one line, at the moment the
  event happens, flushed at once. The harness reads the file at the end of the arm, also after a
  crash.
- Telos gives `/workspace` to the inner-loop agent, one subdirectory `NNNN` per work order, and
  writes nothing else there. The harness reads it at the end and never changes it.
- Three calls, each made by the harness with `docker exec` inside the container. No port is
  published.
  1. Submit: `POST /interface/submissions` with a `submission` body. Reply 201: a `submission_receipt`.
  2. Result: `GET /interface/submissions/{submission_id}/result`. Reply 200: a `submission_result`.
     The harness polls it until `state` is `ended`, or until `limits.time_limit_s` has passed.
  3. Trace: `GET /interface/submissions/{submission_id}/trace`. Reply 200: one `trace_event` for
     each line, `application/x-ndjson`. It is a reader of the file, for a live viewer.
- The front accepts any later prompt the same way. It refuses nothing.
- A container that exits before `ended`, or a time limit that passes, is a crash. The harness reads
  `trace.jsonl` as it is and gets the outcome.

**The environment container.** It joins the network namespace of the Telos container. It reads
`ARM_ID`, `ENV_CONFIG` (opaque JSON from its catalog; for the puzzle: variant, seed, difficulty), and
`TELEMETRY_DIR`. The puzzle starts at process start from `ENV_CONFIG`.

- One listener, port `8000`, the front of the environment. No `/control` route exists. The
  capture part has no port. The image declares a `HEALTHCHECK` on `GET /`. `docker run <image>
  catalog` prints the catalog.
- It appends one `environment_trace_event` to `<TELEMETRY_DIR>/trace.jsonl` for each request, as
  it happens.
- It writes `<TELEMETRY_DIR>/outcome.json` after each graded request and at stop, so a killed
  environment still leaves an outcome. The stop (`SIGTERM`) writes the final outcome. The
  `answer_key` is filled in every outcome. `outcome.arm_id` names the arm.
- The harness gets the outcome from the file, never from Telos.

## The catalog command

The catalog command is a convention, like the variables.

- `<command> catalog` prints one JSON document on stdout and exits 0. It starts no server and
  calls no model. A system prints a `system_catalog`. An environment prints an
  `environment_catalog`.
- The document is derived from the registry of the system at run time. A form or a variant that
  is not in the catalog does not exist for the harness. Nothing else declares a form.
- The catalog marks the standard form of each slot. The first value of each control, and the
  first variant, is the standard. The launch form preselects the standard.
- The form named `null_form` in each slot makes no model call. The conformance test uses it in
  every slot, so the test costs nothing.
- `validate_catalog(data)` checks the schema and the rules the schema cannot say: exactly one form
  in each slot is standard; each slot has a form named `null_form`; no two forms in one slot, no
  two slots, no two variants, and no two params of one form have the same name; the example of
  each param has the declared type.

## The conformance test

`telos-contracts conform` is the test that an image can be mounted by the harness. It runs from
the package, calls no model, and needs no credential.

- `telos-contracts conform system --image <image> [--timeout <s>]`
- `telos-contracts conform environment --image <image>`

`conform` launches the image with the variables of its contract, as the harness does, runs the
checks, and removes the container. The exit code is 0 when each check passes. Otherwise it is 1,
with one line for each check that failed. A system or an environment that fails the test is not
mountable. The package holds two stubs, `telos_contracts.stubs.system` and
`telos_contracts.stubs.environment`. `telos-contracts build-stubs` builds them as the images
`telos-contracts-stub-system:<version>` and `telos-contracts-stub-environment:<version>`, and the
test of the package runs `conform` against them. That is the self-test of the conformance test.
`conform system` runs the system in a network of its own with the environment stub in its
namespace, as one arm. `conform environment` reaches the environment from a probe container in
its namespace (`python:3.12-slim`), so an environment image needs no HTTP client.

### Requirements for a mountable system

Each item names the `conform system` check that tests it.

1. `docker run <image> catalog` exits 0 (`catalog-command`) and prints one JSON document
   (`catalog-json`).
2. The document validates as a `system_catalog` under `validate_catalog` (`catalog-valid`).
3. The image starts with the five variables and its healthcheck passes within 30 s
   (`system-starts`).
4. `/etc/telos/config.json` exists, owned by root, read-only (`config-file`).
5. `POST /interface/submissions` at `localhost:8090`, by `docker exec` with `curl`, with a
   `submission` and the example configuration (`null_form` in every slot, the standard controls)
   in `TELOS_CONFIG`, replies 201 (`submit-call`).
6. The reply is a `submission_receipt` (`receipt-valid`) for the submitted key (`receipt-id`).
7. Each result call replies 200 (`result-call`) with a `submission_result` (`result-valid`).
8. The container stays alive until the result is `ended` (`alive`), and the result is `ended`
   before the timeout (`ended`).
9. The report inside the ended result is a `system_report` (`report-valid`) for the submitted
   key (`report-id`), and its status is not `failed` (`report-status`).
10. `trace.jsonl` exists in the telemetry directory (`trace-file`).
11. Each line of the file is a `trace_event` (`trace-lines`), each embedded `work_order` and
    `work_result` validates (`trace-messages`), the `seq` values are 0, 1, 2, ... in order
    (`trace-seq`), and each line names the submitted key (`trace-id`).
12. The trace call replies 200 with `application/x-ndjson` (`trace-call`) and gives the lines of
    `trace.jsonl` (`trace-call-lines`).
13. A second submission replies 201 with a valid receipt (`second-submit-call`,
    `second-submit-receipt`).

The check `environment-stub-starts` is the stub of the test itself, not a requirement.

### Requirements for a mountable environment

Each item names the `conform environment` check that tests it.

1. `docker run <image> catalog` exits 0 (`catalog-command`) and prints one JSON document
   (`catalog-json`).
2. The document validates as an `environment_catalog` under `validate_catalog` (`catalog-valid`).
3. The image starts with the three variables, `ENV_CONFIG` as the first variant, seed 1, and
   the difficulty examples, and the healthcheck passes within 30 s (`environment-starts`).
4. `GET /` on port `8000` replies 200 (`environment-url`). `GET /control/` replies 404
   (`no-control`).
5. After those requests, `trace.jsonl` in the telemetry directory holds one
   `environment_trace_event` per request, `seq` in order, each naming the arm (`trace-file`,
   `trace-lines`, `trace-seq`, `trace-id`).
6. After `docker stop`, `outcome.json` exists (`outcome-file`), validates as an `outcome`
   (`outcome-valid`) for the arm (`outcome-id`), and `answer_key` is not null
   (`outcome-answer-key`).

## Version rule

One version number applies to the full set. Each message has a `contract_version` field, and a
different value fails validation. A contract change gets a new version. A result with a different
contract version is never compared with an old result.

## Changes to 0.5.0 (B12 steps 2 and 3)

Step 2: `observation` is removed as a schema and as an embedded trace message. `submission_budget`
leaves `limits`. `submissions_used` leaves `system_report`. The example `submissions_allowed`
leaves `work_order.constraints`. `outcome` keeps `attempts_used` and `incorrect_attempts`; they are
the one record of attempts. Step 3: `submission` becomes `{task, key}`; `configuration` becomes the
schema of the configuration file, with `start_state` and `limits`; `episode_id` becomes `key` in
the messages of Telos and `arm_id` in the outcome; `environment_trace_event` is new; `conform`
launches images with the variables; the examples gain the two telemetry directories.

## Changes from 0.3.0

Two new schemas: `system_catalog` and `environment_catalog`, with `validate_catalog`. The
catalog command. `outcome` has `answer_key`. The fourth start flag `--workspace-dir`. The
conformance test `telos-contracts conform`, with the two stubs in `telos_contracts.stubs`. The
examples are in the wheel, and `examples_dir()` finds them. `configuration_hash` did not change,
and the hash of the example configuration is the same as under 0.3.0.

## Changes from 0.2.0

The telemetry directory: Telos starts with `--telemetry-dir` and writes `trace.jsonl` there. The
trace call is a reader of that file. No schema field changed. Only the version number changed.

## Changes from 0.1.0

`episode_request` and `telos-run` are gone. `submission`, `submission_receipt`, and
`submission_result` are new. `controls` has `reasoning_effort`. `outcome` has `incorrect_attempts`
and `elapsed_s`. The start convention for the two servers is new.

## Decisions the agent made

1. Each object is closed: an unknown field fails. Open content is only in `params`, `constraints`,
   `context`, `result`, `evidence`, `input`, and `output`.
2. `configuration` has no `contract_version`. Its hash identifies the forms, the parameters, and
   the controls, and thus also the reasoning effort.
3. `model.id` and `configuration.controls.model_id` must be equal. The example test checks this.
4. A time is UTC, RFC 3339, with `Z`. A `seq` starts at 0.
5. When `event` is `work_order` or `work_result`, the `output` is that message.
6. Trace `form`: `fixed` for a part that is not measured. `decided_by` is null when code made the output.
7. `elapsed_s` counts from the first request of the agent to the completion, or to the stop when
   the puzzle is not completed. It is null when the agent made no request.
8. The submit call gives a receipt at once, and the loop runs after the reply. The harness polls
   the result. `report.json` is a file that the harness writes. `trace.jsonl` is a file that
   Telos writes (0.3.0).
9. The example slot names and the form name `null_form` are examples only. The example score
   0.9302 comes from the environment formula with `T` = 120 s and `P` = 60 s.
10. The catalog is two schemas, not one. A system and an environment have different shapes, and
    each object is closed. `validate_catalog` tells them apart by the `variants` field (0.4.0).
11. The param definition lives in `system_catalog` under `$defs`, and `environment_catalog` refers
    to it. So a difficulty param has the shape of a form param by construction (0.4.0).
12. `validate_catalog` also rejects two slots, two variants, or two params of one name. The brief
    did not ask for it. A duplicate name would make the launch form ambiguous (0.4.0).
13. The environment contract has three variables and the system contract five. `conform` passes
    each set as the contract says (0.5.0).
14. `conform system` also checks the trace call, the report status, and the key. A system whose
    null-form run reports `failed` is not mountable (0.4.0).
15. `conform environment` reads the outcome from the file after the stop. There is no outcome
    call (0.5.0).
16. `--image` of `conform` is one image name. The old `--command` form is gone with the process
    contract (0.5.0).
18. The front port `8090` and the file `/etc/telos/config.json` are fixed by the contract, so
    the harness and `conform` know where to send the prompt and what to check. The brief left
    the port open (0.5.0).
19. `configuration_hash` hashes `slots` and `controls` only. The model, the start state, and
    the limits are in the file but not in the identity of the forms; a different time limit is
    the same configuration (0.5.0).
20. The stub images run their process as the user `telos`, uid 1000, so the files it writes in
    the mounted directories belong to the owner of those directories on a host where that user
    is uid 1000. A system image or an environment image chooses its own user (0.5.0).
21. The startup script passes the variables to the process as flags. The process reads no
    variable; the script does (0.5.0).
17. The stubs stay in the harness until B7 moves the harness to 0.4.0. This brief changes no
    other repository (0.4.0).
