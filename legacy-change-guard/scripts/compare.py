#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.canonical import CanonicalizationError, read_jsonl
from lcg.comparer import ComparisonInputError, compare_result_sets


def _load_json(path: str | None) -> dict | None:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare baseline and candidate JSONL observations.")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--falsification", help="Falsification object or a complete evidence JSON.")
    parser.add_argument("--intentional-changes", help="JSON array of explicitly approved changes.")
    parser.add_argument("--guard-valid", action="store_true", help="Assert a separately verified, unchanged guard.")
    parser.add_argument("--guard-invalidated", action="store_true", help="Mark a previously proven guard as changed without new proof.")
    parser.add_argument("--not-run", action="store_true", help="Explicit user stop before candidate execution.")
    parser.add_argument("--output", help="Write diff JSON here instead of stdout.")
    args = parser.parse_args()

    falsification_document = _load_json(args.falsification)
    falsification = falsification_document
    guard_valid = args.guard_valid or None
    guard_invalidated = args.guard_invalidated
    if isinstance(falsification_document, dict):
        guard_invalidated = guard_invalidated or bool(falsification_document.get("guard", {}).get("history"))
        if "falsification" in falsification_document:
            falsification = falsification_document["falsification"]
            if falsification_document.get("guard", {}).get("valid") is True:
                guard_valid = True

    try:
        result = compare_result_sets(
            read_jsonl(args.cases),
            read_jsonl(args.baseline),
            read_jsonl(args.candidate),
            falsification=falsification,
            intentional_changes=_load_json(args.intentional_changes) or [],
            guard_valid=guard_valid,
            guard_invalidated=guard_invalidated,
            not_run=args.not_run,
        )
    except (CanonicalizationError, ComparisonInputError, OSError, json.JSONDecodeError) as exc:
        parser.exit(2, f"comparison input error: {exc}\n")

    content = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8", newline="\n")
    else:
        print(content, end="")
    return 0 if result["status"] == "OBSERVED_EQUIVALENT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
