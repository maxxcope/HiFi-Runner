from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.planner import build_task_graph
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle


class TestAlignImageMappingFast(unittest.TestCase):
    def test_align_uses_pbmm2_image(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        manifest = {
            "run": {
                "entry_mode": "raw_hifi",
                "cohort_id": "cohort",
                "threads_per_task": 1,
                "mem_gb": 1,
            },
            "inputs": {"entry_mode": "raw_hifi"},
            "modules": {"align": {"enabled": True}},
            "containers": {"backend": "docker", "allow_native": False, "images": {}},
            "samples": [
                {"sample_id": "S1", "bam_path": "/tmp/demo.bam", "bai_path": "/tmp/demo.bam.bai"}
            ],
        }
        graph = build_task_graph(manifest, spec)
        align_task = next((t for t in graph.nodes if t.runner_key == "align"), None)
        self.assertIsNotNone(align_task)
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            runner_spec = render_runner_spec(align_task, manifest, spec, run_dir)
        self.assertEqual(
            runner_spec.image,
            "quay.io/biocontainers/pbmm2:1.13.0--h9ee0642_0",
        )


if __name__ == "__main__":
    unittest.main()
