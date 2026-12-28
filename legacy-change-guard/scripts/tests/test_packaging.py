from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from lcg.evidence import is_success_status, validate_evidence
from lcg.packaging import build_package, runtime_files, smoke_test_package, validate_skill_tree


ROOT = Path(__file__).resolve().parents[2]


class PackagingTests(unittest.TestCase):
    def test_current_runtime_tree_is_valid_and_contains_only_runtime_files(self):
        self.assertEqual(validate_skill_tree(ROOT), [])
        for path in runtime_files(ROOT):
            relative = path.relative_to(ROOT).as_posix()
            self.assertNotIn("packaging.py", relative)
            self.assertNotIn("trigger_evals.py", relative)
            self.assertNotIn("demo", relative)
            self.assertNotIn("evals", relative)
            self.assertNotIn("tests", relative)

    def test_package_build_validation_and_offline_smoke(self):
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary) / "legacy-change-guard.skill"
            result = build_package(ROOT, package)
            self.assertEqual(result["status"], "VALID")
            self.assertEqual(len(result["sha256"]), 64)
            with zipfile.ZipFile(package) as archive:
                names = archive.namelist()
                self.assertIn("legacy-change-guard/SKILL.md", names)
                self.assertIn("legacy-change-guard/scripts/workflow.py", names)
                self.assertIn("legacy-change-guard/assets/node-test-runtime/case-runner.mjs", names)
                self.assertTrue(all("assets/demo" not in name and "assets/oss" not in name and "evals/" not in name and "scripts/tests" not in name for name in names))
                self.assertTrue(all("packaging.py" not in name and "package_skill.py" not in name for name in names))
            smoke = smoke_test_package(package, Path(temporary) / "smoke")
            self.assertEqual(smoke["status"], "OBSERVED_EQUIVALENT")
            self.assertTrue(smoke["behavioral_success"])
            self.assertTrue(smoke["evidence_valid"])
            self.assertTrue(smoke["baseline_unchanged"])
            self.assertTrue(smoke["offline_install"])
            self.assertEqual(smoke["python_status"], "OBSERVED_EQUIVALENT")

    def test_secret_and_placeholder_detection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "dummy"
            (root / "scripts/lcg").mkdir(parents=True)
            (root / "references").mkdir()
            (root / "assets/node-test-runtime").mkdir(parents=True)
            (root / "SKILL.md").write_text("---\nname: dummy\ndescription: Test skill\n---\n", encoding="utf-8")
            (root / "scripts/lcg/bad.py").write_text("API_KEY = 'supersecretvalue123'\n", encoding="utf-8")
            (root / "scripts/lcg/unfinished.py").write_text("TODO: implement later\n", encoding="utf-8")
            issues = validate_skill_tree(root)
            self.assertTrue(any("secret" in issue for issue in issues))
            self.assertTrue(any("placeholder" in issue for issue in issues))

    def test_non_success_statuses_cannot_be_presented_as_success(self):
        for status in ("REGRESSION_DETECTED", "INTENTIONAL_DIFF", "INCONCLUSIVE", "NOT_RUN", "GUARD_UNPROVEN"):
            with self.subTest(status=status):
                self.assertFalse(is_success_status(status))
        self.assertTrue(is_success_status("OBSERVED_EQUIVALENT"))

    def test_oss_reference_report_remains_complete(self):
        run_dir = ROOT / "assets/oss-big-js-evidence"
        report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_evidence(report, run_dir), [])
        self.assertEqual(report["status"], "OBSERVED_EQUIVALENT")


if __name__ == "__main__":
    unittest.main()
