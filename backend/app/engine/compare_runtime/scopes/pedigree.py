from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

from ..io import write_json
from ..types import CompareContext

_METHYL_DEVIATE_THRESHOLD = 20.0
_PEDIGREE_MODULE_ORDER = ("snv", "sv", "cnv", "tr", "methylation", "mtdna")


                    
                                           
                                                   
# Normalize identifiers so they can be safely used in file names.
def _safe_id(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in value)


                          
                                                 
                                                      
# Yield non-header VCF records from plain or gzipped files.
def _iter_vcf_rows(path: Path):
    if not path.exists():
        return
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.startswith("#"):
                continue
            yield line.rstrip("\n")


                     
                                            
                                                 
# Build exact SNV variant keys used for trio set comparisons.
def _snv_keys(path: Path) -> set[tuple[str, str, str, str]]:
    out: set[tuple[str, str, str, str]] = set()
    for row in _iter_vcf_rows(path):
        parts = row.split("\t")
        if len(parts) < 5:
            continue
        chrom, pos, _vid, ref, alt = parts[:5]
        out.add((chrom, pos, ref, alt))
    return out


                    
                                           
                                                
# Build exact SV variant keys used for trio set comparisons.
def _sv_keys(path: Path) -> set[tuple[str, str, str, str]]:
    out: set[tuple[str, str, str, str]] = set()
    for row in _iter_vcf_rows(path):
        parts = row.split("\t")
        if len(parts) < 5:
            continue
        chrom, pos, _vid, ref, alt = parts[:5]
        out.add((chrom, pos, ref, alt))
    return out


                              
                     
                                                  
# Parse semicolon-delimited INFO fields into a key-value map.
def _parse_info_fields(info: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in info.split(";"):
        if "=" not in field:
            continue
        key, value = field.split("=", 1)
        out[key.strip()] = value.strip()
    return out


                             
                                                    
                                                            
# Build CNV segment keys including end position and copy-number fields.
def _cnv_segment_keys(path: Path) -> set[tuple[str, str, str, str, str, str, str]]:
    out: set[tuple[str, str, str, str, str, str, str]] = set()
    for row in _iter_vcf_rows(path):
        parts = row.split("\t")
        if len(parts) < 8:
            continue
        chrom, pos, _vid, ref, alt, _qual, _flt, info = parts[:8]
        info_map = _parse_info_fields(info)
        end = str(info_map.get("END") or "")
        svtype = str(info_map.get("SVTYPE") or "")
        cn = str(info_map.get("CN") or "")
        out.add((chrom, pos, end, ref, alt, svtype, cn))
    return out


                                   
                                                          
                                                                  
# Capture per-locus TR callable signatures from sample FORMAT fields.
def _tr_callable_signatures(path: Path) -> dict[tuple[str, str, str, str], str]:
    out: dict[tuple[str, str, str, str], str] = {}
    for row in _iter_vcf_rows(path):
        parts = row.split("\t")
        if len(parts) < 10:
            continue
        chrom, pos, _vid, ref, alt, _qual, _flt, _info, fmt, sample_fmt = parts[:10]
        fmt_keys = fmt.split(":")
        fmt_vals = sample_fmt.split(":")
        idx: dict[str, str] = {}
        for i, key in enumerate(fmt_keys):
            if i < len(fmt_vals):
                idx[key] = fmt_vals[i]
        gt = idx.get("GT", ".")
        if gt in (".", "./.", ".|."):
            continue
        signature_parts = [f"GT={gt}"]
        for key in ("AL", "ALEN", "DIFF"):
            val = idx.get(key)
            if val and val != ".":
                signature_parts.append(f"{key}={val}")
        out[(chrom, pos, ref, alt)] = "|".join(signature_parts)
    return out


                              
                                                     
                                                            
# Parse methylation percentage values keyed by genomic site.
def _methylation_sites(path: Path) -> dict[tuple[str, int], float]:
    out: dict[tuple[str, int], float] = {}
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="ignore") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            chrom = parts[0]
            try:
                start = int(parts[1])
            except ValueError:
                continue
            pct: float | None = None
            if len(parts) >= 11:
                try:
                    val = float(parts[10])
                    if 0.0 <= val <= 100.0:
                        pct = val
                except ValueError:
                    pct = None
            if pct is None and len(parts) >= 5:
                for col in (4, 3):
                    try:
                        val = float(parts[col])
                    except (ValueError, IndexError):
                        continue
                    if 0.0 <= val <= 100.0:
                        pct = val
                        break
            if pct is None:
                continue
            out[(chrom, start)] = pct
    return out


                             
                                                    
                                                                               
