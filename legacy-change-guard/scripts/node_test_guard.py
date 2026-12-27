#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.dom_dependencies import DomDependencyError
from lcg.execution import TypeScriptToolchainError
from lcg.node_test_adapter import SIDES, generate_guard, run_guard


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and run isolated node:test behavior guards.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    generate = subcommands.add_parser("generate", help="Create a new guard-owned run directory.")
    generate.add_argument("--cases", required=True)
    generate.add_argument("--run-dir", required=True)
    generate.add_argument("--expected", help="Optional frozen baseline results for candidate/falsification checks.")
    generate.add_argument("--project-root", help="Required for TypeScript cases to verify the existing toolchain.")
    run = subcommands.add_parser("run", help="Execute generated guard tests without running existing project tests.")
    run.add_argument("--project-root", required=True)
    run.add_argument("--run-dir", required=True)
    run.add_argument("--side", required=True, choices=SIDES)
    run.add_argument("--run-id", default="run-001")
    run.add_argument("--attempt", type=int, default=1)
    run.add_argument("--append", action="store_true", help="Append another attempt instead of refusing existing results.")
    run.add_argument("--timeout-seconds", type=float)
    run.add_argument("--artifact-id", help="Optional suffix for independent falsification artifacts.")
    args = parser.parse_args()

    if args.command == "generate":
        try:
            manifest = generate_guard(
                args.cases, args.run_dir, expected_results=args.expected, project_root=args.project_root
            )
        except DomDependencyError as exc:
            print(json.dumps({
                "status": "INCONCLUSIVE",
                "code": "DOM_DEPENDENCY_MISSING",
                "message": str(exc),
                "missing": exc.missing,
                "required_action": exc.required_action,
            }, ensure_ascii=False, indent=2, sort_keys=True))
            return 1
        except TypeScriptToolchainError as exc:
            print(json.dumps({
                "status": "INCONCLUSIVE",
                "code": "TYPESCRIPT_TOOLCHAIN_MISSING",
                "message": str(exc),
            }, ensure_ascii=False, indent=2, sort_keys=True))
            return 1
        print(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    result = run_guard(
        args.project_root,
        args.run_dir,
        args.side,
        run_id=args.run_id,
        attempt=args.attempt,
        append=args.append,
        timeout_seconds=args.timeout_seconds,
        artifact_id=args.artifact_id,
    )
    printable = {key: value for key, value in result.items() if key not in {"stdout", "stderr"}}
    print(json.dumps(printable, ensure_ascii=False, indent=2, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
