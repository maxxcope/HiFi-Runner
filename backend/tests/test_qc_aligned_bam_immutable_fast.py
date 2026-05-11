from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.planner import TaskDef
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle


class TestQcAlignedBamImmutableFast(unittest.TestCase):
    def test_qc_docker_does_not_reindex_analysis_bam(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            (run_dir / "data").mkdir(parents=True, exist_ok=True)
            (run_dir / "reference").mkdir(parents=True, exist_ok=True)
            ext = tmp_path / "external"
            ext.mkdir(parents=True, exist_ok=True)
            bam = ext / "S1.bam"
            bai = ext / "S1.bam.bai"
            bam.write_text("bam", encoding="utf-8")
            bai.write_text("bai", encoding="utf-8")

            task = TaskDef(
                task_id="qc__S1",
                module_name="qc",
                scope_key="S1",
                inputs=[str(bam), str(bai)],
                outputs=[],
                params={
                    "tools": ["samtools_stats"],
                    "analysis_bam_host": str(bam),
                    "analysis_bai_host": str(bai),
                },
                resources={"threads": 1, "mem_gb": 1},
                runner_key="qc",
            )
            manifest = {
                "inputs": {"entry_mode": "aligned_bam"},
                "modules": {"align": {"enabled": False}},
                "containers": {"backend": "docker", "allow_native": True, "images": {}},
            }

            runner_spec = render_runner_spec(task, manifest, spec, run_dir)
            cmd = runner_spec.command[-1]

        self.assertIn("samtools flagstat", cmd)
        self.assertIn("samtools idxstats", cmd)
        self.assertIn("samtools stats", cmd)
        self.assertNotIn("samtools index", cmd)
        self.assertIn(":/external/input0:ro", cmd)

    def test_qc_host_mode_does_not_reindex_analysis_bam(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run_dir = tmp_path / "run"
            (run_dir / "data").mkdir(parents=True, exist_ok=True)
            (run_dir / "reference").mkdir(parents=True, exist_ok=True)
            bam = tmp_path / "S1.bam"
            bai = tmp_path / "S1.bam.bai"
            bam.write_text("bam", encoding="utf-8")
            bai.write_text("bai", encoding="utf-8")

            task = TaskDef(
                task_id="qc__S1",
                module_name="qc",
                scope_key="S1",
                inputs=[str(bam), str(bai)],
                outputs=[],
                params={
                    "tools": ["samtools_stats"],
                    "analysis_bam_host": str(bam),
                    "analysis_bai_host": str(bai),
                },
                resources={"threads": 1, "mem_gb": 1},
                runner_key="qc",
            )
            manifest = {
                "inputs": {"entry_mode": "aligned_bam"},
                "modules": {"align": {"enabled": False}},
                "containers": {"backend": "none", "allow_native": True, "images": {}},
            }

            runner_spec = render_runner_spec(task, manifest, spec, run_dir)
            cmd = runner_spec.command[-1]

        self.assertIn("samtools flagstat", cmd)
        self.assertIn("samtools idxstats", cmd)
        self.assertIn("samtools stats", cmd)
        self.assertNotIn("samtools index", cmd)


if __name__ == "__main__":
    unittest.main()
