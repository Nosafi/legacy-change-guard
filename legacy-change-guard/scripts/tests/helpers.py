from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from lcg.canonical import sha256_json, write_jsonl
from lcg.comparer import compare_result_sets
from lcg.reporting import write_reports


def make_case(case_id: str = "order/rounding") -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "case_id": case_id,
        "interface": "node_module",
        "target": {
            "module": "src/order.js",
            "export": "calculateOrder",
            "kind": "function",
            "args": [],
        },
        "controls": {
            "timeout_ms": 1000,
            "timezone": "UTC",
            "locale": "en-US",
            "random_seed": 7,
            "fake_time": "2025-01-01T00:00:00.000Z",
            "network": {"mode": "deny", "routes": []},
            "filesystem": {"reads": [], "writes": []},
        },
        "capture": {"stdout": True, "stderr": True, "output_files": [], "http_headers": []},
    }


def observation(value: Any) -> dict[str, Any]:
    return {
        "outcome": {"type": "return", "value": value},
        "stdout": "",
        "stderr": "",
        "exit_code": None,
        "output_files": [],
        "http": None,
        "dom": None,
    }


def make_result(
    case: dict[str, Any],
    side: str,
    value: Any = None,
    *,
    attempt: int = 1,
    sequence: int = 0,
    status: str = "COMPLETED",
    run_id: str = "run-001",
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "run_id": run_id,
        "case_id": case["case_id"],
        "case_sha256": sha256_json(case),
        "side": side,
        "attempt": attempt,
        "sequence": sequence,
        "execution": {
            "status": status,
            "started_at": "2025-01-01T00:00:01.000Z",
            "duration_ms": 1,
            "exit_code": 0 if status == "COMPLETED" else 1,
            "timed_out": status == "TIMEOUT",
        },
        "observation": observation(value) if status == "COMPLETED" else None,
        "environment": {
            "runtime": "node",
            "runtime_version": "20.11.0",
            "platform": "test",
            "timezone": "UTC",
            "locale": "en-US",
            "random_seed": 7,
            "fake_time": "2025-01-01T00:00:00.000Z",
            "harness_version": "1.0",
        },
        "error": None,
    }


def proven_falsification() -> dict[str, Any]:
    return {
        "required": True,
        "controls": [{
            "control_id": "rounding-mutation",
            "description": "Change rounding in a temporary copy",
            "mutation_hash": "9" * 64,
            "target_case_ids": ["order/rounding"],
            "detected": True,
            "status": "DETECTED",
            "evidence": ["cmd-falsification", "falsification.results.jsonl"],
        }],
    }


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def create_evidence_run(root: Path, language: str = "en") -> dict[str, Any]:
    root.mkdir(parents=True, exist_ok=True)
    (root / "guard").mkdir(exist_ok=True)
    (root / "commands").mkdir(exist_ok=True)
    case = make_case()
    baseline = [make_result(case, "baseline", {"total": 53.97})]
    candidate = [make_result(case, "candidate", {"total": 53.97})]
    falsification_results = [make_result(case, "falsification", {"total": 53.98})]
    write_jsonl(root / "cases.jsonl", [case])
    write_jsonl(root / "baseline.results.jsonl", baseline)
    write_jsonl(root / "candidate.results.jsonl", candidate)
    write_jsonl(root / "falsification.results.jsonl", falsification_results)
    (root / "guard/order.test.mjs").write_text("import test from 'node:test';\n", encoding="utf-8")
    for side in ("baseline", "candidate", "falsification"):
        (root / f"commands/{side}.log").write_text(f"{side} log\n", encoding="utf-8")

    falsification = proven_falsification()
    diff = compare_result_sets(
        [case], baseline, candidate, falsification=falsification, guard_valid=True
    )
    (root / "diff.json").write_text(
        json.dumps(diff, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    artifact_paths = [
        "cases.jsonl",
        "guard/order.test.mjs",
        "baseline.results.jsonl",
        "candidate.results.jsonl",
        "falsification.results.jsonl",
        "commands/baseline.log",
        "commands/candidate.log",
        "commands/falsification.log",
        "diff.json",
    ]
    evidence = {
        "schema_version": "1.0",
        "run_id": "run-001",
        "created_at": "2025-01-01T00:10:00.000Z",
        "language": language,
        "status": diff["status"],
        "project": {
            "root": ".",
            "package_manager": "npm",
            "node_version": "20.11.0",
            "python_version": "3.12.1",
            "git": {"present": False, "head": None, "dirty": None},
        },
        "baseline": {
            "source": "working_tree",
            "tree_hash": "e" * 64,
            "immutable_copy": True,
            "created_at": "2025-01-01T00:00:00.000Z",
            "includes_uncommitted": False,
        },
        "candidate": {"tree_hash": "f" * 64},
        "guard": {
            "harness_version": "1.0",
            "cases_sha256": _file_hash(root / "cases.jsonl"),
            "guard_sha256": _file_hash(root / "guard/order.test.mjs"),
            "frozen": True,
            "valid": True,
            "history": [],
        },
        "cases": diff["cases"],
        "commands": [
            {
                "id": f"cmd-{side}",
                "purpose": "falsification" if side == "falsification" else "guard",
                "side": side,
                "argv": ["node", "--test", ".legacy-change-guard/guard/order.test.mjs"],
                "cwd": ".",
                "env": {"TZ": "UTC"},
                "started_at": "2025-01-01T00:00:01.000Z",
                "duration_ms": 10,
                "exit_code": 1 if side == "falsification" else 0,
                "timed_out": False,
                "log": f"commands/{side}.log",
            }
            for side in ("baseline", "falsification", "candidate")
        ],
        "existing_tests": {"status": "NOT_RUN", "command_ids": []},
        "comparisons": diff["comparisons"],
        "falsification": falsification,
        "approvals": [{
            "id": "approval-source-1",
            "action": "source_edit",
            "scope": "Refactor calculateOrder",
            "confirmed_at": "2025-01-01T00:03:00.000Z",
        }],
        "intentional_changes": [],
        "limitations": ["Existing project tests were not run."],
        "residual_risks": ["Equivalence is limited to order/rounding."],
        "artifacts": [
            {"path": path, "sha256": _file_hash(root / path), "required": True}
            for path in artifact_paths
        ],
    }
    return write_reports(evidence, root)
