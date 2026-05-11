from __future__ import annotations

import calendar
import csv
import errno
import json
import logging
import os
import subprocess
import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace as dataclass_replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .planner import TaskDef, TaskGraph
from .abort import clear_abort, request_abort
from .renderers import render_runner_spec
from .runner import RunnerSpec, build_runner_command, collect_missing_container_images, ensure_mount_sources
from .phasing_metrics import aggregate_phasing_into_run_summary
from .methylation_metrics import aggregate_methylation_into_run_summary
from .mtdna_metrics import aggregate_mtdna_into_run_summary
from .cnv_metrics import aggregate_cnv_into_run_summary
from .call_variants_artifact import (
    CALL_VARIANTS_NUM_SHARDS_DEFAULT,
    is_call_variants_output_input,
    resolve_call_variants_output,
)
from .signatures import is_task_up_to_date, load_task_signatures, write_done_sentinel
from .state import RunState, init_run_state, write_run_state
from .qc_metrics import write_qc_sanity
from .spec_models import SpecBundle
from .resource_utils import (
    get_cpu_budget,
    get_ram_budget,
    GPU_BUDGET,
    IO_BUDGET,
    MAX_SNV_EXAMPLES_AHEAD,
)
from .module_resource_usage import ModuleResourceUsageLogger
from .utils.eta_engine import compute_eta_seconds
from .utils.timing_heuristics import estimate_task_seconds_for_task
from .utils.timing_model import get_default_timing_model_path, ingest_performance_into_model

SNV_CPU_HEADROOM_GUARD_SECONDS = 120.0

_SV_RUNNER_KEYS = frozenset({"sv_discover", "sv_call", "sv_index"})
_EXCLUSIVE_MODULE_KEYS = frozenset({"snv", "sv"})


                                      
                                                             
                                                                                       
def _apply_docker_memory_limit(runner_spec: RunnerSpec, task: TaskDef) -> RunnerSpec:
    if runner_spec.backend != "docker":
        return runner_spec
    mem_gb = int(task.resources.get("mem_gb") or 0)
    if mem_gb <= 0:
        return runner_spec
    return dataclass_replace(runner_spec, memory_limit_gb=mem_gb)


class RuntimeConfig(BaseModel):
    max_workers: int
    fail_fast: bool
    container_backend: str
    allow_native: bool
    dry_run: bool = False


_RUN_REGISTRY_LOCK = threading.Lock()
_RUN_STATE_BY_ID: dict[str, RunState] = {}
_RUN_OBSERVER_BY_ID: dict[str, "ProgressObserver"] = {}


