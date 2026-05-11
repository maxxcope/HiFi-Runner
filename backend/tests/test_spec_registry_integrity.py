from __future__ import annotations

import unittest
from pathlib import Path

from backend.app.engine.spec_loader import load_spec_bundle


class TestSpecRegistryIntegrity(unittest.TestCase):
    def test_module_artifact_registry_refs(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        bundle = load_spec_bundle(spec_dir)

        artifacts = bundle.artifacts
        allowed = set(artifacts.artifacts.keys())
        allowed |= set(artifacts.external_inputs.keys())
        allowed |= set(artifacts.virtual_inputs.keys())

        missing: list[str] = []
        for module_key, module in bundle.modules.modules.items():
            consumes_fields = [
                ("requires_artifacts", module.requires_artifacts or []),
                ("optional_requires_artifacts", module.optional_requires_artifacts or []),
                ("requires_artifacts_any_of", module.requires_artifacts_any_of or []),
            ]
            for field_name, items in consumes_fields:
                for art_key in items:
                    if art_key not in allowed:
                        missing.append(f"{module_key}.{field_name} -> {art_key}")

            for art_key in module.produces_artifacts or []:
                if art_key not in allowed:
                    missing.append(f"{module_key}.produces_artifacts -> {art_key}")

        if missing:
            detail = "\n".join(f"- {entry}" for entry in sorted(missing))
            self.fail(f"Unknown artifact keys referenced by modules:\n{detail}")


if __name__ == "__main__":
    unittest.main()
