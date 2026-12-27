#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.inventory import inventory_repository


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect a repository without modifying it.")
    parser.add_argument("--root", default=".", help="Repository root; output paths remain relative.")
    parser.add_argument("--output", help="Optional JSON output path outside strict preflight.")
    args = parser.parse_args()
    result = inventory_repository(args.root)
    content = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8", newline="\n")
    else:
        print(content, end="")
    return 0 if result["status"] == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
