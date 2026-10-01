# The test environment

A test environment is the source of the score. The harness launches one container of its image
for each arm, in one network namespace with the system container, so the agent reaches it at
`http://localhost:8000` and nothing else can. The environment grades what the agent does and
writes the score. When the system's work has ended, the harness sends it one grade signal, and
its next terminal is the grade. This page lists what the image must do. `CONTRACTS.md`
"Requirements for a mountable environment" names the check of each item.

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

In an experiment the environment reaches the internet, and so its model provider, for the whole
arm. The grade is included: the namespace outlives the stop of the system. An environment that
grades with a model makes its call on the grade signal, with the logins above and this network.

## The variable

The startup script reads it once. The process reads none.

| Variable | Value |
| --- | --- |
| `ENV_CONFIG` | Opaque JSON from the catalog: the variant, the seed, the difficulty, and `controls`, the value chosen for each control the catalog declares, `{}` when it declares none. |

The startup script starts the process as an unprivileged user, with a clear environment
(`env -i`), and with `--config` and `--port 8000` as flags. `docker run <image> catalog` runs the
catalog command instead. The puzzle starts at process start from `ENV_CONFIG`.

## The one listener and the ready record

One port, `8000`, the front of the environment. `GET /` replies 200. No `/control` route
exists: `GET /control/` replies 404. Every request the listener receives is a request of the
agent, and the environment records every one; there is no route it answers silently. Any
address the environment can reach, the agent inside the system can reach, so the environment
has no second port and no control call. The harness never calls the environment. It reads the
environment's stdout.

Once the listener is bound, and before it serves its first request, the process writes one
`ready` record through the library, `telemetry.ready()`, as the first record of its stream.
The harness waits for that record, or for the container to exit, or for 30 s.

## The catalog

`docker run --rm <image> catalog` prints an `environment_catalog`: `environment_name`,
`environment_version`, `variants` (the first is the standard), `difficulty` (the params of the
`difficulty` object, each with a type and an example), `controls`, `measurements` (each
`{name, description, role}`), and `views` (each `{name, title, description}`, `[]` when the image
ships none). A variant, a measurement, or a view that is not in the catalog does not exist for
the harness.

`controls` is an object. Each key is a name the environment chooses; its value is the list of
permitted values, each `{name, description}`, at least one, the first the standard. The
harness renders each control on the launch form, once for the experiment, apart from the
system's controls, and hands the chosen values to the environment in `ENV_CONFIG` as
`controls`, `{"<key>": "<value name>"}`. The harness knows no key by name. An environment that
declares none writes `"controls": {}`; the harness then hands it `"controls": {}`. A grader
whose judge is an agent declares the judge's agent tool and model here, so that one agent can
do the task and another can grade it; the choice is the same in every arm.

## The views

A view is a page the image ships that draws the environment's own records, for a person who
watches the arm. The catalog declares each one, with the same shape as a system's view, for
example:

```json
"views": [
  {"name": "progress", "title": "The progress", "description": "Each stage, when it started and when it ended."}
]
```

`name` is a lowercase word, `^[a-z][a-z0-9_-]*$`; no two views have one name.

- `docker run --rm <image> view <name>` prints one HTML document on stdout and exits 0, for each
  declared name. It starts no server and calls no model. The startup script passes `view`
  through, as it passes `catalog`.
- The document is self-contained: its scripts and styles are inline, and it loads nothing from a
  network or from a path.
- The page that holds the view sends it two kinds of message, and nothing else reaches it:
  `{"kind": "reset"}`, and `{"kind": "lines", "lines": [...]}`, where each string is one stdout
  line of the environment container, whole, in the order the container wrote it. An
  environment's view never gets the system's lines.
- The view's picture is a function of the lines it got since the last reset. It sends nothing
  back.

The harness fetches each declared view when it builds the image and keeps it with the version. A
declared view that prints nothing, or exits non-zero, fails the build. It shows the environment's
views on the arm's run page before the system's, live while the arm runs and in replay after,
on one clock with the system's views, and understands nothing in them.

## The records, the measurements, and the terminal

The process writes its records to stdout through the library, and nothing else to stdout:

- `ready`, first and once, after the bind.
- At least one record per request of the agent, as it happens, with an event name of its own
  (for example `request`) and an open payload (for example the method, the path, the status).
- A `measurement` when a value it declares changes: for example a `progress` count of stages
  with the total in `of`, or a `count` of attempts. A puzzle that grades as it goes declares
  `score`, role `progress`, and writes it when its score changes: the meter while the system
  works.
- A `terminal` on the grade signal, below, and at stop, never before: `status` (`completed` or
  `truncated`), `completed`, a numeric `score`, and `detail` that is not null, holding what a
  reader needs, for example the answer key, the variant, the seed, and the elapsed time. The
  last terminal is the score of the arm.

See [the telemetry](telemetry.md).

## The grade signal

The end of an arm is two events. The first is the system's `terminal`: its work is done. The
harness then stops the system container, and sends the environment's process `SIGUSR1`, the
grade signal. The environment grades what it has and writes one `terminal`: the grade, the
score of the arm. It writes one even when nothing changed since its last measurement. A puzzle
that grades every request answers at once with the score it already holds. A grader that
knows nothing until the system stops runs its tests first, and writes the terminal when they
are done. The harness waits `grade_limit_s` for that terminal, a bound the experiment sets, not
the image; a grade that does not come within it is a failed arm.

Then the harness stops the environment (`SIGTERM`). The stop writes one more terminal, which
says what the grader knew if the grade was cut short: by the bound, or by a person's stop. The
process handles both signals in the standard library, in the process, with no thread:

```python
signal.signal(signal.SIGUSR1, grade)  # writes the terminal and returns
signal.signal(signal.SIGTERM, stop)  # writes the terminal and exits
```

The harness sends the signal to the container's process (`docker kill --signal=USR1`), so the
startup script must `exec` the process as PID 1, as the stub's does. The harness never calls
the environment: no route, no file, no second port carries the signal.

## The workspace

The harness mounts the system's workspace at `/workspace`, read-only, from the start of the
arm. The system writes into it during its work. When the grade signal arrives, the system is
stopped and the tree is final. An environment that grades code reads it there. An environment
whose tests must write copies the tree into a directory of its own container first. An
environment that does not grade code ignores the mount. The files are the system's user's; the
environment reads them as its own user, so an environment must not depend on writing them and
a system must not make them unreadable to others.

The mount is the same for every environment, in every arm and in every conformance episode. No
manifest field, no catalog field, and no form field selects it; there is no copy of the
workspace at any moment. The gate probes the mount's options in `/proc/mounts`; an image whose
`/workspace` is not read-only fails at build, not at its first run.

## The gate

The harness builds the image, runs one conformance episode with the stub system in the same
namespace (`ENV_CONFIG` as the first variant, seed 1, the difficulty examples, and the first
value of each control), and judges
the evidence: `telos-experiment build <name> <ref>` prints `passed`. The stub system makes one
`GET /`; the environment must record it. The probe `agent_home` reads the owner of `/home/agent`
in the environment container, and the check `agent-home` fails when the directory does not
exist. The probe `workspace_mount` reads the options of the mount at `/workspace` in the
environment container, and the check `workspace-read-only` fails when the first option is not
`ro`. The episode sends the grade signal as an experiment does; the check `graded` fails when
no terminal follows it. Each phase of the episode must end within 120 s. `telos-contracts judge
environment <evidence.json>` is the same judge from the terminal. See
[the conformance gate](conformance.md).
