from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .planner import TaskDef


class TaskStatus(BaseModel):
    task_id: str
    module_name: str
    runner_key: str
    state: str
    progress_pct: float = 0.0
    started_utc: str | None = None
    finished_utc: str | None = None
    exit_code: int | None = None
    error: str | None = None
    failure_reason: str | None = None


class RunState(BaseModel):
    run_id: str
    created_utc: str
    updated_utc: str
    overall_state: str
    aborted: bool = False
    aborted_task_id: str | None = None
    abort_run: bool = False
    tasks: dict[str, TaskStatus] = Field(default_factory=dict)
    estimated_seconds_remaining: float | None = None


                        
                                               
                                         
# Return UTC time in the timestamp format used in run_state.json.
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                          
                                                  
                                                      
# Build the initial run-state model with all tasks marked pending.
def init_run_state(run_id: str, tasks: list[TaskDef]) -> RunState:
    now = _utc_now_iso()
    task_map = {
        t.task_id: TaskStatus(task_id=t.task_id, module_name=t.module_name, runner_key=t.runner_key, state="PENDING")
        for t in tasks
    }
    return RunState(run_id=run_id, created_utc=now, updated_utc=now, overall_state="NOT_STARTED", tasks=task_map)


                          
                  
                                   
# Load run_state.json and validate it into the typed RunState model.
def load_run_state(run_dir: Path) -> RunState:
    path = run_dir / "run_state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return RunState.model_validate(data)


                           
                   
                                               
# Persist run state atomically after refreshing the updated timestamp.
def write_run_state(run_dir: Path, state: RunState) -> None:
    state.updated_utc = _utc_now_iso()
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "run_state.json"
    payload = json.dumps(state.model_dump(), indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=run_dir, delete=False) as tmp:
        tmp.write(payload)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)
