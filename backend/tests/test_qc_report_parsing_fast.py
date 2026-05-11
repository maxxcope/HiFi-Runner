from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from backend.app.engine.qc_metrics import write_qc_sanity
from backend.app.engine.report_metrics import collect_alignment_qc_metrics


class TestQcReportParsingFast(unittest.TestCase):
    def test_collect_alignment_qc_metrics_parses_three_col_dist_and_alt_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            qc_dir = run_dir / "data" / "samples" / "S1" / "qc"
            qc_dir.mkdir(parents=True, exist_ok=True)

                                                                      
            (qc_dir / "mosdepth.mosdepth.summary.txt").write_text(
                "total\t100\t3791\t37.91\n",
                encoding="utf-8",
            )
            (qc_dir / "mosdepth.mosdepth.global.dist.txt").write_text(
                "total\t20\t0.91\ntotal\t19\t0.92\ntotal\t0\t1.00\n",
                encoding="utf-8",
            )
                                                                                            
            (qc_dir / "samtools_stats.txt").write_text(
                "\n".join(
                    [
                        "SN\traw total sequences:\t5649773",
                        "SN\treads mapped:\t5649773",
                        "SN\treads duplicated:\t0",
                        "SN\ttotal length:\t109120513682",
                        "SN\taverage length:\t19314",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            manifest = {"samples": [{"sample_id": "S1"}]}
            out = collect_alignment_qc_metrics(run_dir, manifest)
            qc = out["S1"]["qc"]

            self.assertEqual(qc["mean_cov"], 37.91)
            self.assertEqual(qc["pct_20x"], 0.91)
            self.assertEqual(qc["reads_m"], 5.6498)
            self.assertEqual(qc["mean_read_kb"], 19.31)
            self.assertEqual(qc["dup_pct"], 0.0)
            self.assertIsNone(qc["pct_q20"])

    def test_collect_alignment_qc_metrics_pct_q20_from_ffq_lfq(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            qc_dir = run_dir / "data" / "samples" / "S1" / "qc"
            qc_dir.mkdir(parents=True, exist_ok=True)
            (qc_dir / "mosdepth.mosdepth.summary.txt").write_text("total\t100\t1000\t10.0\n", encoding="utf-8")
            (qc_dir / "mosdepth.mosdepth.global.dist.txt").write_text("total\t20\t1.0\n", encoding="utf-8")
                                                                                  
            ffq = "FFQ\t1\t" + "\t".join(["0"] * 10 + ["500"] + ["0"] * 19 + ["500"])
            (qc_dir / "samtools_stats.txt").write_text(
                "\n".join(
                    [
                        "SN\traw total sequences:\t10",
                        "SN\treads mapped:\t10",
                        "SN\ttotal length:\t1000",
                        "SN\taverage length:\t100",
                        ffq,
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            manifest = {"samples": [{"sample_id": "S1"}]}
            out = collect_alignment_qc_metrics(run_dir, manifest)
            qc = out["S1"]["qc"]
            self.assertAlmostEqual(qc["pct_q20"], 0.5, places=5)

    def test_write_qc_sanity_uses_alt_mosdepth_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            qc_dir = run_dir / "data" / "samples" / "S1" / "qc"
            qc_dir.mkdir(parents=True, exist_ok=True)

            (qc_dir / "samtools_stats.txt").write_text(
                "SN\traw total sequences:\t10\nSN\treads mapped:\t10\n",
                encoding="utf-8",
            )
            (qc_dir / "mosdepth.mosdepth.summary.txt").write_text(
                "total\t10\t100\t10.0\n",
                encoding="utf-8",
            )
            (qc_dir / "mosdepth.mosdepth.global.dist.txt").write_text(
                "total\t20\t0.5\n",
                encoding="utf-8",
            )

            write_qc_sanity(run_dir, "S1", thresholds={})
            payload = json.loads((qc_dir / "qc_sanity.json").read_text(encoding="utf-8"))
            metrics = payload.get("metrics") or {}

            self.assertEqual(metrics.get("mean_depth"), 10.0)
            self.assertEqual(metrics.get("pct_20x"), 0.5)

    def test_collect_alignment_qc_metrics_prefers_total_row_for_pct20x(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            qc_dir = run_dir / "data" / "samples" / "S1" / "qc"
            qc_dir.mkdir(parents=True, exist_ok=True)

            (qc_dir / "mosdepth.mosdepth.summary.txt").write_text(
                "total\t100\t3791\t37.91\n",
                encoding="utf-8",
            )
                                                                              
                                                                   
            (qc_dir / "mosdepth.mosdepth.global.dist.txt").write_text(
                "\n".join(
                    [
                        "NC_000067.7\t20\t0.97",
                        "NC_000067.7\t19\t0.98",
                        "total\t20\t0.91",
                        "total\t19\t0.92",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (qc_dir / "samtools_stats.txt").write_text(
                "\n".join(
                    [
                        "SN\traw total sequences:\t5649773",
                        "SN\treads mapped:\t5649773",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            manifest = {"samples": [{"sample_id": "S1"}]}
            out = collect_alignment_qc_metrics(run_dir, manifest)
            qc = out["S1"]["qc"]
            self.assertEqual(qc["pct_20x"], 0.91)


if __name__ == "__main__":
    unittest.main()
