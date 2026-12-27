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
from lcg.execution import TypeScriptToolchainError, baseline_is_unchanged, create_baseline_snapshot
from lcg.node_test_adapter import generate_guard, run_guard

from helpers import make_case, proven_falsification


BASIC = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "node-test-basic"
TYPESCRIPT = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "node-test-typescript"


class NodeInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(BASIC, self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def module_case(self, export, *, kind="function", args=None, case_id=None, **target_extra):
        case = make_case(case_id or f"case/{export}/{kind}")
        case["target"].update(module="src/index.js", export=export, kind=kind, args=args or [], **target_extra)
        return case

    def cli_case(self, args=None, *, case_id="case/cli", stdin="input", output_files=None):
        case = make_case(case_id)
        case["interface"] = "cli"
        case["target"] = {
            "entry": "src/cli.js",
            "args": args or [],
            "stdin": stdin,
            "cwd": ".",
            "env": {"LCG_TEST": "ok"},
        }
        case["capture"]["output_files"] = output_files or []
        if output_files:
            case["controls"]["filesystem"]["writes"] = list(output_files)
        return case

    def generate(self, cases, label="run", expected=None, project_root=None):
        cases_path = self.root / f"{label}-cases.jsonl"
        write_jsonl(cases_path, cases)
        run_dir = self.root / ".legacy-change-guard" / "runs" / label
        manifest = generate_guard(
            cases_path, run_dir, expected_results=expected, project_root=project_root
        )
        return run_dir, manifest

    def test_class_methods_constructors_and_rejected_promises(self):
        cases = [
            self.module_case(
                "Counter", kind="class_method", case_id="case/class/sync",
                constructor_args=[2], method="add", args=[3],
            ),
            self.module_case(
                "Counter", kind="class_method", case_id="case/class/async",
                constructor_args=[4], method="addAsync", args=[5],
            ),
            self.module_case("Counter", kind="constructor", args=[7], case_id="case/class/constructor"),
            self.module_case("rejected", case_id="case/rejected"),
        ]
        run_dir, _ = self.generate(cases)
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        records = {record["case_id"]: record for record in read_jsonl(run_dir / "baseline.results.jsonl")}
        sync = records["case/class/sync"]["observation"]["outcome"]
        self.assertEqual(sync["value"], 5)
        self.assertEqual(sync["instance"]["properties"]["value"], 5)
        self.assertEqual(sync["instance"]["$lcg"], "class_instance")
        async_result = records["case/class/async"]["observation"]["outcome"]
        self.assertEqual(async_result["type"], "resolve")
        self.assertEqual(async_result["instance"]["properties"]["value"], 9)
        constructor = records["case/class/constructor"]["observation"]["outcome"]
        self.assertEqual(constructor["value"]["properties"]["value"], 7)
        self.assertEqual(records["case/rejected"]["observation"]["outcome"]["type"], "reject")

    def test_cli_captures_arguments_stdin_environment_stdout_stderr_and_exit_code(self):
        run_dir, _ = self.generate([self.cli_case(["--fail", "alpha"], stdin="stdin-data")])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        record = read_jsonl(run_dir / "baseline.results.jsonl")[0]
        observation = record["observation"]
        self.assertEqual(observation["outcome"], {"type": "none", "value": None})
        self.assertEqual(observation["stdout"], "cli:--fail,alpha:ok:project:stdin-data\n")
        self.assertEqual(observation["stderr"], "cli-stderr:--fail,alpha\n")
        self.assertEqual(observation["exit_code"], 7)
        self.assertEqual(record["execution"]["status"], "COMPLETED")
        self.assertTrue(result["project_root_unchanged"])

    def test_cli_timeout_kills_process_tree_and_is_machine_readable(self):
        case = self.cli_case(["--never"], case_id="case/cli/timeout")
        case["controls"]["timeout_ms"] = 50
        run_dir, _ = self.generate([case])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertNotEqual(result["exit_code"], 0)
        self.assertEqual(result["summary"]["timeout_cases"], 1)
        record = read_jsonl(run_dir / "baseline.results.jsonl")[0]
        self.assertEqual(record["execution"]["status"], "TIMEOUT")
        self.assertTrue(record["execution"]["timed_out"])
        self.assertTrue(result["project_root_unchanged"])

    def test_declared_output_files_are_captured_without_touching_source(self):
        cases = [
            self.module_case(
                "writeDeclaredFile", case_id="case/module/file",
            ),
            self.cli_case(["--write"], case_id="case/cli/file", output_files=["result.txt"]),
        ]
        cases[0]["capture"]["output_files"] = ["result.txt"]
        cases[0]["controls"]["filesystem"]["writes"] = ["result.txt"]
        run_dir, _ = self.generate(cases)
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        for record in read_jsonl(run_dir / "baseline.results.jsonl"):
            output = record["observation"]["output_files"][0]
            self.assertEqual(output["path"], "result.txt")
            self.assertFalse(output["missing"])
            self.assertIn("time:1735689600000;random:", output["content"])
            self.assertEqual(len(output["sha256"]), 64)
        self.assertFalse((self.root / "result.txt").exists())
        self.assertTrue(result["project_root_unchanged"])

    def test_undeclared_file_effects_fail_without_touching_source(self):
        cases = [
            self.module_case("writeUndeclaredFile", case_id="case/module/undeclared"),
            self.cli_case(["--undeclared"], case_id="case/cli/undeclared"),
        ]
        run_dir, _ = self.generate(cases)
        result = run_guard(self.root, run_dir, "baseline")
        self.assertNotEqual(result["exit_code"], 0)
        records = read_jsonl(run_dir / "baseline.results.jsonl")
        self.assertTrue(all(record["execution"]["status"] == "FAILED" for record in records))
        self.assertTrue(all(record["error"]["code"] == "LCG_UNDECLARED_FILE_WRITE" for record in records))
        self.assertFalse((self.root / "unexpected.txt").exists())
        self.assertTrue(result["project_root_unchanged"])

    def test_network_routes_are_mocked_and_unmatched_requests_are_blocked(self):
        mocked = self.module_case("fetchValue", args=["https://api.test/value"], case_id="case/network/mocked")
        mocked["controls"]["network"]["routes"] = [{
            "method": "GET", "url": "https://api.test/value", "status": 201,
            "headers": {"content-type": "text/plain"}, "body": "mocked",
        }]
        blocked = self.module_case("fetchValue", args=["https://api.test/other"], case_id="case/network/blocked")
        run_dir, _ = self.generate([mocked, blocked])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        records = {record["case_id"]: record for record in read_jsonl(run_dir / "baseline.results.jsonl")}
        mocked_outcome = records["case/network/mocked"]["observation"]["outcome"]
        self.assertEqual(mocked_outcome["value"], {"status": 201, "body": "mocked"})
        blocked_outcome = records["case/network/blocked"]["observation"]["outcome"]
        self.assertEqual(blocked_outcome["type"], "reject")
        self.assertEqual(blocked_outcome["value"]["code"], "LCG_NETWORK_BLOCKED")

    def test_baseline_snapshot_remains_immutable(self):
        snapshot = create_baseline_snapshot(self.root)
        case = self.module_case("writeDeclaredFile", case_id="case/baseline/file")
        case["capture"]["output_files"] = ["result.txt"]
        case["controls"]["filesystem"]["writes"] = ["result.txt"]
        run_dir, _ = self.generate([case])
        result = run_guard(snapshot["root"], run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        self.assertTrue(baseline_is_unchanged(snapshot))
        self.assertTrue(result["project_root_unchanged"])
        self.assertFalse((snapshot["root"] / "result.txt").exists())
        self.assertNotIn(self.root, snapshot["root"].parents)
        shutil.rmtree(snapshot["root"].parent)

    def test_baseline_cli_create_verify_and_detect_mutation(self):
        script = Path(__file__).resolve().parents[1] / "baseline.py"
        destination = self.root.parent / "baseline-copy" / "project"
        manifest = self.root.parent / "baseline-manifest.json"
        created = subprocess.run(
            [
                sys.executable, str(script), "create", "--root", str(self.root),
                "--destination", str(destination), "--manifest", str(manifest),
            ],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
        self.assertTrue(json.loads(created.stdout)["immutable_copy"])
        verified = subprocess.run(
            [sys.executable, str(script), "verify", "--manifest", str(manifest)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)
        (destination / "src/index.js").write_text("mutated\n", encoding="utf-8")
        mutated = subprocess.run(
            [sys.executable, str(script), "verify", "--manifest", str(manifest)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(mutated.returncode, 1)
        self.assertFalse(json.loads(mutated.stdout)["unchanged"])

    def test_typescript_uses_existing_toolchain_without_installing(self):
        self.temporary.cleanup()
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(TYPESCRIPT, self.root)
        cases = [
            self.module_case("add", args=[2, 4], case_id="case/ts/add"),
            self.module_case(
                "Box", kind="class_method", case_id="case/ts/class",
                constructor_args=[4], method="increment", args=[],
            ),
        ]
        for case in cases:
            case["target"]["module"] = "src/index.ts"
        run_dir, manifest = self.generate(cases, project_root=self.root)
        self.assertIn("--experimental-strip-types", manifest["node_args"])
        result = run_guard(self.root, run_dir, "baseline")
        self.assertEqual(result["exit_code"], 0, result["stdout"] + result["stderr"])
        records = read_jsonl(run_dir / "baseline.results.jsonl")
        self.assertEqual(records[0]["observation"]["outcome"]["value"], 6)
        self.assertEqual(records[1]["observation"]["outcome"]["instance"]["properties"]["value"], 5)
        self.assertFalse((self.root / "node_modules").exists())

    def test_missing_typescript_toolchain_stops_before_guard_creation(self):
        self.temporary.cleanup()
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "project"
        shutil.copytree(TYPESCRIPT, self.root)
        package = self.root / "package.json"
        package.write_text(package.read_text(encoding="utf-8").replace("node --experimental-strip-types --test", "node --test"), encoding="utf-8")
        case = self.module_case("add", args=[1, 2], case_id="case/ts/missing")
        case["target"]["module"] = "src/index.ts"
        cases_path = self.root / "cases.jsonl"
        write_jsonl(cases_path, [case])
        before = hashlib.sha256(package.read_bytes()).hexdigest()
        with self.assertRaises(TypeScriptToolchainError):
            generate_guard(cases_path, self.root / ".legacy-change-guard/runs/missing", project_root=self.root)
        self.assertFalse((self.root / ".legacy-change-guard/runs/missing").exists())
        self.assertEqual(hashlib.sha256(package.read_bytes()).hexdigest(), before)
        self.assertFalse((self.root / "node_modules").exists())

    def test_comparer_detects_return_error_stdout_stderr_exit_code_and_file_changes(self):
        cases = [
            self.module_case("add", args=[2, 3], case_id="case/change/return"),
            self.module_case("rejected", case_id="case/change/error"),
            self.cli_case(
                ["--fail", "--write"], case_id="case/change/cli",
                stdin="original", output_files=["result.txt"],
            ),
        ]
        baseline_dir, _ = self.generate(cases, "baseline")
        baseline = run_guard(self.root, baseline_dir, "baseline")
        self.assertEqual(baseline["exit_code"], 0, baseline["stdout"] + baseline["stderr"])
        module = self.root / "src/index.js"
        module.write_text(
            module.read_text(encoding="utf-8")
            .replace("return a + b;", "return a - b;")
            .replace("rejected by fixture", "changed rejection"),
            encoding="utf-8",
        )
        cli = self.root / "src/cli.js"
        cli.write_text(
            cli.read_text(encoding="utf-8")
            .replace("cli:${args.join(',')}", "cli-changed:${args.join(',')}")
            .replace("cli-stderr:${args.join(',')}", "cli-error-changed:${args.join(',')}")
            .replace("input:${input}", "input:changed")
            .replace("process.exitCode = 7", "process.exitCode = 8"),
            encoding="utf-8",
        )
        candidate_dir, _ = self.generate(cases, "candidate", expected=baseline_dir / "baseline.results.jsonl")
        candidate = run_guard(self.root, candidate_dir, "candidate")
        self.assertNotEqual(candidate["exit_code"], 0)
        comparison = compare_result_sets(
            cases,
            read_jsonl(baseline_dir / "baseline.results.jsonl"),
            read_jsonl(candidate_dir / "candidate.results.jsonl"),
            falsification=proven_falsification(), guard_valid=True,
        )
        self.assertEqual(comparison["status"], "REGRESSION_DETECTED")
        paths = {
            difference["path"]
            for case in comparison["comparisons"] for difference in case["differences"]
        }
        self.assertIn("/outcome/value", paths)
        self.assertIn("/outcome/value/message", paths)
        self.assertIn("/stdout", paths)
        self.assertIn("/stderr", paths)
        self.assertIn("/exit_code", paths)
        self.assertIn("/output_files/0/content", paths)
        self.assertIn("/output_files/0/sha256", paths)

    def test_repeated_deterministic_case_is_equivalent(self):
        case = self.cli_case(
            ["--write"], case_id="case/repeat/cli", stdin="repeat", output_files=["result.txt"]
        )
        baseline_dir, _ = self.generate([case], "baseline")
        self.assertEqual(run_guard(self.root, baseline_dir, "baseline")["exit_code"], 0)
        candidate_dir, _ = self.generate([case], "candidate", expected=baseline_dir / "baseline.results.jsonl")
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
