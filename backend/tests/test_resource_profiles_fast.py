
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.engine.resource_utils import compute_smart_default_threads
from backend.app.engine.manifest import freeze_manifest
from backend.app.engine.utils.bam_probe import samtools_available
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.models import RunConfig


class TestComputeSmartDefaultThreads(unittest.TestCase):

    def test_math_formula(self) -> None:
        with patch("backend.app.engine.resource_utils.get_logical_cores", return_value=96):
            self.assertEqual(compute_smart_default_threads(0.75, 64), 64)                       
            self.assertEqual(compute_smart_default_threads(0.50, 48), 48)              
            self.assertEqual(compute_smart_default_threads(0.33, 24), 24)                       
            self.assertEqual(compute_smart_default_threads(0.25, 16), 16)                       
            self.assertEqual(compute_smart_default_threads(0.25, 8), 8)                        

    def test_floor_of_one(self) -> None:
        with patch("backend.app.engine.resource_utils.get_logical_cores", return_value=1):
            self.assertEqual(compute_smart_default_threads(0.01, 8), 1)
        with patch("backend.app.engine.resource_utils.get_logical_cores", return_value=2):
            self.assertEqual(compute_smart_default_threads(0.1, 8), 1)                          

    def test_cap_respected(self) -> None:
        with patch("backend.app.engine.resource_utils.get_logical_cores", return_value=256):
            self.assertEqual(compute_smart_default_threads(0.75, 64), 64)
            self.assertEqual(compute_smart_default_threads(0.50, 48), 48)


class TestManifestModuleResourceProfiles(unittest.TestCase):

    def test_auto_threads_and_threads_auto_set(self) -> None:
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
                        "name": "profile_test",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": False,
                        "max_workers": 1,
                        "threads_per_task": 4,
                        "mem_gb": 16,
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
                    "modules": {
                        "qc": {"enabled": True},                          
                        "snv": {"enabled": True},                         
                        "align": {"enabled": False},                                
                    },
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)

            with patch("backend.app.engine.resource_utils.get_logical_cores", return_value=96):
                manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)

                                                                                                
                                                               
            qc_cfg = manifest["modules"].get("qc")
            self.assertIsNotNone(qc_cfg, "qc module should exist")
            self.assertEqual(qc_cfg.get("threads"), 8, "qc.threads resolved from KH-compute profile (8)")
            self.assertFalse(qc_cfg.get("threads_auto", True), "threads_auto False when freeze materialized value")

            snv_cfg = manifest["modules"].get("snv")
            self.assertIsNotNone(snv_cfg, "snv module should exist")
            self.assertEqual(
                snv_cfg.get("threads"),
                64,
                "snv.threads resolved from KH-compute profile (snv_make_examples=64) so manifest is single source of truth",
            )
            self.assertFalse(snv_cfg.get("threads_auto", True), "threads_auto False when freeze materialized value")

    def test_manual_override_preserved_with_dev_overrides(self) -> None:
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
                        "name": "override_test",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": False,
                        "max_workers": 1,
                        "threads_per_task": 4,
                        "mem_gb": 16,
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
                    "modules": {
                        "qc": {"enabled": True, "threads": 8},                     
                    },
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)

            with patch("backend.app.engine.resource_utils.get_logical_cores", return_value=96):
                with patch.dict(os.environ, {"HIFIRUNNER_DEV_OVERRIDES": "1"}, clear=False):
                    manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)

            qc_cfg = manifest["modules"].get("qc")
            self.assertIsNotNone(qc_cfg)
            self.assertEqual(qc_cfg.get("threads"), 8, "Manual override should be preserved")
            self.assertFalse(qc_cfg.get("threads_auto", False), "threads_auto should be False when user overrode")

    def test_fixed_profiles_ignore_threads_per_task_and_cores(self) -> None:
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
                        "name": "profile_96",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": False,
                        "max_workers": 1,
                        "threads_per_task": 4,
                        "mem_gb": 16,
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
                    "modules": {
                        "align": {"enabled": False},                  
                        "phasing": {"enabled": False},                
                        "compare": {"enabled": True},               
                    },
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )
            run_dir = tmp_path / "run"
            run_dir.mkdir(parents=True, exist_ok=True)

            with patch("backend.app.engine.resource_utils.get_logical_cores", return_value=96):
                manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)

                                                                                                         
            align_cfg = manifest["modules"].get("align")
            self.assertIsNotNone(align_cfg)
            self.assertEqual(align_cfg.get("threads"), 24)
            self.assertFalse(align_cfg.get("threads_auto", True), "threads_auto False when freeze materialized value")

            phasing_cfg = manifest["modules"].get("phasing")
            self.assertIsNotNone(phasing_cfg)
            self.assertEqual(phasing_cfg.get("threads"), 16)
            self.assertFalse(phasing_cfg.get("threads_auto", True), "threads_auto False when freeze materialized value")

            compare_cfg = manifest["modules"].get("compare")
            self.assertIsNotNone(compare_cfg)
            self.assertEqual(compare_cfg.get("threads"), 8)
            self.assertFalse(compare_cfg.get("threads_auto", True), "threads_auto False when freeze materialized value")


if __name__ == "__main__":
    unittest.main()
