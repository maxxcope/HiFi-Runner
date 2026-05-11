from __future__ import annotations

import unittest
from pathlib import Path

from backend.app.engine.call_variants_artifact import (
    is_call_variants_output_input,
    resolve_call_variants_output,
    to_deepvariant_sharded_infile_pattern,
)


class TestCallVariantsArtifactResolver(unittest.TestCase):
    def test_is_call_variants_output_input(self) -> None:
        self.assertTrue(
            is_call_variants_output_input("data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz")
        )
        self.assertFalse(is_call_variants_output_input("data/samples/S1/snv/intermediate/make_examples.tfrecord.gz"))
        self.assertFalse(is_call_variants_output_input("data/samples/S1/snv/intermediate/call_variants_output.tfrecord"))

    def test_resolve_neither_single_nor_shards(self) -> None:
        with self.subTest("empty dir"):
            with __import__("tempfile").TemporaryDirectory() as tmp:
                run_dir = Path(tmp)
                rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
                (run_dir / "data/samples/S1/snv/intermediate").mkdir(parents=True)
                r = resolve_call_variants_output(run_dir, rel, num_shards=16)
                self.assertFalse(r.satisfied)
                self.assertIsNone(r.form)
                self.assertEqual(r.paths, ())

    def test_resolve_single_file(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            single = inter / "call_variants_output.tfrecord.gz"
            single.write_bytes(b"x")
            r = resolve_call_variants_output(run_dir, rel, num_shards=16)
            self.assertTrue(r.satisfied)
            self.assertEqual(r.form, "single")
            self.assertEqual(len(r.paths), 1)
            self.assertEqual(r.paths[0], single)

    def test_resolve_sharded(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            for i in range(16):
                (inter / f"call_variants_output-{i:05d}-of-00016.tfrecord.gz").write_bytes(b"x")
            r = resolve_call_variants_output(run_dir, rel, num_shards=16)
            self.assertTrue(r.satisfied)
            self.assertEqual(r.form, "sharded")
            self.assertEqual(len(r.paths), 16)

    def test_resolve_prefers_sharded_when_both_single_and_full_shards_exist(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            (inter / "call_variants_output.tfrecord.gz").write_bytes(b"x")
            for i in range(16):
                (inter / f"call_variants_output-{i:05d}-of-00016.tfrecord.gz").write_bytes(b"x")
            r = resolve_call_variants_output(run_dir, rel, num_shards=16)
            self.assertTrue(r.satisfied)
            self.assertEqual(r.form, "sharded")
            self.assertEqual(len(r.paths), 16)

    def test_resolve_partial_shards_falls_back_to_any_shard(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            for i in range(8):
                (inter / f"call_variants_output-{i:05d}-of-00016.tfrecord.gz").write_bytes(b"x")
            r = resolve_call_variants_output(run_dir, rel, num_shards=16)
            self.assertTrue(r.satisfied)
            self.assertEqual(r.form, "any_shard")
            self.assertEqual(len(r.paths), 1)
            self.assertTrue(r.paths[0].name.startswith("call_variants_output-"))

    def test_resolve_one_of_one_shard_when_expected_shards_differ(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            shard = inter / "call_variants_output-00000-of-00001.tfrecord.gz"
            shard.write_bytes(b"x")
            r = resolve_call_variants_output(run_dir, rel, num_shards=32)
            self.assertTrue(r.satisfied)
            self.assertEqual(r.form, "any_shard")
            self.assertEqual(r.paths, (shard,))

    def test_to_deepvariant_sharded_infile_pattern_single_and_shard(self) -> None:
                                                
        single = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
        pattern = to_deepvariant_sharded_infile_pattern(single, 16)
        self.assertTrue(pattern.endswith("call_variants_output@16.tfrecord.gz"))
                                                 
        shard0 = "data/samples/S1/snv/intermediate/call_variants_output-00000-of-00016.tfrecord.gz"
        pattern2 = to_deepvariant_sharded_infile_pattern(shard0, 16)
        self.assertEqual(pattern2, pattern)


if __name__ == "__main__":
    unittest.main()
