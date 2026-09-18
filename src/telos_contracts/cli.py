"""The `telos-contracts` command. One subcommand: `conform`."""

from __future__ import annotations

import argparse
import shlex
import sys

from telos_contracts import conform


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="telos-contracts")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("conform", help="test that a system or an environment is mountable")
    run.add_argument("kind", choices=["system", "environment"])
    run.add_argument(
        "--command",
        required=True,
        help="the command that starts the server, as one quoted string with its flags",
    )
    run.add_argument("--cwd", help="the checkout to run the command in")
    run.add_argument("--timeout", type=float, default=60.0, help="seconds to wait for `ended`")
    args = parser.parse_args(argv)
    command = shlex.split(args.command)
    if args.kind == "system":
        checks = conform.conform_system(command, args.cwd, args.timeout)
    else:
        checks = conform.conform_environment(command, args.cwd)
    return conform.report(args.kind, checks)


if __name__ == "__main__":
    sys.exit(main())
