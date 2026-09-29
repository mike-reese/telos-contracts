"""The judge over the example evidence, and over evidence changed in one place. No Docker.

Each expected list of check names is a literal from `CONTRACTS.md`, not read from the judge.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from telos_contracts.cli import main
from telos_contracts.judge import example_configuration, judge_catalog, judge_episode

ROOT = Path(__file__).resolve().parents[1]
EPISODE = ROOT / "examples" / "episode-001"

SYSTEM_CHECKS = [
    "system-ready",
    "environment-ready",
    "config-file",
    "agent-home",
    "submit-call",
    "receipt-valid",
    "terminal",
    "alive",
    "within-limit",
    "records-lines",
    "records-seq",
    "measurement-declared",
    "ready-once",
    "core-measurements",
    "terminal-status",
    "terminal-no-score",
]
ENVIRONMENT_CHECKS = [
    "environment-ready",
    "system-ready",
    "environment-url",
    "no-control",
    "workspace-read-only",
    "agent-home",
    "records-lines",
    "records-seq",
    "measurement-declared",
    "ready-once",
    "graded",
    "graded-within-limit",
    "terminal-valid",
    "terminal-score",
    "terminal-detail",
]
CATALOG_CHECKS = ["catalog-json", "catalog-valid", "catalog-kind"]


def evidence(kind: str) -> dict:
    path = EPISODE / f"conformance.evidence.{kind}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def catalog(kind: str) -> dict:
    return json.loads((ROOT / "examples" / "catalogs" / f"{kind}.json").read_text("utf-8"))


def names(checks: list) -> list[str]:
    return [name for name, _, _ in checks]


def failed(checks: list) -> dict[str, str]:
    return {name: detail for name, passed, detail in checks if not passed}


def records(kind: str, writer: str) -> list[dict]:
    return [json.loads(line) for line in evidence(kind)["records"][writer]]


def test_the_system_example_passes_every_check_in_the_order_of_the_requirements():
    checks = judge_episode("system", evidence("system"))
    assert names(checks) == SYSTEM_CHECKS
    assert failed(checks) == {}


def test_the_environment_example_passes_every_check_in_the_order_of_the_requirements():
    checks = judge_episode("environment", evidence("environment"))
    assert names(checks) == ENVIRONMENT_CHECKS
    assert failed(checks) == {}


@pytest.mark.parametrize("kind", ["system", "environment"])
def test_the_example_evidence_holds_the_example_record_lines_as_read(kind):
    # The example evidence is built from the example files. They must not drift apart.
    for writer in ("system", "environment"):
        path = EPISODE / "telemetry" / writer / "records.jsonl"
        assert evidence(kind)["records"][writer] == path.read_text("utf-8").splitlines()
    assert evidence(kind)["catalog"] == catalog(kind)


def test_a_system_whose_first_record_is_not_ready_fails_system_ready_and_reports_the_rest():
    data = evidence("system")
    data["records"]["system"] = data["records"]["system"][1:]  # the ready line is gone
    checks = judge_episode("system", data)
    assert names(checks) == SYSTEM_CHECKS
    assert set(failed(checks)) == {"system-ready", "records-seq", "ready-once"}


def test_a_system_that_wrote_nothing_fails_system_ready_with_a_reason():
    data = evidence("system")
    data["records"]["system"] = []
    assert failed(judge_episode("system", data))["system-ready"] == "the system wrote no record"


def test_a_writable_config_file_fails_config_file_only():
    data = evidence("system")
    data["probes"]["config_file"] = "telos 644"
    assert list(failed(judge_episode("system", data))) == ["config-file"]


@pytest.mark.parametrize("mode", ["440", "400"])
def test_a_config_file_owned_by_root_in_a_read_only_mode_passes(mode):
    data = evidence("system")
    data["probes"]["config_file"] = f"root {mode}"
    assert failed(judge_episode("system", data)) == {}


def test_a_probe_that_did_not_run_is_not_reached():
    data = evidence("system")
    data["probes"]["config_file"] = None
    assert failed(judge_episode("system", data)) == {
        "config-file": "not reached: the probe did not run"
    }


def test_an_evidence_document_with_no_agent_home_probe_does_not_validate():
    from jsonschema import ValidationError

    from telos_contracts import validate

    data = evidence("system")
    del data["probes"]["agent_home"]
    with pytest.raises(ValidationError):
        validate("conformance_evidence", data)


def test_a_system_with_no_agent_home_fails_agent_home_only():
    # The probe is null when `stat` failed: there is no /home/agent in the container.
    data = evidence("system")
    data["probes"]["agent_home"] = None
    assert failed(judge_episode("system", data)) == {
        "agent-home": "/home/agent does not exist in the system container"
    }


def test_an_environment_with_no_agent_home_fails_agent_home_only():
    data = evidence("environment")
    data["probes"]["agent_home"] = None
    assert failed(judge_episode("environment", data)) == {
        "agent-home": "/home/agent does not exist in the environment container"
    }


def test_a_failed_submit_fails_submit_call_and_the_receipt_checks_are_not_reached():
    data = evidence("system")
    data["submit"]["status"] = 500
    problems = failed(judge_episode("system", data))
    assert set(problems) == {"submit-call", "receipt-valid"}
    assert problems["submit-call"] == "the submit call replied 500, not 201"
    assert problems["receipt-valid"] == "not reached: the submit call failed"


def test_a_receipt_that_carries_a_key_fails_receipt_valid_only():
    data = evidence("system")
    data["submit"]["receipt"]["key"] = "run-001-control"
    assert list(failed(judge_episode("system", data))) == ["receipt-valid"]


def test_a_receipt_that_is_not_json_fails_receipt_valid_only():
    data = evidence("system")
    data["submit"]["receipt"] = None
    assert failed(judge_episode("system", data)) == {"receipt-valid": "the reply is not JSON"}


def test_a_system_with_no_terminal_fails_terminal_and_terminal_status_is_not_reached():
    data = evidence("system")
    data["records"]["system"] = data["records"]["system"][:-1]
    data["arm"] = {
        "status": "failed",
        "failures": [{"step": "deadline", "message": "120 s"}],
        "ended_within_limit": False,
    }
    problems = failed(judge_episode("system", data))
    assert set(problems) == {"terminal", "within-limit", "terminal-status", "terminal-no-score"}
    assert problems["terminal-status"] == "not reached: no terminal record"
    assert problems["within-limit"] == "the arm did not end within 120 s"


def test_an_exit_before_the_terminal_fails_alive():
    data = evidence("system")
    data["records"]["system"] = data["records"]["system"][:-1]
    data["arm"] = {
        "status": "failed",
        "failures": [{"step": "exit", "message": "the system container exited with code 3"}],
        "ended_within_limit": True,
    }
    problems = failed(judge_episode("system", data))
    assert set(problems) == {"terminal", "alive", "terminal-status", "terminal-no-score"}
    assert "exited with code 3" in problems["alive"]


def test_a_failed_terminal_fails_terminal_status_only():
    data = evidence("system")
    last = json.loads(data["records"]["system"][-1])
    last["payload"]["status"] = "failed"
    data["records"]["system"][-1] = json.dumps(last)
    assert list(failed(judge_episode("system", data))) == ["terminal-status"]


def test_a_line_without_a_time_fails_records_lines_only():
    data = evidence("system")
    record = json.loads(data["records"]["system"][3])
    del record["time"]
    data["records"]["system"][3] = json.dumps(record)
    problems = failed(judge_episode("system", data))
    assert list(problems) == ["records-lines"]
    assert problems["records-lines"].startswith("line 3 does not validate")


def test_a_line_that_is_not_json_fails_records_lines_and_records_seq():
    data = evidence("system")
    data["records"]["system"][3] = "{not json"
    assert set(failed(judge_episode("system", data))) == {"records-lines", "records-seq"}


def test_records_that_carry_a_key_fail_records_lines_only():
    # A repository written for 0.13.0 keys every record; 0.14.0 has no key in the envelope.
    data = evidence("system")
    data["records"]["system"] = [
        json.dumps({**json.loads(line), "key": "run-001-control"})
        for line in data["records"]["system"]
    ]
    assert list(failed(judge_episode("system", data))) == ["records-lines"]


def core_line(data: dict, name: str) -> int:
    lines = data["records"]["system"]
    return next(i for i, line in enumerate(lines) if f'"name": "{name}"' in line)


def test_a_system_that_never_writes_a_core_measurement_fails_core_measurements_only():
    data = evidence("system")
    lines = data["records"]["system"]
    index = core_line(data, "elapsed_s")
    lines[index] = lines[index].replace('"elapsed_s"', '"total_tokens"')
    assert failed(judge_episode("system", data)) == {
        "core-measurements": "no measurement 'elapsed_s' before the system's first terminal"
    }


def test_a_core_measurement_written_only_after_the_terminal_fails_core_measurements_only():
    data = evidence("system")
    lines = data["records"]["system"]
    index = core_line(data, "elapsed_s")
    measurement, terminal = json.loads(lines[index]), json.loads(lines[index + 1])
    # The same seq values, the two events in the other order.
    lines[index] = json.dumps({**terminal, "seq": measurement["seq"]})
    lines[index + 1] = json.dumps({**measurement, "seq": terminal["seq"]})
    assert list(failed(judge_episode("system", data))) == ["core-measurements"]


def test_a_system_terminal_with_a_score_fails_terminal_no_score_only():
    data = evidence("system")
    last = json.loads(data["records"]["system"][-1])
    last["payload"]["score"] = None
    data["records"]["system"][-1] = json.dumps(last)
    assert list(failed(judge_episode("system", data))) == ["terminal-no-score"]


def test_an_undeclared_measurement_fails_measurement_declared_only():
    data = evidence("environment")
    data["catalog"]["measurements"] = []
    problems = failed(judge_episode("environment", data))
    assert problems == {
        "measurement-declared": "the catalog does not declare the measurement "
        "'score', 'stages_completed'"
    }


def test_a_second_ready_fails_ready_once_only():
    data = evidence("environment")
    lines = data["records"]["environment"]
    second = json.loads(lines[0])
    second["seq"] = len(lines)
    lines.append(json.dumps(second))
    assert list(failed(judge_episode("environment", data))) == ["ready-once"]


def test_an_open_control_route_fails_no_control_only():
    data = evidence("environment")
    data["probes"]["control_route"] = 200
    assert failed(judge_episode("environment", data)) == {
        "no-control": "GET /control/ replied 200, not 404"
    }


def test_a_read_only_workspace_mount_passes_workspace_read_only():
    data = evidence("environment")
    data["probes"]["workspace_mount"] = "ro,relatime"
    assert failed(judge_episode("environment", data)) == {}


def test_a_writable_workspace_mount_fails_workspace_read_only_only():
    data = evidence("environment")
    data["probes"]["workspace_mount"] = "rw,relatime"
    assert failed(judge_episode("environment", data)) == {
        "workspace-read-only": "the mount at /workspace in the environment container is not "
        "read-only: rw,relatime"
    }


def test_a_workspace_mount_probe_that_did_not_run_is_not_reached():
    data = evidence("environment")
    data["probes"]["workspace_mount"] = None
    assert failed(judge_episode("environment", data)) == {
        "workspace-read-only": "not reached: the probe did not run"
    }


def test_an_evidence_document_with_no_workspace_mount_probe_does_not_validate():
    from jsonschema import ValidationError

    from telos_contracts import validate

    data = evidence("environment")
    del data["probes"]["workspace_mount"]
    with pytest.raises(ValidationError):
        validate("conformance_evidence", data)


def test_an_environment_that_recorded_no_get_of_the_root_fails_environment_url():
    data = evidence("environment")
    data["records"]["environment"] = [
        line for line in data["records"]["environment"] if '"path": "/"' not in line
    ]
    # The seq values now skip one; that is a second, expected failure.
    assert set(failed(judge_episode("environment", data))) == {"environment-url", "records-seq"}


def test_an_environment_with_no_terminal_fails_graded_and_the_three_after_are_not_reached():
    data = evidence("environment")
    data["records"]["environment"] = [
        line for line in data["records"]["environment"] if '"event": "terminal"' not in line
    ]
    data["grade"]["terminal_seq_before"] = None
    problems = failed(judge_episode("environment", data))
    assert set(problems) == {"graded", "terminal-valid", "terminal-score", "terminal-detail"}
    assert problems["graded"] == "no terminal after the grade signal"
    assert problems["terminal-score"] == "not reached: no terminal record"


def test_the_example_environment_is_graded_by_its_first_terminal_after_the_signal():
    # The example stream: the `score` measurement at seq 4 after the graded request, the grade
    # at seq 5, and no terminal before the signal.
    data = evidence("environment")
    assert data["grade"] == {"requested": True, "terminal_seq_before": None}
    records = [json.loads(line) for line in data["records"]["environment"]]
    assert [r["seq"] for r in records if r["event"] == "terminal"] == [5]
    assert records[4]["event"] == "measurement" and records[4]["payload"]["name"] == "score"
    assert failed(judge_episode("environment", data)) == {}


def test_an_environment_whose_last_terminal_is_from_before_the_signal_fails_graded_only():
    # The environment wrote nothing on the signal: its last terminal is one the harness saw
    # before it. The stop terminal is not there either (the arm was drained before it came).
    data = evidence("environment")
    data["grade"]["terminal_seq_before"] = 5
    problems = failed(judge_episode("environment", data))
    assert problems == {
        "graded": "no terminal after the grade signal (the last before it has seq 5)"
    }


def test_a_grade_that_was_not_requested_leaves_graded_and_its_limit_not_reached():
    # The environment was not running after the system's phase, so the harness sent no signal.
    data = evidence("environment")
    data["grade"] = {"requested": False, "terminal_seq_before": None}
    assert failed(judge_episode("environment", data)) == {
        "graded": "not reached: the grade was not requested",
        "graded-within-limit": "not reached: the grade was not requested",
    }


def test_a_grade_that_came_after_the_grade_limit_fails_graded_within_limit_only():
    # The terminal landed in the drain after the stop, past `grade_limit_s`: the arm holds a
    # failure of the step `grade`, and the harness wrote `graded_within_limit` false.
    data = evidence("environment")
    data["arm"] = {
        "status": "failed",
        "failures": [{"step": "grade", "message": "no grade terminal within 120 s"}],
        "ended_within_limit": True,
        "graded_within_limit": False,
    }
    assert failed(judge_episode("environment", data)) == {
        "graded-within-limit": "the grade did not come within the grade limit"
    }


def test_an_evidence_document_with_no_grade_does_not_validate():
    from jsonschema import ValidationError

    from telos_contracts import validate

    data = evidence("environment")
    del data["grade"]
    with pytest.raises(ValidationError):
        validate("conformance_evidence", data)


def test_a_null_score_fails_terminal_score_and_a_null_detail_fails_terminal_detail():
    data = evidence("environment")
    last = json.loads(data["records"]["environment"][-1])
    last["payload"]["score"] = None
    last["payload"]["detail"] = None
    data["records"]["environment"][-1] = json.dumps(last)
    assert set(failed(judge_episode("environment", data))) == {"terminal-score", "terminal-detail"}


def test_the_records_of_the_counterpart_are_not_judged_beyond_ready():
    # A counterpart with a bad line is the counterpart's failure, judged under its own kind.
    data = evidence("system")
    data["records"]["environment"][2] = "{not json"
    assert failed(judge_episode("system", data)) == {}


@pytest.mark.parametrize("kind", ["system", "environment"])
def test_judge_catalog_passes_the_example_catalog_of_its_kind(kind):
    checks = judge_catalog(kind, catalog(kind))
    assert names(checks) == CATALOG_CHECKS
    assert failed(checks) == {}


def test_judge_catalog_of_an_environment_catalog_under_kind_system_fails_catalog_kind():
    problems = failed(judge_catalog("system", catalog("environment")))
    assert problems == {
        "catalog-kind": "the catalog is a environment_catalog, not a system_catalog"
    }


def test_judge_catalog_of_a_list_fails_catalog_json_and_the_rest_are_not_reached():
    checks = judge_catalog("system", [1, 2])
    assert names(checks) == CATALOG_CHECKS
    assert failed(checks) == {
        "catalog-json": "the document is not a JSON object but list",
        "catalog-valid": "not reached: the document is not an object",
        "catalog-kind": "not reached: the document is not an object",
    }


def test_judge_catalog_of_a_catalog_with_two_standard_forms_fails_catalog_valid():
    data = catalog("system")
    data["slots"][0]["forms"][0]["standard"] = True
    data["slots"][0]["forms"][1]["standard"] = True
    problems = failed(judge_catalog("system", data))
    assert set(problems) == {"catalog-valid", "catalog-kind"}
    assert "2 standard forms" in problems["catalog-valid"]


def test_an_unknown_kind_is_an_error():
    with pytest.raises(ValueError):
        judge_episode("agent", evidence("system"))


def test_the_command_prints_ok_for_every_check_of_the_example_and_exits_0(capsys):
    path = EPISODE / "conformance.evidence.environment.json"
    assert main(["judge", "environment", str(path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:-1] == [f"ok {name}" for name in CATALOG_CHECKS + ENVIRONMENT_CHECKS]
    assert lines[-1] == "judge environment: 18 of 18 checks passed"


def test_the_command_prints_each_failure_and_exits_1(tmp_path, capsys):
    data = evidence("system")
    data["probes"]["control_route"] = None
    data["submit"]["status"] = 0
    path = tmp_path / "evidence.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert main(["judge", "system", str(path)]) == 1
    out = capsys.readouterr().out
    assert "FAIL submit-call: the submit call replied no reply, not 201" in out
    assert "FAIL receipt-valid: not reached: the submit call failed" in out
    assert out.splitlines()[-1] == "judge system: 17 of 19 checks passed"


def test_the_command_refuses_a_document_that_does_not_validate_with_exit_2(tmp_path, capsys):
    data = evidence("system")
    del data["probes"]
    path = tmp_path / "evidence.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert main(["judge", "system", str(path)]) == 2
    assert "does not validate" in capsys.readouterr().err


def test_the_command_refuses_a_file_that_is_not_json_with_exit_2(tmp_path, capsys):
    path = tmp_path / "evidence.json"
    path.write_text("{", encoding="utf-8")
    assert main(["judge", "environment", str(path)]) == 2


def test_the_example_configuration_takes_null_form_in_every_slot_and_the_first_control_values():
    configuration = example_configuration(catalog("system"))
    assert list(configuration["slots"]) == [
        "interpret",
        "truth_derivation",
        "decide_next_work",
        "retrieval",
        "selection",
        "context_shape",
    ]
    assert {slot["form"] for slot in configuration["slots"].values()} == {"null_form"}
    assert configuration["slots"]["selection"]["params"] == {"token_budget": 2000}
    assert configuration["controls"] == {
        "agent_harness": "example-agent",
        "model_id": "example-model-2026-01-01",
        "reasoning_effort": "medium",
    }
    assert configuration["model"]["id"] == "example-model-2026-01-01"


def test_the_example_configuration_is_a_valid_configuration():
    from telos_contracts import validate

    validate("configuration", copy.deepcopy(example_configuration(catalog("system"))))


def test_judge_catalog_of_an_environment_catalog_without_controls_fails_catalog_valid():
    data = catalog("environment")
    del data["controls"]
    problems = failed(judge_catalog("environment", data))
    assert set(problems) == {"catalog-valid", "catalog-kind"}
    assert "controls" in problems["catalog-valid"]
