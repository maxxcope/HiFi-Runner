from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.projects import resolve_hifirunner_home

API_TOKEN = "test-token"
API_HEADERS = {"X-HiFiRunner-Token": API_TOKEN}


class TestHiFiRunnerHomeFast(unittest.TestCase):
    def test_hifirunner_home_override_respected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home)}):
                resolved = resolve_hifirunner_home()
            self.assertEqual(resolved, Path(os.path.realpath(home)))

    def test_hifirunner_home_rejects_relative(self) -> None:
        with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": "relative/home"}):
            with self.assertRaises(RuntimeError) as ctx:
                resolve_hifirunner_home()
        self.assertIn("HIFIRUNNER_HOME must be an absolute path.", str(ctx.exception))

    def test_roots_json_loaded_from_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            browse_root = Path(tmp) / "inputs"
            browse_root.mkdir(parents=True, exist_ok=True)
            home.mkdir(parents=True, exist_ok=True)
            (home / "roots.json").write_text(
                json.dumps({"browse_roots": [{"name": "Inputs", "path": str(browse_root)}]}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                proj_res = client.post("/api/projects/create", json={"name": "Home Test"})
                self.assertEqual(proj_res.status_code, 200, proj_res.text)
                slug = proj_res.json()["project"]["slug"]
                roots_res = client.get("/api/fs/roots", params={"slug": slug})
                self.assertEqual(roots_res.status_code, 200, roots_res.text)
                payload = roots_res.json()
                roots = payload["roots"]
                self.assertIn(str(browse_root), roots)
                self.assertEqual(payload["hifirunner_home"], str(Path(os.path.realpath(home))))
                self.assertEqual(payload["hifirunner_home_source"], "env")
                self.assertEqual(payload["roots_json_path"], str(Path(os.path.realpath(home)) / "roots.json"))

    def test_project_paths_under_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                proj_res = client.post("/api/projects/create", json={"name": "Home Project"})
                self.assertEqual(proj_res.status_code, 200, proj_res.text)
                proj_path = Path(proj_res.json()["project"]["path"])
                self.assertTrue(str(proj_path).startswith(str(Path(os.path.realpath(home)))))

    def test_roots_default_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            default_home = Path(tmp) / "default_home"
            with mock.patch("backend.app.projects.DEFAULT_HIFIRUNNER_HOME", str(default_home)):
                with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}, clear=True):
                    client = TestClient(app, headers=API_HEADERS)
                    proj_res = client.post("/api/projects/create", json={"name": "Default Home"})
                    self.assertEqual(proj_res.status_code, 200, proj_res.text)
                    slug = proj_res.json()["project"]["slug"]
                    (default_home / "roots.json").write_text(
                        json.dumps({"browse_roots": [{"name": "Home", "path": str(default_home)}]}),
                        encoding="utf-8",
                    )
                    roots_res = client.get("/api/fs/roots", params={"slug": slug})
                    self.assertEqual(roots_res.status_code, 200, roots_res.text)
                    payload = roots_res.json()
                    self.assertEqual(payload["hifirunner_home"], str(Path(os.path.realpath(default_home))))
                    self.assertEqual(payload["hifirunner_home_source"], "default")


if __name__ == "__main__":
    unittest.main()
