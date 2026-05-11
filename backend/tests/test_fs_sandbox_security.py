from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend.app.main import app

API_TOKEN = "test-token"
API_HEADERS = {"X-HiFiRunner-Token": API_TOKEN}


class TestFsSandboxSecurity(unittest.TestCase):
    def _is_within(self, path: Path, root: Path) -> bool:
        try:
            path = Path(os.path.realpath(path))
            root = Path(os.path.realpath(root))
            path.relative_to(root)
            return True
        except Exception:
            return False

    def _create_project(self, client: TestClient) -> str:
        res = client.post("/api/projects/create", json={"name": "FS Sandbox"})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["project"]["slug"]

    def test_roots_json_defines_roots_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            browse_root = home / "shared"
            browse_root.mkdir(parents=True)
            (home / "roots.json").write_text(
                json.dumps({"browse_roots": [{"name": "Shared", "path": str(browse_root)}]}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                slug = self._create_project(client)

                res = client.get("/api/fs/roots", params={"slug": slug})
                self.assertEqual(res.status_code, 200, res.text)
                roots = res.json()["roots"]
                root_set = {os.path.realpath(r) for r in roots}
                self.assertEqual(root_set, {os.path.realpath(str(browse_root))})

    def test_missing_roots_json_returns_400(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                slug = self._create_project(client)

                res = client.get("/api/fs/roots", params={"slug": slug})
                self.assertEqual(res.status_code, 400, res.text)
                self.assertIn("roots.json is required", res.text.lower())
                self.assertIn(str(home / "roots.json"), res.text)
                self.assertIn("restart the backend", res.text.lower())

                res_list = client.get("/api/fs/list", params={"slug": slug, "path": str(home)})
                self.assertEqual(res_list.status_code, 400, res_list.text)
                self.assertIn("roots.json is required", res_list.text.lower())

    def test_roots_json_invalid_returns_400(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "roots.json").write_text("{", encoding="utf-8")
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                slug = self._create_project(client)

                res = client.get("/api/fs/roots", params={"slug": slug})
                self.assertEqual(res.status_code, 400, res.text)
                self.assertIn("roots.json is required", res.text.lower())

    def test_roots_json_no_valid_entries_returns_400(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "roots.json").write_text(
                json.dumps({"browse_roots": [{"name": "Missing", "path": str(home / "nope")}]}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                slug = self._create_project(client)

                res = client.get("/api/fs/roots", params={"slug": slug})
                self.assertEqual(res.status_code, 400, res.text)
                self.assertIn("roots.json is required", res.text.lower())

    def test_list_rejects_root_and_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            browse_root = home / "allowed"
            browse_root.mkdir(parents=True)
            (home / "roots.json").write_text(
                json.dumps({"browse_roots": [{"name": "Allowed", "path": str(browse_root)}]}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                slug = self._create_project(client)

                res_root = client.get("/api/fs/list", params={"slug": slug, "path": "/"})
                self.assertIn(res_root.status_code, (400, 403), res_root.text)
                self.assertTrue("outside allowed roots" in res_root.text.lower() or "forbidden" in res_root.text.lower())

                res_traversal = client.get("/api/fs/list", params={"slug": slug, "path": "/tmp/../"})
                self.assertIn(res_traversal.status_code, (400, 403), res_traversal.text)

    def test_symlink_escape_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                slug = self._create_project(client)

                allowed_root = home / "allowed"
                allowed_root.mkdir(parents=True)
                (home / "roots.json").write_text(
                    json.dumps({"browse_roots": [{"name": "Allowed", "path": str(allowed_root)}]}),
                    encoding="utf-8",
                )
                outside = Path(tempfile.gettempdir()) / f"hifirunner_outside_{os.getpid()}"
                outside.mkdir(parents=True, exist_ok=True)
                (outside / "secret.txt").write_text("nope", encoding="utf-8")

                try:
                    os.symlink(outside, allowed_root / "escape")
                except OSError as e:
                    self.skipTest(f"symlink not supported: {e}")

                update = client.post(
                    "/api/projects/update_sources",
                    json={"slug": slug, "data_sources": {"aligned_root": str(allowed_root)}},
                )
                self.assertEqual(update.status_code, 200, update.text)
                self.assertEqual(update.json()["project"]["data_sources"]["aligned_root"], str(allowed_root))

                res = client.get("/api/fs/list", params={"slug": slug, "path": str(allowed_root / "escape")})
                self.assertIn(res.status_code, (400, 403), res.text)

    def test_registered_root_allows_inside_blocks_outside(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                slug = self._create_project(client)

                data_root = home / "data"
                data_root.mkdir(parents=True)
                (data_root / "ok.txt").write_text("ok", encoding="utf-8")
                (home / "roots.json").write_text(
                    json.dumps({"browse_roots": [{"name": "Data", "path": str(data_root)}]}),
                    encoding="utf-8",
                )

                outside = Path(tempfile.gettempdir()) / f"hifirunner_outside_{os.getpid()}_2"
                outside.mkdir(parents=True, exist_ok=True)

                update = client.post(
                    "/api/projects/update_sources",
                    json={"slug": slug, "data_sources": {"aligned_root": str(data_root)}},
                )
                self.assertEqual(update.status_code, 200, update.text)
                self.assertEqual(update.json()["project"]["data_sources"]["aligned_root"], str(data_root))

                res_ok = client.get("/api/fs/list", params={"slug": slug, "path": str(data_root)})
                self.assertEqual(res_ok.status_code, 200, res_ok.text)
                self.assertTrue(any(e["name"] == "ok.txt" for e in res_ok.json()["entries"]))

                res_bad = client.get("/api/fs/list", params={"slug": slug, "path": str(outside)})
                self.assertIn(res_bad.status_code, (400, 403), res_bad.text)


if __name__ == "__main__":
    unittest.main()
