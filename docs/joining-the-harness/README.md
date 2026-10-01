# Joining the harness

The harness mounts two images for each arm of an experiment: one **system repository** (the
system under test) and one **test environment** (the source of the score). It knows nothing
about either. It knows the contracts of this package, it builds each image itself from the
repository's `Dockerfile`, and it mounts any version that passed the judge. This page says what
an image must do. The four pages below say how. The standard of a mountable repository, the
five items the harness enforces and when, is `docs/mountable_repository.md` in the harness,
`telos-experiment-harness`.

| Page | What it says |
| --- | --- |
| [The system repository](system-repo.md) | The image, the two variables, the startup script, the configuration file, the front, the ready record, the one call, the catalog, the views, the records on stdout, the terminal, the workspace, the data directory. |
| [The test environment](test-environment.md) | The image, the variable, the one listener, the ready record, the catalog, the views, the records on stdout, the measurements, the terminal, the grade signal. |
| [The telemetry](telemetry.md) | The envelope, the three reserved records, the roles, the library with its four calls, and what the harness does with each. |
| [The conformance gate](conformance.md) | The layers of the gate, the evidence document, the two judges, `telos-contracts judge`, what each check means, and how to read a failure. |

## What every image must do

1. **Be buildable by the harness.** The repository is a git repository on the harness's
   computer, and a version is one commit of it. The file `Dockerfile` is at the root of the
   tree. It builds with `docker build` and no build argument, and it installs the contracts
   from the named build context `contracts`, which the harness fills with this package at the
   version the harness runs:

   ```dockerfile
   COPY --from=contracts . /tmp/contracts
   RUN pip install /tmp/contracts
   ```

   No `file://` source, no wheel copied in, no build script, no `ARG`, no `LABEL`. The harness
   tags the image `<name>:<commit>` and reads no label. A repository never builds its own image.
   The user that runs the agent tool has the home `/home/agent`. These are items 1, 2, and 4 of
   the standard, `docs/mountable_repository.md` in the harness.
2. **Print its catalog.** `docker run --rm <image> catalog` prints one JSON document and exits
   0. It starts no server and calls no model. The catalog declares what exists: the forms or
   the variants, and the measurements the image writes, each with a role. Each catalog, a
   system's or an environment's, also declares its views, `[]` when it ships none, for example
   `"views": [{"name": "loop", "title": "The loop", "description": "The station that runs now."}]`.
   For each, `docker run --rm <image> view <name>` prints one self-contained HTML document that
   loads nothing. The view gets its own container's stdout lines only by two messages from its
   parent window, `reset` and `lines`, and its picture is a function of those lines.
3. **Say `ready` first.** Once its listener is bound, and before it serves its first request,
   the container writes one `ready` record as the first record of its stream. That is how the
   harness knows the container can take the prompt. No image declares a Docker probe and no
   environment serves a probe route: every request an environment receives is a request of
   the agent, and it records every one.
4. **Write to stdout.** Every record the container writes goes to its stdout, one line each,
   through one envelope: `contract_version`, `seq`, `time`, `event`, `payload`. Nothing else
   goes there. The container never learns where the lines go: the harness reads them and files
   them under the run and the arm, which no container is told. The payload is the repository's
   own JSON. Three event names are reserved, `ready`, `measurement`, and `terminal`.
5. **End with a terminal.** The last word of a container is a `terminal` record: its status and
   whether it completed, written when its work has ended and never before. The system writes it when its work is done, with no score. The
   environment writes it on the grade signal, `SIGUSR1`, which the harness sends once the
   system's work has ended, and gives the score. The harness reads `status`, `completed`, and
   `score` and nothing else inside any payload. A system also writes the four core
   measurements before its terminal.
6. **Pass the judge.** The harness builds your image, runs one conformance episode with the
   catalog's example configuration and a stub counterpart of the other kind, and judges the
   evidence; `telos-experiment build <name> <ref>` is the command. The episode must end within
   120 s and must need no credential and no model: the example configuration runs on its own.
   A version that did not pass is not offered by the launch page and is refused by the runner.
7. **Expect the logins.** In an experiment the harness copies the login files of its computer
   into `/home/agent` before start, the same for every image; it records their names, never
   their content; the conformance episode copies none. There is no API key and no key variable.

The burden of a repository is to name its measurements and call four functions of the client
library, `Telemetry`: `ready`, `emit`, `measure`, `terminal`. It designs no table and no schema. The
harness stores every record and draws every measurement by its role.

## Where the rules live

The schemas in `schemas/` are the one source of truth; `CONTRACTS.md` at the root of this
package summarizes them and lists the checks. The harness is `telos-experiment-harness`; its
README links here, and its `docs/mountable_repository.md` is the standard of a mountable
repository. The design is briefs B16, B17, B20, B20.1, B21.1, B26, B28, and B29 of the program,
`briefs/B16-measurement-flow.md`, `briefs/B17-readiness-record.md`, `briefs/B20-registry.md`,
`briefs/B20.1-contracts-buildable.md`, `briefs/B21.1-contracts-inputs.md`,
`briefs/B26-one-way-telemetry.md`, `briefs/B28-live-views.md`, and
`briefs/B29-run-as-it-happened.md`, and the drawn page `measurement-flow.html` next to this file.
