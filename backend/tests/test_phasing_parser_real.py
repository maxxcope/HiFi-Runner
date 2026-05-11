from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.phasing_metrics import (
    _parse_phasing_summary_tsv,
    collect_phasing_sample_metrics,
)

                                                                                                            
                                                                                             
                                                                                                                  
HIPHASE_SUMMARY_TSV = """sample_name	chromosome	num_variants	num_heterozygous	num_phased	num_unphased	num_het_snv	num_phased_snv	num_blocks	num_singletons	variants_per_block_median	variants_per_block_mean	variants_per_block_min	variants_per_block_max	variants_per_block_sum	basepairs_per_block_median	basepairs_per_block_mean	basepairs_per_block_min	basepairs_per_block_max	basepairs_per_block_sum	block_ng50
HG001	all	8500000	5200000	4980000	220000	4100000	3950000	185000	12000	15	269	1	4500	4980000	62500	210000	1	25000000	38850000000	412500"""


class TestPhasingParserReal(unittest.TestCase):
    def test_parses_hiphase_summary_tsv(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".tsv", delete=False) as f:
            f.write(HIPHASE_SUMMARY_TSV)
            path = Path(f.name)
        try:
            result = _parse_phasing_summary_tsv(path)
            self.assertIsNotNone(result, "Parser should return a dict, not None")
            assert result is not None
            self.assertIn("phased_pct", result)
            self.assertIn("n_blocks", result)
                                                                          
            self.assertIn("ng50", result)
                                                    
            self.assertGreater(result["phased_pct"], 0.9)
            self.assertLessEqual(result["phased_pct"], 1.0)
                              
            self.assertEqual(result["n_blocks"], 185000)
                                        
            self.assertEqual(result["ng50"], 412500)
            self.assertNotIn("n50", result)
        finally:
            path.unlink(missing_ok=True)

    def test_all_row_with_zero_ng50(self) -> None:
                                                        
        tsv = """sample_name	chromosome	num_variants	num_heterozygous	num_phased	num_unphased	num_het_snv	num_phased_snv	num_blocks	num_singletons	variants_per_block_median	variants_per_block_mean	variants_per_block_min	variants_per_block_max	variants_per_block_sum	basepairs_per_block_median	basepairs_per_block_mean	basepairs_per_block_min	basepairs_per_block_max	basepairs_per_block_sum	block_ng50
a	all	148	16	11	5	16	11	1	0	11	11	11	11	11	14194	14194	14194	14194	14194	0"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".tsv", delete=False) as f:
            f.write(tsv)
            path = Path(f.name)
        try:
            result = _parse_phasing_summary_tsv(path)
            self.assertIsNotNone(result)
            assert result is not None
            self.assertEqual(result["phased_pct"], 0.69, "11/16 should round to 0.69")
            self.assertEqual(result["n_blocks"], 1)
                                                                                  
            self.assertIn("ng50", result)
            self.assertEqual(result["ng50"], 0)
            self.assertNotIn("n50", result)
        finally:
            path.unlink(missing_ok=True)

    def test_prefers_all_row_over_chr_rows(self) -> None:
        tsv = """sample_name	chromosome	num_phased	num_heterozygous	num_blocks	block_ng50
S1	chr1	100	200	10	5000
S1	all	800	1000	80	25000"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".tsv", delete=False) as f:
            f.write(tsv)
            path = Path(f.name)
        try:
            result = _parse_phasing_summary_tsv(path)
            self.assertIsNotNone(result)
            assert result is not None
                                                                           
            self.assertEqual(result["phased_pct"], 0.8)
            self.assertEqual(result["n_blocks"], 80)
            self.assertEqual(result["ng50"], 25000)
            self.assertNotIn("n50", result)
        finally:
            path.unlink(missing_ok=True)

    def test_collect_phasing_metrics_uses_n50_from_blocks_when_block_ng50_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            sid = "S1"
            phasing_dir = run_dir / "data" / "samples" / sid / "phasing"
            phasing_dir.mkdir(parents=True)

                                                                       
            summary_tsv = """sample_name	chromosome	num_variants	num_heterozygous	num_phased	num_unphased	num_het_snv	num_phased_snv	num_blocks	num_singletons	variants_per_block_median	variants_per_block_mean	variants_per_block_min	variants_per_block_max	variants_per_block_sum	basepairs_per_block_median	basepairs_per_block_mean	basepairs_per_block_min	basepairs_per_block_max	basepairs_per_block_sum	block_ng50
S1	all	60	30	24	6	30	24	3	0	10	20	10	30	60	1000	2000	1000	3000	6000	0
"""
            (phasing_dir / "summary.tsv").write_text(summary_tsv, encoding="utf-8")

                                                                          
                                                       
            blocks_tsv = """source_block_index	sample_name	phase_block_id	chrom	start	end	num_variants
0	S1	1	chr1	1	1000	10
1	S1	2	chr1	2001	4000	10
2	S1	3	chr1	5001	8000	10
"""
            (phasing_dir / "blocks.tsv").write_text(blocks_tsv, encoding="utf-8")

            manifest = {
                "modules": {"phasing": {"enabled": True}},
                "samples": [{"sample_id": sid}],
            }
            metrics = collect_phasing_sample_metrics(run_dir, manifest)
            self.assertIn(sid, metrics)
            ph = metrics[sid]["phasing"]
                                                            
            self.assertEqual(ph["n_blocks"], 3)
            self.assertIn("ng50", ph)
            self.assertEqual(ph["ng50"], 0)
                                                           
            self.assertIn("n50", ph)
            self.assertEqual(ph["n50"], 3000)
                                                                    
            self.assertNotIn("switch_err_pct", ph)


if __name__ == "__main__":
    unittest.main()
