from __future__ import annotations

import argparse
from pathlib import Path

import pysam


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bam_path = out_dir / "mini.bam"
    bai_path = out_dir / "mini.bam.bai"

    header = {"HD": {"VN": "1.6", "SO": "coordinate"}, "SQ": [{"SN": "chr1", "LN": 1000}]}
    with pysam.AlignmentFile(bam_path, "wb", header=header) as bam:
        read = pysam.AlignedSegment()
        read.query_name = "read1"
        read.query_sequence = "ACGTACGTACGTACGT"
        read.flag = 0
        read.reference_id = 0
        read.reference_start = 100
        read.mapping_quality = 60
        read.cigar = ((0, 16),)
        read.next_reference_id = -1
        read.next_reference_start = -1
        read.template_length = 0
        read.query_qualities = pysam.qualitystring_to_array("FFFFFFFFFFFFFFFF")
        bam.write(read)

    pysam.index(str(bam_path))
    if not bai_path.exists():
        raise SystemExit(f"Index not created: {bai_path}")


if __name__ == "__main__":
    main()
