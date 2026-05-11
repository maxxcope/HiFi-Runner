from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.planner import TaskDef
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle


class TestQcContainerImageGuardFast(unittest.TestCase):
    def test_qc_container_uses_pinned_images(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="qc__test",
            module_name="qc",
            scope_key="test",
            inputs=[],
            outputs=[],
            params={},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="qc",
        )
        manifest = {
            "inputs": {"entry_mode": "raw_hifi"},
            "modules": {"align": {"enabled": True}},
            "containers": {"backend": "docker", "allow_native": False, "images": {}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            runner_spec = render_runner_spec(task, manifest, spec, run_dir)
        self.assertIsNotNone(runner_spec.required_images)
        self.assertIn("quay.io/biocontainers/samtools:1.20--h50ea8bc_0", runner_spec.required_images)
        self.assertIn("quay.io/biocontainers/mosdepth:0.3.12--h0ec343a_0", runner_spec.required_images)


if __name__ == "__main__":
    unittest.main()
