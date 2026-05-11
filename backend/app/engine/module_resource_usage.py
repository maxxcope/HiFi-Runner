from __future__ import annotations

import json
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import psutil

    _PSUTIL_AVAILABLE = True
except ImportError:
    _PSUTIL_AVAILABLE = False


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    raw = ts.strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_size_to_bytes(token: str | None) -> int | None:
    if not token:
        return None
    raw = token.strip()
    if not raw:
        return None
    raw = raw.replace(" ", "")
    suffixes = {
        "B": 1,
        "KB": 1000,
        "MB": 1000**2,
        "GB": 1000**3,
        "TB": 1000**4,
        "KIB": 1024,
        "MIB": 1024**2,
        "GIB": 1024**3,
        "TIB": 1024**4,
    }
    upper = raw.upper()
    for suffix in sorted(suffixes.keys(), key=len, reverse=True):
        if not upper.endswith(suffix):
            continue
        number = upper[: -len(suffix)]
        if not number:
            return None
        try:
            return int(float(number) * suffixes[suffix])
        except ValueError:
            return None
    try:
        return int(float(raw))
    except ValueError:
        return None


def _parse_mem_usage(mem_usage: str | None) -> tuple[int | None, int | None]:
    if not mem_usage:
        return None, None
    parts = mem_usage.split("/")
    if len(parts) != 2:
        return None, None
    used = _parse_size_to_bytes(parts[0])
    limit = _parse_size_to_bytes(parts[1])
    return used, limit


def _parse_block_io(block_io: str | None) -> tuple[int | None, int | None]:
    if not block_io:
        return None, None
    parts = block_io.split("/")
    if len(parts) != 2:
        return None, None
    read_b = _parse_size_to_bytes(parts[0])
    write_b = _parse_size_to_bytes(parts[1])
    return read_b, write_b


def _extract_container_name(argv: list[str]) -> str | None:
    if not argv:
        return None
    for idx, token in enumerate(argv):
        if token == "--name" and idx + 1 < len(argv):
            name = (argv[idx + 1] or "").strip()
            return name or None
    return None


@dataclass
class _TaskStats:
    task_id: str
    module_name: str
    runner_key: str
    scope_key: str
    backend: str
    requested_threads: int
    requested_mem_gb: int
    requested_gpu: int
    requested_io: int
    launch_requested_utc: str
    started_utc: str | None = None
    finished_utc: str | None = None
    status: str | None = None
    termination_reason: str | None = None
    exit_code: int | None = None
    pid: int | None = None
    container_name: str | None = None
    sample_count: int = 0
    cpu_sum: float = 0.0
    mem_sum_bytes: float = 0.0
    iowait_max_percent: float | None = None
    mem_peak_bytes: int = 0
    cpu_peak_percent: float = 0.0
    block_read_peak_bytes: int = 0
    block_write_peak_bytes: int = 0


@dataclass
class _Sample:
    cpu_percent: float | None = None
    mem_usage_bytes: int | None = None
    mem_limit_bytes: int | None = None
    block_read_bytes: int | None = None
    block_write_bytes: int | None = None
    host_available_ram_gib: float | None = None
    host_iowait_percent: float | None = None
    host_block_read_bytes: int | None = None
    host_block_write_bytes: int | None = None


