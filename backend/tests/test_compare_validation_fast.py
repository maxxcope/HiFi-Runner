from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.models import RunConfig


def _base_config(tmp: Path) -> dict:
    bam = tmp / "demo.bam"
    bai = tmp / "demo.bam.bai"
    bam.write_text("demo", encoding="utf-8")
    bai.write_text("demo", encoding="utf-8")
    return {
        "schema_version": 1,
        "run": {
            "name": "validate_compare",
            "description": "",
            "output_root": str(tmp),
            "mode": "cohort",
            "dry_run": True,
            "max_workers": 1,
            "threads_per_task": 1,
            "mem_gb": 1,
            "fail_fast": True,
        },
        "reference": {"reference_id": "demo_ref", "fasta_path": str(tmp / "ref.fa")},
        "inputs": {
            "entry_mode": "aligned_bam",
            "samples_manifest": "",
            "hifiraw_root": "",
            "aligned_root": "",
            "samples": [
                {"sample_id": "S1", "mouse_id": "M1", "tissue": "heart", "bam_path": str(bam), "bai_path": str(bai)},
                {"sample_id": "S2", "mouse_id": "M1", "tissue": "liver", "bam_path": str(bam), "bai_path": str(bai)},
            ],
        },
        "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["heart", "liver"]}], "pedigree": {"enabled": False, "relationships": []}},
        "modules": {
            "qc": {"enabled": True},
            "snv": {"enabled": False},
            "sv": {"enabled": False},
            "tr": {"enabled": False},
            "methylation": {"enabled": False},
            "mtdna": {"enabled": False},
            "compare": {"enabled": True, "within_mouse": True, "pedigree_classify": False},
        },
        "containers": {"backend": "none", "allow_native": True, "images": {}},
        "reporting": {},
    }


class TestCompareValidationFast(unittest.TestCase):
    def test_compare_allows_non_snv_sv_module(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = _base_config(tmp)
            cfg["modules"]["methylation"]["enabled"] = True
            parsed = RunConfig.model_validate(cfg)
            errs = parsed.validate_spec_rules()
            self.assertNotIn("compare.enabled requires snv.enabled or sv.enabled.", errs)
            self.assertFalse(any("compare.enabled requires at least one compare module" in e for e in errs), errs)

    def test_compare_requires_some_compare_module(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = _base_config(tmp)
            parsed = RunConfig.model_validate(cfg)
            errs = parsed.validate_spec_rules()
            self.assertTrue(any("compare.enabled requires at least one compare module" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
