from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from telos_contracts import (
    CONTRACT_VERSION,
    SCHEMA_NAMES,
    configuration_hash,
    load_schema,
    validate,
)

ROOT = Path(__file__).resolve().parents[1]
EPISODE = ROOT / "examples" / "episode-001"
EMBEDDED = ("observation", "work_order", "work_result")


def read_json(name: str) -> dict:
    return json.loads((EPISODE / name).read_text(encoding="utf-8"))


def read_trace() -> list[dict]:
    text = (EPISODE / "trace.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def embedded(name: str) -> list[dict]:
    return [line["output"] for line in read_trace() if line["event"] == name]


def valid_example(name: str) -> dict:
    if name == "episode_request":
        return read_json("request.json")
    if name == "configuration":
        return read_json("request.json")["configuration"]
    if name == "trace_event":
        return read_trace()[0]
    if name == "system_report":
        return read_json("report.json")
    if name == "outcome":
        return read_json("outcome.json")
    return embedded(name)[0]


def test_schema_files_agree_with_the_schema_names():
    files = {path.name for path in (ROOT / "schemas").iterdir()}
    assert files == {f"{name}.schema.json" for name in SCHEMA_NAMES}


@pytest.mark.parametrize("name", SCHEMA_NAMES)
def test_schema_is_a_valid_json_schema(name):
    schema = load_schema(name)
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


@pytest.mark.parametrize("name", [n for n in SCHEMA_NAMES if n != "configuration"])
def test_each_message_has_the_contract_version(name):
    assert load_schema(name)["properties"]["contract_version"] == {"const": CONTRACT_VERSION}


def test_unknown_schema_name_is_an_error():
    with pytest.raises(ValueError):
        load_schema("score")


@pytest.mark.parametrize(
    ("file_name", "schema_name"),
    [
        ("request.json", "episode_request"),
        ("report.json", "system_report"),
        ("outcome.json", "outcome"),
    ],
)
def test_example_file_validates(file_name, schema_name):
    validate(schema_name, read_json(file_name))


def test_example_configuration_validates():
    validate("configuration", read_json("request.json")["configuration"])


def test_example_files_are_the_four_files():
    names = {path.name for path in EPISODE.iterdir()}
    assert names == {"request.json", "trace.jsonl", "report.json", "outcome.json"}


def test_each_trace_line_validates():
    trace = read_trace()
    for line in trace:
        validate("trace_event", line)
    assert [line["seq"] for line in trace] == list(range(len(trace)))


@pytest.mark.parametrize("name", EMBEDDED)
def test_each_message_inside_the_trace_validates(name):
    messages = embedded(name)
    assert messages, f"the trace has no {name}"
    for message in messages:
        validate(name, message)


def test_example_episode_has_one_identity():
    request = read_json("request.json")
    episode_id = request["episode_id"]
    assert read_json("report.json")["episode_id"] == episode_id
    assert read_json("outcome.json")["episode_id"] == episode_id
    assert {line["episode_id"] for line in read_trace()} == {episode_id}
    assert request["model"]["id"] == request["configuration"]["controls"]["model_id"]


def _remove(path: list):
    def change(data):
        for key in path[:-1]:
            data = data[key]
        del data[path[-1]]

    return change


def _put(path: list, value):
    def change(data):
        for key in path[:-1]:
            data = data[key]
        data[path[-1]] = value

    return change


# One invalid example for each schema: (the change, the keyword that must fail).
INVALID = {
    "episode_request": (_remove(["limits"]), "required"),
    "configuration": (_remove(["slots", "interpret", "params"]), "required"),
    "observation": (_put(["status"], "200"), "type"),
    "work_order": (_put(["confidence"], 1.5), "maximum"),
    "work_result": (_put(["done_claim"], "yes"), "type"),
    "trace_event": (_put(["loop"], "middle"), "enum"),
    "system_report": (_put(["status"], "scored"), "enum"),
    "outcome": (_put(["report"], {}), "additionalProperties"),
}


def test_there_is_one_invalid_example_for_each_schema():
    assert set(INVALID) == set(SCHEMA_NAMES)


@pytest.mark.parametrize("name", SCHEMA_NAMES)
def test_invalid_example_fails(name):
    change, keyword = INVALID[name]
    data = copy.deepcopy(valid_example(name))
    validate(name, data)
    change(data)
    with pytest.raises(ValidationError) as error:
        validate(name, data)
    assert error.value.validator == keyword


def test_different_contract_version_fails():
    data = read_json("outcome.json")
    data["contract_version"] = "0.2.0"
    with pytest.raises(ValidationError):
        validate("outcome", data)


def test_invalid_configuration_inside_the_request_fails():
    data = read_json("request.json")
    del data["configuration"]["controls"]["model_id"]
    with pytest.raises(ValidationError):
        validate("episode_request", data)


def test_configuration_hash_ignores_the_key_sequence():
    first = {
        "slots": {"a": {"form": "x", "params": {"p": 1, "q": 2}}, "b": {"form": "y", "params": {}}},
        "controls": {"agent_harness": "h", "model_id": "m"},
    }
    second = {
        "controls": {"model_id": "m", "agent_harness": "h"},
        "slots": {"b": {"params": {}, "form": "y"}, "a": {"params": {"q": 2, "p": 1}, "form": "x"}},
    }
    assert list(first) != list(second)
    assert configuration_hash(first) == configuration_hash(second)
    assert len(configuration_hash(first)) == 64


def test_configuration_hash_changes_with_the_content():
    first = read_json("request.json")["configuration"]
    second = copy.deepcopy(first)
    second["slots"]["selection"]["params"]["token_budget"] = 1000
    assert configuration_hash(first) != configuration_hash(second)


def test_configuration_hash_is_the_sha256_of_the_canonical_json():
    # The value comes from: printf '{"a":"é","b":1}' | sha256sum
    expected = "aa58fba8483623bed37c1b02edfccbdd9a53123837c20bfa4cb4049993a2872e"
    assert configuration_hash({"b": 1, "a": "é"}) == expected
