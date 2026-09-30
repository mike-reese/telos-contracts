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
probe: readiness is the `ready` record, below. It holds no credential and no git remote. The
user that runs the agent tool has the home `/home/agent`; the contract fixes that home. Before
start, in an experiment, the harness copies the login files of its computer into that home, the
same for every image:

| Login | On the harness's computer | In the container |
| --- | --- | --- |
| `codex` | `~/.codex/auth.json` | `/home/agent/.codex/auth.json` |
| `claude` | `~/.claude/.credentials.json` | `/home/agent/.claude/.credentials.json` |

One file each, only the files that exist on that computer. The copy creates the directory. The
startup script may `chown` them to the user that runs the agent tool. The harness records the
names of the logins it handed, never their content. There is no API key and no key variable.
In the conformance episode nothing is copied in, so the example configuration must run with no
login.

## The two variables

The startup script reads them once. The process reads none. Nothing the harness owns, no run,
arm, key, or commit, reaches the container.

| Variable | Value |
| --- | --- |
| `SYSTEM_CONFIG` | The configuration file as JSON: the `configuration` schema. |
| `ENVIRONMENT_URL` | `http://localhost:8000`, the test environment in the same network namespace. |

## The startup script

It writes `SYSTEM_CONFIG` to `/etc/system/config.json`, owned by root, read-only. Then it starts
the process as an unprivileged user, with a clear environment (`env -i`, then only what the
process needs, for example `HOME` and `PATH`), and with the file and the directories as flags,
for example `--config`, `--workspace-dir /workspace`, `--data-dir /var/lib/system`,
`--environment-url`. Nothing the process starts inherits a variable of the harness.
`docker run <image> catalog` runs the catalog command instead.

## The configuration file

The `configuration` schema: `slots` (one form and its params for each slot), `controls`
(`agent_harness`, `model_id`, `reasoning_effort`), `model` (`id`; `endpoint` optional), `start_state`,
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

**Submit.** `POST /interface/submissions` with a `submission` body: `contract_version` and `task`
(the declarative prompt). Reply 201 with a `submission_receipt`: `contract_version` and
`submission_id`, the system's own name for the prompt. The loop runs after the reply.

The end of the work is the `terminal` record the process writes when its loop ends. The harness
reads the stream as it grows and asks the process nothing after the submission. The container
stays alive until the harness stops it. The front accepts any later prompt the same way. It
refuses nothing. A container that exits before its terminal, or a time limit that passes before
it, is a failed arm.

## The catalog

`docker run --rm <image> catalog` prints a `system_catalog`: `system_name`, `system_version`,
`slots` (each with its `forms`, one marked `standard`, one named `null_form` that makes no
model call, each form with its `params`), `controls` (the permitted values, the first is the
standard), `measurements` (each `{name, description, role}`), and `views` (each `{name, title,
description}`, `[]` when the image ships none). The document is derived from the registry of the
system at run time. A form, a measurement, or a view that is not in the catalog does not exist
for the harness.

## The views

A view is a page the image ships that draws the system's own records, for a person who watches
the arm. The catalog declares each one, for example:

```json
"views": [
  {"name": "loop", "title": "The loop", "description": "The station that runs now, and its last record."}
]
```

`name` is a lowercase word, `^[a-z][a-z0-9_-]*$`; no two views have one name.

- `docker run --rm <image> view <name>` prints one HTML document on stdout and exits 0, for each
  declared name. It starts no server and calls no model.
- The document is self-contained: its scripts and styles are inline, and it loads nothing from a
  network or from a path.
- The page that holds the view sends it two kinds of message, and nothing else reaches it:
  `{"kind": "reset"}`, and `{"kind": "lines", "lines": [...]}`, where each string is one stdout
  line of the system container, whole, in the order the container wrote it.
- The view's picture is a function of the lines it got since the last reset. It sends nothing
  back.

The harness fetches each declared view when it builds the image and keeps it with the version. A
declared view that prints nothing, or exits non-zero, fails the build. It shows each view on the
arm's run page, live while the arm runs and in replay after, and understands nothing in it.

## The records, the workspace, and the data directory

The process writes its records to stdout through the library: `ready` first, its own events
with open payloads, its measurements (each name declared in the catalog, the four core ones
among them: `total_tokens`, `input_tokens`, `output_tokens`, `elapsed_s`, each before the
terminal), and one `terminal` when its loop ends, with no `score` and a `detail` of its own, for
example the stop reason. Nothing else goes to stdout: logs go to stderr, and every process it
starts gets its own stdout. See [the telemetry](telemetry.md).

`/workspace` is one working area for the system's inner loop. What the system writes into it is
what an environment that grades code reads: the harness mounts the same directory into the
environment container, read-only.

`/var/lib/system` is the data directory: the system's own state, its memory. After the harness
stops the system container, it copies that directory into `data/` of the arm's artifact root,
when it exists, and reads nothing in it.

## The gate

The harness builds the image, runs one conformance episode with the catalog's example
configuration (`null_form` in every slot) and the stub environment in the same namespace, with no
login copied, runs the four probes (`/etc/system/config.json`, `/home/agent`, `GET /control/`,
and the environment's mount of `/workspace`, which the system judge does not read), and judges
the evidence: `telos-experiment build <name> <ref>` prints `passed`. The episode must
end within 120 s with no model call. `telos-contracts judge system <evidence.json>` is the same
judge from the terminal. See [the conformance gate](conformance.md).
