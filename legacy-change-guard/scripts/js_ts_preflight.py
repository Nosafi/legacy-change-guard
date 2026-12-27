#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.js_ts_preflight import INTERFACES, run_preflight


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only JavaScript/TypeScript adapter preflight.")
    parser.add_argument("--root", default=".", help="Standalone package root.")
    parser.add_argument("--interface", choices=INTERFACES, help="Explicit public boundary when inference is ambiguous.")
    parser.add_argument("--target", help="Project-relative public entry file.")
    parser.add_argument("--skip-runtime-check", action="store_true", help="Detection-only check; execution still requires Node.js.")
    parser.add_argument("--output", help="Optional JSON output path; stdout is used by default.")
    args = parser.parse_args()
    result = run_preflight(
        args.root,
        interface=args.interface,
        target=args.target,
        check_runtime=not args.skip_runtime_check,
    )
    content = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8", newline="\n")
    else:
        print(content, end="")
    return 0 if result["status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
