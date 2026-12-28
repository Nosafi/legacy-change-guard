"""Trigger and lazy-reference evaluation without target-project writes."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any


DECISIONS = {"ACTIVATE", "DO_NOT_ACTIVATE", "CLARIFY"}
MINIMUM_COUNTS = {"positive": 12, "negative": 8, "ambiguous": 4}


class ReferenceLoader:
    def __init__(self, skill_root: str | Path):
        self.root = Path(skill_root).resolve()
        self.opened: list[str] = []

    def load(self, references: list[str]) -> dict[str, str]:
        documents = {}
        for reference in references:
            path = Path(reference)
            if path.is_absolute() or ".." in path.parts or path.parts[0] != "references":
                raise ValueError(f"unsafe reference path: {reference}")
            full = self.root / path
            documents[reference] = full.read_text(encoding="utf-8")
            self.opened.append(reference)
        return documents


def evaluate_triggers(
    cases_path: str | Path,
    decisions_path: str | Path,
    skill_root: str | Path,
) -> dict[str, Any]:
    cases_document = json.loads(Path(cases_path).read_text(encoding="utf-8"))
    decisions_document = json.loads(Path(decisions_path).read_text(encoding="utf-8"))
    cases = cases_document["cases"]
    decisions = decisions_document["decisions"]
    case_ids = [case["id"] for case in cases]
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("trigger case IDs must be unique")
    if set(case_ids) != set(decisions):
        raise ValueError("decisions must cover every trigger case exactly once")

    counts = Counter(case["category"] for case in cases)
    count_issues = [
        f"{category} count {counts[category]} is below {minimum}"
        for category, minimum in MINIMUM_COUNTS.items()
        if counts[category] < minimum
    ]
    loader = ReferenceLoader(skill_root)
    results = []
    for case in cases:
        case_id = case["id"]
        decision = decisions[case_id]
        issues = []
        if case["expected_decision"] not in DECISIONS or decision["decision"] not in DECISIONS:
            issues.append("invalid decision enum")
        if decision["decision"] != case["expected_decision"]:
            issues.append(f"decision mismatch: expected {case['expected_decision']}")
        expected_references = case["expected_references"]
        actual_references = decision["references"]
        if actual_references != expected_references:
            issues.append("reference selection mismatch")
        if decision["decision"] == "DO_NOT_ACTIVATE" and actual_references:
            issues.append("negative trigger loaded references")
        if case["category"] == "ambiguous":
            if not decision.get("question"):
                issues.append("ambiguous trigger has no concrete clarification")
            elif decision["question"] != case["expected_question"]:
                issues.append("clarification text differs from expected")
            if any(reference in actual_references for reference in ("references/javascript-typescript.md", "references/python.md")):
                issues.append("ambiguous trigger loaded language profile before clarification")
        if case["project"] == "unsupported_language" and "references/javascript-typescript.md" in actual_references:
            issues.append("unsupported language loaded JS/TS profile")
        if case["project"] == "confirmed_js_ts" and "references/javascript-typescript.md" not in actual_references:
            issues.append("confirmed JS/TS project did not load its profile")
        if case["project"] == "confirmed_python" and "references/python.md" not in actual_references:
            issues.append("confirmed Python project did not load its profile")
        try:
            loader.load(actual_references)
        except OSError as exc:
            issues.append(f"reference cannot be loaded: {exc}")
        results.append({
            "id": case_id,
            "category": case["category"],
            "language": case["language"],
            "decision": decision["decision"],
            "references": actual_references,
            "passed": not issues,
            "issues": issues,
        })
    passed = all(result["passed"] for result in results) and not count_issues
    return {
        "schema_version": "1.0",
        "status": "PASSED" if passed else "FAILED",
        "evaluator": decisions_document["evaluator"],
        "total": len(results),
        "counts": dict(sorted(counts.items())),
        "issues": count_issues,
        "cases": results,
    }
