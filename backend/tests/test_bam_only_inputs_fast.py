from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.manifest import freeze_manifest
from backend.app.engine.planner import build_task_graph
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.models import RunConfig


class TestBamOnlyInputsFast(unittest.TestCase):
    def _base_cfg(self, tmp_path: Path, entry_mode: str, bam_path: str) -> RunConfig:
        return RunConfig.model_validate(
            {
                "schema_version": 1,
                "run": {
                    "name": "bam_only",
                    "description": "",
                    "output_root": str(tmp_path),
                    "mode": "single_mouse",
                    "dry_run": True,
                    "max_workers": 1,
                    "threads_per_task": 1,
                    "mem_gb": 1,
                    "fail_fast": True,
                },
                "reference": {"reference_id": "demo_ref", "fasta_path": str(tmp_path / "reference.fasta")},
                "inputs": {
                    "entry_mode": entry_mode,
                    "samples_manifest": "",
                    "hifiraw_root": str(tmp_path / "hifiraw"),
                    "aligned_root": "",
                    "samples": [
                        {
                            "sample_id": "S1",
                            "mouse_id": "M1",
                            "tissue": "t1",
                            "bam_path": bam_path,
                            "bai_path": "",
                        }
                    ],
                },
                "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1"]}], "pedigree": {"enabled": False, "relationships": []}},
                "modules": {"align": {"enabled": entry_mode == "raw_hifi"}, "qc": {"enabled": True}},
                "containers": {"backend": "none", "allow_native": True, "images": {}},
                "reporting": {},
            }
        )

    def test_raw_hifi_bam_only_plans_without_bai(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bam = tmp_path / "sample.bam"
            bam.write_text("bam", encoding="utf-8")
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")
            cfg = self._base_cfg(tmp_path, "raw_hifi", str(bam))
            run_dir = tmp_path / "run_raw"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)
            validate = next(t for t in graph.nodes if t.task_id == "validate_inputs__S1")
            self.assertEqual(validate.inputs, [str(bam)])
            self.assertNotIn(".bai", " ".join(validate.inputs))

    def test_aligned_bam_requires_bai_and_plans_validate_inputs(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bam = tmp_path / "sample.bam"
            bam.write_text("bam", encoding="utf-8")
            bai = tmp_path / "sample.bam.bai"
            bai.write_text("bai", encoding="utf-8")
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")
            cfg = self._base_cfg(tmp_path, "aligned_bam", str(bam))
            cfg.inputs.samples[0].bai_path = str(bai)
            cfg.modules["align"]["enabled"] = False
            run_dir = tmp_path / "run_aligned"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)
            task_ids = {t.task_id for t in graph.nodes}
            self.assertIn("validate_inputs__S1", task_ids)
            validate = next(t for t in graph.nodes if t.task_id == "validate_inputs__S1")
            self.assertEqual(validate.inputs, [str(bam), str(bai)])

    def test_no_inputs_point_to_data1_bai(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bam = tmp_path / "sample.bam"
            bam.write_text("bam", encoding="utf-8")
            bai = tmp_path / "sample.bam.bai"
            bai.write_text("bai", encoding="utf-8")
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")
            cfg = self._base_cfg(tmp_path, "aligned_bam", str(bam))
            cfg.inputs.samples[0].bai_path = str(bai)
            cfg.modules["align"]["enabled"] = False
            run_dir = tmp_path / "run_guard"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)
            for task in graph.nodes:
                for inp in task.inputs:
                    self.assertNotIn("/data1/HiFiRunner_Data", inp)
                    self.assertFalse(inp.endswith(".bai") and "/data1/HiFiRunner_Data" in inp)


if __name__ == "__main__":
    unittest.main()
