from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph, build_task_graph
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.engine.state import load_run_state


def _make_popen_proc(returncode: int = 0) -> mock.Mock:
    proc = mock.Mock()
    proc.communicate.return_value = ("", "")
    proc.returncode = returncode
    return proc


class TestFailFastRefIndexQcFast(unittest.TestCase):
    def test_fail_fast_cancels_pending(self) -> None:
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
        graph = TaskGraph(nodes=[t1, t2], edges=[(t1.task_id, t2.task_id)], determinism_hash="x")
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

    def test_fail_fast_ready_tasks_do_not_start(self) -> None:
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
            self.assertEqual(state.aborted, True)
            self.assertEqual(state.aborted_task_id, t1.task_id)
            self.assertEqual(mock_popen.call_count, 1)

    def test_ref_index_edge_for_snv(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        manifest = {
            "run": {"entry_mode": "aligned_bam", "cohort_id": "cohort", "threads_per_task": 1, "mem_gb": 1},
            "reference": {"fasta_path": "/data/ref.fa"},
            "inputs": {"entry_mode": "aligned_bam"},
            "modules": {"snv": {"enabled": True}},
            "containers": {"backend": "none", "allow_native": True, "images": {}},
            "samples": [{"sample_id": "S1", "bam_path": "/tmp/demo.bam", "bai_path": "/tmp/demo.bam.bai"}],
        }
        graph = build_task_graph(manifest, spec)
        ref_task = next(t for t in graph.nodes if t.runner_key == "ref_index")
        snv_make_task = next(t for t in graph.nodes if t.runner_key == "snv_make_examples")
        self.assertIn((ref_task.task_id, snv_make_task.task_id), graph.edges)
        fai_inputs = [i for i in snv_make_task.inputs if "reference.fasta.fai" in i]
        self.assertTrue(fai_inputs, f"SNV make_examples task should have .fai input, got: {snv_make_task.inputs}")

    def test_qc_command_joined(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="qc__S1",
            module_name="qc",
            scope_key="S1",
            inputs=[],
            outputs=[],
            params={
                "tools": ["samtools_stats"],
                "aligned_bam": "data/samples/S1/align/S1.sorted.bam",
                "aligned_bai": "data/samples/S1/align/S1.sorted.bam.bai",
            },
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
            bam = run_dir / "data" / "samples" / "S1" / "align" / "S1.sorted.bam"
            bai = run_dir / "data" / "samples" / "S1" / "align" / "S1.sorted.bam.bai"
            bam.parent.mkdir(parents=True, exist_ok=True)
            bai.parent.mkdir(parents=True, exist_ok=True)
            bam.write_text("bam", encoding="utf-8")
            bai.write_text("bai", encoding="utf-8")
            task.params["analysis_bam_host"] = str(bam)
            task.params["analysis_bai_host"] = str(bai)
            spec_out = render_runner_spec(task, manifest, spec, run_dir)
        cmd = spec_out.command[-1]
        self.assertIn("/data/samples/S1/qc/flagstat.txt", cmd)
        self.assertIn("/data/samples/S1/qc/idxstats.txt", cmd)
        self.assertIn("/data/samples/S1/qc/samtools_stats.txt", cmd)
        self.assertIn("samtools flagstat", cmd)
        self.assertNotIn("\\n", cmd)


if __name__ == "__main__":
    unittest.main()
