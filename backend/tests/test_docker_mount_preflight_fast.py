from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.app.engine.runner import MountSpec, RunnerSpec, run_runner_spec


class TestDockerMountPreflightFast(unittest.TestCase):
    def test_mount_dir_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "runs" / "2026-01-01T00-00-00Z_hifirunner_test"
            mount_path = run_dir / "data"
            spec = RunnerSpec(
                backend="docker",
                image="example/image:1.0",
                command=["/bin/true"],
                mounts=[MountSpec(host_path=str(mount_path), container_path="/data")],
                workdir="/data",
                env={},
                run_root=str(run_dir),
            )
            stdout_path = run_dir / "logs" / "tasks" / "t.stdout.log"
            stderr_path = run_dir / "logs" / "tasks" / "t.stderr.log"
            with mock.patch("backend.app.engine.runner.os.makedirs", side_effect=PermissionError("nope")):
                with self.assertRaises(RuntimeError) as ctx:
                    run_runner_spec(spec, stdout_path, stderr_path)
            message = str(ctx.exception)
            self.assertIn("Cannot create docker mount source directory", message)
            self.assertIn(str(mount_path), message)

    def test_mount_dir_created_before_docker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "runs" / "2026-01-01T00-00-00Z_hifirunner_test"
            mount_path = run_dir / "data"
            spec = RunnerSpec(
                backend="docker",
                image="example/image:1.0",
                command=["/bin/true"],
                mounts=[MountSpec(host_path=str(mount_path), container_path="/data")],
                workdir="/data",
                env={},
                run_root=str(run_dir),
            )
            stdout_path = run_dir / "logs" / "tasks" / "t.stdout.log"
            stderr_path = run_dir / "logs" / "tasks" / "t.stderr.log"
            with mock.patch("backend.app.engine.runner.os.makedirs") as mock_makedirs:
                with mock.patch(
                    "backend.app.engine.runner.subprocess.run",
                    return_value=SimpleNamespace(returncode=0),
                ):
                    run_runner_spec(spec, stdout_path, stderr_path)
            mock_makedirs.assert_called_with(str(mount_path), exist_ok=True)


if __name__ == "__main__":
    unittest.main()
