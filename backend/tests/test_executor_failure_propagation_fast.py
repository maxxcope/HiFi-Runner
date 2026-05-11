from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.runner import RunnerSpec


class TestExecutorFailurePropagationFast(unittest.TestCase):
    def test_failed_task_cancels_downstream(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            task_a = TaskDef(
                task_id="qc__a",
                module_name="qc",
                scope_key="a",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 1, "mem_gb": 1, "gpu": 0, "io": 0},
                runner_key="qc",
            )
            task_b = TaskDef(
                task_id="snv_postprocess__a",
                module_name="snv",
                scope_key="a",
                inputs=[],
                outputs=[],
                params={},
                resources={"threads": 1, "mem_gb": 1, "gpu": 0, "io": 0},
                runner_key="snv_postprocess",
            )
            graph = TaskGraph(nodes=[task_a, task_b], edges=[("qc__a", "snv_postprocess__a")], determinism_hash="x")
            manifest = {"run": {"run_id": "run123"}}
            runtime = RuntimeConfig(
                max_workers=1,
                fail_fast=False,
                container_backend="none",
                allow_native=True,
                dry_run=False,
            )
            spec_a = RunnerSpec(
                backend="none",
                image=None,
                command=["/bin/false"],
                mounts=[],
                workdir=str(run_dir),
                env={},
                run_root=str(run_dir),
            )
            spec_b = RunnerSpec(
                backend="none",
                image=None,
                command=["/bin/true"],
                mounts=[],
                workdir=str(run_dir),
                env={},
                run_root=str(run_dir),
            )
            popen_obj = SimpleNamespace(returncode=1, communicate=lambda: ("", "failed\n"))
            with mock.patch(
                "backend.app.engine.executor.render_runner_spec",
                side_effect=[spec_a, spec_b],
            ):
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
            self.assertEqual(popen.call_count, 1)

            state = json.loads((run_dir / "run_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["tasks"]["qc__a"]["state"], "ERROR")
            self.assertEqual(state["tasks"]["snv_postprocess__a"]["state"], "CANCELLED")
            self.assertIn("Cancelled after failure", state["tasks"]["snv_postprocess__a"]["error"])


if __name__ == "__main__":
    unittest.main()
