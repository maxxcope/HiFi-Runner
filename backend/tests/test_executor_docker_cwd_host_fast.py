from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.runner import MountSpec, RunnerSpec


class TestExecutorDockerCwdHostFast(unittest.TestCase):
    def test_executor_docker_ignores_container_workdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            task = TaskDef(
                task_id="qc__a",
                module_name="test",
                scope_key="a",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 1, "mem_gb": 1},
                runner_key="qc",
            )
            graph = TaskGraph(nodes=[task], edges=[], determinism_hash="x")
            manifest = {"run": {"run_id": "run123"}}
            runtime = RuntimeConfig(
                max_workers=1,
                fail_fast=False,
                container_backend="none",
                allow_native=True,
                dry_run=False,
            )
            runner_spec = RunnerSpec(
                backend="docker",
                image="example/image:1.0",
                command=["/bin/true"],
                mounts=[
                    MountSpec(host_path=str(run_dir / "data"), container_path="/data"),
                    MountSpec(host_path=str(run_dir / "reference"), container_path="/reference"),
                ],
                workdir="/data",
                env={},
                run_root=str(run_dir),
            )
            popen_obj = SimpleNamespace(returncode=0, communicate=lambda: ("", ""))
            with mock.patch("backend.app.engine.executor.render_runner_spec", return_value=runner_spec):
                with mock.patch("backend.app.engine.executor.subprocess.Popen", return_value=popen_obj) as popen:
                    execute_run(
                        manifest=manifest,
                        graph=graph,
                        spec=mock.Mock(),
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
