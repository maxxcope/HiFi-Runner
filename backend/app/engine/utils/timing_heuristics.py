
from __future__ import annotations

from pathlib import Path
from typing import Any

                                                                        
                                                                                       
TIMING_HEURISTICS: dict[str, tuple[float, float]] = {
    "align": (120.0, 95.0),                       
    "snv_make_examples": (300.0, 580.0),                     
    "snv_call_variants": (60.0, 45.0),              
    "snv_call_variants_gpu": (60.0, 20.0),                                          
    "snv_postprocess": (60.0, 15.0),
    "sv_discover": (180.0, 120.0),                            
    "sv_call": (120.0, 80.0),
    "tr": (60.0, 20.0),                             
    "phasing": (60.0, 40.0),                             
    "sv_sawfish": (120.0, 150.0),
    "qc": (60.0, 30.0),
    "mtdna_extract": (30.0, 20.0),
    "mtdna": (90.0, 40.0),
    "cnv": (60.0, 50.0),
    "methylation": (60.0, 60.0),
    "compare": (120.0, 0.0),
    "report": (60.0, 0.0),
    "ref_index": (10.0, 0.0),
    "validate_inputs": (5.0, 0.0),
    "toolcheck": (10.0, 0.0),
    "sv_index": (30.0, 0.0),
}


                        
                                                
                                        
# Apply a coarse size-dependent multiplier to runtime estimates.
def scale_factor(input_gb: float) -> float:
    if input_gb < 5.0:
        return 1.1
    if input_gb > 50.0:
        return 0.9
    return 1.0


                                 
                         
                                                          
# Estimate one task runtime from runner heuristics and input size.
def estimate_task_seconds(runner_key: str, input_gb: float) -> float:
    pair = TIMING_HEURISTICS.get(runner_key)
    if not pair:
        return 60.0           
    fixed, rate = pair
    sf = scale_factor(input_gb)
    return fixed + (input_gb * rate * sf)


                                          
                                  
# Estimate runtime for a specific task, including shard-aware adjustments.
def estimate_task_seconds_for_task(
    manifest: dict[str, Any],
    task: Any,
) -> float:
    runner_key = getattr(task, "runner_key", None) or (getattr(task, "params", None) or {}).get("runner_key") or ""
    input_gb = get_input_gb_for_task(manifest, task)
    params = getattr(task, "params", None) or {}
    if runner_key == "sv_discover":
                                                                                     
                                                                               
                                                
        region_count = int(params.get("sv_region_count") or 0)
        if region_count > 1:
                                                                           
            frac = 1.0 / float(region_count)
            shard_input_gb = max(0.0, input_gb * frac)
            fixed, rate = TIMING_HEURISTICS["sv_discover"]
                                                                                        
            fixed_total = fixed * 1.2
            shard_fixed = fixed_total * frac
            shard_rate = shard_input_gb * rate * scale_factor(shard_input_gb)
            return shard_fixed + shard_rate
    resources = getattr(task, "resources", None) or {}
    gpu = int(resources.get("gpu") or 0)
    if runner_key == "snv_call_variants" and gpu == 1:
        return estimate_task_seconds("snv_call_variants_gpu", input_gb)
    return estimate_task_seconds(runner_key, input_gb)


                                 
                            
                                                                      
# Resolve input-size estimate for one task scope from workload metadata.
def get_input_gb_for_task(manifest: dict[str, Any], task: Any) -> float:
    meta = (manifest or {}).get("workload_meta") or {}
    samples_meta = meta.get("samples") or {}
    scope = getattr(task, "scope_key", None) or (task.params or {}).get("scope_key") or ""

    if scope and scope in samples_meta:
        s = samples_meta[scope]
        bam_bytes = s.get("bam_file_size_bytes") or 0
        return bam_bytes / (1024.0 ** 3)
                                                          
    if samples_meta:
                                                                       
        max_bam = max((s.get("bam_file_size_bytes") or 0) for s in samples_meta.values())
        return max_bam / (1024.0 ** 3)
    return 0.0


                               
                       
# Estimate total runtime for the full graph under a simple concurrency factor.
def calculate_total_eta(
    manifest: dict[str, Any],
    graph: Any,
    concurrency_factor: float = 2.0,
) -> float:
    total_sec = 0.0
    for task in graph.nodes:
        input_gb = get_input_gb_for_task(manifest, task)
        total_sec += estimate_task_seconds(task.runner_key, input_gb)
    return total_sec / concurrency_factor if concurrency_factor > 0 else total_sec


                                   
                           
# Estimate remaining runtime from tasks still pending or running.
def calculate_remaining_eta(
    manifest: dict[str, Any],
    graph: Any,
    state: Any,
    concurrency_factor: float = 2.0,
) -> float:
    total_sec = 0.0
    tasks_by_id = {t.task_id: t for t in graph.nodes}
    for tid, ts in (state.tasks or {}).items():
        if ts.state not in ("PENDING", "RUNNING", "LAUNCHING"):
            continue
        task = tasks_by_id.get(tid)
        if not task:
            continue
        input_gb = get_input_gb_for_task(manifest, task)
        total_sec += estimate_task_seconds(task.runner_key, input_gb)
    return total_sec / concurrency_factor if concurrency_factor > 0 else total_sec
