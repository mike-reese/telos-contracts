# Telos contracts — version 0.4.0

The files in `schemas/` (JSON Schema, draft 2020-12) are the one source of truth. This page is a
summary. `examples/episode-001/` shows one full episode. `examples/catalogs/` shows one catalog of
each kind. Python: `load_schema(name)`, `validate(name, data)`, `validate_catalog(data)`,
`configuration_hash(configuration)`, and `examples_dir()` in the package `telos_contracts`.

| Schema | From → to | Where it is |
| --- | --- | --- |
| `submission` | harness → Telos | The body of the submit call. `task` is the declarative prompt. `episode` holds the other inputs. |
| `configuration` | a part of the submission | `episode.configuration`. The harness hashes it. |
| `submission_receipt` | Telos → harness | The reply to the submit call. |
| `submission_result` | Telos → harness | The reply to the result call. It holds the `system_report` when the episode has ended. |
| `observation` | environment → Telos | Telos makes it from one HTTP reply. Trace `output`. |
| `work_order` | Telos → agent | Trace `output`. |
| `work_result` | agent → Telos | Trace `output`. |
| `trace_event` | Telos → harness | One line of `trace.jsonl`. Telos writes the file in the telemetry directory. |
| `system_report` | Telos → harness | Inside the result. The harness writes `report.json`. It is a report, not a score. |
| `outcome` | environment → harness | `outcome.json`. Telos never sees it. It holds the `answer_key`. |
| `system_catalog` | system → harness | The output of `<command> catalog` of a system. The slots, the forms, the params, the controls. |
| `environment_catalog` | environment → harness | The output of `<command> catalog` of an environment. The variants and the difficulty params. |

## Entry points

Telos is one system. Its code includes a front for submissions. The prompt enters there, and Telos
packages the context for the agent. The harness, or a person, submits the prompt.

- The harness starts each server as a process from a checkout: `<command> --host <host> --port <port>`.
  The server is ready when it accepts a TCP connection. The harness stops the process at the end.
- Telos gets a third flag: `--telemetry-dir <directory>`. The directory exists and is empty. Telos
  appends each `trace_event` to `<directory>/trace.jsonl` as one line, at the moment the event
  happens, flushed at once. The harness reads the file at the end of the run, also after a crash.
- Telos gets a fourth flag: `--workspace-dir <directory>`. The directory exists and is empty. Telos
  gives it to the inner-loop agent as its workspace, and writes nothing else there. The harness
  reads the directory at the end of the run and never changes it. The run keeps it.
- Telos, three calls. Telos must not call `/control`.
  1. Submit: `POST /interface/submissions` with a `submission` body. Reply 201: a `submission_receipt`.
  2. Result: `GET /interface/submissions/{submission_id}/result`. Reply 200: a `submission_result`.
     The harness polls it until `state` is `ended`, or until `limits.time_limit_s` has passed.
  3. Trace: `GET /interface/submissions/{submission_id}/trace`. Reply 200: one `trace_event` for
     each line, `application/x-ndjson`. The lines of `trace.jsonl` that exist at that moment. It
     is a reader of the file, for a live viewer.
- A process that exits before `ended`, or a time limit that passes, is a crash. The harness reads
  `trace.jsonl` as it is and gets the outcome.
- The environment, two calls. The harness gets `outcome.json` from the environment, not from Telos.
  1. Start: `POST /control/episodes` with the body
     `{"contract_version", "episode_id", "seed", "variant", "difficulty"}`.
     Reply 201: `{"episode_id", "environment_url"}`. The URL goes into the submission.
  2. Outcome: `GET /control/episodes/{episode_id}/outcome`. Reply 200: the `outcome` message.
     The call operates at any time. Before the completion, `completed` is false. The
     `answer_key` is filled in every reply, also before the completion.

## The catalog command

The catalog command is a convention, like the start flags.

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

`telos-contracts conform` is the test that a repository can be mounted by the harness. It runs
from the package, calls no model, and needs no credential.

- `telos-contracts conform system --command "<cmd>" [--cwd <checkout>] [--timeout <s>]`
- `telos-contracts conform environment --command "<cmd>" [--cwd <checkout>]`

`--command` is one quoted string: the command and its flags. `conform` appends `catalog` or the
start flags to it. The exit code is 0 when each check passes. Otherwise it is 1, with one line for
each check that failed. A system or an environment that fails the test is not mountable. The
package holds two stubs, `python -m telos_contracts.stubs.system` and
`python -m telos_contracts.stubs.environment`, and the test of the package runs `conform` against
them. That is the self-test of the conformance test.

### Requirements for a mountable system

Each item names the `conform system` check that tests it.

