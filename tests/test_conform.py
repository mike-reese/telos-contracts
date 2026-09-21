"""The self-test of the conformance test: `conform` against the two stubs as images.

The tests build the stub images with Docker. The first build pulls the base image.
"""

from __future__ import annotations

import pytest

from telos_contracts.cli import main
from telos_contracts.conform import STUB_IMAGES, build_stubs

FAILURE_MODES = {
    "exit-after-receipt": "alive",
    "never-end": "terminal",
    "invalid-line": "records-lines",
    "failed-terminal": "terminal-status",
    "config-writable": "config-file",
    "no-ready": "system-ready",
    "ready-twice": "ready-once",
}


@pytest.fixture(scope="session")
def images() -> dict[str, dict[str, str]]:
    """The stub images: `ok`, each failure mode, and `keep-example-key`."""
    built = {"ok": build_stubs("ok")}
    for mode in (*FAILURE_MODES, "keep-example-key"):
        built[mode] = build_stubs(mode, tag_suffix=f"-{mode}")
    return built


def test_conform_system_passes_against_the_system_stub_that_serves_no_result_call(images, capsys):
    # The stub serves the submit call only. Its terminal record is the end of its work.
    assert main(["conform", "system", "--image", images["ok"]["system"]]) == 0
    assert "checks passed" in capsys.readouterr().out


def test_conform_environment_passes_against_the_environment_stub(images, capsys):
    assert main(["conform", "environment", "--image", images["ok"]["environment"]]) == 0
    assert "checks passed" in capsys.readouterr().out


@pytest.mark.parametrize("mode", list(FAILURE_MODES))
def test_conform_system_fails_in_each_failure_mode(mode, images, capsys):
    argv = ["conform", "system", "--timeout", "2", "--image", images[mode]["system"]]
    assert main(argv) == 1
    out = capsys.readouterr().out
    assert f"FAIL {FAILURE_MODES[mode]}:" in out, out


def test_conform_environment_fails_when_the_records_name_another_key(images, capsys):
    argv = ["conform", "environment", "--image", images["keep-example-key"]["environment"]]
    assert main(argv) == 1
    assert "FAIL records-id:" in capsys.readouterr().out


def test_conform_environment_fails_when_no_ready_record_is_written(images, capsys):
    argv = ["conform", "environment", "--image", images["no-ready"]["environment"]]
    assert main(argv) == 1
    assert "FAIL environment-ready:" in capsys.readouterr().out


def test_conform_fails_when_the_image_does_not_exist(capsys):
    assert main(["conform", "system", "--image", "no-such-image-here:0"]) == 1
    assert "FAIL catalog-command:" in capsys.readouterr().out


def test_conform_system_rejects_an_environment_catalog(images, capsys):
    assert main(["conform", "system", "--image", images["ok"]["environment"]]) == 1
    assert "FAIL catalog-valid:" in capsys.readouterr().out


def test_the_default_stub_tags_carry_the_contract_version():
    assert STUB_IMAGES["system"].endswith(":0.8.0")
