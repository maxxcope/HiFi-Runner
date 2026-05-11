from __future__ import annotations

import fcntl
import calendar
import json
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .projects import resolve_hifirunner_home_info

ACTIVE_RUN_FILE = "active_run.json"
ACTIVE_RUN_GUARD_FILE = ".active_run.guard.lock"
DEFAULT_STALE_SECONDS = 180
_INSTANCE_ID = f"{os.uname().nodename}:{os.getpid()}:{int(time.time())}"


def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _parse_utc(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return float(calendar.timegm(time.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")))
    except Exception:
        return None


def _active_run_path(home: Path) -> Path:
    return home / ACTIVE_RUN_FILE


def _guard_path(home: Path) -> Path:
    return home / ACTIVE_RUN_GUARD_FILE


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(text)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _pid_alive(pid: int | None) -> bool:
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _run_state_snapshot(run_dir: Path) -> tuple[str | None, float | None]:
    p = run_dir / "run_state.json"
    if not p.exists():
        return None, None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        overall = str(data.get("overall_state") or "").strip() or None
        updated = _parse_utc(str(data.get("updated_utc") or "").strip() or None)
        return overall, updated
    except Exception:
        return None, None


@contextmanager
def _guarded_home_lock(home: Path):
    guard = _guard_path(home)
    guard.parent.mkdir(parents=True, exist_ok=True)
    with open(guard, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _normalize_record(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    run_id = str(raw.get("run_id") or "").strip()
    run_dir = str(raw.get("run_dir") or "").strip()
    if not run_id or not run_dir:
        return None
    owner_pid_raw = raw.get("owner_pid")
    owner_pid: int | None
    try:
        owner_pid = int(owner_pid_raw) if owner_pid_raw is not None else None
    except Exception:
        owner_pid = None
    acquired_at = str(raw.get("acquired_at") or "").strip() or _utc_now_iso()
    backend_instance_id = str(raw.get("backend_instance_id") or "").strip() or "unknown"
    return {
        "run_id": run_id,
        "run_dir": run_dir,
        "acquired_at": acquired_at,
        "owner_pid": owner_pid,
        "backend_instance_id": backend_instance_id,
    }


def _reconcile_locked(home: Path, stale_after_seconds: int) -> tuple[dict[str, Any] | None, str | None]:
    path = _active_run_path(home)
    raw = _read_json(path)
    if raw is None and not path.exists():
        return None, None
    rec = _normalize_record(raw)
    if rec is None:
        if path.exists():
            try:
                path.unlink()
            except Exception:
                pass
        return None, "invalid_lock_record"

    now = time.time()
    owner_alive = _pid_alive(rec.get("owner_pid"))
    run_dir = Path(rec["run_dir"]).expanduser()
    overall, updated_ts = _run_state_snapshot(run_dir)
    acquired_ts = _parse_utc(rec.get("acquired_at"))
    age = now - acquired_ts if acquired_ts is not None else None
    staleness = now - updated_ts if updated_ts is not None else None

    if overall in ("DONE", "ERROR", "CANCELLED"):
        try:
            path.unlink()
        except Exception:
            pass
        return None, "terminal_state"

    if overall == "RUNNING":
        if owner_alive:
            return {**rec, "overall_state": overall}, None
        if staleness is not None and staleness <= stale_after_seconds:
            return {**rec, "overall_state": overall}, None
        try:
            path.unlink()
        except Exception:
            pass
        return None, "stale_running_lock"

    if overall in (None, "", "NOT_STARTED"):
        if owner_alive:
            return {**rec, "overall_state": overall or "NOT_STARTED"}, None
        if age is not None and age <= stale_after_seconds:
            return {**rec, "overall_state": overall or "NOT_STARTED"}, None
        try:
            path.unlink()
        except Exception:
            pass
        return None, "stale_not_started_lock"

    if owner_alive:
        return {**rec, "overall_state": overall}, None
    if staleness is not None and staleness <= stale_after_seconds:
        return {**rec, "overall_state": overall}, None
    try:
        path.unlink()
    except Exception:
        pass
    return None, "stale_unknown_lock"


def _build_status(
    *,
    home: Path,
    source: str,
    rec: dict[str, Any] | None,
    stale_reason: str | None,
) -> dict[str, Any]:
    active = rec is not None
    return {
        "active": active,
        "run_id": rec.get("run_id") if rec else None,
        "run_dir": rec.get("run_dir") if rec else None,
        "overall_state": rec.get("overall_state") if rec else None,
        "lock": {
            "present": active,
            "healthy": active,
            "stale_reason": stale_reason,
            "acquired_at": rec.get("acquired_at") if rec else None,
            "owner_pid": rec.get("owner_pid") if rec else None,
            "backend_instance_id": rec.get("backend_instance_id") if rec else None,
        },
        "backend": {
            "pid": os.getpid(),
            "instance_id": _INSTANCE_ID,
            "hifirunner_home": str(home),
            "hifirunner_home_source": source,
        },
    }


def get_active_run_status(stale_after_seconds: int = DEFAULT_STALE_SECONDS) -> dict[str, Any]:
    home, source = resolve_hifirunner_home_info()
    stale_reason: str | None = None
    with _guarded_home_lock(home):
        rec, stale_reason = _reconcile_locked(home, stale_after_seconds)
    return _build_status(home=home, source=source, rec=rec, stale_reason=stale_reason)


def acquire_active_run_lock(
    run_id: str,
    run_dir: str,
    *,
    stale_after_seconds: int = DEFAULT_STALE_SECONDS,
) -> tuple[bool, dict[str, Any]]:
    home, source = resolve_hifirunner_home_info()
    path = _active_run_path(home)
    payload = {
        "run_id": run_id,
        "run_dir": run_dir,
        "acquired_at": _utc_now_iso(),
        "owner_pid": os.getpid(),
        "backend_instance_id": _INSTANCE_ID,
    }
    conflict_status: dict[str, Any] | None = None
    with _guarded_home_lock(home):
        rec, _ = _reconcile_locked(home, stale_after_seconds)
        if rec is not None and (rec.get("run_id") != run_id or rec.get("run_dir") != run_dir):
            conflict_status = _build_status(home=home, source=source, rec=rec, stale_reason=None)
        else:
            _atomic_write_json(path, payload)
    if conflict_status is not None:
        return False, conflict_status
    status = get_active_run_status(stale_after_seconds=stale_after_seconds)
    return True, status


def release_active_run_lock(
    *,
    run_id: str | None = None,
    run_dir: str | None = None,
    stale_after_seconds: int = DEFAULT_STALE_SECONDS,
) -> None:
    home, _ = resolve_hifirunner_home_info()
    path = _active_run_path(home)
    with _guarded_home_lock(home):
        rec, _ = _reconcile_locked(home, stale_after_seconds)
        if rec is None:
            return
        if run_id and rec.get("run_id") != run_id:
            return
        if run_dir and rec.get("run_dir") != run_dir:
            return
        try:
            path.unlink()
        except Exception:
            pass

