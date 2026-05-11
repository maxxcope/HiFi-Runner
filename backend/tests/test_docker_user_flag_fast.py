from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.app.engine.planner import TaskDef
from backend.app.engine.renderers import render_runner_spec
from backend.app.engine.runner import MountSpec, RunnerSpec, build_runner_command, run_runner_spec
from backend.app.engine.spec_loader import load_spec_bundle


class TestDockerUserFlagFast(unittest.TestCase):
    def test_docker_user_flag_added(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "runs" / "2026-01-01T00-00-00Z_hifirunner_test"
            run_dir.mkdir(parents=True, exist_ok=True)
            spec = RunnerSpec(
                backend="docker",
                image="example/image:1.0",
                command=["/bin/true"],
                mounts=[MountSpec(host_path=str(run_dir), container_path="/mnt")],
                workdir="/mnt",
                env={},
                run_root=str(run_dir),
            )
            stdout_path = run_dir / "logs" / "tasks" / "t.stdout.log"
            stderr_path = run_dir / "logs" / "tasks" / "t.stderr.log"
            with mock.patch("backend.app.engine.runner.os.getuid", return_value=123):
                with mock.patch("backend.app.engine.runner.os.getgid", return_value=456):
                    with mock.patch(
                        "backend.app.engine.runner.subprocess.run",
                        return_value=SimpleNamespace(returncode=0),
                    ) as mock_run:
                        run_runner_spec(spec, stdout_path, stderr_path)
            cmd = mock_run.call_args[0][0]
            self.assertIn("--user", cmd)
            self.assertIn("123:456", cmd)

    def test_docker_memory_limit_flag(self) -> None:
        spec = RunnerSpec(
            backend="docker",
            image="example/image:1.0",
            command=["/bin/true"],
            mounts=[MountSpec(host_path="/tmp/x", container_path="/data")],
            workdir="/data",
            env={},
            run_root="/tmp/runid",
            task_id="t1",
            memory_limit_gb=32,
        )
        with mock.patch("backend.app.engine.runner.os.getuid", return_value=1000):
            with mock.patch("backend.app.engine.runner.os.getgid", return_value=1000):
                cmd = build_runner_command(spec)
        self.assertIn("--memory", cmd)
        self.assertIn("32g", cmd)

    def test_no_hardcoded_uid_gid_in_renderers(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        spec = load_spec_bundle(repo_root / "documentation")
        task = TaskDef(
            task_id="qc__S1",
            module_name="qc",
            scope_key="S1",
            inputs=[],
            outputs=[],
            params={"tools": ["samtools_stats"]},
            resources={"threads": 1, "mem_gb": 1},
            runner_key="qc",
        )
        manifest = {
            "inputs": {"entry_mode": "raw_hifi"},
            "modules": {"align": {"enabled": True}},
            "containers": {"backend": "docker", "allow_native": True, "images": {}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            runner_spec = render_runner_spec(task, manifest, spec, run_dir)
        cmd = " ".join(runner_spec.command)
        self.assertNotIn("--user 2007284:2007284", cmd)


if __name__ == "__main__":
    unittest.main()
