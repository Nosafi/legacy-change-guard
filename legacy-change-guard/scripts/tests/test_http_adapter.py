from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from lcg.canonical import read_jsonl, write_jsonl
from lcg.comparer import compare_result_sets
from lcg.node_test_adapter import generate_guard, run_guard

from helpers import make_case, proven_falsification


FIXTURE = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "http-basic"


class HttpAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(FIXTURE, self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def case(self, path, *, method="GET", body=None, case_id=None):
        case = make_case(case_id or f"case/http/{method.lower()}{path}")
        case["interface"] = "http"
        case["target"] = {
            "module": "src/server.js",
            "export": "createServer",
            "transport": "in_process",
            "method": method,
            "path": path,
            "headers": {},
            "body": body,
        }
        case["capture"]["http_headers"] = ["content-type", "x-contract"]
        return case

    def generate(self, cases, label="run", expected=None):
        cases_path = self.root / f"{label}-cases.jsonl"
        write_jsonl(cases_path, cases)
        run_dir = self.root / ".legacy-change-guard" / "runs" / label
        generate_guard(cases_path, run_dir, expected_results=expected)
        return run_dir

    def test_http_contracts_and_external_network_blocking(self):
        repeated_headers = self.case("/headers")
        repeated_headers["capture"]["http_headers"] = ["set-cookie", "x-repeat", "content-type"]
        cases = [
            self.case("/order"),
            self.case("/order", method="POST", body={"price": 4, "quantity": 3}, case_id="case/http/post"),
            self.case("/error"),
            repeated_headers,
            self.case("/external"),
        ]
        run_dir = self.generate(cases)
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        records = {record["case_id"]: record for record in read_jsonl(run_dir / "baseline.results.jsonl")}
        get = records["case/http/get/order"]["observation"]["http"]
        self.assertEqual(get["method"], "GET")
        self.assertEqual(get["path"], "/order")
        self.assertEqual(get["status"], 200)
        self.assertEqual(get["body"], {"total": 53.97, "currency": "USD"})
        self.assertEqual(get["headers"]["x-contract"], "v1")
        self.assertIn("application/json", get["headers"]["content-type"])
        post = records["case/http/post"]["observation"]["http"]
        self.assertEqual(post["status"], 201)
        self.assertEqual(post["body"]["total"], 12)
        error = records["case/http/get/error"]["observation"]["http"]
        self.assertEqual(error["status"], 422)
        self.assertEqual(error["body"]["error"]["name"], "OrderError")
        headers = records["case/http/get/headers"]["observation"]["http"]
        self.assertEqual(headers["headers"]["x-repeat"], ["first", "second"])
        self.assertEqual(headers["headers"]["set-cookie"], ["a=1; Path=/", "b=2; Path=/"])
        external = records["case/http/get/external"]["observation"]["http"]
        self.assertEqual(external["body"]["error"], "LCG_NETWORK_BLOCKED")
        self.assertTrue(result["project_root_unchanged"])

    def test_controlled_http_status_header_and_body_changes_are_regressions(self):
        case = self.case("/order")
        baseline_dir = self.generate([case], "baseline")
        self.assertEqual(run_guard(self.root, baseline_dir, "baseline")["exit_code"], 0)
        source = self.root / "src/server.js"
        source.write_text(
            source.read_text(encoding="utf-8")
            .replace("'x-contract': 'v1'", "'x-contract': 'v2'")
            .replace("json(response, 200, {total: 53.97", "json(response, 201, {total: 54.97"),
            encoding="utf-8",
        )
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
        self.assertIn("/http/status", paths)
        self.assertIn("/http/body/total", paths)
        self.assertIn("/http/headers/x-contract", paths)

    def test_controlled_http_error_format_change_is_detected(self):
        case = self.case("/error")
        baseline_dir = self.generate([case], "baseline")
        self.assertEqual(run_guard(self.root, baseline_dir, "baseline")["exit_code"], 0)
        source = self.root / "src/server.js"
        source.write_text(source.read_text(encoding="utf-8").replace("Invalid order", "Bad order"), encoding="utf-8")
        candidate_dir = self.generate([case], "candidate", baseline_dir / "baseline.results.jsonl")
        self.assertNotEqual(run_guard(self.root, candidate_dir, "candidate")["exit_code"], 0)
        comparison = compare_result_sets(
            [case], read_jsonl(baseline_dir / "baseline.results.jsonl"),
            read_jsonl(candidate_dir / "candidate.results.jsonl"),
            falsification=proven_falsification(), guard_valid=True,
        )
        paths = {difference["path"] for difference in comparison["comparisons"][0]["differences"]}
        self.assertIn("/http/body/error/message", paths)

    def test_repeated_http_case_is_equivalent_and_server_tears_down(self):
        case = self.case("/order", method="POST", body={"price": 2, "quantity": 5}, case_id="case/http/repeat")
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
