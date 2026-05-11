from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.engine.state import load_run_state


class TestExecutorOutputPreflightFast(unittest.TestCase):
    def test_preflight_creates_output_dirs_and_roots(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="qc__A",
            module_name="qc",
            scope_key="A",
            inputs=["data/samples/A/input/A.bam"],
            outputs=["data/samples/A/qc/metrics.txt"],
            params={"tools": []},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="validate_inputs",
        )
        graph = TaskGraph(nodes=[task], edges=[], determinism_hash="x")
        manifest = {"run": {"run_id": "test_run"}}
        runtime = RuntimeConfig(max_workers=1, fail_fast=True, container_backend="none", allow_native=True, dry_run=False)
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            input_path = run_dir / "data" / "samples" / "A" / "input" / "A.bam"
            input_path.parent.mkdir(parents=True, exist_ok=True)
            input_path.write_bytes(b"bam")

            def _assert_dirs_and_return_proc(*_args, **_kwargs) -> mock.Mock:
                self.assertTrue((run_dir / "data").exists())
                self.assertTrue((run_dir / "reference").exists())
                self.assertTrue((run_dir / "data" / "samples" / "A" / "qc").exists())
                proc = mock.Mock()
                proc.communicate.return_value = ("", "")
                proc.returncode = 0
                return proc

            with mock.patch(
                "backend.app.engine.executor.subprocess.Popen",
                side_effect=_assert_dirs_and_return_proc,
            ):
                execute_run(manifest, graph, spec, run_dir, runtime, {}, "sha")

    def test_missing_inputs_fail_fast_with_message(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="qc__A",
            module_name="qc",
            scope_key="A",
            inputs=["data/samples/A/input/A.bam"],
            outputs=["data/samples/A/qc/metrics.txt"],
            params={"tools": []},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="validate_inputs",
        )
        graph = TaskGraph(nodes=[task], edges=[], determinism_hash="x")
        manifest = {"run": {"run_id": "test_run"}}
        runtime = RuntimeConfig(max_workers=1, fail_fast=True, container_backend="none", allow_native=True, dry_run=False)
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            execute_run(manifest, graph, spec, run_dir, runtime, {}, "sha")
            state = load_run_state(run_dir)
            self.assertEqual(state.tasks[task.task_id].state, "ERROR")
            self.assertIn("Missing inputs for task", state.tasks[task.task_id].error or "")
            self.assertIn("run_dir=", state.tasks[task.task_id].error or "")
            self.assertIn("run_dir/data -> /data", state.tasks[task.task_id].error or "")

    def test_budget_block_logging_when_task_queued(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
                                                                                    
        t1 = TaskDef(
            task_id="heavy__A",
            module_name="qc",
            scope_key="A",
            inputs=["data/samples/A/input/A.bam"],
            outputs=["data/samples/A/qc/metrics.txt"],
            params={"tools": []},
            resources={"threads": 32, "mem_gb": 1, "gpu": 0, "io": 0},
            runner_key="qc",
        )
        t2 = TaskDef(
            task_id="heavy__B",
            module_name="qc",
            scope_key="B",
            inputs=["data/samples/B/input/B.bam"],
            outputs=["data/samples/B/qc/metrics.txt"],
            params={"tools": []},
            resources={"threads": 32, "mem_gb": 1, "gpu": 0, "io": 0},
            runner_key="qc",
        )
        graph = TaskGraph(nodes=[t1, t2], edges=[], determinism_hash="x")
        manifest = {"run": {"run_id": "test_run"}}
                                                                       
        runtime = RuntimeConfig(
            max_workers=2,
            fail_fast=False,
            container_backend="none",
            allow_native=True,
            dry_run=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)

                                                               
            with mock.patch("backend.app.engine.executor.get_cpu_budget", return_value=32):
                execute_run(manifest, graph, spec, run_dir, runtime, {}, "sha")

            engine_log = (run_dir / "logs" / "engine.log").read_text(encoding="utf-8")
                                                                                  
            self.assertIn("queued: budgets exceeded (cpu)", engine_log)


if __name__ == "__main__":
    unittest.main()
