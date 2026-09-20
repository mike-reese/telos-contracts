# The conformance test

`telos-contracts conform` is the test that an image can be mounted by the harness. It runs from
this package, calls no model, and needs no credential. It launches the image with the variables
of its contract, as the harness does, runs the checks, and removes the container. Exit code 0
means each check passed. Exit code 1 means the image is not mountable, with one line for each
check that failed.

## Build and run

Docker must run on the machine. Install the package, for example with `uv sync`. Then:

```
uv run telos-contracts build-stubs
uv run telos-contracts conform system --image <image> [--environment-image <image>] [--timeout <s>]
uv run telos-contracts conform environment --image <image>
```

`build-stubs` builds the two stub images of this package, `telos-contracts-stub-system:<version>`
and `telos-contracts-stub-environment:<version>`. `conform system` runs the system in a network
of its own with the environment stub in its namespace, as one arm; `--environment-image` names
another environment. `--timeout` is the seconds to wait for `ended` (the default is 60).
`conform environment` reaches the environment from a probe container in its namespace,
`python:3.12-slim`, pulled once. `uv run pytest` in this package runs `conform` against the two
stubs; that is the self-test of the test.

## What each check means

The checks run in this order and stop at the first failure.

### `conform system`

| Check | Meaning |
| --- | --- |
| `catalog-command`, `catalog-json`, `catalog-valid` | `docker run <image> catalog` exits 0, prints one JSON document, and it validates as a `system_catalog` under `validate_catalog`. |
| `environment-stub-starts` | The stub of the test itself started. Not a requirement of the image. |
| `system-starts` | The image starts with the five variables and its healthcheck passes within 30 s. |
| `config-file` | `/etc/telos/config.json` exists, owned by root, read-only. |
| `submit-call`, `receipt-valid`, `receipt-id` | The submit call with the example configuration (`null_form` in every slot, the standard controls) replies 201 with a `submission_receipt` for the submitted key, which is `ARM_KEY`. |
| `result-call`, `result-valid` | Each result call replies 200 with a `submission_result`. |
| `alive`, `ended` | The container stays alive until the result is `ended`, and it is `ended` before the timeout. |
| `records-file`, `records-lines`, `records-seq`, `records-id` | `records.jsonl` exists after `ended`; every line validates as a `record` with its reserved payload; `seq` is 0, 1, 2, ... in order; every `key` is the submitted key. |
| `measurement-declared` | Every `measurement` name is in the catalog. |
| `terminal-status` | The last `terminal` exists and its status is not `failed`. |
| `second-submit-call`, `second-submit-receipt` | A second submission replies 201 with a valid receipt. |

### `conform environment`

| Check | Meaning |
| --- | --- |
| `catalog-command`, `catalog-json`, `catalog-valid` | As above, for an `environment_catalog`. |
| `environment-starts` | The image starts with the three variables, `ENV_CONFIG` as the first variant, seed 1, and the difficulty examples; the healthcheck passes within 30 s. |
| `environment-url`, `no-control` | `GET /` on port 8000 replies 200; `GET /control/` replies 404. |
| `records-file`, `records-lines`, `records-seq`, `records-id`, `measurement-declared` | After those requests, `records.jsonl` exists and holds at least one record per request, each valid, `seq` in order, each with the arm key, every measurement declared. |
| `health-route`, `health-silent` | `GET /health` replies 200 and leaves no record: the count of records is the same before and after the call. |
| `terminal-file`, `terminal-valid`, `terminal-score`, `terminal-detail` | After `docker stop`, the last `terminal` exists, validates, has a numeric `score`, and its `detail` is not null. |

## How to read a failure

```
conform system: FAIL records-lines: line 3 does not validate: 'time' is a required property
```

One line per failed check: the kind, the check name, and the detail. The checks after the
failed one did not run. Fix the image at the check named, rebuild, and run `conform` again.
The container and the network are removed after each run, also after a failure; `docker ps -a`
shows none of them. A failure named `docker` means a docker command itself failed; the detail
is its message. A failure in `catalog-command` for an image that exists means the catalog
command exited non-zero: its stderr is in the detail.
