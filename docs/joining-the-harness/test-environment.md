# The test environment

A test environment is the source of the score. The harness launches one container of its image
for each arm, in the network namespace of the system container, so the agent reaches it at
`http://localhost:8000` and nothing else can. The environment grades what the agent does and
writes the score. This page lists what the image must do. `CONTRACTS.md` "Requirements for a
mountable environment" names the check of each item.

## The image

The harness builds it. The repository holds one `Dockerfile` at the root of its tree; it builds
with no build argument and installs the contracts from the named build context `contracts`
(`COPY --from=contracts . /tmp/contracts` and `pip install /tmp/contracts`), which the harness
fills with the contracts package at the version it runs. The harness tags the image
`<name>:<commit>`; the image carries no label and no build script. It declares no Docker probe
and serves no probe route: readiness is the `ready` record, below. It needs no HTTP client of
its own: in the conformance episode the stub system calls it, as an agent would.

The user that runs the process has the home `/home/agent`; the contract fixes that home. Before
start, in an experiment, the harness copies the login files of its computer into that home, the
same two files to the same paths as for the system (the table on
[the system page](system-repo.md), "The image"), only the files that exist. So an environment
that grades with an agent of its own can run it. An
environment that runs no agent ignores them. The startup script may `chown` them to that user.
The harness records the names of the logins it handed, never their content. In the conformance
episode nothing is copied in.

## The three variables

The startup script reads them once. The process reads none.

| Variable | Value |
| --- | --- |
| `ARM_KEY` | The arm key, `<run_id>-<arm>`. The key of every record. |
| `ENV_CONFIG` | Opaque JSON from the catalog: the variant, the seed, and the difficulty. |
| `TELEMETRY_DIR` | The directory of the records file, mounted by the harness. |

The startup script starts the process as an unprivileged user with `--arm-key`, `--config`,
`--telemetry-dir`, and `--port 8000` as flags. `docker run <image> catalog` runs the catalog
command instead. The puzzle starts at process start from `ENV_CONFIG`.

## The one listener and the ready record

One port, `8000`, the front of the environment. `GET /` replies 200. No `/control` route
exists: `GET /control/` replies 404. Every request the listener receives is a request of the
agent, and the environment records every one; there is no route it answers silently. Any
address the environment can reach, the agent inside the system can reach, so the environment
has no second port and no control call. The harness never calls the environment. It reads the
records file.

Once the listener is bound, and before it serves its first request, the process writes one
`ready` record through the library, `telemetry.ready()`, as the first record of its stream.
The harness waits for that record, or for the container to exit, or for 30 s.

## The catalog

`docker run --rm <image> catalog` prints an `environment_catalog`: `environment_name`,
`environment_version`, `variants` (the first is the standard), `difficulty` (the params of the
`difficulty` object, each with a type and an example), and `measurements` (each `{name,
description, role}`). A variant or a measurement that is not in the catalog does not exist for
the harness.

## The records file, the measurements, and the terminal

The process writes `<TELEMETRY_DIR>/records.jsonl` through the library, keyed by `ARM_KEY`:

- `ready`, first and once, after the bind.
- At least one record per request of the agent, as it happens, with an event name of its own
  (for example `request`) and an open payload (for example the method, the path, the status).
- A `measurement` when a value it declares changes: for example a `progress` count of stages
  with the total in `of`, or a `count` of attempts.
- A `terminal` after each graded request and one at stop (`SIGTERM`), so a killed environment
  still leaves a score: `status`, `completed`, a numeric `score`, and `detail` that is not
  null, holding what a reader needs, for example the answer key, the variant, the seed, and
  the elapsed time. The last terminal is the score of the arm.

See [the telemetry](telemetry.md).

## The gate

The harness builds the image, runs one conformance episode with the stub system in the same
namespace (`ENV_CONFIG` as the first variant, seed 1, and the difficulty examples), and judges
the evidence: `telos-experiment build <name> <ref>` prints `passed`. The stub system makes one
`GET /`; the environment must record it. The probe `agent_home` reads the owner of `/home/agent`
in the environment container, and the check `agent-home` fails when the directory does not
exist. The episode must end within 120 s. `telos-contracts judge environment <evidence.json>`
is the same judge from the terminal. See [the conformance gate](conformance.md).
