"""Generate and execute isolated Python unittest guards."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from .canonical import read_jsonl, sha256_json
from .execution import copy_project
from .inventory import inventory_repository


HARNESS_VERSION = "1.0"
SIDES = ("baseline", "candidate", "falsification")


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _validate_case(case: dict[str, Any]) -> None:
    if case.get("schema_version") != "1.0" or not case.get("case_id"):
        raise ValueError("invalid Python case schema")
    if case.get("interface") not in {"python_module", "cli", "http"}:
        raise ValueError("Python adapter supports python_module, cli, and http")
    target = case["target"]
    entry = target.get("module") if case["interface"] in {"python_module", "http"} else target.get("entry")
    if not isinstance(entry, str) or not entry:
        raise ValueError("Python case requires module or entry")
    pure = PurePosixPath(entry)
    if pure.is_absolute() or ".." in pure.parts or "\\" in entry or ":" in entry:
        raise ValueError(f"unsafe Python path: {entry}")
    if not isinstance(case.get("controls", {}).get("timeout_ms"), int) or case["controls"]["timeout_ms"] <= 0:
        raise ValueError("timeout_ms must be positive")


def generate_python_guard(
    cases_path: str | Path,
    run_dir: str | Path,
    *,
    expected_results: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    cases = read_jsonl(cases_path)
    identifiers = set()
    for case in cases:
        _validate_case(case)
        if case["case_id"] in identifiers:
            raise ValueError(f"duplicate case_id {case['case_id']}")
        identifiers.add(case["case_id"])
    expected = read_jsonl(expected_results) if expected_results else []
    if any(record.get("side") != "baseline" for record in expected):
        raise ValueError("expected results must contain baseline records")
    destination = Path(run_dir)
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"refusing to overwrite Python guard directory: {destination}")
    guard_dir = destination / "guard"
    guard_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cases_path, destination / "cases.jsonl")
    if expected_results:
        shutil.copyfile(expected_results, destination / "expected.results.jsonl")
    runtime_dir = Path(__file__).resolve().parents[2] / "assets" / "python-runtime"
    files = {}
    for name in ("guard_test.py", "case_runner.py", "sitecustomize.py"):
        shutil.copyfile(runtime_dir / name, guard_dir / name)
        files[name] = _file_hash(guard_dir / name)
    manifest = {
        "schema_version": "1.0",
        "harness_version": HARNESS_VERSION,
        "planned_cases": len(cases),
        "case_sha256": {case["case_id"]: sha256_json(case) for case in cases},
        "cases_file_sha256": _file_hash(destination / "cases.jsonl"),
        "guard_files_sha256": files,
        "guard_sha256": sha256_json(files),
        "expected_results": bool(expected_results),
        "adapter": "python",
    }
    (guard_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return manifest


def _run_direct(
    project_root: Path,
    run_dir: Path,
    side: str,
    run_id: str,
    attempt: int,
    append: bool,
    artifact_id: str | None,
    timeout_seconds: float | None,
) -> dict[str, Any]:
    if side not in SIDES:
        raise ValueError(f"side must be one of {SIDES}")
    if artifact_id is not None and not re.fullmatch(r"[A-Za-z0-9._-]+", artifact_id):
        raise ValueError("invalid artifact_id")
    guard = run_dir / "guard" / "guard_test.py"
    if not guard.is_file():
        raise ValueError("generated Python guard is missing")
    if side in {"candidate", "falsification"} and not (run_dir / "expected.results.jsonl").is_file():
        raise ValueError(f"{side} execution requires expected baseline results")
    stem = side if artifact_id is None else f"{side}.{artifact_id}"
    results_path = run_dir / f"{stem}.results.jsonl"
    if results_path.exists() and not append:
        raise FileExistsError(f"refusing to overwrite results: {results_path}")
    if not append:
        results_path.write_text("", encoding="utf-8")
    environment = os.environ.copy()
    environment.update({
        "LCG_PROJECT_ROOT": str(project_root), "LCG_RESULTS_PATH": str(results_path),
        "LCG_RUN_ID": run_id, "LCG_SIDE": side, "LCG_ATTEMPT": str(attempt),
        "LCG_ARTIFACT_STEM": stem,
    })
    cases = read_jsonl(run_dir / "cases.jsonl")
    timeout = timeout_seconds if timeout_seconds is not None else max(30, sum(case["controls"]["timeout_ms"] / 1000 + 5 for case in cases) + 15)
    process = subprocess.Popen(
        [sys.executable, str(guard)], cwd=project_root, env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=os.name != "nt", creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        timed_out = False
        return_code = process.returncode
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = process.communicate()
        timed_out = True
        return_code = 124
    log_path = run_dir / "commands" / f"{stem}.attempt-{attempt}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        f"command: {json.dumps(['python3', f'.legacy-change-guard/runs/{run_dir.name}/guard/guard_test.py'])}\n"
        f"exit_code: {return_code}\ntimed_out: {str(timed_out).lower()}\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}",
        encoding="utf-8", newline="\n",
    )
    summary_path = run_dir / f"{stem}.summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {
        "planned_cases": len(cases), "actual_cases": 0, "completed_cases": 0, "failed_cases": 0, "timeout_cases": 0,
    }
    valid = summary.get("planned_cases") == len(cases) and len(cases) > 0 and summary.get("actual_cases") == len(cases) and summary.get("completed_cases") == len(cases)
    return {
        "exit_code": return_code if return_code else 0 if valid and not timed_out else 1,
        "timed_out": timed_out, "stdout": stdout, "stderr": stderr,
        "log": str(log_path), "results": str(results_path), "summary": summary, "valid_counts": valid,
    }


def run_python_guard(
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
    with tempfile.TemporaryDirectory(prefix="lcg-python-execution-") as temporary:
        execution_root = copy_project(source, Path(temporary) / "project")
        result = _run_direct(execution_root, Path(run_dir).resolve(), side, run_id, attempt, append, artifact_id, timeout_seconds)
    after = inventory_repository(source)["source_tree_sha256"]
    result.update({
        "source_tree_sha256_before": before,
        "source_tree_sha256_after": after,
        "project_root_unchanged": before == after,
    })
    if before != after:
        result["exit_code"] = 1
        result["valid_counts"] = False
    return result
