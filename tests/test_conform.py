"""The self-test of the conformance test: `conform` against the two stubs."""

from __future__ import annotations

import sys

import pytest

from telos_contracts.cli import main

SYSTEM = f"{sys.executable} -m telos_contracts.stubs.system"
ENVIRONMENT = f"{sys.executable} -m telos_contracts.stubs.environment"
FAILURE_MODES = {
    "exit-after-receipt": "result-call",
    "never-end": "ended",
    "invalid-line": "trace-lines",
    "failed-report": "report-status",
    "reject-workspace-dir": "system-starts",
}


def test_conform_system_passes_against_the_system_stub(capsys):
    assert main(["conform", "system", "--command", SYSTEM]) == 0
    assert "checks passed" in capsys.readouterr().out


def test_conform_environment_passes_against_the_environment_stub(capsys):
    assert main(["conform", "environment", "--command", ENVIRONMENT]) == 0
    assert "checks passed" in capsys.readouterr().out


@pytest.mark.parametrize("mode", list(FAILURE_MODES))
def test_conform_system_fails_in_each_failure_mode(mode, capsys):
    argv = ["conform", "system", "--timeout", "2", "--command", f"{SYSTEM} --mode {mode}"]
    assert main(argv) == 1
    out = capsys.readouterr().out
    assert f"FAIL {FAILURE_MODES[mode]}:" in out


def test_conform_environment_fails_when_the_outcome_names_another_episode(capsys):
    argv = ["conform", "environment", "--command", f"{ENVIRONMENT} --keep-outcome-id"]
    assert main(argv) == 1
    assert "FAIL outcome-id:" in capsys.readouterr().out


def test_conform_fails_when_the_command_does_not_run(capsys):
    assert main(["conform", "system", "--command", "no-such-command-here"]) == 1
    assert "FAIL catalog-command:" in capsys.readouterr().out


def test_conform_system_rejects_an_environment_catalog(capsys):
    assert main(["conform", "system", "--command", ENVIRONMENT]) == 1
    assert "FAIL catalog-valid:" in capsys.readouterr().out
