# Joining the harness

The harness mounts two images for each arm of an experiment: one **system repository** (the
system under test) and one **test environment** (the source of the score). It knows nothing
about either. It knows the contracts of this package, and it mounts any image that passes
`telos-contracts conform`. This page says what an image must do. The four pages below say how.

| Page | What it says |
| --- | --- |
| [The system repository](system-repo.md) | The image, the five variables, the startup script, the configuration file, the front, the two calls, the catalog, the records file, the terminal. |
| [The test environment](test-environment.md) | The image, the three variables, the one listener, the catalog, the records file, the measurements, the terminal. |
| [The telemetry](telemetry.md) | The envelope, the two reserved records, the roles, the library with its three calls, and what the harness does with each. |
| [The conformance test](conformance.md) | How to build and run `conform`, what each check means, and how to read a failure. |

## What every image must do

1. **Be an image.** The harness runs `docker create` or `docker run` with the variables of the
   contract and one or two mounts. A startup script in the image reads the variables once and
   starts the process with flags. The process reads no variable.
2. **Print its catalog.** `docker run --rm <image> catalog` prints one JSON document and exits
   0. It starts no server and calls no model. The catalog declares what exists: the forms or
   the variants, and the measurements the image writes, each with a role.
3. **Answer the probe silently.** An environment replies 200 to `GET /health` and records
   nothing for it. The image's `HEALTHCHECK` calls that route. A probe is not a request of
   the agent.
4. **Write one file.** Every record the container writes goes to `<TELEMETRY_DIR>/records.jsonl`
   through one envelope: `contract_version`, `key`, `seq`, `time`, `event`, `payload`. The
   key is the arm key the harness hands in as `ARM_KEY`. The payload is the repository's own
   JSON. Two event names are reserved, `measurement` and `terminal`.
5. **End with a terminal.** The last word of a container is a `terminal` record: its status,
   whether it completed, and its score. The environment gives the score; the system gives
   null. The harness reads `status`, `completed`, and `score` and nothing else inside any
   payload.
6. **Pass `conform`.** `telos-contracts conform system --image <image>` or
   `telos-contracts conform environment --image <image>` exits 0. That is the whole test of
   mountability. A failing image is not mounted.

The burden of a repository is to name its measurements and call three functions of the client
library, `Telemetry`: `emit`, `measure`, `terminal`. It designs no table and no schema. The
harness stores every record and draws every measurement by its role.

## Where the rules live

The schemas in `schemas/` are the one source of truth; `CONTRACTS.md` at the root of this
package summarizes them and lists the checks. The harness is `telos-experiment-harness`; its
README links here. The design is brief B16 of the program, `briefs/B16-measurement-flow.md`,
and the drawn page `measurement-flow.html` next to this file.
