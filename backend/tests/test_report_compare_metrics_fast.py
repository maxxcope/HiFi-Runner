from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from backend.app.engine.report_metrics import collect_tr_sample_metrics, write_report_summary


def _write_gz_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(text)


class TestReportCompareMetricsFast(unittest.TestCase):
    def _minimal_manifest(self, *, samples: list[dict], modules: dict | None = None) -> dict:
        base_modules = {
            "qc": {"enabled": True},
            "sv": {"enabled": True},
            "compare": {"enabled": True, "within_mouse": True, "pedigree_classify": False},
        }
        if modules:
            base_modules.update(modules)
        return {
            "run": {"run_id": "R1", "cohort_id": "cohort"},
            "samples": samples,
            "modules": base_modules,
        }

    def test_summary_includes_within_mouse_sv_compare_metrics_from_vcf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[
                    {"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"},
                    {"sample_id": "S2", "mouse_id": "M1", "tissue": "t2"},
                ]
            )

                                             
                                      
                                          
                                                     
                                                  
            vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2
chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=200\tGT\t0/1\t0/0
chr1\t300\t.\tN\t<INS>\t.\tPASS\tSVTYPE=INS;END=301\tGT\t0/1\t0/1
"""
            _write_gz_text(run_dir / "data" / "cohort" / "sv" / "pbsv" / "pbsv.sv.vcf.gz", vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))

            self.assertIn("compare_metrics", summary)
            wm = summary["compare_metrics"]["within_mouse"]
            self.assertIn("M1", wm)
            block = wm["M1"]
            self.assertEqual(block["samples"], ["S1", "S2"])
            self.assertEqual(block["sv"]["shared"], 1)
            self.assertEqual(block["sv"]["private_total"], 1)
            self.assertEqual(block["sv"]["private_by_sample"]["S1"], 1)

    def test_sv_metrics_multi_sample_header_name_mismatch_uses_positional_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[
                    {"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"},
                    {"sample_id": "S2", "mouse_id": "M1", "tissue": "t2"},
                ]
            )

                                                                                 
                                                                                 
            vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tUNASSIGNED_A\tUNASSIGNED_B
chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=200\tGT\t0/1\t0/0
chr1\t300\t.\tN\t<INS>\t.\tPASS\tSVTYPE=INS;END=301\tGT\t0/1\t0/1
"""
            _write_gz_text(run_dir / "data" / "cohort" / "sv" / "pbsv" / "pbsv.sv.vcf.gz", vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))
            sm = summary.get("sample_metrics", {})

            self.assertEqual(sm["S1"]["sv"]["del"], 1)
            self.assertEqual(sm["S1"]["sv"]["ins"], 1)
            self.assertEqual(sm["S2"]["sv"]["del"], 0)
            self.assertEqual(sm["S2"]["sv"]["ins"], 1)

    def test_sv_sample_metrics_prefer_per_sample_vcf_over_cohort_vcf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[{"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"}],
            )

                                     
            cohort_vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tUNASSIGNED
chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=200\tGT\t0/1
"""
            _write_gz_text(run_dir / "data" / "cohort" / "sv" / "pbsv" / "pbsv.sv.vcf.gz", cohort_vcf)

                                                                                
            sample_vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
chr1\t300\t.\tN\t<INS>\t.\tPASS\tSVTYPE=INS;END=301\tGT\t0/1
"""
            _write_gz_text(run_dir / "data" / "samples" / "S1" / "sv" / "pbsv" / "S1.sv.vcf.gz", sample_vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))
            sv = summary.get("sample_metrics", {}).get("S1", {}).get("sv", {})
            self.assertEqual(sv.get("del"), 0)
            self.assertEqual(sv.get("ins"), 1)

    def test_sv_sample_metrics_partial_per_sample_falls_back_per_missing_sample(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[
                    {"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"},
                    {"sample_id": "S2", "mouse_id": "M1", "tissue": "t2"},
                ],
            )

                                                    
            cohort_vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2
chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=200\tGT\t0/1\t0/0
chr1\t200\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=300\tGT\t0/0\t0/1
"""
            _write_gz_text(run_dir / "data" / "cohort" / "sv" / "pbsv" / "pbsv.sv.vcf.gz", cohort_vcf)

                                                                                     
            sample_vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
chr1\t300\t.\tN\t<INS>\t.\tPASS\tSVTYPE=INS;END=301\tGT\t0/1
"""
            _write_gz_text(run_dir / "data" / "samples" / "S1" / "sv" / "pbsv" / "S1.sv.vcf.gz", sample_vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))
            sm = summary.get("sample_metrics", {})

                                           
            self.assertEqual(sm["S1"]["sv"]["del"], 0)
            self.assertEqual(sm["S1"]["sv"]["ins"], 1)
                                                                                          
            self.assertEqual(sm["S2"]["sv"]["del"], 1)
            self.assertEqual(sm["S2"]["sv"]["ins"], 0)

    def test_sv_sanity_check_failure_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[
                    {"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"},
                    {"sample_id": "S2", "mouse_id": "M1", "tissue": "t2"},
                ]
            )

                                                   
            vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2
chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=200\tGT\t0/1\t0/0
chr1\t300\t.\tN\t<INS>\t.\tPASS\tSVTYPE=INS;END=301\tGT\t0/0\t0/1
"""
            _write_gz_text(run_dir / "data" / "cohort" / "sv" / "pbsv" / "pbsv.sv.vcf.gz", vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))
            sv = summary["compare_metrics"]["within_mouse"]["M1"]["sv"]
                                                                                                 
                                                                                                  
                                                        
            self.assertIn("shared", sv)
            self.assertIn("private_total", sv)
            self.assertLessEqual(sv["shared"], 1)
            self.assertLessEqual(sv["private_total"], 2)

    def test_within_mouse_module_summaries_are_merged_from_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            samples = [
                {"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"},
                {"sample_id": "S2", "mouse_id": "M1", "tissue": "t2"},
            ]
            manifest = self._minimal_manifest(
                samples=samples,
                modules={"tr": {"enabled": True}, "methylation": {"enabled": True}, "mtdna": {"enabled": True}},
            )

                                                                                   
            vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2
chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=200\tGT\t0/1\t0/1
"""
            _write_gz_text(run_dir / "data" / "cohort" / "sv" / "pbsv" / "pbsv.sv.vcf.gz", vcf)

            within_dir = run_dir / "data" / "cohort" / "compare" / "within_mouse"
            within_dir.mkdir(parents=True, exist_ok=True)

            tr_payload = {
                "mouse_id": "M1",
                "module": "tr",
                "samples": ["S1", "S2"],
                "status": "ok",
                "shared_loci": 10,
                "private_total": 2,
                "private_by_sample": {"S1": 2, "S2": 0},
                "diff_loci": 3,
                "diff_by_sample": {"S1": 2, "S2": 1},
            }
            (within_dir / "within_mouse_M1__tr.summary.json").write_text(json.dumps(tr_payload), encoding="utf-8")

            meth_payload = {
                "mouse_id": "M1",
                "module": "methylation",
                "samples": ["S1", "S2"],
                "status": "ok",
                "reason_code": "no_cpg_sites",
                "reason": "no_cpg_sites",
            }
            (within_dir / "within_mouse_M1__methylation.summary.json").write_text(json.dumps(meth_payload), encoding="utf-8")

            mt_payload = {
                "mouse_id": "M1",
                "module": "mtdna",
                "samples": ["S1", "S2"],
                "status": "ok",
                "shared_variants": 4,
                "private_total": 1,
                "private_by_sample": {"S1": 1, "S2": 0},
            }
            (within_dir / "within_mouse_M1__mtdna.summary.json").write_text(json.dumps(mt_payload), encoding="utf-8")

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))
            wm = summary["compare_metrics"]["within_mouse"]["M1"]

            self.assertEqual(wm["samples"], ["S1", "S2"])
            self.assertIn("tr", wm)
            self.assertIn("methylation", wm)
            self.assertIn("mtdna", wm)

            self.assertEqual(wm["tr"]["shared_loci"], 10)
            self.assertEqual(wm["tr"]["private_total"], 2)
            self.assertEqual(wm["methylation"]["status"], "ok")
            self.assertEqual(wm["methylation"]["reason_code"], "no_cpg_sites")
            self.assertEqual(wm["methylation"]["reason"], "no_cpg_sites")
            self.assertEqual(wm["mtdna"]["shared_variants"], 4)

    def test_cnv_summary_from_vcf_non_zero_when_records_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[{"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"}],
                modules={"cnv": {"enabled": True}},
            )
            cnv_dir = run_dir / "data" / "samples" / "S1" / "cnv"
            cnv_dir.mkdir(parents=True, exist_ok=True)
                                                                              
            vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
