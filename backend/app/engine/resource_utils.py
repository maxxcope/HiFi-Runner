
from __future__ import annotations

import os
from typing import Any

                                                               
try:
    import psutil
    _PSUTIL_AVAILABLE = True
except ImportError:
    _PSUTIL_AVAILABLE = False


                                                                       
CPU_RESERVE = 8                       
RAM_BUDGET = 240                                 
GPU_BUDGET = 1
                                                                                                         
IO_BUDGET = 4
MAX_SNV_EXAMPLES_AHEAD = 2                                                                                     

                                                                                   
RECOMMENDED_MAX_WORKERS = 64


                             
                        
                         
# Return detected logical CPU cores with a safe minimum.
def get_logical_cores() -> int:
    n = os.cpu_count()
    return max(1, n) if n is not None else 1


                          
                     
                      
# Return schedulable CPU threads after reserved headroom.
def get_cpu_budget() -> int:
                                                          
    return max(1, get_logical_cores() - CPU_RESERVE)


                          
                     
                      
# Return the configured RAM budget for task scheduling.
def get_ram_budget() -> int:
    return RAM_BUDGET


                                
                           
                            
# Read currently available system RAM in GiB when psutil is available.
def get_available_ram_gb() -> float:
    if not _PSUTIL_AVAILABLE:
        return 0.0
    try:
        mem = psutil.virtual_memory()
        return max(0.0, mem.available / (1024**3))
    except Exception:
        return 0.0


                                         
                                 
                                                       
# Compute a default thread count from core count, percentage, and cap.
def compute_smart_default_threads(pct: float = 0.5, cap: int = 32) -> int:
    cores = get_logical_cores()
    raw = int(cores * pct)
    return max(1, min(raw, cap))


                                                          
                                                                                        
TASK_RESOURCE_PROFILES: dict[str, tuple[int, int, int, int]] = {
                                  
                                                                                
    "align": (24, 64, 0, 1),                        
                                                                                                                  
                                                               
    "snv_make_examples": (32, 64, 0, 1),
                                                                                    
    "snv_call_variants": (8, 64, 1, 0),
    "snv_postprocess": (8, 96, 0, 0),
        
    "qc": (8, 8, 0, 0),
    "toolcheck": (1, 4, 0, 0),
        
                                                                                  
                                                                                    
                                                                                       
    "sv_discover": (16, 100, 0, 0),
    "sv_call": (16, 224, 0, 0),
    "sv_index": (16, 16, 0, 0),
    "sv_sawfish": (16, 32, 0, 0),
                                      
    "cnv": (16, 32, 0, 0),
    "tr": (16, 16, 0, 0),
    "phasing": (16, 96, 0, 0),
    "mtdna_extract": (4, 32, 0, 1),                  
    "mtdna": (8, 32, 0, 0),
    "compare": (8, 16, 0, 0),
    "report": (8, 16, 0, 0),
                 
    "methylation": (16, 64, 0, 1),                  
                               
    "validate_inputs": (1, 1, 0, 0),
    "ref_index": (1, 1, 0, 0),
}


                                     
                                
                                                                     
# Return the default resource tuple for a runner key.
def get_task_resource_profile(runner_key: str) -> tuple[int, int, int, int]:
                                                                  
    return TASK_RESOURCE_PROFILES.get(runner_key, (1, 1, 0, 0))


                                
                           
                                             
# Assemble a summary snapshot of runtime resource settings and capacity.
def get_system_resources() -> dict[str, Any]:
    return {
        "logical_cores": get_logical_cores(),
        "cpu_budget": get_cpu_budget(),
        "ram_budget": get_ram_budget(),
        "gpu_budget": GPU_BUDGET,
        "io_budget": IO_BUDGET,
        "available_ram_gb": round(get_available_ram_gb(), 2),
        "smart_default_threads": compute_smart_default_threads(pct=0.5, cap=32),
    }
