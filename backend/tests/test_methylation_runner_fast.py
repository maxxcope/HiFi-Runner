from __future__ import annotations

import unittest

from backend.app.engine.methylation_runner import (
    _parse_mm_codes_from_sam_lines,
    _discovered_codes_from_tsv,
)
from pathlib import Path
import tempfile


class TestParseMMCodes(unittest.TestCase):
    def test_parse_mm_z_extracts_literal_codes(self) -> None:
                                                                                        
        sam = [
            "read1\t0\tchr1\t1\t60\t10M\t*\t0\t0\tACGT\t*\tMM:Z:C+m?,0,1;A+a.,0,5",
            "read2\t0\tchr1\t2\t60\t10M\t*\t0\t0\tACGT\t*\tMM:Z:A+a.,0,0;C+m?,0,2",
        ]
        tag_count, code_list = _parse_mm_codes_from_sam_lines(sam)
        self.assertEqual(tag_count, 2)
        codes = [c for _, c in code_list]
        self.assertIn("C+m?", codes)
        self.assertIn("A+a.", codes)
        self.assertEqual(len(code_list), 2)

    def test_parse_mm_z_dedupes_and_counts(self) -> None:
        sam = [
            "r1\t0\tc\t1\t60\t10M\t*\t0\t0\t*\t*\tMM:Z:C+m?,0,0",
            "r2\t0\tc\t1\t60\t10M\t*\t0\t0\t*\t*\tMM:Z:C+m?,0,0",
            "r3\t0\tc\t1\t60\t10M\t*\t0\t0\t*\t*\tMM:Z:A+a.,0,0",
        ]
        tag_count, code_list = _parse_mm_codes_from_sam_lines(sam)
        self.assertEqual(tag_count, 3)
        self.assertEqual(len(code_list), 2)
        count_by_code = {code: c for c, code in code_list}
        self.assertEqual(count_by_code.get("C+m?"), 2)
        self.assertEqual(count_by_code.get("A+a."), 1)

    def test_parse_ml_b_only_counts_no_codes(self) -> None:
        sam = [
            "r1\t0\tc\t1\t60\t10M\t*\t0\t0\t*\t*\tML:B:C",
        ]
        tag_count, code_list = _parse_mm_codes_from_sam_lines(sam)
        self.assertEqual(tag_count, 1)
        self.assertEqual(len(code_list), 0)

    def test_parse_empty_lines(self) -> None:
        tag_count, code_list = _parse_mm_codes_from_sam_lines([])
        self.assertEqual(tag_count, 0)
        self.assertEqual(code_list, [])

    def test_discovered_codes_reads_tsv(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".tsv", delete=False) as f:
            f.write("10\tC+m?\n5\tA+a.\n")
            path = Path(f.name)
        try:
            codes = _discovered_codes_from_tsv(path)
            self.assertEqual(codes, ["C+m?", "A+a."])
        finally:
            path.unlink(missing_ok=True)
