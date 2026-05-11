from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run


def _make_popen_proc(returncode: int = 0) -> mock.Mock:
    proc = mock.Mock()
    proc.communicate.return_value = ("", "")
    proc.returncode = returncode
    return proc
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.engine.state import load_run_state


class TestQcSyntaxAndPurge(unittest.TestCase):
    def test_qc_command_syntax(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="qc__S1",
            module_name="qc",
            scope_key="S1",
            inputs=[],
            outputs=[],
            params={"tools": ["samtools_stats"]},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="qc",
        )
        manifest = {
            "inputs": {"entry_mode": "aligned_bam"},
            "modules": {"align": {"enabled": False}},
            "containers": {"backend": "docker", "allow_native": True, "images": {}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            spec_out = render_runner_spec(task, manifest, spec, run_dir)
        cmd = spec_out.command[-1]
        self.assertFalse(cmd.strip().startswith("&&"))
        self.assertFalse(cmd.strip().endswith("&&"))
        self.assertNotIn("&& &&", cmd)

    def test_fail_fast_cancels_ready_and_pending(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        t1 = TaskDef(
            task_id="validate_inputs__A",
            module_name="validate_inputs",
            scope_key="A",
            inputs=[],
            outputs=[],
            params={},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="validate_inputs",
        )
        t2 = TaskDef(
            task_id="validate_inputs__B",
            module_name="validate_inputs",
            scope_key="B",
            inputs=[],
            outputs=[],
            params={},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="validate_inputs",
        )
        graph = TaskGraph(nodes=[t1, t2], edges=[], determinism_hash="x")
        manifest = {"run": {"run_id": "test_run"}}
        runtime = RuntimeConfig(max_workers=1, fail_fast=True, container_backend="none", allow_native=True, dry_run=False)
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            with mock.patch(
                "backend.app.engine.executor.subprocess.Popen",
                side_effect=[_make_popen_proc(1), _make_popen_proc(0)],
            ) as mock_popen:
                execute_run(manifest, graph, spec, run_dir, runtime, {}, "sha")
            state = load_run_state(run_dir)
            self.assertEqual(state.tasks[t1.task_id].state, "ERROR")
            self.assertEqual(state.tasks[t2.task_id].state, "CANCELLED")
            self.assertEqual(mock_popen.call_count, 1)


if __name__ == "__main__":
    unittest.main()
