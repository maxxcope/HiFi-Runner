from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend.app.engine.executor import RuntimeConfig, execute_run


def _make_popen_proc(returncode: int = 0) -> Mock:
    proc = Mock()
    proc.communicate.return_value = ("", "")
    proc.returncode = returncode
    return proc
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.signatures import done_sentinel_path, write_task_signatures
from backend.app.engine.spec_loader import load_spec_bundle


class TestIncrementalCacheFast(unittest.TestCase):
    def _make_task(self) -> TaskDef:
        return TaskDef(
            task_id="validate_inputs__S1",
            module_name="validate_inputs",
            scope_key="S1",
            inputs=["/tmp/inputs/S1.bam", "/tmp/inputs/S1.bam.bai"],
            outputs=[],
            params={"entry_mode": "aligned_bam"},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="validate_inputs",
        )

    def _make_graph(self, task: TaskDef) -> TaskGraph:
        return TaskGraph(nodes=[task], edges=[], determinism_hash="demo")

    def _manifest(self) -> dict:
        return {"run": {"run_id": "demo"}, "containers": {"backend": "none"}, "modules": {}}

    def _runtime(self) -> RuntimeConfig:
        return RuntimeConfig(
            max_workers=1,
            fail_fast=True,
            container_backend="none",
            allow_native=True,
            dry_run=False,
        )

    def _create_outputs(self, run_dir: Path, task: TaskDef) -> None:
        for out in task.outputs:
            out_path = run_dir / out
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text("data", encoding="utf-8")

    def test_skip_on_matching_sentinel(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        task = self._make_task()
        graph = self._make_graph(task)

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            write_task_signatures(run_dir, {task.task_id: "sig1"})

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)) as mock_popen:
                execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")
                self.assertEqual(mock_popen.call_count, 1)

            self._create_outputs(run_dir, task)

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)) as mock_popen:
                state = execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")
                self.assertEqual(mock_popen.call_count, 0)
            self.assertEqual(state.tasks[task.task_id].state, "SKIPPED_CACHED")

            sentinel = done_sentinel_path(run_dir, task.task_id)
            self.assertTrue(sentinel.exists())
            payload = json.loads(sentinel.read_text(encoding="utf-8"))
            self.assertEqual(payload.get("signature"), "sig1")

    def test_signature_change_forces_execution(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        task = self._make_task()
        graph = self._make_graph(task)

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            write_task_signatures(run_dir, {task.task_id: "sig1"})

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)):
                execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")

            self._create_outputs(run_dir, task)
            write_task_signatures(run_dir, {task.task_id: "sig2"})

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)) as mock_popen:
                state = execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")
                self.assertEqual(mock_popen.call_count, 1)
            self.assertEqual(state.tasks[task.task_id].state, "DONE")

    def test_missing_output_forces_execution(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        task = self._make_task()
        graph = self._make_graph(task)

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            write_task_signatures(run_dir, {task.task_id: "sig1"})

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)):
                execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")

            self._create_outputs(run_dir, task)
            missing = run_dir / task.outputs[0]
            missing.unlink()

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)) as mock_popen:
                state = execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")
                self.assertEqual(mock_popen.call_count, 1)
            self.assertEqual(state.tasks[task.task_id].state, "DONE")

    def test_disable_cache_forces_execution(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        task = self._make_task()
        graph = self._make_graph(task)

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            write_task_signatures(run_dir, {task.task_id: "sig1"})

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)) as mock_popen:
                execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")
                self.assertEqual(mock_popen.call_count, 1)

            self._create_outputs(run_dir, task)
            sentinel = done_sentinel_path(run_dir, task.task_id)
            self.assertTrue(sentinel.exists())

            with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)) as mock_popen:
                state = execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")
                self.assertEqual(mock_popen.call_count, 0)
            self.assertEqual(state.tasks[task.task_id].state, "SKIPPED_CACHED")

            with patch.dict(os.environ, {"HIFIRUNNER_DISABLE_CACHE": "1"}):
                with patch("backend.app.engine.executor.subprocess.Popen", return_value=_make_popen_proc(0)) as mock_popen:
                    state = execute_run(self._manifest(), graph, spec, run_dir, self._runtime(), {task.task_id: "sig1"}, "")
                    self.assertEqual(mock_popen.call_count, 1)
            self.assertNotEqual(state.tasks[task.task_id].state, "SKIPPED_CACHED")


if __name__ == "__main__":
    unittest.main()
