#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.workflow import approve, candidate, decline, load_state, prepare, retry


def _print(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description="Permission-gated legacy behavior-guard workflow.")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("prepare")
    start.add_argument("--root", required=True)
    start.add_argument("--cases", required=True)
    start.add_argument("--run-dir", required=True)
    start.add_argument("--interface", required=True)
    start.add_argument("--target")
    start.add_argument("--mode", choices=("full", "guard-only", "read-only"), required=True)
    start.add_argument("--adapter", choices=("auto", "javascript-typescript", "python"), default="auto")
    start.add_argument("--mutation", required=True)
    start.add_argument("--baseline-dir")
    start.add_argument("--language", choices=("en", "ru"), default="en")
    start.add_argument("--intentional-changes")
    permit = commands.add_parser("approve")
    permit.add_argument("--run-dir", required=True)
    permit.add_argument("--action", required=True, choices=("source_edit", "dependency_install", "lockfile", "intentional_diff"))
    permit.add_argument("--approval-id", required=True)
    permit.add_argument("--scope", required=True)
    permit.add_argument("--files", nargs="*", default=[])
    permit.add_argument("--command", dest="approval_command")
    evaluate = commands.add_parser("candidate")
    evaluate.add_argument("--run-dir", required=True)
    again = commands.add_parser("retry")
    again.add_argument("--run-dir", required=True)
    again.add_argument("--attempt", type=int, required=True)
    again.add_argument("--reason", required=True)
    stop = commands.add_parser("decline")
    stop.add_argument("--run-dir", required=True)
    stop.add_argument("--reason", required=True)
    status = commands.add_parser("status")
    status.add_argument("--run-dir", required=True)
    args = parser.parse_args()

    try:
        if args.command == "prepare":
            intentional = json.loads(Path(args.intentional_changes).read_text(encoding="utf-8")) if args.intentional_changes else []
            result = prepare(
                args.root,
                args.cases,
                args.run_dir,
                interface=args.interface,
                target=args.target,
                mode=args.mode,
                mutation_path=args.mutation,
                baseline_dir=args.baseline_dir,
                language=args.language,
                intentional_changes=intentional,
                adapter=args.adapter,
            )
            _print(result)
            return 0 if result["status"] in {"AWAITING_SOURCE_APPROVAL", "AWAITING_CANDIDATE", "NOT_RUN"} else 1
        if args.command == "approve":
            result = approve(
                args.run_dir,
                action=args.action,
                approval_id=args.approval_id,
                scope=args.scope,
                files=args.files,
                command=args.approval_command,
            )
            _print(result)
            return 0 if result["status"] == "AWAITING_SOURCE_APPROVAL" else 1
        if args.command == "candidate":
            result = candidate(args.run_dir)
            _print(result)
            return 0 if result["status"] == "OBSERVED_EQUIVALENT" else 1
        if args.command == "retry":
            result = retry(args.run_dir, attempt=args.attempt, reason=args.reason)
            _print(result)
            return 0 if result["status"] == "OBSERVED_EQUIVALENT" else 1
        if args.command == "decline":
            result = decline(args.run_dir, args.reason)
            _print(result)
            return 1
        state = load_state(args.run_dir)
        _print({
            "run_id": state["run_id"],
            "mode": state["mode"],
            "status": state["status"],
            "guard_valid": state["guard"]["valid"],
            "changed_files": state.get("changed_files", []),
        })
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        _print({"status": "INCONCLUSIVE", "error": str(exc)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
