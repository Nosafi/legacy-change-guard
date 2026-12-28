#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.python_preflight import PYTHON_INTERFACES, run_python_preflight


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Python adapter preflight.")
    parser.add_argument("--root", required=True)
    parser.add_argument("--interface", choices=PYTHON_INTERFACES)
    parser.add_argument("--target")
    parser.add_argument("--output")
    args = parser.parse_args()
    result = run_python_preflight(args.root, interface=args.interface, target=args.target)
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
