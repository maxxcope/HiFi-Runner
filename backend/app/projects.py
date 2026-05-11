from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable

DEFAULT_HIFIRUNNER_HOME = "/home/mcope4/Pipeline_App/_hifirunner_home"
logger = logging.getLogger(__name__)
if not logger.handlers:
    logger.addHandler(logging.NullHandler())
logger.propagate = False


                                        
                                
                                                  
# Resolve the active HiFiRunner home directory and track where it came from.
def resolve_hifirunner_home_info() -> tuple[Path, str]:
    raw = (os.getenv("HIFIRUNNER_HOME") or "").strip()
    if raw:
        source = "env"
        p = Path(raw).expanduser()
        if not p.is_absolute():
            raise RuntimeError("HIFIRUNNER_HOME must be an absolute path.")
        p = Path(os.path.realpath(p))
    else:
        source = "default"
        p = Path(os.path.realpath(DEFAULT_HIFIRUNNER_HOME))
    try:
        p.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        raise RuntimeError(f"Failed to create HIFIRUNNER_HOME at {p}: {exc}") from exc
    return p, source


                                   
                           
                           
# Return only the resolved home path.
def resolve_hifirunner_home() -> Path:
    return resolve_hifirunner_home_info()[0]


                            
                    
                                                   
# Ensure required top-level project folders exist under home.
def ensure_home_dirs(home: Path) -> None:
    (home / "projects").mkdir(parents=True, exist_ok=True)


                        
                                               
                                          
# Return a UTC timestamp string for project metadata fields.
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                             
                                                     
                                                          
# Write JSON atomically so partial files are not observed.
def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2) + "\n"
                                                                      
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(text)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


                        
                                                
                                    
# Convert a free-form project name into a URL-safe slug base.
def slugify_name(name: str) -> str:
    raw = re.sub(r"[^a-zA-Z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return raw or "project"


                       
                                               
                                              
# Generate a unique project slug under the projects directory.
def unique_slug(home: Path, name: str) -> str:
    base = slugify_name(name)
    slug = base
    counter = 2
    while (home / "projects" / slug).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


                       
                                               
                                              
# Resolve the folder path for a single project slug.
def project_dir(home: Path, slug: str) -> Path:
    return home / "projects" / slug


                             
                     
                                             
# Load project metadata from project.json.
def read_project_json(home: Path, slug: str) -> dict[str, Any]:
    p = project_dir(home, slug) / "project.json"
    if not p.exists():
        raise FileNotFoundError(f"project.json not found for {slug}")
    return json.loads(p.read_text(encoding="utf-8"))


                          
                  
                                                        
# Remove a project directory and all associated files.
def delete_project(home: Path, slug: str) -> None:
    pdir = project_dir(home, slug)
    if not pdir.exists():
        raise FileNotFoundError(f"project not found for {slug}")
    shutil.rmtree(pdir)


                         
                 
                                                  
# List available projects with basic display metadata.
def list_projects(home: Path) -> list[dict[str, str]]:
    ensure_home_dirs(home)
    items: list[dict[str, str]] = []
    root = home / "projects"
    for d in sorted([p for p in root.iterdir() if p.is_dir()], key=lambda x: x.name):
        pj = d / "project.json"
        if not pj.exists():
            continue
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
            items.append(
                {
                    "name": str(data.get("name", d.name)),
                    "slug": str(data.get("slug", d.name)),
                    "path": str(d),
                    "created_at": str(data.get("created_at", "")),
                }
            )
        except Exception:
            continue
    return items


                          
                  
                                          
# Create a new project folder and initial project metadata.
def create_project(home: Path, name: str, description: str | None) -> dict[str, str]:
    ensure_home_dirs(home)
    slug = unique_slug(home, name)
    pdir = project_dir(home, slug)
    (pdir / "runs").mkdir(parents=True, exist_ok=True)
    (pdir / "manifests").mkdir(parents=True, exist_ok=True)
    created = _utc_now_iso()
    payload = {
        "name": name,
        "slug": slug,
        "description": description or "",
        "created_at": created,
        "data_sources": {},
    }
    atomic_write_json(pdir / "project.json", payload)
    return {"name": name, "slug": slug, "path": str(pdir), "created_at": created}


                                  
                          
                                                                
# Merge project data-source updates into project metadata.
def update_project_sources(home: Path, slug: str, data_sources: dict[str, str | None]) -> dict[str, Any]:
    proj = read_project_json(home, slug)
    cur = proj.get("data_sources") or {}
    if not isinstance(cur, dict):
        cur = {}
    merged = {**cur}
    for k, v in data_sources.items():
        raw = (v or "").strip() if isinstance(v, str) else v
        if raw is None or raw == "":
            merged.pop(k, None)
        else:
            merged[k] = str(raw)
    proj["data_sources"] = merged
    atomic_write_json(project_dir(home, slug) / "project.json", proj)
    return proj


                                 
                         
                                                                                  
# Validate configured source paths for existence, type, and readability.
def validate_data_sources(data_sources: dict[str, str | None]) -> list[str]:
    errors: list[str] = []
    path_map = {
        "aligned_root": "dir",
        "raw_hifi_root": "dir",
        "reference_fasta": "file",
    }
    for key, kind in path_map.items():
        raw = (data_sources.get(key) or "").strip()
        if not raw:
            continue
        p = Path(raw).expanduser()
        if not p.is_absolute():
            errors.append(f"{key} must be an absolute path")
            continue
        if not p.exists():
            errors.append(f"{key} does not exist: {p}")
            continue
        if kind == "dir" and not p.is_dir():
            errors.append(f"{key} must be a directory: {p}")
            continue
        if kind == "file" and not p.is_file():
            errors.append(f"{key} must be a file: {p}")
            continue
        if not os.access(p, os.R_OK):
            errors.append(f"{key} is not readable: {p}")
    return errors


                            
                                                   
                                                                   
# Walk files under a root while enforcing a maximum recursion depth.
def _walk_with_depth(root: Path, max_depth: int) -> Iterable[Path]:
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).resolve().relative_to(root)
        depth = len(rel.parts)
        if depth >= max_depth:
                                                                  
            dirnames.clear()
        for name in filenames:
            yield Path(dirpath) / name


                         
                 
                                          
