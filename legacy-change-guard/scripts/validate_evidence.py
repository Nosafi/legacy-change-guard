#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.canonical import CanonicalizationError, loads
from lcg.evidence import is_success_status, validate_evidence


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate evidence integrity and recompute its status.")
    parser.add_argument("report", help="Path to report.json.")
    parser.add_argument("--base-dir", help="Artifact directory; defaults to the report directory.")
    args = parser.parse_args()
    source = Path(args.report)
    base = Path(args.base_dir) if args.base_dir else source.parent
    try:
        evidence = loads(source.read_text(encoding="utf-8"))
        issues = validate_evidence(evidence, base)
    except (OSError, CanonicalizationError, KeyError, TypeError, AttributeError) as exc:
        issues = [str(exc)]
        evidence = {"status": "INCONCLUSIVE"}
    print(json.dumps({
        "valid": not issues,
        "status": evidence.get("status", "INCONCLUSIVE"),
        "behavioral_success": is_success_status(evidence.get("status")) if not issues else False,
        "issues": issues,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