# Resolve the first available methylation artifact path for a sample.
def _methylation_path(run_dir: Path, sample_id: str) -> Path | None:
    mdir = run_dir / "data" / "samples" / sample_id / "methyl"
    for name in (
        f"{sample_id}_methylation.bed",
        "methylation.combined.bed.gz",
        "methylation.combined.bed",
        "cpg_sites.bed.gz",
    ):
        p = mdir / name
        if p.exists():
            return p
    return None


                       
                                              
                                                                      
# Resolve the first available mtDNA VCF artifact path for a sample.
def _mtdna_path(run_dir: Path, sample_id: str) -> Path | None:
    mt_dir = run_dir / "data" / "samples" / sample_id / "mt"
    for name in ("variants.vcf.gz", "variants.vcf"):
        p = mt_dir / name
        if p.exists():
            return p
    return None


                                 
                                                        
                                                               
# Build exact mtDNA variant keys from a sample VCF file.
def _mtdna_keys_from_path(vcf_path: Path) -> set[tuple[str, str, str, str]]:
    out: set[tuple[str, str, str, str]] = set()
    for row in _iter_vcf_rows(vcf_path):
        parts = row.split("\t")
        if len(parts) < 5:
            continue
        chrom, pos, _vid, ref, alt = parts[:5]
        out.add((chrom, pos, ref, alt))
    return out


                               
                                                      
                                                                        
# Shape relationship fields for output payload compatibility.
def _relationship_shell(rel: dict[str, str]) -> dict[str, str]:
    return {
        "child_mouse": rel["child"],
        "mother_mouse": rel["mother"],
        "father_mouse": rel["father"],
    }


                        
                                               
                                                        
# Create a base summary object for one pedigree module block.
def _module_base(module: str) -> dict[str, Any]:
    return {
        "module": module,
        "status": "unsupported",
        "summary_type": "unsupported",
        "metrics": {},
        "notes": [],
    }


                                     
                                                            
                                                                                
# Return compare modules that are both pedigree-relevant and enabled.
def _enabled_pedigree_modules(manifest: dict[str, Any]) -> list[str]:
    modules_cfg = manifest.get("modules") or {}
    enabled: list[str] = []
    for module_key in _PEDIGREE_MODULE_ORDER:
        if bool((modules_cfg.get(module_key) or {}).get("enabled")):
            enabled.append(module_key)
    return enabled


                           
                                                  
                                                          
