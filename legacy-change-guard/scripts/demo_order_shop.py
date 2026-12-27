#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path

from lcg.evidence import validate_evidence
from lcg.execution import baseline_is_unchanged
from lcg.workflow import add_limitation, candidate, load_state, prepare


DEMO = Path(__file__).resolve().parents[1] / "assets" / "demo-order-shop"
def assert_portable_artifacts(run_dir: Path, report: dict) -> None:
    for artifact in report["artifacts"]:
        path = run_dir / artifact["path"]
        if path.suffix not in {".json", ".jsonl", ".md", ".log", ".mjs"}:
            continue
        content = path.read_text(encoding="utf-8")
        if any(marker in content for marker in ("/tmp/", "/var/folders/", "/home/", "/Users/", "file:///")):
            raise RuntimeError(f"machine-specific path in evidence: {path}")
        if re.search(r"[A-Za-z]:\\\\", content):
            raise RuntimeError(f"Windows path in evidence: {path}")


INTERFACES = {
    "node_module": ("src/order.js", "module/"),
    "cli": ("src/cli.js", "cli/"),
    "http": ("src/server.js", "http/"),
    "react_dom": ("src/OrderPanel.js", "dom/"),
}


def run_cycle(
    interface: str,
    *,
    demo: Path = DEMO,
    regression: dict | None = None,
    output_dir: Path | None = None,
) -> dict:
    target, prefix = INTERFACES[interface]
    mutations = json.loads((demo / "cases/mutations.json").read_text(encoding="utf-8"))
    selected = []
    for mutation in mutations:
        target_case_ids = [case_id for case_id in mutation["target_case_ids"] if case_id.startswith(prefix)]
        if target_case_ids:
            selected.append({**mutation, "target_case_ids": target_case_ids})
    with tempfile.TemporaryDirectory(prefix="lcg-order-demo-") as temporary:
        root = Path(temporary) / "project"
        shutil.copytree(demo, root)
        mutation_path = root / "cases" / f"mutations.{interface}.json"
        mutation_path.write_text(json.dumps(selected), encoding="utf-8")
        run_dir = root / ".legacy-change-guard" / "runs" / interface
        prepared = prepare(
            root,
            root / "cases" / f"{interface}.jsonl",
            run_dir,
            interface=interface,
            target=target,
            mode="read-only",
            mutation_path=mutation_path,
        )
        if prepared["status"] != "AWAITING_CANDIDATE":
            raise RuntimeError(f"demo prepare failed for {interface}: {prepared}")
        state = load_state(run_dir)
        add_limitation(run_dir, "The synthetic demo intentionally has no initial characterization tests.")
        if regression:
            target_path = root / regression["path"]
            source = target_path.read_text(encoding="utf-8")
            if source.count(regression["find"]) != 1:
                raise RuntimeError(f"regression mutation does not match exactly once: {regression['control_id']}")
            target_path.write_text(source.replace(regression["find"], regression["replace"], 1), encoding="utf-8")
        result = candidate(run_dir)
        state = load_state(run_dir)
        baseline_unchanged = baseline_is_unchanged({
            "root": state["baseline_root"],
            "source_tree_sha256": state["baseline_tree_hash"],
        })
        report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        issues = validate_evidence(report, run_dir)
        if issues:
            raise RuntimeError(f"invalid demo evidence for {interface}: {issues}")
        expected = "REGRESSION_DETECTED" if regression else "OBSERVED_EQUIVALENT"
        if result["status"] != expected:
            raise RuntimeError(f"demo {interface} returned {result['status']}, expected {expected}")
        if not baseline_unchanged:
            raise RuntimeError(f"demo baseline changed for {interface}")
        if output_dir:
            if output_dir.exists():
                raise FileExistsError(f"refusing to overwrite reference evidence: {output_dir}")
            shutil.copytree(
                run_dir,
                output_dir,
                ignore=shutil.ignore_patterns("workflow-state.json"),
            )
            copied_report = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
            copied_issues = validate_evidence(copied_report, output_dir)
            if copied_issues:
                raise RuntimeError(f"reference evidence is not portable: {copied_issues}")
            assert_portable_artifacts(output_dir, copied_report)
        shutil.rmtree(Path(state["baseline_root"]).parent, ignore_errors=True)
        return {"result": result, "report": report, "baseline_unchanged": baseline_unchanged}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run or verify the synthetic order-shop behavior-guard demo.")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate")
    generate.add_argument("--output", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--expected", required=True)
    args = parser.parse_args()

    if args.command == "generate":
        output = Path(args.output)
        if output.exists() and any(output.iterdir()):
            raise FileExistsError(f"refusing to overwrite reference directory: {output}")
        results = {
            interface: run_cycle(interface, output_dir=output / interface)["result"]["status"]
            for interface in INTERFACES
        }
    else:
        results = {}
        for interface in INTERFACES:
            report_path = Path(args.expected) / interface / "report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            issues = validate_evidence(report, report_path.parent)
            if issues:
                raise RuntimeError(f"invalid reference evidence for {interface}: {issues}")
            assert_portable_artifacts(report_path.parent, report)
            results[interface] = report["status"]
    print(json.dumps({"interfaces": results, "baseline_unchanged": True}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
