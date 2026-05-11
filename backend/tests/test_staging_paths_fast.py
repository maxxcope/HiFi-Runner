from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.planner import TaskDef
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle


class TestStagingPathsFast(unittest.TestCase):
    def test_validate_inputs_runner_is_noop(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="validate_inputs__S1",
            module_name="validate_inputs",
            scope_key="S1",
            inputs=["/data/inputs/S1.bam", "/data/inputs/S1.bam.bai"],
            outputs=[],
            params={},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="validate_inputs",
        )
        manifest = {
            "inputs": {"entry_mode": "aligned_bam"},
            "modules": {},
            "containers": {"backend": "docker", "allow_native": False, "images": {}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "data").mkdir(parents=True, exist_ok=True)
            (run_dir / "reference").mkdir(parents=True, exist_ok=True)
            spec_out = render_runner_spec(task, manifest, spec, run_dir)
        self.assertEqual(spec_out.command, ["/bin/true"])

    def test_align_uses_external_raw_bam_param(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "data").mkdir(parents=True, exist_ok=True)
            (run_dir / "reference").mkdir(parents=True, exist_ok=True)
            ext = tmp_path / "inputs"
            ext.mkdir(parents=True, exist_ok=True)
            raw = ext / "S1.raw.bam"
            raw.write_text("bam", encoding="utf-8")

        task = TaskDef(
            task_id="align__S1",
            module_name="align",
            scope_key="S1",
            inputs=[],
            outputs=[],
            params={"raw_bam_host": str(raw)},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="align",
        )
        manifest = {
            "inputs": {"entry_mode": "raw_hifi"},
            "modules": {"align": {"enabled": True}},
            "containers": {"backend": "docker", "allow_native": False, "images": {}},
        }
        spec_out = render_runner_spec(task, manifest, spec, run_dir)
        cmd = " ".join(spec_out.command)
        self.assertIn("/reference/reference.fasta", cmd)
        self.assertIn("/external/input0/S1.raw.bam", cmd)
        self.assertNotIn("--rg", cmd)


if __name__ == "__main__":
    unittest.main()
