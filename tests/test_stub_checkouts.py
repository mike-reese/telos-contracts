"""The two stub checkouts: one commit each, the standard's Dockerfile, a stable hash."""

from __future__ import annotations

import subprocess

from telos_contracts.cli import main
from telos_contracts.judge import write_stub_checkouts


def git(checkout, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def test_two_git_repositories_with_one_commit_each_and_nothing_uncommitted(tmp_path):
    written = write_stub_checkouts(tmp_path)
    assert set(written) == {"stub-system", "stub-environment"}
    for name, checkout in written.items():
        assert checkout == tmp_path / name
        assert git(checkout, "rev-list", "--count", "HEAD") == "1"
        assert git(checkout, "status", "--porcelain") == ""
        assert git(checkout, "ls-files").splitlines() == ["Dockerfile", "README.md", "start.sh"]


def test_each_dockerfile_is_at_the_root_and_installs_from_the_contracts_context(tmp_path):
    for kind, checkout in zip(("system", "environment"), write_stub_checkouts(tmp_path).values()):
        text = (checkout / "Dockerfile").read_text(encoding="utf-8")
        assert "COPY --from=contracts . /tmp/contracts" in text
        assert "pip install --no-cache-dir /tmp/contracts" in text
        assert f"STUB_KIND={kind}" in text
        instructions = [line.split()[0] for line in text.splitlines() if line and line[0] != "#"]
        assert "ARG" not in instructions
        assert "LABEL" not in instructions


def test_the_start_script_is_executable_and_runs_the_stub_of_its_kind(tmp_path):
    checkout = write_stub_checkouts(tmp_path)["stub-environment"]
    assert git(checkout, "ls-files", "--stage", "start.sh").startswith("100755")
    assert "telos_contracts.stubs.environment" in (checkout / "start.sh").read_text("utf-8")


def test_the_commit_hash_is_the_same_on_two_calls_into_two_directories(tmp_path):
    first = write_stub_checkouts(tmp_path / "one")
    second = write_stub_checkouts(tmp_path / "two")
    for name in first:
        assert git(first[name], "rev-parse", "HEAD") == git(second[name], "rev-parse", "HEAD")
    assert git(first["stub-system"], "rev-parse", "HEAD") != git(
        first["stub-environment"], "rev-parse", "HEAD"
    )


def test_the_command_writes_both_and_prints_their_paths(tmp_path, capsys):
    assert main(["stub-checkouts", str(tmp_path / "stubs")]) == 0
    out = capsys.readouterr().out
    assert f"stub-system: {tmp_path / 'stubs' / 'stub-system'}" in out
    assert (tmp_path / "stubs" / "stub-environment" / "Dockerfile").is_file()


def test_the_start_script_reads_the_two_system_variables_and_no_harness_name(tmp_path):
    text = (write_stub_checkouts(tmp_path)["stub-system"] / "start.sh").read_text("utf-8")
    assert "SYSTEM_CONFIG" in text and "ENVIRONMENT_URL" in text
    for name in ("ARM_KEY", "SYSTEM_COMMIT", "TELEMETRY_DIR", "TELOS_CONFIG", "TELOS_COMMIT"):
        assert name not in text


def test_the_start_script_starts_each_stub_with_a_clear_environment(tmp_path):
    text = (write_stub_checkouts(tmp_path)["stub-system"] / "start.sh").read_text("utf-8")
    starts = [line for line in text.splitlines() if "python -m telos_contracts.stubs" in line]
    assert len(starts) == 2
    assert text.count("env -i ") == 2


def test_each_dockerfile_creates_the_user_agent_with_the_home_of_the_contract(tmp_path):
    # `useradd --create-home <name>` with no `--home-dir` makes the home `/home/<name>`.
    for checkout in write_stub_checkouts(tmp_path).values():
        text = (checkout / "Dockerfile").read_text(encoding="utf-8")
        line = next(line for line in text.splitlines() if "useradd" in line)
        words = line.split("useradd")[1].replace("\\", "").split()
        assert words == ["--uid", "1000", "--create-home", "agent"]
        assert "--home-dir" not in text