1. `<command> catalog` exits 0 (`catalog-command`) and prints one JSON document (`catalog-json`).
2. The document validates as a `system_catalog` under `validate_catalog` (`catalog-valid`).
3. The system starts with the four flags `--host`, `--port`, `--telemetry-dir`, and
   `--workspace-dir`, and accepts a TCP connection within 10 s (`system-starts`).
4. The system accepts the workspace directory and stays up after the start (`workspace-dir`).
5. `POST /interface/submissions` with the example submission, `null_form` in every slot and the
   standard controls from the catalog, replies 201 (`submit-call`).
6. The reply is a `submission_receipt` (`receipt-valid`) for the submitted episode (`receipt-id`).
7. Each result call replies 200 (`result-call`) with a `submission_result` (`result-valid`).
8. The process stays alive until the result is `ended` (`alive`), and the result is `ended`
   before the timeout (`ended`).
9. The report inside the ended result is a `system_report` (`report-valid`) for the submitted
   episode (`report-id`), and its status is not `failed` (`report-status`).
10. `trace.jsonl` exists in the telemetry directory (`trace-file`).
11. Each line of the file is a `trace_event` (`trace-lines`), each embedded `observation`,
    `work_order`, and `work_result` validates (`trace-messages`), the `seq` values are 0, 1, 2,
    ... in order (`trace-seq`), and each line names the submitted episode (`trace-id`).
12. The trace call replies 200 with `application/x-ndjson` (`trace-call`) and gives the lines of
    `trace.jsonl` (`trace-call-lines`).

The check `environment-stub-starts` is the stub of the test itself, not a requirement.

### Requirements for a mountable environment

Each item names the `conform environment` check that tests it.

1. `<command> catalog` exits 0 (`catalog-command`) and prints one JSON document (`catalog-json`).
2. The document validates as an `environment_catalog` under `validate_catalog` (`catalog-valid`).
3. The environment starts with `--host` and `--port` and accepts a TCP connection within 10 s
   (`environment-starts`).
4. `POST /control/episodes` with the first variant and the difficulty examples replies 201
   (`start-call`) with `{episode_id, environment_url}` for that episode (`start-reply`).
5. The outcome call replies 200 (`outcome-call`) with an `outcome` (`outcome-valid`) for that
   episode (`outcome-id`), before any agent request.
6. In that outcome, `answer_key` is not null (`outcome-answer-key`) and `elapsed_s` is null
   (`outcome-elapsed-null`).
7. `GET <environment_url>` replies 200 (`environment-url`).
8. After that request, the outcome call still replies 200 with a valid `outcome` for that
   episode (`outcome-after-call`, `outcome-after-valid`, `outcome-after-id`).

## Version rule

One version number applies to the full set. Each message has a `contract_version` field, and a
different value fails validation. A contract change gets a new version. A result with a different
contract version is never compared with an old result.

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
4. A time is UTC, RFC 3339, with `Z`. `caused_by` is `{method, url, body}`. A `seq` starts at 0.
5. When `event` is `observation`, `work_order`, or `work_result`, the `output` is that message.
6. Trace `form`: `fixed` for a part that is not measured. `decided_by` is null when code made the output.
7. `elapsed_s` counts from the first request of the agent to the completion, or to the outcome call
   when the puzzle is not completed. It is null when the agent made no request.
8. The submit call gives a receipt at once, and the episode runs after the reply. The harness
   polls the result. `report.json` is a file that the harness writes. `trace.jsonl` is a file
   that Telos writes (0.3.0).
9. The example slot names and the form name `null_form` are examples only. The example score
   0.9302 comes from the environment formula with `T` = 120 s and `P` = 60 s.
10. The catalog is two schemas, not one. A system and an environment have different shapes, and
    each object is closed. `validate_catalog` tells them apart by the `variants` field (0.4.0).
11. The param definition lives in `system_catalog` under `$defs`, and `environment_catalog` refers
    to it. So a difficulty param has the shape of a form param by construction (0.4.0).
12. `validate_catalog` also rejects two slots, two variants, or two params of one name. The brief
    did not ask for it. A duplicate name would make the launch form ambiguous (0.4.0).
13. The environment stub takes the two flags of the environment contract, not four. The fourth
    flag is a system flag. `conform environment` starts the environment with two flags (0.4.0).
14. `conform system` also checks the trace call, the report status, and the episode ids. A system
    whose null-form run reports `failed` is not mountable (0.4.0).
15. `conform environment` makes the outcome call before the `GET` to the environment URL. The
    `GET` is a request outside `/control`, so it can start the clock of `elapsed_s` (0.4.0).
16. `--command` of `conform` is one quoted string, split with shell rules. A list form cannot
    hold a flag such as `-m` (0.4.0).
17. The stubs stay in the harness until B7 moves the harness to 0.4.0. This brief changes no
    other repository (0.4.0).
