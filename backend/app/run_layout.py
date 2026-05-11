from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .yaml_min import dump_yaml


                        
                                               
                                       
# Return current UTC time in the run metadata timestamp format.
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                      
                                             
                                                 
# Keep only filesystem-safe characters for run folder names.
def _safe_slug(s: str) -> str:
    s = (s or "").strip().replace(" ", "_")
    keep = []
    for ch in s:
        if ch.isalnum() or ch in ("_", "-", "."):
            keep.append(ch)
    out = "".join(keep)
    return out or "run"


                                                                                          
                                                                                   
_RUN_NAME_SLUG_MAX = 120


                   
          
                                        
# Build the run identifier used as the on-disk run directory name.
def _run_id(name: str) -> str:
                                                                              
    t = time.strftime("%Y-%m-%dT%H-%M-%SZ", time.gmtime())
    slug = _safe_slug(name)[:_RUN_NAME_SLUG_MAX]
    return f"{t}_hifirunner_{slug}"


                             
                     
                                                        
# Create the full run directory scaffold and initial metadata files.
def create_run_folder(output_root: str, run_name: str, run_config_obj: dict[str, Any]) -> dict[str, Any]:
    run_id = _run_id(run_name)
    out_root = Path(output_root).expanduser()
    run_dir = out_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

                           
    (run_dir / "run_config.yaml").write_text(dump_yaml(run_config_obj) + "\n", encoding="utf-8")

                                         
    manifest_data: dict[str, Any] = {
        "schema_version": 1,
        "run": {
            "run_id": run_id,
            "name": run_name,
            "created_utc": _utc_now_iso(),
            "output_root": str(out_root),
            "run_dir": str(run_dir),
            "note": "Run manifest metadata.",
        },
        "note": "Run manifest.",
    }
    (run_dir / "run_manifest.json").write_text(json.dumps(manifest_data, indent=2) + "\n", encoding="utf-8")

    state_data = {
        "run_id": run_id,
        "created_utc": _utc_now_iso(),
        "tasks": [],
        "overall_state": "NOT_STARTED",
        "note": "Run state.",
    }
    (run_dir / "run_state.json").write_text(json.dumps(state_data, indent=2) + "\n", encoding="utf-8")

                                                                                
    for p in [
        run_dir / "logs",
        run_dir / "logs" / "tasks",
        run_dir / "provenance",
        run_dir / "data" / "samples",
        run_dir / "data" / "cohort" / "compare" / "within_mouse",
        run_dir / "data" / "cohort" / "compare" / "pedigree",
        run_dir / "data" / "cohort" / "compare" / "reports",
        run_dir / "reports",
        run_dir / "reports" / "plots",
        run_dir / "_internal",
        run_dir / "_internal" / "done",
    ]:
        p.mkdir(parents=True, exist_ok=True)

    (run_dir / "logs" / "engine.log").write_text(
        "Run created.\n", encoding="utf-8"
    )
    (run_dir / "provenance" / "software_versions.json").write_text(
        json.dumps({"note": "Tool versions metadata."}, indent=2) + "\n",
        encoding="utf-8",
    )
    (run_dir / "provenance" / "commands.tsv").write_text("timestamp_utc\ttask_id\tcommand\tcwd\n", encoding="utf-8")
    (run_dir / "reports" / "summary.json").write_text(
        json.dumps({"note": "Run summary metadata."}, indent=2) + "\n",
        encoding="utf-8",
    )

    return {"run_id": run_id, "run_dir": str(run_dir)}

