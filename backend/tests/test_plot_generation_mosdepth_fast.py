
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.plot_generation import _mosdepth_cumulative_pairs_from_dist


class TestPlotGenerationMosdepthFast(unittest.TestCase):
    def test_prefers_total_rows_when_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mosdepth.mosdepth.global.dist.txt"
            p.write_text(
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
            c, f = _mosdepth_cumulative_pairs_from_dist(p)
            self.assertEqual(c, [19.0, 20.0])
            self.assertEqual(f, [0.92, 0.91])

    def test_per_contig_only_aggregates_by_depth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mosdepth.mosdepth.global.dist.txt"
            p.write_text(
                "NC_000067.7\t5\t0.00\nNC_000068.8\t5\t0.10\n",
                encoding="utf-8",
            )
            c, f = _mosdepth_cumulative_pairs_from_dist(p)
            self.assertEqual(c, [5.0])
            self.assertEqual(f, [0.05])


if __name__ == "__main__":
    unittest.main()