# Build a project catalog of discovered BAM inputs and related issues.
def build_catalog(home: Path, slug: str, max_depth: int = 6) -> dict[str, Any]:
    proj = read_project_json(home, slug)
    sources = proj.get("data_sources") or {}
    if not isinstance(sources, dict):
        sources = {}
    aligned_root = (sources.get("aligned_root") or "").strip()
    raw_hifi_root = (sources.get("raw_hifi_root") or "").strip()

    items: list[dict[str, Any]] = []
    missing_bai: list[str] = []

    if aligned_root:
        root = Path(aligned_root).expanduser()
        if root.exists() and root.is_dir():
            for f in _walk_with_depth(root, max_depth=max_depth):
                if f.suffix.lower() != ".bam":
                    continue
                bam_path = str(f)
                bai_path = str(Path(bam_path + ".bai"))
                alt_bai = str(f.with_suffix(".bai"))
                chosen_bai = None
                if Path(bai_path).exists():
                    chosen_bai = bai_path
                elif Path(alt_bai).exists():
                    chosen_bai = alt_bai
                else:
                    missing_bai.append(bam_path)
                items.append(
                    {
                        "sample_id": f.stem,
                        "bam_path": bam_path,
                        "bai_path": chosen_bai,
                        "kind": "aligned_bam",
                    }
                )

    if raw_hifi_root:
        items.append({"kind": "raw_hifi_root", "path": raw_hifi_root})

    payload = {
        "created_at": _utc_now_iso(),
        "items": items,
        "issues": {"missing_bai": missing_bai},
    }
    atomic_write_json(project_dir(home, slug) / "catalog.json", payload)
    return payload


                        
                
                                         
# Load an existing catalog for a project.
def read_catalog(home: Path, slug: str) -> dict[str, Any]:
    p = project_dir(home, slug) / "catalog.json"
    if not p.exists():
        raise FileNotFoundError(f"catalog.json not found for {slug}")
    return json.loads(p.read_text(encoding="utf-8"))


                             
                     
                                   
# Load and validate browse roots from roots.json.
def load_browse_roots(home: Path) -> list[Path]:
    path = home / "roots.json"
    if not path.exists():
        logger.warning("roots.json not found at %s; browse_roots will be empty.", path)
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    roots = payload.get("browse_roots")
    if not isinstance(roots, list):
        return []
    out: list[Path] = []
    for item in roots:
        if not isinstance(item, dict):
            continue
        raw = (item.get("path") or "").strip()
        if not raw:
            continue
        p = Path(raw).expanduser()
        if not p.is_absolute():
            continue
        if not p.exists() or not p.is_dir():
            continue
        out.append(p)
    return out


                                         
                                                                 
                                                        
# Build the guidance message shown when roots.json is missing.
def browse_roots_required_message(home: Path) -> str:
    path = home / "roots.json"
    return f"roots.json is required at {path}. Create or update it with browse_roots, then restart the backend."


                         
                                                 
                                                
# Return deduplicated browse roots that are allowed for filesystem browsing.
def allowed_roots(home: Path, slug: str, proj: dict[str, Any]) -> list[Path]:
    roots = load_browse_roots(home)
                             
    dedup: list[Path] = []
    seen = set()
    for r in roots:
        try:
            rr = Path(os.path.realpath(r))
        except Exception:
            continue
        if rr in seen:
            continue
        seen.add(rr)
        dedup.append(rr)
    return dedup


                      
                
                                                                                      
# Check whether a path is contained within a configured root.
def _is_within(path: Path, root: Path) -> bool:
    try:
        path = Path(os.path.realpath(path))
        root = Path(os.path.realpath(root))
        path.relative_to(root)
        return True
    except Exception:
        return False


                            
                    
                                                
# List directory entries after validating the path is inside allowed roots.
def list_dir_entries(path: Path, roots: list[Path]) -> dict[str, Any]:
    if not path.is_absolute():
        raise ValueError("path must be absolute")
    if not path.exists():
        raise ValueError("path does not exist")
    if not path.is_dir():
        raise ValueError("path must be a directory")
    allowed = any(_is_within(path, r) for r in roots)
    if not allowed:
        raise PermissionError("path is outside allowed roots")
    entries = []
    for p in path.iterdir():
        kind = "dir" if p.is_dir() else "file"
        entries.append({"name": p.name, "path": str(p), "kind": kind})
    entries.sort(key=lambda e: (0 if e["kind"] == "dir" else 1, e["name"].lower()))
    return {"path": str(path), "entries": entries}
