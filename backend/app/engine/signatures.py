from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from .call_variants_artifact import (
    CALL_VARIANTS_NUM_SHARDS_DEFAULT,
    is_call_variants_output_input,
    resolve_call_variants_output,
)
from .planner import TaskDef, TaskGraph
from .renderers import render_runner_spec
from .spec_models import SpecBundle


                        
                                               
                                          
# Return UTC timestamp text used in signature metadata files.
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                                
                        
                                                   
# Compute a deterministic hash for the frozen manifest payload.
def compute_manifest_sha(manifest: dict[str, Any]) -> str:
    raw = json.dumps(manifest, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


                      
                                             
                                                                   
# Build a compact signature record for one task input path.
def _input_sig(path: Path, run_dir: Path) -> dict[str, Any]:
    if not path.exists():
        try:
            rel = path.relative_to(run_dir)
            return {"path": str(rel), "exists": False}
        except Exception:
            return {"path": str(path), "exists": False}
    try:
        rel = path.relative_to(run_dir)
    except Exception:
        rel = None
    if rel is not None:
        return {"path": str(rel), "exists": True}
    st = path.stat()
    return {"path": str(path), "exists": True, "size": st.st_size, "mtime": int(st.st_mtime)}


                              
                     
                                                                 
# Normalize run-dir dependent command strings before hashing.
def _normalize_command(command: list[str] | str, run_dir: Path) -> list[str] | str:
    run_root = str(run_dir)

                     
                                            
                                                  
    def _norm(value: str) -> str:
        return value.replace(run_root, "<RUN_DIR>")

    if isinstance(command, list):
        return [_norm(part) for part in command]
    return _norm(command)


                                   
                           
                                                      
# Compute per-task signatures from params, inputs, resources, and runner spec.
def compute_task_signatures(manifest: dict[str, Any], graph: TaskGraph, spec: SpecBundle, run_dir: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    ref_sig = (manifest.get("reference") or {}).get("ref_header_sig") or ""
    for task in graph.nodes:
        runner = render_runner_spec(task, manifest, spec, run_dir)
        runner_command = _normalize_command(runner.command, run_dir)
        input_sigs: list[dict[str, Any]] = []
        for p in task.inputs:
            if not p:
                continue
            path = Path(p)
            if not path.is_absolute():
                path = run_dir / p
            input_sigs.append(_input_sig(path, run_dir))
        payload = {
            "module_name": task.module_name,
            "runner_key": task.runner_key,
            "params": task.params,
            "resources": task.resources,
            "inputs": input_sigs,
            "outputs": task.outputs,
            "ref_header_sig": ref_sig,
            "runner_image": runner.image,
            "runner_command": runner_command,
            "spec_versions": {
                "contract_version": spec.modules.contract_version,
                "schema_version": spec.modules.schema_version,
            },
        }
        if os.environ.get("DEBUG_TASK_SIGNATURES") == "1":
            debug_task = os.environ.get("DEBUG_TASK_SIGNATURES_TASK_ID")
            if not debug_task or debug_task == task.task_id:
                print(f"signature_payload:{task.task_id}:{json.dumps(payload, sort_keys=True)}")
        raw = json.dumps(payload, sort_keys=True)
        out[task.task_id] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return out


                              
                                                      
                                                             
# Return the sentinel file path that marks a completed task.
def done_sentinel_path(run_dir: Path, task_id: str) -> Path:
    return run_dir / "_internal" / "done" / f"{task_id}.json"


                               
                       
                                                    
# Persist completion metadata used for cache reuse checks.
def write_done_sentinel(run_dir: Path, task: TaskDef, task_sig: str) -> None:
    path = done_sentinel_path(run_dir, task.task_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "task_id": task.task_id,
        "signature": task_sig,
        "outputs": task.outputs,
        "created_at": _utc_now_iso(),
    }
    raw = json.dumps(payload, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(raw)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


                              
                         
                                                                       
# Check whether cached task outputs still match the current signature.
def is_task_up_to_date(run_dir: Path, task: TaskDef, task_sig: str) -> bool:
    path = done_sentinel_path(run_dir, task.task_id)
    if not path.exists():
        return False
    try:
        done = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    if done.get("signature") != task_sig:
        return False
    outputs = done.get("outputs")
    if not isinstance(outputs, list):
        return False
    num_shards = int((task.params or {}).get("call_variants_num_shards") or CALL_VARIANTS_NUM_SHARDS_DEFAULT)
    for out in outputs:
        if not isinstance(out, str) or not out:
            return False
        if is_call_variants_output_input(out):
            try:
                resolved = resolve_call_variants_output(run_dir, out, num_shards=num_shards)
            except ValueError:
                return False
            if not resolved.satisfied:
                return False
            continue
        out_path = Path(out)
        if not out_path.is_absolute():
            out_path = run_dir / out
        if not out_path.exists():
            return False
    return True


                                 
                         
                                                   
# Write all task signatures for the current planned graph.
def write_task_signatures(run_dir: Path, sigs: dict[str, str]) -> None:
    out = run_dir / "_internal" / "task_signatures.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sigs, indent=2) + "\n", encoding="utf-8")


                                
                        
                                         
# Load task signatures from disk for cache checks and diagnostics.
def load_task_signatures(run_dir: Path) -> dict[str, str]:
    path = run_dir / "_internal" / "task_signatures.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("task_signatures.json must contain a dict.")
    return {str(k): str(v) for k, v in data.items()}
