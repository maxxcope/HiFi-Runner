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


class TestProjectsApiFast(unittest.TestCase):
    def test_create_list_read_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                res = client.post("/api/projects/create", json={"name": "My Project", "description": "demo"})
                self.assertEqual(res.status_code, 200, res.text)
                proj = res.json()["project"]
                slug = proj["slug"]

                proj_dir = home / "projects" / slug
                self.assertTrue((proj_dir / "project.json").exists())
                self.assertTrue((proj_dir / "runs").exists())
                self.assertTrue((proj_dir / "manifests").exists())

                res_list = client.get("/api/projects")
                self.assertEqual(res_list.status_code, 200, res_list.text)
                projects = res_list.json()["projects"]
                self.assertTrue(any(p["slug"] == slug for p in projects))

                res_read = client.get("/api/projects/read", params={"slug": slug})
                self.assertEqual(res_read.status_code, 200, res_read.text)
                payload = res_read.json()
                self.assertEqual(payload["project"]["slug"], slug)
                self.assertFalse(payload["catalog_exists"])

    def test_update_sources_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                proj = client.post("/api/projects/create", json={"name": "Sources"}).json()["project"]
                slug = proj["slug"]

                aligned_root = home / "aligned"
                raw_root = home / "raw"
                ref = home / "ref.fa"
                aligned_root.mkdir(parents=True)
                raw_root.mkdir(parents=True)
                ref.write_text(">ref\nACGT\n", encoding="utf-8")

                res = client.post(
                    "/api/projects/update_sources",
                    json={
                        "slug": slug,
                        "data_sources": {
                            "aligned_root": str(aligned_root),
                            "raw_hifi_root": str(raw_root),
                            "reference_fasta": str(ref),
                        },
                    },
                )
                self.assertEqual(res.status_code, 200, res.text)

                bad = client.post(
                    "/api/projects/update_sources",
                    json={"slug": slug, "data_sources": {"aligned_root": "/does/not/exist"}},
                )
                self.assertEqual(bad.status_code, 400, bad.text)

    def test_fs_list_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                proj = client.post("/api/projects/create", json={"name": "FS"}).json()["project"]
                slug = proj["slug"]

                root = home / "allowed"
                root.mkdir(parents=True)
                (root / "file.txt").write_text("ok", encoding="utf-8")
                (home / "roots.json").write_text(
                    json.dumps({"browse_roots": [{"name": "Allowed", "path": str(root)}]}),
                    encoding="utf-8",
                )

                client.post("/api/projects/update_sources", json={"slug": slug, "data_sources": {"aligned_root": str(root)}})

                res_roots = client.get("/api/fs/roots", params={"slug": slug})
                self.assertEqual(res_roots.status_code, 200, res_roots.text)
                roots = res_roots.json()["roots"]
                self.assertEqual({os.path.realpath(r) for r in roots}, {os.path.realpath(str(root))})

                res_list = client.get("/api/fs/list", params={"slug": slug, "path": str(root)})
                self.assertEqual(res_list.status_code, 200, res_list.text)
                entries = res_list.json()["entries"]
                self.assertTrue(any(e["name"] == "file.txt" for e in entries))

                res_bad = client.get("/api/fs/list", params={"slug": slug, "path": "/"})
                self.assertEqual(res_bad.status_code, 400, res_bad.text)

    def test_build_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                proj = client.post("/api/projects/create", json={"name": "Catalog"}).json()["project"]
                slug = proj["slug"]

                aligned = home / "aligned"
                aligned.mkdir(parents=True)
                bam1 = aligned / "sample1.bam"
                bam2 = aligned / "sample2.bam"
                bam1.write_text("bam", encoding="utf-8")
                bam2.write_text("bam", encoding="utf-8")
                (aligned / "sample1.bam.bai").write_text("bai", encoding="utf-8")

                raw_root = home / "raw"
                raw_root.mkdir(parents=True)

                client.post(
                    "/api/projects/update_sources",
                    json={"slug": slug, "data_sources": {"aligned_root": str(aligned), "raw_hifi_root": str(raw_root)}},
                )

                res = client.post("/api/projects/build_catalog", json={"slug": slug})
                self.assertEqual(res.status_code, 200, res.text)
                summary = res.json()["summary"]
                self.assertEqual(summary["items"], 3)
                self.assertEqual(summary["missing_bai"], 1)

                catalog_res = client.get("/api/projects/catalog", params={"slug": slug})
                self.assertEqual(catalog_res.status_code, 200, catalog_res.text)
                catalog = catalog_res.json()["catalog"]
                kinds = {i["kind"] for i in catalog["items"]}
                self.assertIn("aligned_bam", kinds)
                self.assertIn("raw_hifi_root", kinds)


if __name__ == "__main__":
    unittest.main()
