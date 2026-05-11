from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
import errno
import gc
import threading
from pathlib import Path
from typing import Any

import psutil

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .models import RunConfig
from .engine.executor import RuntimeConfig, execute_run, kill_run
from .engine.manifest import freeze_manifest
from .engine.planner import TaskGraph, build_task_graph, write_task_graph
from .engine.signatures import compute_manifest_sha, compute_task_signatures, load_task_signatures, write_task_signatures
from .engine.artifact_list import get_module_artifact_entries
from .engine.spec_loader import load_spec_bundle
from .engine.state import init_run_state, load_run_state, write_run_state
from .run_layout import create_run_folder
from .yaml_min import dump_yaml
from .projects import (
    allowed_roots,
    build_catalog,
    browse_roots_required_message,
    delete_project,
    list_dir_entries,
    list_projects,
    project_dir,
    read_catalog,
    read_project_json,
    resolve_hifirunner_home,
    resolve_hifirunner_home_info,
    update_project_sources,
    validate_data_sources,
    create_project,
)
from .security.api_token import is_api_path, is_authorized_api_request
from .active_run import acquire_active_run_lock, get_active_run_status, release_active_run_lock


app = FastAPI(title="HiFiRunner Backend", version="0.1.0")
logger = logging.getLogger(__name__)

                                                                                      
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SPEC_DIR = _REPO_ROOT / "documentation"


                                 
                                                        
                                                   
# Warn when backend uses the repository-local home path.
def _warn_if_default_home() -> None:
    home, source = resolve_hifirunner_home_info()
    if source != "default":
        return
    warning_raw = (os.getenv("HIFIRUNNER_HOME_WARNING") or "").strip().lower()
    if warning_raw in ("0", "false"):
        return
    script = "./scripts/dev_backend.sh"
    message = (
        f"HIFIRUNNER_HOME is using repo-local default ({home}). "
        "Docker bind mounts may fail. Start backend with "
        f"HIFIRUNNER_HOME=/data1/HiFiRunner_home {script}"
    )
    strict = (os.getenv("HIFIRUNNER_STRICT_HOME") or "").lower() in ("1", "true", "yes")
    if strict:
        raise RuntimeError(message)
    logger.warning(message)


                                                     
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


                                     
                                                             
                                                                    
@app.middleware("http")
async def api_token_auth_middleware(request: Request, call_next):
    if is_api_path(request.url.path) and not is_authorized_api_request(request):
        return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
    return await call_next(request)


                                      
                                                             
                                                     
@app.on_event("startup")
# Validate startup home-path configuration once on boot.
def _startup_warn_default_home() -> None:
    _warn_if_default_home()


class ValidateResponse(BaseModel):
    ok: bool
    errors: list[str]


class ExportYamlResponse(BaseModel):
    yaml: str


class ReadRunYamlResponse(BaseModel):
    yaml: str


class CreateRunRequest(BaseModel):
    config: dict[str, Any]


class LaunchRunRequest(BaseModel):
    config: dict[str, Any] | None = None
    run_dir: str | None = None


class CreateRunResponse(BaseModel):
    run_id: str
    run_dir: str
                                                                                     
    resource_hints: dict[str, Any] | None = None


class RunStateResponse(BaseModel):
    run_state: dict[str, Any]


class ReadRunManifestResponse(BaseModel):
    manifest: dict[str, Any]


class ReadTaskGraphResponse(BaseModel):
    task_graph: dict[str, Any]


class ReadRunSummaryResponse(BaseModel):
    summary: dict[str, Any]


class ListRunsResponse(BaseModel):
    runs: list[dict[str, str]]


class ProjectCreateRequest(BaseModel):
    name: str
    description: str | None = None


class ProjectUpdateSourcesRequest(BaseModel):
    slug: str
    data_sources: dict[str, str | None]


class ProjectBuildCatalogRequest(BaseModel):
    slug: str


class ProjectDeleteRequest(BaseModel):
    slug: str


class RunDeleteRequest(BaseModel):
    run_dir: str
    output_root: str


                  
                                          
                    
@app.get("/api/health")
# Lightweight health probe used by UI and process checks.
def health() -> dict[str, str]:
    return {"status": "ok"}


def _active_run_conflict_http(status: dict[str, Any]) -> HTTPException:
    active = {
        "run_id": status.get("run_id"),
        "run_dir": status.get("run_dir"),
        "overall_state": status.get("overall_state"),
    }
    return HTTPException(
        status_code=409,
        detail={
            "code": "active_run_in_progress",
            "message": "Another run is already active. Attach to the active run monitor.",
            "active_run": active,
        },
    )


@app.get("/api/run/active")
def read_active_run() -> dict[str, Any]:
    return get_active_run_status()


                           
                   
                                   
@app.post("/api/validate", response_model=ValidateResponse)
# Validate incoming run configuration and return schema/spec errors.
def validate_config(payload: CreateRunRequest) -> ValidateResponse:
    try:
        cfg = RunConfig.model_validate(payload.config)
    except Exception as e:
        return ValidateResponse(ok=False, errors=[f"Schema parse error: {e}"])
    errs = cfg.validate_spec_rules()
    return ValidateResponse(ok=(len(errs) == 0), errors=errs)


                       
                                               
                                        
