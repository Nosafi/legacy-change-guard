"""Deterministic comparison of frozen cases and JSONL observations."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .canonical import diff_values, dumps, sha256_json


STATUSES = {
    "OBSERVED_EQUIVALENT",
    "REGRESSION_DETECTED",
    "INTENTIONAL_DIFF",
    "INCONCLUSIVE",
    "NOT_RUN",
    "GUARD_UNPROVEN",
}
_CASE_FIELDS = {"schema_version", "case_id", "interface", "target", "controls", "capture"}
_RESULT_FIELDS = {
    "schema_version",
    "run_id",
    "case_id",
    "case_sha256",
    "side",
    "attempt",
    "sequence",
    "execution",
    "observation",
    "environment",
    "error",
}


class ComparisonInputError(ValueError):
    pass


def _index_cases(cases: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed = {}
    for case in cases:
        missing = _CASE_FIELDS - set(case)
        if missing:
            raise ComparisonInputError(f"case is missing fields: {sorted(missing)}")
        case_id = case["case_id"]
        if not isinstance(case_id, str) or not case_id:
            raise ComparisonInputError("case_id must be a non-empty string")
        if case_id in indexed:
            raise ComparisonInputError(f"duplicate case_id {case_id!r}")
        if case["schema_version"] != "1.0":
            raise ComparisonInputError(f"unsupported case schema for {case_id!r}")
        indexed[case_id] = case
    return indexed


def _index_results(
    results: list[dict[str, Any]], side: str
) -> tuple[dict[str, list[dict[str, Any]]], set[tuple[Any, ...]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    identities: set[tuple[Any, ...]] = set()
    for result in results:
        missing = _RESULT_FIELDS - set(result)
        if missing:
            raise ComparisonInputError(f"{side} result is missing fields: {sorted(missing)}")
        if result["schema_version"] != "1.0" or result["side"] != side:
            raise ComparisonInputError(f"invalid schema or side for {side} result")
        if not isinstance(result["run_id"], str) or not result["run_id"]:
            raise ComparisonInputError("run_id must be a non-empty string")
        if not isinstance(result["case_id"], str) or not result["case_id"]:
            raise ComparisonInputError("result case_id must be a non-empty string")
        if not isinstance(result["attempt"], int) or result["attempt"] < 1:
            raise ComparisonInputError("attempt must be a positive integer")
        if not isinstance(result["sequence"], int) or result["sequence"] < 0:
            raise ComparisonInputError("sequence must be a non-negative integer")
        identity = (result["run_id"], result["case_id"], side, result["attempt"], result["sequence"])
        if identity in identities:
            raise ComparisonInputError(f"duplicate result identity {identity!r}")
        identities.add(identity)
        execution = result["execution"]
        if not isinstance(execution, dict) or execution.get("status") not in {
            "COMPLETED", "FAILED", "TIMEOUT", "NOT_RUN"
        }:
            raise ComparisonInputError("invalid execution status")
        if execution["status"] == "COMPLETED" and result["observation"] is None:
            raise ComparisonInputError("COMPLETED result requires an observation")
        grouped[result["case_id"]].append(result)
    for records in grouped.values():
        records.sort(key=lambda item: (item["attempt"], item["sequence"], item["run_id"]))
    return grouped, identities


def _completed(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [record for record in records if record["execution"]["status"] == "COMPLETED"]


def _attempts(records: list[dict[str, Any]]) -> dict[int, dict[int, dict[str, Any]]]:
    attempts: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    for record in records:
        attempts[record["attempt"]][record["sequence"]] = record
    return attempts


def _observation_attempt(attempt: dict[int, dict[str, Any]]) -> dict[str, Any]:
    return {str(sequence): attempt[sequence]["observation"] for sequence in sorted(attempt)}


def _is_unstable(records: list[dict[str, Any]]) -> bool:
    attempts = _attempts(records)
    if len(attempts) < 2:
        return False
    numbers = sorted(attempts)
    first = _observation_attempt(attempts[numbers[0]])
    return any(diff_values(first, _observation_attempt(attempts[number])) for number in numbers[1:])


def _environment_contract(record: dict[str, Any]) -> dict[str, Any]:
    environment = record["environment"]
    if not isinstance(environment, dict):
        raise ComparisonInputError("environment must be an object")
    fields = ("harness_version", "timezone", "locale", "random_seed", "fake_time")
    return {field: environment.get(field) for field in fields}


def _intentional_rules(intentional_changes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    rules = {}
    for change in intentional_changes:
        change_id = change.get("id")
        if not isinstance(change_id, str) or not change_id or change_id in rules:
            raise ComparisonInputError("intentional change IDs must be unique non-empty strings")
        if not change.get("approval_id"):
            raise ComparisonInputError(f"intentional change {change_id!r} has no approval_id")
        if not isinstance(change.get("case_ids"), list) or not isinstance(change.get("paths"), list):
            raise ComparisonInputError(f"intentional change {change_id!r} requires case_ids and paths")
        rules[change_id] = change
    return rules


def _mark_intentional(
    differences: list[dict[str, Any]], case_id: str, rules: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    marked = []
    for difference in differences:
        item = dict(difference)
        for change_id in sorted(rules):
            change = rules[change_id]
            if case_id in change["case_ids"] and difference["path"] in change["paths"]:
                item["intentional_change_id"] = change_id
                break
        marked.append(item)
    return marked


def _falsification_state(falsification: Any) -> tuple[str, list[str]]:
    if not isinstance(falsification, dict):
        return "INCOMPLETE", ["falsification evidence is missing"]
    controls = falsification.get("controls")
    if falsification.get("required") is not True or not isinstance(controls, list) or not controls:
        return "INCOMPLETE", ["required falsification controls are missing"]
    limitations = []
    state = "DETECTED"
    for control in controls:
        if not isinstance(control, dict):
            return "INCOMPLETE", ["invalid falsification control"]
        control_id = control.get("control_id", "<unknown>")
        status = control.get("status")
        if status == "MISSED" or control.get("detected") is False:
            state = "MISSED"
            limitations.append(f"falsification control missed: {control_id}")
        elif status == "DETECTED" and control.get("detected") is True:
            continue
        else:
            limitations.append(f"falsification control not proven: {control_id}")
            if state != "MISSED":
                state = "INCOMPLETE"
    return state, limitations


def compare_result_sets(
    cases: list[dict[str, Any]],
    baseline_results: list[dict[str, Any]],
    candidate_results: list[dict[str, Any]],
    *,
    falsification: dict[str, Any] | None = None,
    intentional_changes: list[dict[str, Any]] | None = None,
    guard_valid: bool | None = None,
    guard_invalidated: bool = False,
    not_run: bool = False,
) -> dict[str, Any]:
    case_map = _index_cases(cases)
    baseline, _ = _index_results(baseline_results, "baseline")
    candidate, _ = _index_results(candidate_results, "candidate")
    rules = _intentional_rules(intentional_changes or [])

    unknown = (set(baseline) | set(candidate)) - set(case_map)
    if unknown:
        raise ComparisonInputError(f"results reference unknown cases: {sorted(unknown)}")

    comparisons = []
    limitations = []
    unstable_cases = []
    missing_cases = []
    for case_id in sorted(case_map):
        case_hash = sha256_json(case_map[case_id])
        baseline_all = baseline.get(case_id, [])
        candidate_all = candidate.get(case_id, [])
        baseline_records = _completed(baseline_all)
        candidate_records = _completed(candidate_all)
        attempts = {
            "baseline": sorted({record["attempt"] for record in baseline_all}),
            "candidate": sorted({record["attempt"] for record in candidate_all}),
        }
        case_limitations = []
        differences: list[dict[str, Any]] = []

        if not baseline_records or not candidate_records:
            missing_cases.append(case_id)
            case_limitations.append("baseline/candidate pair is incomplete")
        if len(baseline_all) != len(baseline_records) or len(candidate_all) != len(candidate_records):
            case_limitations.append("one or more attempts did not complete")
        if any(record["case_sha256"] != case_hash for record in baseline_all + candidate_all):
            case_limitations.append("case hash mismatch")
        contracts = [_environment_contract(record) for record in baseline_records + candidate_records]
        if contracts and any(contract != contracts[0] for contract in contracts[1:]):
            case_limitations.append("harness or deterministic controls mismatch")
        if _is_unstable(baseline_records) or _is_unstable(candidate_records):
            unstable_cases.append(case_id)
            case_limitations.append("unstable observations across attempts")

        baseline_attempts = _attempts(baseline_records)
        candidate_attempts = _attempts(candidate_records)
        common_attempts = sorted(set(baseline_attempts) & set(candidate_attempts))
        if baseline_records and candidate_records and not common_attempts:
            case_limitations.append("no common baseline/candidate attempt")

        seen_differences = set()
        for attempt in common_attempts:
            baseline_attempt = baseline_attempts[attempt]
            candidate_attempt = candidate_attempts[attempt]
            if set(baseline_attempt) != set(candidate_attempt):
                case_limitations.append("observation sequence mismatch")
                continue
            for sequence in sorted(baseline_attempt):
                pair_differences = diff_values(
                    baseline_attempt[sequence]["observation"],
                    candidate_attempt[sequence]["observation"],
                )
                for difference in pair_differences:
                    identity = dumps(difference)
                    if identity not in seen_differences:
                        seen_differences.add(identity)
                        differences.append(difference)

        differences = _mark_intentional(differences, case_id, rules)
        if case_limitations:
            status = "INCONCLUSIVE"
        elif any("intentional_change_id" not in difference for difference in differences):
            status = "REGRESSION_DETECTED"
        elif differences:
            status = "INTENTIONAL_DIFF"
        else:
            status = "OBSERVED_EQUIVALENT"
        limitations.extend(f"{case_id}: {message}" for message in sorted(set(case_limitations)))
        comparisons.append({
            "case_id": case_id,
            "status": status,
            "attempts": attempts,
            "differences": differences,
        })

    falsification_state, falsification_limitations = _falsification_state(falsification)
    limitations.extend(falsification_limitations)
    baseline_executed = sum(bool(_completed(baseline.get(case_id, []))) for case_id in case_map)
    candidate_executed = sum(bool(_completed(candidate.get(case_id, []))) for case_id in case_map)
    baseline_reliable = not baseline_results or all(
        _completed(baseline.get(case_id, []))
        and len(baseline[case_id]) == len(_completed(baseline[case_id]))
        and not _is_unstable(_completed(baseline[case_id]))
        and all(record["case_sha256"] == sha256_json(case_map[case_id]) for record in baseline[case_id])
        for case_id in case_map
    )

    if any(comparison["status"] == "REGRESSION_DETECTED" for comparison in comparisons):
        status = "REGRESSION_DETECTED"
    elif guard_invalidated or falsification_state == "MISSED":
        status = "GUARD_UNPROVEN"
    elif not_run and not candidate_results and baseline_reliable:
        status = "NOT_RUN"
    elif (
        not case_map
        or guard_valid is not True
        or falsification_state != "DETECTED"
        or missing_cases
        or unstable_cases
        or any(comparison["status"] == "INCONCLUSIVE" for comparison in comparisons)
    ):
        status = "INCONCLUSIVE"
        if not case_map:
            limitations.append("planned case count is zero")
        if guard_valid is not True:
            limitations.append("guard validity is not proven")
    elif any(comparison["status"] == "INTENTIONAL_DIFF" for comparison in comparisons):
        status = "INTENTIONAL_DIFF"
    else:
        status = "OBSERVED_EQUIVALENT"

    return {
        "schema_version": "1.0",
        "status": status,
        "cases": {
            "planned": len(case_map),
            "baseline_executed": baseline_executed,
            "candidate_executed": candidate_executed,
            "missing": sorted(set(missing_cases)),
            "unstable": sorted(set(unstable_cases)),
        },
        "comparisons": comparisons,
        "falsification": falsification or {"required": True, "controls": []},
        "limitations": sorted(set(limitations)),
    }
