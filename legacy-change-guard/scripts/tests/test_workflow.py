from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lcg.canonical import write_jsonl
from lcg.evidence import validate_evidence
from lcg.workflow import approve, candidate, decline, load_state, prepare

from helpers import make_case


FIXTURE = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "node-test-basic"
SCRIPT = Path(__file__).resolve().parents[1] / "workflow.py"


class WorkflowSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(FIXTURE, self.root)
        case = make_case("case/workflow/add")
        case["target"].update(module="src/index.js", export="add", kind="function", args=[2, 3])
        self.case = case
        self.cases_path = self.root / "workflow-cases.jsonl"
        write_jsonl(self.cases_path, [case])
        self.mutation_path = self.root / "mutation.json"
        self.mutation_path.write_text(json.dumps({
            "control_id": "return-mutation",
            "description": "Change addition to subtraction in an external copy",
            "path": "src/index.js",
            "find": "return a + b;",
            "replace": "return a - b;",
            "target_case_ids": [case["case_id"]],
        }), encoding="utf-8")
        self.run_dir = self.root / ".legacy-change-guard" / "runs" / "run-001"

    def tearDown(self):
        self.temporary.cleanup()

    def prepare(self, mode="full"):
        return prepare(
            self.root,
            self.cases_path,
            self.run_dir,
            interface="node_module",
            target="src/index.js",
            mode=mode,
            mutation_path=self.mutation_path,
        )

    def approve(self, files=None):
        return approve(
            self.run_dir,
            action="source_edit",
            approval_id="approval-source-1",
            scope="Approved source refactor only",
            files=files or ["src/index.js"],
        )

    def edit_module(self, replacement):
        path = self.root / "src/index.js"
        path.write_text(path.read_text(encoding="utf-8").replace("return a + b;", replacement), encoding="utf-8")

    def assert_valid_report(self):
        report = json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_evidence(report, self.run_dir), [])
        return report

    def test_prepare_proves_guard_and_candidate_requires_approval(self):
        prepared = self.prepare()
        self.assertEqual(prepared["status"], "AWAITING_SOURCE_APPROVAL", prepared)
        self.assertTrue(prepared["guard_valid"])
        self.assertTrue(Path(prepared["baseline_root"]).is_dir())
        report = self.assert_valid_report()
        self.assertEqual(report["status"], "INCONCLUSIVE")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_approved_equivalent_edit_produces_valid_evidence(self):
        self.prepare()
        self.approve()
        self.edit_module("return b + a;")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "OBSERVED_EQUIVALENT", result)
        report = self.assert_valid_report()
        self.assertEqual(report["status"], "OBSERVED_EQUIVALENT")
        self.assertEqual(report["existing_tests"]["status"], "PASSED")
        self.assertEqual(result["changed_files"], ["src/index.js"])

    def test_approved_regression_is_not_hidden(self):
        self.prepare()
        self.approve()
        self.edit_module("return a - b;")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "REGRESSION_DETECTED", result)
        self.assertEqual(self.assert_valid_report()["status"], "REGRESSION_DETECTED")

    def test_source_change_before_approval_cannot_be_approved_retroactively(self):
        self.prepare()
        self.edit_module("return b + a;")
        result = self.approve()
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(load_state(self.run_dir)["approvals"], [])
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_out_of_scope_change_is_blocked(self):
        self.prepare()
        self.approve()
        path = self.root / "src/cli.js"
        path.write_text(path.read_text(encoding="utf-8").replace("cli-stderr", "cli-changed"), encoding="utf-8")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertIn("outside approved scope", result["limitations"][-1])
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_dependency_file_requires_separate_approval(self):
        self.prepare()
        self.approve()
        package = self.root / "package.json"
        package.write_text(package.read_text(encoding="utf-8").replace('"private": true', '"private": false'), encoding="utf-8")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertIn("Dependency/lockfile change", result["limitations"][-1])
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_existing_test_modification_is_blocked(self):
        self.prepare()
        self.approve()
        test = self.root / "test/existing.test.js"
        test.write_text(test.read_text(encoding="utf-8").replace("assert.equal(add(2, 3), 5)", "assert.equal(add(2, 3), 6)"), encoding="utf-8")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertIn("Existing test modification is forbidden", result["limitations"][-1])
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_guard_only_stops_after_protection(self):
        result = self.prepare("guard-only")
        self.assertEqual(result["status"], "NOT_RUN", result)
        self.assertEqual(self.assert_valid_report()["status"], "NOT_RUN")
        with self.assertRaises(ValueError):
            candidate(self.run_dir)
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_read_only_diff_needs_no_source_approval(self):
        self.prepare("read-only")
        self.edit_module("return b + a;")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "OBSERVED_EQUIVALENT", result)
        self.assertEqual(load_state(self.run_dir)["approvals"], [])
        self.assertEqual(self.assert_valid_report()["status"], "OBSERVED_EQUIVALENT")

    def test_decline_preserves_baseline_and_report_without_candidate(self):
        prepared = self.prepare()
        result = decline(self.run_dir, "source plan rejected")
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertTrue(Path(prepared["baseline_root"]).is_dir())
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())
        report = self.assert_valid_report()
        self.assertIn("source plan rejected", " ".join(report["limitations"]))

    def test_candidate_is_blocked_after_decline_even_with_approval(self):
        self.prepare()
        self.approve()
        decline(self.run_dir, "user rejected candidate execution")
        with self.assertRaises(ValueError):
            candidate(self.run_dir)
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())
        self.assertEqual(self.assert_valid_report()["status"], "INCONCLUSIVE")

    def test_coordinated_runtime_and_manifest_tampering_is_detected(self):
        self.prepare()
        runtime = self.run_dir / "guard/guard.test.mjs"
        runtime.write_text(runtime.read_text(encoding="utf-8") + "\n// weakened guard\n", encoding="utf-8")
        manifest_path = self.run_dir / "guard/manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["guard_files_sha256"]["guard.test.mjs"] = hashlib.sha256(runtime.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "GUARD_UNPROVEN")
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())
        self.assertTrue(self.assert_valid_report()["guard"]["history"])

    def test_falsification_cannot_target_unknown_case(self):
        mutation = json.loads(self.mutation_path.read_text(encoding="utf-8"))
        mutation["target_case_ids"] = ["case/not-present"]
        self.mutation_path.write_text(json.dumps(mutation), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())

    def test_baseline_mutation_blocks_candidate_before_execution(self):
        prepared = self.prepare()
        baseline_source = Path(prepared["baseline_root"]) / "src/index.js"
        baseline_source.write_text(baseline_source.read_text(encoding="utf-8").replace("return a + b;", "return a - b;"), encoding="utf-8")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())
        report = self.assert_valid_report()
        self.assertFalse(report["baseline"]["immutable_copy"])

    def test_guard_tampering_is_reported_as_guard_unproven(self):
        self.prepare()
        with (self.run_dir / "expected.results.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("\n")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "GUARD_UNPROVEN")
        self.assertFalse((self.run_dir / "candidate.results.jsonl").exists())
        report = self.assert_valid_report()
        self.assertTrue(report["guard"]["history"])
        self.assertFalse(report["guard"]["valid"])

    def test_existing_test_failure_is_regression_even_when_behavior_matches(self):
        self.prepare("read-only")
        test = self.root / "test/existing.test.js"
        test.write_text(test.read_text(encoding="utf-8").replace("assert.equal(add(2, 3), 5)", "assert.equal(add(2, 3), 6)"), encoding="utf-8")
        result = candidate(self.run_dir)
        self.assertEqual(result["status"], "REGRESSION_DETECTED", result)
        report = self.assert_valid_report()
        self.assertEqual(report["existing_tests"]["status"], "FAILED")
        self.assertEqual(report["comparisons"][0]["status"], "OBSERVED_EQUIVALENT")

    def test_workflow_cli_executes_full_permission_gate(self):
        prepared = subprocess.run(
            [
                sys.executable, str(SCRIPT), "prepare", "--root", str(self.root),
                "--cases", str(self.cases_path), "--run-dir", str(self.run_dir),
                "--interface", "node_module", "--target", "src/index.js",
                "--mode", "full", "--mutation", str(self.mutation_path),
            ],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(prepared.returncode, 0, prepared.stdout + prepared.stderr)
        permitted = subprocess.run(
            [
                sys.executable, str(SCRIPT), "approve", "--run-dir", str(self.run_dir),
                "--action", "source_edit", "--approval-id", "approval-cli",
                "--scope", "src/index.js only", "--files", "src/index.js",
            ],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(permitted.returncode, 0, permitted.stdout + permitted.stderr)
        self.edit_module("return b + a;")
        evaluated = subprocess.run(
            [sys.executable, str(SCRIPT), "candidate", "--run-dir", str(self.run_dir)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(evaluated.returncode, 0, evaluated.stdout + evaluated.stderr)
        self.assertEqual(json.loads(evaluated.stdout)["status"], "OBSERVED_EQUIVALENT")
        self.assert_valid_report()

    def test_workflow_contains_no_dependency_or_git_mutation_commands(self):
        source = (Path(__file__).resolve().parents[1] / "lcg/workflow.py").read_text(encoding="utf-8")
        forbidden = ("npm install", "yarn add", "pnpm add", "git commit", "git push", "git reset", "git clean", "git checkout", "git switch")
        for command in forbidden:
            with self.subTest(command=command):
                self.assertNotIn(command, source)


if __name__ == "__main__":
    unittest.main()
