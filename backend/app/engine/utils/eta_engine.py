
from __future__ import annotations

import calendar
import logging
import time
from pathlib import Path
from typing import Any

from ..resource_utils import (
    get_cpu_budget,
    get_ram_budget,
    GPU_BUDGET,
    IO_BUDGET,
    MAX_SNV_EXAMPLES_AHEAD,
)
from .timing_heuristics import estimate_task_seconds_for_task, get_input_gb_for_task
from .timing_model import (
    load_model,
    compute_within_run_scaling,
    get_scaling_for_task,
    get_default_timing_model_path,
)

logger = logging.getLogger(__name__)

                                                                 
_last_cap_warn_by_run: dict[str, float] = {}
_CAP_WARN_COOLDOWN_SEC = 60.0

                                                                                                                           
DEFAULT_ITERATION_LIMIT = 5000


                      
             
                                         
# Parse timestamp text from run state into epoch seconds.
def _parse_utc(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return float(calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")))
    except Exception:
        return None


                      
                                             
                                                        
# Resolve a reference "now" value to epoch seconds.
def _now_epoch(now_utc: str | float | None) -> float:
    if now_utc is None:
        return time.time()
    if isinstance(now_utc, (int, float)):
        return float(now_utc)
    return _parse_utc(str(now_utc)) or time.time()


                                       
                                                              
# Estimate remaining time for one task using scaling and elapsed runtime.
def _remaining_estimate_seconds(
    manifest: dict[str, Any],
    task: Any,
    state: Any,
    task_id: str,
    now_epoch: float,
    within_run_scaling: dict[str, float],
    persistent_model: dict[str, Any],
) -> float:
    ts = (state.tasks or {}).get(task_id)
    base_sec = estimate_task_seconds_for_task(manifest, task)
    resources = getattr(task, "resources", None) or {}
    gpu = int(resources.get("gpu") or 0)
    k = get_scaling_for_task(
        task.runner_key,
        gpu,
        within_run_scaling,
        persistent_model,
    )
    adjusted_base = base_sec * k
    if ts and ts.state in ("RUNNING", "LAUNCHING") and ts.started_utc:
        started = _parse_utc(ts.started_utc)
        if started is not None:
                                                                       
            elapsed = now_epoch - started
            return max(0.0, adjusted_base - elapsed)
    return adjusted_base


                               
                                                      
                                                                           
# Count make_examples tasks that are done before their call_variants task starts.
def _snv_examples_ahead(state: Any, graph: Any, sim_done: set[str]) -> int:
    count = 0
    for t in graph.nodes:
        if t.runner_key != "snv_make_examples":
            continue
        make_id = t.task_id
        call_id = make_id.replace("snv_make_examples", "snv_call_variants", 1)
        st_make = state.tasks.get(make_id) if state.tasks else None
        st_call = state.tasks.get(call_id) if state.tasks else None
        if not st_make or not st_call:
            continue
        make_done = (
            st_make.state in ("DONE", "SKIPPED_CACHED") or make_id in sim_done
        )
        call_started_or_done = st_call.state in (
            "RUNNING",
            "LAUNCHING",
            "DONE",
            "SKIPPED_CACHED",
        ) or call_id in sim_done
        if make_done and not call_started_or_done:
            count += 1
    return count


                            
                                                   
# Summarize which resource classes are currently blocking ready tasks.
def _blocked_reasons(
    sim_ready: set[str],
    sim_running: dict[str, float],
    remaining: dict[str, Any],
    remaining_sec: dict[str, float],
    cpu_budget: int,
    ram_budget: int,
    can_start_fn: Any,
    res_fn: Any,
) -> list[tuple[str, int]]:
    used = (
        sum(res_fn(tid)[0] for tid in sim_running),
        sum(res_fn(tid)[1] for tid in sim_running),
        sum(res_fn(tid)[2] for tid in sim_running),
        sum(res_fn(tid)[3] for tid in sim_running),
    )
                                                                     
    counts: dict[str, int] = {"cpu": 0, "mem": 0, "gpu": 0, "io": 0}
    for tid in sim_ready:
        if can_start_fn(tid, *used):
            continue
        th, mem, gpu, io = res_fn(tid)
        if used[0] + th > cpu_budget:
            counts["cpu"] += 1
        if used[1] + mem > ram_budget:
            counts["mem"] += 1
        if gpu > 0 and used[2] + gpu > GPU_BUDGET:
            counts["gpu"] += 1
        if io > 0 and used[3] + io > IO_BUDGET:
            counts["io"] += 1
    sorted_reasons = sorted(
        [(r, c) for r, c in counts.items() if c > 0],
        key=lambda x: -x[1],
    )
    return sorted_reasons[:3]


                               
                       
# Simulate remaining graph execution to estimate seconds to completion.
def compute_eta_seconds(
    manifest: dict[str, Any],
    graph: Any,
    state: Any,
    now_utc: str | float | None = None,
    run_dir: Path | None = None,
    iteration_limit: int = DEFAULT_ITERATION_LIMIT,
) -> float | None:
    try:
        now_epoch = _now_epoch(now_utc)
        tasks_by_id = {t.task_id: t for t in graph.nodes}
        preds: dict[str, set[str]] = {t.task_id: set() for t in graph.nodes}
        succs: dict[str, set[str]] = {t.task_id: set() for t in graph.nodes}
        for a, b in graph.edges:
            preds[b].add(a)
            succs[a].add(b)

                                                                                                           
        done_in_state = set()
        remaining: dict[str, Any] = {}
        for tid, ts in (state.tasks or {}).items():
            if ts.state in ("DONE", "SKIPPED_CACHED", "CANCELLED", "ERROR", "BLOCKED"):
                done_in_state.add(tid)
                continue
            if ts.state not in ("PENDING", "RUNNING", "LAUNCHING", "READY"):
                continue
            task = tasks_by_id.get(tid)
            if not task:
                continue
            remaining[tid] = task

        if not remaining:
            return 0.0

                                                                                                         
        within_run_scaling: dict[str, float] = {}
        persistent_model: dict[str, Any] = {}
        if run_dir:
            perf_path = run_dir / "logs" / "performance.csv"
            if perf_path.exists():
                base_estimates = {
                    t.task_id: estimate_task_seconds_for_task(manifest, t)
                    for t in graph.nodes
                }
                within_run_scaling = compute_within_run_scaling(perf_path, base_estimates)
            persistent_model = load_model(get_default_timing_model_path(run_dir))
        else:
            persistent_model = {}

                                                  
        cpu_budget = get_cpu_budget()
        ram_budget = get_ram_budget()
        remaining_sec: dict[str, float] = {}
        for tid, task in remaining.items():
            remaining_sec[tid] = _remaining_estimate_seconds(
                manifest,
                task,
                state,
                tid,
                now_epoch,
                within_run_scaling,
                persistent_model,
            )
                                                                               
            remaining_sec[tid] = max(0.01, remaining_sec[tid])

                            
                       
                                               
                                    
        # Return scheduling resources for one task id during simulation.
        def res(tid: str) -> tuple[int, int, int, int]:
            t = remaining.get(tid)
            if not t:
                return (1, 1, 0, 0)
            r = t.resources or {}
            return (
                int(r.get("threads") or 1),
                int(r.get("mem_gb") or 1),
                int(r.get("gpu") or 0),
                int(r.get("io") or 0),
            )

                                                                                                  
                                                                                                        
        sim_t = 0.0
        sim_running: dict[str, float] = {}                                            
        sim_done: set[str] = set()
        sim_ready: set[str] = set()

        for tid in remaining:
            if state.tasks.get(tid) and state.tasks[tid].state in ("RUNNING", "LAUNCHING"):
                started = _parse_utc(state.tasks[tid].started_utc)
                if started is not None:
                    sim_running[tid] = remaining_sec[tid]                                
            else:
                if not preds[tid] or all(p in done_in_state for p in preds[tid]):
                    sim_ready.add(tid)

                                                                                              
                                                                                              
        for tid in list(sim_running.keys()):
            sim_running[tid] = sim_t + remaining_sec[tid]

                             
                       
                                                                        
        # Check whether a task can be scheduled under current simulated usage.
        def can_start(tid: str, used_cpu: int, used_ram: int, used_gpu: int, used_io: int) -> bool:
            th, mem, gpu, io = res(tid)
            if used_cpu + th > cpu_budget:
                return False
            if used_ram + mem > ram_budget:
                return False
            if gpu > 0 and used_gpu + gpu > GPU_BUDGET:
                return False
            if io > 0 and used_io + io > IO_BUDGET:
                return False
            task = remaining.get(tid)
            if task and task.runner_key == "snv_make_examples":
                if _snv_examples_ahead(state, graph, sim_done) >= MAX_SNV_EXAMPLES_AHEAD:
                    return False
            return True

                                  
                                                          
                                                        
        def used_resources(running_ids: set[str]) -> tuple[int, int, int, int]:
            uc, ur, ug, ui = 0, 0, 0, 0
            for tid in running_ids:
                th, mem, gpu, io = res(tid)
                uc += th
                ur += mem
                ug += gpu
                ui += io
            return (uc, ur, ug, ui)

                                                                             
                                  
                                                          
                                             
        def ready_priority(tid: str) -> tuple[int, float, int]:
            t = remaining.get(tid)
            if not t:
                return (2, 0.0, 0)
            r = t.resources or {}
            gpu = 1 if r.get("gpu") else 0
                                                                                                
            return (0 if gpu else 1, -remaining_sec.get(tid, 0), -(r.get("threads") or 0))

        max_iter = iteration_limit
        it = 0
        while (sim_running or sim_ready) and it < max_iter:
            it += 1
            used = used_resources(set(sim_running.keys()))
                                                              
            started_any = True
            while started_any and sim_ready:
                started_any = False
                for tid in sorted(sim_ready, key=ready_priority):
                    if not can_start(tid, *used):
                        continue
                    sim_ready.discard(tid)
                    end_at = sim_t + remaining_sec[tid]
                    sim_running[tid] = end_at
                    th, mem, gpu, io = res(tid)
                    used = (used[0] + th, used[1] + mem, used[2] + gpu, used[3] + io)
                    started_any = True
                    break

            if not sim_running:
                break
                                        
            next_end = min(sim_running.values())
            sim_t = next_end
            for tid, end_at in list(sim_running.items()):
                if end_at <= sim_t:
                    del sim_running[tid]
                    sim_done.add(tid)
                    for nxt in succs.get(tid, set()):
                        if nxt in remaining and nxt not in sim_done:
                            if all(p in sim_done or p in done_in_state for p in preds[nxt]):
                                sim_ready.add(nxt)

                                                                                                 
        if it >= max_iter and (sim_running or sim_ready):
            run_id = getattr(state, "run_id", "") or ""
            now_epoch = time.time()
            should_log = True
            if run_id:
                last = _last_cap_warn_by_run.get(run_id, 0.0)
                if now_epoch - last < _CAP_WARN_COOLDOWN_SEC:
                    should_log = False
                else:
                    _last_cap_warn_by_run[run_id] = now_epoch
            if should_log:
                top_reasons = _blocked_reasons(
                    sim_ready, sim_running, remaining, remaining_sec,
                    cpu_budget, ram_budget, can_start, res,
                )
                logger.warning(
                    "ETA simulator hit iteration limit (run_id=%s run_dir=%s limit=%s "
                    "remaining_tasks=%s sim_ready=%s sim_running=%s top_blocked=%s); using fallback ETA",
                    run_id,
                    str(run_dir) if run_dir else "",
                    max_iter,
                    len(remaining),
                    len(sim_ready),
                    len(sim_running),
                    top_reasons,
                )
            try:
                fallback_eta = sum(
                    remaining_sec[tid]
                    for tid in (sim_ready | set(sim_running.keys()))
                )
                return max(0.0, round(fallback_eta, 1))
            except Exception:
                return None

        return max(0.0, round(sim_t, 1))
    except Exception:
        return None