class Executor:
                        
                                            
                                    
    def __init__(self) -> None:
        self._abort_requested = threading.Event()
        self._observer_by_id: dict[str, "ProgressObserver"] = {}
        self._observer_lock = threading.Lock()

                         
                                                 
                                       
    def begin_run(self, run_id: str) -> None:
        self._abort_requested.clear()
        clear_abort(run_id)

                                 
                                                         
                                                                 
    def register_observer(self, run_id: str, observer: "ProgressObserver") -> None:
        with self._observer_lock:
            self._observer_by_id[run_id] = observer

                                   
                                                           
                                                   
    def unregister_observer(self, run_id: str) -> None:
        with self._observer_lock:
            self._observer_by_id.pop(run_id, None)

                              
                                                     
                                                            
    def _stop_observer(self, run_id: str) -> None:
        with self._observer_lock:
            observer = self._observer_by_id.get(run_id)
        if observer is not None:
            observer.stop()
            observer.join(timeout=2.0)

                        
                                                
                                        
    def kill_run(self, run_id: str) -> None:
        self._abort_requested.set()
        request_abort(run_id)
        observer = None
        state = None
        with _RUN_REGISTRY_LOCK:
            observer = _RUN_OBSERVER_BY_ID.get(run_id)
            state = _RUN_STATE_BY_ID.get(run_id)
        if state is not None:
            state.abort_run = True
        if observer is not None:
            observer.stop()
            observer.join(timeout=2.0)
        self._stop_observer(run_id)
                                                                             
        subprocess.run(
            f'docker ps -aq --filter "label=hifirunner_run_id={run_id}" | xargs -r docker rm -f',
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


_EXECUTOR = Executor()


                    
                                            
                                    
def kill_run(run_id: str) -> None:
    _EXECUTOR.kill_run(run_id)


                        
                                               
                                         
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                      
             
                                         
def _parse_utc(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return float(calendar.timegm(time.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")))
    except Exception:
        return None


                                
                                                       
                                                 
def _system_total_mem_gb() -> int:
    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return max(1, int(pages * page_size / (1024**3)))
        except Exception:
            pass
    return 1


                                 
                                                        
def _budget_block_reasons(
    *,
    sum_threads: int,
    sum_mem: int,
    sum_gpu: int,
    sum_io: int,
    threads_req: int,
    mem_req: int,
    gpu_req: int,
    io_req: int,
    cpu_budget: int,
    ram_budget: int,
) -> list[str]:
                                                              
    reasons: list[str] = []
    if sum_threads + threads_req > cpu_budget:
        reasons.append("cpu")
    if sum_mem + mem_req > ram_budget:
        reasons.append("mem")
    if gpu_req > 0 and sum_gpu + gpu_req > GPU_BUDGET:
        reasons.append("gpu")
    if io_req > 0 and sum_io + io_req > IO_BUDGET:
        reasons.append("io")
    return reasons


                           
                                                  
                                                                           
def _task_meta_path(run_dir: Path, task_id: str) -> Path:
    return run_dir / "logs" / "tasks" / f"{task_id}.meta.json"


                         
                
                                                                                           
def _map_run_path(run_dir: Path, path_str: str) -> Path:
    if path_str == "/data":
        return run_dir / "data"
    if path_str == "/reference":
        return run_dir / "reference"
    if path_str.startswith("/data/"):
        return run_dir / "data" / path_str[len("/data/") :]
    if path_str.startswith("/reference/"):
        return run_dir / "reference" / path_str[len("/reference/") :]
    path = Path(path_str)
    if path.is_absolute():
        return path
    return run_dir / path_str


                            
                                                   
                                                             
def _engine_log_path(run_dir: Path) -> Path:
    return run_dir / "logs" / "engine.log"


                             
                    
                                                                     
def _write_engine_log(run_dir: Path, message: str, overwrite: bool = False) -> None:
    path = _engine_log_path(run_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    ts = _utc_now_iso()
    line = f"[{ts}] {message}\n"
    mode = "w" if overwrite else "a"
    with path.open(mode, encoding="utf-8") as handle:
        handle.write(line)


                             
                    
                                                                  
def _read_stderr_tail(path: Path, max_bytes: int = 8000) -> str:
    if not path.exists():
        return ""
    try:
        data = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""
    if len(data) > max_bytes:
        return data[-max_bytes:]
    return data


def _write_sv_early_stderr(run_dir: Path, task: TaskDef, exc: Exception, where: str) -> None:
    if task.runner_key not in _SV_RUNNER_KEYS:
        return
    path = run_dir / "logs" / "tasks" / f"{task.task_id}.stderr.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    body = "\n".join(
        [
            "hifirunner_event=early_failure",
            f"hifirunner_where={where}",
            f"hifirunner_task_id={task.task_id}",
            f"hifirunner_runner_key={task.runner_key}",
            tb.rstrip("\n"),
        ]
    )
    path.write_text(body + "\n", encoding="utf-8")


def _append_pbsv_executor_footer(stderr_path: Path, exit_code: int | None, spec: RunnerSpec, task: TaskDef) -> None:
    if task.runner_key not in _SV_RUNNER_KEYS:
        return
    if not stderr_path.exists():
        return
    mem = task.resources.get("mem_gb")
    sig_num = ""
    if exit_code is not None and exit_code >= 128:
        sig_num = str(exit_code - 128)
    lines = [
        "hifirunner_event=executor_footer",
        f"hifirunner_exit_code={exit_code if exit_code is not None else ''}",
        f"hifirunner_signal_number={sig_num}",
        f"hifirunner_task_mem_gb={mem if mem is not None else ''}",
        f"hifirunner_docker_memory_limit_gb={spec.memory_limit_gb if spec.memory_limit_gb is not None else ''}",
    ]
    with stderr_path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _summarize_pbsv_task_error(stderr_text: str, lower: str, exit_code: int | None) -> str:
    hints: list[str] = []
    if exit_code == 137:
        hints.append("Exit 137 is usually SIGKILL (often out-of-memory in Docker).")
    elif exit_code == 143:
        hints.append("Exit 143 is usually SIGTERM (scheduler stop or manual cancel).")
    elif exit_code == 139:
        hints.append("Exit 139 is often SIGSEGV (segmentation fault).")
    elif exit_code == 130:
        hints.append("Exit 130 is often SIGINT.")
    elif exit_code == 132:
        hints.append("Exit 132 is often SIGILL.")
    for needle in ("out of memory", "oom", "cannot allocate", "std::bad_alloc"):
        if needle in lower:
            hints.append(f"Stderr matches {needle!r}.")
            break
    if "killed" in lower and not any("SIGKILL" in h for h in hints):
        hints.append("Stderr mentions a process being killed.")
    tool_line = ""
    for line in reversed(stderr_text.splitlines()):
        ls = line.strip()
        if not ls:
            continue
        if ls.startswith("hifirunner_") or "hifirunner_event=" in ls:
            continue
        tl = ls.lower()
        if any(x in tl for x in ("error", "fatal", "panic", "failed", "exception")):
            tool_line = ls[:600]
            break
    if not tool_line:
        for line in reversed(stderr_text.splitlines()):
            ls = line.strip()
            if not ls or ls.startswith("hifirunner_") or "hifirunner_event=" in ls:
                continue
            tool_line = ls[:600]
            break
    parts = [h for h in hints if h]
    if tool_line:
        parts.append(tool_line)
    if parts:
        return " ".join(parts)[:1200]
    return "Task failed. See task logs."


_CNV_SOFT_FAIL_MARKER = "No usable bins found for haploid depth estimation"

_TRGT_COORDINATE_MISMATCH_MARKER = "Coordinate naming mismatch between BED and Reference."

                                                                                  
_MTDNA_EXTRACT_SOFT_FAIL_TOKEN = "MTDNA_EXTRACT_SOFT_FAIL no_mitochondrial_contig"


                                                   
                                                                          
                                                                                        
def _extract_mtdna_extract_soft_fail_reason(stderr_text: str) -> str | None:
    if _MTDNA_EXTRACT_SOFT_FAIL_TOKEN not in stderr_text:
        return None
    return (
        "No mitochondrial contig found in aligned BAM (chrM/MT/NC_* not detected). "
        "mtDNA calling was skipped for this sample."
    )


                                                    
                                                                           
                                                                                       
def _extract_trgt_coordinate_mismatch_reason(stderr_text: str) -> str | None:
    lower = stderr_text.lower()
    if "does not contain" not in lower:
        return None
    if "chromosome" not in lower and "contig" not in lower:
        return None
    if "reference" not in lower and "fasta" not in lower:
        return None
    lines = stderr_text.splitlines()
    mismatch_lines = [l for l in lines if "does not contain" in l.lower()]
                                                                               
    if len(mismatch_lines) >= 1:
        return _TRGT_COORDINATE_MISMATCH_MARKER
    return None


                                         
                                                                
                                                                               
def _extract_cnv_soft_fail_reason(stderr_text: str) -> str | None:
    if _CNV_SOFT_FAIL_MARKER not in stderr_text:
        return None
    for line in stderr_text.splitlines():
        if _CNV_SOFT_FAIL_MARKER in line:
            msg = line.strip()
            if msg:
                return msg
    return (
        "No usable bins found for haploid depth estimation. "
        "At least one depth bin with non-zero sequencing coverage is required."
    )


                                 
                                                        
                                                                                  
def _summarize_task_error(spec: RunnerSpec, stderr_path: Path, exit_code: int | None = None) -> str:
    max_bytes = 65536 if spec.runner_key in _SV_RUNNER_KEYS else 8000
    stderr_text = _read_stderr_tail(stderr_path, max_bytes=max_bytes)
    lower = stderr_text.lower()
    image = spec.image or ""
    if spec.runner_key in _SV_RUNNER_KEYS:
        return _summarize_pbsv_task_error(stderr_text, lower, exit_code)
                                              
    if spec.runner_key == "methylation" and "methylation: error" in lower:
        for line in stderr_text.splitlines():
            if "methylation: error" in line.lower() or "tags_detected" in line.lower():
                msg = line.strip()
                if msg:
                    return msg[:500] if len(msg) > 500 else msg
                                                                             
    if spec.runner_key == "mtdna" and "unsupported file format" in lower:
        return (
            "Himito requires BAM or FASTA input; unsupported format detected. "
            "Ensure mtdna_extract produced reads.mito.bam and the mtdna task uses it."
        )
                                                                        
    if spec.backend in ("docker", "apptainer", "singularity") and image:
        if "unable to find image" in lower or "manifest unknown" in lower:
            return f"Container image not found: {image}. Check image tag or pull/build it."
                                                                                            
    if "command not found" in lower:
        for line in stderr_text.splitlines():
            line = line.strip()
            if line and "command not found" in line.lower():
                return line[:500] if len(line) > 500 else line
    return "Task failed. See task logs."


                                  
                         
                                                                  
def _read_qc_sanity_passes(path: Path) -> bool | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data.get("passes")


                      
                                             
                                                     
def _safe_size(path: Path) -> int:
    try:
        return int(path.stat().st_size)
    except Exception:
        return 0


@dataclass
class _ObserverState:
    last_update_time: float
    last_scan_time: float
    last_write_time: float
    last_real: dict[str, float]


class ProgressObserver(threading.Thread):
                        
                                            
                                                                
    def __init__(self, run_dir: Path, state: RunState, task_by_id: dict[str, TaskDef], lock: threading.Lock) -> None:
        super().__init__(daemon=True)
        self._run_dir = run_dir
        self._state = state
        self._task_by_id = task_by_id
        self._lock = lock
        now = time.time()
        self._obs = _ObserverState(
            last_update_time=now,
            last_scan_time=0.0,
            last_write_time=0.0,
            last_real={},
        )
        self._stop_event = threading.Event()

                    
                                            
                     
    def stop(self) -> None:
        self._stop_event.set()

                             
                                                    
                                                                        
    def _cap_progress(self, value: float, done: bool) -> float:
        if done:
            return min(100.0, value)
        return min(99.0, value)

                               
                                                      
                                                                         
    def _align_progress(self, task: TaskDef, current: float, now: float, scan: bool) -> float:
        inputs = [p for p in task.inputs if p.endswith(".bam")]
        outputs = [p for p in task.outputs if p.endswith(".bam")]
        if not inputs or not outputs:
            return current
        in_path = self._run_dir / inputs[0]
        out_path = self._run_dir / outputs[0]
        in_size = _safe_size(in_path)
        out_size = _safe_size(out_path)
        real_pct = (out_size / in_size * 100.0) if in_size > 0 else 0.0
        cap = min(real_pct + 5.0, 99.0)
        if scan:
            self._obs.last_real[task.task_id] = real_pct
        last_real = self._obs.last_real.get(task.task_id, real_pct)
        if real_pct > current:
            return min(real_pct, 99.0)
                                                 
        if now - self._obs.last_update_time >= 2.0:
            return min(current + 0.1, min(cap, max(last_real, real_pct) + 5.0))
        return current

                                           
                                                                  
                                                                                        
    def _snv_make_examples_progress(self, task: TaskDef, current: float, now: float, scan: bool) -> float:
        sid = task.scope_key
        intermediate = self._run_dir / "data" / "samples" / sid / "snv" / "intermediate"
        num_shards = int(task.resources.get("threads") or 44)
        shards_found = 0
        if scan and intermediate.exists():
            shards_found = len(list(intermediate.glob("make_examples.tfrecord-*-of-*.gz")))
            real_pct = min(100.0, (shards_found / max(1, num_shards)) * 100.0)
            self._obs.last_real[task.task_id] = real_pct
        real_pct = self._obs.last_real.get(task.task_id, 0.0)
        next_shard_pct = min(100.0, (int(real_pct / (100.0 / max(1, num_shards))) + 1) * (100.0 / max(1, num_shards)))
        if real_pct > current:
            return min(real_pct, 99.0)
        if now - self._obs.last_update_time >= 1.0:
            return min(current + 0.2, next_shard_pct, 99.0)
        return current

                            
                                                   
                                                          
    def _qc_progress(self, task: TaskDef) -> float:
        sid = task.scope_key
        qc_dir = self._run_dir / "data" / "samples" / sid / "qc"
        expected = [
            qc_dir / "idxstats.txt",
            qc_dir / "samtools_stats.txt",
            qc_dir / "mosdepth.global.dist.txt",
            qc_dir / "mosdepth.summary.txt",
        ]
        found = sum(1 for p in expected if p.exists())
        return min(99.0, found * 25.0)

                                     
                                                            
                                                                                 
    def _sv_discover_progress(self, task: TaskDef, current: float, now: float, scan: bool) -> float:
        inputs = [p for p in task.inputs if p.endswith(".bam")]
        outputs = [p for p in task.outputs if p.endswith(".svsig.gz")]
        if not inputs or not outputs:
            return current
        in_path = self._run_dir / inputs[0]
        out_path = self._run_dir / outputs[0]
        in_size = _safe_size(in_path)
        out_size = _safe_size(out_path)
        real_pct = (out_size / in_size * 33.0) if in_size > 0 else 0.0
        if scan:
            self._obs.last_real[task.task_id] = real_pct
        real_pct = self._obs.last_real.get(task.task_id, real_pct)
        if real_pct > current:
            return min(real_pct, 33.0)
        if now - self._obs.last_update_time >= 1.0:
            return min(current + 0.05, 33.0)
        return current

                              
                                                     
                                                                       
    def _zone_progress(self, current: float, now: float, zone_start: float, zone_end: float) -> float:
        if now - self._obs.last_update_time >= 1.0:
            return min(current + 0.05, zone_end)
        return current

                   
                                           
               
    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self._stop_event.is_set():
                    break
                now = time.time()
                scan = (now - self._obs.last_scan_time) >= 10.0
                if scan:
                    self._obs.last_scan_time = now
                updated = False
                with self._lock:
                    if self._stop_event.is_set():
                        break
                    for tid, status in self._state.tasks.items():
                        if status.state != "RUNNING":
                            continue
                        task = self._task_by_id.get(tid)
                        if not task:
                            continue
                        current = float(status.progress_pct or 0.0)
                        next_pct = current
                        if task.runner_key == "align":
                            next_pct = self._align_progress(task, current, now, scan)
                        elif task.runner_key == "snv_make_examples":
                            next_pct = self._snv_make_examples_progress(task, current, now, scan)
                        elif task.runner_key == "snv_call_variants":
                            next_pct = self._zone_progress(current, now, 0.0, 99.0)
                        elif task.runner_key == "snv_postprocess":
                            next_pct = self._zone_progress(current, now, 0.0, 99.0)
                        elif task.runner_key == "qc":
                            base = self._qc_progress(task) if scan else current
                            next_pct = max(base, current)
                            if now - self._obs.last_update_time >= 1.0:
                                next_pct = min(next_pct + 0.1, 99.0)
                        elif task.runner_key == "sv_discover":
                            next_pct = self._sv_discover_progress(task, current, now, scan)
                        elif task.runner_key == "sv_call":
                            next_pct = self._zone_progress(current, now, 34.0, 90.0)
                        elif task.runner_key == "sv_index":
                            next_pct = self._zone_progress(current, now, 91.0, 99.0)
                        if next_pct > current + 1e-6:
                            status.progress_pct = self._cap_progress(next_pct, status.state == "DONE")
                            updated = True
                    if updated and scan and (now - self._obs.last_write_time) >= 5.0:
                        write_run_state(self._run_dir, self._state)
                        self._obs.last_write_time = now
                self._obs.last_update_time = now
                if self._stop_event.is_set():
                    break
                time.sleep(1.0)
            except Exception:
                time.sleep(1.0)


                                                                                        
                                                                                          
                                                                            
HEARTBEAT_INTERVAL_SEC = 3
_HEARTBEAT_LAST_WARN: float = 0.0
_HEARTBEAT_WARN_COOLDOWN = 30.0


class HeartbeatThread(threading.Thread):

                        
                                            
    def __init__(
        self,
        run_dir: Path,
        state: RunState,
        manifest: dict[str, Any],
        graph: TaskGraph,
        lock: threading.Lock,
    ) -> None:
        super().__init__(daemon=True)
        self._run_dir = run_dir
        self._state = state
        self._manifest = manifest
        self._graph = graph
        self._lock = lock
        self._stop_event = threading.Event()
        self._last_write_time = 0.0
        self._logger = logging.getLogger(__name__)

                    
                                            
                     
    def stop(self) -> None:
        self._stop_event.set()

                   
                                           
               
    def run(self) -> None:
        global _HEARTBEAT_LAST_WARN
        while not self._stop_event.is_set():
            self._stop_event.wait(timeout=HEARTBEAT_INTERVAL_SEC)
            if self._stop_event.is_set():
                break
            if self._state.overall_state != "RUNNING":
                break
            now = time.time()
            if now - self._last_write_time < HEARTBEAT_INTERVAL_SEC:
                continue
            try:
                with self._lock:
                    if self._state.overall_state != "RUNNING":
                        break
                    _update_estimated_remaining(
                        self._state, self._manifest, self._graph, self._run_dir
                    )
                    write_run_state(self._run_dir, self._state)
                    self._last_write_time = now
            except Exception as exc:
                if now - _HEARTBEAT_LAST_WARN >= _HEARTBEAT_WARN_COOLDOWN:
                    _HEARTBEAT_LAST_WARN = now
                    self._logger.warning(
                        "Heartbeat failed (run_dir=%s): %s; continuing",
                        str(self._run_dir),
                        exc,
                        exc_info=False,
                    )


                                      
                                                             
                                                                       
def _preflight_container_specs(images: list[str]) -> list[str]:
    missing = collect_missing_container_images(images)
    if missing:
        lines = ["Missing required container images:"]
        lines.extend(missing)
        lines.extend([f"Fix: docker pull {image}" for image in missing])
        raise RuntimeError("\n".join(lines))
    return images


                            
                   
def _write_task_meta(
    run_dir: Path,
    task: TaskDef,
    spec: RunnerSpec,
    command: list[str],
    host_cwd: str | None,
    exit_code: int | None,
    started: str,
    finished: str | None,
    status: str,
    termination_reason: str | None,
    failure_reason: str | None = None,
) -> None:
    meta = {
        "task_id": task.task_id,
        "module_name": task.module_name,
        "runner_key": task.runner_key,
        "inputs": task.inputs,
        "outputs": task.outputs,
        "resources": task.resources,
        "image": spec.image,
        "backend": spec.backend,
        "command": command,
        "host_cwd": host_cwd,
        "started_utc": started,
        "finished_utc": finished,
        "exit_code": exit_code,
        "status": status,
        "termination_reason": termination_reason,
        "failure_reason": failure_reason,
    }
    path = _task_meta_path(run_dir, task.task_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


                          
                 
                                             
def _parse_iso_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    s = (ts or "").strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


                                   
                                                          
def _append_performance_log(
    run_dir: Path,
    task_id: str,
    runner_key: str,
    scope_key: str,
    started_utc: str | None,
    finished_utc: str | None,
) -> None:
    if not started_utc or not finished_utc:
        return
    start_dt = _parse_iso_utc(started_utc)
    end_dt = _parse_iso_utc(finished_utc)
    if not start_dt or not end_dt:
        return
    if end_dt.tzinfo is None:
        end_dt = end_dt.replace(tzinfo=timezone.utc)
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)
    runtime_sec = max(0.0, (end_dt - start_dt).total_seconds())
    path = run_dir / "logs" / "performance.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not file_exists:
            w.writerow(["task_id", "runner_key", "scope_key", "started_utc", "finished_utc", "runtime_sec"])
        w.writerow([task_id, runner_key, scope_key, started_utc, finished_utc, f"{runtime_sec:.2f}"])


                                       
                              
def _update_estimated_remaining(
    state: RunState,
    manifest: dict[str, Any],
    graph: TaskGraph,
    run_dir: Path,
) -> None:
    try:
        eta = compute_eta_seconds(manifest, graph, state, None, run_dir)
        state.estimated_seconds_remaining = eta if eta is not None else state.estimated_seconds_remaining
    except Exception:
        pass                                


@dataclass
class TaskExecutionResult:
    exit_code: int | None
    status: str
    termination_reason: str | None
    started_utc: str | None


                             
                    
                                                                                         
def _resolve_host_cwd(runner_spec: RunnerSpec, run_dir: Path) -> str | None:
    host_cwd = runner_spec.workdir if runner_spec.backend == "none" else None
    if host_cwd is None:
        return None
    normalized = host_cwd.rstrip("/")
    container_roots = ("/data", "/reference")
    if normalized in container_roots or any(normalized.startswith(f"{root}/") for root in container_roots):
        raise RuntimeError(
            f"Invalid host cwd={host_cwd!r} for backend={runner_spec.backend}. "
            "Host cwd must not be a container path (/data or /reference). "
            "Use docker/apptainer -w (runner_spec.workdir) for container working directory."
        )
    return host_cwd


                             
                    
                                                                       
def _ensure_run_roots(run_dir: Path) -> list[Path]:
    created: list[Path] = []
    for name in ("data", "reference"):
        path = run_dir / name
        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            created.append(path)
    return created


                                 
                                                        
                                                                           
def _preflight_task_paths(task: TaskDef, run_dir: Path) -> list[Path]:
    missing: list[Path] = []
    num_shards = int((task.params or {}).get("call_variants_num_shards") or CALL_VARIANTS_NUM_SHARDS_DEFAULT)
    for inp in task.inputs:
        if not inp or "*" in inp:
            continue
        if is_call_variants_output_input(inp):
            try:
                resolved = resolve_call_variants_output(run_dir, inp, num_shards=num_shards)
            except ValueError:
                missing.append(_map_run_path(run_dir, inp))
                continue
            if not resolved.satisfied:
                missing.append(_map_run_path(run_dir, inp))
            else:
                _write_engine_log(
                    run_dir,
                    f"{task.task_id} preflight: call_variants output resolved form={resolved.form} paths={len(resolved.paths)}",
                )
            continue
        path = _map_run_path(run_dir, inp)
        if not path.exists():
            missing.append(path)
            continue
        if path.is_file() and not os.access(path, os.R_OK):
            missing.append(path)
    if missing:
        missing_list = ", ".join(str(p) for p in missing)
        raise RuntimeError(
            "Missing inputs for task "
            f"{task.task_id}: {missing_list}. run_dir={run_dir}. "
            "Flattened mounts map run_dir/data -> /data and run_dir/reference -> /reference."
        )

    created: list[Path] = []
    for out in task.outputs:
        if not out or "*" in out:
            continue
        parent = _map_run_path(run_dir, out).parent
        if not parent.exists():
            parent.mkdir(parents=True, exist_ok=True)
            created.append(parent)
    return created


                                    
                           
                                                                                      
def _validate_mount_coverage(task: TaskDef, spec: RunnerSpec, run_dir: Path) -> None:
    if spec.backend != "docker":
        return
    mount_roots = [Path(m.host_path).expanduser().resolve() for m in (spec.mounts or [])]
    uncovered: list[Path] = []
    for inp in task.inputs:
        if not inp or "*" in inp:
            continue
        host_path = _map_run_path(run_dir, inp).expanduser().resolve()
        if not host_path.is_absolute():
            continue
        covered = False
        for root in mount_roots:
            try:
                host_path.relative_to(root)
                covered = True
                break
            except ValueError:
                continue
        if not covered:
            uncovered.append(host_path)
    if uncovered:
        pretty = ", ".join(str(p) for p in uncovered)
        raise RuntimeError(
            f"Task {task.task_id} has inputs not covered by docker mounts: {pretty}"
        )


                       
                                               
def execute_run(
    manifest: dict[str, Any],
    graph: TaskGraph,
    spec: SpecBundle,
    run_dir: Path,
    runtime: RuntimeConfig,
    task_sigs: dict[str, str],
    manifest_sha: str,
) -> RunState:
    run_dir = run_dir.expanduser()
    run_id = manifest["run"]["run_id"]
    resource_usage_logger = ModuleResourceUsageLogger(run_dir=run_dir, sample_interval_sec=5.0)
    _EXECUTOR.begin_run(run_id)
    try:
        planned_sigs = load_task_signatures(run_dir)
    except Exception:
        planned_sigs = dict(task_sigs)
    state = init_run_state(run_id, graph.nodes)
    state.overall_state = "RUNNING"
    try:
        eta = compute_eta_seconds(manifest, graph, state, None, run_dir)
        state.estimated_seconds_remaining = float(eta) if eta is not None else None
    except Exception:
        state.estimated_seconds_remaining = None
    write_run_state(run_dir, state)
    _write_engine_log(run_dir, f"Runtime executor starting (run_id={run_id}).", overwrite=True)
    created_roots = _ensure_run_roots(run_dir)
    if created_roots:
        _write_engine_log(
            run_dir,
            "Preflight run dirs: created " + ", ".join(str(p) for p in created_roots),
        )
    else:
        _write_engine_log(run_dir, "Preflight run dirs: already existed")

    if runtime.container_backend in ("docker", "apptainer", "singularity"):
        try:
            specs: list[tuple[TaskDef, RunnerSpec]] = []
            first_container_task: str | None = None
            image_sources: dict[str, str] = {}
            for task in graph.nodes:
                spec_obj = _apply_docker_memory_limit(
                    render_runner_spec(task, manifest, spec, run_dir),
                    task,
                )
                specs.append((task, spec_obj))
                if (
                    first_container_task is None
                    and spec_obj.backend in ("docker", "apptainer", "singularity")
                    and spec_obj.image
                ):
                    first_container_task = task.task_id
                if spec_obj.required_images:
                    for image in spec_obj.required_images:
                        if image not in image_sources:
                            image_sources[image] = task.module_name or task.task_id
                if spec_obj.backend in ("docker", "apptainer", "singularity") and spec_obj.image:
                    if spec_obj.image not in image_sources:
                        image_sources[spec_obj.image] = task.module_name or task.task_id
            images = sorted(image_sources.keys())
            for image in images:
                _write_engine_log(run_dir, f"Preflight image: {image} (from {image_sources[image]})")
            images = _preflight_container_specs(images)
            if images:
                _write_engine_log(run_dir, f"Preflight: checked {len(images)} container image(s).")
        except Exception as exc:
            message = str(exc)
            state.overall_state = "ERROR"
            error_task_id = first_container_task or (graph.nodes[0].task_id if graph.nodes else None)
            if error_task_id and error_task_id in state.tasks:
                state.tasks[error_task_id].state = "ERROR"
                state.tasks[error_task_id].error = message
            write_run_state(run_dir, state)
            lines = message.splitlines()
            if lines:
                _write_engine_log(run_dir, f"Preflight failed: {lines[0]}")
                for line in lines[1:]:
                    _write_engine_log(run_dir, line)
            return state

                           
    preds: dict[str, set[str]] = {t.task_id: set() for t in graph.nodes}
    succs: dict[str, set[str]] = {t.task_id: set() for t in graph.nodes}
    for a, b in graph.edges:
        preds[b].add(a)
        succs[a].add(b)

    task_by_id = {t.task_id: t for t in graph.nodes}
    ready = [tid for tid, deps in preds.items() if not deps]
    running: dict[str, Future[TaskExecutionResult]] = {}
    running_mem: dict[str, int] = {}
    running_threads: dict[str, int] = {}
    running_gpus: dict[str, int] = {}
    running_io: dict[str, int] = {}
    cpu_budget = get_cpu_budget()
    ram_budget = get_ram_budget()
    total_mem = min(_system_total_mem_gb(), ram_budget)
                                                                                             
    last_block_log: dict[str, tuple[str, float]] = {}
    snv_cpu_headroom_guard_since: float | None = None

    lock = threading.Lock()
    fail_fast_aborted_by: str | None = None
    observer = ProgressObserver(run_dir, state, task_by_id, lock)
    heartbeat = HeartbeatThread(run_dir, state, manifest, graph, lock)
    with _RUN_REGISTRY_LOCK:
        _RUN_STATE_BY_ID[run_id] = state
        _RUN_OBSERVER_BY_ID[run_id] = observer
    _EXECUTOR.register_observer(run_id, observer)
    observer.start()
    heartbeat.start()
    last_invariant_check = 0.0
    last_eta_update = 0.0
    ETA_UPDATE_INTERVAL = 3.0                                               

                                         
                                                                
                                                                           
    def _engine_log_contains_exec(task_id: str) -> bool:
        path = _engine_log_path(run_dir)
        if not path.exists():
            return False
        try:
            data = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            return False
        return f"EXEC {task_id} " in data

                                          
                                                                 
                                                           
    def _enforce_launch_invariants() -> None:
        now = time.time()
        for tid, status in state.tasks.items():
            if status.state != "RUNNING":
                continue
            meta_path = _task_meta_path(run_dir, tid)
            started_epoch = _parse_utc(status.started_utc)
            age = now - started_epoch if started_epoch else None
            if age is not None and age < 5.0:
                continue
            has_exec = _engine_log_contains_exec(tid)
            if meta_path.exists() and has_exec:
                continue
            status.state = "ERROR"
            status.error = (
                "Invariant violation: task marked RUNNING but was never launched "
                "(missing meta/EXEC)."
            )
            status.exit_code = status.exit_code or 1
            status.finished_utc = _utc_now_iso()
            _write_engine_log(run_dir, f"{tid} ERROR: {status.error}")
            stdout_path = run_dir / "logs" / "tasks" / f"{tid}.stdout.log"
            stderr_path = run_dir / "logs" / "tasks" / f"{tid}.stderr.log"
            stdout_path.parent.mkdir(parents=True, exist_ok=True)
            stderr_path.parent.mkdir(parents=True, exist_ok=True)
            if not stdout_path.exists():
                stdout_path.write_text("", encoding="utf-8")
            stderr_path.write_text(status.error + "\n", encoding="utf-8")
            try:
                runner_spec = _apply_docker_memory_limit(
                    render_runner_spec(task_by_id[tid], manifest, spec, run_dir),
                    task_by_id[tid],
                )
            except Exception:
                runner_spec = RunnerSpec(
                    backend="none",
                    image=None,
                    command=[],
                    mounts=[],
                    workdir=str(run_dir),
                    env={},
                    run_root=str(run_dir),
                )
            _write_task_meta(
                run_dir,
                task_by_id[tid],
                runner_spec,
                list(runner_spec.command),
                None,
                status.exit_code,
                status.started_utc or _utc_now_iso(),
                status.finished_utc,
                "failed",
                "invariant_violation",
            )
        write_run_state(run_dir, state)

                                     
                                                            
                                                                                               
    def _cancel_pending_tasks(failed_task_id: str, ready_queue: list[str]) -> None:
        nonlocal fail_fast_aborted_by
        if fail_fast_aborted_by is not None:
            return
        state.abort_run = True
        fail_fast_aborted_by = failed_task_id
        state.aborted = True
        state.aborted_task_id = failed_task_id
        ready_queue.clear()
        for pending_id, status in state.tasks.items():
            if status.state in ("PENDING", "READY", "LAUNCHING"):
                status.state = "CANCELLED"
                status.error = f"fail_fast: aborted after {failed_task_id}"
        state.overall_state = "ERROR"
        _write_engine_log(run_dir, f"Purging tasks after fail_fast triggered by {failed_task_id}")
        _write_engine_log(
            run_dir,
            f"fail_fast triggered by {failed_task_id}; cancelling remaining pending tasks",
        )
        write_run_state(run_dir, state)

                                  
                                                         
                                                                                
    def _cancel_downstream(root_id: str, reason: str) -> None:
        stack = [root_id]
        seen: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            for nxt in succs.get(cur, set()):
                stack.append(nxt)
                status = state.tasks.get(nxt)
                if not status:
                    continue
                if status.state in ("PENDING", "READY", "LAUNCHING"):
                    status.state = "CANCELLED"
                    status.error = reason

                           
                                                   
                                                       
    def submit_task(tid: str, executor: ThreadPoolExecutor) -> None:
        with lock:
            if state.abort_run:
                return
        task = task_by_id[tid]
        try:
            runner_spec = _apply_docker_memory_limit(
                render_runner_spec(task, manifest, spec, run_dir),
                task,
            )
            created_dirs = _preflight_task_paths(task, run_dir)
            _validate_mount_coverage(task, runner_spec, run_dir)
            if created_dirs:
                _write_engine_log(
                    run_dir,
                    f"{tid} preflight: created output dirs " + ", ".join(str(p) for p in created_dirs),
                )
            else:
                _write_engine_log(run_dir, f"{tid} preflight: output dirs already existed")
        except Exception as exc:
            _write_sv_early_stderr(run_dir, task, exc, "preflight")
            state.tasks[tid].state = "ERROR"
            state.tasks[tid].error = str(exc)
            state.overall_state = "ERROR"
            write_run_state(run_dir, state)
            _write_engine_log(run_dir, f"{tid} ERROR: {exc}")
            raise RuntimeError(str(exc)) from exc
        stdout_path = run_dir / "logs" / "tasks" / f"{task.task_id}.stdout.log"
        stderr_path = run_dir / "logs" / "tasks" / f"{task.task_id}.stderr.log"
        state.tasks[tid].state = "LAUNCHING"
        state.tasks[tid].started_utc = None
        write_run_state(run_dir, state)

        try:
            argv = build_runner_command(runner_spec)
            cwd = _resolve_host_cwd(runner_spec, run_dir)
        except Exception as exc:
            stdout_path.parent.mkdir(parents=True, exist_ok=True)
            stderr_path.parent.mkdir(parents=True, exist_ok=True)
            if task.runner_key in _SV_RUNNER_KEYS:
                tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
                stderr_path.write_text(
                    "\n".join(
                        [
                            "hifirunner_event=build_runner_failure",
                            f"hifirunner_task_id={task.task_id}",
                            f"hifirunner_runner_key={task.runner_key}",
                            tb.rstrip("\n"),
                        ]
                    )
                    + "\n",
                    encoding="utf-8",
                )
                _append_pbsv_executor_footer(stderr_path, 127, runner_spec, task)
            else:
                stderr_path.write_text(str(exc) + "\n", encoding="utf-8")
            _write_engine_log(run_dir, f"{tid} ERROR: {exc}")
            finished = _utc_now_iso()
            state.tasks[tid].state = "ERROR"
            state.tasks[tid].error = str(exc)
            state.tasks[tid].finished_utc = finished
            state.tasks[tid].exit_code = 127
            _write_task_meta(
                run_dir,
                task,
                runner_spec,
                [],
                None,
                127,
                finished,
                finished,
                "failed",
                None,
            )
            write_run_state(run_dir, state)
            raise RuntimeError(str(exc)) from exc
        _write_engine_log(run_dir, f"EXEC {task.task_id} argv={argv!r} cwd={cwd}")
        meta_command = list(argv)
        launch_requested = _utc_now_iso()
        resource_usage_logger.register_launch(
            task_id=task.task_id,
            module_name=task.module_name,
            runner_key=task.runner_key,
            scope_key=task.scope_key or "",
            backend=runner_spec.backend,
            requested_threads=int(task.resources.get("threads") or 1),
            requested_mem_gb=int(task.resources.get("mem_gb") or 1),
            requested_gpu=int(task.resources.get("gpu") or 0),
            requested_io=int(task.resources.get("io") or 0),
            launch_requested_utc=launch_requested,
            command_argv=meta_command,
        )
        _write_task_meta(
            run_dir,
            task,
            runner_spec,
            meta_command,
            cwd,
            None,
            launch_requested,
            None,
            "launching",
            None,
        )

                        
                                               
                                        
        def _run() -> TaskExecutionResult:
            if meta_command != argv:
                raise RuntimeError(
                    f"Executor argv mismatch for {task.task_id}: meta={meta_command!r} exec={argv!r}"
                )
            if state.abort_run:
                stdout_path.parent.mkdir(parents=True, exist_ok=True)
                stderr_path.parent.mkdir(parents=True, exist_ok=True)
                stdout_path.write_text("", encoding="utf-8")
                stderr_path.write_text("", encoding="utf-8")
                termination = "fail_fast" if fail_fast_aborted_by else "abort"
                return TaskExecutionResult(
                    exit_code=None,
                    status="cancelled",
                    termination_reason=termination,
                    started_utc=None,
                )
            env = os.environ.copy()
            env.update(runner_spec.env)
            try:
                if runner_spec.backend == "docker":
                    ensure_mount_sources(runner_spec)
                if state.abort_run:
                    stdout_path.parent.mkdir(parents=True, exist_ok=True)
                    stderr_path.parent.mkdir(parents=True, exist_ok=True)
                    stdout_path.write_text("", encoding="utf-8")
                    stderr_path.write_text("", encoding="utf-8")
                    termination = "fail_fast" if fail_fast_aborted_by else "abort"
                    return TaskExecutionResult(
                        exit_code=None,
                        status="cancelled",
                        termination_reason=termination,
                        started_utc=None,
                    )
                                                                                                   
                                                                                                  
                                                                                                 
                stdout_path.parent.mkdir(parents=True, exist_ok=True)
                stderr_path.parent.mkdir(parents=True, exist_ok=True)
                from .log_sanitize import sanitize_stderr

                with open(stdout_path, "w", encoding="utf-8") as out_f, open(
                    stderr_path, "w", encoding="utf-8"
                ) as err_f:
                    proc = subprocess.Popen(
                        argv,
                        stdout=out_f,
                        stderr=err_f,
                        text=True,
                        cwd=cwd,
                        env=env,
                    )
                    started_utc = _utc_now_iso()
                    with lock:
                        state.tasks[tid].state = "RUNNING"
                        state.tasks[tid].started_utc = started_utc
                        write_run_state(run_dir, state)
                    resource_usage_logger.mark_started(task.task_id, started_utc=started_utc, pid=proc.pid)
                    proc.wait()
                err_raw = stderr_path.read_text(encoding="utf-8", errors="replace")
                stderr_path.write_text(sanitize_stderr(err_raw), encoding="utf-8")
                status = "success" if proc.returncode == 0 else "failed"
                return TaskExecutionResult(
                    exit_code=proc.returncode,
                    status=status,
                    termination_reason=None,
                    started_utc=started_utc,
                )
            except Exception as exc:
                err_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
                stdout_path.parent.mkdir(parents=True, exist_ok=True)
                stderr_path.parent.mkdir(parents=True, exist_ok=True)
                from .log_sanitize import sanitize_stderr
                stdout_path.write_text("", encoding="utf-8")
                stderr_path.write_text(sanitize_stderr(err_text), encoding="utf-8")
                if task.runner_key in _SV_RUNNER_KEYS:
                    _append_pbsv_executor_footer(stderr_path, 127, runner_spec, task)
                _write_engine_log(run_dir, f"{task.task_id} ERROR: executor exception: {exc}")
                return TaskExecutionResult(
                    exit_code=127,
                    status="failed",
                    termination_reason=None,
                    started_utc=None,
                )

        fut = executor.submit(_run)
        running[tid] = fut
        running_mem[tid] = int(task.resources.get("mem_gb") or 1)
        running_threads[tid] = int(task.resources.get("threads") or 1)
        running_gpus[tid] = int(task.resources.get("gpu") or 0)
        running_io[tid] = int(task.resources.get("io") or 0)

                             
                                                    
                                                        
        def _callback(f: Future[TaskExecutionResult]) -> None:
            with lock:
                finished = _utc_now_iso()
                result = f.result()
                code = result.exit_code
                if result.status == "success":
                    state.tasks[tid].state = "DONE"
                elif result.status == "cancelled":
                    state.tasks[tid].state = "CANCELLED"
                else:
                    state.tasks[tid].state = "ERROR"
                if result.started_utc:
                    state.tasks[tid].started_utc = result.started_utc
                state.tasks[tid].finished_utc = finished
                state.tasks[tid].exit_code = code
                if result.status == "failed":
                    if task.runner_key == "cnv":
                        stderr_text = _read_stderr_tail(stderr_path)
                        soft_reason = _extract_cnv_soft_fail_reason(stderr_text)
                        if soft_reason is not None:
                            state.tasks[tid].state = "SOFT_FAIL"
                            state.tasks[tid].failure_reason = soft_reason
                            state.tasks[tid].error = "Module skipped: Sample coverage too low for haploid depth estimation"
                            _write_engine_log(run_dir, f"{tid} SOFT_FAIL (CNV): {soft_reason}")
                            _write_task_meta(
                                run_dir,
                                task,
                                runner_spec,
                                meta_command,
                                cwd,
                                code,
                                result.started_utc or launch_requested,
                                finished,
                                "soft_fail",
                                result.termination_reason,
                                failure_reason=soft_reason,
                            )
                            _append_performance_log(
                                run_dir, tid, task.runner_key, task.scope_key or "",
                                result.started_utc or launch_requested, finished,
                            )
                            resource_usage_logger.mark_finished(
                                tid,
                                finished_utc=finished,
                                status="soft_fail",
                                exit_code=code,
                                termination_reason=result.termination_reason,
                            )
                            _update_estimated_remaining(state, manifest, graph, run_dir)
                            write_run_state(run_dir, state)
                            return
                    if task.runner_key == "tr":
                        stderr_text = _read_stderr_tail(stderr_path)
                        soft_reason = _extract_trgt_coordinate_mismatch_reason(stderr_text)
                        if soft_reason is not None:
                            state.tasks[tid].state = "SOFT_FAIL"
                            state.tasks[tid].failure_reason = soft_reason
                            state.tasks[tid].error = soft_reason
                            _write_engine_log(run_dir, f"{tid} SOFT_FAIL (TRGT): {soft_reason}")
                            _write_task_meta(
                                run_dir,
                                task,
                                runner_spec,
                                meta_command,
                                cwd,
                                code,
                                result.started_utc or launch_requested,
                                finished,
                                "soft_fail",
                                result.termination_reason,
                                failure_reason=soft_reason,
                            )
                            _append_performance_log(
                                run_dir, tid, task.runner_key, task.scope_key or "",
                                result.started_utc or launch_requested, finished,
                            )
                            resource_usage_logger.mark_finished(
                                tid,
                                finished_utc=finished,
                                status="soft_fail",
                                exit_code=code,
                                termination_reason=result.termination_reason,
                            )
                            _update_estimated_remaining(state, manifest, graph, run_dir)
                            write_run_state(run_dir, state)
                            return
                    if task.runner_key == "mtdna_extract":
                        stderr_text = _read_stderr_tail(stderr_path)
                        soft_reason = _extract_mtdna_extract_soft_fail_reason(stderr_text)
                        if soft_reason is not None:
                            state.tasks[tid].state = "SOFT_FAIL"
                            state.tasks[tid].failure_reason = soft_reason
                            state.tasks[tid].error = soft_reason
                            _write_engine_log(run_dir, f"{tid} SOFT_FAIL (mtDNA extract): {soft_reason}")
                            sid = (task.scope_key or "").strip()
                            if sid:
                                mt_dir = run_dir / "data" / "samples" / sid / "mt"
                                mt_dir.mkdir(parents=True, exist_ok=True)
                                skip_payload = {
                                    "kind": "mtdna_extract_soft_skip",
                                    "message": soft_reason,
                                }
                                (mt_dir / "mtdna_soft_skip.json").write_text(
                                    json.dumps(skip_payload, indent=2) + "\n",
                                    encoding="utf-8",
                                )
                            _write_task_meta(
                                run_dir,
                                task,
                                runner_spec,
                                meta_command,
                                cwd,
                                code,
                                result.started_utc or launch_requested,
                                finished,
                                "soft_fail",
                                result.termination_reason,
                                failure_reason=soft_reason,
                            )
                            _append_performance_log(
                                run_dir, tid, task.runner_key, task.scope_key or "",
                                result.started_utc or launch_requested, finished,
                            )
                            resource_usage_logger.mark_finished(
                                tid,
                                finished_utc=finished,
                                status="soft_fail",
                                exit_code=code,
                                termination_reason=result.termination_reason,
                            )
                            _update_estimated_remaining(state, manifest, graph, run_dir)
                            write_run_state(run_dir, state)
                            return
                    if task.runner_key in _SV_RUNNER_KEYS:
                        _append_pbsv_executor_footer(stderr_path, code, runner_spec, task)
                    error_msg = _summarize_task_error(runner_spec, stderr_path, code)
                    state.tasks[tid].error = error_msg
                    _write_engine_log(run_dir, f"{tid} ERROR: {error_msg}")
                    _cancel_downstream(tid, f"Cancelled after failure: {tid}")
                    if runtime.fail_fast:
                        _cancel_pending_tasks(tid, ready)
                if result.status == "cancelled" and result.termination_reason:
                    state.tasks[tid].error = f"cancelled: {result.termination_reason}"
                _write_task_meta(
                    run_dir,
                    task,
                    runner_spec,
                    meta_command,
                    cwd,
                    code,
                    result.started_utc or launch_requested,
                    finished,
                    result.status,
                    result.termination_reason,
                )
                if result.status == "success":
                    state.tasks[tid].progress_pct = 100.0
                    if task.module_name == "qc":
                        qc_cfg = (manifest.get("modules") or {}).get("qc") or {}
                        thresholds = qc_cfg.get("min_cov_thresholds") or {}
                        write_qc_sanity(run_dir, task.scope_key, thresholds)
                        qc_path = run_dir / "data" / "samples" / task.scope_key / "qc" / "qc_sanity.json"
                        qc_passes = _read_qc_sanity_passes(qc_path)
                        if qc_passes is False:
                            state.tasks[tid].state = "ERROR"
                            state.tasks[tid].error = "QC sanity check failed."
                            state.overall_state = "ERROR"
                            _cancel_downstream(tid, f"Cancelled after qc sanity failure: {tid}")
                            _update_estimated_remaining(state, manifest, graph, run_dir)
                            write_run_state(run_dir, state)
                            return
                    task_sig = planned_sigs.get(tid) or task_sigs.get(tid) or ""
                    write_done_sentinel(run_dir, task, task_sig)
                    if result.status == "success" and task.runner_key == "snv_call_variants" and task.outputs:
                        single_rel = next((o for o in task.outputs if is_call_variants_output_input(o)), None)
                        if single_rel:
                            nsh = int((task.params or {}).get("call_variants_num_shards") or CALL_VARIANTS_NUM_SHARDS_DEFAULT)
                            try:
                                res = resolve_call_variants_output(run_dir, single_rel, num_shards=nsh)
                                if res.satisfied:
                                    names = [p.name for p in res.paths]
                                    _write_engine_log(run_dir, f"{tid} call_variants output resolved: form={res.form}, files={names!r}")
                            except ValueError as e:
                                _write_engine_log(run_dir, f"{tid} call_variants output resolve ambiguous: {e}")
                    if result.status == "success" and (result.started_utc or launch_requested) and finished:
                        _append_performance_log(
                            run_dir, tid, task.runner_key, task.scope_key or "",
                            result.started_utc or launch_requested, finished,
                        )
                resource_usage_logger.mark_finished(
                    tid,
                    finished_utc=finished,
                    status=result.status,
                    exit_code=code,
                    termination_reason=result.termination_reason,
                )
                _update_estimated_remaining(state, manifest, graph, run_dir)
                write_run_state(run_dir, state)

        fut.add_done_callback(_callback)

    try:
        with ThreadPoolExecutor(max_workers=runtime.max_workers) as pool:
            while ready or running:
                now = time.time()
                if now - last_invariant_check >= 5.0:
                    with lock:
                        _enforce_launch_invariants()
                    last_invariant_check = now
                if (running or ready) and (now - last_eta_update) >= ETA_UPDATE_INTERVAL:
                    with lock:
                        _update_estimated_remaining(state, manifest, graph, run_dir)
                        write_run_state(run_dir, state)
                    last_eta_update = now
                resource_usage_logger.sample_running_tasks()
                if state.abort_run:
                    return state
                                                     
                sum_threads = sum(running_threads.values())
                sum_mem = sum(running_mem.values())
                sum_gpu = sum(running_gpus.values())
                sum_io = sum(running_io.values())
                gpu_free = sum_gpu < GPU_BUDGET
                                                                                                   
                                               
                                                                      
                                                                
                def _snv_examples_ahead() -> int:
                    count = 0
                    for t in graph.nodes:
                        if t.runner_key != "snv_make_examples":
                            continue
                        sid = t.scope_key
                        make_id = t.task_id
                        call_id = make_id.replace("snv_make_examples", "snv_call_variants", 1)
                        st_make = state.tasks.get(make_id)
                        st_call = state.tasks.get(call_id)
                        if not st_make or not st_call:
                            continue
                        if st_make.state != "DONE" and st_make.state != "SKIPPED_CACHED":
                            continue
                        if st_call.state in ("RUNNING", "LAUNCHING", "DONE", "SKIPPED_CACHED"):
                            continue
                        count += 1
                    return count

                examples_ahead = _snv_examples_ahead()
                                                                                                                                                  
                                           
                                                                  
                                                                         
                def _ready_priority(tid: str) -> tuple[int, str]:
                    t = task_by_id[tid]
                    rk = t.runner_key
                    scope = t.scope_key or ""
                    if rk == "snv_call_variants" and gpu_free:
                        return (0, scope)
                    if rk == "snv_make_examples" and examples_ahead < MAX_SNV_EXAMPLES_AHEAD:
                        return (1, scope)
                    return (2, scope)

                ready_sorted = sorted(list(ready), key=_ready_priority)
                pending_snv_make_examples: list[str] = []
                pending_snv_blocked_cpu_only = False
                pending_snv_admissible_now = False
                if examples_ahead < MAX_SNV_EXAMPLES_AHEAD:
                    for tid in ready_sorted:
                        task = task_by_id[tid]
                        if task.runner_key != "snv_make_examples":
                            continue
                        st = state.tasks.get(tid)
                        if st and st.state in ("BLOCKED", "CANCELLED"):
                            continue
                        pending_snv_make_examples.append(tid)
                        blocked = _budget_block_reasons(
                            sum_threads=sum_threads,
                            sum_mem=sum_mem,
                            sum_gpu=sum_gpu,
                            sum_io=sum_io,
                            threads_req=int(task.resources.get("threads") or 1),
                            mem_req=int(task.resources.get("mem_gb") or 1),
                            gpu_req=int(task.resources.get("gpu") or 0),
                            io_req=int(task.resources.get("io") or 0),
                            cpu_budget=cpu_budget,
                            ram_budget=ram_budget,
                        )
                        if not blocked:
                            pending_snv_admissible_now = True
                            break
                        if blocked == ["cpu"]:
                            pending_snv_blocked_cpu_only = True
                if pending_snv_make_examples and pending_snv_blocked_cpu_only and not pending_snv_admissible_now:
                    if snv_cpu_headroom_guard_since is None:
                        snv_cpu_headroom_guard_since = now
                elif pending_snv_admissible_now:
                                                                                         
                    if snv_cpu_headroom_guard_since is not None:
                        waited_s = max(0.0, time.time() - snv_cpu_headroom_guard_since)
                        _write_engine_log(
                            run_dir,
                            f"{pending_snv_make_examples[0]} admitted_after_guard_release: waited_s={waited_s:.1f}",
                        )
                    snv_cpu_headroom_guard_since = None
                elif not pending_snv_make_examples:
                    snv_cpu_headroom_guard_since = None

                snv_headroom_guard_active = (
                    snv_cpu_headroom_guard_since is not None
                    and (now - snv_cpu_headroom_guard_since) < SNV_CPU_HEADROOM_GUARD_SECONDS
                )
                snv_headroom_guard_for_cycle = snv_headroom_guard_active
                active_exclusive_modules: set[str] = set()
                for running_tid in running:
                    running_task = task_by_id.get(running_tid)
                    if not running_task:
                        continue
                    if running_task.module_name in _EXCLUSIVE_MODULE_KEYS:
                        active_exclusive_modules.add(running_task.module_name)
                scheduled = []
                for tid in ready_sorted:
                    if state.abort_run:
                        break
                    if state.tasks.get(tid) and state.tasks[tid].state in ("BLOCKED", "CANCELLED"):
                        ready.remove(tid)
                        continue
                    task = task_by_id[tid]
                    mem = int(task.resources.get("mem_gb") or 1)
                    threads_req = int(task.resources.get("threads") or 1)
                    gpu_req = int(task.resources.get("gpu") or 0)
                    io_req = int(task.resources.get("io") or 0)
                    if active_exclusive_modules and task.module_name not in active_exclusive_modules:
                        active_sig = ",".join(sorted(active_exclusive_modules))
                        reason_sig = f"module_exclusive:{active_sig}"
                        now_ts = time.time()
                        prev = last_block_log.get(tid)
                        should_log = False
                        if prev is None:
                            should_log = True
                        else:
                            prev_reason, prev_ts = prev
                            if prev_reason != reason_sig or (now_ts - prev_ts) >= 30.0:
                                should_log = True
                        if should_log:
                            _write_engine_log(
                                run_dir,
                                (
                                    f"{tid} queued: module exclusivity active ({active_sig}). "
                                    f"task_module={task.module_name}; running threads={sum_threads}, "
                                    f"mem_gb={sum_mem}, gpu={sum_gpu}, io={sum_io}; "
                                    f"budgets threads={cpu_budget}, mem_gb={ram_budget}, "
                                    f"gpu={GPU_BUDGET}, io={IO_BUDGET}"
                                ),
                            )
                            last_block_log[tid] = (reason_sig, now_ts)
                        continue
                    blocked_reasons = _budget_block_reasons(
                        sum_threads=sum_threads,
                        sum_mem=sum_mem,
                        sum_gpu=sum_gpu,
                        sum_io=sum_io,
                        threads_req=threads_req,
                        mem_req=mem,
                        gpu_req=gpu_req,
                        io_req=io_req,
                        cpu_budget=cpu_budget,
                        ram_budget=ram_budget,
                    )
                    if (
                        task.runner_key == "snv_make_examples"
                        and examples_ahead < MAX_SNV_EXAMPLES_AHEAD
                        and blocked_reasons == ["cpu"]
                    ):
                        snv_headroom_guard_for_cycle = True
                        if snv_cpu_headroom_guard_since is None:
                            snv_cpu_headroom_guard_since = time.time()
                    if (
                        snv_headroom_guard_for_cycle
                        and pending_snv_make_examples
                        and task.runner_key not in ("snv_make_examples", "snv_call_variants")
                        and threads_req > 0
                    ):
                        now_ts = time.time()
                        prev = last_block_log.get(tid)
                        should_log = False
                        if prev is None:
                            should_log = True
                        else:
                            prev_reason, prev_ts = prev
                            if prev_reason != "cpu_headroom_guard" or (now_ts - prev_ts) >= 30.0:
                                should_log = True
                        if should_log:
                            _write_engine_log(
                                run_dir,
                                (
                                    f"{tid} queued_due_to_cpu_headroom_guard: pending_snv_make_examples={pending_snv_make_examples!r}; "
                                    f"running threads={sum_threads}, mem_gb={sum_mem}, gpu={sum_gpu}, io={sum_io}; "
                                    f"budgets threads={cpu_budget}, mem_gb={ram_budget}, gpu={GPU_BUDGET}, io={IO_BUDGET}"
                                ),
                            )
                            last_block_log[tid] = ("cpu_headroom_guard", now_ts)
                        continue
                    if blocked_reasons:
                                                                                        
                                                                           
                        reason_sig = "/".join(sorted(blocked_reasons))
                        now_ts = time.time()
                        prev = last_block_log.get(tid)
                        should_log = False
                        if prev is None:
                            should_log = True
                        else:
                            prev_reason, prev_ts = prev
                            if prev_reason != reason_sig or (now_ts - prev_ts) >= 30.0:
                                should_log = True
                        if should_log:
                            _write_engine_log(
                                run_dir,
                                (
                                    f"{tid} queued: budgets exceeded ({reason_sig}). "
                                    f"requested threads={threads_req}, mem_gb={mem}, gpu={gpu_req}, io={io_req}; "
                                    f"running threads={sum_threads}, mem_gb={sum_mem}, gpu={sum_gpu}, io={sum_io}; "
                                    f"budgets threads={cpu_budget}, mem_gb={ram_budget}, "
                                    f"gpu={GPU_BUDGET}, io={IO_BUDGET}"
                                ),
                            )
                            last_block_log[tid] = (reason_sig, now_ts)
                        continue
                    if task.runner_key == "snv_make_examples" and examples_ahead >= MAX_SNV_EXAMPLES_AHEAD:
                        continue
                                        
                    planned_sig = planned_sigs.get(tid)
                    cache_disabled = os.environ.get("HIFIRUNNER_DISABLE_CACHE", "").lower() in ("1", "true", "yes")
                    if not cache_disabled and planned_sig and is_task_up_to_date(run_dir, task, planned_sig):
                        state.tasks[tid].state = "SKIPPED_CACHED"
                        _update_estimated_remaining(state, manifest, graph, run_dir)
                        write_run_state(run_dir, state)
                        for nxt in succs.get(tid, set()):
                            preds[nxt].discard(tid)
                            if not preds[nxt]:
                                ready.append(nxt)
                        if tid in ready:
                            ready.remove(tid)
                        continue
                                                                                                  
                    if task.runner_key == "mtdna":
                        extract_tid = f"mtdna_extract__{task.scope_key or ''}"
                        ex_st = state.tasks.get(extract_tid)
                        if ex_st and ex_st.state == "SOFT_FAIL":
                            finished = _utc_now_iso()
                            started = ex_st.finished_utc or finished
                            soft_reason = (
                                ex_st.failure_reason
                                or ex_st.error
                                or "mtDNA extract was skipped (no mitochondrial contig in BAM)."
                            )
                            state.tasks[tid].state = "SOFT_FAIL"
                            state.tasks[tid].failure_reason = soft_reason
                            state.tasks[tid].error = soft_reason
                            state.tasks[tid].started_utc = started
                            state.tasks[tid].finished_utc = finished
                            state.tasks[tid].exit_code = 0
                            state.tasks[tid].progress_pct = 100.0
                            try:
                                runner_spec_m = _apply_docker_memory_limit(
                                    render_runner_spec(task, manifest, spec, run_dir),
                                    task,
                                )
                                meta_cmd = list(runner_spec_m.command)
                                meta_cwd = _resolve_host_cwd(runner_spec_m, run_dir)
                            except Exception:
                                runner_spec_m = RunnerSpec(
                                    backend="none",
                                    image=None,
                                    command=[],
                                    mounts=[],
                                    workdir=str(run_dir),
                                    env={},
                                    run_root=str(run_dir),
                                )
                                meta_cmd = []
                                meta_cwd = str(run_dir)
                            _write_engine_log(
                                run_dir,
                                f"{tid} SOFT_FAIL (mtdna skipped: upstream {extract_tid} soft-failed)",
                            )
                            _write_task_meta(
                                run_dir,
                                task,
                                runner_spec_m,
                                meta_cmd,
                                meta_cwd,
                                0,
                                started,
                                finished,
                                "soft_fail",
                                None,
                                failure_reason=soft_reason,
                            )
                            task_sig = planned_sigs.get(tid) or task_sigs.get(tid) or ""
                            write_done_sentinel(run_dir, task, task_sig)
                            _update_estimated_remaining(state, manifest, graph, run_dir)
                            write_run_state(run_dir, state)
                            for nxt in succs.get(tid, set()):
                                preds[nxt].discard(tid)
                                if not preds[nxt]:
                                    if state.tasks.get(nxt) and state.tasks[nxt].state in ("CANCELLED", "BLOCKED"):
                                        continue
                                    ready.append(nxt)
                            if tid in ready:
                                ready.remove(tid)
                            continue
                    if runtime.dry_run and task.runner_key != "validate_inputs":
                        try:
                            runner_spec = _apply_docker_memory_limit(
                                render_runner_spec(task, manifest, spec, run_dir),
                                task,
                            )
                            created_dirs = _preflight_task_paths(task, run_dir)
                            if created_dirs:
                                _write_engine_log(
                                    run_dir,
                                    f"{tid} preflight: created output dirs " + ", ".join(str(p) for p in created_dirs),
                                )
                            else:
                                _write_engine_log(run_dir, f"{tid} preflight: output dirs already existed")
                        except Exception as exc:
                            _write_sv_early_stderr(run_dir, task, exc, "preflight_dry_run")
                            state.tasks[tid].state = "ERROR"
                            state.tasks[tid].error = str(exc)
                            state.overall_state = "ERROR"
                            write_run_state(run_dir, state)
                            return state
                        dry_argv = build_runner_command(runner_spec)
                        dry_cwd = _resolve_host_cwd(runner_spec, run_dir)
                        started = _utc_now_iso()
                        resource_usage_logger.register_launch(
                            task_id=task.task_id,
                            module_name=task.module_name,
                            runner_key=task.runner_key,
                            scope_key=task.scope_key or "",
                            backend=runner_spec.backend,
                            requested_threads=int(task.resources.get("threads") or 1),
                            requested_mem_gb=int(task.resources.get("mem_gb") or 1),
                            requested_gpu=int(task.resources.get("gpu") or 0),
                            requested_io=int(task.resources.get("io") or 0),
                            launch_requested_utc=started,
                            command_argv=dry_argv,
                        )
                        state.tasks[tid].state = "RUNNING"
                        state.tasks[tid].started_utc = started
                        write_run_state(run_dir, state)
                        resource_usage_logger.mark_started(task.task_id, started_utc=started, pid=None)
                        stdout_path = run_dir / "logs" / "tasks" / f"{task.task_id}.stdout.log"
                        stderr_path = run_dir / "logs" / "tasks" / f"{task.task_id}.stderr.log"
                        stdout_path.parent.mkdir(parents=True, exist_ok=True)
                        stderr_path.parent.mkdir(parents=True, exist_ok=True)
                        stdout_path.write_text("DRY_RUN: " + " ".join(dry_argv) + "\n", encoding="utf-8")
                        stderr_path.write_text("", encoding="utf-8")
                        for out in task.outputs:
                            if "*" in out:
                                continue
                            out_path = _map_run_path(run_dir, out)
                            out_path.parent.mkdir(parents=True, exist_ok=True)
                            if not out_path.exists():
                                out_path.write_bytes(b"")
                        finished = _utc_now_iso()
                        state.tasks[tid].state = "DONE"
                        state.tasks[tid].finished_utc = finished
                        state.tasks[tid].exit_code = 0
                        state.tasks[tid].progress_pct = 100.0
                        _write_task_meta(
                            run_dir,
                            task,
                            runner_spec,
                            dry_argv,
                            dry_cwd,
                            0,
                            started,
                            finished,
                            "success",
                            None,
                        )
                        resource_usage_logger.mark_finished(
                            tid,
                            finished_utc=finished,
                            status="success",
                            exit_code=0,
                            termination_reason=None,
                        )
                        task_sig = planned_sigs.get(tid) or task_sigs.get(tid) or ""
                        write_done_sentinel(run_dir, task, task_sig)
                        _update_estimated_remaining(state, manifest, graph, run_dir)
                        write_run_state(run_dir, state)
                        for nxt in succs.get(tid, set()):
                            preds[nxt].discard(tid)
                            if not preds[nxt]:
                                ready.append(nxt)
                        ready.remove(tid)
                        continue
                    try:
                        submit_task(tid, pool)
                    except RuntimeError:
                        return state
                    if state.abort_run:
                        return state
                    ready.remove(tid)
                    scheduled.append(tid)
                    if task.runner_key == "snv_make_examples" and snv_cpu_headroom_guard_since is not None:
                        waited_s = max(0.0, time.time() - snv_cpu_headroom_guard_since)
                        _write_engine_log(
                            run_dir,
                            f"{tid} admitted_after_guard_release: waited_s={waited_s:.1f}",
                        )
                        snv_cpu_headroom_guard_since = None
                    sum_threads += threads_req
                    sum_mem += mem
                    sum_gpu += gpu_req
                    sum_io += io_req
                    if task.module_name in _EXCLUSIVE_MODULE_KEYS:
                        active_exclusive_modules.add(task.module_name)

                if not running:
                    if not ready:
                        break
                    continue

                done, _pending = wait(running.values(), return_when="FIRST_COMPLETED")
                for tid, fut in list(running.items()):
                    if fut in done:
                        result = fut.result()
                        running.pop(tid, None)
                        running_mem.pop(tid, None)
                        running_threads.pop(tid, None)
                        running_gpus.pop(tid, None)
                        running_io.pop(tid, None)
                        if result.status == "failed":
                            with lock:
                                if state.tasks.get(tid) and state.tasks[tid].state != "SOFT_FAIL":
                                    _cancel_downstream(tid, f"Cancelled after failure: {tid}")
                                    if runtime.fail_fast:
                                        _cancel_pending_tasks(tid, ready)
                                        return state
                        for nxt in succs.get(tid, set()):
                            preds[nxt].discard(tid)
                            if not preds[nxt]:
                                if state.tasks.get(nxt) and state.tasks[nxt].state in ("CANCELLED", "BLOCKED"):
                                    continue
                                ready.append(nxt)
    finally:
        try:
            resource_usage_logger.sample_running_tasks(force=True)
            resource_usage_logger.write_summary()
        except Exception:
            pass
        heartbeat.stop()
        heartbeat.join(timeout=2.0)
        observer.stop()
        observer.join(timeout=2.0)
        with _RUN_REGISTRY_LOCK:
            _RUN_STATE_BY_ID.pop(run_id, None)
            _RUN_OBSERVER_BY_ID.pop(run_id, None)
        _EXECUTOR.unregister_observer(run_id)
        try:
            aggregate_phasing_into_run_summary(run_dir, manifest)
        except Exception:
            pass
        try:
            aggregate_methylation_into_run_summary(run_dir, manifest)
        except Exception:
            pass
        try:
            aggregate_mtdna_into_run_summary(run_dir, manifest)
        except Exception:
            pass
        try:
            aggregate_cnv_into_run_summary(run_dir, manifest)
        except Exception:
            pass

    state.overall_state = "DONE"
    state.estimated_seconds_remaining = 0.0
    try:
        model_path = get_default_timing_model_path(run_dir)
        if model_path is not None:
            base_estimates = {
                t.task_id: estimate_task_seconds_for_task(manifest, t) for t in graph.nodes
            }
            ingest_performance_into_model(
                run_dir / "logs" / "performance.csv",
                (manifest or {}).get("workload_meta") or {},
                base_estimates,
                path=model_path,
            )
    except Exception:
        pass
    write_run_state(run_dir, state)
    return state
