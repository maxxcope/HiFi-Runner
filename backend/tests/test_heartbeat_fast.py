
from __future__ import annotations

import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.state import RunState, TaskStatus, load_run_state, write_run_state
from backend.app.engine.executor import HeartbeatThread, HEARTBEAT_INTERVAL_SEC


def _make_task(
    task_id: str,
    runner_key: str = "ref_index",
    threads: int = 1,
    mem_gb: int = 1,
) -> TaskDef:
    return TaskDef(
        task_id=task_id,
        module_name="ref",
        scope_key="",
        inputs=[],
        outputs=[],
        params={},
        resources={"threads": threads, "mem_gb": mem_gb, "gpu": 0, "io": 0},
        runner_key=runner_key,
    )


class TestHeartbeatWritesDuringRun(unittest.TestCase):

    def test_heartbeat_writes_updated_utc_multiple_times(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            nodes = [_make_task("t1")]
            graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
            manifest = {"workload_meta": {"samples": {}}}
            state = RunState(
                run_id="heartbeat_test",
                created_utc="2025-01-01T00:00:00Z",
                updated_utc="2025-01-01T00:00:00Z",
                overall_state="RUNNING",
                tasks={
                    "t1": TaskStatus(
                        task_id="t1",
                        module_name="ref",
                        runner_key="ref_index",
                        state="RUNNING",
                        started_utc="2025-01-01T00:00:00Z",
                    ),
                },
            )
            lock = threading.Lock()
            heartbeat = HeartbeatThread(run_dir, state, manifest, graph, lock)
            heartbeat.start()
            try:
                                                         
                time.sleep(HEARTBEAT_INTERVAL_SEC * 2.5)
                                                           
                state_path = run_dir / "run_state.json"
                self.assertTrue(state_path.exists(), "run_state.json should exist after heartbeat")
                loaded = load_run_state(run_dir)
                self.assertNotEqual(
                    loaded.updated_utc,
                    "2025-01-01T00:00:00Z",
                    "updated_utc should have been updated by heartbeat",
                )
                self.assertIsNotNone(loaded.estimated_seconds_remaining)
            finally:
                heartbeat.stop()
                heartbeat.join(timeout=2.0)

    def test_heartbeat_stops_when_overall_state_not_running(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            nodes = [_make_task("t1")]
            graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
            manifest = {"workload_meta": {}}
            state = RunState(
                run_id="stop_test",
                created_utc="2025-01-01T00:00:00Z",
                updated_utc="2025-01-01T00:00:00Z",
                overall_state="RUNNING",
                tasks={"t1": TaskStatus(task_id="t1", module_name="ref", runner_key="ref_index", state="PENDING")},
            )
            lock = threading.Lock()
            heartbeat = HeartbeatThread(run_dir, state, manifest, graph, lock)
            heartbeat.start()
            time.sleep(HEARTBEAT_INTERVAL_SEC * 0.5)
            state.overall_state = "DONE"
            heartbeat.join(timeout=HEARTBEAT_INTERVAL_SEC * 2 + 1.0)
            self.assertFalse(heartbeat.is_alive(), "Heartbeat should exit when overall_state is DONE")

    def test_heartbeat_survives_exception_and_continues(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            nodes = [_make_task("t1")]
            graph = TaskGraph(nodes=nodes, edges=[], determinism_hash="")
            manifest = {"workload_meta": {}}
            state = RunState(
                run_id="exc_test",
                created_utc="2025-01-01T00:00:00Z",
                updated_utc="2025-01-01T00:00:00Z",
                overall_state="RUNNING",
                tasks={"t1": TaskStatus(task_id="t1", module_name="ref", runner_key="ref_index", state="RUNNING", started_utc="2025-01-01T00:00:00Z")},
            )
            lock = threading.Lock()
            heartbeat = HeartbeatThread(run_dir, state, manifest, graph, lock)
            call_count = 0

            def update_eta_raise_once(*args: object, **kwargs: object) -> None:
                nonlocal call_count
                call_count += 1
                if call_count == 1:
                    raise RuntimeError("Simulated heartbeat failure")
                                                                                                             

            with patch("backend.app.engine.executor._update_estimated_remaining", side_effect=update_eta_raise_once):
                heartbeat.start()
                time.sleep(HEARTBEAT_INTERVAL_SEC * 2.5)
                self.assertTrue(heartbeat.is_alive(), "Heartbeat should still be alive after exception")
                self.assertGreaterEqual(call_count, 2, "Heartbeat should retry after exception")
            heartbeat.stop()
            heartbeat.join(timeout=2.0)
