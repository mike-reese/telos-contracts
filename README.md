# Telos contracts

`telos-contracts` defines the JSON Schema (draft 2020-12) message contracts and Python SDK for Telos agent runtimes, test environments, and evaluation harnesses. The current contract version is `0.18.0`.

## Schemas

The `schemas/` directory contains 11 JSON Schema 2020-12 files. Every object is closed unless the schema explicitly leaves a field open, such as `payload`, `detail`, or `params`.

| Schema | File | Direction | Purpose |
| --- | --- | --- | --- |
| `submission` | `schemas/submission.schema.json` | Harness to system | Body of `POST /interface/submissions` carrying `task` |
| `submission_receipt` | `schemas/submission_receipt.schema.json` | System to harness | HTTP 201 reply carrying `submission_id` |
| `configuration` | `schemas/configuration.schema.json` | Harness to system | Configuration written to `/etc/system/config.json` with `slots`, `controls`, `model`, `start_state`, and `limits` |
| `work_order` | `schemas/work_order.schema.json` | System to agent | Typed envelope sent from a system to its inner-loop agent |
| `work_result` | `schemas/work_result.schema.json` | Agent to system | Typed envelope returned by an inner-loop agent |
| `record` | `schemas/record.schema.json` | Container to harness | Single stdout JSONL record envelope with `contract_version`, `seq`, `time`, `event`, and `payload` |
| `measurement` | `schemas/measurement.schema.json` | Container to harness | Reserved payload for `event == "measurement"` (`name`, `value`, `of`) |
| `terminal` | `schemas/terminal.schema.json` | Container to harness | Reserved payload for `event == "terminal"` (`status`, `completed`, optional `score`, `detail`) |
| `system_catalog` | `schemas/system_catalog.schema.json` | System to harness | Output of `<image> catalog` declaring slots, forms, params, controls, measurements, and views |
| `environment_catalog` | `schemas/environment_catalog.schema.json` | Environment to harness | Output of `<image> catalog` declaring variants, difficulty params, controls, measurements, and views |
| `conformance_evidence` | `schemas/conformance_evidence.schema.json` | Harness to judge | Full output of one conformance episode judged by `judge_episode` |

Verify the schema count from the repository root with this command:

```bash
ls -1 schemas/*.schema.json | wc -l
```

## Python SDK

The `telos_contracts` package requires Python 3.11 or newer and depends only on `jsonschema`.

- `telos_contracts` exposes `CONTRACT_VERSION`, `CORE_MEASUREMENTS`, `SCHEMA_NAMES`, `CatalogError`, `load_schema(name)`, `validate(name, data)`, `validate_catalog(data)`, `measurement_names(catalog)`, `configuration_hash(configuration)`, `examples_dir()`, and `Telemetry`.
- `telos_contracts.telemetry` provides the thread-safe `Telemetry` stdout writer with `ready()`, `emit(event, payload)`, `measure(name, value, of=None)`, and `terminal(status, completed=None, score=..., detail=None)`. Every call validates the record against `record` and reserved payload schemas before writing and flushing one JSON line.
- `telos_contracts.judge` provides pure conformance checks with `judge_catalog(kind, document)`, `judge_episode(kind, evidence)`, and `report(kind, checks)`. It also provides `example_configuration(catalog)`, `build_context()`, and `write_stub_checkouts(directory)`.
- `telos_contracts.stubs` provides reference `system` and `environment` stubs and their checkout `Dockerfile` template for conformance testing.
- `telos_contracts.cli` implements the `telos-contracts` command.

## Quickstart

Install the package in an existing Python environment:

```bash
pip install .
```

Or create a development environment with `uv`:

```bash
uv sync --group dev
```

Validate a catalog and a record in Python:

```python
import json
from telos_contracts import examples_dir, validate, validate_catalog

catalog = json.loads((examples_dir() / "catalogs" / "system.json").read_text(encoding="utf-8"))
kind = validate_catalog(catalog)
assert kind == "system_catalog"

first_line = (
    examples_dir() / "episode-001" / "telemetry" / "system" / "records.jsonl"
).read_text(encoding="utf-8").splitlines()[0]
validate("record", json.loads(first_line))
```

Emit validated telemetry records to stdout from a container process:

```python
from telos_contracts import Telemetry

telemetry = Telemetry()
telemetry.ready()
telemetry.measure("total_tokens", 1019)
telemetry.terminal("completed", completed=True, detail={"stop_reason": "done"})
```

Judge an example conformance evidence document from the CLI:

```bash
uv run telos-contracts judge system examples/episode-001/conformance.evidence.system.json
uv run telos-contracts judge environment examples/episode-001/conformance.evidence.environment.json
```

`telos-contracts judge` exits `0` when all checks pass, `1` when any check fails, and `2` when the evidence file fails schema validation.

Generate standalone stub repositories for conformance builds:

```bash
uv run telos-contracts stub-checkouts /tmp/telos-stubs
```

## Development

Run the test suite and linter locally:

```bash
uv run pytest
uv run ruff check .
```

The test suite covers all 11 schemas, catalog validation rules, `Telemetry` serialization, pure conformance judges, stub checkouts, and isolated build-context installation without Docker.

## Documentation

- [CONTRACTS.md](CONTRACTS.md) specifies the message protocol, record envelope, core measurements, conformance requirements, and version history.
- [docs/joining-the-harness/README.md](docs/joining-the-harness/README.md) explains how to package a system image or test environment image that passes the conformance gate.

## License

MIT. See [LICENSE](LICENSE).
