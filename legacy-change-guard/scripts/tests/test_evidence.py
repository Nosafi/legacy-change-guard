from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lcg.evidence import is_success_status, validate_evidence
from lcg.reporting import write_reports

from helpers import create_evidence_run


class EvidenceTests(unittest.TestCase):
    def test_complete_evidence_and_cli_validation_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = create_evidence_run(root, language="ru")
            self.assertEqual(validate_evidence(evidence, root), [])
            self.assertEqual(evidence["status"], "OBSERVED_EQUIVALENT")
            report = json.loads((root / "report.json").read_text(encoding="utf-8"))
            self.assertIn("status", report)
            self.assertIn("run_id", report)
            self.assertIn("OBSERVED_EQUIVALENT", (root / "report.md").read_text(encoding="utf-8"))
            script = Path(__file__).resolve().parents[1] / "validate_evidence.py"
            completed = subprocess.run(
                [sys.executable, str(script), str(root / "report.json")],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertTrue(json.loads(completed.stdout)["behavioral_success"])
            evidence_input = root / "evidence-input.json"
            evidence_input.write_text(json.dumps(evidence), encoding="utf-8")
            generated = subprocess.run(
                [sys.executable, str(script.parent / "report.py"), str(evidence_input)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(generated.returncode, 0, generated.stdout + generated.stderr)
            self.assertTrue(json.loads(generated.stdout)["behavioral_success"])

    def test_missing_and_tampered_artifacts_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = create_evidence_run(root)
            (root / "baseline.results.jsonl").unlink()
            issues = validate_evidence(evidence, root)
            self.assertTrue(any("missing required artifact" in issue for issue in issues))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = create_evidence_run(root)
            with (root / "commands/baseline.log").open("a", encoding="utf-8") as handle:
                handle.write("tampered\n")
            issues = validate_evidence(evidence, root)
            self.assertTrue(any("artifact hash mismatch" in issue for issue in issues))

    def test_success_claim_with_zero_cases_or_missed_falsification_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = create_evidence_run(root)
            zero = copy.deepcopy(evidence)
            zero["cases"]["planned"] = 0
            issues = validate_evidence(zero, root)
            self.assertTrue(any("requires planned cases" in issue for issue in issues))
            missed = copy.deepcopy(evidence)
            missed["falsification"]["controls"][0].update(status="MISSED", detected=False)
            issues = validate_evidence(missed, root)
            self.assertTrue(any("status mismatch" in issue for issue in issues))

    def test_non_equivalent_statuses_are_never_behavioral_success(self):
        for status in ("REGRESSION_DETECTED", "INTENTIONAL_DIFF", "INCONCLUSIVE", "NOT_RUN", "GUARD_UNPROVEN"):
            with self.subTest(status=status):
                self.assertFalse(is_success_status(status))
        self.assertTrue(is_success_status("OBSERVED_EQUIVALENT"))

    def test_invalid_successful_report_is_not_written(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = create_evidence_run(root)
            original_report = (root / "report.json").read_bytes()
            invalid = copy.deepcopy(evidence)
            invalid["baseline"]["immutable_copy"] = False
            with self.assertRaises(ValueError):
                write_reports(invalid, root)
            self.assertEqual((root / "report.json").read_bytes(), original_report)

    def test_inventory_and_comparison_clis_execute_real_calls(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = create_evidence_run(root)
            scripts = Path(__file__).resolve().parents[1]
            falsification = root / "falsification.json"
            falsification.write_text(json.dumps(evidence["falsification"]), encoding="utf-8")
            output = root / "cli.diff.json"
            compared = subprocess.run(
                [
                    sys.executable, str(scripts / "compare.py"),
                    "--cases", str(root / "cases.jsonl"),
                    "--baseline", str(root / "baseline.results.jsonl"),
                    "--candidate", str(root / "candidate.results.jsonl"),
                    "--falsification", str(falsification), "--guard-valid",
                    "--output", str(output),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(compared.returncode, 0, compared.stdout + compared.stderr)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["status"], "OBSERVED_EQUIVALENT")
            inventoried = subprocess.run(
                [sys.executable, str(scripts / "inventory.py"), "--root", str(root)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(inventoried.returncode, 0, inventoried.stdout + inventoried.stderr)
            self.assertEqual(json.loads(inventoried.stdout)["status"], "COMPLETE")


if __name__ == "__main__":
    unittest.main()
