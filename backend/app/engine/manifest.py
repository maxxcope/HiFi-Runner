from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from ..models import RunConfig
from .resource_policy import resolve_module_threads
from .spec_models import SpecBundle
from .utils.bam_probe import (
    compute_bam_header_sig,
    compute_ref_header_sig_from_fai,
    detect_mm_ml_tags,
    samtools_available,
)
from .abort import abort_requested


                        
                                               
                                       
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                                    
                                                           
                                                               
def _created_utc_from_run_id(run_id: str) -> str | None:
    prefix = run_id.split("_hifirunner_", 1)[0]
    return prefix if prefix and "T" in prefix and prefix.endswith("Z") else None


                     
                                            
                                                    
def _file_md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


                            
                                                   
                                                           
def _file_size_bytes(path: Path | None) -> int:
    if path is None:
        return 0
    p = Path(path).expanduser()
    try:
        return p.stat().st_size if p.exists() and p.is_file() else 0
    except OSError:
        return 0


                               
                      
                                                                        
def _ensure_not_aborted(run_id: str) -> None:
    if abort_requested(run_id):
        raise RuntimeError("Run aborted during manifest freeze.")


                        
                                               
                                                           
def _spec_sha256(spec_dir: Path) -> str:
                                                                                        
    files = [
        spec_dir / "artifacts.yaml",
        spec_dir / "modules.yaml",
    ]
    missing = [p.name for p in files if not p.exists()]
    if missing:
        raise ValueError(f"Missing spec files for hashing in {spec_dir}: {', '.join(missing)}")
                                                                 
    h = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.name):
        h.update(path.name.encode("utf-8"))
        h.update(b"\n")
        h.update(path.read_bytes())
        h.update(b"\n")
    return h.hexdigest()


                       
              
                                            
def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


                              
                                                     
                                                                          
def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(text)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


                                 
                                                        
                                                              
def _extract_image_digest(image: str) -> str | None:
    if "@" not in image:
        return None
    _, digest = image.rsplit("@", 1)
    return digest or None


                                  
                                                         
                                                                               
def _containers_provenance(containers: dict[str, Any]) -> dict[str, Any]:
    images = containers.get("images") or {}
    items: list[dict[str, Any]] = []
    for key in sorted(images.keys()):
        image = images[key]
        digest = _extract_image_digest(image) if isinstance(image, str) else None
        items.append({"key": key, "image": image, "digest": digest})
    return {
        "backend": containers.get("backend"),
        "allow_native": containers.get("allow_native"),
        "images": items,
    }

                                
                       
                                                           
def _ensure_link_or_copy(src: Path, dst: Path, allow_symlink: bool) -> None:
    if dst.exists():
        return
    _ensure_dir(dst.parent)
    if allow_symlink:
        try:
            dst.symlink_to(src)
            return
        except Exception:
            pass
    shutil.copy2(src, dst)


                                     
                                                            
                                                                              
def _stage_reference_artifact(run_dir: Path, src: str | Path | None, dest_name: str, allow_symlink: bool) -> str | None:
    if not src:
        return None
    src_path = Path(src).expanduser()
    if not src_path.exists():
        raise RuntimeError(f"Reference file not found: {src_path}")
    ref_dir = run_dir / "reference"
    _ensure_dir(ref_dir)
    dest_path = ref_dir / dest_name
    _ensure_link_or_copy(src_path, dest_path, allow_symlink)
    return f"/data/reference/{dest_name}"


                             
                    
                                                 
def _resolve_fai_path(cfg: RunConfig) -> Path | None:
    if cfg.reference.fai_path:
        return Path(cfg.reference.fai_path).expanduser()
    if cfg.reference.fasta_path:
        fp = Path(cfg.reference.fasta_path).expanduser()
        candidate = fp.with_suffix(fp.suffix + ".fai")
        if candidate.exists():
            return candidate
    return None


