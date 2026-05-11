from __future__ import annotations

import os
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app

API_TOKEN = "test-token"
API_HEADERS = {"X-HiFiRunner-Token": API_TOKEN}


class TestRunLogsApiFast(unittest.TestCase):
    def _client(self) -> TestClient:
        return TestClient(app, headers=API_HEADERS)

    def test_logs_endpoint_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "logs").mkdir(parents=True, exist_ok=True)
            (run_dir / "logs" / "engine.log").write_text("ok\n", encoding="utf-8")
            outside = tmp_path / "outside.log"
            outside.write_text("nope\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                with self._client() as client:
                    res = client.get(
                        "/api/run/logs",
                        params={"run_dir": str(run_dir), "view": "file", "which": "../outside.log"},
                    )
            self.assertEqual(res.status_code, 400, res.text)

    def test_logs_endpoint_returns_tail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            log_path = run_dir / "logs" / "engine.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("line1\nline2\nline3\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                with self._client() as client:
                    res = client.get(
                        "/api/run/logs",
                        params={"run_dir": str(run_dir), "view": "file", "which": "logs/engine.log", "lines": 2},
                    )
            self.assertEqual(res.status_code, 200, res.text)
            payload = res.json()
            self.assertIn("line2", payload["log_tail"])
            self.assertIn("line3", payload["log_tail"])
            rels = {s["rel"] for s in payload["log_sources"]}
            self.assertIn("logs/engine.log", rels)

    def test_logs_endpoint_default_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            older = run_dir / "logs" / "old.log"
            newer = run_dir / "logs" / "new.log"
            older.parent.mkdir(parents=True, exist_ok=True)
            older.write_text("old\n", encoding="utf-8")
            time.sleep(0.01)
            newer.write_text("new\n", encoding="utf-8")
            os.utime(older, (older.stat().st_atime, older.stat().st_mtime - 10))
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                with self._client() as client:
                    res = client.get("/api/run/logs", params={"run_dir": str(run_dir), "view": "file"})
            self.assertEqual(res.status_code, 200, res.text)
            payload = res.json()
            self.assertEqual(payload["selected"]["rel"], "logs/new.log")

    def test_logs_endpoint_merged_prioritizes_error_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "logs" / "tasks").mkdir(parents=True, exist_ok=True)
            err_log = run_dir / "logs" / "tasks" / "align__S1.stderr.log"
            err_log.write_text("error line\n", encoding="utf-8")
            (run_dir / "logs" / "engine.log").write_text("engine line\n", encoding="utf-8")
            run_state = run_dir / "run_state.json"
            run_state.write_text(
                '{"overall_state":"ERROR","tasks":{"align__S1":{"state":"ERROR","error":"failed"}}}',
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                with self._client() as client:
                    res = client.get("/api/run/logs", params={"run_dir": str(run_dir), "view": "merged", "lines": 2})
            self.assertEqual(res.status_code, 200, res.text)
            payload = res.json()
            self.assertIn("[align__S1 stderr] error line", payload["merged_tail"])
            self.assertIn("----- align__S1 stderr", payload["merged_tail"])

    def test_logs_endpoint_uses_logs_tasks_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "logs" / "tasks").mkdir(parents=True, exist_ok=True)
            (run_dir / "logs" / "tasks" / "task.stderr.log").write_text("err\n", encoding="utf-8")
            legacy_dir = run_dir / "tasks"
            legacy_dir.mkdir(parents=True, exist_ok=True)
            (legacy_dir / "legacy.stderr.log").write_text("legacy\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                with self._client() as client:
                    res = client.get("/api/run/logs", params={"run_dir": str(run_dir), "view": "merged"})
            self.assertEqual(res.status_code, 200, res.text)
            payload = res.json()
            rels = {s["rel"] for s in payload["log_sources"]}
            self.assertIn("logs/tasks/task.stderr.log", rels)
            self.assertNotIn("tasks/legacy.stderr.log", rels)


if __name__ == "__main__":
    unittest.main()
