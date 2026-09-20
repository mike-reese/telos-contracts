# The system repository

A system repository is the system under test. The harness launches one container of its image
for each arm, sends one prompt into it, waits until the loop ends, and stops it. This page lists
what the image must do. `CONTRACTS.md` "Requirements for a mountable system" names the check of
each item.

## The image

One Docker image. It carries the label `org.telos.commit` with the commit it is built at; the
harness refuses an image whose label differs from the `system.commit` of the manifest. It
declares no Docker probe: readiness is the `ready` record, below. It holds no credential and
no git remote. The harness copies one file into the container
before start, `/home/telos/.codex/auth.json`, the login of the agent on this computer; the
image has that directory.

## The five variables

The startup script reads them once. The process reads none.

| Variable | Value |
| --- | --- |
| `ARM_KEY` | The arm key, `<run_id>-<arm>`. The key of every record. The submission carries the same key. |
| `TELOS_COMMIT` | The commit of the manifest. |
| `TELOS_CONFIG` | The configuration file as JSON: the `configuration` schema. |
| `TELEMETRY_DIR` | The directory of the records file, mounted by the harness. |
| `ENVIRONMENT_URL` | `http://localhost:8000`, the test environment in the same network namespace. |

## The startup script

It writes `TELOS_CONFIG` to `/etc/telos/config.json`, owned by root, read-only. Then it starts
the process as an unprivileged user with the file, the key, and the directories as flags:
`--config`, `--arm-key`, `--telemetry-dir`, `--workspace-dir /workspace`, `--environment-url`.
`docker run <image> catalog` runs the catalog command instead.

## The configuration file

The `configuration` schema: `slots` (one form and its params for each slot), `controls`
(`agent_harness`, `model_id`, `reasoning_effort`), `model` (`id`, `endpoint`), `start_state`,
and `limits` (`confidence_threshold`, `time_limit_s`, `spending_limit_usd`). The process reads
it once, at start. It holds for every prompt of the arm. `model.id` equals
`controls.model_id`. The harness hashes `slots` and `controls`; that hash is the identity of
the configuration.

## The front, the ready record, and the two calls

The front listens on `localhost:8090` inside the container. No port is published. Once the
front is bound, and before it serves its first request, the process writes one `ready` record
through the library, `telemetry.ready()`, as the first record of its stream. The harness waits
for that record, or for the container to exit, or for 30 s, before it sends the prompt. Then
it makes each call by `docker exec` with `curl`.

1. **Submit.** `POST /interface/submissions` with a `submission` body: `contract_version`,
   `task` (the declarative prompt), `key` (the arm key). Reply 201 with a
   `submission_receipt`: `submission_id` and the same `key`. The loop runs after the reply.
2. **Result.** `GET /interface/submissions/{submission_id}/result`. Reply 200 with a
   `submission_result`: `submission_id`, `key`, and `state`, `running` or `ended`. The harness
   polls it until `ended`, or until `limits.time_limit_s` has passed.

The front accepts any later prompt the same way. It refuses nothing. A container that exits
before `ended`, or a time limit that passes, is a failed arm.

## The catalog

`docker run --rm <image> catalog` prints a `system_catalog`: `system_name`, `system_version`,
`slots` (each with its `forms`, one marked `standard`, one named `null_form` that makes no
model call, each form with its `params`), `controls` (the permitted values, the first is the
standard), and `measurements` (each `{name, description, role}`). The document is derived from
the registry of the system at run time. A form or a measurement that is not in the catalog
does not exist for the harness.

## The records file and the terminal

The process writes `<TELEMETRY_DIR>/records.jsonl` through the library, keyed by `ARM_KEY`:
`ready` first, its own events with open payloads, its measurements (each name declared in the
catalog), and one `terminal` when its loop ends, with `score` null and a `detail` of its own, for example the
stop reason. See [the telemetry](telemetry.md). The workspace `/workspace` is for the agent:
one subdirectory per unit of work; the process writes nothing else there.

## The conformance command

```
telos-contracts conform system --image <image> [--environment-image <image>] [--timeout <s>]
```

It exits 0 when the image is mountable. See [the conformance test](conformance.md).
