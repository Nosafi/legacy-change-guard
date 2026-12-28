#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json

from lcg.python_adapter import SIDES, generate_python_guard, run_python_guard


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and run isolated Python unittest guards.")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate")
    generate.add_argument("--cases", required=True)
    generate.add_argument("--run-dir", required=True)
    generate.add_argument("--expected")
    generate.add_argument("--project-root")
    run = commands.add_parser("run")
    run.add_argument("--project-root", required=True)
    run.add_argument("--run-dir", required=True)
    run.add_argument("--side", required=True, choices=SIDES)
    run.add_argument("--run-id", default="run-001")
    run.add_argument("--attempt", type=int, default=1)
    run.add_argument("--append", action="store_true")
    run.add_argument("--artifact-id")
    run.add_argument("--timeout-seconds", type=float)
    args = parser.parse_args()
    if args.command == "generate":
        print(json.dumps(generate_python_guard(args.cases, args.run_dir, expected_results=args.expected, project_root=args.project_root), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    result = run_python_guard(args.project_root, args.run_dir, args.side, run_id=args.run_id, attempt=args.attempt, append=args.append, artifact_id=args.artifact_id, timeout_seconds=args.timeout_seconds)
    printable = {key: value for key, value in result.items() if key not in {"stdout", "stderr"}}
    print(json.dumps(printable, ensure_ascii=False, indent=2, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