# Derive valid trio+tissue units and collect any configuration issues.
def _pedigree_units(context: CompareContext) -> tuple[list[dict[str, Any]], list[str]]:
    manifest = context.manifest
    samples = manifest.get("samples") or []
    relationships = (((manifest.get("cohort") or {}).get("pedigree") or {}).get("relationships")) or []
    by_mouse_tissue: dict[tuple[str, str], list[str]] = {}
    for sample in samples:
        sample_id = str(sample.get("sample_id") or "").strip()
        mouse_id = str(sample.get("mouse_id") or "").strip()
        tissue = str(sample.get("tissue") or "").strip()
        if not sample_id or not mouse_id or not tissue:
            continue
        key = (mouse_id, tissue)
        by_mouse_tissue.setdefault(key, []).append(sample_id)

    units: list[dict[str, Any]] = []
    issues: list[str] = []
    for rel in relationships:
        child = str(rel.get("child") or "").strip()
        mother = str(rel.get("mother") or "").strip()
        father = str(rel.get("father") or "").strip()
        if not child or not mother or not father:
            issues.append("relationship_missing_member")
            continue

        child_tissues = {t for (m, t), sids in by_mouse_tissue.items() if m == child and len(sids) >= 1}
        mother_tissues = {t for (m, t), sids in by_mouse_tissue.items() if m == mother and len(sids) >= 1}
        father_tissues = {t for (m, t), sids in by_mouse_tissue.items() if m == father and len(sids) >= 1}
        shared_tissues = sorted(child_tissues & mother_tissues & father_tissues)
        if not shared_tissues:
            issues.append(f"no_matched_tissue:{child}:{mother}:{father}")
            continue

        rel_obj = {"child": child, "mother": mother, "father": father}
        for tissue in shared_tissues:
            child_candidates = by_mouse_tissue.get((child, tissue), [])
            mother_candidates = by_mouse_tissue.get((mother, tissue), [])
            father_candidates = by_mouse_tissue.get((father, tissue), [])
            if len(child_candidates) != 1 or len(mother_candidates) != 1 or len(father_candidates) != 1:
                issues.append(
                    "ambiguous_trio_sample:"
                    f"{child}:{mother}:{father}:{tissue}:"
                    f"child={len(child_candidates)}:mother={len(mother_candidates)}:father={len(father_candidates)}"
                )
                continue

            unit_id = "__".join([_safe_id(child), _safe_id(mother), _safe_id(father), _safe_id(tissue)])
            units.append(
                {
                    "unit_id": unit_id,
                    "relationship": rel_obj,
                    "tissue": tissue,
                    "samples": {
                        "child": child_candidates[0],
                        "mother": mother_candidates[0],
                        "father": father_candidates[0],
                    },
                }
            )
    return units, sorted(set(issues))


                                   
                                                          
# Build a summary block for modules with partial or missing artifacts.
def _module_missing_summary(
    module: str,
    status: str,
    summary_type: str,
    paths_by_role: dict[str, Path | None],
    notes: list[str],
) -> dict[str, Any]:
    payload = _module_base(module)
    present_roles = sorted([role for role, path in paths_by_role.items() if path is not None])
    missing_roles = sorted([role for role, path in paths_by_role.items() if path is None])
    payload.update(
        {
            "status": status,
            "summary_type": summary_type,
            "metrics": {
                "present_artifact_roles": present_roles,
                "missing_artifact_roles": missing_roles,
            },
            "notes": list(notes),
        }
    )
    return payload


                            
                                                   
                                                                                    
# Classify artifact completeness across child/mother/father roles.
def _artifact_status(paths_by_role: dict[str, Path | None]) -> str:
    present = sum(1 for p in paths_by_role.values() if p is not None)
    if present == 0:
        return "no_artifacts"
    if present < len(paths_by_role):
        return "partial"
    return "ok"


                          
                                                 
                                                                      
# Summarize child SNV partitioning against both parent callsets.
def _summarize_snv(context: CompareContext, unit: dict[str, Any]) -> dict[str, Any]:
    run_dir = context.run_dir
    samples = unit["samples"]
    paths = {
        "child": run_dir / "data" / "samples" / samples["child"] / "snv" / "deepvariant.vcf.gz",
        "mother": run_dir / "data" / "samples" / samples["mother"] / "snv" / "deepvariant.vcf.gz",
        "father": run_dir / "data" / "samples" / samples["father"] / "snv" / "deepvariant.vcf.gz",
    }
    present_paths = {k: v if v.exists() else None for k, v in paths.items()}
    artifact_state = _artifact_status(present_paths)
    if artifact_state != "ok":
        return _module_missing_summary(
            "snv",
            artifact_state,
            "child_parent_presence_partition",
            present_paths,
            ["SNV pedigree summary requires child+mother+father VCF artifacts."],
        )

    child_keys = _snv_keys(paths["child"])
    mother_keys = _snv_keys(paths["mother"])
    father_keys = _snv_keys(paths["father"])
    present_in_both = child_keys & mother_keys & father_keys
    present_in_mother_only = (child_keys & mother_keys) - father_keys
    present_in_father_only = (child_keys & father_keys) - mother_keys
    absent_in_parents = child_keys - (mother_keys | father_keys)
    child_basis_total = len(child_keys)

    payload = _module_base("snv")
    payload.update(
        {
            "status": "ok",
            "summary_type": "child_parent_presence_partition",
            "metrics": {
                "child_basis_total": child_basis_total,
                "present_in_both_parents": len(present_in_both),
                "present_in_mother_only": len(present_in_mother_only),
                "present_in_father_only": len(present_in_father_only),
                "absent_in_parents": len(absent_in_parents),
            },
            "notes": [
                "Classification is based on exact (chrom,pos,ref,alt) presence across trio VCFs.",
                "absent_in_parents means not observed in parent callsets under current compare criteria; not confirmed de novo.",
            ],
        }
    )
    return payload


                               
                                                      
                                                                                
