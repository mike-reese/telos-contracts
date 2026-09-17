# Telos contracts — version 0.3.0

The files in `schemas/` (JSON Schema, draft 2020-12) are the one source of truth. This page is a
summary. `examples/episode-001/` shows one full episode. Python: `load_schema(name)`,
`validate(name, data)`, `configuration_hash(configuration)` in the package `telos_contracts`.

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
| `outcome` | environment → harness | `outcome.json`. Telos never sees it. |

## Entry points

Telos is one system. Its code includes a front for submissions. The prompt enters there, and Telos
packages the context for the agent. The harness, or a person, submits the prompt.

- The harness starts each server as a process from a checkout: `<command> --host <host> --port <port>`.
  The server is ready when it accepts a TCP connection. The harness stops the process at the end.
- Telos gets a third flag: `--telemetry-dir <directory>`. The directory exists and is empty. Telos
  appends each `trace_event` to `<directory>/trace.jsonl` as one line, at the moment the event
  happens, flushed at once. The harness reads the file at the end of the run, also after a crash.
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
     The call operates at any time. Before the completion, `completed` is false.

## Version rule

One version number applies to the full set. Each message has a `contract_version` field, and a
different value fails validation. A contract change gets a new version. A result with a different
contract version is never compared with an old result.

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
