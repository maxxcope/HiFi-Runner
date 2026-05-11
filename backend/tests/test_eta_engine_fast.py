
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import backend.app.engine.utils.eta_engine as eta_engine_mod
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.state import RunState, TaskStatus
from backend.app.engine.utils.eta_engine import compute_eta_seconds
from backend.app.engine.utils.timing_heuristics import estimate_task_seconds_for_task
from backend.app.engine.utils.timing_model import (
    compute_within_run_scaling,
    get_default_timing_model_path,
    get_scaling_for_task,
    load_model,
    save_model,
    ingest_performance_into_model,
)


def _make_task(
    task_id: str,
    runner_key: str,
    scope_key: str = "",
    threads: int = 1,
    mem_gb: int = 1,
    gpu: int = 0,
    io: int = 0,
) -> TaskDef:
    return TaskDef(
        task_id=task_id,
        module_name=runner_key.split("_")[0] if "_" in runner_key else runner_key,
        scope_key=scope_key,
        inputs=[],
        outputs=[],
        params={},
        resources={"threads": threads, "mem_gb": mem_gb, "gpu": gpu, "io": io},
        runner_key=runner_key,
    )


class TestEtaEngineSimulation(unittest.TestCase):

    def test_two_independent_tasks_parallel(self) -> None:
                                                                                                         
        nodes = [
            _make_task("ref_1", "ref_index", scope_key="", threads=1, mem_gb=1),
            _make_task("ref_2", "ref_index", scope_key="", threads=1, mem_gb=1),
        ]
        edges: list[tuple[str, str]] = []
        graph = TaskGraph(nodes=nodes, edges=edges, determinism_hash="")
        manifest = {"workload_meta": {"samples": {}}}
        state = RunState(
            run_id="test",
            created_utc="2025-01-01T00:00:00Z",
            updated_utc="2025-01-01T00:00:00Z",
            overall_state="RUNNING",
            tasks={
                "ref_1": TaskStatus(task_id="ref_1", module_name="ref", runner_key="ref_index", state="PENDING"),
                "ref_2": TaskStatus(task_id="ref_2", module_name="ref", runner_key="ref_index", state="PENDING"),
            },
        )
        with patch("backend.app.engine.utils.eta_engine.get_cpu_budget", return_value=2), patch(
            "backend.app.engine.utils.eta_engine.get_ram_budget", return_value=100
        ):
            eta = compute_eta_seconds(manifest, graph, state, now_utc=0.0, run_dir=None)
        self.assertIsNotNone(eta)
                                                                               
        self.assertGreaterEqual(eta, 9.0)
        self.assertLessEqual(eta, 12.0)

    def test_two_independent_tasks_serial_by_cpu(self) -> None:
                                                                
        nodes = [
            _make_task("ref_1", "ref_index", threads=1, mem_gb=1),
            _make_task("ref_2", "ref_index", threads=1, mem_gb=1),
        ]
        graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
        manifest = {"workload_meta": {"samples": {}}}
        state = RunState(
            run_id="test",
            created_utc="2025-01-01T00:00:00Z",
            updated_utc="2025-01-01T00:00:00Z",
            overall_state="RUNNING",
            tasks={
                "ref_1": TaskStatus(task_id="ref_1", module_name="ref", runner_key="ref_index", state="PENDING"),
                "ref_2": TaskStatus(task_id="ref_2", module_name="ref", runner_key="ref_index", state="PENDING"),
            },
        )
        with patch("backend.app.engine.utils.eta_engine.get_cpu_budget", return_value=1), patch(
            "backend.app.engine.utils.eta_engine.get_ram_budget", return_value=100
        ):
            eta = compute_eta_seconds(manifest, graph, state, now_utc=0.0, run_dir=None)
        self.assertIsNotNone(eta)
        self.assertGreaterEqual(eta, 19.0)
        self.assertLessEqual(eta, 22.0)

    def test_gpu_budget_serializes_two_gpu_tasks(self) -> None:
                                                                                                 
        nodes = [
            _make_task("g1", "toolcheck", threads=1, mem_gb=4, gpu=1),
            _make_task("g2", "toolcheck", threads=1, mem_gb=4, gpu=1),
        ]
        graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
        manifest = {"workload_meta": {"samples": {}}}
        state = RunState(
            run_id="test",
            created_utc="2025-01-01T00:00:00Z",
            updated_utc="2025-01-01T00:00:00Z",
            overall_state="RUNNING",
            tasks={
                "g1": TaskStatus(task_id="g1", module_name="toolcheck", runner_key="toolcheck", state="PENDING"),
                "g2": TaskStatus(task_id="g2", module_name="toolcheck", runner_key="toolcheck", state="PENDING"),
            },
        )
        with patch("backend.app.engine.utils.eta_engine.get_cpu_budget", return_value=8), patch(
            "backend.app.engine.utils.eta_engine.get_ram_budget", return_value=100
        ):
            eta = compute_eta_seconds(manifest, graph, state, now_utc=0.0, run_dir=None)
        self.assertIsNotNone(eta)
                                                          
        self.assertGreaterEqual(eta, 18.0)
        self.assertLessEqual(eta, 24.0)

    def test_eta_ticks_down_with_running_task(self) -> None:
                                                                                             
        nodes = [_make_task("running_1", "ref_index", threads=1, mem_gb=1)]
        graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
        manifest = {"workload_meta": {"samples": {}}}
        started = "2025-01-01T00:00:00Z"
        state = RunState(
            run_id="test",
            created_utc="2025-01-01T00:00:00Z",
            updated_utc="2025-01-01T00:00:00Z",
            overall_state="RUNNING",
            tasks={
                "running_1": TaskStatus(
                    task_id="running_1",
                    module_name="ref",
                    runner_key="ref_index",
                    state="RUNNING",
                    started_utc=started,
                ),
            },
        )
                                                  
        import calendar
        start_epoch = calendar.timegm(time.strptime(started[:19], "%Y-%m-%dT%H:%M:%S"))
        now1 = start_epoch + 2.0                               
        now2 = start_epoch + 6.0                               
        with patch("backend.app.engine.utils.eta_engine.get_cpu_budget", return_value=1), patch(
            "backend.app.engine.utils.eta_engine.get_ram_budget", return_value=100
        ):
            eta1 = compute_eta_seconds(manifest, graph, state, now_utc=now1, run_dir=None)
            eta2 = compute_eta_seconds(manifest, graph, state, now_utc=now2, run_dir=None)
        self.assertIsNotNone(eta1)
        self.assertIsNotNone(eta2)
        self.assertGreater(eta1, eta2, "ETA should decrease as RUNNING task progresses")

    def test_iteration_cap_returns_fallback_not_partial(self) -> None:
                                                                                                            
        nodes = [
            _make_task("ref_1", "ref_index", threads=1, mem_gb=1),
            _make_task("ref_2", "ref_index", threads=1, mem_gb=1),
            _make_task("ref_3", "ref_index", threads=1, mem_gb=1),
        ]
        graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
        manifest = {"workload_meta": {"samples": {}}}
        state = RunState(
            run_id="cap_test",
            created_utc="2025-01-01T00:00:00Z",
            updated_utc="2025-01-01T00:00:00Z",
            overall_state="RUNNING",
            tasks={
                "ref_1": TaskStatus(task_id="ref_1", module_name="ref", runner_key="ref_index", state="PENDING"),
                "ref_2": TaskStatus(task_id="ref_2", module_name="ref", runner_key="ref_index", state="PENDING"),
                "ref_3": TaskStatus(task_id="ref_3", module_name="ref", runner_key="ref_index", state="PENDING"),
            },
        )
        with patch("backend.app.engine.utils.eta_engine.get_cpu_budget", return_value=1), patch(
            "backend.app.engine.utils.eta_engine.get_ram_budget", return_value=100
        ), patch.object(eta_engine_mod.logger, "warning") as mock_warn:
            eta = compute_eta_seconds(
                manifest, graph, state, now_utc=0.0, run_dir=None, iteration_limit=2
            )
                                                                                                      
            self.assertIsNotNone(eta, "should return fallback ETA, not None")
                                                                                      
            self.assertGreaterEqual(eta, 10.0, "fallback should be at least one task's estimate")
            mock_warn.assert_called_once()

    def test_no_remaining_tasks_returns_zero(self) -> None:
        nodes = [_make_task("done_1", "ref_index")]
        graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
        manifest = {"workload_meta": {}}
        state = RunState(
            run_id="test",
            created_utc="2025-01-01T00:00:00Z",
            updated_utc="2025-01-01T00:00:00Z",
            overall_state="RUNNING",
            tasks={
                "done_1": TaskStatus(
                    task_id="done_1",
                    module_name="ref",
                    runner_key="ref_index",
                    state="DONE",
                ),
            },
        )
        eta = compute_eta_seconds(manifest, graph, state, now_utc=0.0, run_dir=None)
        self.assertEqual(eta, 0.0)


