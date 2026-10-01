# Telos contracts — version 0.18.0

The files in `schemas/` (JSON Schema, draft 2020-12) are the one source of truth. This page is a
summary. `examples/episode-001/` shows one full run of one prompt. `examples/catalogs/` shows one
catalog of each kind. Python: `load_schema(name)`, `validate(name, data)`, `validate_catalog(data)`,
`measurement_names(catalog)`, `configuration_hash(configuration)`, `examples_dir()`, and the
client library `Telemetry` in the package `telos_contracts`.

This page says what the contract is under briefs B16 (`telos-program/briefs/B16-measurement-flow.md`),
B17 (`briefs/B17-readiness-record.md`), B19 (`briefs/B19-event-wait.md`), B20.1
(`briefs/B20.1-contracts-buildable.md`), B21.1 (`briefs/B21.1-contracts-inputs.md`), B24
(`briefs/B24-grade-phase.md`), B24.1 (`briefs/B24.1-workspace-mount.md`), B24.2
(`briefs/B24.2-environment-controls.md`), B26 (`briefs/B26-one-way-telemetry.md`), B28
(`briefs/B28-live-views.md`), and B29 (`briefs/B29-run-as-it-happened.md`). A container
writes its records to its stdout, one envelope per line, and never learns where they go: the
harness reads the stream, keeps the lines, and alone knows the run, the stage, the arm, and the
commit. No arm name, run key, commit, or telemetry directory enters a container. The harness
stores the payload as is and acts on three reserved records: the ready record, the measurement,
and the terminal. The system's terminal is the end of its work; the environment's terminal after
the grade signal is the grade. The harness builds each image and is the one driver of the
conformance episode; this package is the judge. No name in the contract belongs to one system:
the system's variables are `SYSTEM_CONFIG` and `ENVIRONMENT_URL`, the configuration file is
`/etc/system/config.json`, the system's data directory is `/var/lib/system`, and the user that
runs the agent tool has the home `/home/agent`, where the harness copies the login files of its
computer before start. The harness mounts the system's workspace into the environment container
at `/workspace`, read-only, in every arm. An environment declares its own controls in its
catalog, chosen once per experiment. A terminal is a final word, written when the work has
ended and never before. A system or an environment may ship views, pages that draw its own
records, and declares them in its catalog. This is the tag `v0.18.0`.

| Schema | From → to | Where it is |
| --- | --- | --- |
| `submission` | harness → system | The body of the submit call: `task`, the declarative prompt. |
| `configuration` | harness → system | The configuration file of the system container, written from `SYSTEM_CONFIG` at start: the slots, the controls, `start_state`, and `limits`. The harness hashes it. |
| `submission_receipt` | system → harness | The reply to the submit call: the system's own `submission_id`. |
| `work_order` | system → agent | The message from the system to its inner-loop agent. A system may put it in a payload. |
| `work_result` | agent → system | The message from the agent to the system. A system may put it in a payload. |
| `record` | container → harness | One line of the container's stdout: the envelope. |
| `measurement` | container → harness | The payload of a record whose event is `measurement`: a name and a number. |
| `terminal` | container → harness | The payload of a record whose event is `terminal`: the final word of the container. |
| `system_catalog` | system → harness | The output of `<image> catalog` of a system. The slots, the forms, the params, the controls, the measurements, the views. |
| `environment_catalog` | environment → harness | The output of `<image> catalog` of an environment. The variants, the difficulty params, the controls, the measurements, the views. |
| `conformance_evidence` | harness → judge | What one conformance episode produced: the catalog, the arm's ending, the submission and its receipt, every stdout line of both containers, the four probes. `judge_episode` reads only this. |

The system never receives a count of attempts, a budget, or a rule about attempts. Attempts are the
environment's own telemetry, in its records only. `limits` holds `confidence_threshold`,
`time_limit_s`, and `spending_limit_usd`.

## The records

Every container writes its records to its stdout: one JSON object per line, written as the record
happens, flushed at once. Each line is a `record`. Nothing else goes to stdout; diagnostics go to
stderr. The container does not know where the lines go. The harness reads each container's stdout
as it grows (`docker logs --follow`), keeps every line in the arm's artifact root the moment it
arrives, also after a crash, and files it under the run, the stage, the arm, and the writer. No
line carries any of those.

| Field | Meaning |
| --- | --- |
| `contract_version` | The version of the set. |
| `seq` | 0, 1, 2, ... in order, one sequence per container. A gap means a line was taken from the stream, a repeat that one was added: both are failures of the arm. |
| `time` | UTC, RFC 3339, `Z`. |
| `event` | A name the repository chose. Three names are reserved: `ready`, `measurement`, and `terminal`. |
| `payload` | Open JSON. The harness stores it as is. For the three reserved names, the payload has a fixed shape. |

**A ready record** is a record with `event` `ready` and the payload `{}`, closed. A container
writes it exactly once, after its listener is bound and before it serves its first request, as the
first record of its stream. It is the evidence that the container is ready to take the prompt:
the harness waits for it, or for the container to exit, or for 30 s. A first record that is not
`ready`, or a second `ready`, is a failure of the arm. The harness reads nothing inside it.

**A measurement** is a record with `event` `measurement` and the payload `{name, value, of}`:
`name` a string the catalog declares, `value` a number, `of` a number or null. `of` is the total
when one exists ("2 of 7"). The harness stores it; it does not know what the name means.

