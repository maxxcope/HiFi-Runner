
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .planner import _artifact_expected_files, _artifact_path
from .spec_models import SpecBundle

                                                       
_MODULE_KEY_NORMALIZE: dict[str, str] = {
    "alignment": "align",
    "trgt": "tr",
}


def _normalize_module_key(module_key: str) -> str:
    return _MODULE_KEY_NORMALIZE.get(module_key, module_key)


def _normalized_scope(scope: str | None) -> str:
    raw = (scope or "").strip().lower()
    if raw in {"sample", "cohort", "run"}:
        return raw
    return "sample"


def _scope_allowed(scope: str, requested_scope: str) -> bool:
    req = requested_scope.strip().lower()
    if req in {"", "all"}:
        return True
    if req == "sample":
        return scope == "sample"
    if req == "cohort":
        return scope in {"cohort", "run"}
    if req == "run":
        return scope == "run"
    return True


def _artifact_paths_for_scope(
    spec: SpecBundle,
    run_dir: Path,
    artifact_key: str,
    sample_id: str | None,
    cohort_id: str | None,
) -> tuple[list[str], set[Path]]:
    art = spec.artifacts.artifacts[artifact_key]
    paths: list[str] = []
    scan_dirs: set[Path] = set()
    scope = _normalized_scope(art.scope)
    sid = sample_id if scope == "sample" else None
    cid = cohort_id if scope in ("cohort", "run") else None
    if art.path:
        rel = _artifact_path(spec, artifact_key, sid, cid)
        paths.append(rel)
        scan_dirs.add((run_dir / rel).parent)
    elif art.expected_files:
        expected = _artifact_expected_files(spec, artifact_key, sid, cid)
        paths.extend(expected)
        for rel in expected:
            scan_dirs.add((run_dir / rel).parent)
    elif art.path_prefix:
        prefix_rel = _artifact_path(spec, artifact_key, sid, cid)
        scan_dirs.add((run_dir / prefix_rel).parent)
    elif art.glob:
        pattern = _artifact_path(spec, artifact_key, sid, cid)
        glob_parent = (run_dir / pattern).parent
        scan_dirs.add(glob_parent)
        if glob_parent.exists():
            for p in glob_parent.glob((run_dir / pattern).name):
                if p.is_file():
                    try:
                        paths.append(str(p.relative_to(run_dir)).replace("\\", "/"))
                    except ValueError:
                        continue
    return paths, scan_dirs


def _scan_all_files_under_dirs(run_dir: Path, dirs: Iterable[Path]) -> list[str]:
    found: set[str] = set()
    for d in dirs:
        if not d.exists() or not d.is_dir():
            continue
        for p in d.rglob("*"):
            if not p.is_file():
                continue
            try:
                rel = str(p.relative_to(run_dir)).replace("\\", "/")
            except ValueError:
                continue
            found.add(rel)
    return sorted(found)


def get_module_artifact_entries(
    spec: SpecBundle,
    run_dir: Path,
    module_key: str,
    sample_id: str | None,
    cohort_id: str | None,
    scope: str = "all",
) -> list[dict]:
    run_dir = run_dir.resolve()
    backend_key = _normalize_module_key(module_key)
    seen_paths: set[str] = set()
    out: list[dict] = []
    scan_dirs: set[Path] = set()

    for key, art in spec.artifacts.artifacts.items():
        if (art.produced_by or "") != backend_key:
            continue
        if art.alias_of or (art.virtual or False):
            continue
        art_scope = _normalized_scope(art.scope)
        if not _scope_allowed(art_scope, scope):
            continue
        try:
            paths, dirs = _artifact_paths_for_scope(spec, run_dir, key, sample_id, cohort_id)
            scan_dirs.update(dirs)
            for rel_path in paths:
                if rel_path in seen_paths:
                    continue
                full = run_dir / rel_path
                if full.exists() and full.is_file():
                    seen_paths.add(rel_path)
                    name = full.name
                    out.append({"path": rel_path, "name": name})
        except (RuntimeError, ValueError):
            continue

    for rel_path in _scan_all_files_under_dirs(run_dir, scan_dirs):
        if rel_path in seen_paths:
            continue
        full = run_dir / rel_path
        if not full.exists() or not full.is_file():
            continue
        seen_paths.add(rel_path)
        out.append({"path": rel_path, "name": full.name})

    out.sort(key=lambda x: (x["path"], x["name"]))
    return out