@app.post("/api/export/yaml", response_model=ExportYamlResponse)
# Export normalized run configuration as YAML.
def export_yaml(payload: CreateRunRequest) -> ExportYamlResponse:
    try:
        cfg = RunConfig.model_validate(payload.config)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Schema parse error: {e}")
                                                             
    y = dump_yaml(cfg.model_dump(mode="python")) + "\n"
    return ExportYamlResponse(yaml=y)


                      
              
                              
@app.post("/api/run/create", response_model=CreateRunResponse)
# Create a run directory and initial run metadata files.
def run_create(payload: CreateRunRequest) -> CreateRunResponse:
    try:
        cfg = RunConfig.model_validate(payload.config)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Schema parse error: {e}")
    errs = cfg.validate_spec_rules()
    if errs:
        raise HTTPException(status_code=400, detail={"errors": errs})

    cfg_obj = cfg.model_dump(mode="python")
    res = create_run_folder(cfg.run.output_root, cfg.run.name, cfg_obj)
    return CreateRunResponse(run_id=res["run_id"], run_dir=res["run_dir"])


                                         
                                                                
                                                                                  
# Extract per-module resource hints for UI display.
def _resource_hints_from_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    modules = manifest.get("modules") or {}
    hints: dict[str, Any] = {}
    for mod_key, mod_cfg in modules.items():
        if not isinstance(mod_cfg, dict):
            continue
        t = mod_cfg.get("threads")
        auto = mod_cfg.get("threads_auto", False)
        if t is not None:
            hints[mod_key] = {"threads": int(t), "threads_auto": bool(auto)}
    return hints


                        
                                               
                                                     
# Build all frozen artifacts needed before launch.
def _prepare_run(cfg: RunConfig) -> dict[str, Any]:
    cfg_obj = cfg.model_dump(mode="python")
    res = create_run_folder(cfg.run.output_root, cfg.run.name, cfg_obj)
    run_dir = Path(res["run_dir"])
    spec = load_spec_bundle(_SPEC_DIR)
    manifest = freeze_manifest(cfg, spec, run_dir, _SPEC_DIR)
    graph = build_task_graph(manifest, spec)
    task_sigs = compute_task_signatures(manifest, graph, spec, run_dir)
    write_task_graph(run_dir, graph)
    write_task_signatures(run_dir, task_sigs)
    state = init_run_state(manifest["run"]["run_id"], graph.nodes)
    write_run_state(run_dir, state)
    manifest_sha = compute_manifest_sha(manifest)
    resource_hints = _resource_hints_from_manifest(manifest)
    return {
        "run_id": manifest["run"]["run_id"],
        "run_dir": str(run_dir),
        "manifest": manifest,
        "graph": graph,
        "task_sigs": task_sigs,
        "manifest_sha": manifest_sha,
        "spec": spec,
        "resource_hints": resource_hints,
    }


                          
                                                 
                                                                        
# Resolve a run-relative file path with traversal protection.
def _safe_run_file(run_dir: str, rel_path: str) -> Path:
    d = Path(run_dir).expanduser()
    if not d.exists() or not d.is_dir():
        raise HTTPException(status_code=404, detail="run_dir not found")
    base = d.resolve()
    target = (d / rel_path).resolve()
    try:
                                                              
        target.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=400, detail="Requested path is outside run_dir")
    return target


                         
                                                
                                                        
# Resolve and validate the run directory path.
def _safe_run_dir(run_dir: str) -> Path:
    d = Path(run_dir).expanduser()
    if not d.exists() or not d.is_dir():
        raise HTTPException(status_code=404, detail="run_dir not found")
    return d.resolve()


                                    
                                                           
                                                                   
# Touch key files and force collection before deletion retries.
def _force_release_run_files(run_dir: Path) -> None:
    targets = ["run_manifest.json", "run_config.yaml"]
    for name in targets:
        path = run_dir / name
        try:
            if path.exists():
                with path.open("a", encoding="utf-8"):
                    pass
        except Exception:
            pass
    gc.collect()


                                    
                           
                                                                   
# Retry directory deletion to handle transient busy-file states.
def _delete_dir_with_retries(path: Path, attempts: int = 3, sleep_seconds: float = 1.5) -> None:
    last_exc: OSError | None = None
    for i in range(max(1, attempts)):
        try:
            shutil.rmtree(path, ignore_errors=False)
            return
        except OSError as exc:
                                                                             
            if exc.errno == errno.ENOENT:
                return
            last_exc = exc
            if exc.errno != errno.EBUSY:
                raise
            logger.warning("Delete busy attempt %s/%s for %s: %s", i + 1, attempts, path, exc)
            if i < attempts - 1:
                time.sleep(sleep_seconds)
    if last_exc is not None:
        raise last_exc


                                
                                                       
                                                                      
# Return the staging folder used for deferred run deletions.
def _pending_delete_root(output_root: Path) -> Path:
    return output_root / ".hifirunner_pending_delete"


                                   
                                                          
                                                                                   
# Move a run directory into pending-delete staging.
def _move_to_pending_delete(run_dir: Path, output_root: Path) -> Path:
    pending_root = _pending_delete_root(output_root)
    pending_root.mkdir(parents=True, exist_ok=True)
                                                                             
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    target = pending_root / f"{run_dir.name}__{stamp}"
    if target.exists():
        target = pending_root / f"{run_dir.name}__{stamp}_{os.getpid()}"
    run_dir.rename(target)
    return target


                                         
                                                                
                                                                                    
