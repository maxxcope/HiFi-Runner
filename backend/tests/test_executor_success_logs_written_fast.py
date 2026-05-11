from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.runner import RunnerSpec


class TestExecutorSuccessLogsWrittenFast(unittest.TestCase):
    def test_executor_success_logs_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            task = TaskDef(
                task_id="task__ok",
                module_name="test",
                scope_key="scope",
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
                command=["bash", "-c", "echo OUT; echo ERR >&2; exit 0"],
                mounts=[],
                workdir=str(run_dir),
                env={},
                run_root=str(run_dir),
            )

            with mock.patch("backend.app.engine.executor.render_runner_spec", return_value=runner_spec):
                execute_run(
                    manifest=manifest,
                    graph=graph,
                    spec=mock.Mock(),
                    run_dir=run_dir,
                    runtime=runtime,
                    task_sigs={},
                    manifest_sha="sha",
                )

            meta_path = run_dir / "logs" / "tasks" / "task__ok.meta.json"
            stdout_path = run_dir / "logs" / "tasks" / "task__ok.stdout.log"
            stderr_path = run_dir / "logs" / "tasks" / "task__ok.stderr.log"

            self.assertTrue(meta_path.exists())
            self.assertTrue(stdout_path.exists())
            self.assertTrue(stderr_path.exists())

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta.get("exit_code"), 0)
            self.assertEqual(meta.get("status"), "success")
            self.assertIn("OUT", stdout_path.read_text(encoding="utf-8"))
            self.assertIn("ERR", stderr_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
