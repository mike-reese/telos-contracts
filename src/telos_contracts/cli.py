"""The `telos-contracts` command: `judge` and `stub-checkouts`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jsonschema import ValidationError

from telos_contracts import judge, validate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="telos-contracts")
    commands = parser.add_subparsers(dest="command", required=True)
    judging = commands.add_parser(
        "judge", help="judge the evidence of one conformance episode for a system or environment"
    )
    judging.add_argument("kind", choices=list(judge.KINDS))
    judging.add_argument(
        "evidence", type=Path, help="a conformance_evidence document the harness wrote"
    )
    stubs = commands.add_parser("stub-checkouts", help="write the two stub repositories")
    stubs.add_argument("directory", type=Path, help="where stub-system/ and stub-environment/ go")
    args = parser.parse_args(argv)
    if args.command == "stub-checkouts":
        for name, path in judge.write_stub_checkouts(args.directory).items():
            print(f"{name}: {path}")
        return 0
    try:
        evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
        validate("conformance_evidence", evidence)
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        message = error.message if isinstance(error, ValidationError) else str(error)
        print(f"judge {args.kind}: the evidence does not validate: {message}", file=sys.stderr)
        return 2
    checks = judge.judge_catalog(args.kind, evidence["catalog"])
    checks += judge.judge_episode(args.kind, evidence)
    return judge.report(args.kind, checks)


if __name__ == "__main__":
    sys.exit(main())
