"""Generate and execute isolated node:test guards."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from .canonical import read_jsonl, sha256_json
from .dom_dependencies import detect_dom_environment
from .execution import copy_project, existing_node_arguments
from .inventory import inventory_repository


HARNESS_VERSION = "1.0"
SIDES = ("baseline", "candidate", "falsification")


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _validate_case(case: dict[str, Any]) -> None:
    required = {"schema_version", "case_id", "interface", "target", "controls", "capture"}
    if not required <= set(case) or case["schema_version"] != "1.0":
        raise ValueError("invalid or unsupported case schema")
    interface = case["interface"]
    target = case["target"]
    if interface == "node_module":
        if target.get("kind") not in {"function", "class_method", "constructor"}:
            raise ValueError("node_module case requires function, class_method, or constructor kind")
        entry = target.get("module")
        if target.get("kind") == "class_method" and not isinstance(target.get("method"), str):
            raise ValueError("class_method case requires a method")
    elif interface == "cli":
        entry = target.get("entry")
        if not isinstance(target.get("cwd", "."), str) or not isinstance(target.get("env", {}), dict):
            raise ValueError("cli cwd/env are invalid")
    elif interface == "http":
        entry = target.get("module")
        if target.get("transport") not in {"in_process", "loopback"}:
            raise ValueError("http transport must be in_process or loopback")
        if not isinstance(target.get("method"), str) or not isinstance(target.get("path"), str):
            raise ValueError("http case requires method and path")
        if not isinstance(case["capture"].get("http_headers"), list):
            raise ValueError("http capture headers must be an allowlist")
    elif interface == "react_dom":
        entry = target.get("module")
        if not isinstance(target.get("props", {}), dict) or not isinstance(target.get("events"), list):
            raise ValueError("react_dom case requires props and a declarative events array")
    else:
        raise ValueError("unsupported case interface")
    if not isinstance(entry, str) or not entry:
        raise ValueError("case requires a module or CLI entry")
    pure = PurePosixPath(entry)
    if pure.is_absolute() or ".." in pure.parts or "\\" in entry or ":" in entry:
        raise ValueError(f"unsafe module path: {entry}")
    timeout = case["controls"].get("timeout_ms")
    if not isinstance(timeout, int) or timeout <= 0:
        raise ValueError("timeout_ms must be a positive integer")


def generate_guard(
    cases_path: str | Path,
    run_dir: str | Path,
    *,
    expected_results: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    cases = read_jsonl(cases_path)
    case_ids = set()
    for case in cases:
        _validate_case(case)
        if case["case_id"] in case_ids:
            raise ValueError(f"duplicate case_id {case['case_id']}")
        case_ids.add(case["case_id"])

    expected = read_jsonl(expected_results) if expected_results else []
    if any(record.get("side") != "baseline" for record in expected):
        raise ValueError("expected results must contain baseline records")
    typescript_cases = any(
        case["target"].get(field, "").endswith((".ts", ".tsx", ".mts", ".cts"))
        for case in cases for field in ("module", "entry")
    )
    if typescript_cases and not project_root:
        raise ValueError("TypeScript cases require project_root to verify the existing toolchain")
    node_args = existing_node_arguments(project_root, cases) if project_root else []
    react_cases = any(case["interface"] == "react_dom" for case in cases)
    if react_cases and not project_root:
        raise ValueError("react_dom cases require project_root to verify existing DOM dependencies")
    dom_environment = detect_dom_environment(project_root) if react_cases else None

    destination = Path(run_dir)
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty guard run directory: {destination}")
    guard_dir = destination / "guard"
    guard_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cases_path, destination / "cases.jsonl")
    if expected_results:
        shutil.copyfile(expected_results, destination / "expected.results.jsonl")

    template_dir = Path(__file__).resolve().parents[2] / "assets" / "node-test-runtime"
    runtime_files = ("guard.test.mjs", "case-runner.mjs", "mock-bootstrap.mjs")
    for name in runtime_files:
        shutil.copyfile(template_dir / name, guard_dir / name)
    guard_hashes = {
        name: _file_hash(guard_dir / name)
        for name in runtime_files
    }
    manifest = {
        "schema_version": "1.0",
        "harness_version": HARNESS_VERSION,
        "planned_cases": len(cases),
        "case_sha256": {case["case_id"]: sha256_json(case) for case in cases},
        "cases_file_sha256": _file_hash(destination / "cases.jsonl"),
        "guard_files_sha256": guard_hashes,
        "guard_sha256": sha256_json(guard_hashes),
        "expected_results": bool(expected_results),
        "node_args": node_args,
        "dom_environment": dom_environment,
    }
    (guard_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def _run_guard_direct(
    project_root: str | Path,
    run_dir: str | Path,
    side: str,
    *,
    run_id: str = "run-001",
    attempt: int = 1,
    append: bool = False,
    timeout_seconds: float | None = None,
    artifact_id: str | None = None,
) -> dict[str, Any]:
    if artifact_id is not None and not re.fullmatch(r"[A-Za-z0-9._-]+", artifact_id):
        raise ValueError("artifact_id must contain only letters, digits, dot, underscore, and hyphen")
    if side not in SIDES:
        raise ValueError(f"side must be one of {SIDES}")
    if attempt < 1:
        raise ValueError("attempt must be positive")
    root = Path(project_root).resolve()
    run = Path(run_dir).resolve()
    guard_script = run / "guard" / "guard.test.mjs"
    if not root.is_dir() or not guard_script.is_file():
        raise ValueError("project root or generated guard is missing")
    if side in {"candidate", "falsification"} and not (run / "expected.results.jsonl").is_file():
        raise ValueError(f"{side} execution requires frozen expected baseline results")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required to execute node:test guards")

    artifact_stem = side if artifact_id is None else f"{side}.{artifact_id}"
    results_path = run / f"{artifact_stem}.results.jsonl"
    if results_path.exists() and not append:
        raise FileExistsError(f"refusing to overwrite results: {results_path}")
    summary_path = run / f"{artifact_stem}.summary.json"
    log_path = run / "commands" / f"{artifact_stem}.attempt-{attempt}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment.update({
        "LCG_PROJECT_ROOT": str(root),
        "LCG_RESULTS_PATH": str(results_path),
        "LCG_RUN_ID": run_id,
        "LCG_SIDE": side,
        "LCG_ATTEMPT": str(attempt),
        "LCG_APPEND": "1" if append else "0",
        "LCG_ARTIFACT_STEM": artifact_stem,
    })
    command = [node, "--test", str(guard_script)]
    cases = read_jsonl(run / "cases.jsonl")
    if timeout_seconds is None:
        case_budget = sum(case["controls"]["timeout_ms"] / 1000 + 5 for case in cases)
        timeout_seconds = max(30, case_budget + 15)
    process_options: dict[str, Any] = {}
    if os.name == "nt":
        process_options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        process_options["start_new_session"] = True
    process = subprocess.Popen(
        command,
        cwd=root,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        **process_options,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout_seconds)
        return_code = process.returncode
        timed_out = False
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                check=False,
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = process.communicate()
        return_code = 124
        timed_out = True

    display_command = ["node", "--test", f".legacy-change-guard/runs/{run.name}/guard/guard.test.mjs"]
    log_path.write_text(
        f"command: {json.dumps(display_command, ensure_ascii=False)}\nexit_code: {return_code}\n"
        f"timed_out: {str(timed_out).lower()}\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}",
        encoding="utf-8",
        newline="\n",
    )
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    else:
        summary = {
            "planned_cases": len(cases),
            "actual_cases": 0,
            "completed_cases": 0,
            "failed_cases": 0,
            "timeout_cases": 0,
        }
    valid_counts = (
        summary.get("planned_cases") == len(cases)
        and summary.get("planned_cases", 0) > 0
        and summary.get("actual_cases") == len(cases)
        and summary.get("completed_cases") == len(cases)
    )
    exit_code = return_code if return_code != 0 else 0 if valid_counts and not timed_out else 1
    return {
        "argv": command,
        "exit_code": exit_code,
        "process_exit_code": return_code,
        "timed_out": timed_out,
        "stdout": stdout,
        "stderr": stderr,
        "log": str(log_path),
        "results": str(results_path),
        "summary": summary,
        "valid_counts": valid_counts,
    }


def run_guard(
    project_root: str | Path,
    run_dir: str | Path,
    side: str,
    *,
    run_id: str = "run-001",
    attempt: int = 1,
    append: bool = False,
    timeout_seconds: float | None = None,
    artifact_id: str | None = None,
) -> dict[str, Any]:
    source = Path(project_root).resolve()
    before = inventory_repository(source)["source_tree_sha256"]
    with tempfile.TemporaryDirectory(prefix="lcg-execution-") as temporary:
        execution_root = copy_project(source, Path(temporary) / "project")
        result = _run_guard_direct(
            execution_root,
            run_dir,
            side,
            run_id=run_id,
            attempt=attempt,
            append=append,
            timeout_seconds=timeout_seconds,
            artifact_id=artifact_id,
        )
    after = inventory_repository(source)["source_tree_sha256"]
    result["source_tree_sha256_before"] = before
    result["source_tree_sha256_after"] = after
    result["project_root_unchanged"] = before == after
    if before != after:
        result["exit_code"] = 1
        result["valid_counts"] = False
        result["source_mutation_detected"] = True
    return result
