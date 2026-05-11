from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .runner import MountSpec


@dataclass(frozen=True)
class PathRoot:
    host_root: Path
    container_root: str
    readonly: bool


class RuntimePathMapper:
                        
                                            
                                                  
    # Order roots from most-specific to least-specific for path resolution.
    def __init__(self, roots: list[PathRoot]) -> None:
                                                                
        self._roots = sorted(roots, key=lambda r: len(str(r.host_root)), reverse=True)

                                 
                                                         
                                               
    # Translate one host path to its container path under configured roots.
    def host_to_container(self, host_path: str | Path) -> str:
        hp = Path(host_path).expanduser().resolve()
        for root in self._roots:
            try:
                rel = hp.relative_to(root.host_root)
                suffix = rel.as_posix()
                if suffix == ".":
                    return root.container_root
                return f"{root.container_root}/{suffix}"
            except ValueError:
                continue
        raise RuntimeError(f"No runtime mount mapping found for host path: {hp}")

                      
                                              
                     
    # Materialize mount specs from configured path roots.
    def mounts(self) -> list[MountSpec]:
                                                                                      
        ordered = sorted(self._roots, key=lambda r: r.container_root)
        return [
            MountSpec(
                host_path=str(r.host_root),
                container_path=r.container_root,
                readonly=r.readonly,
            )
            for r in ordered
        ]


                           
                                                  
                                                          
# Resolve and normalize a root path for stable comparisons.
def _canonical_root(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


                                
                                                       
# Pick mount roots for external inputs, preferring known input roots when possible.
def _pick_external_roots(
    manifest: dict[str, Any],
    external_paths: list[Path],
) -> list[Path]:
    candidates: list[Path] = []
    inputs = manifest.get("inputs") or {}
    for k in ("aligned_root", "hifiraw_root"):
        raw = str(inputs.get(k) or "").strip()
        if raw:
            p = Path(raw).expanduser()
            if p.exists():
                candidates.append(_canonical_root(p))
    roots: list[Path] = []
    for p in external_paths:
        chosen: Path | None = None
        for c in candidates:
            try:
                p.relative_to(c)
                if chosen is None or len(str(c)) > len(str(chosen)):
                    chosen = c
            except ValueError:
                continue
        roots.append(chosen or _canonical_root(p.parent))

                                               
    out: list[Path] = []
    seen: set[Path] = set()
    for r in roots:
        if r in seen:
            continue
        seen.add(r)
        out.append(r)
    return out


                                     
                             
# Build the runtime mapper that connects host inputs to container mount paths.
def build_runtime_path_mapper(
    manifest: dict[str, Any],
    run_dir: Path,
    input_host_paths: list[str],
) -> RuntimePathMapper:
    run_dir = run_dir.expanduser().resolve()
    data_root = run_dir / "data"
    ref_root = run_dir / "reference"

    roots: list[PathRoot] = [
        PathRoot(host_root=data_root, container_root="/data", readonly=False),
        PathRoot(host_root=ref_root, container_root="/reference", readonly=False),
    ]

    external_inputs: list[Path] = []
    for raw in input_host_paths:
        if not raw:
            continue
        p = Path(raw).expanduser().resolve()
        try:
            p.relative_to(data_root)
            continue
        except ValueError:
            pass
        try:
            p.relative_to(ref_root)
            continue
        except ValueError:
            pass
        external_inputs.append(p)

    ext_roots = _pick_external_roots(manifest, external_inputs)
    for i, host_root in enumerate(ext_roots):
        roots.append(
            PathRoot(
                host_root=host_root,
                container_root=f"/external/input{i}",
                readonly=True,
            )
        )
    return RuntimePathMapper(roots)
