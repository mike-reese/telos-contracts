# The conformance gate

The gate is the one test that an image can be mounted by the harness. It runs at the harness's
build of each version, before any experiment depends on the image, so that the first evidence
of a wrong image is not a failed arm. The harness is the one driver: it mounts the image with
the code that mounts it in an experiment. The contracts are the one judge: two pure functions
over documents, readable and runnable without the harness. Neither calls a model; the episode
needs no credential.

## The three layers, and the fourth that is not here

| Layer | What is checked | When | By |
| --- | --- | --- | --- |
| Buildable | A `Dockerfile` at the root of the tree; `docker build` with no argument succeeds; the contracts come from the named context `contracts`. | At register and at build. | The harness's build itself. |
| The catalog | One valid document of the kind. | At build, after the image is built. | `judge_catalog(kind, document)`. |
| The mount | One conformance episode: the image mounted with the example configuration and a counterpart of the other kind; `ready`, the submission, the records, the terminal, the four probes. | At build, once per built commit. | `judge_episode(kind, evidence)` over the evidence document the harness writes. |

A fourth gate is not the judge's. A configuration against a catalog (the slots exist, the
params are typed, the arms differ in one key) is per experiment and runs at launch in the
harness's manifest parser. A dynamic test of a configuration is the experiment itself.

## The conformance episode

The harness builds the image from the commit's tree with the `contracts` context, tags it
`<name>:<commit>`, reads the catalog, and judges it. Then it runs one episode as a run of its
own kind: the image under test with the catalog's example configuration (`null_form` in every
slot, the first value of each control) and a counterpart of the other kind in one network
namespace. The counterpart is the latest passed version of the contracts' stub of the other
kind, `stub-environment` for a system and `stub-system` for an environment, unless the build
names another. No login file is copied in. After both containers are ready and before the
submission, four probes run by `docker exec`: the owner and the mode of
`/etc/system/config.json` in the system container, the owner of `/home/agent` in the container
under test, the status of `GET /control/` from inside the namespace, and the options of the
mount at `/workspace` in the environment container. The harness submits
once and waits for the system's terminal as it does in an experiment. Then it stops the system
container, sends the environment the grade signal (`SIGUSR1`), waits for the environment's
terminal after it, stops the environment, and drains both streams. Each phase must end within
120 s; a build request may raise the bound, and the episode's `grade_limit_s` is its
`time_limit_s`.

The stub system's example episode makes one `GET /` on the environment before its terminal, so
an environment under test records one request. `telos-contracts stub-checkouts <directory>`
writes the two stub repositories; the harness registers and builds them like any repository,
and the first two builds prove them together in one episode.

## The evidence document

The harness writes one document, `conformance.evidence.json`, in the artifact root of the
conformance run, from the run's rows and files. Its schema is `conformance_evidence`:

