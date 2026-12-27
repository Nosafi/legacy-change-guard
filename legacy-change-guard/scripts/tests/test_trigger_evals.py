from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lcg.evidence import validate_evidence
from lcg.trigger_evals import ReferenceLoader, evaluate_triggers

from helpers import create_evidence_run


ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals/trigger-cases.json"
DECISIONS = ROOT / "evals/trigger-decisions.json"
SCRIPT = ROOT / "scripts/evaluate_triggers.py"


def snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*") if path.is_file()
    }


def key_shape(value):
    if isinstance(value, dict):
        return {key: key_shape(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [key_shape(item) for item in value]
    return type(value).__name__


class TriggerEvalTests(unittest.TestCase):
    def test_all_trigger_cases_and_reference_choices_pass(self):
        report = evaluate_triggers(CASES, DECISIONS, ROOT)
        self.assertEqual(report["status"], "PASSED", report["issues"])
        self.assertEqual(report["total"], 26)
        self.assertEqual(report["counts"], {"positive": 13, "negative": 8, "ambiguous": 5})
        self.assertTrue(all(case["passed"] for case in report["cases"]))

    def test_negative_and_ambiguous_cases_are_lazy_and_non_mutating(self):
        before = snapshot(ROOT / "evals")
        report = evaluate_triggers(CASES, DECISIONS, ROOT)
        for case in report["cases"]:
            if case["category"] == "negative":
                self.assertEqual(case["decision"], "DO_NOT_ACTIVATE")
                self.assertEqual(case["references"], [])
            if case["category"] == "ambiguous":
                self.assertEqual(case["decision"], "CLARIFY")
                self.assertNotIn("references/javascript-typescript.md", case["references"])
        self.assertEqual(snapshot(ROOT / "evals"), before)

    def test_reference_loader_reads_only_selected_files(self):
        loader = ReferenceLoader(ROOT)
        documents = loader.load(["references/workflow.md", "references/contracts.md"])
        self.assertEqual(set(documents), {"references/workflow.md", "references/contracts.md"})
        self.assertNotIn("references/javascript-typescript.md", loader.opened)

    def test_eval_cli_executes_real_validation(self):
        completed = subprocess.run(
            [
                sys.executable, str(SCRIPT), "--cases", str(CASES),
                "--decisions", str(DECISIONS), "--skill-root", str(ROOT),
            ],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["status"], "PASSED")

    def test_skill_description_covers_activation_and_negative_boundaries(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        for phrase in ("characterization tests", "baseline/candidate", "greenfield", "ordinary test runs", "code explanation", "generic", "browser/production E2E"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, skill)

    def test_russian_and_english_reports_share_machine_contract(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            english = create_evidence_run(root / "en", language="en")
            russian = create_evidence_run(root / "ru", language="ru")
            self.assertEqual(key_shape(english), key_shape(russian))
            self.assertEqual(english["status"], russian["status"])
            self.assertEqual(english["language"], "en")
            self.assertEqual(russian["language"], "ru")
            self.assertEqual(validate_evidence(english, root / "en"), [])
            self.assertEqual(validate_evidence(russian, root / "ru"), [])
            english_markdown = (root / "en/report.md").read_text(encoding="utf-8")
            russian_markdown = (root / "ru/report.md").read_text(encoding="utf-8")
            self.assertIn("Limitations", english_markdown)
            self.assertIn("Residual risks", english_markdown)
            self.assertIn("Ограничения", russian_markdown)
            self.assertIn("Остаточные риски", russian_markdown)
            self.assertIn(english["status"], english_markdown)
            self.assertIn(russian["status"], russian_markdown)


if __name__ == "__main__":
    unittest.main()
