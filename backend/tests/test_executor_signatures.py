from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.manifest import freeze_manifest
from backend.app.engine.utils.bam_probe import samtools_available
from backend.app.engine.planner import build_task_graph
from backend.app.engine.signatures import compute_task_signatures, is_task_up_to_date, write_done_sentinel
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.models import RunConfig


class TestExecutorSignatures(unittest.TestCase):
    def test_done_sentinel_check(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        data_dir = repo_root / "backend" / "tests" / "data"
        bam = data_dir / "mini.bam"
        bai = data_dir / "mini.bam.bai"
        if not bam.exists() or not bai.exists():
            self.skipTest("Missing mini BAM/BAI fixtures")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            cfg = RunConfig.model_validate(
                {
                    "schema_version": 1,
                    "run": {
                        "name": "test_run",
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
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )

            run_dir = tmp_path / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)
            sigs = compute_task_signatures(manifest, graph, spec, run_dir)
            task = graph.nodes[0]
            for out in task.outputs:
                out_path = run_dir / out
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text("x", encoding="utf-8")

            write_done_sentinel(run_dir, task, sigs[task.task_id])
            self.assertTrue(is_task_up_to_date(run_dir, task, sigs[task.task_id]))


if __name__ == "__main__":
    unittest.main()