@dataclass
class ModuleResourceUsageLogger:
    run_dir: Path
    sample_interval_sec: float = 5.0
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _active: dict[str, _TaskStats] = field(default_factory=dict, init=False)
    _all: dict[str, _TaskStats] = field(default_factory=dict, init=False)
    _last_sample_epoch: float = field(default=0.0, init=False)

    def __post_init__(self) -> None:
        self._resource_dir = self.run_dir / "logs" / "resource_usage"
        self._timeline_path = self._resource_dir / "module_resource_timeline.jsonl"
        self._summary_path = self._resource_dir / "module_resource_summary.json"
        self._resource_dir.mkdir(parents=True, exist_ok=True)
        if _PSUTIL_AVAILABLE:
            try:
                psutil.cpu_times_percent(interval=None)
            except Exception:
                pass

    @property
    def timeline_path(self) -> Path:
        return self._timeline_path

    @property
    def summary_path(self) -> Path:
        return self._summary_path

    def register_launch(
        self,
        *,
        task_id: str,
        module_name: str,
        runner_key: str,
        scope_key: str,
        backend: str,
        requested_threads: int,
        requested_mem_gb: int,
        requested_gpu: int,
        requested_io: int,
        launch_requested_utc: str,
        command_argv: list[str],
    ) -> None:
        with self._lock:
            stats = _TaskStats(
                task_id=task_id,
                module_name=module_name,
                runner_key=runner_key,
                scope_key=scope_key,
                backend=backend,
                requested_threads=requested_threads,
                requested_mem_gb=requested_mem_gb,
                requested_gpu=requested_gpu,
                requested_io=requested_io,
                launch_requested_utc=launch_requested_utc,
                container_name=_extract_container_name(command_argv),
            )
            self._active[task_id] = stats
            self._all[task_id] = stats
            self._append_timeline_line(
                {
                    "event": "task_launch",
                    "timestamp_utc": _utc_now_iso(),
                    "task_id": task_id,
                    "module_name": module_name,
                    "runner_key": runner_key,
                    "scope_key": scope_key,
                    "backend": backend,
                    "launch_requested_utc": launch_requested_utc,
                    "container_name": stats.container_name,
                    "requested": {
                        "threads": requested_threads,
                        "mem_gb": requested_mem_gb,
                        "gpu": requested_gpu,
                        "io": requested_io,
                    },
                }
            )

    def mark_started(self, task_id: str, *, started_utc: str, pid: int | None) -> None:
        with self._lock:
            stats = self._active.get(task_id)
            if not stats:
                return
            stats.started_utc = started_utc
            stats.pid = pid
            self._append_timeline_line(
                {
                    "event": "task_start",
                    "timestamp_utc": _utc_now_iso(),
                    "task_id": task_id,
                    "started_utc": started_utc,
                    "pid": pid,
                    "container_name": stats.container_name,
                }
            )

    def mark_finished(
        self,
        task_id: str,
        *,
        finished_utc: str,
        status: str,
        exit_code: int | None,
        termination_reason: str | None,
    ) -> None:
        with self._lock:
            stats = self._active.pop(task_id, None)
            if not stats:
                stats = self._all.get(task_id)
                if not stats:
                    return
            stats.finished_utc = finished_utc
            stats.status = status
            stats.exit_code = exit_code
            stats.termination_reason = termination_reason
            duration_sec = self._duration_seconds(stats.started_utc, finished_utc)
            self._append_timeline_line(
                {
                    "event": "task_finish",
                    "timestamp_utc": _utc_now_iso(),
                    "task_id": task_id,
                    "finished_utc": finished_utc,
                    "status": status,
                    "exit_code": exit_code,
                    "termination_reason": termination_reason,
                    "duration_sec": duration_sec,
                    "peak": {
                        "mem_usage_bytes": stats.mem_peak_bytes if stats.mem_peak_bytes > 0 else None,
                        "cpu_percent": round(stats.cpu_peak_percent, 2) if stats.sample_count > 0 else None,
                        "block_read_bytes": stats.block_read_peak_bytes if stats.block_read_peak_bytes > 0 else None,
                        "block_write_bytes": stats.block_write_peak_bytes if stats.block_write_peak_bytes > 0 else None,
                        "host_iowait_percent": stats.iowait_max_percent,
                    },
                }
            )

    def sample_running_tasks(self, *, force: bool = False) -> None:
        now = time.time()
        with self._lock:
            if not force and now - self._last_sample_epoch < self.sample_interval_sec:
                return
            self._last_sample_epoch = now
            active = list(self._active.values())
        if not active:
            return
        host_available_ram_gib, host_iowait_percent, host_block_read_bytes, host_block_write_bytes = (
            self._collect_host_metrics()
        )
        for stats in active:
            sample = self._collect_task_sample(stats)
            sample.host_available_ram_gib = host_available_ram_gib
            sample.host_iowait_percent = host_iowait_percent
            sample.host_block_read_bytes = host_block_read_bytes
            sample.host_block_write_bytes = host_block_write_bytes
            with self._lock:
                current = self._all.get(stats.task_id)
                if not current:
                    continue
                self._update_aggregates(current, sample)
                self._append_timeline_line(
                    {
                        "event": "sample",
                        "timestamp_utc": _utc_now_iso(),
                        "task_id": current.task_id,
                        "module_name": current.module_name,
                        "runner_key": current.runner_key,
                        "scope_key": current.scope_key,
                        "backend": current.backend,
                        "pid": current.pid,
                        "container_name": current.container_name,
                        "metrics": {
                            "cpu_percent": sample.cpu_percent,
                            "mem_usage_bytes": sample.mem_usage_bytes,
                            "mem_limit_bytes": sample.mem_limit_bytes,
                            "block_read_bytes": sample.block_read_bytes,
                            "block_write_bytes": sample.block_write_bytes,
                            "host_available_ram_gib": sample.host_available_ram_gib,
                            "host_iowait_percent": sample.host_iowait_percent,
                            "host_block_read_bytes": sample.host_block_read_bytes,
                            "host_block_write_bytes": sample.host_block_write_bytes,
                        },
                    }
                )

    def write_summary(self) -> None:
        with self._lock:
            tasks = [self._task_summary(stats) for stats in self._all.values()]
        payload = {
            "generated_utc": _utc_now_iso(),
            "sample_interval_sec": self.sample_interval_sec,
            "tasks": tasks,
        }
        self._summary_path.parent.mkdir(parents=True, exist_ok=True)
        self._summary_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def _append_timeline_line(self, payload: dict[str, Any]) -> None:
        self._timeline_path.parent.mkdir(parents=True, exist_ok=True)
        with self._timeline_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, sort_keys=True) + "\n")

    def _duration_seconds(self, started_utc: str | None, finished_utc: str | None) -> float | None:
        start_dt = _parse_utc_iso(started_utc)
        end_dt = _parse_utc_iso(finished_utc)
        if not start_dt or not end_dt:
            return None
        return max(0.0, (end_dt - start_dt).total_seconds())

    def _collect_host_metrics(self) -> tuple[float | None, float | None, int | None, int | None]:
        if not _PSUTIL_AVAILABLE:
            return None, None, None, None
        available_gib: float | None = None
        iowait_percent: float | None = None
        block_read_bytes: int | None = None
        block_write_bytes: int | None = None
        try:
            vm = psutil.virtual_memory()
            available_gib = round(float(vm.available) / float(1024**3), 3)
        except Exception:
            available_gib = None
        try:
            times = psutil.cpu_times_percent(interval=None)
            iowait_percent = _to_float(getattr(times, "iowait", None))
            if iowait_percent is not None:
                iowait_percent = round(iowait_percent, 2)
        except Exception:
            iowait_percent = None
        try:
            dio = psutil.disk_io_counters()
            if dio is not None:
                block_read_bytes = int(getattr(dio, "read_bytes", 0) or 0)
                block_write_bytes = int(getattr(dio, "write_bytes", 0) or 0)
        except Exception:
            block_read_bytes = None
            block_write_bytes = None
        return available_gib, iowait_percent, block_read_bytes, block_write_bytes

    def _collect_task_sample(self, stats: _TaskStats) -> _Sample:
        if stats.backend == "docker" and stats.container_name:
            docker_sample = self._collect_docker_sample(stats.container_name)
            if docker_sample is not None:
                return docker_sample
        if _PSUTIL_AVAILABLE and stats.pid is not None:
            return self._collect_process_sample(stats.pid)
        return _Sample()

    def _collect_docker_sample(self, container_name: str) -> _Sample | None:
        try:
            proc = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{ json . }}", container_name],
                capture_output=True,
                text=True,
                timeout=3,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None
        if proc.returncode != 0:
            return None
        line = (proc.stdout or "").strip()
        if not line:
            return None
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            return None
        cpu_text = str(data.get("CPUPerc") or "").strip().rstrip("%")
        cpu_percent = _to_float(cpu_text)
        mem_usage_bytes, mem_limit_bytes = _parse_mem_usage(str(data.get("MemUsage") or ""))
        block_read_bytes, block_write_bytes = _parse_block_io(str(data.get("BlockIO") or ""))
        return _Sample(
            cpu_percent=cpu_percent,
            mem_usage_bytes=mem_usage_bytes,
            mem_limit_bytes=mem_limit_bytes,
            block_read_bytes=block_read_bytes,
            block_write_bytes=block_write_bytes,
        )

    def _collect_process_sample(self, pid: int) -> _Sample:
        try:
            proc = psutil.Process(pid)
            mem_usage_bytes = int(proc.memory_info().rss)
            cpu_percent = _to_float(proc.cpu_percent(interval=None))
            block_read_bytes = None
            block_write_bytes = None
            try:
                io = proc.io_counters()
                block_read_bytes = int(getattr(io, "read_bytes", 0) or 0)
                block_write_bytes = int(getattr(io, "write_bytes", 0) or 0)
            except Exception:
                block_read_bytes = None
                block_write_bytes = None
            return _Sample(
                cpu_percent=cpu_percent,
                mem_usage_bytes=mem_usage_bytes,
                block_read_bytes=block_read_bytes,
                block_write_bytes=block_write_bytes,
            )
        except Exception:
            return _Sample()

    def _update_aggregates(self, stats: _TaskStats, sample: _Sample) -> None:
        stats.sample_count += 1
        if sample.cpu_percent is not None:
            stats.cpu_sum += sample.cpu_percent
            stats.cpu_peak_percent = max(stats.cpu_peak_percent, sample.cpu_percent)
        if sample.mem_usage_bytes is not None:
            stats.mem_sum_bytes += float(sample.mem_usage_bytes)
            stats.mem_peak_bytes = max(stats.mem_peak_bytes, sample.mem_usage_bytes)
        if sample.block_read_bytes is not None:
            stats.block_read_peak_bytes = max(stats.block_read_peak_bytes, sample.block_read_bytes)
        if sample.block_write_bytes is not None:
            stats.block_write_peak_bytes = max(stats.block_write_peak_bytes, sample.block_write_bytes)
        if sample.host_iowait_percent is not None:
            if stats.iowait_max_percent is None:
                stats.iowait_max_percent = sample.host_iowait_percent
            else:
                stats.iowait_max_percent = max(stats.iowait_max_percent, sample.host_iowait_percent)

    def _task_summary(self, stats: _TaskStats) -> dict[str, Any]:
        avg_cpu_percent = None
        avg_mem_usage_bytes = None
        if stats.sample_count > 0:
            avg_cpu_percent = round(stats.cpu_sum / float(stats.sample_count), 2)
            avg_mem_usage_bytes = int(stats.mem_sum_bytes / float(stats.sample_count))
        return {
            "task_id": stats.task_id,
            "module_name": stats.module_name,
            "runner_key": stats.runner_key,
            "scope_key": stats.scope_key,
            "backend": stats.backend,
            "launch_requested_utc": stats.launch_requested_utc,
            "started_utc": stats.started_utc,
            "finished_utc": stats.finished_utc,
            "duration_sec": self._duration_seconds(stats.started_utc, stats.finished_utc),
            "status": stats.status,
            "exit_code": stats.exit_code,
            "termination_reason": stats.termination_reason,
            "requested": {
                "threads": stats.requested_threads,
                "mem_gb": stats.requested_mem_gb,
                "gpu": stats.requested_gpu,
                "io": stats.requested_io,
            },
            "sample_count": stats.sample_count,
            "avg_cpu_percent": avg_cpu_percent,
            "peak_cpu_percent": round(stats.cpu_peak_percent, 2) if stats.sample_count > 0 else None,
            "avg_mem_usage_bytes": avg_mem_usage_bytes,
            "avg_mem_usage_gib": round(float(avg_mem_usage_bytes) / float(1024**3), 3)
            if avg_mem_usage_bytes is not None
            else None,
            "peak_mem_usage_bytes": stats.mem_peak_bytes if stats.mem_peak_bytes > 0 else None,
            "peak_mem_usage_gib": round(float(stats.mem_peak_bytes) / float(1024**3), 3)
            if stats.mem_peak_bytes > 0
            else None,
            "peak_block_read_bytes": stats.block_read_peak_bytes if stats.block_read_peak_bytes > 0 else None,
            "peak_block_write_bytes": stats.block_write_peak_bytes if stats.block_write_peak_bytes > 0 else None,
            "max_host_iowait_percent": stats.iowait_max_percent,
        }
