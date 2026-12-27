#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from demo_order_shop import assert_portable_artifacts
from lcg.evidence import validate_evidence
from lcg.execution import baseline_is_unchanged
from lcg.workflow import candidate, load_state, prepare


SOURCE = Path(__file__).resolve().parents[1] / "assets" / "oss" / "big.js"
BEFORE = "P.abs = function () {\n    var x = new this.constructor(this);\n    x.s = 1;\n    return x;\n  };"
AFTER = "P.abs = function () {\n    var x = new this.constructor(this);\n    if (x.s < 0) x.s = 1;\n    return x;\n  };"


def run_oss_cycle(*, source: Path = SOURCE, output_dir: Path | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix="lcg-oss-bigjs-") as temporary:
        root = Path(temporary) / "project"
        shutil.copytree(source, root)
        run_dir = root / ".legacy-change-guard" / "runs" / "oss-refactor"
        prepared = prepare(
            root,
            root / "guard-cases.jsonl",
            run_dir,
            interface="node_module",
            target="big.js",
            mode="read-only",
            mutation_path=root / "guard-mutations.json",
        )
        if prepared["status"] != "AWAITING_CANDIDATE":
            raise RuntimeError(f"OSS prepare failed: {prepared}")
        target = root / "big.js"
        text = target.read_text(encoding="utf-8")
        if text.count(BEFORE) != 1:
            raise RuntimeError("P.abs refactor target is missing or ambiguous")
        target.write_text(text.replace(BEFORE, AFTER, 1), encoding="utf-8")
        result = candidate(run_dir)
        if result["status"] != "OBSERVED_EQUIVALENT":
            raise RuntimeError(f"OSS refactor returned {result['status']}")
        state = load_state(run_dir)
        if not baseline_is_unchanged({"root": state["baseline_root"], "source_tree_sha256": state["baseline_tree_hash"]}):
            raise RuntimeError("OSS baseline changed")
        report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        issues = validate_evidence(report, run_dir)
        if issues:
            raise RuntimeError(f"invalid OSS evidence: {issues}")
        if output_dir:
            if output_dir.exists():
                raise FileExistsError(f"refusing to overwrite OSS evidence: {output_dir}")
            shutil.copytree(run_dir, output_dir, ignore=shutil.ignore_patterns("workflow-state.json"))
            copied = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
            copied_issues = validate_evidence(copied, output_dir)
            if copied_issues:
                raise RuntimeError(f"invalid portable OSS evidence: {copied_issues}")
            assert_portable_artifacts(output_dir, copied)
        shutil.rmtree(Path(state["baseline_root"]).parent, ignore_errors=True)
        return {"result": result, "report": report}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run or verify the pinned big.js OSS refactoring scenario.")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate")
    generate.add_argument("--output", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--expected", required=True)
    args = parser.parse_args()
    if args.command == "generate":
        result = run_oss_cycle(output_dir=Path(args.output))["result"]
    else:
        report_path = Path(args.expected) / "report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        issues = validate_evidence(report, report_path.parent)
        if issues:
            raise RuntimeError(f"invalid OSS reference evidence: {issues}")
        assert_portable_artifacts(report_path.parent, report)
        result = {"status": report["status"]}
    print(json.dumps({"status": result["status"], "client": "Kimi Code", "baseline_unchanged": True}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
