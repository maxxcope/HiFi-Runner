from __future__ import annotations

import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.main import _warn_if_default_home


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class TestHomeWarningFast(unittest.TestCase):
    def setUp(self) -> None:
        self._env = mock.patch.dict(os.environ, {"HIFIRUNNER_HOME_WARNING": "0"}, clear=False)
        self._env.start()

    def tearDown(self) -> None:
        self._env.stop()

    def test_warns_on_default_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            default_home = Path(tmp) / "default_home"
            handler = _ListHandler()
            logger = logging.getLogger("backend.app.main")
            logger.addHandler(handler)
            logger.setLevel(logging.WARNING)
            with mock.patch("backend.app.projects.DEFAULT_HIFIRUNNER_HOME", str(default_home)):
                with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME_WARNING": "1"}, clear=True):
                    _warn_if_default_home()
            logger.removeHandler(handler)
            self.assertTrue(any("HIFIRUNNER_HOME is using repo-local default" in r.getMessage() for r in handler.records))

    def test_no_warn_when_env_home_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            handler = _ListHandler()
            logger = logging.getLogger("backend.app.main")
            logger.addHandler(handler)
            logger.setLevel(logging.WARNING)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_HOME": str(home), "HIFIRUNNER_HOME_WARNING": "1"}):
                _warn_if_default_home()
            logger.removeHandler(handler)
            self.assertFalse(any("HIFIRUNNER_HOME is using repo-local default" in r.getMessage() for r in handler.records))


if __name__ == "__main__":
    unittest.main()
