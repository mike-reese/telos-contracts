"""The Telos contracts: JSON Schema files and three functions."""

from __future__ import annotations

import hashlib
import json
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

__all__ = [
    "CONTRACT_VERSION",
    "SCHEMA_NAMES",
    "configuration_hash",
    "load_schema",
    "validate",
]

CONTRACT_VERSION = "0.3.0"

SCHEMA_NAMES = (
    "submission",
    "submission_receipt",
    "submission_result",
    "configuration",
    "observation",
    "work_order",
    "work_result",
    "trace_event",
    "system_report",
    "outcome",
)


def _schema_dir() -> Path:
    # An installed wheel holds a copy of the schemas. A source checkout uses `schemas/`.
    packaged = Path(__file__).parent / "schemas"
    if packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[2] / "schemas"


def load_schema(name: str) -> dict[str, Any]:
    """Return the JSON Schema with this name as a new dictionary."""
    if name not in SCHEMA_NAMES:
        raise ValueError(f"unknown schema {name!r}; the schemas are {', '.join(SCHEMA_NAMES)}")
    path = _schema_dir() / f"{name}.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


@cache
def _registry() -> Registry:
    schemas = [load_schema(name) for name in SCHEMA_NAMES]
    return Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas
    )


def validate(name: str, data: Any) -> None:
    """Raise `jsonschema.ValidationError` when the data does not agree with the schema."""
    validator = Draft202012Validator(load_schema(name), registry=_registry())
    validator.validate(data)


def configuration_hash(configuration: dict[str, Any]) -> str:
    """Return the SHA-256 of the canonical JSON: sorted keys, no spaces, UTF-8."""
    canonical = json.dumps(
        configuration,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