**A terminal** is a record with `event` `terminal` and the payload `{status, completed, score,
detail}`: `status` one of `completed`, `truncated`, `failed`; `completed` a boolean or null;
`score` a number or null; `detail` open JSON. A terminal is the final word of a container,
written when its work has ended and never before. `completed` says the work itself ended it,
the goal met; `truncated` says a bound ended it before the goal: a time limit, a rule, a stop;
`failed` says the writer could not do its work. A container may write `terminal` more than
once; the last one is its final word. The system writes one when its loop ends, with no `score`
field: the score is never the system's. That record is the end of the system's work, and the
harness asks the system nothing after the submission. The environment writes one on the grade
signal, the grade of the arm, and one at stop, which says what it knew if the grade was cut
short. It writes none before the grade signal: a score it holds while the system works is the
measurement `score`, below. `status`, `completed`, and `score` are the only fields inside any
payload that the harness reads.

## The measurements in the catalog

Both catalogs have `measurements`: a list, possibly empty, of `{name, description, role}`. The
`role` is one of a short list the contract owns:

| Role | Meaning | How the observer draws it |
| --- | --- | --- |
| `progress` | A count toward a total. | As steps, when `of` is present. |
| `count` | A running count. | A table of value by `seq`. |
| `cost` | A resource spent, for example tokens. | A table of value by `seq`. |

Every `name` in a measurement record must be declared in the catalog of the image that wrote it;
the judge checks this (`measurement-declared`), and the harness fails an arm whose stream names an
undeclared one. Adding a role is a contracts change. Adding a name is a change in one repository
only.

**The core measurements.** Every system declares four measurements with the role `cost` and
writes each at least once before its first terminal: `total_tokens` (every model token, input and
output), `input_tokens`, `output_tokens`, and `elapsed_s` (seconds from the submission). They
compare across systems; a system names any others it likes. `CORE_MEASUREMENTS` holds the four;
`validate_catalog` refuses a system catalog without them, and the judge checks that they are
written (`core-measurements`). An environment has no core measurement.

**The score measurement.** An environment that grades as it goes declares a measurement named
`score` with the role `progress` and writes it when its score changes, `of` null: the meter, a
reading while the system works. It is provisional, not a final word, and the harness's decision
rule never reads it: the grade is the `score` of the terminal after the grade signal. An
environment that knows nothing until the grade declares none.

## The client library

`telos_contracts.telemetry.Telemetry`, exported from the package. One instance per container.

```
Telemetry()
  .ready()                                                     -> the record it wrote
  .emit(event, payload)                                        -> the record it wrote
  .measure(name, value, of=None)                               -> the record it wrote
  .terminal(status, completed=None, score=<none>, detail=None) -> the record it wrote
```

It holds the sequence, stamps the time, validates each record against `record` and the reserved
payload schemas before it writes, and raises in the repository's process on a bad call, so a fault
shows where it is made: `ValueError` for a reserved name through `emit` or for `ready` after any
other record, `jsonschema.ValidationError` for a bad payload. It writes one line to stdout and
flushes. One lock; safe from threads. An environment passes `score`; a system passes none, and its
terminal has no `score` field. `Telemetry(stream)` writes to another text stream, for a test that
runs a server in its own process. A repository that writes the shape by hand is still mountable:
the judge reads the lines, not the library.

## Entry points

The system under test has a front for submissions. The prompt enters there, and the system
packages the context for its agent. The agent acts on the environment as it chooses. The system
sends no request to the environment.

Each system is an image. For each arm the harness launches one container of each. A startup script
in the container runs once, reads the variables, configures the system, and starts it with a clear
environment (`env -i`): the process reads no variable, and nothing it starts inherits one. The
harness alone names the run, the stage, and the arm; no container gets a key.

**The system container.** Its startup script reads `SYSTEM_CONFIG` (the configuration as JSON)
and `ENVIRONMENT_URL` (`http://localhost:8000`). The script writes `SYSTEM_CONFIG` to
`/etc/system/config.json`, read-only, owned by root, and starts the system as an unprivileged user
with the file and the directories as flags. The system reads the file once, at start. The front listens on `localhost:8090` inside the container.
Once the front is bound, and before it serves its first request, the system writes `ready` as the
first record of its stream; the harness waits for that record. The image declares no probe.
`docker run <image> catalog` prints the catalog. The user that runs the agent tool has the home
`/home/agent`, fixed by the contract. In an experiment the harness copies the login files of its
computer into that home before start, one file per login, the same for every image; the table of
the two logins and their paths is on the system page, `docs/joining-the-harness/system-repo.md`.
It records their names, never their content; there is no API key and no key variable. In the
conformance episode it copies nothing. The image holds no credential and no git remote.

- The system writes its records to stdout through the library: `ready` first, then its own
  events, its measurements (the four core ones among them), and one `terminal` when its loop ends.
- The system gives `/workspace` to its inner loop as one working area. The harness reads it at
  the end and never changes it. What the system writes there is what an environment that grades
  code reads.
- The system keeps its own state, its memory, under `/var/lib/system`, the data directory. After
  the harness stops the system container, it copies that directory out of the stopped container
  into `data/` of the arm's artifact root, when it exists. The harness reads nothing in it.
- One call, made by the harness with `docker exec` inside the container. No port is published.
  Submit: `POST /interface/submissions` with a `submission` body. Reply 201: a
  `submission_receipt`. The loop runs after the reply.
