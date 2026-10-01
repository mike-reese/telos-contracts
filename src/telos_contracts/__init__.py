"""The Telos contracts: JSON Schema files and a few functions."""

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
    "CORE_MEASUREMENTS",
    "SCHEMA_NAMES",
    "CatalogError",
    "Telemetry",
    "configuration_hash",
    "examples_dir",
    "load_schema",
    "measurement_names",
    "validate",
    "validate_catalog",
]

CONTRACT_VERSION = "0.18.0"

# The measurements every system declares, with the role `cost`, and writes at least once before
# its first terminal. A system names any others it likes; these four compare across systems.
CORE_MEASUREMENTS = ("total_tokens", "input_tokens", "output_tokens", "elapsed_s")

SCHEMA_NAMES = (
    "submission",
    "submission_receipt",
    "configuration",
    "work_order",
    "work_result",
    "record",
    "measurement",
    "terminal",
    "system_catalog",
    "environment_catalog",
    "conformance_evidence",
)

# The Python type of each param type. A bool is not an integer here.
PARAM_TYPES = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
}


def _package_or_source(name: str) -> Path:
    # An installed wheel holds a copy of the directory. A source checkout uses the root.
    packaged = Path(__file__).parent / name
    if packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[2] / name


def _schema_dir() -> Path:
    return _package_or_source("schemas")


def examples_dir() -> Path:
    """Return the directory with `episode-001/` and `catalogs/`."""
    return _package_or_source("examples")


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


class CatalogError(ValueError):
    """A catalog breaks a rule that the schema cannot say."""


def _example_has_the_type(param: dict[str, Any], where: str) -> None:
    example = param["example"]
    if isinstance(example, bool) and param["type"] != "boolean":
        raise CatalogError(f"{where}: the example of {param['name']!r} is not {param['type']}")
    if not isinstance(example, PARAM_TYPES[param["type"]]):
        raise CatalogError(f"{where}: the example of {param['name']!r} is not {param['type']}")


def _no_duplicate(names: list[str], what: str, where: str) -> None:
    seen = set()
    for name in names:
        if name in seen:
            raise CatalogError(f"{where}: two {what} have the name {name!r}")
        seen.add(name)


def validate_catalog(data: Any) -> str:
    """Validate a catalog against its schema and the rules the schema cannot say.

    Return `system_catalog` or `environment_catalog`. Raise `jsonschema.ValidationError`
    when the schema fails. Raise `CatalogError` when a rule fails.
    """
    if isinstance(data, dict) and "variants" in data:
        validate("environment_catalog", data)
        _no_duplicate([v["name"] for v in data["variants"]], "variants", "variants")
        _no_duplicate([p["name"] for p in data["difficulty"]], "difficulty params", "difficulty")
        for param in data["difficulty"]:
            _example_has_the_type(param, "difficulty")
        _no_duplicate(measurement_names(data), "measurements", "measurements")
        _no_duplicate([view["name"] for view in data["views"]], "views", "views")
        return "environment_catalog"
    validate("system_catalog", data)
    _no_duplicate(measurement_names(data), "measurements", "measurements")
    roles = {m["name"]: m["role"] for m in data["measurements"]}
    for name in CORE_MEASUREMENTS:
        if roles.get(name) != "cost":
            raise CatalogError(
                f"measurements: the core measurement {name!r} is not declared with the role cost"
            )
    _no_duplicate([view["name"] for view in data["views"]], "views", "views")
    _no_duplicate([slot["name"] for slot in data["slots"]], "slots", "slots")
    for slot in data["slots"]:
        where = f"slot {slot['name']!r}"
        forms = slot["forms"]
        _no_duplicate([form["name"] for form in forms], "forms", where)
        if "null_form" not in {form["name"] for form in forms}:
            raise CatalogError(f"{where}: no form is named 'null_form'")
        standard = [form["name"] for form in forms if form["standard"]]
        if len(standard) != 1:
            raise CatalogError(f"{where}: {len(standard)} standard forms, not 1")
        for form in forms:
            _no_duplicate(
                [p["name"] for p in form["params"]], "params", f"{where} {form['name']!r}"
            )
            for param in form["params"]:
                _example_has_the_type(param, f"{where} form {form['name']!r}")
    return "system_catalog"


def measurement_names(catalog: dict[str, Any]) -> list[str]:
    """Return the names of the measurements a catalog declares, in order."""
    return [measurement["name"] for measurement in catalog["measurements"]]


def configuration_hash(configuration: dict[str, Any]) -> str:
    """Return the SHA-256 of the canonical JSON of `slots` and `controls`: sorted keys, no spaces.

    The hash identifies the forms, the params, and the controls. The model, the start state,
    and the limits of the configuration file are not in it. A configuration with only `slots`
    and `controls` hashes as under 0.3.0.
    """
    identity = {
        name: configuration[name] for name in ("slots", "controls") if name in configuration
    }
    canonical = json.dumps(
        identity,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


from telos_contracts.telemetry import Telemetry  # noqa: E402  (the library needs `validate`)