| Field | Meaning |
| --- | --- |
| `contract_version` | The version of the set. |
| `kind` | `system` or `environment`: which side is under test. |
| `catalog` | The catalog document of the image under test. |
| `time_limit_s` | The bound of the system's phase. |
| `grade_limit_s` | The bound of the grade phase: the episode's `time_limit_s`. |
| `arm` | `status` (`completed`, `stopped`, `failed`), `failures` (a list of `{step, message}`, the harness's words), `ended_within_limit`, `graded_within_limit`. |
| `grade` | `requested` (the harness sent the grade signal), `terminal_seq_before` (the `seq` of the environment's last terminal before it, or null). |
| `submit` | `status` (the HTTP status of the submission), `receipt` (the reply as JSON, or null). |
| `records` | `system` and `environment`: the lines of each container's stdout as the harness read them, a list of strings. |
| `probes` | `config_file` (`stat -c '%U %a' /etc/system/config.json`, or null), `control_route` (the HTTP status of `GET /control/`, or null), `agent_home` (`stat -c '%U' /home/agent` in the container under test, or null when the directory does not exist), `workspace_mount` (the options of the mount at `/workspace` in the environment container from `/proc/mounts`, for example `ro,relatime`, or null when the probe did not run). |

The judge reads only this. A person can write one by hand from any container run. Two passing
examples are in `examples/episode-001/`, `conformance.evidence.system.json` and
`conformance.evidence.environment.json`, built from the example records and catalogs.

## The two judges and the command

`judge_catalog(kind, document)` and `judge_episode(kind, evidence)` in `telos_contracts.judge`
each return a list of checks, `(name, passed, detail)`. Every check is in the list every time.
A check whose input is absent is reported as failed with the detail `not reached: <why>`, so a
reader sees the whole list and not only the first failure. The harness keeps the two lists, in
order, in the version row with the run they came from.

```
telos-contracts judge <kind> <evidence.json>
```

The same judge from the terminal, for a person with an evidence file and no harness. It reads
the file, validates it as `conformance_evidence`, runs `judge_catalog` over its `catalog` and
`judge_episode` over the document, prints every check as `ok <name>` or `FAIL <name>: <detail>`,
and exits 0 when all passed, else 1. Exit 2 means the file does not validate. `uv run pytest`
in this package runs the judges over the example documents and over documents changed in one
place; no Docker.

## What each check means

### The catalog, both kinds

| Check | Meaning |
| --- | --- |
| `catalog-json` | The document is a JSON object. |
| `catalog-valid` | It validates as a catalog under `validate_catalog`: the schema and the rules the schema cannot say. |
| `catalog-kind` | It is a catalog of the kind under test. |

### `judge_episode` for a system

| Check | Meaning |
| --- | --- |
| `system-ready` | The first record of the system's stream is `ready`. |
| `environment-ready` | The first record of the counterpart's stream is `ready`. |
| `config-file` | `/etc/system/config.json` is owned by `root` with mode 444, 440, or 400: an isolation rule of the standard. |
| `agent-home` | `/home/agent` exists in the system container: the home the harness copies the login files into, with no login copied here. |
| `submit-call` | The submission replied 201. |
| `receipt-valid` | The reply validates as a `submission_receipt`. |
| `terminal` | The system wrote a `terminal` record. |
| `alive` | The arm recorded no `exit` of the system container: it did not die before its terminal. |
| `within-limit` | The arm ended within `time_limit_s`. |
| `records-lines` | Every line of the system's stream validates as a `record`, with its reserved payload. |
| `records-seq` | `seq` is 0, 1, 2, ... in order. |
| `measurement-declared` | Every `measurement` name is in the catalog. |
| `ready-once` | `ready` appears exactly once. |
| `core-measurements` | Each core measurement, `total_tokens`, `input_tokens`, `output_tokens`, and `elapsed_s`, is written before the system's first `terminal`. |
| `terminal-status` | The status of the last `terminal` is not `failed`. |
| `terminal-no-score` | No `terminal` of the system has a `score` field: the score is the environment's. |

### `judge_episode` for an environment

| Check | Meaning |
| --- | --- |
| `environment-ready` | The first record of the environment's stream is `ready`. |
| `system-ready` | The first record of the counterpart's stream is `ready`. |
| `environment-url` | The environment recorded at least one request for `GET /`: a record whose payload holds `"method": "GET"` and `"path": "/"`. The stub system makes that request. |
| `no-control` | `GET /control/` replied 404 from inside the namespace: an isolation rule of the standard. |
| `agent-home` | `/home/agent` exists in the environment container: the home the harness copies the login files into, with no login copied here. |
| `records-lines`, `records-seq`, `measurement-declared`, `ready-once` | As for a system, over the environment's stream. |
| `graded` | After the grade signal the environment wrote a `terminal`: one with a `seq` greater than `grade.terminal_seq_before`. Not reached when no signal was sent. |
| `graded-within-limit` | The arm recorded no failure of the step `grade`: the grade came within `grade_limit_s`. |
| `terminal-valid` | The last terminal validates. |
| `terminal-score` | Its `score` is a number. |
| `terminal-detail` | Its `detail` is not null. |

The records of the counterpart are judged only for `ready`; a fault in them is the
counterpart's, judged under its own kind.

## How to read a failure

```
FAIL records-lines: line 3 does not validate: 'time' is a required property
FAIL terminal-status: not reached: no terminal record
judge system: 17 of 19 checks passed
```

One line per check, in the order of the requirements in `CONTRACTS.md`; the last line is the
count. `not reached` names a check whose input is absent because an earlier one failed. Fix the
image at the first check named, commit, and build again: `telos-experiment build <name> <ref>`.
The harness shows the conformance run with its run view: the record stream, the terminals, the
containers, the harness log. A build that fails before the episode (no `Dockerfile`, a build
error, a catalog that does not validate) has the checks that ran and no episode.
