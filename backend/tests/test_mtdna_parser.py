from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from backend.app.engine.mtdna_metrics import (
    _count_vcf_variants,
    _parse_max_heteroplasmy_from_tsv,
    _parse_mosdepth_mito_mean,
    _parse_mtdna_sample_dir,
    collect_mtdna_sample_metrics,
)


MOCK_VCF = """##fileformat=VCFv4.2
##contig=<ID=MT,length=16569>
#CHROM	POS	ID	REF	ALT	QUAL	FILTER	INFO	FORMAT	sample
MT	100	.	A	G	30	PASS	.	GT:AF	0/1:0.45
MT	200	.	C	T	30	PASS	.	GT:AF	0/1:0.32
MT	500	.	G	A	30	PASS	.	GT:AF	1/1:1.0
"""


class TestMtdnaParser(unittest.TestCase):
    def test_count_vcf_variants(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".vcf", delete=False) as f:
            f.write(MOCK_VCF)
            path = Path(f.name)
        try:
            result = _count_vcf_variants(path)
            self.assertEqual(result, 3)
        finally:
            path.unlink(missing_ok=True)

    def test_count_vcf_variants_missing_returns_zero(self) -> None:
        result = _count_vcf_variants(Path("/nonexistent/variants.vcf"))
        self.assertEqual(result, 0)

    def test_parse_mtdna_sample_dir_empty_returns_null_and_failure_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mt_dir = Path(tmp)
            result = _parse_mtdna_sample_dir(mt_dir)
            self.assertIsNone(result["het_variants"])
            self.assertIsNone(result["max_het_pct"])
            self.assertIsNone(result["mean_depth"])
            self.assertIn("failure_reason", result)
            self.assertIn("no_vcf_found", str(result["failure_reason"]))

    def test_parse_mtdna_sample_dir_soft_skip_from_extract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mt_dir = Path(tmp)
            payload = {
                "kind": "mtdna_extract_soft_skip",
                "message": "No mitochondrial contig found in aligned BAM.",
            }
            (mt_dir / "mtdna_soft_skip.json").write_text(json.dumps(payload), encoding="utf-8")
            result = _parse_mtdna_sample_dir(mt_dir)
            self.assertEqual(result.get("status"), "warning")
            self.assertIn("No mitochondrial contig", result.get("warning") or "")
            self.assertIsNone(result.get("failure_reason"))
            self.assertIsNone(result["het_variants"])

    def test_parse_mtdna_sample_dir_with_vcf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mt_dir = Path(tmp)
            (mt_dir / "variants.vcf").write_text(MOCK_VCF)
            result = _parse_mtdna_sample_dir(mt_dir)
            self.assertEqual(result["het_variants"], 3)
            self.assertIsNone(result["max_het_pct"])                        
            self.assertIsNone(result["mean_depth"])                     

    def test_parse_mtdna_sample_dir_with_summary_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mt_dir = Path(tmp)
            (mt_dir / "summary.json").write_text(
                '{"het_variants": 5, "max_het_pct": 42.1, "mean_depth": 125.3}'
            )
            result = _parse_mtdna_sample_dir(mt_dir)
            self.assertEqual(result["het_variants"], 5)
            self.assertEqual(result["max_het_pct"], 42.1)
            self.assertEqual(result["mean_depth"], 125.3)

    def test_parse_mosdepth_mito_mean_nc_contig(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            qc_dir = Path(tmp)
            (qc_dir / "mosdepth.summary.txt").write_text(
                "chr1\t248956422\t1000000000\t40.2\n"
                "NC_005089.1\t16626\t528000\t31.8\n"
                "chr2\t242193529\t800000000\t33.1\n"
            )
            result = _parse_mosdepth_mito_mean(qc_dir)
            self.assertIsNotNone(result)
            self.assertEqual(result, 31.8)

    def test_parse_mosdepth_mito_mean_chrM(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            qc_dir = Path(tmp)
            (qc_dir / "mosdepth.summary.txt").write_text(
                "chr1\t248956422\t1000000000\t40.2\n"
                "chrM\t16569\t500000\t25.5\n"
            )
            result = _parse_mosdepth_mito_mean(qc_dir)
            self.assertIsNotNone(result)
            self.assertEqual(result, 25.5)

    def test_parse_mosdepth_mito_mean_no_mito_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            qc_dir = Path(tmp)
            (qc_dir / "mosdepth.summary.txt").write_text(
                "chr1\t248956422\t1000000000\t40.2\nchr2\t242193529\t800000000\t33.1\n"
            )
            result = _parse_mosdepth_mito_mean(qc_dir)
            self.assertIsNone(result)

    def test_parse_max_heteroplasmy_from_tsv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tsv = Path(tmp) / "heteroplasmy.tsv.gz"
            with gzip.open(tsv, "wt") as f:
                f.write("chrom\tpos\tref\talt\tvaf\n")
                f.write("MT\t100\tA\tG\t0.12\n")
                f.write("MT\t200\tC\tT\t0.87\n")
                f.write("MT\t300\tG\tA\t0.45\n")
            result = _parse_max_heteroplasmy_from_tsv(tsv)
            self.assertIsNotNone(result)
            self.assertAlmostEqual(result, 0.87, places=4)

    def test_mt_summary_mean_depth_from_mosdepth_not_stub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            sample_id = "1"
            mt_dir = run_dir / "data" / "samples" / sample_id / "mt"
            qc_dir = run_dir / "data" / "samples" / sample_id / "qc"
            mt_dir.mkdir(parents=True)
            qc_dir.mkdir(parents=True)
            (mt_dir / "variants.vcf").write_text(MOCK_VCF)
            with gzip.open(mt_dir / "heteroplasmy.tsv.gz", "wt") as f:
                f.write("chrom\tpos\tref\talt\tvaf\n")                                
            (qc_dir / "mosdepth.summary.txt").write_text(
                "chr1\t248956422\t1000000000\t40.2\n"
                "NC_005089.1\t16626\t528000\t31.8\n"
            )
            result = _parse_mtdna_sample_dir(mt_dir)
            self.assertEqual(result["het_variants"], 3)
            self.assertIsNotNone(result["mean_depth"], "mean_depth must come from mosdepth mito row")
            self.assertEqual(result["mean_depth"], 31.8)
            self.assertNotIn("failure_reason", result)

    def test_collect_mtdna_sample_metrics_disabled(self) -> None:
        manifest = {"modules": {"mtdna": {"enabled": False}}, "samples": [{"sample_id": "s1"}]}
        result = collect_mtdna_sample_metrics(Path("/tmp"), manifest)
        self.assertEqual(result, {})

    def test_collect_mtdna_sample_metrics_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = {
                "modules": {"mtdna": {"enabled": True}},
                "samples": [{"sample_id": "s1"}],
            }
            result = collect_mtdna_sample_metrics(run_dir, manifest)
            self.assertIn("s1", result)
            self.assertIn("mtdna", result["s1"])
            mt = result["s1"]["mtdna"]
            self.assertIsNone(mt["het_variants"])
            self.assertIsNone(mt["mean_depth"])
            self.assertIn("failure_reason", mt)


if __name__ == "__main__":
    unittest.main()
