from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from telos_contracts import (
    CONTRACT_VERSION,
    CORE_MEASUREMENTS,
    SCHEMA_NAMES,
    configuration_hash,
    load_schema,
    measurement_names,
    validate,
)

ROOT = Path(__file__).resolve().parents[1]
EPISODE = ROOT / "examples" / "episode-001"
CATALOGS = ROOT / "examples" / "catalogs"
WRITERS = ("system", "environment")
EMBEDDED = ("work_order", "work_result")


def read_json(name: str) -> dict:
    return json.loads((EPISODE / name).read_text(encoding="utf-8"))


def read_catalog(name: str) -> dict:
    return json.loads((CATALOGS / f"{name}.json").read_text(encoding="utf-8"))


def read_records(writer: str) -> list[dict]:
    text = (EPISODE / "telemetry" / writer / "records.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def payloads(writer: str, event: str) -> list[dict]:
    return [record["payload"] for record in read_records(writer) if record["event"] == event]


def valid_example(name: str) -> dict:
    if name == "submission":
        return read_json("submission.json")
    if name == "submission_receipt":
        return read_json("receipt.json")
    if name == "configuration":
        return read_json("configuration.json")
    if name == "record":
        return read_records("system")[0]
    if name == "measurement":
        return payloads("environment", "measurement")[0]
    if name == "terminal":
        return payloads("environment", "terminal")[0]
    if name == "system_catalog":
        return read_catalog("system")
    if name == "environment_catalog":
        return read_catalog("environment")
    if name == "conformance_evidence":
        return read_json("conformance.evidence.system.json")
    return [p["output"] for p in payloads("system", name)][0]


def test_schema_files_agree_with_the_schema_names():
    files = {path.name for path in (ROOT / "schemas").iterdir()}
    assert files == {f"{name}.schema.json" for name in SCHEMA_NAMES}


@pytest.mark.parametrize("name", SCHEMA_NAMES)
def test_schema_is_a_valid_json_schema(name):
    schema = load_schema(name)
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


@pytest.mark.parametrize(
    "name",
    [n for n in SCHEMA_NAMES if n not in ("configuration", "measurement", "terminal")],
)
def test_each_message_has_the_contract_version(name):
    assert load_schema(name)["properties"]["contract_version"] == {"const": CONTRACT_VERSION}


def test_the_two_payload_schemas_have_no_contract_version():
    # The envelope carries the version once. A payload does not repeat it.
    for name in ("measurement", "terminal"):
        assert "contract_version" not in load_schema(name)["properties"]


def test_unknown_schema_name_is_an_error():
    with pytest.raises(ValueError):
        load_schema("score")


@pytest.mark.parametrize(
    ("file_name", "schema_name"),
    [
        ("submission.json", "submission"),
        ("receipt.json", "submission_receipt"),
        ("configuration.json", "configuration"),
    ],
)
def test_example_file_validates(file_name, schema_name):
    validate(schema_name, read_json(file_name))


def test_example_files_are_the_files_of_one_arm_and_its_two_evidence_documents():
    names = {str(path.relative_to(EPISODE)) for path in EPISODE.rglob("*") if path.is_file()}
    assert names == {
        "configuration.json",
        "submission.json",
        "receipt.json",
        "telemetry/system/records.jsonl",
        "telemetry/environment/records.jsonl",
        "conformance.evidence.system.json",
        "conformance.evidence.environment.json",
    }


@pytest.mark.parametrize("writer", WRITERS)
def test_each_example_record_validates_and_the_seq_is_in_order(writer):
    records = read_records(writer)
    for record in records:
        validate("record", record)
    assert [record["seq"] for record in records] == list(range(len(records)))


@pytest.mark.parametrize("writer", WRITERS)
def test_ready_is_the_first_example_record_of_each_writer_and_appears_once(writer):
    events = [record["event"] for record in read_records(writer)]
    assert events[0] == "ready"
    assert events.count("ready") == 1


@pytest.mark.parametrize("writer", WRITERS)
def test_the_terminal_is_the_last_example_record_of_each_writer(writer):
    assert read_records(writer)[-1]["event"] == "terminal"


def test_the_system_writes_one_terminal_and_the_environment_one_on_the_grade_signal():
    # The environment's example: the `score` measurement after the graded request, then the
    # grade. No terminal before the signal: a terminal is a final word.
    assert [r["event"] for r in read_records("system")].count("terminal") == 1
    events = [r["event"] for r in read_records("environment")]
    assert events.count("terminal") == 1 and events[-1] == "terminal"
    assert payloads("environment", "measurement")[-1] == {
        "name": "score", "value": 0.9302, "of": None,
    }  # fmt: skip


def test_the_environment_terminal_carries_the_score():
    assert payloads("environment", "terminal")[-1]["score"] == 0.9302
    assert payloads("environment", "terminal")[-1]["completed"] is True


def test_the_system_terminal_has_no_score_field():
    assert "score" not in payloads("system", "terminal")[-1]


def test_the_system_example_writes_each_core_measurement_before_its_terminal():
    events = read_records("system")
    first_terminal = next(i for i, r in enumerate(events) if r["event"] == "terminal")
    names = {r["payload"]["name"] for r in events[:first_terminal] if r["event"] == "measurement"}
    assert set(CORE_MEASUREMENTS) <= names


def test_the_example_progress_measurement_reaches_one_of_one():
    measurement = next(
        m for m in payloads("environment", "measurement") if m["name"] == "stages_completed"
    )
    assert (measurement["value"], measurement["of"]) == (1, 1)


@pytest.mark.parametrize("writer", WRITERS)
def test_each_example_measurement_is_declared_in_the_catalog_of_its_writer(writer):
    declared = measurement_names(read_catalog(writer))
    names = [p["name"] for p in payloads(writer, "measurement")]
    assert names, f"the {writer} example has no measurement"
    assert set(names) <= set(declared)


@pytest.mark.parametrize("name", EMBEDDED)
def test_each_message_inside_the_system_records_validates(name):
    messages = [p["output"] for p in payloads("system", name)]
    assert messages, f"the system records have no {name}"
    for message in messages:
        validate(name, message)


def test_no_example_message_carries_a_key():
    assert "key" not in read_json("submission.json")
    assert "key" not in read_json("receipt.json")
    assert all("key" not in record for writer in WRITERS for record in read_records(writer))


def test_the_example_model_id_is_the_model_id_control():
    configuration = read_json("configuration.json")
    assert configuration["model"]["id"] == configuration["controls"]["model_id"]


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
    "submission": (_remove(["task"]), "required"),
    "submission_receipt": (_put(["submission_id"], ""), "minLength"),
    "configuration": (_remove(["slots", "interpret", "params"]), "required"),
    "work_order": (_put(["confidence"], 1.5), "maximum"),
    "work_result": (_put(["done_claim"], "yes"), "type"),
    "record": (_put(["seq"], -1), "minimum"),
    "measurement": (_put(["value"], "2"), "type"),
    "terminal": (_put(["status"], "scored"), "enum"),
    "system_catalog": (_put(["slots", 4, "forms", 0, "params", 0, "type"], "list"), "enum"),
    "environment_catalog": (_remove(["variants"]), "required"),
    "conformance_evidence": (_put(["kind"], "agent"), "enum"),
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
    data = read_records("environment")[0]
    data["contract_version"] = "0.5.0"
    with pytest.raises(ValidationError):
        validate("record", data)


def test_a_record_with_an_open_event_takes_any_payload():
    record = read_records("system")[0]
    for payload in (None, "text", 3, ["a", "b"], {"stage": 1}):
        validate("record", {**record, "event": "anything", "payload": payload})


def test_a_measurement_record_needs_the_measurement_payload():
    record = {**read_records("system")[0], "event": "measurement", "payload": {"name": "x"}}
    with pytest.raises(ValidationError) as error:
        validate("record", record)
    assert error.value.validator == "required"


def test_a_ready_record_takes_only_the_empty_payload():
    record = read_records("system")[0]
    validate("record", {**record, "event": "ready", "payload": {}})
    with pytest.raises(ValidationError) as error:
        validate("record", {**record, "event": "ready", "payload": {"port": 8000}})
    assert error.value.validator == "additionalProperties"


def test_a_terminal_record_needs_the_terminal_payload():
    record = {**read_records("system")[0], "event": "terminal", "payload": {"status": "done"}}
    with pytest.raises(ValidationError):
        validate("record", record)


def test_a_record_with_a_key_fails():
    record = {**read_records("system")[0], "key": "run-001-control"}
    with pytest.raises(ValidationError) as error:
        validate("record", record)
    assert error.value.validator == "additionalProperties"


def test_terminal_completed_and_score_can_be_null():
    data = valid_example("terminal")
    data["completed"] = None
    data["score"] = None
    validate("terminal", data)


def test_terminal_detail_is_open_content():
    for value in (None, "stopped by hand", 3, ["a", "b"], {"stop_reason": "x"}):
        validate("terminal", {**valid_example("terminal"), "detail": value})


def test_measurement_of_can_be_null():
    validate("measurement", {**valid_example("measurement"), "of": None})


def test_invalid_configuration_file_fails():
    data = read_json("configuration.json")
    del data["controls"]["model_id"]
    with pytest.raises(ValidationError):
        validate("configuration", data)
    data = read_json("configuration.json")
    del data["limits"]
    with pytest.raises(ValidationError):
        validate("configuration", data)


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
    first = read_json("configuration.json")
    second = copy.deepcopy(first)
    second["slots"]["selection"]["params"]["token_budget"] = 1000
    assert configuration_hash(first) != configuration_hash(second)


def test_example_configuration_hash_is_its_value_under_0_3_0():
    # The hash has no version in it. A version bump must not change it.
    expected = "b58a42ce9b509ea57d7c071d3b34066e029d8053c89d476e72c4029ddb80c032"
    configuration = read_json("configuration.json")
    assert configuration_hash(configuration) == expected


def test_configuration_hash_leaves_the_model_the_start_state_and_the_limits_out():
    first = read_json("configuration.json")
    second = copy.deepcopy(first)
    second["limits"]["time_limit_s"] = 1
    second["model"]["endpoint"] = "http://another.invalid"
    assert configuration_hash(first) == configuration_hash(second)


def test_configuration_hash_is_the_sha256_of_the_canonical_json():
    # The value comes from: printf '{"controls":1,"slots":"é"}' | sha256sum
    expected = "cc46a9816e1392ed2003b9c295c441854c82f7ba9e3e930ba9477acc5b5132dc"
    assert configuration_hash({"slots": "é", "controls": 1, "limits": {}}) == expected
