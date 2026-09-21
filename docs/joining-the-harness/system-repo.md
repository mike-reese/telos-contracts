# The system repository

A system repository is the system under test. The harness launches one container of its image
for each arm, sends one prompt into it, waits until the loop ends, and stops it. This page lists
what the image must do. `CONTRACTS.md` "Requirements for a mountable system" names the check of
each item.

## The image

The harness builds it. The repository holds one `Dockerfile` at the root of its tree; it builds
with no build argument and installs the contracts from the named build context `contracts`
(`COPY --from=contracts . /tmp/contracts` and `pip install /tmp/contracts`), which the harness
fills with the contracts package at the version it runs. The harness tags the image
`<name>:<commit>`; the image carries no label and no build script. It declares no Docker
probe: readiness is the `ready` record, below. It holds no credential and no git remote. In an
experiment the harness copies one file into the container before start,
`/home/telos/.codex/auth.json`, the login of the agent on this computer; the image has that
directory. In the conformance episode no file is copied in, so the example configuration must
run with no credential.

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

## The front, the ready record, and the one call

The front listens on `localhost:8090` inside the container. No port is published. Once the
front is bound, and before it serves its first request, the process writes one `ready` record
through the library, `telemetry.ready()`, as the first record of its stream. The harness waits
for that record, or for the container to exit, or for 30 s, before it sends the prompt. Then
it makes one call by `docker exec` with `curl`.

**Submit.** `POST /interface/submissions` with a `submission` body: `contract_version`, `task`
(the declarative prompt), `key` (the arm key). Reply 201 with a `submission_receipt`:
`submission_id` and the same `key`. The loop runs after the reply.

The end of the work is the `terminal` record the process writes when its loop ends. The harness
reads the stream as it grows and asks the process nothing after the submission. The container
stays alive until the harness stops it. The front accepts any later prompt the same way. It
refuses nothing. A container that exits before its terminal, or a time limit that passes before
it, is a failed arm.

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

## The gate

The harness builds the image, runs one conformance episode with the catalog's example
configuration (`null_form` in every slot) and the stub environment in its namespace, and judges
the evidence: `telos-experiment build <name> <ref>` prints `passed`. The episode must end
within 120 s with no model call. `telos-contracts judge system <evidence.json>` is the same
judge from the terminal. See [the conformance gate](conformance.md).
