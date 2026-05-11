from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from concurrent.futures import ThreadPoolExecutor

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.runner import RunnerSpec, MountSpec
from backend.app.engine.state import RunState


class TestExecutorLaunchInvariantsFast(unittest.TestCase):
    def test_launch_exception_marks_failed_and_writes_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            task = TaskDef(
                task_id="task__boom",
                module_name="test",
                scope_key="a",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 1, "mem_gb": 1},
                runner_key="test",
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
                backend="none",
                image=None,
                command=["/bin/true"],
                mounts=[],
                workdir=str(run_dir),
                env={},
                run_root=str(run_dir),
            )
            with mock.patch("backend.app.engine.executor.render_runner_spec", return_value=runner_spec):
                with mock.patch(
                    "backend.app.engine.executor.subprocess.Popen",
                    side_effect=FileNotFoundError("nope"),
                ):
                    execute_run(
                        manifest=manifest,
                        graph=graph,
                        spec=mock.Mock(),
                        run_dir=run_dir,
                        runtime=runtime,
                        task_sigs={},
                        manifest_sha="sha",
                    )

            meta_path = run_dir / "logs" / "tasks" / "task__boom.meta.json"
            stderr_path = run_dir / "logs" / "tasks" / "task__boom.stderr.log"
            self.assertTrue(meta_path.exists())
            self.assertTrue(stderr_path.exists())
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta.get("status"), "failed")
            self.assertNotEqual(meta.get("exit_code"), 0)
            self.assertIn("FileNotFoundError", stderr_path.read_text(encoding="utf-8"))
            state = json.loads((run_dir / "run_state.json").read_text(encoding="utf-8"))
            self.assertNotEqual(state["tasks"]["task__boom"]["state"], "RUNNING")

    def test_abort_before_launch_marks_cancelled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            task = TaskDef(
                task_id="task__abort",
                module_name="test",
                scope_key="a",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 1, "mem_gb": 1},
                runner_key="test",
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
                backend="none",
                image=None,
                command=["/bin/true"],
                mounts=[],
                workdir=str(run_dir),
                env={},
                run_root=str(run_dir),
            )

            real_submit = ThreadPoolExecutor.submit

            def submit_with_abort(self, fn, *args, **kwargs):
                for cell in fn.__closure__ or []:
                    if isinstance(cell.cell_contents, RunState):
                        cell.cell_contents.abort_run = True
                        break
                return real_submit(self, fn, *args, **kwargs)

            with mock.patch("backend.app.engine.executor.render_runner_spec", return_value=runner_spec):
                with mock.patch("backend.app.engine.executor.ThreadPoolExecutor.submit", submit_with_abort):
                    execute_run(
                        manifest=manifest,
                        graph=graph,
                        spec=mock.Mock(),
                        run_dir=run_dir,
                        runtime=runtime,
                        task_sigs={},
                        manifest_sha="sha",
                    )

            meta_path = run_dir / "logs" / "tasks" / "task__abort.meta.json"
            stderr_path = run_dir / "logs" / "tasks" / "task__abort.stderr.log"
            self.assertTrue(meta_path.exists())
            self.assertTrue(stderr_path.exists())
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta.get("status"), "cancelled")
            state = json.loads((run_dir / "run_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["tasks"]["task__abort"]["state"], "CANCELLED")

    def test_running_implies_exec_logged_for_docker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            task = TaskDef(
                task_id="task__docker",
                module_name="test",
                scope_key="a",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 1, "mem_gb": 1},
                runner_key="test",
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
                with mock.patch("backend.app.engine.executor.subprocess.Popen", return_value=popen_obj):
                    execute_run(
                        manifest=manifest,
                        graph=graph,
                        spec=mock.Mock(),
                        run_dir=run_dir,
                        runtime=runtime,
                        task_sigs={},
                        manifest_sha="sha",
                    )
            engine_log = (run_dir / "logs" / "engine.log").read_text(encoding="utf-8")
            self.assertIn("EXEC task__docker", engine_log)


if __name__ == "__main__":
    unittest.main()
