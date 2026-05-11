from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.runner import RunnerSpec


def _runner_for(task: TaskDef, run_dir: Path) -> RunnerSpec:
    if task.runner_key == "snv_make_examples":
        cmd = ["bash", "-lc", "sleep 0.3"]
    else:
        cmd = ["bash", "-lc", "echo ok"]
    return RunnerSpec(
        backend="none",
        image=None,
        command=cmd,
        mounts=[],
        workdir=str(run_dir),
        env={},
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


class TestExecutorSnvHeadroomGuardFast(unittest.TestCase):
    def test_non_snv_task_temporarily_queued_by_headroom_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)

            snv_a = TaskDef(
                task_id="snv_make_examples__A",
                module_name="snv",
                scope_key="A",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 32, "mem_gb": 1, "gpu": 0, "io": 0},
                runner_key="snv_make_examples",
            )
            snv_b = TaskDef(
                task_id="snv_make_examples__B",
                module_name="snv",
                scope_key="B",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 32, "mem_gb": 1, "gpu": 0, "io": 0},
                runner_key="snv_make_examples",
            )
            other = TaskDef(
                task_id="other__X",
                module_name="other",
                scope_key="X",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 16, "mem_gb": 1, "gpu": 0, "io": 0},
                runner_key="other",
            )
            graph = TaskGraph(nodes=[snv_a, snv_b, other], edges=[], determinism_hash="x")
            runtime = RuntimeConfig(
                max_workers=3,
                fail_fast=True,
                container_backend="none",
                allow_native=True,
                dry_run=False,
            )
            manifest = {"run": {"run_id": "run123"}}

            with mock.patch("backend.app.engine.executor.get_cpu_budget", return_value=56):
                with mock.patch("backend.app.engine.executor.get_ram_budget", return_value=240):
                    with mock.patch(
                        "backend.app.engine.executor.render_runner_spec",
                        side_effect=lambda task, *_: _runner_for(task, run_dir),
                    ):
                        execute_run(manifest, graph, mock.Mock(), run_dir, runtime, {}, "sha")

            engine_log = (run_dir / "logs" / "engine.log").read_text(encoding="utf-8")
            self.assertIn("queued_due_to_cpu_headroom_guard", engine_log)
            self.assertIn("admitted_after_guard_release", engine_log)

    def test_snv_call_variants_not_blocked_by_headroom_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)

            snv_a = TaskDef(
                task_id="snv_make_examples__A",
                module_name="snv",
                scope_key="A",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 32, "mem_gb": 1, "gpu": 0, "io": 0},
                runner_key="snv_make_examples",
            )
            snv_b = TaskDef(
                task_id="snv_make_examples__B",
                module_name="snv",
                scope_key="B",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 32, "mem_gb": 1, "gpu": 0, "io": 0},
                runner_key="snv_make_examples",
            )
            snv_call = TaskDef(
                task_id="snv_call_variants__A",
                module_name="snv",
                scope_key="A",
                inputs=[],
                outputs=[],
                params={"use_gpu": True},
                resources={"threads": 8, "mem_gb": 1, "gpu": 1, "io": 0},
                runner_key="snv_call_variants",
            )
            graph = TaskGraph(nodes=[snv_a, snv_b, snv_call], edges=[], determinism_hash="x")
            runtime = RuntimeConfig(
                max_workers=3,
                fail_fast=True,
                container_backend="none",
                allow_native=True,
                dry_run=False,
            )
            manifest = {"run": {"run_id": "run123"}}

            with mock.patch("backend.app.engine.executor.get_cpu_budget", return_value=56):
                with mock.patch("backend.app.engine.executor.get_ram_budget", return_value=240):
                    with mock.patch(
                        "backend.app.engine.executor.render_runner_spec",
                        side_effect=lambda task, *_: _runner_for(task, run_dir),
                    ):
                        state = execute_run(manifest, graph, mock.Mock(), run_dir, runtime, {}, "sha")

            self.assertEqual(state.tasks["snv_call_variants__A"].state, "DONE")


if __name__ == "__main__":
    unittest.main()

