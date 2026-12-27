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
from lcg.node_test_adapter import generate_guard, run_guard

from helpers import make_case, proven_falsification


FIXTURE = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "node-test-basic"
SCRIPT = Path(__file__).resolve().parents[1] / "node_test_guard.py"


class NodeTestAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(FIXTURE, self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def case(self, export, args=None, case_id=None, timeout_ms=1000):
        case = make_case(case_id or f"case/{export}")
        case["target"].update(module="src/index.js", export=export, args=args or [])
        case["controls"]["timeout_ms"] = timeout_ms
        return case

    def generate(self, cases, label="run", expected=None):
        cases_path = self.root / f"{label}-cases.jsonl"
        write_jsonl(cases_path, cases)
        run_dir = self.root / ".legacy-change-guard" / "runs" / label
        manifest = generate_guard(cases_path, run_dir, expected_results=expected)
        return run_dir, manifest

    def test_sync_async_errors_and_special_values_are_machine_readable(self):
        cases = [
            self.case("add", [1, 2]),
            self.case("asyncAdd", [3, 4]),
            self.case("rejected"),
            self.case("specialValues"),
        ]
        run_dir, manifest = self.generate(cases)
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        self.assertEqual(manifest["planned_cases"], 4)
        self.assertEqual(result["summary"]["planned_cases"], 4)
        self.assertEqual(result["summary"]["actual_cases"], 4)
        self.assertEqual(result["summary"]["completed_cases"], 4)
        records = {record["case_id"]: record for record in read_jsonl(run_dir / "baseline.results.jsonl")}
        self.assertEqual(records["case/add"]["observation"]["outcome"], {"type": "return", "value": 3})
        self.assertEqual(records["case/asyncAdd"]["observation"]["outcome"], {"type": "resolve", "value": 7})
        self.assertEqual(records["case/add"]["observation"]["stdout"], "add:1:2\n")
        rejected = records["case/rejected"]["observation"]["outcome"]
        self.assertEqual(rejected["type"], "reject")
        self.assertEqual(rejected["value"]["code"], "E_FIXTURE_REJECT")
        special = records["case/specialValues"]["observation"]["outcome"]["value"]
        self.assertEqual(special["undefinedValue"], {"$lcg": "undefined"})
        self.assertEqual(special["nan"], {"$lcg": "number", "value": "NaN"})
        self.assertEqual(special["infinity"], {"$lcg": "number", "value": "Infinity"})
        self.assertEqual(special["negativeZero"], {"$lcg": "number", "value": "-0"})
        self.assertEqual(special["bigint"]["value"], "12345678901234567890")
        self.assertEqual(special["date"], {"$lcg": "date", "value": "1970-01-01T00:00:00.000Z"})
        self.assertEqual(special["self"], {"$lcg": "circular", "path": ""})

    def test_baseline_and_candidate_use_same_expected_contract(self):
        case = self.case("add", [2, 5])
        baseline_dir, _ = self.generate([case], "baseline")
        baseline = run_guard(self.root, baseline_dir, "baseline")
        self.assertEqual(baseline["exit_code"], 0, baseline["stdout"] + baseline["stderr"])
        candidate_dir, _ = self.generate(
            [case], "candidate", expected=baseline_dir / "baseline.results.jsonl"
        )
        candidate = run_guard(self.root, candidate_dir, "candidate")
        self.assertEqual(candidate["exit_code"], 0, candidate["stdout"] + candidate["stderr"])
        baseline_record = read_jsonl(baseline_dir / "baseline.results.jsonl")
        candidate_record = read_jsonl(candidate_dir / "candidate.results.jsonl")
        comparison = compare_result_sets(
            [case], baseline_record, candidate_record,
            falsification=proven_falsification(), guard_valid=True,
        )
        self.assertEqual(comparison["status"], "OBSERVED_EQUIVALENT")

    def test_controlled_return_change_fails_guard_and_comparer(self):
        case = self.case("add", [2, 5])
        baseline_dir, _ = self.generate([case], "baseline")
        self.assertEqual(run_guard(self.root, baseline_dir, "baseline")["exit_code"], 0)
        source = self.root / "src/index.js"
        source.write_text(source.read_text(encoding="utf-8").replace("return a + b;", "return a - b;"), encoding="utf-8")
        candidate_dir, _ = self.generate(
            [case], "candidate", expected=baseline_dir / "baseline.results.jsonl"
        )
        candidate = run_guard(self.root, candidate_dir, "candidate")
        self.assertNotEqual(candidate["exit_code"], 0)
        records = read_jsonl(candidate_dir / "candidate.results.jsonl")
        self.assertEqual(records[0]["execution"]["status"], "COMPLETED")
        self.assertEqual(records[0]["observation"]["outcome"]["value"], -3)
        comparison = compare_result_sets(
            [case], read_jsonl(baseline_dir / "baseline.results.jsonl"), records,
            falsification=proven_falsification(), guard_valid=True,
        )
        self.assertEqual(comparison["status"], "REGRESSION_DETECTED")

    def test_timeout_is_recorded_and_returns_nonzero(self):
        run_dir, _ = self.generate([self.case("never", timeout_ms=50)])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertNotEqual(result["exit_code"], 0)
        self.assertEqual(result["summary"]["timeout_cases"], 1)
        record = read_jsonl(run_dir / "baseline.results.jsonl")[0]
        self.assertEqual(record["execution"]["status"], "TIMEOUT")
        self.assertTrue(record["execution"]["timed_out"])
        self.assertIsNone(record["observation"])
        self.assertTrue(Path(result["log"]).is_file())

    def test_overall_timeout_terminates_guard_process_group(self):
        run_dir, _ = self.generate([self.case("never", timeout_ms=5000)])
        result = run_guard(self.root, run_dir, "baseline", timeout_seconds=0.05)
        self.assertEqual(result["exit_code"], 124)
        self.assertTrue(result["timed_out"])
        self.assertFalse(result["valid_counts"])
        self.assertTrue(Path(result["log"]).is_file())

    def test_zero_cases_returns_nonzero(self):
        run_dir, _ = self.generate([])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertNotEqual(result["exit_code"], 0)
        self.assertEqual(result["summary"]["planned_cases"], 0)
        self.assertEqual(result["summary"]["actual_cases"], 0)
        self.assertFalse(result["valid_counts"])

    def test_missing_export_is_technical_failure_not_application_observation(self):
        run_dir, _ = self.generate([self.case("missingExport")])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertNotEqual(result["exit_code"], 0)
        record = read_jsonl(run_dir / "baseline.results.jsonl")[0]
        self.assertEqual(record["execution"]["status"], "FAILED")
        self.assertIsNone(record["observation"])
        self.assertIsNotNone(record["error"])

    def test_child_processes_isolate_shared_module_state(self):
        cases = [self.case("increment", case_id="case/first"), self.case("increment", case_id="case/second")]
        run_dir, _ = self.generate(cases)
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        records = read_jsonl(run_dir / "baseline.results.jsonl")
        self.assertEqual([record["observation"]["outcome"]["value"] for record in records], [1, 1])

    def test_random_and_fake_time_are_reproducible(self):
        cases = [self.case("randomValue"), self.case("fakeNow")]
        baseline_dir, _ = self.generate(cases, "baseline")
        baseline = run_guard(self.root, baseline_dir, "baseline")
        self.assertEqual(baseline["exit_code"], 0, baseline["stdout"] + baseline["stderr"])
        candidate_dir, _ = self.generate(
            cases, "candidate", expected=baseline_dir / "baseline.results.jsonl"
        )
        candidate = run_guard(self.root, candidate_dir, "candidate")
        self.assertEqual(candidate["exit_code"], 0, candidate["stdout"] + candidate["stderr"])
        comparison = compare_result_sets(
            cases,
            read_jsonl(baseline_dir / "baseline.results.jsonl"),
            read_jsonl(candidate_dir / "candidate.results.jsonl"),
            falsification=proven_falsification(), guard_valid=True,
        )
        self.assertEqual(comparison["status"], "OBSERVED_EQUIVALENT")
        now = read_jsonl(candidate_dir / "candidate.results.jsonl")[1]["observation"]["outcome"]["value"]
        self.assertEqual(now, 1735689600000)

    def test_candidate_and_falsification_require_expected_baseline(self):
        run_dir, _ = self.generate([self.case("add", [1, 2])])
        for side in ("candidate", "falsification"):
            with self.subTest(side=side), self.assertRaises(ValueError):
                run_guard(self.root, run_dir, side)
        self.assertFalse((run_dir / "candidate.results.jsonl").exists())
        self.assertFalse((run_dir / "falsification.results.jsonl").exists())

    def test_frozen_artifacts_are_not_overwritten(self):
        case = self.case("add", [1, 1])
        run_dir, _ = self.generate([case])
        self.assertEqual(run_guard(self.root, run_dir, "baseline")["exit_code"], 0)
        with self.assertRaises(FileExistsError):
            generate_guard(run_dir / "cases.jsonl", run_dir)
        with self.assertRaises(FileExistsError):
            run_guard(self.root, run_dir, "baseline")

    def test_existing_tests_run_separately_and_scripts_stay_unchanged(self):
        package = self.root / "package.json"
        original = hashlib.sha256(package.read_bytes()).hexdigest()
        npm = shutil.which("npm")
        self.assertIsNotNone(npm)
        existing = subprocess.run([npm, "test"], cwd=self.root, capture_output=True, text=True, check=False)
        self.assertEqual(existing.returncode, 0, existing.stdout + existing.stderr)
        run_dir, _ = self.generate([self.case("add", [1, 2])])
        guarded = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(guarded["exit_code"], 0, guarded["stdout"] + guarded["stderr"])
        self.assertEqual(guarded["summary"]["planned_cases"], 1)
        self.assertEqual(hashlib.sha256(package.read_bytes()).hexdigest(), original)

    def test_generate_and_run_cli_execute_real_guard(self):
        case = self.case("asyncAdd", [5, 6])
        cases_path = self.root / "cli-cases.jsonl"
        write_jsonl(cases_path, [case])
        run_dir = self.root / ".legacy-change-guard" / "runs" / "cli"
        generated = subprocess.run(
            [sys.executable, str(SCRIPT), "generate", "--cases", str(cases_path), "--run-dir", str(run_dir)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(generated.returncode, 0, generated.stdout + generated.stderr)
        executed = subprocess.run(
            [
                sys.executable, str(SCRIPT), "run", "--project-root", str(self.root),
                "--run-dir", str(run_dir), "--side", "baseline",
            ],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(executed.returncode, 0, executed.stdout + executed.stderr)
        output = json.loads(executed.stdout)
        self.assertTrue(output["valid_counts"])
        self.assertEqual(output["summary"]["completed_cases"], 1)


if __name__ == "__main__":
    unittest.main()
