from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend.app.main import app

API_TOKEN = "test-token"
API_HEADERS = {"X-HiFiRunner-Token": API_TOKEN}


def _base_config(output_root: Path) -> dict:
    return {
        "schema_version": 1,
        "run": {
            "name": "misc_api",
            "description": "",
            "output_root": str(output_root),
            "mode": "single_mouse",
            "dry_run": True,
            "max_workers": 1,
            "threads_per_task": 1,
            "mem_gb": 1,
            "fail_fast": True,
        },
        "reference": {"reference_id": "demo_ref", "fasta_path": ""},
        "inputs": {
            "entry_mode": "aligned_bam",
            "samples_manifest": "",
            "hifiraw_root": "",
            "aligned_root": "",
            "samples": [
                {
                    "sample_id": "S1",
                    "mouse_id": "M1",
                    "tissue": "t1",
                    "bam_path": "/tmp/demo.bam",
                    "bai_path": "/tmp/demo.bam.bai",
                }
            ],
        },
        "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1"]}], "pedigree": {"enabled": False, "relationships": []}},
        "modules": {"qc": {"enabled": True}},
        "containers": {"backend": "none", "allow_native": True, "images": {}},
        "reporting": {},
    }


class TestApiMiscEndpointsFast(unittest.TestCase):
    def _client(self, env: dict[str, str]) -> TestClient:
        self._env = mock.patch.dict(os.environ, env)
        self._env.start()
        self.addCleanup(self._env.stop)
        return TestClient(app, headers=API_HEADERS)

    def test_health(self) -> None:
        client = self._client({"HIFIRUNNER_API_TOKEN": API_TOKEN})
        res = client.get("/api/health")
        self.assertEqual(res.status_code, 200, res.text)
        payload = res.json()
        self.assertIn("status", payload)

    def test_validate_export_and_run_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = _base_config(tmp_path)
            bam = tmp_path / "demo.bam"
            bai = tmp_path / "demo.bam.bai"
            bam.write_text("demo", encoding="utf-8")
            bai.write_text("demo", encoding="utf-8")
            cfg["inputs"]["samples"][0]["bam_path"] = str(bam)
            cfg["inputs"]["samples"][0]["bai_path"] = str(bai)
            client = self._client({"HIFIRUNNER_API_TOKEN": API_TOKEN})

            validate = client.post("/api/validate", json={"config": cfg})
            self.assertEqual(validate.status_code, 200, validate.text)
            vpayload = validate.json()
            self.assertIn("ok", vpayload)
            self.assertTrue(vpayload["ok"], validate.text)

            export_res = client.post("/api/export/yaml", json={"config": cfg})
            self.assertEqual(export_res.status_code, 200, export_res.text)
            ypayload = export_res.json()
            self.assertIn("yaml", ypayload)
            self.assertIn("schema_version:", ypayload["yaml"])

            create_res = client.post("/api/run/create", json={"config": cfg})
            self.assertEqual(create_res.status_code, 200, create_res.text)
            created = create_res.json()
            self.assertIn("run_id", created)
            self.assertIn("run_dir", created)
            run_dir = Path(created["run_dir"])
            self.assertTrue(run_dir.exists())

            read_res = client.get("/api/run/config/yaml", params={"run_dir": str(run_dir)})
            self.assertEqual(read_res.status_code, 200, read_res.text)
            rpayload = read_res.json()
            self.assertIn("yaml", rpayload)
            self.assertIn("schema_version:", rpayload["yaml"])

            runs_res = client.get("/api/runs", params={"output_root": str(tmp_path)})
            self.assertEqual(runs_res.status_code, 200, runs_res.text)
            runs_payload = runs_res.json()
            self.assertIn("runs", runs_payload)
            self.assertIsInstance(runs_payload["runs"], list)


if __name__ == "__main__":
    unittest.main()
