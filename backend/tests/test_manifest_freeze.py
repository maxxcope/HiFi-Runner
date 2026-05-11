from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from backend.app.engine.manifest import freeze_manifest
from backend.app.engine.utils.bam_probe import samtools_available
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.models import RunConfig


class TestManifestFreeze(unittest.TestCase):
    def test_freeze_manifest(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        data_dir = repo_root / "backend" / "tests" / "data"
        bam1 = data_dir / "mini.bam"
        bai1 = data_dir / "mini.bam.bai"
        bam2 = data_dir / "mini.bam"
        bai2 = data_dir / "mini.bam.bai"
        if not bam1.exists() or not bai1.exists():
            self.skipTest("Missing mini BAM/BAI fixtures")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            cfg = RunConfig.model_validate(
                {
                    "schema_version": 1,
                    "run": {
                        "name": "freeze_test",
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
                                "sample_id": "S2",
                                "mouse_id": "M2",
                                "tissue": "t2",
                                "bam_path": str(bam2),
                                "bai_path": str(bai2),
                            },
                            {
                                "sample_id": "S1",
                                "mouse_id": "M1",
                                "tissue": "t1",
                                "bam_path": str(bam1),
                                "bai_path": str(bai1),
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
            self.assertEqual(manifest["run"]["run_dir"], str(run_dir))
            self.assertTrue((run_dir / "run_manifest.json").exists())
            self.assertFalse((run_dir / "data" / "samples" / "S1" / "input" / "S1.bam").exists())
            self.assertFalse((run_dir / "data" / "samples" / "S1" / "align" / "S1.sorted.bam").exists())
            self.assertFalse((run_dir / "data" / "samples" / "S2" / "input" / "S2.bam").exists())
            self.assertFalse((run_dir / "data" / "samples" / "S2" / "align" / "S2.sorted.bam").exists())

            provenance_dir = run_dir / "provenance"
            containers_path = provenance_dir / "containers.json"
            references_path = provenance_dir / "references.json"
            self.assertTrue(containers_path.exists())
            self.assertTrue(references_path.exists())

            containers = json.loads(containers_path.read_text(encoding="utf-8"))
            references = json.loads(references_path.read_text(encoding="utf-8"))
            self.assertEqual(containers["backend"], manifest["containers"]["backend"])
            self.assertEqual(containers["allow_native"], manifest["containers"]["allow_native"])
            expected_images = []
            for key in sorted((manifest["containers"].get("images") or {}).keys()):
                image = manifest["containers"]["images"][key]
                digest = image.split("@", 1)[1] if "@" in image else None
                expected_images.append({"key": key, "image": image, "digest": digest})
            self.assertEqual(containers["images"], expected_images)
            self.assertEqual(references["reference_id"], manifest["reference"]["reference_id"])
            self.assertEqual(references["md5_fasta"], manifest["reference"]["md5_fasta"])
            self.assertEqual(references["ref_header_sig"], manifest["reference"]["ref_header_sig"])

            self.assertIn("reference", manifest)
            self.assertIn("inputs", manifest)
            self.assertIn("cohort", manifest)
            self.assertIn("modules", manifest)
            self.assertIn("containers", manifest)
            self.assertIn("samples", manifest)
            self.assertIn("spec_versions", manifest)
            self.assertIn("hashes", manifest)
            spec_sha = manifest["hashes"]["spec_sha256"]
            self.assertIsInstance(spec_sha, str)
            self.assertEqual(len(spec_sha), 64)
            self.assertEqual(manifest["run"]["created_utc"], "2026-01-01T00-00-00Z")
            self.assertEqual([s["sample_id"] for s in manifest["samples"]], ["S1", "S2"])

            manifest2 = freeze_manifest(cfg, spec, run_dir, spec_dir)
            payload1 = json.dumps(manifest, sort_keys=True)
            payload2 = json.dumps(manifest2, sort_keys=True)
            self.assertEqual(payload1, payload2)

    def test_freeze_manifest_generates_and_records_staged_fai(self) -> None:
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        data_dir = repo_root / "backend" / "tests" / "data"
        bam1 = data_dir / "mini.bam"
        if not bam1.exists():
            self.skipTest("Missing mini BAM fixture")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")
            source_fai = tmp_path / "reference.fasta.fai"
            if source_fai.exists():
                source_fai.unlink()

            cfg = RunConfig.model_validate(
                {
                    "schema_version": 1,
                    "run": {
                        "name": "freeze_fai_generation",
                        "description": "",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": False,
                        "max_workers": 1,
                        "threads_per_task": 1,
                        "mem_gb": 1,
                        "fail_fast": True,
                    },
                    "reference": {"reference_id": "demo_ref", "fasta_path": str(ref), "fai_path": ""},
                    "inputs": {
                        "entry_mode": "raw_hifi",
                        "samples_manifest": "",
                        "hifiraw_root": "",
                        "aligned_root": "",
                        "samples": [
                            {
                                "sample_id": "S1",
                                "mouse_id": "M1",
                                "tissue": "t1",
                                "bam_path": str(bam1),
                                "bai_path": "",
                            }
                        ],
                    },
                    "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1"]}], "pedigree": {"enabled": False, "relationships": []}},
                    "modules": {"align": {"enabled": True}},
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )

            run_dir = tmp_path / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            staged_fai = run_dir / "reference" / "reference.fasta.fai"

            self.assertTrue(staged_fai.exists())
            self.assertEqual(manifest["reference"]["fai_path"], str(staged_fai))
            self.assertGreater(int((manifest.get("workload_meta") or {}).get("reference", {}).get("fai_file_size_bytes") or 0), 0)


if __name__ == "__main__":
    unittest.main()