# Launch a background cleanup worker for staged deletions.
def _cleanup_pending_delete_async(path: Path, *, run_id: str) -> None:
                       
                                              
                                      
    def _worker() -> None:
                                                                                          
        try:
            kill_run(run_id)
        except Exception:
            pass
        try:
            _force_release_run_files(path)
        except Exception:
            pass
        try:
            _delete_dir_with_retries(path, attempts=10, sleep_seconds=3.0)
            logger.info("Pending delete cleanup succeeded: %s", path)
        except Exception as exc:
            logger.warning("Pending delete cleanup still busy for %s: %s", path, exc)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()


                       
                                              
                                                          
# Read the trailing lines of a text file efficiently.
def _tail_lines(path: Path, lines: int) -> str:
    if lines <= 0:
        return ""
    chunk = 4096
    data = b""
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        pos = handle.tell()
        while pos > 0 and data.count(b"\n") <= lines:
            read_size = chunk if pos >= chunk else pos
            pos -= read_size
            handle.seek(pos)
            data = handle.read(read_size) + data
    text = data.decode("utf-8", errors="replace")
    parts = text.splitlines()
    return "\n".join(parts[-lines:])


                             
                       
                                                             
# Filter files that should appear in the log browser.
def _is_log_candidate(name: str) -> bool:
    lower = name.lower()
    if lower.endswith(".log") or lower.endswith(".err"):
        return True
    if "stderr" in lower or "stdout" in lower:
        return True
    if lower.endswith(".json") and ("error" in lower or "state" in lower):
        return True
    return False


                      
                                             
                                                    
def _log_label(rel: str) -> str:
    parts = Path(rel).parts
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return parts[-1]


                                
                       
                                                                           
def _collect_log_sources(run_root: Path, max_files: int = 200) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    logs_root = run_root / "logs"
    if not logs_root.exists() or not logs_root.is_dir():
        return items
    for dirpath, _dirnames, filenames in os.walk(logs_root):
        for name in filenames:
            if not _is_log_candidate(name):
                continue
            abs_path = Path(dirpath) / name
            try:
                resolved = abs_path.resolve()
                resolved.relative_to(run_root)
            except Exception:
                continue
            rel = str(resolved.relative_to(run_root))
            items.append({"label": _log_label(rel), "rel": rel})
            if len(items) >= max_files:
                break
        if len(items) >= max_files:
            break

                         
                                                
                                                    
    def _priority(rel: str) -> tuple[int, str]:
        lower = rel.lower()
        if lower.startswith("logs/tasks/") or "/logs/tasks/" in lower:
            return (1, rel)
        if "stderr" in lower or lower.endswith(".err"):
            return (2, rel)
        if "stdout" in lower:
            return (3, rel)
        if lower.endswith(".log"):
            return (4, rel)
        return (5, rel)

    return sorted(items, key=lambda s: _priority(s["rel"]))


                             
                                                    
                                                                    
def _pick_default_log(run_root: Path, sources: list[dict[str, str]]) -> dict[str, str] | None:
    if not sources:
        return None
                      
                                             
                                                   
    def _mtime(rel: str) -> float:
        try:
            return (run_root / rel).stat().st_mtime
        except Exception:
            return 0.0
    stderr_like = [s for s in sources if "stderr" in s["rel"].lower() or "err" in s["rel"].lower()]
    log_like = [s for s in sources if s["rel"].lower().endswith(".log")]
    pool = stderr_like or log_like or sources
    return max(pool, key=lambda s: _mtime(s["rel"]))


                                  
                                                         
                                                                
def _last_error_from_state(run_root: Path) -> dict[str, str] | None:
    path = run_root / "run_state.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    tasks = data.get("tasks") or {}
    for tid, t in tasks.items():
        if (t or {}).get("state") == "ERROR":
            msg = (t or {}).get("error") or "Task failed."
            return {"stage": str(tid), "message": str(msg)}
    if str(data.get("overall_state") or "") == "ERROR":
        return {"stage": "run", "message": "Run failed."}
    return None


                             
                                                    
                                                           
def _tail_with_prefix(path: Path, label: str, lines: int) -> str:
    content = _tail_lines(path, lines)
    if not content:
        return f"----- {label} (tail {lines}) -----\n"
    prefixed = "\n".join([f"[{label}] {line}" for line in content.splitlines()])
    return f"----- {label} (tail {lines}) -----\n{prefixed}\n"


                                    
                                                           
                                                                      
def _error_task_stderr_files(run_root: Path) -> list[dict[str, str]]:
    path = run_root / "run_state.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    tasks = data.get("tasks") or {}
    out: list[dict[str, str]] = []
    for tid, t in tasks.items():
        if (t or {}).get("state") != "ERROR":
            continue
        rel = f"logs/tasks/{tid}.stderr.log"
        abs_path = run_root / rel
        if abs_path.exists() and abs_path.is_file():
            out.append({"label": f"{tid} stderr", "rel": rel})
    return out


                             
                                                    
