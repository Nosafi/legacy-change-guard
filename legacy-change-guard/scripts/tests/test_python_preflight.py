from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

from lcg.python_preflight import run_python_preflight


FIXTURES = Path(__file__).resolve().parents[2] / "assets" / "fixtures"


def snapshot(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in root.rglob("*") if path.is_file()}


class PythonPreflightTests(unittest.TestCase):
    def test_supported_python_interfaces(self):
        for interface, target in (("python_module", "src/orders.py"), ("cli", "src/cli.py"), ("http", "src/app.py")):
            with self.subTest(interface=interface):
                root = FIXTURES / "python-basic"
                before = snapshot(root)
                result = run_python_preflight(root, interface=interface, target=target)
                self.assertEqual(result["status"], "READY", result["issues"])
                self.assertEqual(result["adapter"], "python")
                self.assertEqual(result["project"]["language"], "python")
                self.assertEqual(result["interface"]["type"], interface)
                self.assertEqual(result["interface"]["target"], target)
                self.assertEqual(result["test_runner"], "unittest")
                self.assertTrue(result["baseline"]["available"])
                self.assertEqual(snapshot(root), before)

    def test_stray_python_file_does_not_select_adapter(self):
        result = run_python_preflight(FIXTURES / "python-stray")
        self.assertEqual(result["status"], "NOT_RUN")
        self.assertIsNone(result["adapter"])

    def test_nested_python_roots_are_inconclusive(self):
        result = run_python_preflight(FIXTURES / "python-ambiguous", interface="python_module", target="src/app.py")
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertIn("MULTIPLE_PYTHON_ROOTS", {issue["code"] for issue in result["issues"]})
        self.assertTrue(any(issue.get("question") for issue in result["issues"]))
        self.assertIsNone(result["adapter"])
        self.assertFalse(result["language_reference_loaded"])


if __name__ == "__main__":
    unittest.main()
