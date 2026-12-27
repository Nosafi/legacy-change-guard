"""Generate and execute isolated node:test guards."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

from .canonical import read_jsonl, sha256_json


HARNESS_VERSION = "1.0"
SIDES = ("baseline", "candidate", "falsification")


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _validate_case(case: dict[str, Any]) -> None:
    required = {"schema_version", "case_id", "interface", "target", "controls", "capture"}
    if not required <= set(case) or case["schema_version"] != "1.0":
        raise ValueError("invalid or unsupported case schema")
    if case["interface"] != "node_module" or case["target"].get("kind") != "function":
        raise ValueError("node:test stage 5 generator supports node_module function cases")
    module = case["target"].get("module")
    if not isinstance(module, str) or not module:
        raise ValueError("node_module case requires a module")
    pure = PurePosixPath(module)
    if pure.is_absolute() or ".." in pure.parts or "\\" in module or ":" in module:
        raise ValueError(f"unsafe module path: {module}")
    timeout = case["controls"].get("timeout_ms")
    if not isinstance(timeout, int) or timeout <= 0:
        raise ValueError("timeout_ms must be a positive integer")


def generate_guard(
    cases_path: str | Path,
    run_dir: str | Path,
    *,
    expected_results: str | Path | None = None,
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

    destination = Path(run_dir)
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty guard run directory: {destination}")
    guard_dir = destination / "guard"
    guard_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cases_path, destination / "cases.jsonl")
    if expected_results:
        shutil.copyfile(expected_results, destination / "expected.results.jsonl")

    template_dir = Path(__file__).resolve().parents[2] / "assets" / "node-test-runtime"
    for name in ("guard.test.mjs", "case-runner.mjs"):
        shutil.copyfile(template_dir / name, guard_dir / name)
    guard_hashes = {
        name: _file_hash(guard_dir / name)
        for name in ("guard.test.mjs", "case-runner.mjs")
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
    }
    (guard_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def run_guard(
    project_root: str | Path,
    run_dir: str | Path,
    side: str,
    *,
    run_id: str = "run-001",
    attempt: int = 1,
    append: bool = False,
    timeout_seconds: float | None = None,
) -> dict[str, Any]:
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

    results_path = run / f"{side}.results.jsonl"
    if results_path.exists() and not append:
        raise FileExistsError(f"refusing to overwrite results: {results_path}")
    summary_path = run / f"{side}.summary.json"
    log_path = run / "commands" / f"{side}.attempt-{attempt}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment.update({
        "LCG_PROJECT_ROOT": str(root),
        "LCG_RESULTS_PATH": str(results_path),
        "LCG_RUN_ID": run_id,
        "LCG_SIDE": side,
        "LCG_ATTEMPT": str(attempt),
        "LCG_APPEND": "1" if append else "0",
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

    log_path.write_text(
        f"command: {json.dumps(command, ensure_ascii=False)}\nexit_code: {return_code}\n"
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