class TestTimingHeuristicsGpu(unittest.TestCase):
    def test_snv_call_variants_gpu_estimate_lower_than_cpu(self) -> None:
                                                                       
        manifest = {"workload_meta": {"samples": {"S1": {"bam_file_size_bytes": 4 * 1024**3}}}}
        task_cpu = _make_task("call_S1", "snv_call_variants", scope_key="S1", gpu=0)
        task_gpu = _make_task("call_S1", "snv_call_variants", scope_key="S1", gpu=1)
        cpu_sec = estimate_task_seconds_for_task(manifest, task_cpu)
        gpu_sec = estimate_task_seconds_for_task(manifest, task_gpu)
        self.assertLess(gpu_sec, cpu_sec)

    def test_sv_discover_sharded_estimate_scales_with_region_count(self) -> None:
        bam_gb = 400
        manifest = {"workload_meta": {"samples": {"S1": {"bam_file_size_bytes": bam_gb * 1024**3}}}}
        task_one = _make_task("sv_one", "sv_discover", scope_key="S1", threads=16, mem_gb=128)
        task_shard = _make_task("sv_shard", "sv_discover", scope_key="S1", threads=16, mem_gb=128)
        task_shard.params = {"sv_region_count": 20}

        one_sec = estimate_task_seconds_for_task(manifest, task_one)
        shard_sec = estimate_task_seconds_for_task(manifest, task_shard)

                                                                              
        self.assertLess(shard_sec, one_sec / 5.0)
                                                                                        
        self.assertGreater(shard_sec * 20.0, one_sec)
        self.assertLess(shard_sec * 20.0, one_sec * 1.5)


