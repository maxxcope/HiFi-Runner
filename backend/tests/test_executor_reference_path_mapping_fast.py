from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.engine.executor import RuntimeConfig, execute_run
from backend.app.engine.planner import TaskDef, TaskGraph
from backend.app.engine.runner import RunnerSpec


class TestExecutorReferencePathMappingFast(unittest.TestCase):
    def test_preflight_maps_reference_paths_to_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            ref_dir = run_dir / "reference"
            ref_dir.mkdir(parents=True, exist_ok=True)
            (ref_dir / "reference.fasta").write_text(">chr1\nACGT\n", encoding="utf-8")
            (ref_dir / "reference.fasta.fai").write_text("chr1\t4\t6\t4\t5\n", encoding="utf-8")

            task = TaskDef(
                task_id="tr__S1",
                module_name="tr",
                scope_key="S1",
                inputs=["/reference/reference.fasta", "/reference/reference.fasta.fai"],
                outputs=["/data/samples/S1/tr/trgt.vcf.gz"],
                params={},
                resources={"threads": 1, "mem_gb": 1},
                runner_key="tr",
            )
            graph = TaskGraph(nodes=[task], edges=[], determinism_hash="x")
            manifest = {"run": {"run_id": "run123"}}
            runtime = RuntimeConfig(
                max_workers=1,
                fail_fast=False,
                container_backend="none",
                allow_native=True,
                dry_run=True,
            )
            runner_spec = RunnerSpec(
                backend="none",
                image=None,
                command=["/bin/true"],
                mounts=[],
                workdir=str(run_dir),
                env={},
                run_root=str(run_dir),
            )

            with mock.patch("backend.app.engine.executor.render_runner_spec", return_value=runner_spec):
                execute_run(
                    manifest=manifest,
                    graph=graph,
                    spec=mock.Mock(),
                    run_dir=run_dir,
                    runtime=runtime,
                    task_sigs={},
                    manifest_sha="sha",
                )

            state = (run_dir / "run_state.json").read_text(encoding="utf-8")
            self.assertIn('"state": "DONE"', state)


if __name__ == "__main__":
    unittest.main()
