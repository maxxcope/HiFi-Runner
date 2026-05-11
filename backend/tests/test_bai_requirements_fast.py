from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.engine.utils.bam_probe import samtools_available

API_TOKEN = "test-token"
API_HEADERS = {"X-HiFiRunner-Token": API_TOKEN}


class TestBaiRequirementsFast(unittest.TestCase):
    def _client(self) -> TestClient:
        return TestClient(app, headers=API_HEADERS)

    def _base_config(self, output_root: str, entry_mode: str, bam_path: str, bai_path: str | None, ref_path: str) -> dict:
        return {
            "schema_version": 1,
            "run": {
                "name": "bai_requirements",
                "description": "",
                "output_root": output_root,
                "mode": "single_mouse",
                "dry_run": True,
                "max_workers": 1,
                "threads_per_task": 1,
                "mem_gb": 1,
                "fail_fast": True,
            },
            "reference": {"reference_id": "ref1", "fasta_path": ref_path},
            "inputs": {
                "entry_mode": entry_mode,
                "samples_manifest": "",
                "hifiraw_root": "",
                "aligned_root": "",
                "samples": [
                    {
                        "sample_id": "S1",
                        "mouse_id": "M1",
                        "tissue": "t1",
                        "bam_path": bam_path,
                        "bai_path": bai_path,
                    }
                ],
            },
            "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1"]}], "pedigree": {"enabled": False, "relationships": []}},
            "modules": {"align": {"enabled": entry_mode == "raw_hifi"}, "qc": {"enabled": entry_mode == "raw_hifi"}},
            "containers": {"backend": "none", "allow_native": True, "images": {}},
            "reporting": {},
        }

    def test_raw_hifi_allows_missing_bai(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        data_dir = repo_root / "backend" / "tests" / "data"
        bam = data_dir / "mini.bam"
        ref = data_dir / "reference.fasta"
        if not bam.exists() or not ref.exists():
            self.skipTest("Missing fixtures")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            output_root = tmp_path / "runs"
            output_root.mkdir(parents=True, exist_ok=True)
            hifiraw_root = tmp_path / "hifiraw"
            hifiraw_root.mkdir(parents=True, exist_ok=True)
            cfg = self._base_config(str(output_root), "raw_hifi", str(bam), "", str(ref))
            cfg["inputs"]["hifiraw_root"] = str(hifiraw_root)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                res = self._client().post("/api/run/freeze", json={"config": cfg})
            self.assertEqual(res.status_code, 200, res.text)

    def test_aligned_bam_requires_bai(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            output_root = tmp_path / "runs"
            output_root.mkdir(parents=True, exist_ok=True)
            bam = tmp_path / "sample.bam"
            bam.write_text("bam", encoding="utf-8")
            cfg = self._base_config(str(output_root), "aligned_bam", str(bam), "", str(bam))
            cfg["reference"]["fasta_path"] = ""
            cfg["modules"] = {"qc": {"enabled": True}, "align": {"enabled": False}}
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                res = self._client().post("/api/run/freeze", json={"config": cfg})
            self.assertNotEqual(res.status_code, 200, res.text)


if __name__ == "__main__":
    unittest.main()
