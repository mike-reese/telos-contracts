# Telos contracts — version 0.1.0

The files in `schemas/` (JSON Schema, draft 2020-12) are the one source of truth. This page is a
summary. `examples/episode-001/` shows one full episode. Python: `load_schema(name)`,
`validate(name, data)`, `configuration_hash(configuration)` in the package `telos_contracts`.

| Schema | From → to | Where it is |
| --- | --- | --- |
| `episode_request` | harness → Telos | `request.json` |
| `configuration` | a part of the request | `request.configuration`. The harness hashes it. |
| `observation` | environment → Telos | Telos makes it from one HTTP reply. Trace `output`. |
| `work_order` | Telos → agent | Trace `output`. |
| `work_result` | agent → Telos | Trace `output`. |
| `trace_event` | Telos → harness | One line of `trace.jsonl`. |
| `system_report` | Telos → harness | `report.json`. It is a report, not a score. |
| `outcome` | environment → harness | `outcome.json`. Telos never sees it. |

## Entry point

- The harness starts Telos as a process: `telos-run --request <request.json> --out <directory>`.
- Telos writes `trace.jsonl` and `report.json` into that directory.
- Exit code 0: the episode ended in a controlled way. Any other code is a crash.
- The harness gets `outcome.json` from the environment, not from Telos.
- The harness controls the environment with two calls. Telos must not call `/control`.
  1. Start: `POST /control/episodes` with the body
     `{"contract_version", "episode_id", "seed", "variant", "difficulty"}`.
     Reply 201: `{"episode_id", "environment_url"}`. The URL goes into the episode request.
  2. Outcome: `GET /control/episodes/{episode_id}/outcome`. Reply 200: the `outcome` message.

## Version rule

One version number applies to the full set. Each message has a `contract_version` field, and a
different value fails validation. A contract change gets a new version. A result with a different
contract version is never compared with an old result.

## Decisions the agent made

1. Each object is closed: an unknown field fails. Each listed field is necessary. Open content is
   only in `params`, `constraints`, `context`, `result`, `evidence`, `input`, and `output`.
2. `configuration` has no `contract_version`, because it is a part of the request. Its hash
   identifies only the forms, the parameters, and the controls.
3. The model ID is in `model.id` and in `configuration.controls.model_id`, as the brief lists
   them. The two must be equal. The schema cannot check this. The example test does.
4. A time is UTC, RFC 3339, with `Z`. A pattern checks it, because `jsonschema` does not check
   formats without more dependencies.
5. `caused_by` is the HTTP request: `{method, url, body}`. The `body` can be null.
6. A `seq` starts at 0 and increases by 1. Observations and trace lines count separately.
7. When `event` is `observation`, `work_order`, or `work_result`, the `output` is that message.
   The harness can check this rule with no knowledge of Telos.
8. Trace `form`: `fixed` for a part that is not measured (retain, result gate, act and observe).
   The work slot uses the agent harness name. `decided_by` is null when code made the output.
9. `constraints` is an open object. `done_claim` is true or false. `constraints_broken` is a list
   of constraint IDs. `difficulty` is an open object. `model_usage` is input and output tokens.
10. The example slot names and the form name `null_form` are examples only. `SLOTS.md` has no
    null form for "decide the next work", so the example uses `model`. Fixed parts are not in
    the configuration.
11. The start call also sends `episode_id`, because the outcome must contain the same ID.
12. An installed wheel holds a copy of `schemas/`. A source checkout reads `schemas/` directly.
    `uv.lock` is committed. Development tools are a `uv` dependency group.
