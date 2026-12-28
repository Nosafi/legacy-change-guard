from __future__ import annotations

import random
import sys
import time
from pathlib import Path


def main():
    input_value = sys.stdin.read()
    args = sys.argv[1:]
    print(f"cli:{','.join(args)}:{input_value}")
    print(f"cli-stderr:{','.join(args)}", file=sys.stderr)
    if "--write" in args:
        Path("result.txt").write_text(f"time:{int(time.time())};random:{random.random()};input:{input_value}\n", encoding="utf-8")
    if "--never" in args:
        time.sleep(3600)
    if "--fail" in args:
        return 7
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