- The end of the work is the system's `terminal` record in its stream. The harness reads the
  stream as it grows and asks the system nothing after the submission. The container stays alive
  until the harness stops it.
- The front accepts any later prompt the same way. It refuses nothing.
- A container that exits before its terminal, or a time limit that passes before it, is a
  failure of the arm. The harness keeps the lines as they came.

**The environment container.** It shares one network namespace with the system container. It reads
`ENV_CONFIG` (opaque JSON from its catalog: variant, seed, difficulty, and `controls`, the value
chosen for each control the catalog declares, `{}` for the puzzle). The puzzle starts at process
start from `ENV_CONFIG`. The user that runs the
process has the home `/home/agent`, and the harness copies the same login files into it before
start, so that an environment that grades with an agent of its own can run it; in the conformance
episode it copies nothing. The harness mounts the system's workspace at `/workspace`, read-only,
from the start of the arm, in every arm and in every conformance episode: one host directory,
mounted read-write into the system container and read-only into this one. An environment that
grades code reads it on the grade signal, when the system is stopped and the tree is final; one
whose tests must write copies the tree into a directory of its own container first; one that does
not grade code ignores it. The files are the system's user's; the environment reads them as its
own user.

- One listener, port `8000`, the front of the environment. No `/control` route exists. The
  capture part has no port. No probe route exists: every request the listener receives is a
  request of the agent, and the environment records every one. The image declares no probe.
  `docker run <image> catalog` prints the catalog.
- It writes its records to stdout through the library: `ready` first, once the listener is bound
  and before the first request; at least one record per request, as it happens; its
  measurements when they change, `score` among them when it grades as it goes. It writes no
  `terminal` before the grade signal: a terminal is a final word, and its work has not ended.
- When the system's work has ended, the harness stops the system container and sends the
  environment's process `SIGUSR1`, the grade signal. The environment grades what it has and
  writes one `terminal`: the grade, the score of the arm, with the answer key in `detail`. It
  writes one even when nothing changed since its last measurement. The harness waits
  `grade_limit_s` for it, a bound the experiment sets. Then the harness stops it (`SIGTERM`);
  the stop writes one more terminal, which says what the grader knew if the grade was cut
  short. Both handlers are in the process, standard library, no thread; the startup script
  `exec`s the process so that the signals reach it.
- The harness gets the score from the last terminal of the environment, never from the system.

## The catalog command

The catalog command is a convention, like the variables.

- `<image> catalog` prints one JSON document on stdout and exits 0. It starts no server and
  calls no model. A system prints a `system_catalog`. An environment prints an
  `environment_catalog`.
- The document is derived from the registry of the system at run time. A form, a variant, or a
  measurement that is not in the catalog does not exist for the harness. Nothing else declares one.
- The catalog marks the standard form of each slot. The first value of each control, and the
  first variant, is the standard. The launch form preselects the standard.
- An environment catalog declares `controls`: an object whose keys are names the environment
  chooses and whose values are lists of permitted values, the first the standard; `{}` when it
  declares none. The harness renders them once per experiment, apart from the system's, and
  hands the chosen values to the environment in `ENV_CONFIG`. No key is fixed by the contract.
- The form named `null_form` in each slot makes no model call. The conformance episode runs it in
  every slot, so the gate costs nothing and needs no model.
- `validate_catalog(data)` checks the schema and the rules the schema cannot say: exactly one form
  in each slot is standard; each slot has a form named `null_form`; no two forms in one slot, no
  two slots, no two variants, no two measurements, and no two params of one form have the same
  name; the example of each param has the declared type; no two views have the same name.

## The view command

A system or an environment may ship views: pages that draw the records of its own container. Each
kind of catalog declares them in `views`, a list of `{name, title, description}` of one shape for
both kinds, `[]` when the image ships none. `name` is a lowercase word, `^[a-z][a-z0-9_-]*$`. For
example:

```json
"views": [
  {"name": "loop", "title": "The loop", "description": "The station that runs now, and its last record."}
]
```

- `<image> view <name>` prints one HTML document on stdout and exits 0, for each declared name.
  It starts no server and calls no model, as `catalog` does.
- The document is self-contained. Its scripts and styles are inline. It loads nothing: no
  script, style, font, or image from a network or from a path.
- A view gets its input only by messages from its parent window, in two kinds:
  - `{"kind": "reset"}`: forget every line.
  - `{"kind": "lines", "lines": [...]}`: more lines. Each string is one stdout line of the
    view's own container, whole, in the order the container wrote it: a system's view gets the
    system container's lines, and an environment's view gets the environment container's lines.
    No view gets the other container's lines.
- The view's picture is a function of the lines it got since the last reset. The view sends
  nothing back.
- The harness fetches each declared view when it builds the image, of either kind, and keeps the
  document with the version. A declared view that prints nothing, or exits non-zero, fails the
  build. The harness understands nothing in the document: it shows it, and it sends it the lines.
  On an arm's run page it shows the environment's views first, then the system's, each kind in
  its catalog's order, and all of them move on one clock.

## The image and the conformance gate

The harness builds every image. A repository is a git repository on the harness's computer; a
version is one commit; the recipe is one `Dockerfile` at the root of the tree, built with no build
argument. The one input the harness adds to the tree is this package, as the named build context
`contracts`, at the version the harness runs: `COPY --from=contracts . /tmp/contracts` and
`pip install /tmp/contracts`. `telos_contracts.judge.build_context()` makes that directory,
installable with `pip`. The harness tags the image `<name>:<commit>` and reads no label. The
standard of a mountable repository, five items and when each is enforced, is
`docs/mountable_repository.md` in the harness.