chr1\t1000\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=50000\tGT\t0/1
chr1\t60000\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=100000\tGT\t0/1
chr1\t200000\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=250000\tGT\t0/1
"""
            _write_gz_text(cnv_dir / "hificnv.S1.vcf.gz", vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))

            sm = summary.get("sample_metrics", {}).get("S1", {})
            cnv = sm.get("cnv")
            self.assertIsNotNone(cnv, "sample_metrics.S1.cnv must be present when CNV VCF has records")
            self.assertEqual(cnv["segments"], 3, "VCF has 3 records; segments must be 3")
            self.assertEqual(cnv["gains"], 2, "two SVTYPE=DUP; gains must be 2")
            self.assertEqual(cnv["losses"], 1, "one SVTYPE=DEL; losses must be 1")
            self.assertGreater(cnv["mb_affected"], 0, "mb_affected must be > 0 when records have END-POS")
            self.assertAlmostEqual(cnv["mb_affected"], (49000 + 40000 + 50000) / 1e6, places=3)

            per_sample = cnv_dir / "summary.json"
            self.assertTrue(per_sample.exists(), "data/samples/S1/cnv/summary.json must be written")
            per_data = json.loads(per_sample.read_text(encoding="utf-8"))
            self.assertEqual(per_data["segments"], 3)
            self.assertEqual(per_data["gains"], 2)
            self.assertEqual(per_data["losses"], 1)
            self.assertEqual(per_data["sample_id"], "S1")

    def test_tr_summary_from_vcf_non_zero_when_records_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[{"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"}],
                modules={"tr": {"enabled": True}},
            )
            tr_dir = run_dir / "data" / "samples" / "S1" / "tr"
            tr_dir.mkdir(parents=True, exist_ok=True)
                                                                                                       
            vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
chr1\t100\t.\tN\t<STR>\t.\t.\tRL=35\tGT:AL:ALLR:SD:MC:MS:AP:AM\t0/1:37,33:.:.:.:.:.,.:.,.
"""
            _write_gz_text(tr_dir / "trgt.vcf.gz", vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))

            sm = summary.get("sample_metrics", {}).get("S1", {})
            tr = sm.get("tr")
            self.assertIsNotNone(tr, "sample_metrics.S1.tr must be present when TRGT VCF has records")
            self.assertGreater(tr["loci"], 0, "loci must be > 0 when VCF has records")
            self.assertGreaterEqual(tr["expansions"], 1, "expansions must reflect callable AL > ref_len")
            self.assertGreaterEqual(tr["contractions"], 1, "contractions must reflect callable AL < ref_len")

    def test_cnv_vcf_discovery_uses_glob_not_fixed_filename(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._minimal_manifest(
                samples=[{"sample_id": "sample_A", "mouse_id": "M1", "tissue": "t1"}],
                modules={"cnv": {"enabled": True}},
            )
            cnv_dir = run_dir / "data" / "samples" / "sample_A" / "cnv"
            cnv_dir.mkdir(parents=True, exist_ok=True)
            vcf = """##fileformat=VCFv4.2
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tsample_A
chr1\t100\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=200\tGT\t0/1
"""
            _write_gz_text(cnv_dir / "hificnv.sample_A.vcf.gz", vcf)

            write_report_summary(run_dir, manifest)
            summary = json.loads((run_dir / "reports" / "summary.json").read_text(encoding="utf-8"))
            cnv = summary.get("sample_metrics", {}).get("sample_A", {}).get("cnv")
            self.assertIsNotNone(cnv)
            self.assertEqual(cnv["segments"], 1)
            self.assertEqual(cnv["gains"], 1)


class TestTRSampleMetricsFast(unittest.TestCase):

    def test_trgt_vcf_shape_yields_non_zero_loci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = {
                "run": {"run_id": "R1", "cohort_id": "cohort"},
                "samples": [{"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"}],
                "modules": {"tr": {"enabled": True}},
            }
            tr_dir = run_dir / "data" / "samples" / "S1" / "tr"
            tr_dir.mkdir(parents=True, exist_ok=True)
                                                                                                             
            vcf = """##fileformat=VCFv4.2
##contig=<ID=chr1,length=1000000>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
chr1\t100\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL:ALLR:SD:MC:MS:AP:AM\t.:.:.:.:.:.:.:.
chr1\t200\t.\tAC\t<STR>\t.\t.\tRL=12\tGT:AL:ALLR:SD:MC:MS:AP:AM\t.:.:.:.:.:.:.:.
chr1\t300\t.\tACG\t<STR>\t.\t.\tRL=15\tGT:AL:ALLR:SD:MC:MS:AP:AM\t.:.:.:.:.:.:.:.
"""
            _write_gz_text(tr_dir / "trgt.vcf.gz", vcf)

            metrics = collect_tr_sample_metrics(run_dir, manifest)
            self.assertIn("S1", metrics)
            tr = metrics["S1"]["tr"]
            self.assertNotIn("status", tr or {}, "parse_error must not be set for valid VCF")
            self.assertEqual(tr["loci"], 3, "loci must count all variant rows (FILTER=. allowed)")
                                                                                                    
            self.assertNotIn("expansion_contraction_status", tr, "must not mark unsupported when VCF exists")
            self.assertEqual(tr["expansions"], 0, "no callable rows with AL/DIFF => expansions=0")
            self.assertEqual(tr["contractions"], 0, "no callable rows with AL/DIFF => contractions=0")

    def test_trgt_callable_gt_with_ap_am_missing_still_classifies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = {
                "run": {"run_id": "R1"},
                "samples": [{"sample_id": "S1"}],
                "modules": {"tr": {"enabled": True}},
            }
            tr_dir = run_dir / "data" / "samples" / "S1" / "tr"
            tr_dir.mkdir(parents=True, exist_ok=True)
                                                                                            
            vcf = """##fileformat=VCFv4.2
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
chr1\t100\t.\tN\t<STR>\t.\t.\tRL=35\tGT:AL:ALLR:SD:MC:MS:AP:AM\t0/1:37,33:.:.:.:.:.,.:.,.
"""
            _write_gz_text(tr_dir / "trgt.vcf.gz", vcf)

            metrics = collect_tr_sample_metrics(run_dir, manifest)
            tr = metrics["S1"]["tr"]
            self.assertEqual(tr["loci"], 1)
                                                                      
            self.assertEqual(tr["expansions"], 1)
            self.assertEqual(tr["contractions"], 1)

    def test_trgt_vcf_with_al_classifies_expansion_contraction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = {
                "run": {"run_id": "R1"},
                "samples": [{"sample_id": "S1", "mouse_id": "M1", "tissue": "t1"}],
                "modules": {"tr": {"enabled": True}},
            }
            tr_dir = run_dir / "data" / "samples" / "S1" / "tr"
            tr_dir.mkdir(parents=True, exist_ok=True)
                                                                            
            vcf = """##fileformat=VCFv4.2
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
chr1\t100\t.\tN\t<STR>\t.\t.\tRL=20\tGT:AL\t0/1:22
chr1\t200\t.\tN\t<STR>\t.\t.\tRL=20\tGT:AL\t0/1:10
chr1\t300\t.\tN\t<STR>\t.\t.\tRL=20\tGT:AL\t.:.
"""
            _write_gz_text(tr_dir / "trgt.vcf.gz", vcf)

            metrics = collect_tr_sample_metrics(run_dir, manifest)
            tr = metrics["S1"]["tr"]
            self.assertEqual(tr["loci"], 3)
            self.assertNotIn("expansion_contraction_status", tr)
            self.assertEqual(tr["expansions"], 1)
            self.assertEqual(tr["contractions"], 1)

    def test_tr_parse_error_surfaces_status_not_zeros(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = {
                "run": {},
                "samples": [{"sample_id": "S1"}],
                "modules": {"tr": {"enabled": True}},
            }
            tr_dir = run_dir / "data" / "samples" / "S1" / "tr"
            tr_dir.mkdir(parents=True, exist_ok=True)
                                                           
            (tr_dir / "trgt.vcf.gz").write_bytes(b"not gzip content")

            metrics = collect_tr_sample_metrics(run_dir, manifest)
            tr = metrics["S1"]["tr"]
            self.assertEqual(tr.get("status"), "parse_error")
            self.assertIn("message", tr)
            self.assertIsNone(tr.get("loci"), "loci must not be 0 on parse error")


if __name__ == "__main__":
    unittest.main()

