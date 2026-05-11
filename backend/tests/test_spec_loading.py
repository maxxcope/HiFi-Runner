from __future__ import annotations

import unittest
from pathlib import Path

from backend.app.engine.spec_loader import load_spec_bundle


class TestSpecLoading(unittest.TestCase):
    def test_spec_bundle_loads(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        bundle = load_spec_bundle(spec_dir)
        self.assertTrue(bundle.modules.module_keys_order)
        self.assertTrue(bundle.artifacts.artifacts)


if __name__ == "__main__":
    unittest.main()
