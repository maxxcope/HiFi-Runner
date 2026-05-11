from __future__ import annotations

import unittest
from pathlib import Path

import yaml


class TestSpecParses(unittest.TestCase):
    def test_artifacts_yaml_parses(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        path = repo_root / "documentation" / "artifacts.yaml"
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise AssertionError(f"Failed to parse {path}: {exc}") from exc
        self.assertIsInstance(data, dict)

    def test_modules_yaml_parses(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        path = repo_root / "documentation" / "modules.yaml"
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise AssertionError(f"Failed to parse {path}: {exc}") from exc
        self.assertIsInstance(data, dict)


if __name__ == "__main__":
    unittest.main()
