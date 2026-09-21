"""The `telos-contracts` command: `conform` and `build-stubs`."""

from __future__ import annotations

import argparse
import sys

from telos_contracts import conform


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="telos-contracts")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "conform", help="test that a system or environment image is mountable"
    )
    run.add_argument("kind", choices=["system", "environment"])
    run.add_argument("--image", required=True, help="the image to launch")
    run.add_argument(
        "--environment-image",
        help="for `system`: the environment image to run in its namespace (default: the stub)",
    )
    run.add_argument(
        "--timeout", type=float, default=60.0, help="seconds to wait for the system's terminal"
    )
    build = commands.add_parser("build-stubs", help="build the two stub images")
    build.add_argument("--mode", default="ok", help="a failure mode of the stubs, for tests")
    build.add_argument("--tag-suffix", default="", help="appended to each image tag")
    args = parser.parse_args(argv)
    if args.command == "build-stubs":
        for kind, tag in conform.build_stubs(args.mode, args.tag_suffix).items():
            print(f"{kind}: {tag}")
        return 0
    if args.kind == "system":
        checks = conform.conform_system(args.image, args.timeout, args.environment_image)
    else:
        checks = conform.conform_environment(args.image)
    return conform.report(args.kind, checks)


if __name__ == "__main__":
    sys.exit(main())
