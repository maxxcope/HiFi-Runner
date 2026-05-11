from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

import yaml

from .spec_models import ArtifactsSpec, ModulesSpec, SpecBundle

_ALLOWED_PLACEHOLDERS = {"run_id", "sample_id", "cohort_id"}


                      
             
                                                      
# Load one YAML file and enforce a mapping at the top level.
def _load_yaml(path: Path) -> dict:
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception as exc:
        raise RuntimeError(f"Failed to read {path}: {exc}") from exc
    try:
        data = yaml.safe_load(raw)
    except Exception as exc:
        raise RuntimeError(f"Failed to parse YAML {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected mapping at top-level: {path}")
    return data


                       
                                              
                                                     
# Iterate all artifact path-like fields for validation checks.
def _iter_paths(spec: ArtifactsSpec) -> Iterable[tuple[str, str]]:
    for name, art in spec.artifacts.items():
        if art.path:
            yield f"artifacts.{name}.path", art.path
        if art.path_prefix:
            yield f"artifacts.{name}.path_prefix", art.path_prefix
        if art.glob:
            yield f"artifacts.{name}.glob", art.glob
        if art.index and art.index.path:
            yield f"artifacts.{name}.index.path", art.index.path


                                    
                           
                                                         
# Reject absolute artifact paths so outputs remain run-root relative.
def _validate_relative_paths(spec: ArtifactsSpec) -> list[str]:
    errs: list[str] = []
    for key, value in _iter_paths(spec):
        if value.startswith("/"):
            errs.append(f"{key} must be run-root-relative (got absolute path).")
    return errs


                                  
                         
                                                       
# Validate placeholder tokens used in artifact path templates.
def _validate_placeholders(spec: ArtifactsSpec) -> list[str]:
    errs: list[str] = []
    pat = re.compile(r"\{([a-zA-Z0-9_]+)\}")
    for key, value in _iter_paths(spec):
        found = set(pat.findall(value))
        unknown = sorted(x for x in found if x not in _ALLOWED_PLACEHOLDERS)
        if unknown:
            errs.append(f"{key} uses unknown placeholders: {', '.join(unknown)}")
    return errs


                                 
                        
                                                         
# Ensure declared module order matches module mapping order.
def _validate_module_keys(modules: ModulesSpec) -> list[str]:
    errs: list[str] = []
    declared = modules.module_keys_order
    seen = list(modules.modules.keys())
    if declared != seen:
        errs.append("module_keys_order does not match modules mapping order.")
    return errs


                                   
                          
                                                                                             
# Verify module artifact references point to known artifact keys.
def _validate_artifact_refs(modules: ModulesSpec, artifacts: ArtifactsSpec) -> list[str]:
    errs: list[str] = []
                                                                                       
    allowed = set(artifacts.artifacts.keys())
    allowed |= set(artifacts.external_inputs.keys())
    allowed |= set(artifacts.virtual_inputs.keys())
    for mkey, mod in modules.modules.items():
        for field in ("requires_artifacts", "optional_requires_artifacts", "requires_artifacts_any_of"):
            items = getattr(mod, field) or []
            for art in items:
                if art not in allowed:
                    errs.append(f"modules.{mkey}.{field} references unknown artifact: {art}")
    return errs


                            
                    
                                      
# Load and validate module/artifact specs into one typed bundle.
def load_spec_bundle(spec_dir: Path) -> SpecBundle:
    modules_path = spec_dir / "modules.yaml"
    artifacts_path = spec_dir / "artifacts.yaml"

                                                                 

    modules_raw = _load_yaml(modules_path)
    artifacts_raw = _load_yaml(artifacts_path)

    modules_spec = ModulesSpec.model_validate(modules_raw)
    artifacts_spec = ArtifactsSpec.model_validate(artifacts_raw)
    bundle = SpecBundle(modules=modules_spec, artifacts=artifacts_spec)

                                                                              
    errs: list[str] = []
    errs.extend(_validate_module_keys(bundle.modules))
    errs.extend(_validate_artifact_refs(bundle.modules, bundle.artifacts))
    errs.extend(_validate_relative_paths(bundle.artifacts))
    errs.extend(_validate_placeholders(bundle.artifacts))
    if errs:
        raise RuntimeError("Spec validation failed:\n" + "\n".join(f"- {e}" for e in errs))
    return bundle
