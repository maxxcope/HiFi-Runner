from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.runner import RunnerSpec


class TestExecutorRecordsTrueExitCodeFast(unittest.TestCase):
    def test_executor_records_true_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            task = TaskDef(
                task_id="task__exit7",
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
                command=["bash", "-c", "echo hi >&2; echo ok; exit 7"],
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

            meta_path = run_dir / "logs" / "tasks" / "task__exit7.meta.json"
            stdout_path = run_dir / "logs" / "tasks" / "task__exit7.stdout.log"
            stderr_path = run_dir / "logs" / "tasks" / "task__exit7.stderr.log"

            self.assertTrue(meta_path.exists())
            self.assertTrue(stdout_path.exists())
            self.assertTrue(stderr_path.exists())

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta.get("exit_code"), 7)
            self.assertEqual(meta.get("status"), "failed")
            self.assertIn("ok", stdout_path.read_text(encoding="utf-8"))
            self.assertIn("hi", stderr_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