def _pick_merged_logs(
    run_root: Path, sources: list[dict[str, str]], max_files: int
) -> list[dict[str, str]]:
    selected: list[dict[str, str]] = []
    engine_candidates = ["logs/engine.log"]
    for rel in engine_candidates:
        p = run_root / rel
        if p.exists() and p.is_file():
            selected.append({"label": _log_label(rel), "rel": rel})
            break
    error_stderr = _error_task_stderr_files(run_root)
    for item in error_stderr:
        if item["rel"] not in {s["rel"] for s in selected}:
            selected.append(item)

                      
                                             
                                                   
    def _mtime(rel: str) -> float:
        try:
            return (run_root / rel).stat().st_mtime
        except Exception:
            return 0.0

    stderr_like = [s for s in sources if "stderr" in s["rel"].lower() or s["rel"].lower().endswith(".err")]
    stdout_like = [s for s in sources if "stdout" in s["rel"].lower()]
    for item in sorted(stderr_like, key=lambda s: _mtime(s["rel"]), reverse=True):
        if item["rel"] in {s["rel"] for s in selected}:
            continue
        selected.append(item)
        if len(selected) >= max_files:
            return selected[:max_files]
    for item in sorted(stdout_like, key=lambda s: _mtime(s["rel"]), reverse=True):
        if item["rel"] in {s["rel"] for s in selected}:
            continue
        selected.append(item)
        if len(selected) >= max_files:
            return selected[:max_files]
    return selected[:max_files]


                      
              
                              
@app.post("/api/run/freeze", response_model=CreateRunResponse)
def run_freeze(payload: CreateRunRequest) -> CreateRunResponse:
    active = get_active_run_status()
    if active.get("active"):
        raise _active_run_conflict_http(active)
    try:
        cfg = RunConfig.model_validate(payload.config)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Schema parse error: {e}")
    errs = cfg.validate_spec_rules()
    if errs:
        raise HTTPException(status_code=400, detail={"errors": errs})
    res = _prepare_run(cfg)
    return CreateRunResponse(
        run_id=res["run_id"], run_dir=res["run_dir"], resource_hints=res.get("resource_hints")
    )


                      
              
                                  
@app.post("/api/run/launch", response_model=CreateRunResponse)
def run_launch(payload: LaunchRunRequest) -> CreateRunResponse:
    active = get_active_run_status()
    if active.get("active"):
        raise _active_run_conflict_http(active)

    cfg = None
    if payload.config is not None:
        try:
            cfg = RunConfig.model_validate(payload.config)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Schema parse error: {e}")
        errs = cfg.validate_spec_rules()
        if errs:
            raise HTTPException(status_code=400, detail={"errors": errs})

    if cfg is None:
        raise HTTPException(status_code=400, detail="config is required")

    from .engine.resource_utils import RECOMMENDED_MAX_WORKERS
    max_workers = int(cfg.run.max_workers or 0) or RECOMMENDED_MAX_WORKERS
    runtime = RuntimeConfig(
        max_workers=max_workers,
        fail_fast=bool(cfg.run.fail_fast),
        container_backend=cfg.containers.backend,
        allow_native=bool(cfg.containers.allow_native),
        dry_run=bool(cfg.run.dry_run),
    )
    if runtime.container_backend == "none" and not runtime.allow_native and not runtime.dry_run:
        raise HTTPException(
            status_code=400,
            detail=(
                "Execution engine is disabled/not implemented in this build. "
                "To run tasks, enable containers.allow_native or set containers.backend to docker/apptainer."
            ),
        )

    if payload.run_dir:
        run_dir = Path(payload.run_dir).expanduser()
        manifest_path = _safe_run_file(payload.run_dir, "run_manifest.json")
        graph_path = _safe_run_file(payload.run_dir, "_internal/task_graph.json")
        if not manifest_path.exists() or not graph_path.exists():
            raise HTTPException(
                status_code=400,
                detail="run_dir is missing a frozen manifest/task graph. Run /api/run/freeze first.",
            )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        graph = TaskGraph.model_validate(json.loads(graph_path.read_text(encoding="utf-8")))
        task_sigs = load_task_signatures(run_dir)
        spec = load_spec_bundle(_SPEC_DIR)
        manifest_sha = compute_manifest_sha(manifest)
        res = {
            "run_id": str((manifest.get("run") or {}).get("run_id") or run_dir.name),
            "run_dir": str(run_dir),
            "resource_hints": _resource_hints_from_manifest(manifest),
        }
    else:
        res = _prepare_run(cfg)
        manifest = res["manifest"]
        graph = res["graph"]
        task_sigs = res["task_sigs"]
        spec = res["spec"]
        manifest_sha = res["manifest_sha"]

    resource_hints = res.get("resource_hints")

    acquired, lock_status = acquire_active_run_lock(res["run_id"], res["run_dir"])
    if not acquired:
        raise _active_run_conflict_http(lock_status)

                   
                                          
                                    
    def _bg() -> None:
        try:
            execute_run(
                manifest,
                graph,
                spec,
                Path(res["run_dir"]),
                runtime,
                task_sigs,
                manifest_sha,
            )
        except Exception as e:
            state = load_run_state(Path(res["run_dir"]))
            state.overall_state = "ERROR"
            write_run_state(Path(res["run_dir"]), state)
            raise e
        finally:
            release_active_run_lock(run_id=res["run_id"], run_dir=res["run_dir"])

    import threading

    t = threading.Thread(target=_bg, daemon=True)
    try:
        t.start()
    except Exception:
        release_active_run_lock(run_id=res["run_id"], run_dir=res["run_dir"])
        raise

    return CreateRunResponse(
        run_id=res["run_id"], run_dir=res["run_dir"], resource_hints=resource_hints
    )


                                
                        
                                                   
