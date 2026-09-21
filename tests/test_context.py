"""The build context installs with pip and carries this package's version."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from telos_contracts import CONTRACT_VERSION
from telos_contracts.judge import build_context


def test_pip_installs_the_build_context_and_the_installed_package_has_this_version(tmp_path):
    context = build_context()
    try:
        assert (context / "pyproject.toml").is_file()
        target = tmp_path / "site"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--quiet",
                "--no-deps",
                "--no-build-isolation",
                "--target",
                str(target),
                str(context),
            ],  # fmt: skip
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        shutil.rmtree(context, ignore_errors=True)
    # The installed copy is asked in a process of its own. The target comes first on the path.
    program = (
        "import telos_contracts as c, json; c.validate('record', "
        "json.loads((c.examples_dir() / 'episode-001' / 'telemetry' / 'system' / "
        "'records.jsonl').read_text().splitlines()[0])); "
        "print(c.CONTRACT_VERSION); print(c.__file__)"
    )
    done = subprocess.run(
        [sys.executable, "-c", program],
        env={**os.environ, "PYTHONPATH": str(target)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    version, location = done.stdout.splitlines()
    assert version == CONTRACT_VERSION
    assert location.startswith(str(target))
