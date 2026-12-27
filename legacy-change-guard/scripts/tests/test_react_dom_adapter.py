from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lcg.canonical import read_jsonl, write_jsonl
from lcg.comparer import compare_result_sets
from lcg.dom_dependencies import DomDependencyError
from lcg.node_test_adapter import generate_guard, run_guard

from helpers import make_case, proven_falsification


FIXTURE = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "react-dom-basic"
SCRIPT = Path(__file__).resolve().parents[1] / "node_test_guard.py"
DOM_READY = all((FIXTURE / "node_modules" / name).is_dir() for name in ("react", "react-dom", "jsdom"))


class ReactDomDependencyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(FIXTURE, self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def case(self, case_id="case/dom/order-button"):
        case = make_case(case_id)
        case["interface"] = "react_dom"
        case["controls"]["timeout_ms"] = 10000
        case["target"] = {
            "module": "src/OrderButton.js",
            "export": "OrderButton",
            "props": {"initial": 0},
            "events": [
                {"target": "#order-button", "type": "click", "payload": {}},
                {"target": "#order-button", "type": "click", "payload": {}},
            ],
        }
        return case

    def generate(self, cases, label="run", expected=None):
        cases_path = self.root / f"{label}-cases.jsonl"
        write_jsonl(cases_path, cases)
        run_dir = self.root / ".legacy-change-guard" / "runs" / label
        generate_guard(cases_path, run_dir, expected_results=expected, project_root=self.root)
        return run_dir

    def test_missing_dependencies_return_inconclusive_without_changes(self):
        if DOM_READY:
            self.skipTest("dependency gate is tested without installed packages")
        case = self.case()
        package = self.root / "package.json"
        before = hashlib.sha256(package.read_bytes()).hexdigest()
        with self.assertRaises(DomDependencyError):
            self.generate([case])
        self.assertFalse((self.root / ".legacy-change-guard/runs/run").exists())
        self.assertEqual(hashlib.sha256(package.read_bytes()).hexdigest(), before)
        completed = subprocess.run(
            [
                sys.executable, str(SCRIPT), "generate", "--cases", str(self.root / "run-cases.jsonl"),
                "--run-dir", str(self.root / ".legacy-change-guard/runs/cli"),
                "--project-root", str(self.root),
            ],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(completed.returncode, 1, completed.stdout + completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(result["code"], "DOM_DEPENDENCY_MISSING")
        self.assertIn("react", result["missing"])
        self.assertIn("react-dom", result["missing"])
        self.assertIn("jsdom", result["missing"])
        self.assertFalse((self.root / ".legacy-change-guard/runs/cli").exists())
        self.assertEqual(hashlib.sha256(package.read_bytes()).hexdigest(), before)


@unittest.skipUnless(DOM_READY, "React/DOM dependencies are not installed")
class ReactDomExecutionTests(ReactDomDependencyTests):
    def test_render_attributes_text_events_state_and_cleanup(self):
        run_dir = self.generate([self.case()])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        record = read_jsonl(run_dir / "baseline.results.jsonl")[0]
        dom = record["observation"]["dom"]
        self.assertEqual(dom["initial"]["children"][0]["text"], "Add order")
        self.assertEqual(dom["initial"]["children"][0]["attributes"]["data-count"], "0")
        first = dom["after_events"][0]["root"]["children"][0]
        second = dom["after_events"][1]["root"]["children"][0]
        self.assertEqual(first["text"], "Orders: 1")
        self.assertEqual(first["attributes"]["data-count"], "1")
        self.assertEqual(second["text"], "Orders: 2")
        self.assertTrue(second["state"]["disabled"])
        self.assertEqual(dom["cleanup"], {"child_count": 0, "text": "", "unmounted": True})
        self.assertTrue(result["project_root_unchanged"])

    def test_controlled_dom_state_change_is_detected(self):
        case = self.case()
        baseline_dir = self.generate([case], "baseline")
        self.assertEqual(run_guard(self.root, baseline_dir, "baseline")["exit_code"], 0)
        source = self.root / "src/OrderButton.js"
        source.write_text(source.read_text(encoding="utf-8").replace("current + 1", "current + 2"), encoding="utf-8")
        candidate_dir = self.generate([case], "candidate", baseline_dir / "baseline.results.jsonl")
        candidate = run_guard(self.root, candidate_dir, "candidate")
        self.assertNotEqual(candidate["exit_code"], 0)
        comparison = compare_result_sets(
            [case], read_jsonl(baseline_dir / "baseline.results.jsonl"),
            read_jsonl(candidate_dir / "candidate.results.jsonl"),
            falsification=proven_falsification(), guard_valid=True,
        )
        self.assertEqual(comparison["status"], "REGRESSION_DETECTED")
        paths = {difference["path"] for difference in comparison["comparisons"][0]["differences"]}
        self.assertTrue(any(path.startswith("/dom/after_events/0") for path in paths), paths)

    def test_repeated_dom_case_is_equivalent(self):
        case = self.case("case/dom/repeat")
        baseline_dir = self.generate([case], "baseline")
        self.assertEqual(run_guard(self.root, baseline_dir, "baseline")["exit_code"], 0)
        candidate_dir = self.generate([case], "candidate", baseline_dir / "baseline.results.jsonl")
        candidate = run_guard(self.root, candidate_dir, "candidate")
        self.assertEqual(candidate["exit_code"], 0, candidate["stdout"] + candidate["stderr"])
        comparison = compare_result_sets(
            [case], read_jsonl(baseline_dir / "baseline.results.jsonl"),
            read_jsonl(candidate_dir / "candidate.results.jsonl"),
            falsification=proven_falsification(), guard_valid=True,
        )
        self.assertEqual(comparison["status"], "OBSERVED_EQUIVALENT")


if __name__ == "__main__":
    unittest.main()
