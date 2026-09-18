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
CATALOGS = ROOT / "examples" / "catalogs"
EMBEDDED = ("observation", "work_order", "work_result")


def read_json(name: str) -> dict:
    return json.loads((EPISODE / name).read_text(encoding="utf-8"))


def read_trace() -> list[dict]:
    text = (EPISODE / "trace.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def embedded(name: str) -> list[dict]:
    return [line["output"] for line in read_trace() if line["event"] == name]


def valid_example(name: str) -> dict:
    if name == "submission":
        return read_json("submission.json")
    if name == "submission_receipt":
        return read_json("receipt.json")
    if name == "submission_result":
        return read_json("result.json")
    if name == "configuration":
        return read_json("submission.json")["episode"]["configuration"]
    if name == "trace_event":
        return read_trace()[0]
    if name == "system_report":
        return read_json("report.json")
    if name == "outcome":
        return read_json("outcome.json")
    if name == "system_catalog":
        return json.loads((CATALOGS / "system.json").read_text(encoding="utf-8"))
    if name == "environment_catalog":
        return json.loads((CATALOGS / "environment.json").read_text(encoding="utf-8"))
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
        ("submission.json", "submission"),
        ("receipt.json", "submission_receipt"),
        ("result.json", "submission_result"),
        ("report.json", "system_report"),
        ("outcome.json", "outcome"),
    ],
)
def test_example_file_validates(file_name, schema_name):
    validate(schema_name, read_json(file_name))


def test_example_configuration_validates():
    validate("configuration", read_json("submission.json")["episode"]["configuration"])


def test_example_files_are_the_six_files():
    names = {path.name for path in EPISODE.iterdir()}
    assert names == {
        "submission.json",
        "receipt.json",
        "result.json",
        "trace.jsonl",
        "report.json",
        "outcome.json",
    }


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
    episode = read_json("submission.json")["episode"]
    episode_id = episode["episode_id"]
    receipt = read_json("receipt.json")
    result = read_json("result.json")
    assert receipt["episode_id"] == episode_id
    assert result["episode_id"] == episode_id
    assert result["submission_id"] == receipt["submission_id"]
    assert result["report"] == read_json("report.json")
    assert read_json("report.json")["episode_id"] == episode_id
    assert read_json("outcome.json")["episode_id"] == episode_id
    assert {line["episode_id"] for line in read_trace()} == {episode_id}
    assert episode["model"]["id"] == episode["configuration"]["controls"]["model_id"]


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
    "submission": (_remove(["episode", "limits"]), "required"),
    "submission_receipt": (_put(["submission_id"], ""), "minLength"),
    "submission_result": (_put(["state"], "running"), "oneOf"),
    "configuration": (_remove(["slots", "interpret", "params"]), "required"),
    "observation": (_put(["status"], "200"), "type"),
    "work_order": (_put(["confidence"], 1.5), "maximum"),
    "work_result": (_put(["done_claim"], "yes"), "type"),
    "trace_event": (_put(["loop"], "middle"), "enum"),
    "system_report": (_put(["status"], "scored"), "enum"),
    "outcome": (_put(["report"], {}), "additionalProperties"),
    "system_catalog": (_put(["slots", 4, "forms", 0, "params", 0, "type"], "list"), "enum"),
    "environment_catalog": (_remove(["variants"]), "required"),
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
    data["contract_version"] = "0.1.0"
    with pytest.raises(ValidationError):
        validate("outcome", data)


def test_invalid_configuration_inside_the_submission_fails():
    data = read_json("submission.json")
    del data["episode"]["configuration"]["controls"]["model_id"]
    with pytest.raises(ValidationError):
        validate("submission", data)


def test_a_running_result_has_no_report():
    data = read_json("result.json")
    data["state"] = "running"
    data["report"] = None
    validate("submission_result", data)


def test_outcome_time_can_be_null():
    data = read_json("outcome.json")
    data["elapsed_s"] = None
    validate("outcome", data)


def test_outcome_with_no_answer_key_fails():
    data = read_json("outcome.json")
    del data["answer_key"]
    with pytest.raises(ValidationError) as error:
        validate("outcome", data)
    assert error.value.validator == "required"


def test_outcome_answer_key_is_open_content():
    for value in (None, "lantern", 3, ["a", "b"], {"stage": 1}):
        data = read_json("outcome.json")
        data["answer_key"] = value
        validate("outcome", data)


def test_configuration_hash_ignores_the_key_sequence():
    first = {
        "slots": {"a": {"form": "x", "params": {"p": 1, "q": 2}}, "b": {"form": "y", "params": {}}},
        "controls": {"agent_harness": "h", "model_id": "m", "reasoning_effort": "r"},
    }
    second = {
        "controls": {"reasoning_effort": "r", "model_id": "m", "agent_harness": "h"},
        "slots": {"b": {"params": {}, "form": "y"}, "a": {"params": {"q": 2, "p": 1}, "form": "x"}},
    }
    assert list(first) != list(second)
    assert configuration_hash(first) == configuration_hash(second)
    assert len(configuration_hash(first)) == 64


def test_configuration_hash_changes_with_the_content():
    first = read_json("submission.json")["episode"]["configuration"]
    second = copy.deepcopy(first)
    second["slots"]["selection"]["params"]["token_budget"] = 1000
    assert configuration_hash(first) != configuration_hash(second)


def test_example_configuration_hash_is_its_value_under_0_3_0():
    # The hash has no version in it. A version bump must not change it.
    expected = "b58a42ce9b509ea57d7c071d3b34066e029d8053c89d476e72c4029ddb80c032"
    configuration = read_json("submission.json")["episode"]["configuration"]
    assert configuration_hash(configuration) == expected


def test_configuration_hash_is_the_sha256_of_the_canonical_json():
    # The value comes from: printf '{"a":"é","b":1}' | sha256sum
    expected = "aa58fba8483623bed37c1b02edfccbdd9a53123837c20bfa4cb4049993a2872e"
    assert configuration_hash({"b": 1, "a": "é"}) == expected
