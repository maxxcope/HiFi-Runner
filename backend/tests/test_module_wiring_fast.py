from __future__ import annotations

import json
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


def _client() -> TestClient:
    return TestClient(app, headers=API_HEADERS)


def _write_ref(tmp_path: Path) -> Path:
    ref = tmp_path / "reference.fasta"
    ref.write_text(">chr1\n" + "A" * 1000 + "\n", encoding="utf-8")
    return ref


def _freeze(client: TestClient, config: dict) -> Path:
    res = client.post("/api/run/freeze", json={"config": config})
    assert res.status_code == 200, res.text
    return Path(res.json()["run_dir"])


def _load_graph(run_dir: Path) -> tuple[list[str], set[tuple[str, str]]]:
    graph_path = run_dir / "_internal" / "task_graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    nodes = [n.get("task_id") for n in graph.get("nodes") or []]
    edges = {tuple(e) for e in (graph.get("edges") or [])}
    return nodes, edges


def _base_config(output_root: str, ref_path: str, entry_mode: str, bam_path: str, bai_path: str, hifiraw_root: str) -> dict:
    return {
        "schema_version": 1,
        "run": {
            "name": "wiring_test",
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
            "entry_mode": entry_mode,
            "samples_manifest": "",
            "hifiraw_root": hifiraw_root,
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


class TestModuleWiringFast(unittest.TestCase):
    def test_aligned_bam_qc_enabled_no_align(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            if not bam.exists():
                self.skipTest("Missing mini BAM fixtures")
            ref = _write_ref(tmp_path)
            config = _base_config(str(tmp_path), str(ref), "aligned_bam", str(bam), "", str(tmp_path / "hifiraw"))
            config["modules"] = {"qc": {"enabled": True}, "align": {"enabled": False}}
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                run_dir = _freeze(_client(), config)
            nodes, edges = _load_graph(run_dir)
            self.assertIn("validate_inputs__S1", nodes)
            self.assertTrue(any(n.startswith("qc__") for n in nodes))
            self.assertFalse(any(n.startswith("align__") for n in nodes))
            self.assertIn(("validate_inputs__S1", "qc__S1"), edges)

    def test_aligned_bam_snv_enabled_no_align(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            if not bam.exists():
                self.skipTest("Missing mini BAM fixtures")
            ref = _write_ref(tmp_path)
            config = _base_config(str(tmp_path), str(ref), "aligned_bam", str(bam), "", str(tmp_path / "hifiraw"))
            config["modules"] = {"snv": {"enabled": True}, "align": {"enabled": False}}
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                run_dir = _freeze(_client(), config)
            nodes, edges = _load_graph(run_dir)
            self.assertIn("validate_inputs__S1", nodes)
            self.assertTrue(any(n.startswith("snv_make_examples__") or n.startswith("snv_call_variants__") or n.startswith("snv_postprocess__") for n in nodes))
            self.assertFalse(any(n.startswith("align__") for n in nodes))
            self.assertIn(("validate_inputs__S1", "snv_make_examples__S1"), edges)

    def test_raw_hifi_align_enabled(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            if not bam.exists():
                self.skipTest("Missing mini BAM fixtures")
            ref = _write_ref(tmp_path)
            hifiraw_root = tmp_path / "hifiraw"
            hifiraw_root.mkdir(parents=True, exist_ok=True)
            config = _base_config(str(tmp_path), str(ref), "raw_hifi", str(bam), "", str(hifiraw_root))
            config["modules"] = {"align": {"enabled": True}}
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                run_dir = _freeze(_client(), config)
            nodes, edges = _load_graph(run_dir)
            self.assertIn("validate_inputs__S1", nodes)
            self.assertTrue(any(n.startswith("align__") for n in nodes))
            self.assertIn(("validate_inputs__S1", "align__S1"), edges)

    def test_aligned_bam_qc_disabled(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            if not bam.exists():
                self.skipTest("Missing mini BAM fixtures")
            ref = _write_ref(tmp_path)
            config = _base_config(str(tmp_path), str(ref), "aligned_bam", str(bam), "", str(tmp_path / "hifiraw"))
            config["modules"] = {"qc": {"enabled": False}, "snv": {"enabled": True}, "align": {"enabled": False}}
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                run_dir = _freeze(_client(), config)
            nodes, _edges = _load_graph(run_dir)
            self.assertIn("validate_inputs__S1", nodes)
            self.assertFalse(any(n.startswith("qc__") for n in nodes))

    def test_compare_wiring_with_snv(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            if not bam.exists():
                self.skipTest("Missing mini BAM fixtures")
            ref = _write_ref(tmp_path)
            config = _base_config(str(tmp_path), str(ref), "aligned_bam", str(bam), "", str(tmp_path / "hifiraw"))
            config["modules"] = {"snv": {"enabled": True}, "compare": {"enabled": True}, "align": {"enabled": False}}
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                run_dir = _freeze(_client(), config)
            nodes, edges = _load_graph(run_dir)
            compare_nodes = [n for n in nodes if n.startswith("compare__")]
            self.assertTrue(compare_nodes)
            self.assertIn(("snv_postprocess__S1", compare_nodes[0]), edges)

    def test_compare_wiring_with_sv(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            bai = data_dir / "mini.bam.bai"
            if not bam.exists() or not bai.exists():
                self.skipTest("Missing mini BAM/BAI fixtures")
            ref = _write_ref(tmp_path)
            config = _base_config(str(tmp_path), str(ref), "aligned_bam", str(bam), str(bai), str(tmp_path / "hifiraw"))
            config["modules"] = {"sv": {"enabled": True}, "compare": {"enabled": True}, "align": {"enabled": False}}
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                run_dir = _freeze(_client(), config)
            nodes, edges = _load_graph(run_dir)
            compare_nodes = [n for n in nodes if n.startswith("compare__")]
            self.assertTrue(compare_nodes)
            self.assertIn("sv_call__cohort", nodes)
            self.assertIn("sv_index__cohort", nodes)
            self.assertIn(("sv_index__cohort", compare_nodes[0]), edges)

    def test_compare_wiring_with_snv_and_sv(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = Path(__file__).resolve().parents[2] / "backend" / "tests" / "data"
            bam = data_dir / "mini.bam"
            bai = data_dir / "mini.bam.bai"
            if not bam.exists() or not bai.exists():
                self.skipTest("Missing mini BAM/BAI fixtures")
            ref = _write_ref(tmp_path)
            config = _base_config(str(tmp_path), str(ref), "aligned_bam", str(bam), str(bai), str(tmp_path / "hifiraw"))
            config["modules"] = {
                "snv": {"enabled": True},
                "sv": {"enabled": True},
                "compare": {"enabled": True},
                "align": {"enabled": False},
            }
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": API_TOKEN}):
                run_dir = _freeze(_client(), config)
            nodes, edges = _load_graph(run_dir)
            compare_nodes = [n for n in nodes if n.startswith("compare__")]
            self.assertTrue(compare_nodes)
            self.assertIn(("snv_postprocess__S1", compare_nodes[0]), edges)
            self.assertIn(("sv_index__cohort", compare_nodes[0]), edges)


if __name__ == "__main__":
    unittest.main()
