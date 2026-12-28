"""Permission-gated legacy behavior-guard workflow."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .canonical import read_jsonl
from .comparer import compare_result_sets
from .execution import (
    baseline_is_unchanged,
    changed_source_files,
    copy_project,
    create_baseline_snapshot,
)
from .falsification import create_falsification_copy, load_mutations
from .inventory import inventory_repository
from .js_ts_preflight import run_preflight
from .node_test_adapter import generate_guard as generate_node_guard, run_guard as run_node_guard
from .python_adapter import generate_python_guard, run_python_guard
from .python_preflight import run_python_preflight
from .reporting import sanitize_log, write_reports


DEPENDENCY_FILES = {"package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml"}
FINAL_STATES = {
    "OBSERVED_EQUIVALENT", "REGRESSION_DETECTED", "INTENTIONAL_DIFF",
    "INCONCLUSIVE", "NOT_RUN", "GUARD_UNPROVEN",
}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _state_path(run_dir: str | Path) -> Path:
    return Path(run_dir) / "workflow-state.json"


def load_state(run_dir: str | Path) -> dict[str, Any]:
    state = _load(_state_path(run_dir))
    if state.get("schema_version") != "1.0":
        raise ValueError("unsupported workflow state")
    return state


def _save_state(state: dict[str, Any]) -> None:
    _write_json(_state_path(state["run_dir"]), state)


def _public_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": state["run_id"],
        "mode": state["mode"],
        "status": state["status"],
        "guard_valid": state["guard"]["valid"],
        "baseline_root": state["baseline_root"],
        "changed_files": state.get("changed_files", []),
        "limitations": state["limitations"],
        "report": str(Path(state["run_dir"]) / "report.json"),
    }


def _set_status(state: dict[str, Any], status: str, limitation: str | None = None) -> None:
    state["status"] = status
    if limitation and limitation not in state["limitations"]:
        state["limitations"].append(limitation)
    _save_state(state)


def _guard_integrity(state: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    run_dir = Path(state["run_dir"])
    manifest = _load(run_dir / "guard/manifest.json")
    current_files = {
        name: _hash(run_dir / "guard" / name)
        for name in manifest["guard_files_sha256"]
    }
    expected_path = run_dir / "expected.results.jsonl"
    details = {
        "manifest_sha256": _hash(run_dir / "guard/manifest.json"),
        "cases_sha256": _hash(run_dir / "cases.jsonl"),
        "guard_files_sha256": current_files,
        "expected_sha256": _hash(expected_path) if expected_path.is_file() else None,
    }
    valid = (
        details["manifest_sha256"] == state["guard"]["manifest_sha256"]
        and current_files == state["guard"]["files_sha256"]
        and details["cases_sha256"] == state["guard"]["cases_sha256"]
        and details["expected_sha256"] == state["guard"].get("expected_sha256")
    )
    return valid, details


def _check_guard_integrity(state: dict[str, Any]) -> bool:
    valid, details = _guard_integrity(state)
    if valid:
        return True
    change = {
        "timestamp": _now(),
        "reason": "Guard, cases, or expected baseline changed after freeze",
        "previous": {
            "manifest_sha256": state["guard"]["manifest_sha256"],
            "cases_sha256": state["guard"]["cases_sha256"],
            "guard_files_sha256": state["guard"]["files_sha256"],
            "expected_sha256": state["guard"].get("expected_sha256"),
        },
        "current": details,
    }
    if state["guard"]["history"][-1:] != [change]:
        state["guard"]["history"].append(change)
    state["guard"]["valid"] = False
    _set_status(state, "GUARD_UNPROVEN", "Frozen guard integrity check failed")
    _write_evidence(state)
    return False


def _execute_guard(
    state: dict[str, Any],
    project_root: Path,
    side: str,
    *,
    attempt: int = 1,
    append: bool = False,
    artifact_id: str | None = None,
) -> dict[str, Any]:
    started = _now()
    clock = time.monotonic()
    runner = run_python_guard if state["adapter"] == "python" else run_node_guard
    result = runner(
        project_root,
        state["run_dir"],
        side,
        run_id=state["run_id"],
        attempt=attempt,
        append=append,
        artifact_id=artifact_id,
    )
    log = Path(result["log"]).relative_to(state["run_dir"]).as_posix()
    suffix = f"-{artifact_id}" if artifact_id else ""
    attempt_suffix = f"-attempt-{attempt}" if attempt > 1 else ""
    command = {
        "id": f"cmd-{side}{suffix}-guard{attempt_suffix}",
        "purpose": "falsification" if side == "falsification" else "guard",
        "side": side,
        "argv": ["python3", f".legacy-change-guard/runs/{state['run_id']}/guard/guard_test.py"] if state["adapter"] == "python" else ["node", "--test", f".legacy-change-guard/runs/{state['run_id']}/guard/guard.test.mjs"],
        "cwd": ".",
        "env": {"TZ": "UTC"},
        "started_at": started,
        "duration_ms": round((time.monotonic() - clock) * 1000),
        "exit_code": result["exit_code"],
        "timed_out": result["timed_out"],
        "log": log,
    }
    state["commands"] = [item for item in state["commands"] if item["id"] != command["id"]]
    state["commands"].append(command)
    _save_state(state)
    return result


def _run_existing_tests(state: dict[str, Any], side: str) -> None:
    root = Path(state["baseline_root"] if side == "baseline" else state["project_root"])
    commands = state["preflight"]["commands"]["test"]
    existing = state["existing_tests"]
    if not commands:
        existing[f"{side}_status"] = "NOT_RUN"
        _save_state(state)
        return
    command_spec = commands[0]
    executable = sys.executable if command_spec["argv"][0] in {"python", "python3"} else shutil.which(command_spec["argv"][0])
    if not executable:
        existing[f"{side}_status"] = "INCONCLUSIVE"
        state["limitations"].append(f"Existing test runner is unavailable: {command_spec['argv'][0]}")
        _save_state(state)
        return
    argv = list(command_spec["argv"])
    argv[0] = executable
    started = _now()
    clock = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="lcg-existing-tests-") as temporary:
        execution = copy_project(root, Path(temporary) / "project")
        try:
            completed = subprocess.run(
                argv,
                cwd=execution,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            exit_code = completed.returncode
            stdout = completed.stdout
            stderr = completed.stderr
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            exit_code = 124
            stdout = exc.stdout or ""
            stderr = exc.stderr or ""
            timed_out = True
    command_id = f"cmd-{side}-existing-tests"
    log = Path(state["run_dir"]) / "commands" / f"{side}.existing-tests.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        f"exit_code: {exit_code}\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}",
        encoding="utf-8",
        newline="\n",
    )
    command = {
        "id": command_id,
        "purpose": "existing_tests",
        "side": side,
        "argv": command_spec["argv"],
        "cwd": ".",
        "env": {},
        "started_at": started,
        "duration_ms": round((time.monotonic() - clock) * 1000),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "log": log.relative_to(state["run_dir"]).as_posix(),
    }
    state["commands"] = [item for item in state["commands"] if item["id"] != command_id]
    state["commands"].append(command)
    if command_id not in existing["command_ids"]:
        existing["command_ids"].append(command_id)
    existing[f"{side}_status"] = "PASSED" if exit_code == 0 else "FAILED"
    _save_state(state)


def _existing_summary(state: dict[str, Any]) -> dict[str, Any]:
    existing = state["existing_tests"]
    baseline = existing.get("baseline_status", "NOT_RUN")
    candidate = existing.get("candidate_status", "NOT_RUN")
    if candidate == "NOT_RUN":
        status = "INCONCLUSIVE" if baseline == "FAILED" else "NOT_RUN"
    elif baseline == "PASSED" and candidate == "PASSED":
        status = "PASSED"
    elif baseline == "PASSED" and candidate == "FAILED":
        status = "FAILED"
    else:
        status = "INCONCLUSIVE"
    return {
        "status": status,
        "command_ids": existing["command_ids"],
        "baseline_status": baseline,
        "candidate_status": candidate,
    }


def _artifact(path: Path, run_dir: Path, required: bool = True) -> dict[str, Any]:
    return {
        "path": path.relative_to(run_dir).as_posix(),
        "sha256": _hash(path),
        "required": required,
    }


def _write_evidence(state: dict[str, Any]) -> dict[str, Any]:
    run_dir = Path(state["run_dir"])
    cases = read_jsonl(run_dir / "cases.jsonl")
    results = {}
    for side in ("baseline", "candidate", "falsification"):
        path = run_dir / f"{side}.results.jsonl"
        results[side] = read_jsonl(path) if path.is_file() else []
    final_status = state["status"] if state["status"] in FINAL_STATES else "INCONCLUSIVE"
    comparison = compare_result_sets(
        cases,
        results["baseline"],
        results["candidate"],
        falsification=state["falsification"],
        intentional_changes=state["intentional_changes"],
        guard_valid=state["guard"]["valid"],
        guard_invalidated=bool(state["guard"]["history"]),
        not_run=final_status == "NOT_RUN",
    )
    existing = _existing_summary(state)
    if final_status == "REGRESSION_DETECTED" or (
        existing["status"] == "FAILED" and comparison["status"] in {"OBSERVED_EQUIVALENT", "INTENTIONAL_DIFF"}
    ):
        comparison["status"] = "REGRESSION_DETECTED"
    elif final_status == "INCONCLUSIVE" and comparison["status"] in {"OBSERVED_EQUIVALENT", "INTENTIONAL_DIFF"}:
        comparison["status"] = "INCONCLUSIVE"
    limitations = sorted(set(state["limitations"] + comparison["limitations"]))
    comparison["limitations"] = limitations
    _write_json(run_dir / "diff.json", comparison)

    replacements = {
        str(run_dir): f".legacy-change-guard/runs/{state['run_id']}",
        str(state["project_root"]): "<PROJECT>",
        str(state["baseline_root"]): "<BASELINE>",
        tempfile.gettempdir(): "<TEMP>",
    }
    for command in state["commands"]:
        log_path = run_dir / command["log"]
        if log_path.is_file():
            log_path.write_text(
                sanitize_log(log_path.read_text(encoding="utf-8"), replacements),
                encoding="utf-8",
                newline="\n",
            )

    artifacts = []
    for name in ("cases.jsonl", "expected.results.jsonl", "baseline.results.jsonl", "candidate.results.jsonl", "diff.json"):
        path = run_dir / name
        if path.is_file():
            artifacts.append(_artifact(path, run_dir))
    for path in sorted(run_dir.glob("falsification*.results.jsonl")):
        artifacts.append(_artifact(path, run_dir))
    for path in sorted((run_dir / "guard").glob("*")):
        if path.is_file():
            artifacts.append(_artifact(path, run_dir))
    for command in state["commands"]:
        path = run_dir / command["log"]
        if path.is_file():
            artifacts.append(_artifact(path, run_dir))

    manifest = _load(run_dir / "guard/manifest.json")
    preflight = state["preflight"]
    evidence = {
        "schema_version": "1.0",
        "run_id": state["run_id"],
        "created_at": _now(),
        "language": state["language"],
        "status": comparison["status"],
        "project": {
            "root": ".",
            "package_manager": preflight["project"]["package_manager"],
            "node_version": preflight["runtime"]["node"]["version"],
            "python_version": preflight["runtime"]["python"]["version"],
            "git": state["baseline_git"],
        },
        "baseline": {
            "source": "working_tree",
            "tree_hash": state["baseline_tree_hash"],
            "immutable_copy": baseline_is_unchanged({
                "root": state["baseline_root"],
                "source_tree_sha256": state["baseline_tree_hash"],
            }),
            "created_at": state["baseline_created_at"],
            "includes_uncommitted": state["baseline_includes_uncommitted"],
        },
        "candidate": {"tree_hash": state["candidate_tree_hash"]} if state["candidate_tree_hash"] else None,
        "changed_files": state.get("changed_files", []),
        "guard": {
            "harness_version": manifest["harness_version"],
            "cases_sha256": manifest["cases_file_sha256"],
            "guard_sha256": manifest["guard_sha256"],
            "frozen": True,
            "valid": state["guard"]["valid"],
            "history": state["guard"]["history"],
        },
        "cases": comparison["cases"],
        "commands": state["commands"],
        "existing_tests": existing,
        "comparisons": comparison["comparisons"],
        "falsification": state["falsification"],
        "approvals": state["approvals"],
        "intentional_changes": state["intentional_changes"],
        "limitations": limitations,
        "residual_risks": state["residual_risks"],
        "artifacts": artifacts,
    }
    written = write_reports(evidence, run_dir)
    state["report_status"] = written["status"]
    _save_state(state)
    return written


def prepare(
    project_root: str | Path,
    cases_path: str | Path,
    run_dir: str | Path,
    *,
    interface: str,
    target: str | None,
    mode: str,
    mutation_path: str | Path,
    baseline_dir: str | Path | None = None,
    language: str = "en",
    intentional_changes: list[dict[str, Any]] | None = None,
    adapter: str = "auto",
) -> dict[str, Any]:
    if mode not in {"full", "guard-only", "read-only"}:
        raise ValueError("mode must be full, guard-only, or read-only")
    if adapter not in {"auto", "javascript-typescript", "python"}:
        raise ValueError("adapter must be auto, javascript-typescript, or python")
    root = Path(project_root).resolve()
    if adapter == "auto" and (root / "package.json").is_file() and (root / "pyproject.toml").is_file():
        raise ValueError("Project contains both package.json and pyproject.toml; select --adapter explicitly")
    if adapter == "auto":
        adapter = "python" if interface == "python_module" else "javascript-typescript"
        if interface in {"cli", "http"} and not (root / "package.json").is_file():
            adapter = "python"
    preflight = run_python_preflight(root, interface=interface, target=target) if adapter == "python" else run_preflight(root, interface=interface, target=target)
    if preflight["status"] != "READY":
        return {
            "status": "INCONCLUSIVE",
            "guard_valid": False,
            "issues": preflight["issues"],
            "project_changed": False,
        }
    snapshot = create_baseline_snapshot(root, baseline_dir)
    generator = generate_python_guard if adapter == "python" else generate_node_guard
    manifest = generator(cases_path, run_dir, project_root=root)
    run = Path(run_dir).resolve()
    state = {
        "schema_version": "1.0",
        "run_id": run.name,
        "run_dir": str(run),
        "mode": mode,
        "adapter": adapter,
        "status": "PREPARING",
        "language": language,
        "project_root": str(root),
        "baseline_root": str(snapshot["root"]),
        "baseline_tree_hash": snapshot["source_tree_sha256"],
        "baseline_created_at": _now(),
        "baseline_includes_uncommitted": snapshot["includes_uncommitted"],
        "baseline_git": preflight["baseline"]["git"],
        "candidate_tree_hash": None,
        "preflight": preflight,
        "guard": {
            "valid": False,
            "manifest_sha256": _hash(run / "guard/manifest.json"),
            "files_sha256": manifest["guard_files_sha256"],
            "cases_sha256": manifest["cases_file_sha256"],
            "expected_sha256": None,
            "history": [],
        },
        "falsification": {"required": True, "controls": []},
        "commands": [],
        "existing_tests": {"command_ids": []},
        "approvals": [],
        "intentional_changes": intentional_changes or [],
        "limitations": [],
        "residual_risks": ["Conclusions are limited to executed cases and selected public boundaries."],
        "changed_files": [],
    }
    _save_state(state)
    try:
        baseline = _execute_guard(state, snapshot["root"], "baseline")
        if baseline["exit_code"] != 0:
            _set_status(state, "INCONCLUSIVE", "Baseline guard failed or executed no complete cases")
            _write_evidence(state)
            return _public_state(state)
        expected = run / "expected.results.jsonl"
        shutil.copyfile(run / "baseline.results.jsonl", expected)
        state["guard"]["expected_sha256"] = _hash(expected)
        _save_state(state)
        _run_existing_tests(state, "baseline")

        mutations = load_mutations(mutation_path)
        cases = read_jsonl(run / "cases.jsonl")
        available_case_ids = {case["case_id"] for case in cases}
        for index, mutation in enumerate(mutations):
            unknown_case_ids = set(mutation["target_case_ids"]) - available_case_ids
            if unknown_case_ids:
                raise ValueError(f"Falsification targets unknown cases: {sorted(unknown_case_ids)}")
            artifact_id = None if index == 0 else f"control-{index}"
            falsification_copy = create_falsification_copy(snapshot["root"], mutation)
            try:
                falsification_result = _execute_guard(
                    state, falsification_copy["root"], "falsification", artifact_id=artifact_id
                )
                result_path = Path(falsification_result["results"])
                falsification_results = [
                    {**record, "side": "candidate"}
                    for record in read_jsonl(result_path)
                ]
                detection = compare_result_sets(
                    cases,
                    read_jsonl(run / "baseline.results.jsonl"),
                    falsification_results,
                    falsification=None,
                    guard_valid=None,
                )
                technical_failure = any(
                    record["execution"]["status"] != "COMPLETED"
                    for record in read_jsonl(result_path)
                )
                target_case_ids = set(falsification_copy["target_case_ids"])
                target_comparisons = [
                    comparison for comparison in detection["comparisons"]
                    if comparison["case_id"] in target_case_ids
                ]
                detected = (
                    falsification_result["exit_code"] != 0
                    and not technical_failure
                    and bool(target_comparisons)
                    and all(
                        comparison["status"] == "REGRESSION_DETECTED"
                        for comparison in target_comparisons
                    )
                )
                suffix = f"-{artifact_id}" if artifact_id else ""
                control = {
                    "control_id": falsification_copy["control_id"],
                    "description": falsification_copy["description"],
                    "mutation_hash": falsification_copy["mutation_hash"],
                    "target_case_ids": falsification_copy["target_case_ids"],
                    "detected": detected,
                    "status": "DETECTED" if detected else "NOT_RUN" if technical_failure else "MISSED",
                    "comparison_status": detection["status"],
                    "difference_count": sum(len(comparison["differences"]) for comparison in target_comparisons),
                    "evidence": [f"cmd-falsification{suffix}-guard", result_path.relative_to(run).as_posix()],
                }
                state["falsification"]["controls"].append(control)
            finally:
                shutil.rmtree(falsification_copy["root"].parent, ignore_errors=True)

        if all(control["status"] == "DETECTED" for control in state["falsification"]["controls"]):
            state["guard"]["valid"] = True
            state["status"] = "NOT_RUN" if mode == "guard-only" else "AWAITING_SOURCE_APPROVAL" if mode == "full" else "AWAITING_CANDIDATE"
        elif any(control["status"] == "MISSED" for control in state["falsification"]["controls"]):
            state["status"] = "GUARD_UNPROVEN"
        else:
            state["status"] = "INCONCLUSIVE"
            state["limitations"].append("At least one falsification control did not produce a valid completed comparison")
        _save_state(state)
        _write_evidence(state)
    except Exception:
        baseline_is_unchanged({
            "root": state["baseline_root"],
            "source_tree_sha256": state["baseline_tree_hash"],
        })
        raise
    return _public_state(state)


def approve(
    run_dir: str | Path,
    *,
    action: str,
    approval_id: str,
    scope: str,
    files: list[str],
    command: str | None = None,
) -> dict[str, Any]:
    if action not in {"source_edit", "dependency_install", "lockfile", "intentional_diff"}:
        raise ValueError("unsupported approval action")
    if action != "intentional_diff" and not files:
        raise ValueError("source/dependency approvals require explicit files")
    state = load_state(run_dir)
    expected_status = "AWAITING_SOURCE_APPROVAL" if state["mode"] == "full" else "AWAITING_CANDIDATE"
    if state["status"] != expected_status or not state["guard"]["valid"]:
        raise ValueError("approval is not available before guard proof or after refusal")
    if state["mode"] == "read-only" and action != "intentional_diff":
        raise ValueError("read-only mode permits only intentional_diff approvals")
    if not _check_guard_integrity(state):
        return _public_state(state)
    if state["mode"] == "full" and changed_source_files(state["baseline_root"], state["project_root"]):
        _set_status(state, "INCONCLUSIVE", "Source changed before explicit approval")
        _write_evidence(state)
        return _public_state(state)
    if any(item["id"] == approval_id for item in state["approvals"]):
        raise ValueError("approval ID already exists")
    approval = {
        "id": approval_id,
        "action": action,
        "scope": scope,
        "files": sorted(files),
        "confirmed_at": _now(),
    }
    if command:
        approval["command"] = command
    state["approvals"].append(approval)
    _save_state(state)
    _write_evidence(state)
    return _public_state(state)


def add_limitation(run_dir: str | Path, limitation: str) -> None:
    state = load_state(run_dir)
    if limitation not in state["limitations"]:
        state["limitations"].append(limitation)
        _save_state(state)


def decline(run_dir: str | Path, reason: str) -> dict[str, Any]:
    state = load_state(run_dir)
    if state["candidate_tree_hash"]:
        raise ValueError("cannot decline after candidate execution")
    _set_status(state, "INCONCLUSIVE", f"User declined a later workflow step: {reason}")
    _write_evidence(state)
    return _public_state(state)


def _intentional_approval_issues(state: dict[str, Any]) -> list[str]:
    approval_ids = {approval["id"] for approval in state["approvals"]}
    return [
        f"Intentional change lacks explicit approval: {change.get('id')}"
        for change in state["intentional_changes"]
        if change.get("approval_id") not in approval_ids
    ]


def _candidate_permission_issues(state: dict[str, Any], changed: list[str]) -> list[str]:
    intentional_issues = _intentional_approval_issues(state)
    if state["mode"] == "read-only":
        return intentional_issues
    approvals = [item for item in state["approvals"] if item["action"] == "source_edit"]
    if not approvals:
        return ["No explicit source_edit approval was recorded"]
    approved_files = set().union(*(set(item.get("files", [])) for item in approvals))
    issues = list(intentional_issues)
    for path in changed:
        if path.startswith(("test/", "tests/", "__tests__/")) or ".test." in path or ".spec." in path:
            issues.append(f"Existing test modification is forbidden: {path}")
        elif path in DEPENDENCY_FILES:
            if not any(
                item["action"] in {"dependency_install", "lockfile"} and path in item.get("files", [])
                for item in state["approvals"]
            ):
                issues.append(f"Dependency/lockfile change lacks separate approval: {path}")
        elif path not in approved_files:
            issues.append(f"Source change is outside approved scope: {path}")
    return issues


def _baseline_integrity(state: dict[str, Any]) -> bool:
    return baseline_is_unchanged({
        "root": state["baseline_root"],
        "source_tree_sha256": state["baseline_tree_hash"],
    })


def candidate(run_dir: str | Path) -> dict[str, Any]:
    state = load_state(run_dir)
    if state["mode"] == "guard-only":
        raise ValueError("guard-only mode does not permit candidate execution")
    expected_status = "AWAITING_SOURCE_APPROVAL" if state["mode"] == "full" else "AWAITING_CANDIDATE"
    if state["status"] != expected_status:
        raise ValueError(f"candidate execution is not allowed in state {state['status']}")
    if not state["guard"]["valid"]:
        raise ValueError("candidate requires a proven guard")
    if not _check_guard_integrity(state):
        return _public_state(state)
    if not _baseline_integrity(state):
        _set_status(state, "INCONCLUSIVE", "Baseline changed after guard proof; candidate execution is blocked")
        _write_evidence(state)
        return _public_state(state)
    changed = changed_source_files(state["baseline_root"], state["project_root"])
    state["changed_files"] = changed
    issues = _candidate_permission_issues(state, changed)
    if issues:
        _set_status(state, "INCONCLUSIVE", "; ".join(issues))
        _save_state(state)
        _write_evidence(state)
        return _public_state(state)

    result = _execute_guard(state, Path(state["project_root"]), "candidate")
    state["candidate_tree_hash"] = inventory_repository(state["project_root"])["source_tree_sha256"]
    _run_existing_tests(state, "candidate")
    comparison = compare_result_sets(
        read_jsonl(Path(state["run_dir"]) / "cases.jsonl"),
        read_jsonl(Path(state["run_dir"]) / "baseline.results.jsonl"),
        read_jsonl(Path(state["run_dir"]) / "candidate.results.jsonl"),
        falsification=state["falsification"],
        intentional_changes=state["intentional_changes"],
        guard_valid=state["guard"]["valid"],
    )
    state["status"] = comparison["status"]
    if result["exit_code"] != 0 and comparison["status"] == "OBSERVED_EQUIVALENT":
        state["status"] = "INCONCLUSIVE"
        state["limitations"].append("Candidate guard command failed without an observation difference")
    existing = _existing_summary(state)
    if existing["status"] == "FAILED":
        state["status"] = "REGRESSION_DETECTED"
        state["limitations"].append("Previously passing existing tests failed on candidate")
    elif existing["status"] == "INCONCLUSIVE" and state["status"] in {"OBSERVED_EQUIVALENT", "INTENTIONAL_DIFF"}:
        state["status"] = "INCONCLUSIVE"
        state["limitations"].append("Existing tests do not provide a clean baseline/candidate conclusion")
    _save_state(state)
    _write_evidence(state)
    return _public_state(state)


def retry(run_dir: str | Path, *, attempt: int, reason: str) -> dict[str, Any]:
    if attempt < 2:
        raise ValueError("retry attempt must be at least 2")
    state = load_state(run_dir)
    if state["status"] != "INCONCLUSIVE":
        raise ValueError("retries are allowed only after an INCONCLUSIVE comparison")
    if not state["guard"]["valid"] or not state["candidate_tree_hash"]:
        raise ValueError("retry requires an executed candidate and valid guard")
    if not _check_guard_integrity(state):
        return _public_state(state)
    if not _baseline_integrity(state):
        _set_status(state, "INCONCLUSIVE", "Baseline changed after comparison; retry is blocked")
        _write_evidence(state)
        return _public_state(state)
    intentional_issues = _intentional_approval_issues(state)
    if intentional_issues:
        raise ValueError("; ".join(intentional_issues))
    current_candidate_hash = inventory_repository(state["project_root"])["source_tree_sha256"]
    if current_candidate_hash != state["candidate_tree_hash"]:
        raise ValueError("candidate source changed after comparison; start a new candidate comparison instead of retrying")
    run = Path(state["run_dir"])
    candidate_results_path = run / "candidate.results.jsonl"
    existing_attempts = {record["attempt"] for record in read_jsonl(candidate_results_path)}
    if existing_attempts != set(range(1, attempt)):
        raise ValueError(f"retry attempt must be {max(existing_attempts) + 1}")

    _execute_guard(
        state,
        Path(state["baseline_root"]),
        "baseline",
        attempt=attempt,
        append=True,
    )
    new_baseline = [
        record for record in read_jsonl(run / "baseline.results.jsonl")
        if record["attempt"] == attempt
    ]
    with (run / "expected.results.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
        for record in new_baseline:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    state["guard"]["expected_sha256"] = _hash(run / "expected.results.jsonl")
    _save_state(state)
    _execute_guard(
        state,
        Path(state["project_root"]),
        "candidate",
        attempt=attempt,
        append=True,
    )
    state["candidate_tree_hash"] = inventory_repository(state["project_root"])["source_tree_sha256"]
    comparison = compare_result_sets(
        read_jsonl(run / "cases.jsonl"),
        read_jsonl(run / "baseline.results.jsonl"),
        read_jsonl(run / "candidate.results.jsonl"),
        falsification=state["falsification"],
        intentional_changes=state["intentional_changes"],
        guard_valid=state["guard"]["valid"],
    )
    state["status"] = comparison["status"]
    state["limitations"].append(f"Retry attempt {attempt}: {reason}")
    existing = _existing_summary(state)
    if existing["status"] == "FAILED":
        state["status"] = "REGRESSION_DETECTED"
    elif existing["status"] == "INCONCLUSIVE" and state["status"] in {"OBSERVED_EQUIVALENT", "INTENTIONAL_DIFF"}:
        state["status"] = "INCONCLUSIVE"
    _save_state(state)
    _write_evidence(state)
    return _public_state(state)