# Resolve the per-sample SV VCF path used in pedigree summaries.
def _per_sample_sv_path(run_dir: Path, sample_id: str) -> Path | None:
    p = run_dir / "data" / "samples" / sample_id / "sv" / "pbsv" / f"{sample_id}.sv.vcf.gz"
    return p if p.exists() else None


                                
                                                       
                                                                                  
# Resolve the per-sample CNV VCF path used in pedigree summaries.
def _per_sample_cnv_path(run_dir: Path, sample_id: str) -> Path | None:
    cnv_dir = run_dir / "data" / "samples" / sample_id / "cnv"
    if not cnv_dir.is_dir():
        return None
    matches = sorted(cnv_dir.glob("hificnv.*.vcf.gz"))
    return matches[0] if matches else None


                         
                                                
                                                                      
# Summarize child SV partitioning against parent callsets.
def _summarize_sv(context: CompareContext, unit: dict[str, Any]) -> dict[str, Any]:
    run_dir = context.run_dir
    samples = unit["samples"]
    paths = {
        "child": _per_sample_sv_path(run_dir, samples["child"]),
        "mother": _per_sample_sv_path(run_dir, samples["mother"]),
        "father": _per_sample_sv_path(run_dir, samples["father"]),
    }
    artifact_state = _artifact_status(paths)
    if artifact_state != "ok":
        return _module_missing_summary(
            "sv",
            artifact_state,
            "child_parent_presence_partition",
            paths,
            ["SV pedigree summary requires child+mother+father per-sample SV VCF artifacts."],
        )

    child_keys = _sv_keys(paths["child"])
    mother_keys = _sv_keys(paths["mother"])
    father_keys = _sv_keys(paths["father"])
    shared_with_both = child_keys & mother_keys & father_keys
    shared_with_mother_only = (child_keys & mother_keys) - father_keys
    shared_with_father_only = (child_keys & father_keys) - mother_keys
    child_only = child_keys - (mother_keys | father_keys)
    child_basis_total = len(child_keys)

    payload = _module_base("sv")
    payload.update(
        {
            "status": "ok",
            "summary_type": "child_parent_presence_partition",
            "metrics": {
                "child_basis_total": child_basis_total,
                "shared_with_both_parents": len(shared_with_both),
                "shared_with_mother_only": len(shared_with_mother_only),
                "shared_with_father_only": len(shared_with_father_only),
                "child_only": len(child_only),
            },
            "notes": [
                "SV comparison uses exact variant key matching (chrom,pos,ref,alt).",
                "child_only means absent in both parent callsets under current matching rules; not automatically confirmed de novo.",
            ],
        }
    )
    return payload


                          
                                                 
                                                                    