The gate has three layers, all at the harness's build of a version: *buildable* (the build itself
enforces it), *the catalog* (`judge_catalog(kind, document)`), and *the mount* (`judge_episode(kind,
evidence)`). The harness runs one **conformance episode** with the code that runs an arm of an
experiment: the image under test, the catalog's example configuration (`null_form` in every slot,
the first value of each control), and a counterpart of the other kind in the same namespace, the
contracts' stub unless the build names another; no login file; four probes by `docker exec`
after both containers are ready and before the submission (the owner and mode of
`/etc/system/config.json`; the owner of `/home/agent` in the container under test; the status of
`GET /control/`; the options of the mount at `/workspace` in the environment container); one
submission; the wait for the system's terminal; the stop of the system
container; the grade signal to the environment and the wait for its terminal after it; the stop
of the environment. Each phase must end within 120 s (a build request may raise the bound; the
episode's `grade_limit_s` is its `time_limit_s`), so the example configuration must run on its
own: no credential, no model call, no network the image does not carry. The harness writes
the evidence as one `conformance_evidence` document and hands it to the judge. The version row
keeps the checks with the run they came from.

The two judges are pure functions in `telos_contracts.judge`, with no process and no Docker. Each
returns every check as `(name, passed, detail)`; a check whose input is absent is failed with the
detail `not reached: <why>`, so every list has every name. `telos-contracts judge <kind>
<evidence.json>` is the same judge from the terminal: exit 0 when all passed, 1 otherwise, 2 when
the file does not validate. The package holds two stubs, `telos_contracts.stubs.system` and
`telos_contracts.stubs.environment`, each written through the library; `telos-contracts
stub-checkouts <directory>` writes the repositories `stub-system` and `stub-environment`, each one
commit with a `Dockerfile` at the root that meets the standard, and the harness builds them like any
repository. The stub system makes one `GET /` on the environment before its terminal.
`examples/episode-001/` holds a passing evidence document of each kind; the tests of this package
run the judges over them with no Docker.

### Requirements for a mountable system

Each item names the check that tests it.

0. The repository is a git repository on the harness's computer with a `Dockerfile` at the root
   of its tree that builds with no build argument and installs the contracts from the context
   `contracts`. The build itself enforces this; there is no check name.
1. `<image> catalog` prints one JSON object (`catalog-json`) that validates as a `system_catalog`
   under `validate_catalog` (`catalog-valid`) and is of the system kind (`catalog-kind`).
2. Started with the two variables, the first line of its stdout is `ready` (`system-ready`). The
   counterpart's is too (`environment-ready`).
3. `/etc/system/config.json` is owned by root and read-only: mode 444, 440, or 400 (`config-file`).
   `/home/agent` exists: the home the harness copies the login files into (`agent-home`).
4. `POST /interface/submissions` at `localhost:8090`, with a `submission` and the example
   configuration in `SYSTEM_CONFIG`, replies 201 (`submit-call`) with a `submission_receipt`
   (`receipt-valid`).
5. A `terminal` record from the system appears in its stream (`terminal`); the container did not
   exit before it (`alive`); the arm ended within the time limit, 120 s by default
   (`within-limit`).
6. Every line of the stream validates as a `record`, with the reserved payloads (`records-lines`);
   the `seq` values are 0, 1, 2, ... in order (`records-seq`); every `measurement` name is in the
   catalog (`measurement-declared`); `ready` appears once (`ready-once`); each core measurement is
   written before the first `terminal` (`core-measurements`); the status of the last `terminal`
   is not `failed` (`terminal-status`); no `terminal` has a `score` field (`terminal-no-score`).

### Requirements for a mountable environment

Each item names the check that tests it.

0. As item 0 of a system: a git repository, a `Dockerfile` at the root, no build argument, the
   contracts from the context `contracts`.
1. `<image> catalog` prints one JSON object (`catalog-json`) that validates as an
   `environment_catalog` under `validate_catalog` (`catalog-valid`) and is of the environment kind
   (`catalog-kind`).
2. Started with `ENV_CONFIG` as the first variant, seed 1, the difficulty examples, and the first
   value of each declared control, the first line of its stdout is `ready` (`environment-ready`).
   The counterpart's is too (`system-ready`).
3. The stream holds at least one record of a request for `GET /`, a record whose payload holds
   `"method": "GET"` and `"path": "/"`; the stub system makes that request (`environment-url`).
   `GET /control/` replies 404 from inside the namespace (`no-control`). The mount at
   `/workspace` in the environment container is read-only: the first option of its line in
   `/proc/mounts` is `ro` (`workspace-read-only`). `/home/agent` exists: the home the harness
   copies the login files into (`agent-home`).
4. Every line validates as a `record` (`records-lines`); `seq` in order (`records-seq`); every
   measurement declared (`measurement-declared`); `ready` once (`ready-once`).
5. After the grade signal (`SIGUSR1`), a `terminal` follows: one with a `seq` greater than the
   last terminal's before the signal (`graded`), within `grade_limit_s` (`graded-within-limit`).
   The last `terminal` validates (`terminal-valid`), has a numeric `score` (`terminal-score`),
   and its `detail` is not null (`terminal-detail`).

## Version rule

One version number applies to the full set. Each message has a `contract_version` field, and a
different value fails validation. The two reserved payloads carry none; their envelope does. A
contract change gets a new version. A result with a different contract version is never compared
with an old result.

## Changes to 0.18.0 (B29)

An environment declares views too. The environment catalog gains `views`, required, `[]` valid,
with the same item as the system catalog's: one definition, `system_catalog#/$defs/view`;
`validate_catalog` refuses two environment views of one name. An environment's view gets the
environment container's stdout lines, by the same two messages. One schema change,
`environment_catalog`; the system catalog's view item changes only its description. The example
environment catalog and the example environment evidence carry `"views": []`, and the stub
environment prints it through `catalog`. The judges and the library `Telemetry` are unchanged.
An image built for 0.17.0 is not mountable.

## Changes to 0.17.0 (B28)

A system declares views. The system catalog gains `views`, required, a list of closed objects
`{name, title, description}`, `[]` valid; `validate_catalog` refuses two views of one name. The
image answers `view <name>` with one self-contained HTML document on stdout; the view gets the
system's stdout lines by the messages `reset` and `lines`, and its picture is a function of the
lines. One schema change, `system_catalog`; the environment catalog does not change. The example
system catalog and the example system evidence carry `"views": []`, and the stub system prints
it through `catalog`. The judges and the library `Telemetry` are unchanged. An image built for
0.16.0 is not mountable.

## Changes to 0.16.0

A terminal is a final word. `terminal.status` is `completed`, `truncated`, or `failed`;
`stopped` leaves, a word that named both a loop a bound ended and, in the puzzle, a snapshot of
a puzzle not yet solved. A container writes `terminal` when its work has ended and never before:
the system when its loop ends, as before; the environment on the grade signal and at stop, and
no longer after each graded request. The score an environment holds while the system works is
the measurement `score`, role `progress`, written when it changes. One schema change,
`terminal`. The judges are unchanged. The stub environment writes `stages_completed`
and `score` on the first request of the agent and its first terminal on the grade signal; the
example environment catalog declares `score`; the example environment stream holds the `score`
measurement at seq 4 and the grade at seq 5, and both example evidence documents carry
`terminal_seq_before: null`. The library `Telemetry` is unchanged. An image built for 0.15.0 is
not mountable.

## Changes to 0.15.0

`model.endpoint` is optional; one schema change, `configuration`. The model is reached through
the agent tool that `controls.agent_harness` names; `telos-system-core` and the stub read no
endpoint, so the harness's launch form no longer asks for one and writes none. A system that
calls a model itself may still name where in `endpoint`. The example configuration carries
none. An image built for 0.14.0 is not mountable.

## Changes to 0.14.0 (B26)

One-way telemetry. A container writes its records to stdout and nothing else; the harness reads
the stream with `docker logs --follow`, keeps the lines in the artifact root, and files them under
the run, the stage, the arm, and the writer. Nothing the harness owns enters a container: the
variables `ARM_KEY`, `SYSTEM_COMMIT`, and `TELEMETRY_DIR` leave; the system gets `SYSTEM_CONFIG`
and `ENVIRONMENT_URL`, the environment `ENV_CONFIG`; every startup script starts its process with
`env -i`. `record` loses `key`; `submission` and `submission_receipt` lose `key`; `terminal`'s
`score` is optional and the system's terminal has none. `conformance_evidence.records` holds the
stdout lines. The system's data directory is `/var/lib/system`, copied out after its stop. The rule
of one workspace subdirectory `NNNN` per work order leaves: `/workspace` is one working area for
the inner loop. Every system declares and writes the four core measurements, `CORE_MEASUREMENTS`.
The judge: `records-id` and `receipt-id` leave; `core-measurements` and `terminal-no-score` join
the system kind. `Telemetry()` takes no directory and no key and writes to stdout;
`RECORD_FILE` leaves the library. The stubs read no key and no telemetry directory; the stub
environment's mode `keep-example-key` leaves. The examples carry no key, the system's four core
measurements, and a system terminal with no score. An image built for 0.13.0 is not mountable.

## Changes to 0.13.0 (B24.2)

The environment's own controls; one schema change, `environment_catalog`. The catalog gains
`controls`, required: an object whose keys are the names the environment chooses and whose
values are arrays of `value` (`name`, `description`), at least one each, the first the standard;
`{}` is valid. No key is fixed by the contract, and `validate_catalog` adds no rule: the schema
says all of it. The harness renders each control on the launch form once for the experiment,
apart from the system's controls, which stay per arm and equal across arms, and carries the
chosen values into `ENV_CONFIG` as `controls`, `{"<key>": "<value name>"}`, next to the variant,
the seed, and the difficulty; the system's `SYSTEM_CONFIG` carries nothing of them. The
conformance episode takes the first value of each control, as it takes the first variant and
the difficulty examples. The example environment catalog declares one control, `judge`, with
the one value `stub`, so that the harness renders a real control on the stubs; the stub
environment does nothing with it. The system catalog's three fixed control keys are unchanged.
The stubs, the judges, the library `Telemetry`, and the measurements are unchanged.

## Changes to 0.12.0 (B24.1)

The workspace mount; no message schema changes but `conformance_evidence`. The harness mounts
the system's workspace, one host directory, into the environment container of every arm and of
every conformance episode at `/workspace`, read-only, from the start of the arm, next to the
read-write mount of the same directory in the system container. An environment that grades code
reads the tree there on the grade signal; an environment that does not grade code ignores the
mount. No manifest, catalog, or form field selects it, and there is no copy of the workspace at
any moment. `conformance_evidence.probes` gains a fourth probe, `workspace_mount`, the options
of the mount at `/workspace` in the environment container as `awk '$2=="/workspace"{print $4}'
/proc/mounts` prints them, or null when the probe did not run; `judge_episode` gains the check
`workspace-read-only` on the environment kind, after `no-control`: the probe is not null and its
first comma-separated option is `ro`. The system kind has no such check: the system's mount is
read-write by design. The environment page has the section "The workspace", with the rule that
the environment reads the files as its own user and must not depend on writing them; the system
page says that what the system writes into `/workspace` is what a grader reads. The stubs, the
puzzle's code, the library `Telemetry`, and the measurements are unchanged. Both example
evidence documents carry the fourth probe.

## Changes to 0.11.0 (B24)

The grade phase; no message schema changes but `conformance_evidence`. The end of an arm is two
events: the system's `terminal`, and the environment's `terminal` after the grade signal. When
the system's work has ended, the harness stops the system container and sends the environment's
process `SIGUSR1`; the environment grades what it has and writes one terminal, the grade, even
when nothing changed; the harness waits `grade_limit_s` for it, a bound the experiment sets;
then the harness stops the environment, and the stop terminal stays for a grade cut short. The
score is no longer a side effect of the stop (before, the stop wrote "the final terminal", and a
grader that needed more than Docker's grace would have died ungraded). `conformance_evidence`
gains `grade_limit_s`, `grade` (`requested`, `terminal_seq_before`), and
`arm.graded_within_limit`, all required. For an environment the check `terminal-file` (the last
terminal after the stop) leaves, and `graded` (a terminal with a `seq` greater than
`terminal_seq_before`; not reached when no signal was sent) and `graded-within-limit` come in;
`terminal-valid`, `terminal-score`, and `terminal-detail` read the last terminal as before. The
system checks are unchanged. The stub environment handles `SIGUSR1` by writing its terminal and
going on; its `SIGTERM` handler is as before. The library `Telemetry` is unchanged. The example
environment stream holds the grade terminal, and both example evidence documents carry the new
fields.

## Changes to 0.10.0 (B21.1)

Neutral names, the agent home, and the login copy; no catalog schema changes. The two variables
of the system contract that named the system are `SYSTEM_COMMIT` and `SYSTEM_CONFIG` (they were
`TELOS_COMMIT` and `TELOS_CONFIG`); the configuration file is `/etc/system/config.json` (it was
`/etc/telos/config.json`). `telos_contracts.judge` exports both paths the harness acts on:
`CONFIG_PATH` and the new `AGENT_HOME = "/home/agent"`, the home of the user that runs the agent
tool, fixed by the contract for every image. In an experiment the harness copies the login files
of its computer into that home of both containers before start, one file per login
(`~/.codex/auth.json`, `~/.claude/.credentials.json`), the same for every image; it records the
names, never the content; the conformance episode copies none; there is no API key and no key
variable (it copied `~/.codex/auth.json` into `/home/telos/.codex/`, the system's path, before).
`conformance_evidence.probes` gains a third probe, `agent_home`, the owner of `/home/agent` in the
container under test or null when the directory does not exist, and `judge_episode` gains the
check `agent-home` for both kinds. The stubs read the new names and run as the user `agent`, so
their home is `/home/agent`. The example evidence documents carry the third probe.

## Changes to 0.9.0 (B20.1)

One new schema, `conformance_evidence`; no existing message changes. The contracts stop driving
Docker: `conform.py` is `judge.py`, with two pure judges, `judge_catalog` over a catalog document and
`judge_episode` over the evidence document the harness writes from a conformance episode it runs
with its arm code. The command `conform` leaves; `telos-contracts judge <kind> <evidence.json>`
is the judge from the terminal, exit 2 when the file does not validate. Every check is reported
every time; an absent input is `not reached`. The checks `catalog-command`, `records-file`,
`environment-stub-ready`, `second-submit-call`, and `second-submit-receipt` leave: the harness
never submits twice, and the build reads the catalog. `catalog-kind`, `within-limit`, and
`alive` from the arm's failures are new; `environment-url` reads the environment's records for a
`GET /` the stub system now makes; `no-control` and `config-file` read the two probes. The command
`build-stubs` and the two stub Dockerfiles leave; `telos-contracts stub-checkouts <directory>`
writes `stub-system` and `stub-environment`, each a git repository with one commit of a fixed
author and date, a `Dockerfile` at the root from the context `contracts`, no `ARG`, no `LABEL`.
`build_context()` writes a `pyproject.toml`, so `pip install <directory>` installs the package:
the harness's named build context. Item 0 of each requirements list is the build item; the
episode's bound is 120 s. Two passing example evidence documents in `examples/episode-001/`.
`hatchling` and `pip` join the dev group for the install test.

## Changes to 0.8.0 (B19 step 1)

The end of the system's work is its `terminal` record. The result call,
`GET /interface/submissions/{submission_id}/result`, and its schema `submission_result` leave: the
system container serves one call, the submit, writes its stream, and stays alive until the harness
stops it. The harness reads the stream as it grows and asks the system nothing after the
submission. `conform system` waits on the record file the same way: the checks `result-call`,
`result-valid`, and `ended` leave; `terminal` (the record appears before the timeout) and `alive`
(the container is running when it does) replace them. The system stub serves no `GET`; its mode
`never-end` writes every record but the terminal. The example `result.json` leaves. No other
schema field changed.

## Changes to 0.7.0 (B17 step 1)

Readiness is a record. `ready` is the third reserved event name: the payload is `{}`, written
exactly once, as the first record of the stream, after the listener is bound and before the first
request. The library has `.ready()`; `emit` refuses the name. The `HEALTHCHECK` of both images
and the `/health` route of the environment leave: no image declares a probe, and the environment
records every request it receives. `conform` waits for the record in the mounted telemetry
directory, as the harness does: `system-ready` and `environment-ready` replace `system-starts` and
`environment-starts`; `ready-once` is new; `health-route` and `health-silent` leave. The example
record files start with a `ready` record. No other schema field changed.

## Changes to 0.6.1 (the health route)

`GET /health` is the probe route of an environment: it replies 200 and leaves no record. The
image's `HEALTHCHECK` calls it. Before, the probe called `GET /` and the environment recorded
each probe as a request of the agent, one per second. Two checks of `conform environment`:
`health-route` and `health-silent`. No schema field changed. Only the version number changed
in the schemas.

## Changes to 0.6.0 (B16 step 1)

The envelope: `record`, `measurement`, and `terminal` are new. `trace_event`,
`environment_trace_event`, `outcome`, and `system_report` are removed: `trace.jsonl`,
`outcome.json`, and the report inside the result leave, and the one file `records.jsonl` replaces
them. `submission_result` keeps `state` only. The trace call leaves. Both catalogs declare
`measurements` with a `role`. `ARM_KEY` replaces `ARM_ID` in both variable sets; its value is the
arm key `<run_id>-<arm>`, and the submission `key` equals it. The client library `Telemetry` is
new. `conform` checks the record file, the declared measurements, and the terminal. The stubs
write through the library. The examples hold the two `records.jsonl` files; `report.json` is gone.

## Changes to 0.5.0 (B12 steps 2 and 3)

Step 2: `observation` is removed as a schema and as an embedded trace message. `submission_budget`
leaves `limits`. `submissions_used` leaves the system report. The example `submissions_allowed`
leaves `work_order.constraints`. The outcome keeps `attempts_used` and `incorrect_attempts`. Step
3: `submission` becomes `{task, key}`; `configuration` becomes the schema of the configuration
file, with `start_state` and `limits`; `episode_id` becomes `key` in the messages of Telos and
`arm_id` in the outcome; the environment trace event is new; `conform` launches images with the
variables; the examples gain the two telemetry directories.

## Changes from 0.3.0

Two new schemas: `system_catalog` and `environment_catalog`, with `validate_catalog`. The
catalog command. The outcome has `answer_key`. The fourth start flag `--workspace-dir`. The
conformance test `telos-contracts conform`, with the two stubs in `telos_contracts.stubs`. The
examples are in the wheel, and `examples_dir()` finds them. `configuration_hash` did not change,
and the hash of the example configuration is the same as under 0.3.0.

## Changes from 0.2.0

The telemetry directory: Telos starts with `--telemetry-dir` and writes its trace there. The
trace call is a reader of that file. No schema field changed. Only the version number changed.

## Changes from 0.1.0

`episode_request` and `telos-run` are gone. `submission`, `submission_receipt`, and
`submission_result` are new. `controls` has `reasoning_effort`. The outcome has
`incorrect_attempts` and `elapsed_s`. The start convention for the two servers is new.

## Decisions the agent made

1. Each object is closed: an unknown field fails. Open content is only in `params`, `constraints`,
   `context`, `result`, `evidence`, `payload`, and `detail`.
2. `configuration` has no `contract_version`. Its hash identifies the forms, the parameters, and
   the controls, and thus also the reasoning effort.
3. `model.id` and `configuration.controls.model_id` must be equal. The example test checks this.
4. A time is UTC, RFC 3339, with `Z`. A `seq` starts at 0.
5. The submit call gives a receipt at once, and the loop runs after the reply. The record file is
   the one file a container writes, and the system's terminal in it is the end of the work
   (0.8.0).
6. The example slot names, the form name `null_form`, and the example measurement names are
   examples only. The example score 0.9302 comes from the environment formula with `T` = 120 s
   and `P` = 60 s.
7. The catalog is two schemas, not one. A system and an environment have different shapes, and
   each object is closed. `validate_catalog` tells them apart by the `variants` field (0.4.0).
8. The param and measurement definitions live in `system_catalog` under `$defs`, and
   `environment_catalog` refers to them. So a difficulty param and an environment measurement have
   the shape of the system's by construction (0.4.0, 0.6.0).
9. `validate_catalog` also rejects two slots, two variants, two measurements, or two params of one
   name. A duplicate name would make the launch form or the observer ambiguous (0.4.0, 0.6.0).
10. The environment contract has three variables and the system contract five. The driver of the
    episode passes each set as the contract says (0.5.0).
11. The system judgement checks the terminal status. A system whose null-form run ends with a
    `failed` terminal is not mountable (0.4.0, 0.6.0; the key check left in 0.14.0).
12. The environment judgement reads the terminal from the file. There is no outcome call (0.5.0).
    Since 0.11.0 the terminal it asks for is the one after the grade signal.
13. `--image` of `conform` is one image name. The old `--command` form is gone with the process
    contract (0.5.0).
14. The front port `8090` and the file `/etc/system/config.json` are fixed by the contract, so
    the harness knows where to send the prompt and what to check (0.5.0; the path was renamed
    in 0.10.0).
15. `configuration_hash` hashes `slots` and `controls` only. The model, the start state, and
    the limits are in the file but not in the identity of the forms; a different time limit is
    the same configuration (0.5.0).
16. The stub images run their process as the user `agent`, uid 1000 (`telos` before 0.10.0), so the files it writes in
    the mounted directories belong to the owner of those directories on a host where that user
    is uid 1000. A system image or an environment image chooses its own user (0.5.0).
17. The startup script passes the variables to the process as flags. The process reads no
    variable; the script does (0.5.0).
18. The `record` schema itself refers to the two payload schemas, by `if` and `then` on `event`.
    One validation of a line covers the envelope and the reserved payload. The two payload schemas
    also stand alone, so a payload can be validated on its own (0.6.0).
19. The two payload schemas carry no `contract_version`; the envelope carries it once (0.6.0).
20. `Telemetry` raises `ValueError` for a reserved name through `emit` and
    `jsonschema.ValidationError` for a bad payload, the error the package's `validate` raises.
    It flushes each line, so the line is out of the process when the call returns (0.6.0; stdout
    since 0.14.0).
21. `conform` keys both containers with `ARM_KEY` equal to the submitted key, `conform-001`. The
    second submission uses another key and is checked for its receipt only; the records of the
    arm carry the arm key, not the key of a later prompt (0.6.0).
22. The `records-lines` check also counts: after N requests the file holds at least N records
    (0.6.0).
23. The stub failure modes are named for what they break: `failed-terminal` and, for the
    environment, `keep-example-key` (0.6.0).
24. `work_order` and `work_result` stay as schemas: a system may put them in a payload, and the
    example does. The harness validates no payload against them (0.6.0).
25. The `ready` payload is constrained inside the `record` schema, by `if` and `then` on `event`
    as the two payload schemas are, but with no schema file of its own: an empty object needs
    none, and `SCHEMA_NAMES` stays the list of messages with a shape (0.7.0).
26. `Telemetry.ready()` raises `ValueError` when any record was written before it. The contract
    says `ready` is first and once; a library that let a second call through would hide the
    fault until `conform` or the harness found it (0.7.0).
27. `wait_ready` reads the first complete line of the file and decides on it at once: a first
    record that is not `ready` fails the check without waiting for the timeout. The
    `ready-once` check counts at the end of the stream, after the terminal for a system and
    after the stop for an environment (0.7.0, 0.8.0).
30. The grade is the environment's first terminal with a `seq` greater than the last one before
    the signal, from the `seq` every record carries; there is no marker field in the payload and
    no second event name. A grade that was not requested (the environment was not running after
    the system's phase) leaves `graded` and `graded-within-limit` not reached rather than failed:
    the fault is the exit the arm already recorded (0.11.0).
28. Until 0.8.0 the stub's readiness was its own check, `environment-stub-ready`, not a requirement
    of the image under test; since 0.9.0 the counterpart's `ready` is judged under the same name as
    the kind's own, `environment-ready` or `system-ready` (0.7.0, 0.9.0).
29. The stub modes are `no-ready` (both stubs) and `ready-twice` (the system stub, which writes
    the second record by hand, as a system that writes the shape by hand would) (0.7.0).
30. `conform` read the record file with the same tolerance the harness has while a container
    writes: an incomplete last line is not a record yet, and a line that does not parse is
    skipped in the wait and reported by `records-lines` at the end (0.8.0). Since 0.9.0 the harness
    reads; the judge takes the lines as written and reports a bad line the same way.
31. The judge reports every check every time. A check whose input is absent is failed with
    `not reached: <why>`, never left out, so a reader sees the whole list and a version row holds
    the same names for every build (0.9.0).
32. The evidence document holds no `key` field (0.9.0). Since 0.14.0 no record holds one either;
    `records-id` and `receipt-id` left with it.
33. `environment-url` reads the environment's own records for a request record whose payload holds
    `method` `GET` and `path` `/`. That fixes two payload field names of a request record; an
    environment that records requests under other names does not pass (0.9.0).
34. The stub commit has a fixed author, `Telos contracts <contracts@telos.invalid>`, and a fixed
    date, so its hash is the same on every machine and the harness registers one version of each
    stub everywhere (0.9.0).
35. `telos-contracts judge <kind>` takes the kind from the argument and does not compare it with
    the document's `kind` field: the harness judges the counterpart of an episode with the other
    kind over the same evidence (0.9.0).
36. `score` is optional in `terminal`, not a second schema: the environment always writes it,
    even as null, and the system never does. `terminal-no-score` checks the system's side;
    `terminal-score` the environment's (0.14.0).
37. `core-measurements` counts a measurement only before the system's first terminal, since that
    terminal is the end of the work the harness measures (0.14.0).
38. `Telemetry` reads `sys.stdout` at each write, not at construction, so a test that swaps
    stdout sees the lines (0.14.0).
39. `model.endpoint` is optional: the agent tool that `controls.agent_harness` names reaches the
    model, and only a system that calls a model itself names where (0.15.0).
40. `truncated`, not `stopped`, for work that a bound ended before the goal: the word names the
    bound, and `stopped` had come to mean "not solved yet" in a snapshot the puzzle wrote as a
    terminal while the system worked. A terminal with a status of "in progress" would be a
    contradiction, so the running score is a measurement instead (0.16.0).
41. `score` is a measurement the contract names, not a fourth reserved record: the harness
    stores and draws it as any measurement and reads no score but the grade's (0.16.0).
