from __future__ import annotations

from pathlib import Path
from typing import Any

from .io import utc_now_iso, write_json
from .scopes.pedigree import run_scope as run_pedigree_scope
from .scopes.within_mouse import run_scope as run_within_mouse_scope
from .types import CompareContext


                                
                                                       
                                                                                   
# Build a backward-compatible within-mouse summary block from scoped results.
def _compat_within_mouse(scopes_payload: dict[str, Any]) -> dict[str, Any]:
                                                             
    out: dict[str, Any] = {}
    within = scopes_payload.get("within_mouse") or {}
    units = within.get("units") or {}
    for scope_id, unit in units.items():
        modules = unit.get("modules") or {}
        out[scope_id] = {"samples": unit.get("samples") or []}
        for module_key in ("snv", "sv", "tr", "methylation", "mtdna"):
            if module_key in modules:
                out[scope_id][module_key] = modules[module_key]
    return out


                               
                       
                                                            
# Run compare scopes and persist the canonical compare_results payload.
def run_compare_runtime(manifest: dict[str, Any], run_dir: Path, backend: str) -> dict[str, Any]:
    context = CompareContext(manifest=manifest, run_dir=run_dir.expanduser(), backend=backend)

    scopes_payload = {
        "within_mouse": run_within_mouse_scope(context),
        "pedigree": run_pedigree_scope(context),
    }
    payload = {
        "schema_version": 1,
        "generated_utc": utc_now_iso(),
        "scopes": scopes_payload,
                                                                                
        "compat_within_mouse": _compat_within_mouse(scopes_payload),
    }
    write_json(context.run_dir / "data" / "cohort" / "compare" / "compare_results.json", payload)
    return payload