# Summarize child CNV partitioning against parent callsets.
def _summarize_cnv(context: CompareContext, unit: dict[str, Any]) -> dict[str, Any]:
    run_dir = context.run_dir
    samples = unit["samples"]
    paths = {
        "child": _per_sample_cnv_path(run_dir, samples["child"]),
        "mother": _per_sample_cnv_path(run_dir, samples["mother"]),
        "father": _per_sample_cnv_path(run_dir, samples["father"]),
    }
    artifact_state = _artifact_status(paths)
    if artifact_state != "ok":
        return _module_missing_summary(
            "cnv",
            artifact_state,
            "child_parent_presence_partition",
            paths,
            ["CNV pedigree summary requires child+mother+father per-sample CNV VCF artifacts."],
        )

    child_keys = _cnv_segment_keys(paths["child"])
    mother_keys = _cnv_segment_keys(paths["mother"])
    father_keys = _cnv_segment_keys(paths["father"])
    shared_with_both = child_keys & mother_keys & father_keys
    shared_with_mother_only = (child_keys & mother_keys) - father_keys
    shared_with_father_only = (child_keys & father_keys) - mother_keys
    child_only = child_keys - (mother_keys | father_keys)
    child_basis_total = len(child_keys)

    payload = _module_base("cnv")
    payload.update(
        {
            "status": "ok",
            "summary_type": "child_parent_presence_partition",
            "metrics": {
                "child_basis_total": child_basis_total,
                "shared_with_both_parents": len(shared_with_both),
                "shared_with_mother_only": len(shared_with_mother_only),
                "shared_with_father_only": len(shared_with_father_only),
                "child_only": len(child_only),
            },
            "notes": [
                "CNV comparison uses exact segment+state matching on (chrom,pos,END,ref,alt,SVTYPE,CN).",
                "child_only means absent in both parent callsets under current CNV matching rules; not automatically confirmed de novo.",
            ],
        }
    )
    return payload


                         
                                                
                                                                      
# Summarize trio TR concordance on loci callable in all three samples.
def _summarize_tr(context: CompareContext, unit: dict[str, Any]) -> dict[str, Any]:
    run_dir = context.run_dir
    samples = unit["samples"]
    paths = {
        "child": run_dir / "data" / "samples" / samples["child"] / "tr" / "trgt.vcf.gz",
        "mother": run_dir / "data" / "samples" / samples["mother"] / "tr" / "trgt.vcf.gz",
        "father": run_dir / "data" / "samples" / samples["father"] / "tr" / "trgt.vcf.gz",
    }
    present_paths = {k: v if v.exists() else None for k, v in paths.items()}
    artifact_state = _artifact_status(present_paths)
    if artifact_state != "ok":
        return _module_missing_summary(
            "tr",
            artifact_state,
            "trgt_callable_locus_comparison",
            present_paths,
            ["TRGT pedigree summary requires child+mother+father TRGT VCF artifacts."],
        )

    child_calls = _tr_callable_signatures(paths["child"])
    mother_calls = _tr_callable_signatures(paths["mother"])
    father_calls = _tr_callable_signatures(paths["father"])
    shared_keys = set(child_calls) & set(mother_calls) & set(father_calls)
    child_matches_mother_only = 0
    child_matches_father_only = 0
    child_matches_both = 0
    child_differs_from_both = 0
    for key in shared_keys:
        child_sig = child_calls[key]
        mother_sig = mother_calls[key]
        father_sig = father_calls[key]
        same_m = child_sig == mother_sig
        same_f = child_sig == father_sig
        if same_m and same_f:
            child_matches_both += 1
        elif same_m:
            child_matches_mother_only += 1
        elif same_f:
            child_matches_father_only += 1
        else:
            child_differs_from_both += 1
    all_keys = set(child_calls) | set(mother_calls) | set(father_calls)
    callable_union = len(all_keys)
    noncomparable_or_partial = len(all_keys - shared_keys)
    payload = _module_base("tr")
    payload.update(
        {
            "status": "ok",
            "summary_type": "trgt_callable_locus_comparison",
            "metrics": {
                "trio_comparable_loci": len(shared_keys),
                "callable_union_loci": callable_union,
                "child_matches_both": child_matches_both,
                "child_matches_mother_only": child_matches_mother_only,
                "child_matches_father_only": child_matches_father_only,
                "child_differs_from_both": child_differs_from_both,
                "noncomparable_or_partial": noncomparable_or_partial,
            },
            "notes": [
                "TRGT trio-comparable loci are the intersection of callable loci across child, mother, and father.",
                "noncomparable_or_partial is computed as callable-locus union minus trio intersection.",
                "Callable-locus union can exceed any single-sample TR row count because callable sets differ across samples.",
                "Locus matching uses exact callable signature fields (GT with optional AL/ALEN/DIFF).",
            ],
        }
    )
    return payload


                                  
                                                         
                                                                               
