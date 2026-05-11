from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.manifest import freeze_manifest
from backend.app.engine.utils.bam_probe import samtools_available
from backend.app.engine.planner import build_task_graph
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.models import RunConfig


class TestPlannerDag(unittest.TestCase):
    def test_aligned_bam_graph(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        data_dir = repo_root / "backend" / "tests" / "data"
        bam = data_dir / "mini.bam"
        bai = data_dir / "mini.bam.bai"
        if not bam.exists() or not bai.exists():
            self.skipTest("Missing mini BAM/BAI fixture")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")

            cfg = RunConfig.model_validate(
                {
                    "schema_version": 1,
                    "run": {
                        "name": "aligned_graph",
                        "description": "",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": False,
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
                                "bam_path": str(bam),
                                "bai_path": str(bai),
                            }
                        ],
                    },
                    "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1"]}], "pedigree": {"enabled": False, "relationships": []}},
                    "modules": {
                        "qc": {"enabled": True},
                        "snv": {"enabled": True},
                        "sv": {"enabled": True},
                        "compare": {"enabled": True, "within_mouse": True, "pedigree_classify": False},
                    },
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )

            run_dir = tmp_path / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)

            edges = set(graph.edges)
            self.assertIn(("validate_inputs__S1", "qc__S1"), edges)
            self.assertIn(("validate_inputs__S1", "snv_make_examples__S1"), edges)
            self.assertIn(("snv_make_examples__S1", "snv_call_variants__S1"), edges)
            self.assertIn(("snv_call_variants__S1", "snv_postprocess__S1"), edges)
            discover_nodes = [n.task_id for n in graph.nodes if n.task_id.startswith("sv_pbsv_discover__S1__")]
            self.assertEqual(len(discover_nodes), 1)
            self.assertIn(("validate_inputs__S1", discover_nodes[0]), edges)
            self.assertIn((discover_nodes[0], "sv_call__cohort"), edges)
            self.assertIn(("sv_call__cohort", "sv_index__cohort"), edges)
            self.assertIn(("snv_postprocess__S1", "compare__cohort"), edges)
            self.assertIn(("sv_index__cohort", "compare__cohort"), edges)

                                                              
            by_id = {t.task_id: t for t in graph.nodes}
            self.assertEqual(by_id["validate_inputs__S1"].resources.get("threads"), 1)
            self.assertEqual(by_id["qc__S1"].resources.get("threads"), 8)
            self.assertEqual(by_id["snv_make_examples__S1"].resources.get("threads"), 32)
                                                                                               
            call_threads = by_id["snv_call_variants__S1"].resources.get("threads")
            self.assertIn(call_threads, (16,))                                


class TestSvTaskIds(unittest.TestCase):
    def test_sv_task_ids(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        data_dir = repo_root / "backend" / "tests" / "data"
        bam = data_dir / "mini.bam"
        bai = data_dir / "mini.bam.bai"
        if not bam.exists() or not bai.exists():
            self.skipTest("Missing mini BAM/BAI fixture")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            cfg = RunConfig.model_validate(
                {
                    "schema_version": 1,
                    "run": {
                        "name": "sv_task_ids",
                        "description": "",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": False,
                        "max_workers": 1,
                        "threads_per_task": 1,
                        "mem_gb": 1,
                        "fail_fast": True,
                    },
                    "reference": {"reference_id": "demo_ref", "fasta_path": str(bam)},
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
                    "modules": {"sv": {"enabled": True}},
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )

            run_dir = tmp_path / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)
            task_ids = {n.task_id for n in graph.nodes}
            discover_nodes = [tid for tid in task_ids if tid.startswith("sv_pbsv_discover__S1__")]
            self.assertEqual(len(discover_nodes), 1)
            self.assertEqual(
                task_ids,
                {
                    "validate_inputs__S1",
                    discover_nodes[0],
                    "sv_call__S1",
                    "sv_index__S1",
                    "sv_call__cohort",
                    "sv_index__cohort",
                    "ref_index__reference",
                },
            )


if __name__ == "__main__":
    unittest.main()
