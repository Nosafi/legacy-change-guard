from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from lcg.canonical import read_jsonl, write_jsonl
from lcg.evidence import validate_evidence
from lcg.workflow import approve, candidate, prepare, retry

from helpers import make_case


FIXTURE = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "node-test-basic"


class FalsificationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(FIXTURE, self.root)
        self.run_dir = self.root / ".legacy-change-guard" / "runs" / "run-001"
        self.cases_path = self.root / "cases.jsonl"
        self.mutation_path = self.root / "mutations.json"

    def tearDown(self):
        self.temporary.cleanup()

    def case(self, export, case_id=None, args=None):
        case = make_case(case_id or f"case/{export}")
        case["target"].update(module="src/index.js", export=export, kind="function", args=args or [])
        return case

    def mutation(self, control_id, find, replace, target_case_ids):
        return {
            "control_id": control_id,
            "description": f"Controlled mutation: {control_id}",
            "path": "src/index.js",
            "find": find,
            "replace": replace,
            "target_case_ids": target_case_ids,
        }

    def prepare(self, cases, mutations, *, mode="full", intentional_changes=None):
        write_jsonl(self.cases_path, cases)
        self.mutation_path.write_text(json.dumps(mutations), encoding="utf-8")
        return prepare(
            self.root,
            self.cases_path,
            self.run_dir,
            interface="node_module",
            target="src/index.js",
            mode=mode,
            mutation_path=self.mutation_path,
            intentional_changes=intentional_changes,
        )

    def approve_source(self, approval_id="approval-source"):
        return approve(
            self.run_dir,
            action="source_edit",
            approval_id=approval_id,
            scope="Approved source changes",
            files=["src/index.js"],
        )

    def edit(self, find, replace):
        path = self.root / "src/index.js"
        path.write_text(path.read_text(encoding="utf-8").replace(find, replace), encoding="utf-8")

    def assert_valid_report(self):
        report = json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_evidence(report, self.run_dir), [])
        return report

    def test_multiple_controls_are_independent_and_all_detected(self):
        cases = [self.case("add", args=[2, 3]), self.case("rejected")]
        mutations = [
            self.mutation("return-change", "return a + b;", "return a - b;", ["case/add"]),
            self.mutation("error-change", "rejected by fixture", "changed rejection", ["case/rejected"]),
        ]
        result = self.prepare(cases, mutations)
        self.assertEqual(result["status"], "AWAITING_SOURCE_APPROVAL", result)
        report = self.assert_valid_report()
        self.assertEqual(len(report["falsification"]["controls"]), 2)
        for control in report["falsification"]["controls"]:
            self.assertEqual(control["status"], "DETECTED")
            self.assertEqual(control["comparison_status"], "REGRESSION_DETECTED")
            self.assertGreater(control["difference_count"], 0)
        self.assertTrue((self.run_dir / "falsification.results.jsonl").is_file())
        self.assertTrue((self.run_dir / "falsification.control-1.results.jsonl").is_file())
        for stem in ("falsification", "falsification.control-1"):
            summary = json.loads((self.run_dir / f"{stem}.summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["planned_cases"], 2)
            self.assertEqual(summary["actual_cases"], 2)
            self.assertEqual(summary["completed_cases"], 2)

    def test_missed_control_makes_guard_unproven(self):
        result = self.prepare(
            [self.case("add", args=[2, 3])],
            [self.mutation("no-op", "return a + b;", "return a + b;", ["case/add"])],
        )
        self.assertEqual(result["status"], "GUARD_UNPROVEN")
        report = self.assert_valid_report()
        self.assertEqual(report["falsification"]["controls"][0]["status"], "MISSED")
        self.assertFalse(report["guard"]["valid"])

    def test_intentional_diff_requires_explicit_approval(self):
        case = self.case("rejected")
        intentional = [{
            "id": "error-message",
            "description": "Intentional error message change only",
            "approval_id": "approval-message",
            "case_ids": ["case/rejected"],
            "paths": ["/outcome/value/message"],
        }]
        self.prepare(
            [case],
            [self.mutation("error-change", "rejected by fixture", "changed rejection", ["case/rejected"])],
            intentional_changes=intentional,
        )
        self.approve_source("approval-message")
        self.edit("rejected by fixture", "intentional rejection")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INTENTIONAL_DIFF", result)
        report = self.assert_valid_report()
        self.assertEqual(report["comparisons"][0]["differences"][0]["intentional_change_id"], "error-message")

    def test_intentional_diff_does_not_hide_adjacent_regression(self):
        cases = [self.case("add", args=[2, 3]), self.case("rejected")]
        intentional = [{
            "id": "error-message",
            "description": "Error message may change",
            "approval_id": "approval-message",
            "case_ids": ["case/rejected"],
            "paths": ["/outcome/value/message"],
        }]
        mutations = [
            self.mutation("return-change", "return a + b;", "return a - b;", ["case/add"]),
            self.mutation("error-change", "rejected by fixture", "changed rejection", ["case/rejected"]),
        ]
        self.prepare(cases, mutations, intentional_changes=intentional)
        self.approve_source("approval-message")
        self.edit("rejected by fixture", "intentional rejection")
        self.edit("return a + b;", "return a - b;")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "REGRESSION_DETECTED", result)
        paths = {
            difference["path"]
            for comparison in self.assert_valid_report()["comparisons"]
            for difference in comparison["differences"]
        }
        self.assertIn("/outcome/value", paths)
        self.assertIn("/outcome/value/message", paths)

    def test_intentional_diff_without_approval_is_inconclusive(self):
        intentional = [{
            "id": "error-message",
            "description": "Unapproved error message change",
            "approval_id": "missing-approval",
            "case_ids": ["case/rejected"],
            "paths": ["/outcome/value/message"],
        }]
        self.prepare(
            [self.case("rejected")],
            [self.mutation("error-change", "rejected by fixture", "changed rejection", ["case/rejected"])],
            intentional_changes=intentional,
        )
        self.approve_source("different-approval")
        self.edit("rejected by fixture", "intentional rejection")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_read_only_intentional_diff_uses_explicit_approval(self):
        intentional = [{
            "id": "error-message",
            "description": "Approved read-only error message change",
            "approval_id": "approval-readonly-message",
            "case_ids": ["case/rejected"],
            "paths": ["/outcome/value/message"],
        }]
        self.prepare(
            [self.case("rejected")],
            [self.mutation("error-change", "rejected by fixture", "changed rejection", ["case/rejected"])],
            mode="read-only",
            intentional_changes=intentional,
        )
        approve(
            self.run_dir,
            action="intentional_diff",
            approval_id="approval-readonly-message",
            scope="Only the error message is intentional",
            files=[],
        )
        self.edit("rejected by fixture", "intentional rejection")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INTENTIONAL_DIFF", result)
        self.assertEqual(self.assert_valid_report()["status"], "INTENTIONAL_DIFF")

    def test_retry_preserves_failed_and_successful_attempts(self):
        package = self.root / "package.json"
        document = json.loads(package.read_text(encoding="utf-8"))
        document["scripts"] = {}
        package.write_text(json.dumps(document), encoding="utf-8")
        case = self.case("add", args=[2, 3])
        case["controls"]["timeout_ms"] = 50
        self.prepare(
            [case],
            [self.mutation("return-change", "return a + b;", "return a - b;", ["case/add"])],
        )
        self.approve_source()
        self.edit("return a + b;", "return new Promise(() => {});")
        initial = candidate(self.run_dir)
        self.assertEqual(initial["status"], "INCONCLUSIVE", initial)
        result = retry(self.run_dir, attempt=2, reason="Recheck timeout stability")
        self.assertEqual(result["status"], "INCONCLUSIVE", result)
        baseline = read_jsonl(self.run_dir / "baseline.results.jsonl")
        candidate_records = read_jsonl(self.run_dir / "candidate.results.jsonl")
        self.assertEqual([record["attempt"] for record in baseline], [1, 2])
        self.assertEqual([record["attempt"] for record in candidate_records], [1, 2])
        self.assertTrue(all(record["execution"]["status"] == "TIMEOUT" for record in candidate_records))
        report = self.assert_valid_report()
        self.assertEqual(report["comparisons"][0]["attempts"], {"baseline": [1, 2], "candidate": [1, 2]})
        self.assertEqual(len([command for command in report["commands"] if command["purpose"] == "guard"]), 4)

    def test_retry_rejects_source_change_after_initial_comparison(self):
        package = self.root / "package.json"
        document = json.loads(package.read_text(encoding="utf-8"))
        document["scripts"] = {}
        package.write_text(json.dumps(document), encoding="utf-8")
        case = self.case("add", args=[2, 3])
        case["controls"]["timeout_ms"] = 50
        self.prepare(
            [case],
            [self.mutation("return-change", "return a + b;", "return a - b;", ["case/add"])],
        )
        self.approve_source()
        self.edit("return a + b;", "return new Promise(() => {});")
        self.assertEqual(candidate(self.run_dir)["status"], "INCONCLUSIVE")
        self.edit("return new Promise(() => {});", "return 0;")
        with self.assertRaises(ValueError):
            retry(self.run_dir, attempt=2, reason="Invalid retry after another edit")


if __name__ == "__main__":
    unittest.main()
