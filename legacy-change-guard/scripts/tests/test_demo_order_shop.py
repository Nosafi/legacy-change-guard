from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from demo_order_shop import DEMO, INTERFACES, run_cycle
from lcg.evidence import validate_evidence


EXPECTED = Path(__file__).resolve().parents[2] / "assets" / "demo-order-shop-expected"


class DemoReferenceTests(unittest.TestCase):
    def test_reference_evidence_is_complete_and_portable(self):
        for interface in INTERFACES:
            with self.subTest(interface=interface):
                run_dir = EXPECTED / interface
                report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(validate_evidence(report, run_dir), [])
                self.assertEqual(report["status"], "OBSERVED_EQUIVALENT")
                self.assertTrue(report["baseline"]["immutable_copy"])
                self.assertGreater(report["cases"]["planned"], 0)
                self.assertTrue(report["commands"])
                self.assertTrue(all(isinstance(command["exit_code"], int) for command in report["commands"]))
                self.assertTrue(report["falsification"]["controls"])
                self.assertTrue(all(control["status"] == "DETECTED" for control in report["falsification"]["controls"]))
                self.assertTrue(report["limitations"])
                self.assertTrue(report["residual_risks"])
                self.assertIn("no initial characterization tests", " ".join(report["limitations"]))
                self.assertNotIn("workflow-state.json", {artifact["path"] for artifact in report["artifacts"]})
                for artifact in report["artifacts"]:
                    path = run_dir / artifact["path"]
                    if path.suffix in {".json", ".jsonl", ".md", ".log", ".mjs"}:
                        content = path.read_text(encoding="utf-8")
                        for marker in ("/tmp/", "/var/folders/", "/home/", "/Users/", "file:///"):
                            self.assertNotIn(marker, content, path)
                        self.assertNotRegex(content, r"[A-Za-z]:\\\\", path)

    def test_demo_has_no_initial_characterization_tests(self):
        self.assertFalse((DEMO / "test").exists())
        self.assertFalse((DEMO / "tests").exists())
        package = json.loads((DEMO / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["scripts"]["test"], "node --test")
        self.assertEqual(list(DEMO.glob("src/*.test.*")), [])
        mutations = json.loads((DEMO / "cases/mutations.json").read_text(encoding="utf-8"))
        self.assertEqual({mutation["control_id"] for mutation in mutations}, {
            "rounding", "discount-order", "implicit-default", "error-format", "dom-after-event",
        })


class DemoRegressionTests(unittest.TestCase):
    def test_each_controlled_regression_is_detected_independently(self):
        mutations = json.loads((DEMO / "cases/mutations.json").read_text(encoding="utf-8"))
        scenarios = {
            "rounding": "node_module",
            "discount-order": "cli",
            "implicit-default": "http",
            "error-format": "node_module",
            "dom-after-event": "react_dom",
        }
        for mutation in mutations:
            with self.subTest(control_id=mutation["control_id"]):
                outcome = run_cycle(
                    scenarios[mutation["control_id"]],
                    regression=mutation,
                )
                self.assertEqual(outcome["result"]["status"], "REGRESSION_DETECTED")
                self.assertTrue(outcome["baseline_unchanged"])
                report = outcome["report"]
                self.assertEqual(report["status"], "REGRESSION_DETECTED")
                self.assertTrue(all(control["status"] == "DETECTED" for control in report["falsification"]["controls"]))
                self.assertTrue(any(
                    comparison["status"] == "REGRESSION_DETECTED"
                    for comparison in report["comparisons"]
                ))

    def test_full_cycle_after_clean_offline_install(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            shutil.copytree(DEMO, root, ignore=shutil.ignore_patterns("node_modules", ".legacy-change-guard"))
            npm = shutil.which("npm")
            self.assertIsNotNone(npm)
            lock = root / "package-lock.json"
            before = hashlib.sha256(lock.read_bytes()).hexdigest()
            installed = subprocess.run(
                [npm, "ci", "--offline"], cwd=root, capture_output=True, text=True, check=False,
            )
            self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
            self.assertEqual(hashlib.sha256(lock.read_bytes()).hexdigest(), before)
            outcome = run_cycle("node_module", demo=root)
            self.assertEqual(outcome["result"]["status"], "OBSERVED_EQUIVALENT")
            self.assertTrue(outcome["baseline_unchanged"])


if __name__ == "__main__":
    unittest.main()
