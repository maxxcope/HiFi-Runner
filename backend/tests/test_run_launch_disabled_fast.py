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


class TestRunLaunchDisabledFast(unittest.TestCase):
    def test_launch_fails_when_runtime_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bam = tmp_path / "demo.bam"
            bai = tmp_path / "demo.bam.bai"
            bam.write_text("demo", encoding="utf-8")
            bai.write_text("demo", encoding="utf-8")
            cfg = {
                "schema_version": 1,
                "run": {
                    "name": "disabled_launch",
                    "description": "",
                    "output_root": str(tmp_path),
                    "mode": "single_mouse",
                    "dry_run": False,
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
                            "bam_path": str(bam),
                            "bai_path": str(bai),
                        }
                    ],
                },
                "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1"]}], "pedigree": {"enabled": False, "relationships": []}},
                "modules": {"qc": {"enabled": True}},
                "containers": {"backend": "none", "allow_native": False, "images": {}},
                "reporting": {},
            }

            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                res = client.post("/api/run/launch", json={"config": cfg})
                self.assertEqual(res.status_code, 400, res.text)
                detail = res.json().get("detail", "")
                self.assertIn("Execution engine is disabled/not implemented in this build.", detail)
                self.assertIn("containers.allow_native", detail)


if __name__ == "__main__":
    unittest.main()