@app.get("/api/run/config/yaml", response_model=ReadRunYamlResponse)
def read_run_config_yaml(run_dir: str) -> ReadRunYamlResponse:
    d = Path(run_dir).expanduser()
    p = d / "run_config.yaml"
    if not p.exists():
        raise HTTPException(status_code=404, detail="run_config.yaml not found in run_dir")
    try:
        return ReadRunYamlResponse(yaml=p.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read run_config.yaml: {e}")


                             
                     
                                      
@app.get("/api/run/manifest", response_model=ReadRunManifestResponse)
def read_run_manifest(run_dir: str) -> ReadRunManifestResponse:
    p = _safe_run_file(run_dir, "run_manifest.json")
    if not p.exists():
        raise HTTPException(status_code=404, detail="run_manifest.json not found in run_dir")
    try:
        manifest = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read run_manifest.json: {e}")

                                                                               
                                                                               
                                                      
    try:
        run_block = manifest.get("run") or {}
        desc = (run_block.get("description") or "").strip()
        if not desc:
            cfg_path = _safe_run_file(run_dir, "run_config.yaml")
            if cfg_path.exists():
                import yaml                                  

                cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
                cfg_run = cfg.get("run") or {}
                cfg_desc = str(cfg_run.get("description") or "").strip()
                if cfg_desc:
                    run_block = dict(run_block)
                    run_block["description"] = cfg_desc
                    manifest["run"] = run_block
    except Exception:
                                                     
        pass

    return ReadRunManifestResponse(manifest=manifest)


                               
                       
                                       
@app.get("/api/run/task_graph", response_model=ReadTaskGraphResponse)
def read_run_task_graph(run_dir: str) -> ReadTaskGraphResponse:
    p = _safe_run_file(run_dir, "_internal/task_graph.json")
    if not p.exists():
        raise HTTPException(status_code=404, detail="task_graph.json not found in run_dir")
    try:
        return ReadTaskGraphResponse(task_graph=json.loads(p.read_text(encoding="utf-8")))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read task_graph.json: {e}")


                            
                    
                                    
@app.get("/api/run/summary", response_model=ReadRunSummaryResponse)
def read_run_summary(run_dir: str) -> ReadRunSummaryResponse:
    d = _safe_run_dir(run_dir)
    p = d / "reports" / "summary.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="reports/summary.json not found in run_dir")
    try:
        return ReadRunSummaryResponse(summary=json.loads(p.read_text(encoding="utf-8")))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read reports/summary.json: {e}")


class GeneratePlotsRequest(BaseModel):
    run_dir: str


                              
                                                      
                                                
@app.post("/api/run/plots/generate")
def generate_run_plots(payload: GeneratePlotsRequest) -> dict[str, Any]:
    d = _safe_run_dir(payload.run_dir)
    manifest_path = d / "run_manifest.json"
    summary_path = d / "reports" / "summary.json"
    if not manifest_path.exists():
        raise HTTPException(status_code=404, detail="run_manifest.json not found in run_dir")
    if not summary_path.exists():
        raise HTTPException(
            status_code=400,
            detail="reports/summary.json not found. Run the report step first (or wait for the run to finish).",
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read manifest or summary: {e}")
    try:
        from .engine.plot_generation import generate_all_plots, MATPLOTLIB_REQUIRED_MSG
        logger.info("Generating plots for run_dir=%s", d)
        generate_all_plots(d, manifest, summary)
        return {"ok": True, "message": "Plots generated. Expand module cards to view."}
    except RuntimeError as e:
        if MATPLOTLIB_REQUIRED_MSG in str(e):
            raise HTTPException(
                status_code=503,
                detail="Plot generation requires matplotlib. Install it in the backend environment: pip install matplotlib",
            )
        logger.warning("Plot generation failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Plot generation failed: {e}")
    except Exception as e:
        logger.warning("Plot generation failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Plot generation failed: {e}")


                                
                        
                                                        
@app.get("/api/run/plots/index")
def read_run_plots_index(run_dir: str, sample_id: str, module_key: str) -> dict[str, Any]:
    if not sample_id.strip() or not module_key.strip():
        raise HTTPException(status_code=400, detail="sample_id and module_key required")
    rel = f"reports/plots/{sample_id}/{module_key}/index.json"
    p = _safe_run_file(run_dir, rel)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail="plots index not found for this sample and module")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read plots index: {e}")


                             
                     
                                                
@app.get("/api/run/artifact")
def read_run_artifact(run_dir: str, path: str):
    from fastapi.responses import FileResponse
    path = path.strip()
    if not path or ".." in path or path.startswith("/"):
        raise HTTPException(status_code=400, detail="Invalid path")
    p = _safe_run_file(run_dir, path)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    media_type = "application/octet-stream"
    suffix = p.suffix.lower()
    if suffix == ".png":
        media_type = "image/png"
    elif suffix == ".json":
        media_type = "application/json"
    return FileResponse(p, media_type=media_type)


class RunArtifactListResponse(BaseModel):
    run_dir: str
    module: str
    scope: str
    sample_id: str | None
    files: list[dict[str, str]]                                      


                                  
                          
                                                        
@app.get("/api/run/artifact-list", response_model=RunArtifactListResponse)
def read_run_artifact_list(
    run_dir: str,
    module: str,
    sample_id: str,
    scope: str = "all",
) -> RunArtifactListResponse:
    if not module.strip() or not sample_id.strip():
        raise HTTPException(status_code=400, detail="module and sample_id required")
    root = _safe_run_dir(run_dir)
    cohort_id: str | None = None
    try:
        manifest_path = root / "run_manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            cohort_id = (manifest.get("run") or {}).get("cohort_id")
    except Exception:
        pass
    try:
        spec = load_spec_bundle(_SPEC_DIR)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load spec: {e}")
    requested_scope = (scope or "all").strip().lower()
    if requested_scope not in {"all", "sample", "cohort", "run"}:
        raise HTTPException(status_code=400, detail="scope must be one of: all, sample, cohort, run")
    entries = get_module_artifact_entries(
        spec,
        root,
        module.strip(),
        sample_id.strip(),
        cohort_id,
        scope=requested_scope,
    )
    return RunArtifactListResponse(
        run_dir=run_dir,
        module=module.strip(),
        scope=requested_scope,
        sample_id=sample_id.strip(),
        files=entries,
    )


                                    
                            
@app.get("/api/run/artifact-bundle")
def read_run_artifact_bundle(
    run_dir: str,
    module: str,
    sample_id: str,
    scope: str = "all",
    paths: list[str] = Query(default=[]),
):
    from io import BytesIO
    import zipfile
    from fastapi.responses import StreamingResponse
    if not module.strip() or not sample_id.strip():
        raise HTTPException(status_code=400, detail="module and sample_id required")
    root = _safe_run_dir(run_dir)
    cohort_id = None
    try:
        manifest_path = root / "run_manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            cohort_id = (manifest.get("run") or {}).get("cohort_id")
    except Exception:
        pass
    try:
        spec = load_spec_bundle(_SPEC_DIR)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load spec: {e}")
    requested_scope = (scope or "all").strip().lower()
    if requested_scope not in {"all", "sample", "cohort", "run"}:
        raise HTTPException(status_code=400, detail="scope must be one of: all, sample, cohort, run")
    entries = get_module_artifact_entries(
        spec,
        root,
        module.strip(),
        sample_id.strip(),
        cohort_id,
        scope=requested_scope,
    )
    if not entries:
        raise HTTPException(status_code=404, detail="No artifact files found for this module and sample")
    allowed_paths = {e["path"] for e in entries}
    if paths:
        requested = set(p.strip() for p in paths if p.strip())
        invalid = requested - allowed_paths
        if invalid:
            raise HTTPException(status_code=400, detail=f"Invalid or not allowed path(s): {list(invalid)[:5]}")
        entries = [e for e in entries if e["path"] in requested]
        if not entries:
            raise HTTPException(status_code=400, detail="No selected paths exist")
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for e in entries:
            rel = e["path"]
            full = root / rel
            if full.exists() and full.is_file():
                zf.write(full, rel)
    buf.seek(0)
    mod = module.strip()
    sid = sample_id.strip()
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in f"{mod}_{sid}")
    if not safe_name.endswith(".zip"):
        safe_name = f"{safe_name}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


                          
                  
                                   