# Summarize trio methylation agreement and child-parent differential sites.
def _summarize_methylation(context: CompareContext, unit: dict[str, Any]) -> dict[str, Any]:
    run_dir = context.run_dir
    samples = unit["samples"]
    paths = {
        "child": _methylation_path(run_dir, samples["child"]),
        "mother": _methylation_path(run_dir, samples["mother"]),
        "father": _methylation_path(run_dir, samples["father"]),
    }
    artifact_state = _artifact_status(paths)
    if artifact_state != "ok":
        return _module_missing_summary(
            "methylation",
            artifact_state,
            "shared_callability_differential",
            paths,
            ["Methylation pedigree summary requires child+mother+father methylation artifacts."],
        )

    child_sites = _methylation_sites(paths["child"])
    mother_sites = _methylation_sites(paths["mother"])
    father_sites = _methylation_sites(paths["father"])
    shared = set(child_sites) & set(mother_sites) & set(father_sites)
    differential_vs_mother = 0
    differential_vs_father = 0
    for site in shared:
        cv = child_sites[site]
        mv = mother_sites[site]
        fv = father_sites[site]
        if abs(cv - mv) >= _METHYL_DEVIATE_THRESHOLD:
            differential_vs_mother += 1
        if abs(cv - fv) >= _METHYL_DEVIATE_THRESHOLD:
            differential_vs_father += 1
    all_sites = set(child_sites) | set(mother_sites) | set(father_sites)
    callable_union_sites = len(all_sites)
    incomplete_or_nonshared = len(all_sites - shared)
    payload = _module_base("methylation")
    payload.update(
        {
            "status": "ok",
            "summary_type": "shared_callability_differential",
            "metrics": {
                "shared_callable_sites": len(shared),
                "callable_union_sites": callable_union_sites,
                "child_vs_mother_differential_sites": differential_vs_mother,
                "child_vs_father_differential_sites": differential_vs_father,
                "incomplete_or_nonshared_callability": incomplete_or_nonshared,
            },
            "notes": [
                "Shared callable sites are the trio intersection of callable CpG sites across child, mother, and father.",
                "incomplete_or_nonshared_callability is computed as callable-site union minus trio shared callable sites.",
                "These trio-basis callability counts are not on the same denominator as single-sample CpG totals.",
                f"Differential sites are counted at absolute child-parent delta >= {_METHYL_DEVIATE_THRESHOLD:.1f} percentage points.",
            ],
        }
    )
    return payload


                            
                                                   
                                                                      
# Summarize mtDNA variant sharing patterns across the trio.
def _summarize_mtdna(context: CompareContext, unit: dict[str, Any]) -> dict[str, Any]:
    samples = unit["samples"]
    paths = {
        "child": _mtdna_path(context.run_dir, samples["child"]),
        "mother": _mtdna_path(context.run_dir, samples["mother"]),
        "father": _mtdna_path(context.run_dir, samples["father"]),
    }
    artifact_state = _artifact_status(paths)
    if artifact_state != "ok":
        return _module_missing_summary(
            "mtdna",
            artifact_state,
            "child_parent_presence_partition",
            paths,
            [
                "mtDNA pedigree summary requires child+mother+father mtDNA variant VCF artifacts.",
                "Missing parent artifacts are not interpreted as variant absence.",
            ],
        )

    child_keys = _mtdna_keys_from_path(paths["child"])
    mother_keys = _mtdna_keys_from_path(paths["mother"])
    father_keys = _mtdna_keys_from_path(paths["father"])
    shared_with_both = child_keys & mother_keys & father_keys
    shared_with_mother_only = (child_keys & mother_keys) - father_keys
    shared_with_father_only = (child_keys & father_keys) - mother_keys
    child_only = child_keys - (mother_keys | father_keys)
    child_basis_total = len(child_keys)

    payload = _module_base("mtdna")
    payload.update(
        {
            "status": "ok",
            "summary_type": "child_parent_presence_partition",
            "metrics": {
                "child_basis_total": child_basis_total,
                "shared_with_both_parents": len(shared_with_both),
                "shared_with_mother_only": len(shared_with_mother_only),
                "shared_with_father_only": len(shared_with_father_only),
                "child_only": len(child_only),
            },
            "notes": [
                "mtDNA pedigree summary currently uses presence/absence of exact variant keys.",
                "No heteroplasmy-shift pedigree classification is applied in this summary.",
            ],
        }
    )
    return payload


                                
                                                       
                                                                                
