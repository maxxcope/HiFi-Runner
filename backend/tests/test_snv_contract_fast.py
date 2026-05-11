from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.executor import _preflight_task_paths
from backend.app.engine.manifest import freeze_manifest
from backend.app.engine.signatures import is_task_up_to_date, write_done_sentinel
from backend.app.engine.planner import TaskDef, build_task_graph
from backend.app.engine.renderers import (
    _validate_deepvariant_call_variants_outfile,
    render_snv_call_variants,
    render_snv_make_examples,
    render_snv_postprocess,
)
from backend.app.engine.spec_loader import load_spec_bundle
from backend.app.engine.utils.bam_probe import samtools_available
from backend.app.models import RunConfig


class TestSnvContractFast(unittest.TestCase):
    def _build_graph(self, use_gpu: bool):
        if not samtools_available():
            self.skipTest("samtools not available")
        repo_root = Path(__file__).resolve().parents[2]
        spec_dir = repo_root / "documentation"
        spec = load_spec_bundle(spec_dir)
        data_dir = repo_root / "backend" / "tests" / "data"
        bam = data_dir / "mini.bam"
        bai = data_dir / "mini.bam.bai"
        if not bam.exists() or not bai.exists():
            self.skipTest("Missing mini BAM/BAI fixture")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ref = tmp_path / "reference.fasta"
            ref.write_text(">chr1\nACGT\n", encoding="utf-8")
            cfg = RunConfig.model_validate(
                {
                    "schema_version": 1,
                    "run": {
                        "name": "snv_contract",
                        "description": "",
                        "output_root": str(tmp_path),
                        "mode": "single_mouse",
                        "dry_run": False,
                        "max_workers": 1,
                        "threads_per_task": 1,
                        "mem_gb": 1,
                        "fail_fast": True,
                    },
                    "reference": {"reference_id": "demo_ref", "fasta_path": str(ref)},
                    "inputs": {
                        "entry_mode": "aligned_bam",
                        "samples_manifest": "",
                        "hifiraw_root": "",
                        "aligned_root": "",
                        "samples": [
                            {
                                "sample_id": "S1",
                                "mouse_id": "M1",
                                "tissue": "t1",
                                "bam_path": str(bam),
                                "bai_path": str(bai),
                            }
                        ],
                    },
                    "cohort": {"mice": [{"mouse_id": "M1", "tissues": ["t1"]}], "pedigree": {"enabled": False, "relationships": []}},
                    "modules": {"snv": {"enabled": True, "use_gpu": use_gpu}},
                    "containers": {"backend": "none", "allow_native": True, "images": {}},
                    "reporting": {},
                }
            )
            run_dir = tmp_path / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            manifest = freeze_manifest(cfg, spec, run_dir, spec_dir)
            graph = build_task_graph(manifest, spec)
            return manifest, graph

    def test_make_examples_uses_sharded_tfrecord_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            task = TaskDef.model_validate(
                {
                    "task_id": "snv_make_examples__S1",
                    "module_name": "snv",
                    "scope_key": "S1",
                    "inputs": [],
                    "outputs": [],
                    "params": {
                        "make_examples_parallelism": 8,
                        "analysis_bam_host": str(run_dir / "S1.bam"),
                        "analysis_bai_host": str(run_dir / "S1.bam.bai"),
                    },
                    "resources": {"threads": 32, "mem_gb": 64, "gpu": 0, "io": 1},
                    "runner_key": "snv_make_examples",
                }
            )
            spec = render_snv_make_examples(task, {"containers": {"backend": "docker"}}, run_dir)
            cmd = " ".join(spec.command)
            self.assertIn("make_examples.tfrecord@32.gz", cmd)
            self.assertIn("gvcf.tfrecord@32.gz", cmd)

    def test_render_snv_call_variants_single_outfile_cpu_and_gpu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            base_task = {
                "task_id": "snv_call_variants__S1",
                "module_name": "snv",
                "scope_key": "S1",
                "inputs": [],
                "outputs": [],
                "resources": {"threads": 16, "mem_gb": 32, "gpu": 0, "io": 0},
                "runner_key": "snv_call_variants",
            }
            manifest = {"containers": {"backend": "docker"}}

            cpu_task = TaskDef.model_validate(
                {**base_task, "params": {"use_gpu": False, "make_examples_num_shards": 64, "call_variants_num_shards": 16}}
            )
            cpu_spec = render_snv_call_variants(cpu_task, manifest, run_dir)
            cpu_cmd = " ".join(cpu_spec.command)
            self.assertIn("call_variants_output.tfrecord.gz", cpu_cmd)
            self.assertNotIn("call_variants_output@", cpu_cmd)
            self.assertNotIn("call_variants_output.tfrecord@", cpu_cmd)
            self.assertEqual(cpu_spec.image, "google/deepvariant:1.6.1")

            gpu_task = TaskDef.model_validate(
                {**base_task, "params": {"use_gpu": True, "make_examples_num_shards": 64, "call_variants_num_shards": 16}}
            )
            gpu_spec = render_snv_call_variants(gpu_task, manifest, run_dir)
            gpu_cmd = " ".join(gpu_spec.command)
            self.assertIn("call_variants_output.tfrecord.gz", gpu_cmd)
            self.assertNotIn("call_variants_output@", gpu_cmd)
            self.assertNotIn("call_variants_output.tfrecord@", gpu_cmd)
            self.assertEqual(gpu_spec.image, "google/deepvariant:1.6.1-gpu")
            self.assertIn("--gpus", (gpu_spec.docker_extra_args or []))
            self.assertIn("device=0", (gpu_spec.docker_extra_args or []))

    def test_call_variants_outfile_validator_rejects_sharded_or_bad_suffix(self) -> None:
        _validate_deepvariant_call_variants_outfile("/x/y/call_variants_output.tfrecord.gz")
        with self.assertRaises(ValueError):
            _validate_deepvariant_call_variants_outfile("/x/y/call_variants_output.tfrecord@16.gz")
        with self.assertRaises(ValueError):
            _validate_deepvariant_call_variants_outfile("/x/y/call_variants_output.tfrecord")

    def test_snv_planner_contract_compatible_cpu_and_gpu(self) -> None:
        for use_gpu in (False, True):
            _manifest, graph = self._build_graph(use_gpu)
            by_id = {t.task_id: t for t in graph.nodes}
            call = by_id["snv_call_variants__S1"]
            post = by_id["snv_postprocess__S1"]

                                                    
            self.assertEqual(len(call.outputs), 1)
            self.assertEqual(call.outputs[0], "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz")

                                                                
            post_call_inputs = [p for p in post.inputs if "call_variants_output" in p]
            self.assertEqual(post_call_inputs, ["data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"])

                                                                                           
            post_spec = render_snv_postprocess(post, {"containers": {"backend": "docker"}}, Path("/tmp"))
            post_cmd = " ".join(post_spec.command)
            self.assertIn("scanning", post_cmd)
            self.assertIn("call_variants_output*.tfrecord.gz", post_cmd)
            self.assertIn("using resolved input", post_cmd)
            call_n = int((post.params or {}).get("call_variants_num_shards") or 16)
            self.assertIn(f"call_variants_output@{call_n}.tfrecord.gz", post_cmd)
            self.assertIn("first_shard=", post_cmd)
            self.assertIn("first_shard_pattern=", post_cmd)
            self.assertIn("shard_n=${shard_name##*-of-}", post_cmd)
            self.assertIn("--infile=$INFILE", post_cmd)

                                                                                 
            pattern = f"call_variants_output@{call_n}.tfrecord.gz"
            first_shard = pattern.replace(f"@{call_n}", f"-00000-of-{call_n:05d}")
            self.assertEqual(first_shard, f"call_variants_output-00000-of-{call_n:05d}.tfrecord.gz")

    def test_preflight_postprocess_accepts_sharded_call_variants_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            for i in range(16):
                (inter / f"call_variants_output-{i:05d}-of-00016.tfrecord.gz").write_bytes(b"x")
            num_gvcf = 32
            for i in range(num_gvcf):
                (inter / f"gvcf.tfrecord-{i:05d}-of-{num_gvcf:05d}.gz").write_bytes(b"x")
            call_rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            gvcf_inputs = [
                f"data/samples/S1/snv/intermediate/gvcf.tfrecord-{i:05d}-of-{num_gvcf:05d}.gz"
                for i in range(num_gvcf)
            ]
            task = TaskDef.model_validate(
                {
                    "task_id": "snv_postprocess__S1",
                    "module_name": "snv",
                    "scope_key": "S1",
                    "inputs": [call_rel] + gvcf_inputs,
                    "outputs": [],
                    "params": {"make_examples_num_shards": num_gvcf, "call_variants_num_shards": 16},
                    "resources": {"threads": 8, "mem_gb": 16, "gpu": 0, "io": 1},
                    "runner_key": "snv_postprocess",
                }
            )
            _preflight_task_paths(task, run_dir)
                                         

    def test_preflight_postprocess_accepts_single_shard_fallback_when_n_differs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            (inter / "call_variants_output-00000-of-00001.tfrecord.gz").write_bytes(b"x")
            num_gvcf = 32
            for i in range(num_gvcf):
                (inter / f"gvcf.tfrecord-{i:05d}-of-{num_gvcf:05d}.gz").write_bytes(b"x")
            call_rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            gvcf_inputs = [
                f"data/samples/S1/snv/intermediate/gvcf.tfrecord-{i:05d}-of-{num_gvcf:05d}.gz"
                for i in range(num_gvcf)
            ]
            task = TaskDef.model_validate(
                {
                    "task_id": "snv_postprocess__S1",
                    "module_name": "snv",
                    "scope_key": "S1",
                    "inputs": [call_rel] + gvcf_inputs,
                    "outputs": [],
                    "params": {"make_examples_num_shards": num_gvcf, "call_variants_num_shards": num_gvcf},
                    "resources": {"threads": 8, "mem_gb": 16, "gpu": 0, "io": 1},
                    "runner_key": "snv_postprocess",
                }
            )
            _preflight_task_paths(task, run_dir)
                                          

    def test_is_task_up_to_date_call_variants_accepts_sharded_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            inter = run_dir / "data/samples/S1/snv/intermediate"
            inter.mkdir(parents=True)
            for i in range(16):
                (inter / f"call_variants_output-{i:05d}-of-00016.tfrecord.gz").write_bytes(b"x")
            call_rel = "data/samples/S1/snv/intermediate/call_variants_output.tfrecord.gz"
            task = TaskDef.model_validate(
                {
                    "task_id": "snv_call_variants__S1",
                    "module_name": "snv",
                    "scope_key": "S1",
                    "inputs": [],
                    "outputs": [call_rel],
                    "params": {"call_variants_num_shards": 16},
                    "resources": {"threads": 16, "mem_gb": 32, "gpu": 0, "io": 0},
                    "runner_key": "snv_call_variants",
                }
            )
            sig = "abc123"
            write_done_sentinel(run_dir, task, sig)
            self.assertTrue(is_task_up_to_date(run_dir, task, sig))


if __name__ == "__main__":
    unittest.main()

