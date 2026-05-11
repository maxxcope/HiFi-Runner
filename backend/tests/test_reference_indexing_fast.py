from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.planner import build_task_graph
from backend.app.engine.spec_loader import load_spec_bundle


class TestReferenceIndexingFast(unittest.TestCase):
    def test_trgt_depends_on_ref_index(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        manifest = {
            "run": {"run_id": "run123", "entry_mode": "raw_hifi", "cohort_id": "run123"},
            "reference": {"fasta_path": "/ref/reference.fa", "fai_path": None},
            "modules": {"tr": {"enabled": True, "catalog_path": "/reference/tr_catalog.bed"}, "align": {"enabled": True}},
            "samples": [{"sample_id": "S1", "bam_path": "/data/inputs/S1.bam"}],
        }
        graph = build_task_graph(manifest, spec)
        edges = set(graph.edges)
        self.assertIn(("ref_index__reference", "tr__S1"), edges)

    def test_ref_index_outputs_fai(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        manifest = {
            "run": {"run_id": "run123", "entry_mode": "raw_hifi", "cohort_id": "run123"},
            "reference": {"fasta_path": "/ref/reference.fa", "fai_path": None},
            "modules": {"tr": {"enabled": True, "catalog_path": "/reference/tr_catalog.bed"}, "align": {"enabled": True}},
            "samples": [{"sample_id": "S1", "bam_path": "/data/inputs/S1.bam"}],
        }
        graph = build_task_graph(manifest, spec)
        ref_tasks = [t for t in graph.nodes if t.task_id == "ref_index__reference"]
        self.assertEqual(len(ref_tasks), 1)
        self.assertIn("reference/reference.fasta.fai", ref_tasks[0].outputs)


if __name__ == "__main__":
    unittest.main()