# Run one module summarizer with guarded error handling.
def _safe_module_summary(module_key: str, context: CompareContext, unit: dict[str, Any]) -> dict[str, Any]:
    try:
        if module_key == "snv":
            return _summarize_snv(context, unit)
        if module_key == "sv":
            return _summarize_sv(context, unit)
        if module_key == "cnv":
            return _summarize_cnv(context, unit)
        if module_key == "tr":
            return _summarize_tr(context, unit)
        if module_key == "methylation":
            return _summarize_methylation(context, unit)
        if module_key == "mtdna":
            return _summarize_mtdna(context, unit)
        payload = _module_base(module_key)
        payload.update({"status": "unsupported", "summary_type": "unsupported", "notes": ["Unknown pedigree module key."]})
        return payload
    except Exception as exc:                
        payload = _module_base(module_key)
        payload.update(
            {
                "status": "unsupported",
                "summary_type": "unsupported",
                "notes": [f"Module summarization error: {exc}"],
            }
        )
        return payload


                     
             
                                      
# Build the full pedigree compare scope payload for all eligible units.
def run_scope(context: CompareContext) -> dict:
    manifest = context.manifest
    compare_cfg = (manifest.get("modules") or {}).get("compare") or {}
    if not bool(compare_cfg.get("pedigree_classify")):
        return {
            "status": "disabled",
            "reason_code": "scope_disabled",
            "reason": "compare.pedigree_classify=false",
            "units": {},
        }

    run_mode = str(((manifest.get("run") or {}).get("mode")) or "").strip()
    if run_mode != "cohort":
        return {
            "status": "not_configured",
            "reason_code": "incompatible_run_mode",
            "reason": "pedigree compare requires run.mode=cohort",
            "units": {},
        }

    cohort_pedigree = ((manifest.get("cohort") or {}).get("pedigree") or {})
    if not bool(cohort_pedigree.get("enabled")):
        return {
            "status": "not_configured",
            "reason_code": "pedigree_disabled",
            "reason": "cohort.pedigree.enabled=false",
            "units": {},
        }

    units, issues = _pedigree_units(context)
    if not units:
        return {
            "status": "not_configured",
            "reason_code": "no_eligible_units",
            "reason": "No matched child/mother/father tissue units were derived.",
            "units": {},
            "issues": issues,
        }

    enabled_modules = _enabled_pedigree_modules(manifest)
    if not enabled_modules:
        return {
            "status": "not_configured",
            "reason_code": "no_pedigree_modules_enabled",
            "reason": "No pedigree-relevant modules are enabled for compare output.",
            "units": {},
            "issues": issues,
        }

    out_units: dict[str, Any] = {}
    pedigree_dir = context.run_dir / "data" / "cohort" / "compare" / "pedigree"
    for unit in units:
        unit_id = unit["unit_id"]
        rel = unit["relationship"]
        samples = unit["samples"]
        tissue = unit["tissue"]
        modules_payload: dict[str, Any] = {}
        for module_key in enabled_modules:
            module_summary = _safe_module_summary(module_key, context, unit)
            modules_payload[module_key] = module_summary
            write_json(
                pedigree_dir / f"pedigree_{unit_id}__{module_key}.summary.json",
                module_summary,
            )
        out_units[unit_id] = {
            "scope": "pedigree",
            "scope_type": "pedigree",
            "scope_id": unit_id,
            "unit_type": "child_mother_father",
            "tissue": tissue,
            "child_mouse_id": rel["child"],
            "mother_mouse_id": rel["mother"],
            "father_mouse_id": rel["father"],
            "child_sample_id": samples["child"],
            "mother_sample_id": samples["mother"],
            "father_sample_id": samples["father"],
                                                                    
            "relationship": _relationship_shell(rel),
            "samples": dict(samples),
            "modules": modules_payload,
        }

    payload: dict[str, Any] = {"status": "ok", "units": out_units}
    if issues:
        payload["issues"] = issues
    return payload
