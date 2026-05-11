from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.planner import TaskDef
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle


class TestTrgtRepeatsPathFast(unittest.TestCase):
    def test_trgt_command_uses_reference_tr_catalog_bed(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="tr__S1",
            module_name="tr",
            scope_key="S1",
            inputs=[],
            outputs=[],
            params={"catalog_path": "/data/reference/tr_catalog.bed"},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="tr",
        )
        manifest = {
            "containers": {"backend": "docker", "allow_native": True, "images": {}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            runner_spec = render_runner_spec(task, manifest, spec, run_dir)
        cmd_str = " ".join(runner_spec.command)
        self.assertIn("/reference/tr_catalog.bed", cmd_str)
        self.assertNotIn("/data/reference/tr_catalog.bed", cmd_str)


if __name__ == "__main__":
    unittest.main()
