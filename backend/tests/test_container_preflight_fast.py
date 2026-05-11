from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from backend.app.engine.executor import _preflight_container_specs


class TestContainerPreflightFast(unittest.TestCase):
    def test_missing_image_raises_clear_error(self) -> None:
        image = "quay.io/biocontainers/pbmm2:1.13.0--h9ee0642_0"
        with mock.patch("backend.app.engine.runner.shutil.which", return_value="/usr/bin/docker"):
            with mock.patch(
                "backend.app.engine.runner.subprocess.run",
                return_value=SimpleNamespace(returncode=1, stdout="", stderr="not found"),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    _preflight_container_specs([image])
        message = str(ctx.exception)
        self.assertIn("Missing required container images:", message)
        self.assertIn(image, message)
        self.assertIn("Fix: docker pull", message)


if __name__ == "__main__":
    unittest.main()
