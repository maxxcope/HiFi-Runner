
from __future__ import annotations

import csv
import json
import logging
import os
import socket
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

                                                                                                                     
_TIMING_MODEL_DIR = Path(__file__).resolve().parent.parent / "data"
TIMING_MODEL_PATH = _TIMING_MODEL_DIR / "timing_model.json"

MAX_SAMPLES_PER_KEY = 50
BUCKETS_GB = (5.0, 20.0, 50.0)                           


                        
                                               
                                       
# Return UTC timestamp text for timing-model metadata.
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                   
                                          
                                                    
# Compute the median value for a list of floats.
def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


                                         
                                    
                                                    
# Resolve the per-host timing model path for this run family.
def get_default_timing_model_path(run_dir: Path | None) -> Path | None:
    if run_dir is None:
        return None
    try:
        from .. import resource_utils                                        
        hostname = socket.gethostname() or "localhost"
        cpu = resource_utils.get_cpu_budget()
        gpu = resource_utils.GPU_BUDGET
                                                                              
        name = f"{hostname}_{cpu}_{gpu}.json"
        return (run_dir.parent / "timing_models" / name).resolve()
    except Exception:
        return None


                               
                                                      
                                                                             
# Select the timing-model variant key for runner/gpu combinations.
def _runner_key_variant(runner_key: str, gpu: int) -> str:
    if runner_key == "snv_call_variants" and gpu == 1:
        return "snv_call_variants_gpu"
    return runner_key


                      
              
                            
# Load a timing model from disk, returning an empty model on failure.
def load_model(path: Path | None = None) -> dict[str, Any]:
    if path is None:
        return {}
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


                      
              
                                          
# Save a timing model atomically.
def save_model(model: dict[str, Any], path: Path | None = None) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(model, indent=2) + "\n"
        tmp = path.parent / (path.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)
    except OSError as e:
        logger.debug("Could not write timing model to %s: %s; continuing with scaling=1.0", path, e)


                                      
                              
# Derive per-runner scaling factors from observed performance logs.
def compute_within_run_scaling(
    performance_csv_path: Path,
    base_estimates: dict[str, float],
) -> dict[str, float]:
    if not performance_csv_path.exists():
        return {}
    ratios: dict[str, list[float]] = {}
    try:
        with performance_csv_path.open(newline="", encoding="utf-8") as f:
            r = csv.DictReader(f)
            if not r.fieldnames or "task_id" not in r.fieldnames:
                return {}
            for row in r:
                tid = row.get("task_id", "")
                runner_key = row.get("runner_key", "")
                runtime_str = row.get("runtime_sec", "")
                base = base_estimates.get(tid)
                if base is None or base <= 0:
                    continue
                try:
                    actual = float(runtime_str)
                except (ValueError, TypeError):
                    continue
                                                                                               
                                                                  
                variant = runner_key
                if variant not in ratios:
                    ratios[variant] = []
                ratios[variant].append(actual / base)
    except Exception:
        return {}
    out: dict[str, float] = {}
    for variant, vals in ratios.items():
        out[variant] = _median(vals)
    return out


                                
                           
# Resolve the multiplier used to scale heuristic runtime estimates.
def get_scaling_for_task(
    runner_key: str,
    gpu: int,
    within_run_scaling: dict[str, float],
    persistent_model: dict[str, Any],
) -> float:
    variant = _runner_key_variant(runner_key, gpu)
    k = within_run_scaling.get(variant)
    if k is not None and k > 0:
        return k
                                                                                     
                                                                     
    entry = persistent_model.get(variant) or persistent_model.get(runner_key)
    if isinstance(entry, dict):
        m = entry.get("multiplier")
        if m is not None and isinstance(m, (int, float)) and m > 0:
            return float(m)
    return 1.0


                                         
                                 
# Ingest current run performance samples into the persistent timing model.
def ingest_performance_into_model(
    performance_csv_path: Path,
    workload_meta: dict[str, Any],
    base_estimates: dict[str, float],
    path: Path | None = None,
) -> None:
    if not performance_csv_path.exists():
        return
    model = load_model(path)
                                                                                                                                           
    samples_meta = (workload_meta or {}).get("samples") or {}
    task_input_gb: dict[str, float] = {}

                                      
                                 
                                                                 
    # Compute sample input size in GiB for scope-based model updates.
    def get_input_gb_for_scope(scope_key: str) -> float:
        s = samples_meta.get(scope_key) or {}
        bam = s.get("bam_file_size_bytes") or 0
        return bam / (1024.0**3)

    try:
        with performance_csv_path.open(newline="", encoding="utf-8") as f:
            r = csv.DictReader(f)
            if not r.fieldnames:
                return
            for row in r:
                tid = row.get("task_id", "")
                runner_key = row.get("runner_key", "")
                scope = row.get("scope_key", "")
                runtime_str = row.get("runtime_sec", "")
                base = base_estimates.get(tid)
                if base is None or base <= 0:
                    continue
                try:
                    actual = float(runtime_str)
                except (ValueError, TypeError):
                    continue
                                                                        
                ratio = actual / base
                input_gb = get_input_gb_for_scope(scope)
                                                                                                          
                variant = runner_key
                if variant not in model:
                    model[variant] = {"samples": [], "count": 0, "last_updated_utc": _utc_now_iso()}
                entry = model[variant]
                samples = entry.get("samples") or []
                samples.append({"runtime_sec": actual, "input_gb": input_gb, "ratio": ratio})
                if len(samples) > MAX_SAMPLES_PER_KEY:
                    samples = samples[-MAX_SAMPLES_PER_KEY:]
                entry["samples"] = samples
                ratios = [s["ratio"] for s in samples]
                entry["multiplier"] = _median(ratios)
                entry["count"] = len(samples)
                entry["last_updated_utc"] = _utc_now_iso()
    except Exception:
        return
    save_model(model, path)
