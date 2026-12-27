from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lcg.js_ts_preflight import run_preflight


FIXTURES = Path(__file__).resolve().parents[2] / "assets" / "fixtures" / "preflight"
SCRIPT = Path(__file__).resolve().parents[1] / "js_ts_preflight.py"


def snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*") if path.is_file()
    }


class PreflightFixtureTests(unittest.TestCase):
    def assert_read_only(self, root: Path, result):
        self.assertTrue(result["read_only"])
        self.assertFalse(result["baseline"]["immutable_copy_created"])

    def test_supported_projects_are_recognized(self):
        expected = {
            "js-cli-commonjs": ("javascript", "commonjs", "cli", "src/cli.js"),
            "ts-module-esm": ("typescript", "esm", "node_module", "dist/index.js"),
            "http-api-commonjs": ("javascript", "commonjs", "http", "src/server.js"),
            "react-dom-esm": ("javascript", "esm", "react_dom", "src/component.jsx"),
        }
        for fixture, (language, module_system, interface, target) in expected.items():
            with self.subTest(fixture=fixture):
                root = FIXTURES / fixture
                before = snapshot(root)
                result = run_preflight(root, check_runtime=False)
                self.assert_read_only(root, result)
                self.assertEqual(snapshot(root), before)
                self.assertEqual(result["status"], "READY", result["issues"])
                self.assertEqual(result["adapter"], "javascript-typescript")
                self.assertTrue(result["language_reference_loaded"])
                self.assertEqual(result["project"]["language"], language)
                self.assertEqual(result["project"]["module_system"], module_system)
                self.assertEqual(result["project"]["package_manager"], "npm")
                self.assertEqual(result["interface"]["type"], interface)
                self.assertEqual(result["interface"]["target"], target)
                self.assertEqual(result["test_runner"], "node:test")
                self.assertTrue(result["baseline"]["available"])

    def test_existing_commands_are_reused_not_invented(self):
        result = run_preflight(FIXTURES / "ts-module-esm", check_runtime=False)
        self.assertEqual(result["commands"]["test"][0]["argv"], ["npm", "test"])
        self.assertEqual(result["commands"]["build"][0]["argv"], ["npm", "run", "build"])
        self.assertEqual(result["commands"]["typecheck"][0]["argv"], ["npm", "run", "typecheck"])
        self.assertTrue(result["project"]["tsconfig_present"])

    def test_stray_javascript_does_not_select_adapter(self):
        root = FIXTURES / "stray-js"
        before = snapshot(root)
        result = run_preflight(root, check_runtime=False)
        self.assertEqual(result["status"], "NOT_RUN")
        self.assertIsNone(result["adapter"])
        self.assertFalse(result["language_reference_loaded"])
        self.assertEqual(result["issues"][0]["code"], "PACKAGE_MANIFEST_MISSING")
        self.assertEqual(snapshot(root), before)

    def test_workspaces_stop_with_specific_question(self):
        root = FIXTURES / "ambiguous-workspaces"
        before = snapshot(root)
        result = run_preflight(root, check_runtime=False)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertIsNone(result["adapter"])
        self.assertFalse(result["language_reference_loaded"])
        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("MONOREPO_UNSUPPORTED", codes)
        self.assertIn("MULTIPLE_PACKAGE_ROOTS", codes)
        self.assertTrue(any(issue.get("question") for issue in result["issues"]))
        self.assertEqual(snapshot(root), before)

    def test_ambiguous_interface_requires_explicit_choice(self):
        root = FIXTURES / "ambiguous-interfaces"
        before = snapshot(root)
        ambiguous = run_preflight(root, check_runtime=False)
        self.assertEqual(ambiguous["status"], "INCONCLUSIVE")
        issue = next(issue for issue in ambiguous["issues"] if issue["code"] == "INTERFACE_AMBIGUOUS")
        self.assertIn("--interface", issue["question"])
        resolved = run_preflight(root, interface="cli", check_runtime=False)
        self.assertEqual(resolved["status"], "READY", resolved["issues"])
        self.assertEqual(resolved["interface"]["type"], "cli")
        self.assertEqual(resolved["interface"]["target"], "src/cli.js")
        self.assertEqual(resolved["interface"]["evidence"], "explicit user selection")
        self.assertEqual(snapshot(root), before)

    def test_conflicting_lockfiles_stop_preflight(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            shutil.copytree(FIXTURES / "js-cli-commonjs", root)
            (root / "yarn.lock").write_text("# conflicting lockfile\n", encoding="utf-8")
            before = snapshot(root)
            result = run_preflight(root, check_runtime=False)
            self.assertEqual(result["status"], "INCONCLUSIVE")
            issue = next(issue for issue in result["issues"] if issue["code"] == "PACKAGE_MANAGER_AMBIGUOUS")
            self.assertIn("Which package manager", issue["question"])
            self.assertEqual(result["commands"], {"test": [], "build": [], "typecheck": []})
            self.assertEqual(snapshot(root), before)

    def test_unsafe_or_missing_explicit_target_is_rejected(self):
        root = FIXTURES / "js-cli-commonjs"
        for target in ("../outside.js", "missing.js"):
            with self.subTest(target=target):
                result = run_preflight(root, target=target, check_runtime=False)
                self.assertEqual(result["status"], "INCONCLUSIVE")
                self.assertIn("TARGET_INVALID", {issue["code"] for issue in result["issues"]})

    def test_cli_executes_real_runtime_check_without_project_changes(self):
        root = FIXTURES / "js-cli-commonjs"
        before = snapshot(root)
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["runtime"]["node"]["available"])
        self.assertTrue(result["runtime"]["python"]["available"])
        self.assertEqual(snapshot(root), before)


if __name__ == "__main__":
    unittest.main()
