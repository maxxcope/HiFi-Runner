from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.methylation_metrics import (
    _parse_methylation_bed,
    _parse_methylation_sample_dir,
    collect_methylation_sample_metrics,
)


                                                                       
                           
MOCK_BED_CONTENT = """##pb-cpg-tools-version=2.3.2
##cmdline="aligned_bam_to_cpg_scores --bam in.bam --output-prefix out"
#chrom	begin	end	mod_score	type	cov	est_mod_count	est_unmod_count	discretized_mod_score
chr1	100	102	78.5	combined	12	9	3	1
chr1	500	502	65.2	combined	8	5	3	1
chr1	1000	1002	92.1	combined	15	14	1	1
chr2	200	202	45.0	combined	6	3	3	0
chr2	600	602	88.0	combined	10	9	1	1
"""

                                                      
MOCK_BEDMETHYL_CONTENT = """chr1	100	102	m,CG,0	4	+	100	102	255,0,0	4	78.50	3	1	0	0	0	0	0
chr1	500	502	m,CG,0	3	+	500	502	255,0,0	3	66.67	2	1	0	0	0	0	0
chr1	1000	1002	m,CG,0	5	-	1000	1002	255,0,0	5	80.00	4	1	0	0	0	0	0
"""


class TestMethylationParser(unittest.TestCase):
    def test_parse_bed_plain(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".bed", delete=False) as f:
            f.write(MOCK_BED_CONTENT)
            path = Path(f.name)
        try:
            result = _parse_methylation_bed(path)
            self.assertIsNotNone(result)
            assert result is not None
                                                                            
            self.assertAlmostEqual(result["cpg_methylation_pct"], 73.76, places=1)
                                                                  
            self.assertEqual(result["cpg_sites_m"], 0.0)
        finally:
            path.unlink(missing_ok=True)

    def test_parse_bed_gzipped(self) -> None:
        import gzip
        with tempfile.NamedTemporaryFile(suffix=".bed.gz", delete=False) as f:
            with gzip.open(f.name, "wt", encoding="utf-8") as gz:
                gz.write(MOCK_BED_CONTENT)
            path = Path(f.name)
        try:
            result = _parse_methylation_bed(path)
            self.assertIsNotNone(result)
            assert result is not None
            self.assertAlmostEqual(result["cpg_methylation_pct"], 73.76, places=1)
            self.assertEqual(result["cpg_sites_m"], 0.0)
        finally:
            path.unlink(missing_ok=True)

    def test_parse_bed_modkit_bedmethyl(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix="_methylation.bed", delete=False) as f:
            f.write(MOCK_BEDMETHYL_CONTENT)
            path = Path(f.name)
        try:
            result = _parse_methylation_bed(path)
            self.assertIsNotNone(result)
            assert result is not None
                                               
            self.assertAlmostEqual(result["cpg_methylation_pct"], 75.06, places=1)
            self.assertEqual(result["cpg_sites_m"], 0.0)
        finally:
            path.unlink(missing_ok=True)

    def test_parse_sample_dir_finds_methylation_bed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            methyl_dir = Path(tmp)
            (methyl_dir / "s1_methylation.bed").write_text(MOCK_BEDMETHYL_CONTENT)
            result = _parse_methylation_sample_dir(methyl_dir, "s1", tags_expected=True)
            self.assertIsNotNone(result["cpg_methylation_pct"])
            self.assertIsNotNone(result["cpg_sites_m"])
            self.assertNotIn("failure_reason", result)

    def test_parse_sample_dir_finds_combined_bed_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            methyl_dir = Path(tmp)
            (methyl_dir / "methylation.combined.bed").write_text(MOCK_BED_CONTENT)
            result = _parse_methylation_sample_dir(methyl_dir, "s1", tags_expected=True)
            self.assertIsNotNone(result["cpg_methylation_pct"])
            self.assertIsNotNone(result["cpg_sites_m"])

    def test_parse_sample_dir_empty_tags_expected_returns_failure_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = _parse_methylation_sample_dir(Path(tmp), "s1", tags_expected=True)
            self.assertIsNone(result["cpg_methylation_pct"])
            self.assertIsNone(result["cpg_sites_m"])
            self.assertEqual(result["failure_reason"], "no_methylation_artifact")

    def test_parse_sample_dir_empty_no_tags_returns_no_tags_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = _parse_methylation_sample_dir(Path(tmp), "s1", tags_expected=False)
            self.assertIsNone(result["cpg_methylation_pct"])
            self.assertEqual(result["failure_reason"], "no_tags_detected")

    def test_parse_bed_missing_file_returns_none(self) -> None:
        result = _parse_methylation_bed(Path("/nonexistent/path/file.bed"))
        self.assertIsNone(result)

    def test_parse_bed_empty_file_returns_none(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".bed", delete=False) as f:
            path = Path(f.name)
        try:
            result = _parse_methylation_bed(path)
            self.assertIsNone(result)
        finally:
            path.unlink(missing_ok=True)

    def test_collect_methylation_sample_metrics_disabled(self) -> None:
        manifest = {"modules": {"methylation": {"enabled": False}}, "samples": [{"sample_id": "s1"}]}
        result = collect_methylation_sample_metrics(Path("/tmp"), manifest)
        self.assertEqual(result, {})

    def test_collect_methylation_sample_metrics_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            (run_dir / "data" / "samples" / "s1" / "methyl").mkdir(parents=True)
            (run_dir / "data" / "samples" / "s1" / "methyl" / "s1_methylation.bed").write_text(
                MOCK_BEDMETHYL_CONTENT
            )
            manifest = {
                "modules": {"methylation": {"enabled": True}},
                "samples": [{"sample_id": "s1"}],
            }
            result = collect_methylation_sample_metrics(run_dir, manifest)
            self.assertIn("s1", result)
            self.assertIn("methylation", result["s1"])
            self.assertIn("cpg_methylation_pct", result["s1"]["methylation"])
            self.assertIn("cpg_sites_m", result["s1"]["methylation"])

    def test_collect_methylation_sample_metrics_no_output_returns_null_and_failure_reason(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = {
                "modules": {"methylation": {"enabled": True}},
                "samples": [{"sample_id": "s1"}],
            }
            result = collect_methylation_sample_metrics(run_dir, manifest)
            self.assertIn("s1", result)
            m = result["s1"]["methylation"]
            self.assertIsNone(m["cpg_methylation_pct"])
            self.assertIsNone(m["cpg_sites_m"])
            self.assertIn("failure_reason", m)

    def test_tags_expected_empty_bed_returns_empty_output_failure_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            methyl_dir = Path(tmp)
            (methyl_dir / "s1_methylation.bed").write_text("")
            result = _parse_methylation_sample_dir(methyl_dir, "s1", tags_expected=True)
            self.assertIsNone(result["cpg_methylation_pct"])
            self.assertEqual(result["failure_reason"], "empty_output")

    def test_audit_methylation_tags_present_bed_nonempty_passes(self) -> None:
        from backend.app.engine.methylation_metrics import audit_methylation_output

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            (run_dir / "data" / "samples" / "s1" / "methyl").mkdir(parents=True)
            (run_dir / "data" / "samples" / "s1" / "methyl" / "s1_methylation.bed").write_text(
                MOCK_BEDMETHYL_CONTENT
            )
            manifest = {
                "modules": {"methylation": {"enabled": True}},
                "samples": [{"sample_id": "s1", "tags": {"MM_ML_present": True}}],
            }
            findings = audit_methylation_output(run_dir, manifest)
            self.assertEqual(len(findings), 1)
            self.assertTrue(findings[0]["ok"])
            self.assertIn("rows", findings[0]["message"])

    def test_audit_methylation_tags_present_bed_empty_fails(self) -> None:
        from backend.app.engine.methylation_metrics import audit_methylation_output

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            (run_dir / "data" / "samples" / "s1" / "methyl").mkdir(parents=True)
            (run_dir / "data" / "samples" / "s1" / "methyl" / "s1_methylation.bed").write_text("")
            manifest = {
                "modules": {"methylation": {"enabled": True}},
                "samples": [{"sample_id": "s1", "tags": {"MM_ML_present": True}}],
            }
            findings = audit_methylation_output(run_dir, manifest)
            self.assertEqual(len(findings), 1)
            self.assertFalse(findings[0]["ok"])
            self.assertIn("0 data rows", findings[0]["message"])


if __name__ == "__main__":
    unittest.main()
