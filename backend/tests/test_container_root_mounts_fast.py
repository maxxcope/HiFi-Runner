from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.app.engine.planner import TaskDef
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.runner import run_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle


class TestContainerRootMountsFast(unittest.TestCase):
    def test_docker_mount_uses_flattened_data_and_reference(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "runs" / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "data").mkdir(parents=True, exist_ok=True)
            (run_dir / "reference").mkdir(parents=True, exist_ok=True)
            ext_dir = Path(tmp) / "inputs"
            ext_dir.mkdir(parents=True, exist_ok=True)
            raw_bam = ext_dir / "S1.raw.bam"
            raw_bam.write_text("bam", encoding="utf-8")
            align_task = TaskDef(
                task_id="align__S1",
                module_name="align",
                scope_key="S1",
                inputs=[],
                outputs=[],
                params={"raw_bam_host": str(raw_bam)},
                resources={"threads": 1, "mem_gb": 1},
                runner_key="align",
            )
            manifest = {
                "inputs": {"entry_mode": "raw_hifi"},
                "modules": {"align": {"enabled": True}},
                "containers": {"backend": "docker", "allow_native": False, "images": {}},
            }
            runner_spec = render_runner_spec(align_task, manifest, spec, run_dir)

            stdout_path = run_dir / "logs" / "tasks" / "align.stdout.log"
            stderr_path = run_dir / "logs" / "tasks" / "align.stderr.log"
            with mock.patch(
                "backend.app.engine.runner.subprocess.run",
                return_value=SimpleNamespace(returncode=0),
            ) as mock_run:
                run_runner_spec(runner_spec, stdout_path, stderr_path)
            cmd = mock_run.call_args[0][0]
            joined = " ".join(cmd)
            self.assertIn(f"{run_dir / 'data'}:/data", joined)
            self.assertIn(f"{run_dir / 'reference'}:/reference", joined)
            self.assertIn(f"{ext_dir}:/external/input0:ro", joined)
            self.assertNotIn(f"{run_dir}:/data", joined)
            self.assertNotIn("/data/data", joined)


if __name__ == "__main__":
    unittest.main()
