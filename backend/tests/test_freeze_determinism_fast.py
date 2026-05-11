from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend.app.engine.utils.bam_probe import samtools_available

from backend.app.main import app

API_TOKEN = "test-token"
API_HEADERS = {"X-HiFiRunner-Token": API_TOKEN}


def _write_ref(tmp_path: Path) -> Path:
    ref = tmp_path / "reference.fasta"
    ref.write_text(">chr1\n" + "A" * 1000 + "\n", encoding="utf-8")
    return ref


def _freeze(client: TestClient, config: dict) -> Path:
    res = client.post("/api/run/freeze", json={"config": config})
    assert res.status_code == 200, res.text
    return Path(res.json()["run_dir"])


def _canonical_json(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    return json.dumps(data, sort_keys=True)


def _base_config(output_root: str, ref_path: str, bam_path: str, bai_path: str) -> dict:
    return {
        "schema_version": 1,
        "run": {
            "name": "freeze_determinism",
            "description": "",
            "output_root": output_root,
            "mode": "single_mouse",
            "dry_run": True,
            "max_workers": 1,
            "threads_per_task": 1,
            "mem_gb": 1,
            "fail_fast": True,
        },
        "reference": {"reference_id": "demo_ref", "fasta_path": ref_path},
        "inputs": {
            "entry_mode": "aligned_bam",
            "samples_manifest": "",
            "hifiraw_root": "/tmp/hifiraw_demo",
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
        "modules": {},
        "containers": {"backend": "none", "allow_native": True, "images": {}},
        "reporting": {},
    }


class TestFreezeDeterminismFast(unittest.TestCase):
    def test_freeze_determinism_configs(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        configs: list[dict] = []
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = _write_ref(tmp_path)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            bai = data_dir / "mini.bam.bai"
            if not bam.exists() or not bai.exists():
                self.skipTest("Missing mini BAM/BAI fixtures")
            base = _base_config(str(tmp_path), str(ref), str(bam), str(bai))
            cfg1 = {**base, "modules": {"qc": {"enabled": True}, "align": {"enabled": False}}}
            cfg2 = {**base, "modules": {"snv": {"enabled": True}, "align": {"enabled": False}}}
            cfg3 = {**base, "modules": {"snv": {"enabled": True}, "compare": {"enabled": True}, "align": {"enabled": False}}}
            configs = [cfg1, cfg2, cfg3]

            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                client = TestClient(app, headers=API_HEADERS)
                for config in configs:
                    with tempfile.TemporaryDirectory() as out1, tempfile.TemporaryDirectory() as out2:
                        config1 = {**config, "run": {**config["run"], "output_root": out1}}
                        config2 = {**config, "run": {**config["run"], "output_root": out2}}
                        run_dir1 = _freeze(client, config1)
                        run_dir2 = _freeze(client, config2)

                        graph1 = _canonical_json(run_dir1 / "_internal" / "task_graph.json")
                        graph2 = _canonical_json(run_dir2 / "_internal" / "task_graph.json")
                        self.assertEqual(graph1, graph2)

                        sig1 = _canonical_json(run_dir1 / "_internal" / "task_signatures.json")
                        sig2 = _canonical_json(run_dir2 / "_internal" / "task_signatures.json")
                        self.assertEqual(sig1, sig2)


if __name__ == "__main__":
    unittest.main()
