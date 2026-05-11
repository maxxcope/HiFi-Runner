from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.runner import RunnerSpec
from backend.app.engine.spec_loader import load_spec_bundle


class TestExecutorQcBackendFast(unittest.TestCase):
    def test_qc_renders_docker_backend_and_exec_cwd_none(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        manifest = {
            "run": {"run_id": "run123"},
            "inputs": {"entry_mode": "raw_hifi"},
            "modules": {"align": {"enabled": True}},
            "containers": {"backend": "docker", "allow_native": True, "images": {}},
        }
        task = TaskDef(
            task_id="qc__a",
            module_name="test",
            scope_key="a",
            inputs=[],
            outputs=[],
            params={"tools": ["samtools_stats", "mosdepth"], "analysis_bam_host": "/tmp/a.sorted.bam", "analysis_bai_host": "/tmp/a.sorted.bam.bai"},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="qc",
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            runner_spec = render_runner_spec(task, manifest, spec, run_dir)
            self.assertEqual(runner_spec.backend, "docker")
            self.assertTrue(runner_spec.prebuilt_command)

            graph = TaskGraph(nodes=[task], edges=[], determinism_hash="x")
            runtime = RuntimeConfig(
                max_workers=1,
                fail_fast=False,
                container_backend="none",
                allow_native=True,
                dry_run=False,
            )
            popen_obj = SimpleNamespace(returncode=0, communicate=lambda: ("", ""))
            with mock.patch("backend.app.engine.executor.render_runner_spec", return_value=runner_spec):
                with mock.patch("backend.app.engine.executor.subprocess.Popen", return_value=popen_obj) as popen:
                    execute_run(
                        manifest=manifest,
                        graph=graph,
                        spec=spec,
                        run_dir=run_dir,
                        runtime=runtime,
                        task_sigs={},
                        manifest_sha="sha",
                    )
            kwargs = popen.call_args.kwargs
            self.assertIsNone(kwargs.get("cwd"))
            engine_log = (run_dir / "logs" / "engine.log").read_text(encoding="utf-8")
            self.assertIn("EXEC qc__a", engine_log)
            self.assertIn("cwd=None", engine_log)


if __name__ == "__main__":
    unittest.main()
