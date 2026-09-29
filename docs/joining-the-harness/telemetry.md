# The telemetry

Every record a container writes has the same header. The payload is the repository's own JSON;
the harness stores it as is. Three reserved kinds of record carry everything the harness acts
on: the ready record, the measurement, and the terminal. The drawn page [`measurement-flow.html`](measurement-flow.html) shows the flow: who owns
what, one call becoming one row, one number followed from the catalog to the screen.

## The port: stdout

A container writes its records to its stdout, one JSON object per line, written as the record
happens and flushed at once. Nothing else goes to stdout: logs and diagnostics go to stderr, and
every process the container starts gets its own stdout. The container does not know where the
lines go. Run under the harness, they go to the harness; run anywhere else, they go to a
terminal or a log collector. The container is never told the run, the stage, the arm, or the
commit, and no line carries them.

## The adapter: the harness

The harness reads each container's stdout with `docker logs --follow` from the start of the
container. It appends each whole line, as read, to `telemetry/<writer>/records.jsonl` in the
arm's artifact root, and stores it as one row under the run, the stage, the arm, and the writer.
The stream ends when the container stops; the harness reads it to its end. `<writer>.log` next
to it holds the container's stderr.

## The envelope

One schema, `record`, for every line.

| Field | Meaning |
| --- | --- |
| `contract_version` | The version of the set. |
| `seq` | 0, 1, 2, ... in order, one sequence per container. |
| `time` | UTC, RFC 3339, `Z`. |
| `event` | A name the repository chose. Three names are reserved: `ready`, `measurement`, and `terminal`. |
| `payload` | Open JSON. For the three reserved names, the payload has a fixed shape. |

`seq` is how the harness knows the stream is the container's own work. Any process of the
container's account can read lines from its stdout or add lines to it through
`/proc/<pid>/fd/1`. A line taken leaves a gap in `seq`; a line added repeats one. Either is a
failure of the arm.

## The three reserved records

**A ready record** is a record with `event` `ready` and the payload `{}`, closed. A container
writes it exactly once, after its listener is bound and before it serves its first request, as
the first record of its stream. It says the container can take the prompt. The harness waits
for it, or for the container to exit, or for 30 s. A first record that is not `ready`, or a
second `ready`, is a failure of the arm. The harness reads nothing inside it.

**A measurement** is a record with `event` `measurement` and the payload `{name, value, of}`:
`name` a string the catalog declares, `value` a number, `of` a number or null. `of` is the
total when one exists ("2 of 7"). The harness stores it; it does not know what the name means.

**A terminal** is a record with `event` `terminal` and the payload `{status, completed, score,
detail}`: `status` one of `completed` (the work itself ended it), `truncated` (a bound ended it
before the goal), `failed` (the writer could not do its work); `completed` a boolean or null;
`score` a number or null; `detail` open JSON. A terminal is a final word, written when the work
has ended and never before. A container may write `terminal` more than once; the last one is
its final word. The environment writes one on the grade signal and one at stop, each with a
`score`; a score it holds while the system works is the measurement `score`, role `progress`.
The system writes one when its loop ends, with no `score` field: the score is never the
system's.

## The roles and the core measurements

A catalog declares each measurement with a `role`, one of a short list the contract owns.

| Role | Meaning | How the observer draws it |
| --- | --- | --- |
| `progress` | A count toward a total. | As a strip of steps, when `of` is present. |
| `count` | A running count. | A table of value by `seq`. |
| `cost` | A resource spent, for example tokens. | A table of value by `seq`. |

Adding a role is a contracts change. Adding a name is a change in one repository only.

Every system declares four core measurements with the role `cost` and writes each at least once
before its first terminal: `total_tokens`, `input_tokens`, `output_tokens`, and `elapsed_s`
(seconds from the submission). They are the names that compare across systems.

## The library

`telos_contracts.telemetry.Telemetry`, in this package, because every repository that joins
the harness already depends on it. One instance per container.

```python
from telos_contracts import Telemetry

telemetry = Telemetry()  # writes to stdout
telemetry.ready()  # once, after the bind, before the first request
telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
telemetry.measure("stages_completed", 2, of=7)
telemetry.terminal(
    "completed", completed=True, score=0.93, detail={"answer": "..."}
)  # an environment
telemetry.terminal("completed", detail={"stop_reason": "done"})  # a system
```

Each call returns the record it wrote. The library holds the sequence, stamps the time,
validates each record against `record` and the reserved payload schemas before it writes, and
raises in the repository's process on a bad call, so a fault shows where it is made:
`ValueError` for a reserved name through `emit` or for `ready` after any other record,
`jsonschema.ValidationError` for a bad payload. It writes one line and flushes. One lock; safe
from threads. A repository that writes the shape by hand is still mountable: the judge reads
the lines, not the library.

## What the harness does with each record

| The record | What the harness does |
| --- | --- |
| every record | one line of the host file and one row of `records`: the run, the stage, the arm, the writer, `seq`, `time`, `event`, and the payload as JSON, stored as is |
| the `ready` record | the harness waits for it before it sends the prompt, and logs `ready` for the container in its own log; a first record that is not `ready`, or a second `ready`, is one failure of the arm |
| a `measurement` | also one row of `measurements`: `name`, `value`, `of`, `seq`, `time`; the observer draws it by the role of the catalog of the image that wrote it |
| a `terminal` | also one row of `terminals`: `status`, `completed`, `score`, `detail`; the last terminal of the environment gives the arm its score, which the verdict compares |
| a line that does not validate, a `seq` out of order, a measurement name the catalog does not declare | one failure of the arm; the valid lines are still stored |

The harness reads `status`, `completed`, and `score` and no other field inside any payload.
The host file stays in the artifact root, in git, as the raw record; the rows are the record of
the harness, exported into the artifact root at the end of the run.
