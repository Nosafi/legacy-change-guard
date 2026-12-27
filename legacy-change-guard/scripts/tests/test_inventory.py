from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lcg.inventory import inventory_repository


class InventoryTests(unittest.TestCase):
    def test_inventory_is_stable_read_only_and_content_sensitive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "src").mkdir()
            (root / "package.json").write_text('{"name":"fixture"}\n', encoding="utf-8")
            (root / "src/a.js").write_text("module.exports = 1;\n", encoding="utf-8")
            before = sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))
            first = inventory_repository(root)
            second = inventory_repository(root)
            after = sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))
            self.assertEqual(first, second)
            self.assertEqual(before, after)
            self.assertEqual(first["status"], "COMPLETE")
            self.assertIn("package.json", first["manifests"])
            (root / "src/a.js").write_text("module.exports = 2;\n", encoding="utf-8")
            self.assertNotEqual(first["source_tree_sha256"], inventory_repository(root)["source_tree_sha256"])

    def test_guard_runs_dependencies_and_vcs_metadata_are_excluded(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "src").mkdir()
            (root / "src/a.js").write_text("export default 1;\n", encoding="utf-8")
            baseline = inventory_repository(root)
            for directory, name in (("node_modules/pkg", "index.js"), (".git", "config"), (".legacy-change-guard/runs/1", "report.json")):
                path = root / directory / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("ignored\n", encoding="utf-8")
            current = inventory_repository(root)
            self.assertEqual(current["source_tree_sha256"], baseline["source_tree_sha256"])
            self.assertEqual(current["files"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
