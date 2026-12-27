"""Evidence completeness, integrity, and status validation."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath
from typing import Any

from .canonical import CanonicalizationError, loads, read_jsonl
from .comparer import STATUSES, ComparisonInputError, compare_result_sets


_REQUIRED_FIELDS = {
    "schema_version",
    "run_id",
    "created_at",
    "language",
    "status",
    "project",
    "baseline",
    "candidate",
    "guard",
    "cases",
    "commands",
    "existing_tests",
    "comparisons",
    "falsification",
    "approvals",
    "intentional_changes",
    "limitations",
    "residual_risks",
    "artifacts",
}
_HASH = re.compile(r"[0-9a-f]{64}\Z")


class EvidenceValidationError(ValueError):
    def __init__(self, issues: list[str]):
        super().__init__("evidence validation failed:\n" + "\n".join(f"- {issue}" for issue in issues))
        self.issues = issues


def is_success_status(status: str) -> bool:
    return status == "OBSERVED_EQUIVALENT"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_path(value: Any) -> bool:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts and "." not in path.parts


def _read_json(path: Path) -> Any:
    return loads(path.read_text(encoding="utf-8"))


def validate_evidence(
    evidence: dict[str, Any], base_dir: str | Path, *, check_markdown: bool = True
) -> list[str]:
    base = Path(base_dir)
    issues: list[str] = []
    if not isinstance(evidence, dict):
        return ["evidence root must be an object"]
    missing = _REQUIRED_FIELDS - set(evidence)
    if missing:
        return [f"missing top-level fields: {sorted(missing)}"]
    if evidence["schema_version"] != "1.0":
        issues.append("unsupported evidence schema_version")
    status = evidence["status"]
    if status not in STATUSES:
        issues.append(f"invalid status {status!r}")
    if evidence["language"] not in {"ru", "en"}:
        issues.append("language must be ru or en")
    object_fields = ("project", "baseline", "guard", "cases", "existing_tests", "falsification")
    array_fields = (
        "commands", "comparisons", "approvals", "intentional_changes",
        "limitations", "residual_risks", "artifacts",
    )
    if any(not isinstance(evidence[field], dict) for field in object_fields):
        return issues + ["project/baseline/guard/cases/existing_tests/falsification must be objects"]
    if any(not isinstance(evidence[field], list) for field in array_fields):
        return issues + ["evidence collections must be arrays"]
    if evidence["candidate"] is not None and not isinstance(evidence["candidate"], dict):
        return issues + ["candidate must be an object or null"]

    artifacts = evidence["artifacts"]
    artifact_map: dict[str, dict[str, Any]] = {}
    if not isinstance(artifacts, list):
        return issues + ["artifacts must be an array"]
    for artifact in artifacts:
        if not isinstance(artifact, dict) or not _safe_path(artifact.get("path")):
            issues.append("artifact has an unsafe or invalid path")
            continue
        relative = artifact["path"]
        if relative in artifact_map:
            issues.append(f"duplicate artifact: {relative}")
            continue
        artifact_map[relative] = artifact
        if not _HASH.fullmatch(str(artifact.get("sha256", ""))):
            issues.append(f"invalid artifact hash: {relative}")
        if relative == "report.json":
            issues.append("report.json must not hash itself")
        path = base / PurePosixPath(relative)
        if artifact.get("required") is True and not path.is_file():
            issues.append(f"missing required artifact: {relative}")
        elif path.is_file() and _HASH.fullmatch(str(artifact.get("sha256", ""))):
            actual = _sha256_file(path)
            if actual != artifact["sha256"]:
                issues.append(f"artifact hash mismatch: {relative}")

    for required in ("cases.jsonl", "diff.json", "report.md"):
        if required not in artifact_map:
            issues.append(f"required artifact is not declared: {required}")
    if not any(path.startswith("guard/") for path in artifact_map):
        issues.append("guard snapshot is missing")

    guard = evidence["guard"]
    if not isinstance(guard, dict):
        return issues + ["guard must be an object"]
    if "cases.jsonl" in artifact_map and artifact_map["cases.jsonl"].get("sha256") != guard.get("cases_sha256"):
        issues.append("cases artifact hash differs from guard.cases_sha256")
    guard_snapshots = [path for path in artifact_map if path.startswith("guard/")]
    if len(guard_snapshots) == 1 and artifact_map[guard_snapshots[0]].get("sha256") != guard.get("guard_sha256"):
        issues.append("guard snapshot hash differs from guard.guard_sha256")

    cases_summary = evidence["cases"]
    if not isinstance(cases_summary, dict):
        return issues + ["cases must be an object"]
    for side in ("baseline", "candidate"):
        if cases_summary.get(f"{side}_executed", 0) and f"{side}.results.jsonl" not in artifact_map:
            issues.append(f"missing {side} results artifact")
    controls = evidence["falsification"].get("controls", [])
    if isinstance(controls, list) and any(
        isinstance(control, dict) and control.get("status") in {"DETECTED", "MISSED"}
        for control in controls
    ) and "falsification.results.jsonl" not in artifact_map:
        issues.append("missing falsification results artifact")

    commands = evidence["commands"]
    if not isinstance(commands, list):
        issues.append("commands must be an array")
        commands = []
    command_ids = set()
    for command in commands:
        if not isinstance(command, dict):
            issues.append("invalid command entry")
            continue
        command_id = command.get("id")
        if not isinstance(command_id, str) or not command_id:
            issues.append("command IDs must be unique non-empty strings")
            continue
        if command_id in command_ids:
            issues.append("command IDs must be unique non-empty strings")
        command_ids.add(command_id)
        if not isinstance(command.get("exit_code"), int) or not isinstance(command.get("timed_out"), bool):
            issues.append(f"command lacks exit_code/timed_out: {command_id}")
        if command.get("log") not in artifact_map:
            issues.append(f"command log is not declared: {command_id}")
    existing_command_ids = evidence["existing_tests"].get("command_ids", [])
    if not isinstance(existing_command_ids, list):
        issues.append("existing_tests.command_ids must be an array")
    else:
        for command_id in existing_command_ids:
            if command_id not in command_ids:
                issues.append(f"existing test command is not declared: {command_id}")

    approval_ids = {
        approval.get("id") for approval in evidence["approvals"]
        if isinstance(approval, dict) and isinstance(approval.get("id"), str)
    }
    used_intentional_ids = {
        difference.get("intentional_change_id")
        for comparison in evidence["comparisons"] if isinstance(comparison, dict)
        for difference in comparison.get("differences", [])
        if isinstance(difference, dict) and difference.get("intentional_change_id")
    }
    for change in evidence["intentional_changes"]:
        if not isinstance(change, dict):
            issues.append("invalid intentional change entry")
        elif change.get("id") in used_intentional_ids and change.get("approval_id") not in approval_ids:
            issues.append(f"intentional change lacks a recorded approval: {change}")

    comparison = None
    existing_test_regression = False
    try:
        cases_path = base / "cases.jsonl"
        cases = read_jsonl(cases_path) if cases_path.is_file() else []
        baseline_path = base / "baseline.results.jsonl"
        candidate_path = base / "candidate.results.jsonl"
        baseline = read_jsonl(baseline_path) if baseline_path.is_file() else []
        candidate = read_jsonl(candidate_path) if candidate_path.is_file() else []
        comparison = compare_result_sets(
            cases,
            baseline,
            candidate,
            falsification=evidence["falsification"],
            intentional_changes=evidence["intentional_changes"],
            guard_valid=guard.get("valid"),
            guard_invalidated=bool(guard.get("history")),
            not_run=status == "NOT_RUN",
        )
        existing_test_regression = (
            status == "REGRESSION_DETECTED"
            and evidence["existing_tests"].get("status") == "FAILED"
            and comparison["status"] in {"OBSERVED_EQUIVALENT", "INTENTIONAL_DIFF"}
        )
        if comparison["status"] != status and not existing_test_regression:
            issues.append(f"status mismatch: report={status}, recomputed={comparison['status']}")
        if comparison["cases"] != cases_summary:
            issues.append("case counts/missing/unstable summary does not match results")
        if comparison["comparisons"] != evidence["comparisons"]:
            issues.append("comparisons do not match recomputed observations")
    except (CanonicalizationError, ComparisonInputError, OSError, TypeError, AttributeError) as exc:
        issues.append(f"cannot recompute comparison: {exc}")

    diff_path = base / "diff.json"
    if diff_path.is_file():
        try:
            diff = _read_json(diff_path)
            if diff.get("status") != status and not existing_test_regression:
                issues.append("diff.json status differs from report status")
            if comparison is not None:
                if diff.get("comparisons") != comparison["comparisons"]:
                    issues.append("diff.json comparisons differ from results")
                if diff.get("cases") != comparison["cases"]:
                    issues.append("diff.json case summary differs from results")
        except (CanonicalizationError, OSError, AttributeError) as exc:
            issues.append(f"invalid diff.json: {exc}")

    if status in {"OBSERVED_EQUIVALENT", "INTENTIONAL_DIFF"}:
        if evidence["baseline"].get("immutable_copy") is not True:
            issues.append("successful comparison requires immutable baseline")
        if guard.get("frozen") is not True or guard.get("valid") is not True:
            issues.append("successful comparison requires a frozen, valid guard")
        if not evidence["candidate"] or not evidence["candidate"].get("tree_hash"):
            issues.append("successful comparison requires candidate identity")
        if cases_summary.get("planned", 0) < 1:
            issues.append("successful comparison requires planned cases")
    if evidence["existing_tests"].get("status") == "FAILED" and status != "REGRESSION_DETECTED":
        issues.append("failed previously passing existing tests require REGRESSION_DETECTED")
    if status == "NOT_RUN" and cases_summary.get("candidate_executed") != 0:
        issues.append("NOT_RUN cannot have executed candidate cases")

    markdown_path = base / "report.md"
    if check_markdown and markdown_path.is_file():
        markdown = markdown_path.read_text(encoding="utf-8")
        if status not in markdown:
            issues.append("Markdown report does not contain the JSON status")
        for marker in ("run_id", "Cases", "Commands", "Falsification", "Limitations", "Residual risks"):
            if marker not in markdown:
                issues.append(f"Markdown report lacks required section/marker: {marker}")

    return sorted(set(issues))


def require_valid_evidence(evidence: dict[str, Any], base_dir: str | Path) -> None:
    issues = validate_evidence(evidence, base_dir)
    if issues:
        raise EvidenceValidationError(issues)