def _ensure_reference_index(
    run_dir: Path,
    ref_fasta: Path | None,
    ref_fai: Path | None,
    allow_symlink: bool,
) -> Path | None:
    if not ref_fasta or not ref_fasta.exists():
        return None
    ref_dir = run_dir / "reference"
    _ensure_dir(ref_dir)
    staged_fasta = ref_dir / "reference.fasta"
    _ensure_link_or_copy(ref_fasta, staged_fasta, allow_symlink)
    staged_fai = ref_dir / "reference.fasta.fai"
    if ref_fai and ref_fai.exists():
        _ensure_link_or_copy(ref_fai, staged_fai, allow_symlink)
        return staged_fai if staged_fai.exists() else None
    if staged_fai.exists():
        return staged_fai
    res = subprocess.run(
        ["samtools", "faidx", str(staged_fasta)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if res.returncode == 0 and staged_fai.exists():
        return staged_fai
    return None


                           
                   
                                                            
def freeze_manifest(cfg: RunConfig, spec: SpecBundle, run_dir: Path, spec_dir: Path) -> dict[str, Any]:
    run_dir = run_dir.expanduser()
    _ensure_dir(run_dir)

    run_id = run_dir.name
    _ensure_not_aborted(run_id)
    cohort_id = run_id
    allow_symlink = cfg.containers.backend == "none"

    if not samtools_available():
        raise RuntimeError("samtools is required to compute BAM signatures.")

    ref_fasta = Path(cfg.reference.fasta_path).expanduser() if cfg.reference.fasta_path else None
    source_ref_fai = _resolve_fai_path(cfg)
    effective_ref_fai = _ensure_reference_index(run_dir, ref_fasta, source_ref_fai, allow_symlink)
    ref_header_sig = None
    strict_ref_sig_validation = bool(source_ref_fai and source_ref_fai.exists())
    if effective_ref_fai and effective_ref_fai.exists():
        ref_header_sig = compute_ref_header_sig_from_fai(effective_ref_fai)

    md5_fasta = None
    if ref_fasta and ref_fasta.exists():
        md5_fasta = _file_md5(ref_fasta)

    if ref_fasta and ref_fasta.exists():
        ref_dir = run_dir / "reference"
        _ensure_dir(ref_dir)
        _ensure_link_or_copy(ref_fasta, ref_dir / "reference.fasta", allow_symlink)
        if source_ref_fai and source_ref_fai.exists():
            _ensure_link_or_copy(source_ref_fai, ref_dir / "reference.fasta.fai", allow_symlink)
        if cfg.reference.dict_path:
            dict_path = Path(cfg.reference.dict_path).expanduser()
            if dict_path.exists():
                _ensure_link_or_copy(dict_path, ref_dir / "reference.dict", allow_symlink)

    samples_out: list[dict[str, Any]] = []
    header_sigs: dict[str, str] = {}

    for s in cfg.inputs.samples:
        _ensure_not_aborted(run_id)
        bam_path = Path(s.bam_path).expanduser()
        normalized_bai = s.normalized_bai_path()
        bai_path = Path(normalized_bai).expanduser() if normalized_bai else None

        if not bam_path.exists():
            raise RuntimeError(f"Sample {s.sample_id} BAM not found: {bam_path}")
        if bai_path and not bai_path.exists():
            bai_path = None
        if cfg.inputs.entry_mode == "aligned_bam" and (bai_path is None or not bai_path.exists()):
            raise RuntimeError(
                f"Sample {s.sample_id} BAI is required for entry_mode=aligned_bam and was not found."
            )

        bam_sig = compute_bam_header_sig(bam_path)
        header_sigs[s.sample_id] = bam_sig
        mm_ml = detect_mm_ml_tags(bam_path)

        bam_bytes = _file_size_bytes(bam_path)
        bai_bytes = _file_size_bytes(bai_path) if bai_path else 0
        samples_out.append(
            {
                "sample_id": s.sample_id,
                "mouse_id": s.mouse_id,
                "tissue": s.tissue,
                "replicate": s.replicate,
                "bam_path": str(bam_path),
                "bai_path": str(bai_path) if bai_path else "",
                "bam_header_sig": bam_sig,
                "tags": {"MM_ML_present": bool(mm_ml)},
                "bam_file_size_bytes": bam_bytes,
                "bai_file_size_bytes": bai_bytes,
            }
        )

    sig_set = {v for v in header_sigs.values()}
                                                                        
    if len(sig_set) > 1:
        raise RuntimeError(f"Mixed reference signatures detected across samples: {header_sigs}")

    if strict_ref_sig_validation and ref_header_sig is not None and cfg.inputs.entry_mode != "raw_hifi":
        for sid, sig in header_sigs.items():
            if sig != ref_header_sig:
                raise RuntimeError(
                    f"Reference mismatch for sample {sid}: bam_header_sig={sig} ref_header_sig={ref_header_sig}"
                )

    samples_out = sorted(samples_out, key=lambda s: s.get("sample_id") or "")

    cohort_out = cfg.cohort.model_dump(mode="python")
    cohort_out["mice"] = sorted(cohort_out.get("mice") or [], key=lambda m: m.get("mouse_id") or "")
    for mouse in cohort_out["mice"]:
        tissues = mouse.get("tissues") or []
        mouse["tissues"] = sorted(tissues)
    pedigree = cohort_out.get("pedigree") or {}
    rels = pedigree.get("relationships") or []
    pedigree["relationships"] = sorted(
        rels, key=lambda r: (r.get("child") or "", r.get("mother") or "", r.get("father") or "")
    )
    cohort_out["pedigree"] = pedigree

    modules_out = {k: dict(cfg.modules[k]) if isinstance(cfg.modules[k], dict) else cfg.modules[k] for k in sorted(cfg.modules.keys())}

                                                                                   
                                                    
                                                                                            
                                                                        
    run_cfg_dict = cfg.run.model_dump(mode="python")
    for mod_key, mod_cfg in list(modules_out.items()):
        if not isinstance(mod_cfg, dict):
            continue
        threads, threads_auto = resolve_module_threads(mod_key, run_cfg_dict, mod_cfg)
        materialized = dict(mod_cfg)
        materialized["threads"] = int(threads)
        materialized["threads_auto"] = bool(threads_auto)
        modules_out[mod_key] = materialized

    tr_cfg = modules_out.get("tr") or {}
    staged_tr = _stage_reference_artifact(run_dir, tr_cfg.get("catalog_path"), "tr_catalog.bed", allow_symlink)
    if staged_tr:
        tr_cfg["catalog_path"] = staged_tr
        modules_out["tr"] = tr_cfg
    mtdna_cfg = modules_out.get("mtdna") or {}
    staged_mtdna = _stage_reference_artifact(run_dir, mtdna_cfg.get("reference_fa_path"), "mito_reference.fa", allow_symlink)
    if staged_mtdna:
        mtdna_cfg["reference_fa_path"] = staged_mtdna
        modules_out["mtdna"] = mtdna_cfg
    cnv_cfg = modules_out.get("cnv") or {}
    staged_exclude = _stage_reference_artifact(run_dir, cnv_cfg.get("exclude_path"), "exclude.bed", allow_symlink)
    if staged_exclude:
        cnv_cfg["exclude_path"] = staged_exclude
    staged_expected = _stage_reference_artifact(run_dir, cnv_cfg.get("expected_cn_path"), "expected_cn.bed", allow_symlink)
    if staged_expected:
        cnv_cfg["expected_cn_path"] = staged_expected
    if staged_exclude or staged_expected:
        modules_out["cnv"] = cnv_cfg

    config_obj = cfg.model_dump(mode="python")
    config_obj["modules"] = modules_out
    config_obj["cohort"] = cohort_out
    config_obj["inputs"]["samples"] = sorted(
        config_obj["inputs"].get("samples") or [], key=lambda s: s.get("sample_id") or ""
    )
    config_sha = hashlib.sha256(json.dumps(config_obj, sort_keys=True).encode("utf-8")).hexdigest()

                                                                    
    workload_meta: dict[str, Any] = {
        "samples": {
            str(s.get("sample_id", "")): {
                "bam_file_size_bytes": s.get("bam_file_size_bytes", 0),
                "bai_file_size_bytes": s.get("bai_file_size_bytes", 0),
            }
            for s in samples_out
        },
        "reference": {
            "fasta_file_size_bytes": _file_size_bytes(ref_fasta),
            "fai_file_size_bytes": _file_size_bytes(effective_ref_fai),
        },
    }
    tr_catalog_path = (modules_out.get("tr") or {}).get("catalog_path")
    if tr_catalog_path:
        tr_bed = Path(tr_catalog_path).expanduser()
        workload_meta["tr_catalog_file_size_bytes"] = _file_size_bytes(tr_bed)

    manifest: dict[str, Any] = {
        "schema_version": cfg.schema_version,
        "workload_meta": workload_meta,
        "run": {
            "run_id": run_id,
            "cohort_id": cohort_id,
            "name": cfg.run.name,
            "description": cfg.run.description,
            "created_utc": _created_utc_from_run_id(run_id),
            "output_root": cfg.run.output_root,
            "run_dir": str(run_dir),
            "mode": cfg.run.mode,
            "entry_mode": cfg.inputs.entry_mode,
            "fail_fast": cfg.run.fail_fast,
            "max_workers": cfg.run.max_workers,
            "threads_per_task": cfg.run.threads_per_task,
            "mem_gb": cfg.run.mem_gb,
        },
        "reference": {
            "reference_id": cfg.reference.reference_id,
            "fasta_path": str(ref_fasta) if ref_fasta else None,
            "fai_path": str(effective_ref_fai) if effective_ref_fai else None,
            "md5_fasta": md5_fasta,
            "ref_header_sig": ref_header_sig,
        },
        "inputs": {
            "entry_mode": cfg.inputs.entry_mode,
            "hifiraw_root": cfg.inputs.hifiraw_root,
            "aligned_root": cfg.inputs.aligned_root,
            "samples_manifest": cfg.inputs.samples_manifest,
        },
        "cohort": cohort_out,
        "modules": modules_out,
        "containers": cfg.containers.model_dump(mode="python"),
        "samples": samples_out,
        "spec_versions": {
            "contract_version": spec.modules.contract_version,
            "schema_version": spec.modules.schema_version,
        },
        "hashes": {
            "config_sha256": config_sha,
            "spec_sha256": _spec_sha256(spec_dir),
        },
    }

    (run_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    provenance_dir = run_dir / "provenance"
    _ensure_dir(provenance_dir)
    _atomic_write_json(provenance_dir / "containers.json", _containers_provenance(manifest["containers"]))
    _atomic_write_json(
        provenance_dir / "references.json",
        {
            "reference_id": manifest["reference"].get("reference_id"),
            "md5_fasta": manifest["reference"].get("md5_fasta"),
            "ref_header_sig": manifest["reference"].get("ref_header_sig"),
        },
    )
    return manifest