@app.get("/api/run/state", response_model=RunStateResponse)
def read_run_state(run_dir: str) -> RunStateResponse:
    d = Path(run_dir).expanduser()
    p = d / "run_state.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="run_state.json not found in run_dir")
    try:
        state = load_run_state(d)
        return RunStateResponse(run_state=state.model_dump())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read run_state.json: {e}")


                         
                 
@app.get("/api/run/logs")
def read_run_logs(
    run_dir: str,
    view: str | None = "merged",
    which: str | None = None,
    lines: int = 200,
    max_files: int = 8,
) -> dict[str, Any]:
    run_root = _safe_run_dir(run_dir)
    max_lines = max(1, min(int(lines or 200), 1000))
    max_files = max(1, min(int(max_files or 8), 20))
    sources = _collect_log_sources(run_root)
    selected = None
    log_tail = ""
    merged_tail = ""
    view_mode = "file" if view == "file" else "merged"

    if view_mode == "file":
        if which:
            rel = str(Path(which))
            if Path(rel).is_absolute():
                raise HTTPException(status_code=400, detail="which must be a relative path")
            target = (run_root / rel).resolve()
            try:
                target.relative_to(run_root)
            except ValueError:
                raise HTTPException(status_code=400, detail="Requested path is outside run_dir")
            if not target.exists() or not target.is_file():
                raise HTTPException(status_code=404, detail="Requested log not found")
            selected = {"label": _log_label(rel), "rel": rel}
        else:
            selected = _pick_default_log(run_root, sources)
        if selected:
            target = (run_root / selected["rel"])
            if target.exists() and target.is_file():
                log_tail = _tail_lines(target, max_lines)
    else:
        merged_files = _pick_merged_logs(run_root, sources, max_files)
        for item in merged_files:
            path = (run_root / item["rel"])
            if not path.exists() or not path.is_file():
                continue
            merged_tail += _tail_with_prefix(path, item["label"], max_lines)

    return {
        "server_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "run_dir": str(run_root),
        "view": view_mode,
        "log_sources": sources,
        "selected": selected,
        "log_tail": log_tail,
        "merged_tail": merged_tail,
        "last_error": _last_error_from_state(run_root),
    }


                                    
                                                           
                                                                
