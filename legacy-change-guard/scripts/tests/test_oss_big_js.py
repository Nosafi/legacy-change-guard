from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lcg.evidence import validate_evidence

from oss_big_js import AFTER, BEFORE, SOURCE


EXPECTED = Path(__file__).resolve().parents[2] / "assets" / "oss-big-js-evidence"
WORKFLOW = Path(__file__).resolve().parents[1] / "workflow.py"


class OssBigJsTests(unittest.TestCase):
    def test_oss_reference_evidence_is_complete_and_equivalent(self):
        report = json.loads((EXPECTED / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_evidence(report, EXPECTED), [])
        self.assertEqual(report["status"], "OBSERVED_EQUIVALENT")
        self.assertTrue(report["baseline"]["immutable_copy"])
        self.assertEqual(report["existing_tests"]["status"], "PASSED")
        self.assertEqual(len(report["falsification"]["controls"]), 4)
        self.assertTrue(all(control["status"] == "DETECTED" for control in report["falsification"]["controls"]))
        self.assertEqual(report["changed_files"], ["big.js"])
        for side in ("baseline", "candidate"):
            log = (EXPECTED / f"commands/{side}.existing-tests.log").read_text(encoding="utf-8")
            self.assertIn("47456 of 47456 tests passed", log)

    def test_source_version_license_and_refactor_are_pinned(self):
        source = json.loads((SOURCE.parent.parent.parent / "evals" / "oss-big-js-source.json").read_text(encoding="utf-8"))
        self.assertEqual(source["commit"], "5d6a1879e299b4aecb87bf3aa140ae0086c6a1e2")
        self.assertEqual(source["license"], "MIT")
        self.assertTrue((SOURCE / "LICENCE.md").is_file())
        self.assertEqual(source["dependencies"], [])
        self.assertIn(BEFORE, (SOURCE / "big.js").read_text(encoding="utf-8"))
        self.assertNotIn(AFTER, (SOURCE / "big.js").read_text(encoding="utf-8"))

    def test_kimi_code_cli_scenario_passes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            shutil.copytree(SOURCE, root)
            run_dir = root / ".legacy-change-guard" / "runs" / "kimi-code"
            prepared = subprocess.run(
                [
                    sys.executable, str(WORKFLOW), "prepare", "--root", str(root),
                    "--cases", str(root / "guard-cases.jsonl"), "--run-dir", str(run_dir),
                    "--interface", "node_module", "--target", "big.js",
                    "--mode", "read-only", "--mutation", str(root / "guard-mutations.json"),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(prepared.returncode, 0, prepared.stdout + prepared.stderr)
            target = root / "big.js"
            target.write_text(target.read_text(encoding="utf-8").replace(BEFORE, AFTER, 1), encoding="utf-8")
            evaluated = subprocess.run(
                [sys.executable, str(WORKFLOW), "candidate", "--run-dir", str(run_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(evaluated.returncode, 0, evaluated.stdout + evaluated.stderr)
            self.assertEqual(json.loads(evaluated.stdout)["status"], "OBSERVED_EQUIVALENT")
            report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(validate_evidence(report, run_dir), [])

    def test_client_scope_and_frontmatter_remain_portable(self):
        clients = json.loads((SOURCE.parent.parent.parent / "evals" / "oss-big-js-clients.json").read_text(encoding="utf-8"))
        self.assertEqual(clients["kimi_code"]["status"], "PASSED")
        self.assertEqual(clients["other_clients"]["status"], "NOT_RUN")
        skill = (SOURCE.parent.parent.parent / "SKILL.md").read_text(encoding="utf-8")
        frontmatter = skill.split("---", 2)[1]
        keys = [line.split(":", 1)[0] for line in frontmatter.splitlines() if line and not line.startswith(" ")]
        self.assertEqual(keys, ["name", "description"])
        self.assertNotIn("kimi", frontmatter.lower())


if __name__ == "__main__":
    unittest.main()
