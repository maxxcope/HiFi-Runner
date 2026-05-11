from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.manifest import freeze_manifest
from backend.app.engine.utils.bam_probe import samtools_available
from backend.app.engine.planner import build_task_graph
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.models import RunConfig


class TestSvContractCompareInputsFast(unittest.TestCase):
    def test_sv_compare_depends_on_indexed_outputs(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        data_dir = repo_root / "backend" / "tests" / "data"
        bam1 = data_dir / "mini.bam"
        bam2 = data_dir / "mini.bam"
        bai = data_dir / "mini.bam.bai"
        if not bam1.exists() or not bai.exists():
            self.skipTest("Missing mini BAM/BAI fixtures")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")

            cfg = RunConfig.model_validate(
                {
                    "schema_version": 1,
                    "run": {
                        "name": "sv_compare_contract",
                        "description": "",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": True,
                        "max_workers": 1,
                        "threads_per_task": 1,
                        "mem_gb": 1,
                        "fail_fast": True,
                    },
                    "reference": {"reference_id": "demo_ref", "fasta_path": str(ref)},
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
                                "bam_path": str(bam1),
                                "bai_path": str(bai),
                            },
                            {
                                "sample_id": "S2",
                                "mouse_id": "M1",
                                "tissue": "t2",
                                "bam_path": str(bam2),
                                "bai_path": str(bai),
                            },
                        ],
                    },
                    "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1", "t2"]}], "pedigree": {"enabled": False}},
                    "modules": {"sv": {"enabled": True}, "compare": {"enabled": True}},
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )

            run_dir = tmp_path / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)

            task_ids = {n.task_id for n in graph.nodes}
            edges = set(graph.edges)

            sv_call = [t for t in task_ids if t.startswith("sv_call__")]
            sv_index = [t for t in task_ids if t.startswith("sv_index__")]
            compare = [t for t in task_ids if t.startswith("compare__")]
            self.assertEqual(len(sv_call), 3)                   
            self.assertEqual(len(sv_index), 3)                  
            self.assertEqual(len(compare), 1)
            sv_call_id = "sv_call__cohort"
            sv_index_id = "sv_index__cohort"
            compare_id = compare[0]

            self.assertIn((sv_call_id, sv_index_id), edges)
            self.assertIn((sv_index_id, compare_id), edges)
            self.assertNotIn((sv_call_id, compare_id), edges)

            compare_task = next(n for n in graph.nodes if n.task_id == compare_id)
            compare_inputs = compare_task.inputs
            sv_vcf_gz_inputs = [p for p in compare_inputs if p.endswith(".vcf.gz")]
            self.assertGreaterEqual(len(sv_vcf_gz_inputs), 1)
            for vcf_gz in sv_vcf_gz_inputs:
                self.assertIn(f"{vcf_gz}.tbi", compare_inputs)
            self.assertFalse(any(p.endswith(".vcf") for p in compare_inputs))
            self.assertFalse(any(p.endswith(".vcf.tbi") for p in compare_inputs))


if __name__ == "__main__":
    unittest.main()
