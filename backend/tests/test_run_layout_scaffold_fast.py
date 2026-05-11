from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.run_layout import create_run_folder


class TestRunLayoutScaffoldFast(unittest.TestCase):
    def test_scaffold_creates_expected_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            result = create_run_folder(tmp_dir, "test_run", {"run": {"name": "test"}})
            run_dir = Path(result["run_dir"])

            self.assertTrue(run_dir.exists())
            self.assertTrue(run_dir.is_dir())

            expected_dirs = [
                "logs",
                "logs/tasks",
                "provenance",
                "data/samples",
                "data/cohort/compare/within_mouse",
                "data/cohort/compare/pedigree",
                "data/cohort/compare/reports",
                "reports",
                "reports/plots",
                "_internal",
                "_internal/done",
            ]
            for rel_path in expected_dirs:
                path = run_dir / rel_path
                self.assertTrue(path.exists(), rel_path)
                self.assertTrue(path.is_dir(), rel_path)

            expected_files = [
                "run_config.yaml",
                "run_manifest.json",
                "run_state.json",
                "logs/engine.log",
                "provenance/software_versions.json",
                "provenance/commands.tsv",
                "reports/summary.json",
            ]
            for rel_path in expected_files:
                path = run_dir / rel_path
                self.assertTrue(path.exists(), rel_path)
                self.assertTrue(path.is_file(), rel_path)


if __name__ == "__main__":
    unittest.main()
