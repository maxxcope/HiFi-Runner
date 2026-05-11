from __future__ import annotations

import unittest
from pathlib import Path

import yaml


class TestSpecIntegrityFast(unittest.TestCase):
    def test_spec_integrity(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        artifacts_path = spec_dir / "artifacts.yaml"
        modules_path = spec_dir / "modules.yaml"

        artifacts_raw = yaml.safe_load(artifacts_path.read_text(encoding="utf-8"))
        modules_raw = yaml.safe_load(modules_path.read_text(encoding="utf-8"))

        self.assertIsInstance(artifacts_raw, dict, "artifacts.yaml must parse to a mapping")
        self.assertIsInstance(modules_raw, dict, "modules.yaml must parse to a mapping")

        artifacts = artifacts_raw.get("artifacts")
        external_inputs = artifacts_raw.get("external_inputs") or {}
        virtual_inputs = artifacts_raw.get("virtual_inputs") or {}
        modules = modules_raw.get("modules")
        self.assertIsInstance(artifacts, dict, 'artifacts.yaml must contain top-level "artifacts" mapping')
        self.assertIsInstance(modules, dict, 'modules.yaml must contain top-level "modules" mapping')
        self.assertIsInstance(external_inputs, dict, '"external_inputs" must be a mapping when present')
        self.assertIsInstance(virtual_inputs, dict, '"virtual_inputs" must be a mapping when present')

        artifact_ids = list(artifacts.keys())
        external_ids = list(external_inputs.keys())
        virtual_ids = list(virtual_inputs.keys())
        module_ids = list(modules.keys())
        self.assertEqual(
            len(artifact_ids),
            len(set(artifact_ids)),
            "artifacts.yaml contains duplicate artifact IDs",
        )
        self.assertEqual(
            len(external_ids),
            len(set(external_ids)),
            "artifacts.yaml contains duplicate external input IDs",
        )
        self.assertEqual(
            len(virtual_ids),
            len(set(virtual_ids)),
            "artifacts.yaml contains duplicate virtual input IDs",
        )
        self.assertEqual(
            len(module_ids),
            len(set(module_ids)),
            "modules.yaml contains duplicate module IDs",
        )

        missing_requires: dict[str, list[str]] = {}
        missing_produces: dict[str, list[str]] = {}
        artifact_id_set = set(artifact_ids + external_ids + virtual_ids)

        for module_id, module_def in modules.items():
            if not isinstance(module_def, dict):
                continue
            requires = module_def.get("requires_artifacts")
            if requires is None:
                requires = []
            elif not isinstance(requires, list):
                self.fail(f"module {module_id} requires_artifacts must be a list, got {type(requires).__name__}: {requires}")

            produces = module_def.get("produces_artifacts")
            if produces is None:
                produces = []
            elif not isinstance(produces, list):
                self.fail(f"module {module_id} produces_artifacts must be a list, got {type(produces).__name__}: {produces}")
            if requires:
                missing = [a for a in requires if a not in artifact_id_set]
                if missing:
                    missing_requires[module_id] = missing
            if produces:
                missing = [a for a in produces if a not in artifact_id_set]
                if missing:
                    missing_produces[module_id] = missing

        if missing_requires:
            lines = [f"{module_id}: {', '.join(missing)}" for module_id, missing in sorted(missing_requires.items())]
            self.fail("modules with unknown requires_artifacts:\n" + "\n".join(lines))
        if missing_produces:
            lines = [f"{module_id}: {', '.join(missing)}" for module_id, missing in sorted(missing_produces.items())]
            self.fail("modules with unknown produces_artifacts:\n" + "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
