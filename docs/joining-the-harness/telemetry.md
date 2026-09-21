# The telemetry

Every record a container writes has the same header. The payload is the repository's own JSON;
the harness stores it as is. Three reserved kinds of record carry everything the harness acts
on: the ready record, the measurement, and the terminal. The drawn page [`measurement-flow.html`](measurement-flow.html) shows the flow: who owns
what, one call becoming one row, one number followed from the catalog to the screen.

## The envelope

One schema, `record`, for every line of `<TELEMETRY_DIR>/records.jsonl`: one JSON object per
line, appended as the record happens, flushed at once.

| Field | Meaning |
| --- | --- |
| `contract_version` | The version of the set. |
| `key` | The arm key the harness handed in, from the variable `ARM_KEY`. |
| `seq` | 0, 1, 2, ... in order, one sequence per container. |
| `time` | UTC, RFC 3339, `Z`. |
| `event` | A name the repository chose. Three names are reserved: `ready`, `measurement`, and `terminal`. |
| `payload` | Open JSON. For the three reserved names, the payload has a fixed shape. |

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
detail}`: `status` one of `completed`, `stopped`, `failed`; `completed` a boolean or null;
`score` a number or null; `detail` open JSON. A container may write `terminal` more than once;
the last one is its final word. The environment writes one on the grade signal, one after each
graded request if it grades as it goes, and one at stop. The system writes one when its loop
ends, with `score` null.

## The roles

A catalog declares each measurement with a `role`, one of a short list the contract owns.

| Role | Meaning | How the observer draws it |
| --- | --- | --- |
| `progress` | A count toward a total. | As a strip of steps, when `of` is present. |
| `count` | A running count. | A table of value by `seq`. |
| `cost` | A resource spent, for example tokens. | A table of value by `seq`. |

Adding a role is a contracts change. Adding a name is a change in one repository only.

## The library

`telos_contracts.telemetry.Telemetry`, in this package, because every repository that joins
the harness already depends on it. One instance per container.

```python
from telos_contracts import Telemetry

telemetry = Telemetry(telemetry_dir, key)            # the directory and ARM_KEY
telemetry.ready()                                    # once, after the bind, before the first request
telemetry.emit("request", {"method": "GET", "path": "/", "status": 200})
telemetry.measure("stages_completed", 2, of=7)
telemetry.terminal("completed", completed=True, score=0.93, detail={"answer": "..."})
```

Each call returns the record it wrote. The library holds the sequence, stamps the time,
validates each record against `record` and the reserved payload schemas before it writes, and
raises in the repository's process on a bad call, so a fault shows where it is made:
`ValueError` for a reserved name through `emit` or for `ready` after any other record,
`jsonschema.ValidationError` for a bad payload. It appends one line and flushes. One lock; safe from threads. A repository that
writes the shape by hand is still mountable: the judge reads the file, not the library.

## What the harness does with each record

| The record | What the harness does |
| --- | --- |
| every record | one row of `records`: the run, the arm, the writer, `seq`, `time`, `event`, and the payload as JSON, stored as is |
| the `ready` record | the harness waits for it before it sends the prompt, and logs `ready` for the container in its own log; a first record that is not `ready`, or a second `ready`, is one failure of the arm |
| a `measurement` | also one row of `measurements`: `name`, `value`, `of`, `seq`, `time`; the observer draws it by the role of the catalog of the image that wrote it |
| a `terminal` | also one row of `terminals`: `status`, `completed`, `score`, `detail`; the last terminal of the environment gives the arm its score, which the verdict compares |
| a line that does not validate, a `seq` out of order, a `key` that is not the arm key, a measurement name the catalog does not declare | one failure of the arm; the valid lines are still stored |

The harness reads `status`, `completed`, and `score` and no other field inside any payload.
The file stays in the artifact root, in git, as the raw record; the rows are the record of the
harness, exported into the artifact root at the end of the run.
