from __future__ import annotations

"""
Central resource policy for HiFiRunner.

This module is the single source of truth for:
- KH-compute "sweet spot" per-runner resources (threads, mem_gb, gpu, io)
- How module-level thread settings are materialized into the manifest
- How task-level resources are resolved at planning time

Key constraints:
- Normal runs MUST ignore run.threads_per_task for fixed-profile modules.
- Threads/mem/gpu/io defaults MUST come from this policy table.
- snv_call_variants resources depend on use_gpu:
  * use_gpu=true  -> gpu=1, threads=8
  * use_gpu=false -> gpu=0, threads=16 (documented choice)
- Optional dev overrides (run.threads_per_task, module threads, task threads)
  are only honored when HIFIRUNNER_DEV_OVERRIDES=1.
"""

import os
from typing import Any, Mapping

from .resource_utils import compute_smart_default_threads, get_task_resource_profile


                                                                  
_DEV_OVERRIDE_ENV = "HIFIRUNNER_DEV_OVERRIDES"


                                 
                                                         
                                
# Check whether developer resource overrides are enabled in the environment.
def dev_overrides_enabled() -> bool:
    raw = (os.getenv(_DEV_OVERRIDE_ENV) or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


                                                                              
                                                                          
FIXED_PROFILE_MODULES = frozenset(
    {
        "align",
        "snv",
        "sv",
        "qc",
        "toolcheck",
        "cnv",
        "tr",
        "phasing",
        "methylation",
        "mtdna",
        "compare",
    }
)

                                                                             
_MODULE_CANONICAL_RUNNER: dict[str, str] = {
    "align": "align",
    "snv": "snv_make_examples",                                         
    "sv": "sv_discover",
    "qc": "qc",
    "toolcheck": "toolcheck",
    "cnv": "cnv",
    "tr": "tr",
    "phasing": "phasing",
    "methylation": "methylation",
    "mtdna": "mtdna",
    "compare": "compare",
}


                                   
                                                           
                                                       
# Map a module key to the runner key used for profile defaults.
def module_canonical_runner(module_key: str) -> str | None:
    return _MODULE_CANONICAL_RUNNER.get(module_key)


                                                                
                                                                   
SNV_CALL_VARIANTS_CPU_THREADS = 16


                                  
                          
# Resolve effective module threads and whether the value was auto-derived.
def resolve_module_threads(
    module_key: str,
    run_cfg: Mapping[str, Any] | None,
    module_cfg: Mapping[str, Any] | None,
    *,
    auto_pct: float = 0.50,
    auto_cap: int = 32,
) -> tuple[int, bool]:
    run_cfg = run_cfg or {}
    module_cfg = module_cfg or {}
    dev = dev_overrides_enabled()

                              
    explicit_threads = module_cfg.get("threads")
    run_threads = run_cfg.get("threads_per_task")

    if module_key in FIXED_PROFILE_MODULES:
        runner_key = module_canonical_runner(module_key) or module_key
        profile_threads, _mem, _gpu, _io = get_task_resource_profile(runner_key)

                                                                      
                                                                                     
        threads = int(profile_threads)
        threads_auto = False

        if dev:
                                                                               
                                                                     
            if explicit_threads not in (None, 0):
                threads = int(explicit_threads)
                threads_auto = False
            elif run_threads not in (None, 0):
                threads = int(run_threads)
                threads_auto = False

        return threads, threads_auto

                                                                          
                                                          
    if dev and explicit_threads not in (None, 0):
        return int(explicit_threads), False

    threads = compute_smart_default_threads(pct=auto_pct, cap=auto_cap)
    return int(threads), True


                                  
                          
# Resolve task-level threads, memory, GPU, and IO for scheduling and launch.
def resolve_task_resources(
    runner_key: str,
    run_cfg: Mapping[str, Any] | None,
    module_cfg: Mapping[str, Any] | None,
    task_params: Mapping[str, Any] | None,
) -> dict[str, int]:
    run_cfg = run_cfg or {}
    module_cfg = module_cfg or {}
    task_params = task_params or {}
    dev = dev_overrides_enabled()

                                              
    base_threads, base_mem, base_gpu, base_io = get_task_resource_profile(runner_key)
    threads = int(base_threads)
    mem_gb = int(base_mem)
    gpu = int(base_gpu)
    io = int(base_io)

                                                              
    if runner_key == "snv_call_variants":
                                                                                    
        if "use_gpu" in task_params:
            use_gpu = bool(task_params.get("use_gpu"))
        else:
            use_gpu = bool(module_cfg.get("use_gpu"))

        if use_gpu:
                                                      
                                                     
            gpu = 1
            threads = int(base_threads)
        else:
                                                              
                                                        
            gpu = 0
            threads = SNV_CALL_VARIANTS_CPU_THREADS

    if dev:
                                                                              
                                            
        override_threads = (
            task_params.get("threads")
            or module_cfg.get("threads")
            or run_cfg.get("threads_per_task")
        )
        if override_threads not in (None, 0):
            threads = int(override_threads)

        override_mem = (
            task_params.get("mem_gb")
            or module_cfg.get("mem_gb")
            or run_cfg.get("mem_gb")
        )
        if override_mem not in (None, 0):
            mem_gb = int(override_mem)

                                                                
        if "gpu" in task_params and task_params.get("gpu") is not None:
            gpu = int(task_params.get("gpu"))                          
        if "io" in task_params and task_params.get("io") is not None:
            io = int(task_params.get("io"))                          

    return {
        "threads": int(threads),
        "mem_gb": int(mem_gb),
        "gpu": int(gpu),
        "io": int(io),
    }

