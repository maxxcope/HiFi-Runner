from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.engine import planner


class TestSvRegionFallbackFast(unittest.TestCase):
    def test_prefers_manifest_fai_over_bam_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")
            fai = tmp_path / "reference.fasta.fai"
            fai.write_text("chr1\t160000000\t0\t0\t0\n", encoding="utf-8")
            bam = tmp_path / "sample.bam"
            bam.write_bytes(b"")

            manifest = {"reference": {"fasta_path": str(ref), "fai_path": str(fai)}}
            sample_ids = ["S1"]
            sample_by_id = {"S1": {"bam_path": str(bam)}}

            with patch.object(planner, "_contigs_with_lengths_from_bam_header") as bam_probe:
                regions = planner._sv_regions_from_reference(manifest, sample_ids, sample_by_id)

            bam_probe.assert_not_called()
            self.assertEqual(
                regions,
                [
                    "chr1:1-25000000",
                    "chr1:25000001-50000000",
                    "chr1:50000001-75000000",
                    "chr1:75000001-100000000",
                    "chr1:100000001-125000000",
                    "chr1:125000001-150000000",
                    "chr1:150000001-160000000",
                ],
            )

    def test_prefers_bam_lengths_when_fai_missing_and_covered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n>chr2\nACGT\n", encoding="utf-8")
            bam = tmp_path / "sample.bam"
            bam.write_bytes(b"")

            manifest = {"reference": {"fasta_path": str(ref), "fai_path": None}}
            sample_ids = ["S1"]
            sample_by_id = {"S1": {"bam_path": str(bam)}}

            with (
                patch.object(planner, "_contigs_from_fasta", return_value=["chr1", "chr2"]),
                patch.object(
                    planner,
                    "_contigs_with_lengths_from_bam_header",
                    return_value=[("chr1", 160_000_000), ("chr2", 90_000_000)],
                ),
            ):
                regions = planner._sv_regions_from_reference(manifest, sample_ids, sample_by_id)

            self.assertEqual(
                regions,
                [
                    "chr1:1-25000000",
                    "chr1:25000001-50000000",
                    "chr1:50000001-75000000",
                    "chr1:75000001-100000000",
                    "chr1:100000001-125000000",
                    "chr1:125000001-150000000",
                    "chr1:150000001-160000000",
                    "chr2",
                ],
            )

    def test_falls_back_to_fasta_names_when_bam_missing_contigs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n>chr2\nACGT\n", encoding="utf-8")
            bam = tmp_path / "sample.bam"
            bam.write_bytes(b"")

            manifest = {"reference": {"fasta_path": str(ref), "fai_path": None}}
            sample_ids = ["S1"]
            sample_by_id = {"S1": {"bam_path": str(bam)}}

            with (
                patch.object(planner, "_contigs_from_fasta", return_value=["chr1", "chr2"]),
                patch.object(
                    planner,
                    "_contigs_with_lengths_from_bam_header",
                    return_value=[("chr1", 160_000_000)],
                ),
            ):
                regions = planner._sv_regions_from_reference(manifest, sample_ids, sample_by_id)

            self.assertEqual(regions, ["chr1", "chr2"])

    def test_uses_run_local_fai_when_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")
            run_dir = tmp_path / "run"
            ref_dir = run_dir / "reference"
            ref_dir.mkdir(parents=True, exist_ok=True)
            (ref_dir / "reference.fasta.fai").write_text("chr1\t160000000\t0\t0\t0\n", encoding="utf-8")

            manifest = {"reference": {"fasta_path": str(ref), "fai_path": None}}

            with patch.object(planner, "_contigs_from_fasta", return_value=["chr1"]):
                regions = planner._sv_regions_from_reference(manifest, ["S1"], {"S1": {}}, run_dir=run_dir)

            self.assertEqual(
                regions,
                [
                    "chr1:1-25000000",
                    "chr1:25000001-50000000",
                    "chr1:50000001-75000000",
                    "chr1:75000001-100000000",
                    "chr1:100000001-125000000",
                    "chr1:125000001-150000000",
                    "chr1:150000001-160000000",
                ],
            )


if __name__ == "__main__":
    unittest.main()
