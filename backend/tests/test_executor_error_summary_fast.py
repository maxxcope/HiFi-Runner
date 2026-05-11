from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.engine.executor import _summarize_task_error
from backend.app.engine.runner import RunnerSpec


class TestExecutorErrorSummaryFast(unittest.TestCase):
    def test_container_image_not_found_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            stderr_path = tmp_path / "stderr.log"
            image = "quay.io/biocontainers/pbmm2:9.9.9"
            stderr_path.write_text(
                f"docker: Error response from daemon: manifest for {image} not found: manifest unknown.\n",
                encoding="utf-8",
            )
            spec = RunnerSpec(
                backend="docker",
                image=image,
                command=["pbmm2"],
                mounts=[],
                workdir="/data",
                env={},
            )
            msg = _summarize_task_error(spec, stderr_path)
            self.assertEqual(
                msg,
                f"Container image not found: {image}. Check image tag or pull/build it.",
            )

    def test_pbsv_exit_137_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            stderr_path = tmp_path / "stderr.log"
            stderr_path.write_text(
                "hifirunner_event=start\nhifirunner_step=sv_discover\npbsv: something went wrong\n",
                encoding="utf-8",
            )
            spec = RunnerSpec(
                backend="docker",
                image="quay.io/biocontainers/pbsv:2.11.0--h9ee0642_0",
                command=["bash", "-c", "pbsv discover"],
                mounts=[],
                workdir="/data",
                env={},
                runner_key="sv_discover",
            )
            msg = _summarize_task_error(spec, stderr_path, 137)
            self.assertIn("137", msg)
            self.assertIn("SIGKILL", msg)
            self.assertIn("pbsv:", msg)


if __name__ == "__main__":
    unittest.main()
