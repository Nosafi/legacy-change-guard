#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.trigger_evals import evaluate_triggers


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate trigger decisions and lazy reference loading.")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--decisions", required=True)
    parser.add_argument("--skill-root", required=True)
    parser.add_argument("--output", help="Optional result JSON path; stdout is used by default.")
    args = parser.parse_args()
    report = evaluate_triggers(args.cases, args.decisions, args.skill_root)
    content = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8", newline="\n")
    else:
        print(content, end="")
    return 0 if report["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
