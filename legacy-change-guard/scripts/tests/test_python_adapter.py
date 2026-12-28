from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from lcg.canonical import read_jsonl, write_jsonl
from lcg.comparer import compare_result_sets
from lcg.python_adapter import generate_python_guard, run_python_guard
from lcg.workflow import approve, candidate, prepare

from helpers import make_case, proven_falsification


FIXTURE = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "python-basic"


class PythonAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(FIXTURE, self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def case(self, export, *, case_id=None, args=None, kind="function", **extra):
        case = make_case(case_id or f"python/{export}")
        case["interface"] = "python_module"
        case["target"].update(module="src/orders.py", export=export, kind=kind, args=args or [], **extra)
        return case

    def cli_case(self, args=None, *, output_files=None):
        case = make_case("python/cli")
        case["interface"] = "cli"
        case["target"] = {"entry": "src/cli.py", "args": args or [], "stdin": "input", "cwd": ".", "env": {}}
        case["capture"]["output_files"] = output_files or []
        if output_files:
            case["controls"]["filesystem"]["writes"] = list(output_files)
        return case

    def http_case(self, path="/order", body=None, case_id=None):
        case = make_case(case_id or f"python/http{path}")
        case["interface"] = "http"
        case["target"] = {"module": "src/app.py", "export": "app", "transport": "in_process", "method": "POST", "path": path, "headers": {"content-type": "application/json"}, "body": body if body is not None else {"price": 4, "quantity": 3}}
        case["capture"]["http_headers"] = ["content-type", "x-contract"]
        return case

    def generate(self, cases, label="run", expected=None):
        cases_path = self.root / f"{label}-cases.jsonl"
        write_jsonl(cases_path, cases)
        run_dir = self.root / ".legacy-change-guard" / "runs" / label
        generate_python_guard(cases_path, run_dir, expected_results=expected, project_root=self.root)
        return run_dir

    def test_module_sync_async_class_error_and_special_values(self):
        cases = [
            self.case("add", args=[2, 3]),
            self.case("async_add", args=[3, 4]),
            self.case("Counter", kind="class_method", constructor_args=[2], method="add", args=[3]),
            self.case("Counter", kind="class_method", constructor_args=[4], method="add_async", args=[5], case_id="python/class-async"),
            self.case("rejected"),
            self.case("special_values"),
        ]
        run_dir = self.generate(cases)
        result = run_python_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        records = {record["case_id"]: record for record in read_jsonl(run_dir / "baseline.results.jsonl")}
        self.assertEqual(records["python/add"]["observation"]["outcome"]["value"], 5)
        self.assertEqual(records["python/async_add"]["observation"]["outcome"]["type"], "resolve")
        self.assertEqual(records["python/Counter"]["observation"]["outcome"]["instance"]["properties"]["value"], 5)
        self.assertEqual(records["python/class-async"]["observation"]["outcome"]["instance"]["properties"]["value"], 9)
        rejected = records["python/rejected"]["observation"]["outcome"]
        self.assertEqual(rejected["type"], "throw")
        self.assertEqual(rejected["value"]["code"], "E_FIXTURE_REJECT")
        special = records["python/special_values"]["observation"]["outcome"]["value"]
        self.assertEqual(special["nan"], {"$lcg": "number", "value": "NaN"})
        self.assertEqual(special["bigint"], {"$lcg": "bigint", "value": "12345678901234567890"})
        self.assertEqual(special["decimal"], {"$lcg": "decimal", "value": "19.995"})
        self.assertEqual(special["tuple"], {"$lcg": "tuple", "items": [1, 2]})
        self.assertEqual(special["set"], {"$lcg": "set", "items": [1, 2]})
        self.assertEqual(special["self"], {"$lcg": "circular", "path": ""})

    def test_cli_wsgi_files_and_external_network(self):
        cases = [self.cli_case(["--fail"]), self.http_case(), self.http_case("/error"), self.case("fetch_external")]
        run_dir = self.generate(cases)
        result = run_python_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        records = {record["case_id"]: record for record in read_jsonl(run_dir / "baseline.results.jsonl")}
        cli = records["python/cli"]["observation"]
        self.assertEqual(cli["exit_code"], 7)
        self.assertIn("cli:--fail:input", cli["stdout"])
        http = records["python/http/order"]["observation"]["http"]
        self.assertEqual(http["status"], 201)
        self.assertEqual(http["body"], {"total": 12, "currency": "USD"})
        self.assertEqual(http["headers"]["x-contract"], "v1")
        error = records["python/http/error"]["observation"]["http"]
        self.assertEqual(error["status"], 422)
        self.assertEqual(error["body"]["error"]["name"], "OrderError")
        external = records["python/fetch_external"]["observation"]["outcome"]
        self.assertEqual(external["value"]["code"], "LCG_NETWORK_BLOCKED")

    def test_cli_timeout_and_explicit_urllib_mock(self):
        cli = self.cli_case(["--never"])
        cli["controls"]["timeout_ms"] = 50
        run_dir = self.generate([cli], "cli-timeout")
        result = run_python_guard(self.root, run_dir, "baseline")
        self.assertNotEqual(result["exit_code"], 0)
        self.assertEqual(result["summary"]["timeout_cases"], 1)
        mocked = self.case("fetch_external", case_id="python/fetch_mocked")
        mocked["controls"]["network"]["routes"] = [{"url": "https://external.test/never-allowed", "status": 200, "headers": {}, "body": "mocked"}]
        run_dir = self.generate([mocked], "network-mock")
        result = run_python_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        record = read_jsonl(run_dir / "baseline.results.jsonl")[0]
        self.assertEqual(record["observation"]["outcome"]["value"]["value"], "bW9ja2Vk")

    def test_overall_timeout_is_honored(self):
        run_dir = self.generate([self.case("never")], "overall-timeout")
        result = run_python_guard(self.root, run_dir, "baseline", timeout_seconds=0.05)
        self.assertEqual(result["exit_code"], 124)
        self.assertTrue(result["timed_out"])

    def test_output_files_and_deterministic_cli(self):
        module = self.case("write_declared_file")
        module["capture"]["output_files"] = ["result.txt"]
        module["controls"]["filesystem"]["writes"] = ["result.txt"]
        cli = self.cli_case(["--write"], output_files=["result.txt"])
        run_dir = self.generate([module, cli])
        result = run_python_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        for record in read_jsonl(run_dir / "baseline.results.jsonl"):
            output = record["observation"]["output_files"][0]
            self.assertIn("time:1735689600;random:", output["content"])
            self.assertFalse(output["missing"])
        self.assertFalse((self.root / "result.txt").exists())
        self.assertTrue(result["project_root_unchanged"])

    def test_timeout_zero_cases_and_controlled_mismatch(self):
        timeout_dir = self.generate([self.case("never")], "timeout")
        timeout = run_python_guard(self.root, timeout_dir, "baseline")
        self.assertNotEqual(timeout["exit_code"], 0)
        self.assertEqual(timeout["summary"]["timeout_cases"], 1)
        zero_dir = self.generate([], "zero")
        zero = run_python_guard(self.root, zero_dir, "baseline")
        self.assertNotEqual(zero["exit_code"], 0)
        case = self.case("add", args=[2, 3])
        baseline_dir = self.generate([case], "baseline")
        self.assertEqual(run_python_guard(self.root, baseline_dir, "baseline")["exit_code"], 0)
        source = self.root / "src/orders.py"
        source.write_text(source.read_text(encoding="utf-8").replace("return a + b", "return a - b"), encoding="utf-8")
        candidate_dir = self.generate([case], "candidate", baseline_dir / "baseline.results.jsonl")
        candidate_result = run_python_guard(self.root, candidate_dir, "candidate")
        self.assertNotEqual(candidate_result["exit_code"], 0)
        comparison = compare_result_sets([case], read_jsonl(baseline_dir / "baseline.results.jsonl"), read_jsonl(candidate_dir / "candidate.results.jsonl"), falsification=proven_falsification(), guard_valid=True)
        self.assertEqual(comparison["status"], "REGRESSION_DETECTED")

    def test_full_python_workflow_with_approval(self):
        case = self.case("add", args=[2, 3])
        write_jsonl(self.root / "cases.jsonl", [case])
        (self.root / "mutation.json").write_text(json.dumps({
            "control_id": "python-return-change", "description": "Change addition to subtraction",
            "path": "src/orders.py", "find": "return a + b", "replace": "return a - b", "target_case_ids": ["python/add"],
        }), encoding="utf-8")
        run_dir = self.root / ".legacy-change-guard" / "runs" / "full"
        prepared = prepare(self.root, self.root / "cases.jsonl", run_dir, interface="python_module", target="src/orders.py", mode="full", mutation_path=self.root / "mutation.json", adapter="python")
        self.assertEqual(prepared["status"], "AWAITING_SOURCE_APPROVAL", prepared)
        approve(run_dir, action="source_edit", approval_id="python-approval", scope="Equivalent Python refactor", files=["src/orders.py"])
        self.edit("return a + b", "return b + a")
        result = candidate(run_dir)
        self.assertEqual(result["status"], "OBSERVED_EQUIVALENT", result)
        report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "OBSERVED_EQUIVALENT")
        self.assertEqual(report["project"]["node_version"], None)
        self.assertEqual(report["existing_tests"]["status"], "PASSED")
        self.assertTrue(all(command["argv"][0] in {"python3", "pytest"} for command in report["commands"]))
        for command in report["commands"]:
            self.assertNotRegex(command["log"], r"[A-Za-z]:\\\\")

    def edit(self, find, replace):
        path = self.root / "src/orders.py"
        path.write_text(path.read_text(encoding="utf-8").replace(find, replace), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
