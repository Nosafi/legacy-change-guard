#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.canonical import CanonicalizationError, loads
from lcg.evidence import EvidenceValidationError, is_success_status
from lcg.reporting import write_reports


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate validated Markdown and JSON evidence reports.")
    parser.add_argument("evidence", help="Input evidence JSON; report.md hash is generated automatically.")
    parser.add_argument("--output-dir", help="Artifact/run directory; defaults to the evidence file directory.")
    args = parser.parse_args()
    source = Path(args.evidence)
    output = Path(args.output_dir) if args.output_dir else source.parent
    try:
        evidence = loads(source.read_text(encoding="utf-8"))
        result = write_reports(evidence, output)
    except (OSError, CanonicalizationError, EvidenceValidationError, KeyError, TypeError) as exc:
        parser.exit(1, f"report generation failed: {exc}\n")
    print(json.dumps({
        "run_id": result["run_id"],
        "status": result["status"],
        "behavioral_success": is_success_status(result["status"]),
        "report_json": str(output / "report.json"),
        "report_markdown": str(output / "report.md"),
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
