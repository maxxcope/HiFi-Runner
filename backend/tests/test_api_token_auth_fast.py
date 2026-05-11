from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from backend.app.main import app


def _write_run_state(run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_id": run_dir.name,
        "created_utc": "2020-01-01T00:00:00Z",
        "updated_utc": "2020-01-01T00:00:00Z",
        "overall_state": "NOT_STARTED",
        "tasks": {},
    }
    (run_dir / "run_state.json").write_text(json.dumps(payload), encoding="utf-8")


async def _async_get_for_ip(ip: str, path: str, **kwargs) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=(ip, 123))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, **kwargs)


class TestApiTokenAuthFast(unittest.TestCase):
    def test_token_set_requires_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run1"
            _write_run_state(run_dir)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": "abc"}):
                missing_local = asyncio.run(
                    _async_get_for_ip("127.0.0.1", "/api/run/state", params={"run_dir": str(run_dir)})
                )
                self.assertEqual(missing_local.status_code, 401, missing_local.text)

                missing_non_local = asyncio.run(
                    _async_get_for_ip("8.8.8.8", "/api/run/state", params={"run_dir": str(run_dir)})
                )
                self.assertEqual(missing_non_local.status_code, 401, missing_non_local.text)

                wrong = asyncio.run(
                    _async_get_for_ip(
                        "8.8.8.8",
                        "/api/run/state",
                        params={"run_dir": str(run_dir)},
                        headers={"X-HiFiRunner-Token": "wrong"},
                    )
                )
                self.assertEqual(wrong.status_code, 401, wrong.text)

                ok = asyncio.run(
                    _async_get_for_ip(
                        "8.8.8.8",
                        "/api/run/state",
                        params={"run_dir": str(run_dir)},
                        headers={"X-HiFiRunner-Token": "abc"},
                    )
                )
                self.assertEqual(ok.status_code, 200, ok.text)

    def test_token_unset_allows_only_localhost(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run2"
            _write_run_state(run_dir)
            with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": ""}):
                res = asyncio.run(_async_get_for_ip("127.0.0.1", "/api/run/state", params={"run_dir": str(run_dir)}))
                self.assertEqual(res.status_code, 200, res.text)

                res = asyncio.run(_async_get_for_ip("8.8.8.8", "/api/run/state", params={"run_dir": str(run_dir)}))
                self.assertEqual(res.status_code, 401, res.text)

    def test_non_api_routes_unaffected(self) -> None:
        with mock.patch.dict(os.environ, {"HIFIRUNNER_API_TOKEN": "abc"}):
            client = TestClient(app)
            res = client.get("/openapi.json")
            self.assertEqual(res.status_code, 200, res.text)


if __name__ == "__main__":
    unittest.main()