def _container_stats_for_run(run_root: Path) -> list[dict[str, Any]]:
    run_id = run_root.name
    if not run_id:
        return []
    try:
        proc = subprocess.run(
            ["docker", "ps", "-q", "--filter", f"label=hifirunner_run_id={run_id}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        ids = proc.stdout.strip().splitlines()
        if not ids:
            return []
                                                         
        status_by_id: dict[str, str] = {}
        proc_status = subprocess.run(
            ["docker", "ps", "--filter", f"label=hifirunner_run_id={run_id}", "--format", "{{.ID}}\t{{.Status}}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc_status.returncode == 0 and proc_status.stdout.strip():
            for line in proc_status.stdout.strip().splitlines():
                parts = line.split("\t", 1)
                if len(parts) >= 2:
                    status_by_id[parts[0].strip()] = parts[1].strip()
        proc2 = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.ID}}\t{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"] + ids,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc2.returncode != 0:
            return []
        result: list[dict[str, Any]] = []
        for line in proc2.stdout.strip().splitlines():
            parts = line.split("\t", 3)
            if len(parts) >= 4:
                cid = parts[0].strip()
                result.append({
                    "id": cid,
                    "name": parts[1].strip(),
                    "cpu_percent": parts[2].strip(),
                    "mem_usage": parts[3].strip(),
                    "uptime": status_by_id.get(cid, ""),
                })
        return result
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
        return []


                                
                                                       
                                               
def _system_load_average() -> list[float] | None:
    try:
        return list(os.getloadavg())
    except (AttributeError, OSError):
        return None


                            
                                                   
                                              
def _io_wait_percent() -> float | None:
    try:
        t1 = psutil.cpu_times()
        time.sleep(0.2)
        t2 = psutil.cpu_times()
    except Exception:
        return None
    try:
        total = (
            (t2.user - t1.user)
            + (t2.system - t1.system)
            + (t2.idle - t1.idle)
            + (getattr(t2, "iowait", 0) - getattr(t1, "iowait", 0))
            + (getattr(t2, "irq", 0) - getattr(t1, "irq", 0))
            + (getattr(t2, "softirq", 0) - getattr(t1, "softirq", 0))
            + (getattr(t2, "steal", 0) - getattr(t1, "steal", 0))
            + (getattr(t2, "guest", 0) - getattr(t1, "guest", 0))
            + (getattr(t2, "guest_nice", 0) - getattr(t1, "guest_nice", 0))
        )
        if total <= 0:
            return 0.0
        iowait_delta = getattr(t2, "iowait", 0) - getattr(t1, "iowait", 0)
        return round(100.0 * iowait_delta / total, 2)
    except Exception:
        return None


                       
                                              
                                         
def _gpu_vitals() -> dict[str, Any] | None:
    try:
        import pynvml
        pynvml.nvmlInit()
    except Exception:
        return None
    try:
        dev_count = pynvml.nvmlDeviceGetCount()
        if dev_count == 0:
            return None
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
        mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
        try:
            temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
        except Exception:
            temp = None
        pynvml.nvmlShutdown()
        total_mb = mem.total // (1024 * 1024)
        used_mb = mem.used // (1024 * 1024)
        if total_mb >= 1024:
            vram_display = f"{used_mb // 1024}GB / {total_mb // 1024}GB"
        else:
            vram_display = f"{used_mb}MB / {total_mb}MB"
        return {
            "utilization_percent": util.gpu,
            "vram_used_mb": used_mb,
            "vram_total_mb": total_mb,
            "vram_display": vram_display,
            "temperature_c": temp,
        }
    except Exception:
        try:
            import pynvml
            pynvml.nvmlShutdown()
        except Exception:
            pass
        return None


                          
                                                 
                                           
def _system_vitals() -> dict[str, Any]:
    cpu_percent = psutil.cpu_percent(interval=0.1)
    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    ram = {
        "total_gib": round(vm.total / (1024**3), 2),
        "used_gib": round(vm.used / (1024**3), 2),
        "available_gib": round(vm.available / (1024**3), 2),
        "percent_used": round(vm.percent, 1),
        "swap_total_gib": round(swap.total / (1024**3), 2),
        "swap_used_gib": round(swap.used / (1024**3), 2),
        "swap_percent_used": round(swap.percent, 1) if swap.total > 0 else 0,
    }
    gpu = _gpu_vitals()
    io_wait = _io_wait_percent()
    return {
        "cpu_percent": round(cpu_percent, 1),
        "ram": ram,
        "gpu": gpu,
        "disk_io_wait_percent": io_wait,
    }


                              
                      
                      
@app.get("/api/system/vitals")
def read_system_vitals() -> dict[str, Any]:
    return _system_vitals()


                                    
                            
                                            
@app.get("/api/run/container-stats")
def read_run_container_stats(run_dir: str) -> dict[str, Any]:
    run_root = _safe_run_dir(run_dir)
    containers = _container_stats_for_run(run_root)
    return {
        "run_dir": str(run_root),
        "containers": containers,
    }


                     
             
                                    
@app.get("/api/runs", response_model=ListRunsResponse)
def list_runs(output_root: str) -> ListRunsResponse:
    raw = (output_root or "").strip()
    if not raw:
        return ListRunsResponse(runs=[])
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = _REPO_ROOT / raw
    if not p.exists():
        return ListRunsResponse(runs=[])
    runs: list[dict[str, str]] = []
    for d in sorted([x for x in p.iterdir() if x.is_dir()], key=lambda x: x.name, reverse=True):
        mf = d / "run_manifest.json"
        if not mf.exists():
            continue
        mode = ""
        created = ""
        try:
            j = json.loads(mf.read_text(encoding="utf-8"))
            mode = str((j.get("run") or {}).get("mode", "")) if isinstance(j, dict) else ""
            created = str((j.get("run") or {}).get("created_utc", "")) if isinstance(j, dict) else ""
        except Exception:
            pass
        runs.append({"run_id": d.name, "path": str(d), "mode": mode, "created_utc": created})
    return ListRunsResponse(runs=runs)


                             
                     
                        
@app.get("/api/projects")
def list_projects_api() -> dict[str, Any]:
    home, home_source = resolve_hifirunner_home_info()
    return {"projects": list_projects(home)}


                              
                      
                                      
@app.post("/api/projects/create")
def create_project_api(payload: ProjectCreateRequest) -> dict[str, Any]:
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    home = resolve_hifirunner_home()
    proj = create_project(home, name, payload.description)
    return {"project": proj}


                            
                    
                                  
@app.get("/api/projects/read")
def read_project_api(slug: str) -> dict[str, Any]:
    home = resolve_hifirunner_home()
    try:
        proj = read_project_json(home, slug)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    proj_path = project_dir(home, slug)
    catalog_exists = (proj_path / "catalog.json").exists()
    return {"project": {**proj, "path": str(proj_path)}, "catalog_exists": catalog_exists}


                                      
                              
                                                        
@app.post("/api/projects/update_sources")
def update_project_sources_api(payload: ProjectUpdateSourcesRequest) -> dict[str, Any]:
    errs = validate_data_sources(payload.data_sources)
    if errs:
        raise HTTPException(status_code=400, detail={"errors": errs})
    home = resolve_hifirunner_home()
    try:
        proj = update_project_sources(home, payload.slug, payload.data_sources)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    proj_path = project_dir(home, payload.slug)
    return {"project": {**proj, "path": str(proj_path)}}


                             
                     
                                         
@app.post("/api/projects/build_catalog")
def build_catalog_api(payload: ProjectBuildCatalogRequest) -> dict[str, Any]:
    home = resolve_hifirunner_home()
    try:
        catalog = build_catalog(home, payload.slug)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {
        "catalog": catalog,
        "summary": {
            "items": len(catalog.get("items") or []),
            "missing_bai": len((catalog.get("issues") or {}).get("missing_bai") or []),
        },
    }


                            
                    
                                 
@app.get("/api/projects/catalog")
def read_catalog_api(slug: str) -> dict[str, Any]:
    home = resolve_hifirunner_home()
    try:
        catalog = read_catalog(home, slug)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"catalog": catalog}


                              
                      
                                                        
@app.post("/api/projects/delete")
def delete_project_api(payload: ProjectDeleteRequest) -> dict[str, Any]:
    slug = (payload.slug or "").strip()
    if not slug:
        raise HTTPException(status_code=400, detail="slug is required")
    home = resolve_hifirunner_home()
    try:
        delete_project(home, slug)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"deleted": slug}


                         
                 
                                 
@app.get("/api/fs/roots")
def list_fs_roots(slug: str) -> dict[str, Any]:
    home, home_source = resolve_hifirunner_home_info()
    try:
        proj = read_project_json(home, slug)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    roots = allowed_roots(home, slug, {**proj, "path": str(project_dir(home, slug))})
    if not roots:
        raise HTTPException(status_code=400, detail=browse_roots_required_message(home))
    return {
        "roots": [str(r) for r in roots],
        "hifirunner_home": str(home),
        "hifirunner_home_source": home_source,
        "roots_json_path": str(home / "roots.json"),
    }


                          
                  
                                                    
@app.post("/api/run/delete")
def delete_run_api(payload: RunDeleteRequest) -> dict[str, Any]:
    raw_root = (payload.output_root or "").strip()
    if not raw_root:
        raise HTTPException(status_code=400, detail="output_root is required")
    out_root = Path(raw_root).expanduser()
    if not out_root.is_absolute():
        out_root = _REPO_ROOT / raw_root
    if not out_root.exists() or not out_root.is_dir():
        raise HTTPException(status_code=404, detail="output_root not found")
    run_dir = Path(payload.run_dir).expanduser()
    if not run_dir.exists() or not run_dir.is_dir():
        raise HTTPException(status_code=404, detail="run_dir not found")
    run_id = run_dir.name
    kill_run(run_id)
    _force_release_run_files(run_dir)
    time.sleep(1.5)
    try:
        run_dir.resolve().relative_to(out_root.resolve())
    except Exception:
        raise HTTPException(status_code=400, detail="run_dir is outside output_root")
    try:
        _delete_dir_with_retries(run_dir, attempts=2, sleep_seconds=2.0)
        return {"deleted": str(run_dir)}
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            return {"deleted": str(run_dir)}
        if exc.errno != errno.EBUSY:
            raise
        try:
            quarantined = _move_to_pending_delete(run_dir, out_root)
        except FileNotFoundError:
            return {"deleted": str(run_dir)}
        except Exception as move_exc:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to delete run_dir (resource busy): {move_exc}",
            )
        logger.warning("Run delete quarantined for async cleanup: %s -> %s", run_dir, quarantined)
        _cleanup_pending_delete_async(quarantined, run_id=run_id)
        return {"deleted": str(run_dir), "pending_delete": str(quarantined)}


                   
           
                                      
@app.get("/api/fs/list")
def list_fs(path: str, slug: str) -> dict[str, Any]:
    home = resolve_hifirunner_home()
    try:
        proj = read_project_json(home, slug)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    roots = allowed_roots(home, slug, {**proj, "path": str(project_dir(home, slug))})
    if not roots:
        raise HTTPException(status_code=400, detail=browse_roots_required_message(home))
    try:
        return list_dir_entries(Path(path).expanduser(), roots)
    except PermissionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