class TestTimingModel(unittest.TestCase):
    def test_within_run_scaling_empty_csv(self) -> None:
        with self.subTest("missing file"):
            scaling = compute_within_run_scaling(Path("/nonexistent/performance.csv"), {})
            self.assertEqual(scaling, {})

    def test_get_scaling_default_one(self) -> None:
        k = get_scaling_for_task("unknown_key", 0, {}, {})
        self.assertEqual(k, 1.0)

    def test_load_save_model_roundtrip(self) -> None:
                                                                               
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "runs" / "2025-01-01T00-00-00Z_test"
            run_dir.mkdir(parents=True)
            path = get_default_timing_model_path(run_dir)
            self.assertIsNotNone(path)
            self.assertIn("timing_models", str(path))
            self.assertEqual(path.parent, (run_dir.parent / "timing_models").resolve())
            save_model({"ref_index": {"multiplier": 1.2, "count": 5}}, path=path)
            loaded = load_model(path=path)
            self.assertEqual(loaded.get("ref_index", {}).get("multiplier"), 1.2)

    def test_default_timing_model_path_under_temp_no_repo_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "out" / "run_123"
            run_dir.mkdir(parents=True)
            path = get_default_timing_model_path(run_dir)
            self.assertIsNotNone(path)
            self.assertTrue(str(path).startswith(tmp), "path must be under temp dir, not repo")
        self.assertIsNone(get_default_timing_model_path(None))
