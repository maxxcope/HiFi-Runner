from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel

from .spec_models import SpecBundle
from .abort import abort_requested
from .resource_policy import resolve_task_resources

                                                                    
                                                                          
SV_DISCOVER_LARGE_CONTIG_BP = 150_000_000
SV_DISCOVER_WINDOW_BP = 25_000_000

_SV_PLAN_LOG = logging.getLogger(__name__)


class TaskDef(BaseModel):
    task_id: str
    module_name: str
    scope_key: str
    inputs: list[str]
    outputs: list[str]
    params: dict[str, Any]
    resources: dict[str, Any]
    runner_key: str


class TaskGraph(BaseModel):
    nodes: list[TaskDef]
    edges: list[tuple[str, str]]
    determinism_hash: str


                          
                                                 
                                                                   
def _artifact_path(spec: SpecBundle, key: str, sample_id: str | None, cohort_id: str | None) -> str:
    art = spec.artifacts.artifacts.get(key)
    if art is None:
        raise RuntimeError(f"Unknown artifact: {key}")
    if art.alias_of:
        if art.alias_of.endswith(".index"):
            base_key = art.alias_of.rsplit(".", 1)[0]
            base = spec.artifacts.artifacts.get(base_key)
            if base is None or base.index is None or base.index.path is None:
                raise RuntimeError(f"Alias {key} references missing index: {art.alias_of}")
            path = base.index.path
        else:
            alias = art.alias_of.split(".")[0]
            return _artifact_path(spec, alias, sample_id, cohort_id)
    else:
        if art.path:
            path = art.path
        elif art.path_prefix:
            path = art.path_prefix
        elif art.glob:
            path = art.glob
        else:
            raise RuntimeError(f"Artifact {key} has no path/path_prefix/glob")
    if sample_id:
        path = path.replace("{sample_id}", sample_id)
    if cohort_id:
        path = path.replace("{cohort_id}", cohort_id)
    return path


                                    
                                                           
                                                                            
def _artifact_expected_files(spec: SpecBundle, key: str, sample_id: str | None, cohort_id: str | None) -> list[str]:
    art = spec.artifacts.artifacts.get(key)
    if art is None or not art.expected_files:
        return []
    out: list[str] = []
    for p in art.expected_files:
        if sample_id:
            p = p.replace("{sample_id}", sample_id)
        if cohort_id:
            p = p.replace("{cohort_id}", cohort_id)
        out.append(p)
    return out


                                     
                            
                                                                          
def _resolve_virtual_artifact(key: str, entry_mode: str) -> str:
    if key == "aligned_bam_or_staged_bam":
        return "aligned_bam"
    if key == "aligned_bai_or_staged_bai":
        return "aligned_bai"
    return key


                           
                                                  
                                                                      
def _module_enabled(manifest: dict[str, Any], key: str) -> bool:
    mod = (manifest.get("modules") or {}).get(key) or {}
    return bool(mod.get("enabled"))


                         
                
                                                                       
def _merge_params(spec_params: dict[str, Any] | None, cfg_params: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(spec_params or {})
    for k, v in (cfg_params or {}).items():
        merged[k] = v
    return merged


                             
                                                    
def _module_resources(
    manifest: dict[str, Any],
    module_key: str,
    runner_key: str,
    params: dict[str, Any],
    *,
    use_gpu: bool = False,
) -> dict[str, Any]:
    run_cfg = (manifest.get("run") or {}).copy()
    module_cfg = ((manifest.get("modules") or {}).get(module_key) or {}).copy()
    task_params = dict(params or {})
    if use_gpu:
                                                                      
        task_params.setdefault("use_gpu", True)
    return resolve_task_resources(runner_key, run_cfg, module_cfg, task_params)


                             
                    
                                                                                       
def _validate_min_mem(module_key: str, params: dict[str, Any]) -> None:
    min_mem = params.get("min_required_mem_gb")
    if min_mem is None:
        return
    mem_gb = int(params.get("mem_gb") or 0)
    if mem_gb < int(min_mem):
        raise RuntimeError(f"{module_key}.mem_gb below minimum required ({mem_gb} < {min_mem}).")


                         
                                                
                                                                       
def _make_task_id(kind: str, scope_key: str) -> str:
    return f"{kind}__{scope_key}"


                      
                                             
                                                                 
def _add_edges(edges: list[tuple[str, str]], srcs: Iterable[str], dst: str) -> None:
    for s in srcs:
        edges.append((s, dst))


                                
                                                       
                                                  
def _system_total_mem_gb() -> int:
    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return max(1, int(pages * page_size / (1024**3)))
        except Exception:
            pass
    return 1


                               
                      
                                                      
def _ensure_not_aborted(run_id: str) -> None:
    if abort_requested(run_id):
        raise RuntimeError("Run aborted during planning.")


                                  
                         
                                                                     
def _run_dir_from_manifest(manifest: dict[str, Any]) -> Path:
    raw = str(((manifest.get("run") or {}).get("run_dir")) or "").strip()
    if not raw:
        raise RuntimeError("manifest.run.run_dir is required for host-path planning.")
    return Path(raw).expanduser()


                      
                                             
                                                                       
def _host_path(run_dir: Path, path_str: str) -> str:
    p = Path(path_str)
    if p.is_absolute():
        return str(p)
    return str(run_dir / path_str)


                               
                                                      
                                                                           
def _safe_task_fragment(raw: str, *, max_len: int = 48) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in raw).strip("._-")
    if not cleaned:
        cleaned = "region"
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
                                                                        
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    return f"{cleaned}_{digest}"


                             
                                                    
                                                          
def _contigs_from_fai(fai_path: Path) -> list[str]:
    contigs: list[str] = []
    seen: set[str] = set()
    for line in fai_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if not parts:
            continue
        name = parts[0].strip()
        if not name or name in seen:
            continue
        seen.add(name)
        contigs.append(name)
    return contigs


                                          
                                                                 
                                                                   
def _contigs_with_lengths_from_fai(fai_path: Path) -> list[tuple[str, int | None]]:
    contigs: list[tuple[str, int | None]] = []
    seen: set[str] = set()
    for line in fai_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if not parts:
            continue
        name = parts[0].strip()
        if not name or name in seen:
            continue
        length: int | None = None
        if len(parts) > 1:
            try:
                length = int(parts[1])
            except ValueError:
                length = None
        seen.add(name)
        contigs.append((name, length))
    return contigs


                               
                                                      
                                                               
def _contigs_from_fasta(fasta_path: Path) -> list[str]:
    contigs: list[str] = []
    seen: set[str] = set()
    with fasta_path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.startswith(">"):
                continue
            header = line[1:].strip()
            if not header:
                continue
            name = header.split()[0].strip()
            if not name or name in seen:
                continue
            seen.add(name)
            contigs.append(name)
    return contigs


                                    
                                                           
                                                                  
def _contigs_from_bam_header(bam_path: Path) -> list[str]:
    cmd = ["samtools", "view", "-H", str(bam_path)]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if res.returncode != 0:
        return []
    contigs: list[str] = []
    seen: set[str] = set()
    for line in res.stdout.splitlines():
        if not line.startswith("@SQ"):
            continue
        name: str | None = None
        for part in line.split("\t"):
            if part.startswith("SN:"):
                name = part[3:].strip()
                break
        if not name or name in seen:
            continue
        seen.add(name)
        contigs.append(name)
    return contigs


                                                 
                                                                        
                                                                         
def _contigs_with_lengths_from_bam_header(bam_path: Path) -> list[tuple[str, int | None]]:
    cmd = ["samtools", "view", "-H", str(bam_path)]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if res.returncode != 0:
        return []
    contigs: list[tuple[str, int | None]] = []
    seen: set[str] = set()
    for line in res.stdout.splitlines():
        if not line.startswith("@SQ"):
            continue
        name: str | None = None
        length: int | None = None
        for part in line.split("\t"):
            if part.startswith("SN:"):
                name = part[3:].strip()
            elif part.startswith("LN:"):
                try:
                    length = int(part[3:].strip())
                except ValueError:
                    length = None
        if not name or name in seen:
            continue
        seen.add(name)
        contigs.append((name, length))
    return contigs


                                    
                                                           
                                                                                    
def _sv_regions_and_stats_from_contigs(
    contigs: list[tuple[str, int | None]],
) -> tuple[list[str], int]:
    regions: list[str] = []
    windowed_contigs = 0
    for contig_name, contig_len in contigs:
        if (
            contig_len is None
            or contig_len <= SV_DISCOVER_LARGE_CONTIG_BP
            or SV_DISCOVER_WINDOW_BP <= 0
        ):
            regions.append(contig_name)
            continue
        windowed_contigs += 1
        start = 1
        while start <= contig_len:
            end = min(start + SV_DISCOVER_WINDOW_BP - 1, contig_len)
            regions.append(f"{contig_name}:{start}-{end}")
            start = end + 1
    return regions, windowed_contigs


def _sv_plan_sv_discover_regions(
    manifest: dict[str, Any],
    sample_ids: list[str],
    sample_by_id: dict[str, dict[str, Any]],
    run_dir: Path | None = None,
) -> tuple[list[str], dict[str, Any]]:
    meta_base: dict[str, Any] = {
        "sv_window_bp": SV_DISCOVER_WINDOW_BP,
        "sv_large_contig_bp": SV_DISCOVER_LARGE_CONTIG_BP,
    }
    reference = manifest.get("reference") or {}
    fai_raw = str(reference.get("fai_path") or "").strip()
    if fai_raw:
        fai_path = Path(fai_raw).expanduser()
        if fai_path.exists():
            contigs = _contigs_with_lengths_from_fai(fai_path)
            if contigs:
                regions, wc = _sv_regions_and_stats_from_contigs(contigs)
                return regions, {
                    **meta_base,
                    "sv_length_source": "manifest_fai",
                    "sv_windowed_contig_count": wc,
                }
    if run_dir is not None:
        run_fai = run_dir / "reference" / "reference.fasta.fai"
        if run_fai.exists():
            contigs = _contigs_with_lengths_from_fai(run_fai)
            if contigs:
                regions, wc = _sv_regions_and_stats_from_contigs(contigs)
                return regions, {
                    **meta_base,
                    "sv_length_source": "staged_reference_fai",
                    "sv_windowed_contig_count": wc,
                }
    fasta_raw = str(reference.get("fasta_path") or "").strip()
    if not fasta_raw:
        raise RuntimeError("sv requires reference.fasta_path to derive region sharding.")
    fasta_path = Path(fasta_raw).expanduser()
    if not fasta_path.exists():
        raise RuntimeError(f"sv reference fasta does not exist: {fasta_path}")
    fasta_contigs = _contigs_from_fasta(fasta_path)
    for sid in sample_ids:
        sample = sample_by_id.get(sid) or {}
        bam_raw = str(sample.get("bam_path") or "").strip()
        if not bam_raw:
            continue
        bam_path = Path(bam_raw).expanduser()
        if not bam_path.exists():
            continue
        bam_contigs = _contigs_with_lengths_from_bam_header(bam_path)
        if not bam_contigs:
            continue
        if not fasta_contigs:
            regions, wc = _sv_regions_and_stats_from_contigs(bam_contigs)
            return regions, {
                **meta_base,
                "sv_length_source": "bam_header",
                "sv_windowed_contig_count": wc,
            }
        bam_len_by_name: dict[str, int | None] = {name: length for name, length in bam_contigs}
        if all(name in bam_len_by_name for name in fasta_contigs):
            ordered_contigs = [(name, bam_len_by_name.get(name)) for name in fasta_contigs]
            regions, wc = _sv_regions_and_stats_from_contigs(ordered_contigs)
            return regions, {
                **meta_base,
                "sv_length_source": "bam_header_with_fasta_order",
                "sv_windowed_contig_count": wc,
            }

    if fasta_contigs:
        regions, wc = _sv_regions_and_stats_from_contigs([(name, None) for name in fasta_contigs])
        return regions, {
            **meta_base,
            "sv_length_source": "fasta_contignames_only",
            "sv_windowed_contig_count": wc,
        }
    raise RuntimeError(
        f"Could not derive any SV regions from reference ({fasta_path}) or sample BAM headers."
    )


def _sv_regions_from_reference(
    manifest: dict[str, Any],
    sample_ids: list[str],
    sample_by_id: dict[str, dict[str, Any]],
    run_dir: Path | None = None,
) -> list[str]:
    regions, _meta = _sv_plan_sv_discover_regions(manifest, sample_ids, sample_by_id, run_dir=run_dir)
    return regions


                            
                    
                                                
def build_task_graph(manifest: dict[str, Any], spec: SpecBundle) -> TaskGraph:
    run_id = str((manifest.get("run") or {}).get("run_id") or "")
    _ensure_not_aborted(run_id)
    entry_mode = manifest["run"]["entry_mode"]
    cohort_id = manifest["run"]["cohort_id"]
    cohort_scope_key = "cohort"
    sample_ids = [s["sample_id"] for s in manifest.get("samples", [])]

    nodes: list[TaskDef] = []
    edges: list[tuple[str, str]] = []

    validate_tasks: dict[str, str] = {}
    align_tasks: dict[str, str] = {}
    ref_index_task_id: str | None = None
    snv_tasks: dict[str, str] = {}
    sv_pbsv_discover_tasks: dict[str, list[str]] = {}
    sv_pbsv_discover_outputs: dict[str, list[str]] = {}
    sv_sample_index_tasks: dict[str, str] = {}
    sv_tasks_for_compare: list[str] = []
    cnv_tasks: dict[str, str] = {}
    tr_tasks: dict[str, str] = {}
    methylation_tasks: dict[str, str] = {}
    mtdna_tasks: dict[str, str] = {}
    sv_call_task_id: str | None = None
    sv_index_task_id: str | None = None

    run_dir = _run_dir_from_manifest(manifest)
    sample_by_id: dict[str, dict[str, Any]] = {
        str(s.get("sample_id")): s for s in (manifest.get("samples") or []) if s.get("sample_id")
    }

                                                                            
    for sid in sample_ids:
        _ensure_not_aborted(run_id)
        sample = sample_by_id.get(sid) or {}
        input_bam = str(sample.get("bam_path") or "")
        input_bai = str(sample.get("bai_path") or "")
        inputs = [input_bam]
        if input_bai:
            inputs.append(input_bai)
        task_id = _make_task_id("validate_inputs", sid)
        validate_resources = resolve_task_resources(
            "validate_inputs",
            manifest.get("run") or {},
            {},
            {},
        )
        nodes.append(
            TaskDef(
                task_id=task_id,
                module_name="validate_inputs",
                scope_key=sid,
                inputs=inputs,
                outputs=[],
                params={"entry_mode": entry_mode},
                resources=validate_resources,
                runner_key="validate_inputs",
            )
        )
        validate_tasks[sid] = task_id

                               
    if entry_mode == "raw_hifi" and _module_enabled(manifest, "align"):
        params = _merge_params(spec.modules.modules["align"].params, manifest["modules"]["align"])
        _validate_min_mem("align", params)
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            task_id = _make_task_id("align", sid)
            sample = sample_by_id.get(sid) or {}
            raw_bam_host = str(sample.get("bam_path") or "")
            raw_bai_host = str(sample.get("bai_path") or "")
            outputs = [
                _artifact_path(spec, "aligned_bam", sid, None),
                _artifact_path(spec, "aligned_bai", sid, None),
            ]
            inputs = [
                raw_bam_host,
            ]
            if raw_bai_host:
                inputs.append(raw_bai_host)
            task_params = dict(params)
            task_params["raw_bam_host"] = raw_bam_host
            task_params["raw_bai_host"] = raw_bai_host
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="align",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params=task_params,
                    resources=_module_resources(manifest, "align", "align", task_params),
                    runner_key="align",
                )
            )
            edges.append((validate_tasks[sid], task_id))
            align_tasks[sid] = task_id

    ref_fasta_path = (manifest.get("reference") or {}).get("fasta_path")
    ref_fai_path = (manifest.get("reference") or {}).get("fai_path")
    container_ref_fasta = "/reference/reference.fasta" if ref_fasta_path else None
    container_ref_fai = "/reference/reference.fasta.fai" if (ref_fai_path or ref_fasta_path) else None
    needs_ref_index = bool(ref_fasta_path) and not ref_fai_path
    if needs_ref_index:
        task_id = _make_task_id("ref_index", "reference")
        ref_resources = resolve_task_resources(
            "ref_index",
            manifest.get("run") or {},
            {},
            {},
        )
        nodes.append(
            TaskDef(
                task_id=task_id,
                module_name="ref_index",
                scope_key="reference",
                inputs=["reference/reference.fasta"],
                outputs=["reference/reference.fasta.fai"],
                params={},
                resources=ref_resources,
                runner_key="ref_index",
            )
        )
        ref_index_task_id = task_id

                                        
                                                                
                                                  
    def upstream_task_for_sample(sid: str) -> str:
        if entry_mode == "raw_hifi":
            return align_tasks[sid]
        return validate_tasks[sid]

                                         
                                                                 
                                                  
    def analysis_paths_for_sample(sid: str) -> tuple[str, str]:
        if entry_mode == "raw_hifi":
            return (
                _host_path(run_dir, _artifact_path(spec, "aligned_bam", sid, None)),
                _host_path(run_dir, _artifact_path(spec, "aligned_bai", sid, None)),
            )
        sample = sample_by_id.get(sid) or {}
        bam_host = str(sample.get("bam_path") or "")
        bai_host = str(sample.get("bai_path") or "")
        if not bam_host or not bai_host:
            raise RuntimeError(
                f"analysis BAM/BAI host paths missing for sample {sid} in entry_mode={entry_mode}"
            )
        return (bam_host, bai_host)

    qc_tasks: dict[str, str] = {}
        
    if _module_enabled(manifest, "qc"):
        params = _merge_params(spec.modules.modules["qc"].params, manifest["modules"]["qc"])
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            task_id = _make_task_id("qc", sid)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
            inputs = [
                analysis_bam_host,
                analysis_bai_host,
            ]
            outputs = [
                _artifact_path(spec, "qc_samtools_stats_txt", sid, None),
                *_artifact_expected_files(spec, "qc_mosdepth_prefix", sid, None),
                _artifact_path(spec, "qc_sanity_json", sid, None),
            ]
            task_params = dict(params)
            task_params["analysis_bam_host"] = analysis_bam_host
            task_params["analysis_bai_host"] = analysis_bai_host
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="qc",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params=task_params,
                    resources=_module_resources(manifest, "qc", "qc", task_params),
                    runner_key="qc",
                )
            )
            edges.append((upstream_task_for_sample(sid), task_id))
            qc_tasks[sid] = task_id

               
    if _module_enabled(manifest, "toolcheck"):
        params = _merge_params(spec.modules.modules["toolcheck"].params, manifest["modules"]["toolcheck"])
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            task_id = _make_task_id("toolcheck", sid)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
            inputs = [
                analysis_bam_host,
                analysis_bai_host,
            ]
            outputs = [
                _artifact_path(spec, "toolcheck_idxstats_txt", sid, None),
            ]
            task_params = dict(params)
            task_params["analysis_bam_host"] = analysis_bam_host
            task_params["analysis_bai_host"] = analysis_bai_host
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="toolcheck",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params=task_params,
                    resources=_module_resources(manifest, "toolcheck", "toolcheck", task_params),
                    runner_key="toolcheck",
                )
            )
            edges.append((upstream_task_for_sample(sid), task_id))

                                                                                         
    if _module_enabled(manifest, "snv"):
        if not (manifest.get("reference") or {}).get("fasta_path"):
            raise RuntimeError("snv requires reference.fasta_path in manifest.")
        params = _merge_params(spec.modules.modules["snv"].params, manifest["modules"]["snv"])
        params["use_gpu"] = bool(params.get("use_gpu"))
        _validate_min_mem("snv", params)
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
                                                   
                                                                                                 
                                                                                    
                                                                       
            make_resources = _module_resources(manifest, "snv", "snv_make_examples", params)
            num_shards = make_resources["threads"]
            threads = make_resources["threads"]
            parallelism = int(
                params.get("make_examples_parallelism")
                or min(num_shards, threads, 32)
            )
            make_examples_outputs = [
                f"data/samples/{sid}/snv/intermediate/make_examples.tfrecord-{i:05d}-of-{num_shards:05d}.gz"
                for i in range(num_shards)
            ]
            gvcf_outputs = [
                f"data/samples/{sid}/snv/intermediate/gvcf.tfrecord-{i:05d}-of-{num_shards:05d}.gz"
                for i in range(num_shards)
            ]
            make_outputs = make_examples_outputs + gvcf_outputs
            make_id = _make_task_id("snv_make_examples", sid)
            make_inputs = [
                analysis_bam_host,
                analysis_bai_host,
                container_ref_fasta or "",
                container_ref_fai or "reference/reference.fasta.fai",
            ]
            make_params = dict(params)
            make_params["make_examples_parallelism"] = parallelism
            make_params["analysis_bam_host"] = analysis_bam_host
            make_params["analysis_bai_host"] = analysis_bai_host
            nodes.append(
                TaskDef(
                    task_id=make_id,
                    module_name="snv",
                    scope_key=sid,
                    inputs=make_inputs,
                    outputs=make_outputs,
                    params=make_params,
                    resources=make_resources,
                    runner_key="snv_make_examples",
                )
            )
            edges.append((upstream_task_for_sample(sid), make_id))
            if sid in qc_tasks:
                edges.append((qc_tasks[sid], make_id))
            if ref_index_task_id:
                edges.append((ref_index_task_id, make_id))

                                                                                                      
                                                                                                     
            call_id = _make_task_id("snv_call_variants", sid)
            call_inputs = make_examples_outputs.copy()
            call_outputs = [f"data/samples/{sid}/snv/intermediate/call_variants_output.tfrecord.gz"]
            call_params = dict(params)
            call_params["make_examples_num_shards"] = num_shards
            call_params["call_variants_num_shards"] = num_shards
            nodes.append(
                TaskDef(
                    task_id=call_id,
                    module_name="snv",
                    scope_key=sid,
                    inputs=call_inputs,
                    outputs=call_outputs,
                    params=call_params,
                    resources=_module_resources(
                        manifest,
                        "snv",
                        "snv_call_variants",
                        call_params,
                        use_gpu=params["use_gpu"],
                    ),
                    runner_key="snv_call_variants",
                )
            )
            edges.append((make_id, call_id))

                                                                                                             
            post_id = _make_task_id("snv_postprocess", sid)
            post_inputs = call_outputs.copy() + gvcf_outputs.copy()
            post_outputs = [
                _artifact_path(spec, "snv_vcf_gz", sid, None),
                _artifact_path(spec, "snv_vcf_tbi", sid, None),
                _artifact_path(spec, "snv_gvcf_gz", sid, None),
                _artifact_path(spec, "snv_gvcf_tbi", sid, None),
            ]
            post_params = dict(params)
            post_params["make_examples_num_shards"] = num_shards
            post_params["call_variants_num_shards"] = num_shards
            nodes.append(
                TaskDef(
                    task_id=post_id,
                    module_name="snv",
                    scope_key=sid,
                    inputs=post_inputs,
                    outputs=post_outputs,
                    params=post_params,
                    resources=_module_resources(manifest, "snv", "snv_postprocess", params),
                    runner_key="snv_postprocess",
                )
            )
            edges.append((call_id, post_id))
            snv_tasks[sid] = post_id                                                                   

                         
    if _module_enabled(manifest, "sv"):
        if not (manifest.get("reference") or {}).get("fasta_path"):
            raise RuntimeError("sv requires reference.fasta_path in manifest.")
        params = _merge_params(spec.modules.modules["sv"].params, manifest["modules"]["sv"])
        _validate_min_mem("sv", params)
        sv_cfg = (manifest.get("modules") or {}).get("sv") or {}
        callers = ["pbsv"]

        for caller in callers:
            if caller == "pbsv":
                sv_regions, sv_plan_meta = _sv_plan_sv_discover_regions(
                    manifest, sample_ids, sample_by_id, run_dir=run_dir
                )
                sv_plan_payload = {
                    "sv_region_count": len(sv_regions),
                    "sv_windowed_contig_count": sv_plan_meta["sv_windowed_contig_count"],
                    "sv_window_bp": sv_plan_meta["sv_window_bp"],
                    "sv_large_contig_bp": sv_plan_meta["sv_large_contig_bp"],
                    "sv_length_source": sv_plan_meta["sv_length_source"],
                }
                try:
                    sv_plan_path = run_dir / "logs" / "sv_discover_region_plan.json"
                    sv_plan_path.parent.mkdir(parents=True, exist_ok=True)
                    sv_plan_path.write_text(json.dumps(sv_plan_payload, indent=2) + "\n", encoding="utf-8")
                except OSError:
                    pass
                _SV_PLAN_LOG.info("sv_discover_region_plan %s", json.dumps(sv_plan_payload, sort_keys=True))
                for sid in sample_ids:
                    _ensure_not_aborted(run_id)
                    analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
                    sample_discover_task_ids: list[str] = []
                    sample_discover_outputs: list[str] = []
                    for region_idx, region_name in enumerate(sv_regions):
                        region_fragment = _safe_task_fragment(region_name)
                        task_scope = f"{sid}__{region_idx:04d}_{region_fragment}"
                        task_id = _make_task_id("sv_pbsv_discover", task_scope)
                        inputs = [
                            analysis_bam_host,
                            analysis_bai_host,
                        ]
                        region_out = (
                            f"data/samples/{sid}/sv/pbsv/regions/"
                            f"{region_idx:04d}_{region_fragment}.svsig.gz"
                        )
                        outputs = [region_out]
                        task_params = dict(params)
                        task_params["caller"] = "pbsv"
                        task_params["analysis_bam_host"] = analysis_bam_host
                        task_params["analysis_bai_host"] = analysis_bai_host
                        task_params["sv_region"] = region_name
                        task_params["sv_region_count"] = len(sv_regions)
                        task_params["sv_region_index"] = region_idx
                        task_params["sv_length_source"] = sv_plan_meta["sv_length_source"]
                        task_params["sv_window_bp"] = sv_plan_meta["sv_window_bp"]
                        task_params["sv_large_contig_bp"] = sv_plan_meta["sv_large_contig_bp"]
                        task_params["sv_windowed_contig_count"] = sv_plan_meta["sv_windowed_contig_count"]
                        nodes.append(
                            TaskDef(
                                task_id=task_id,
                                module_name="sv",
                                scope_key=sid,
                                inputs=inputs,
                                outputs=outputs,
                                params=task_params,
                                resources=_module_resources(manifest, "sv", "sv_discover", task_params),
                                runner_key="sv_discover",
                            )
                        )
                        edges.append((upstream_task_for_sample(sid), task_id))
                        if sid in qc_tasks:
                            edges.append((qc_tasks[sid], task_id))
                        sample_discover_task_ids.append(task_id)
                        sample_discover_outputs.append(region_out)
                    sv_pbsv_discover_tasks[sid] = sample_discover_task_ids
                    sv_pbsv_discover_outputs[sid] = sample_discover_outputs

                                                                                              
                    sample_call_task_id = _make_task_id("sv_call", sid)
                    sample_call_inputs = list(sample_discover_outputs)
                    sample_call_inputs.append(container_ref_fasta or "")
                    sample_call_inputs.append(container_ref_fai or "reference/reference.fasta.fai")
                    sample_call_outputs = [f"data/samples/{sid}/sv/pbsv/{sid}.sv.vcf"]
                    sample_call_params = dict(params)
                    sample_call_params["sample_ids"] = [sid]
                    sample_call_params["caller"] = "pbsv"
                    sample_call_params["sv_region_count"] = len(sample_discover_outputs)
                    nodes.append(
                        TaskDef(
                            task_id=sample_call_task_id,
                            module_name="sv",
                            scope_key=sid,
                            inputs=sample_call_inputs,
                            outputs=sample_call_outputs,
                            params=sample_call_params,
                            resources=_module_resources(manifest, "sv", "sv_call", sample_call_params),
                            runner_key="sv_call",
                        )
                    )
                    for discover_task_id in sample_discover_task_ids:
                        edges.append((discover_task_id, sample_call_task_id))
                    if ref_index_task_id:
                        edges.append((ref_index_task_id, sample_call_task_id))

                    sample_index_task_id = _make_task_id("sv_index", sid)
                    sample_index_inputs = [f"data/samples/{sid}/sv/pbsv/{sid}.sv.vcf"]
                    sample_index_outputs = [
                        f"data/samples/{sid}/sv/pbsv/{sid}.sv.vcf.gz",
                        f"data/samples/{sid}/sv/pbsv/{sid}.sv.vcf.gz.tbi",
                    ]
                    nodes.append(
                        TaskDef(
                            task_id=sample_index_task_id,
                            module_name="sv",
                            scope_key=sid,
                            inputs=sample_index_inputs,
                            outputs=sample_index_outputs,
                            params=dict(params),
                            resources=_module_resources(manifest, "sv", "sv_index", dict(params)),
                            runner_key="sv_index",
                        )
                    )
                    edges.append((sample_call_task_id, sample_index_task_id))
                    sv_sample_index_tasks[sid] = sample_index_task_id
                if sample_ids:
                    call_task_id = _make_task_id("sv_call", "cohort")
                    call_inputs: list[str] = []
                    for sid in sample_ids:
                        call_inputs.extend(sv_pbsv_discover_outputs.get(sid, []))
                    call_inputs.append(container_ref_fasta or "")
                    call_inputs.append(container_ref_fai or "reference/reference.fasta.fai")
                    call_outputs = [
                        _artifact_path(spec, "sv_vcf", None, cohort_id),
                    ]
                    call_params = dict(params)
                    call_params["sample_ids"] = list(sample_ids)
                    call_params["caller"] = "pbsv"
                    call_params["sv_region_count"] = len([p for p in call_inputs if p.endswith(".svsig.gz")])
                    nodes.append(
                        TaskDef(
                            task_id=call_task_id,
                            module_name="sv",
                            scope_key="cohort",
                            inputs=call_inputs,
                            outputs=call_outputs,
                            params=call_params,
                            resources=_module_resources(manifest, "sv", "sv_call", call_params),
                            runner_key="sv_call",
                        )
                    )
                    for sid in sample_ids:
                        for discover_task_id in sv_pbsv_discover_tasks.get(sid, []):
                            edges.append((discover_task_id, call_task_id))
                    for sid in sample_ids:
                        if sid in qc_tasks:
                            edges.append((qc_tasks[sid], call_task_id))
                    if ref_index_task_id:
                        edges.append((ref_index_task_id, call_task_id))
                    sv_call_task_id = call_task_id

                    index_task_id = _make_task_id("sv_index", "cohort")
                    index_inputs = [
                        _artifact_path(spec, "sv_vcf", None, cohort_id),
                    ]
                    index_outputs = [
                        _artifact_path(spec, "sv_vcf_gz", None, cohort_id),
                        _artifact_path(spec, "sv_vcf_tbi", None, cohort_id),
                    ]
                    nodes.append(
                        TaskDef(
                            task_id=index_task_id,
                            module_name="sv",
                            scope_key="cohort",
                            inputs=index_inputs,
                            outputs=index_outputs,
                            params=dict(params),
                            resources=_module_resources(manifest, "sv", "sv_index", dict(params)),
                            runner_key="sv_index",
                        )
                    )
                    edges.append((call_task_id, index_task_id))
                    sv_index_task_id = index_task_id
                    sv_tasks_for_compare.append(index_task_id)
            else:
                raise RuntimeError(f"Unknown sv caller requested: {caller}")

         
    if _module_enabled(manifest, "cnv"):
        params = _merge_params(spec.modules.modules["cnv"].params, manifest["modules"]["cnv"])
        snv_enabled = _module_enabled(manifest, "snv")
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
            task_id = _make_task_id("cnv", sid)
            inputs = [
                analysis_bam_host,
                analysis_bai_host,
            ]
            if snv_enabled:
                inputs.append(_artifact_path(spec, "snv_vcf_gz", sid, None))
                inputs.append(_artifact_path(spec, "snv_vcf_tbi", sid, None))
            outputs = [
                _artifact_path(spec, "cnv_vcf_gz", sid, None),
                _artifact_path(spec, "cnv_vcf_tbi", sid, None),
                _artifact_path(spec, "cnv_copynum_bedgraph", sid, None),
                _artifact_path(spec, "cnv_depth_bw", sid, None),
            ]
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="cnv",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params={**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    resources=_module_resources(
                        manifest,
                        "cnv",
                        "cnv",
                        {**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    ),
                    runner_key="cnv",
                )
            )
            edges.append((upstream_task_for_sample(sid), task_id))
            if sid in qc_tasks:
                edges.append((qc_tasks[sid], task_id))
            if snv_enabled and sid in snv_tasks:
                edges.append((snv_tasks[sid], task_id))
            cnv_tasks[sid] = task_id

        
    if _module_enabled(manifest, "tr"):
        if not (manifest.get("reference") or {}).get("fasta_path"):
            raise RuntimeError("tr requires reference.fasta_path in manifest.")
        params = _merge_params(spec.modules.modules["tr"].params, manifest["modules"]["tr"])
        if not params.get("catalog_path"):
            raise RuntimeError("tr requires modules.tr.catalog_path in manifest.")
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
            task_id = _make_task_id("tr", sid)
            inputs = [
                analysis_bam_host,
                analysis_bai_host,
                container_ref_fasta or "",
                container_ref_fai or "reference/reference.fasta.fai",
            ]
            outputs = [
                _artifact_path(spec, "tr_vcf_gz", sid, None),
                _artifact_path(spec, "tr_vcf_tbi", sid, None),
                _artifact_path(spec, "tr_summary_tsv", sid, None),
            ]
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="tr",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params={**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    resources=_module_resources(
                        manifest,
                        "tr",
                        "tr",
                        {**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    ),
                    runner_key="tr",
                )
            )
            edges.append((upstream_task_for_sample(sid), task_id))
            if sid in qc_tasks:
                edges.append((qc_tasks[sid], task_id))
            tr_tasks[sid] = task_id
            if ref_index_task_id:
                edges.append((ref_index_task_id, task_id))

             
    if _module_enabled(manifest, "phasing"):
        params = _merge_params(spec.modules.modules["phasing"].params, manifest["modules"]["phasing"])
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
            task_id = _make_task_id("phasing", sid)
            inputs = [
                _artifact_path(spec, "snv_vcf_gz", sid, None),
                _artifact_path(spec, "snv_vcf_tbi", sid, None),
                analysis_bam_host,
                analysis_bai_host,
            ]
            outputs = [
                _artifact_path(spec, "phased_vcf_gz", sid, None),
                _artifact_path(spec, "phased_vcf_tbi", sid, None),
                _artifact_path(spec, "phasing_blocks_tsv_gz", sid, None),
                _artifact_path(spec, "phasing_summary_json", sid, None),
            ]
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="phasing",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params={**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    resources=_module_resources(
                        manifest,
                        "phasing",
                        "phasing",
                        {**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    ),
                    runner_key="phasing",
                )
            )
            if sid in snv_tasks:
                edges.append((snv_tasks[sid], task_id))
            if sid in qc_tasks:
                edges.append((qc_tasks[sid], task_id))

                                     
    if _module_enabled(manifest, "methylation"):
        params = _merge_params(spec.modules.modules["methylation"].params, manifest["modules"]["methylation"])
        for s in manifest.get("samples", []):
            _ensure_not_aborted(run_id)
            sid = s["sample_id"]
            eligible = bool((s.get("tags") or {}).get("MM_ML_present"))
            if not eligible and manifest["run"].get("fail_fast"):
                raise RuntimeError(f"methylation requested but MM/ML tags absent for sample {sid}")
            if not eligible:
                continue
            task_id = _make_task_id("methylation", sid)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
            inputs = [
                analysis_bam_host,
                analysis_bai_host,
            ]
            outputs = [
                _artifact_path(spec, "methyl_cpg_bed", sid, None),
                _artifact_path(spec, "methyl_global_metrics_json", sid, None),
                _artifact_path(spec, "methyl_discovered_mod_groups_tsv", sid, None),
                _artifact_path(spec, "methyl_tag_count_txt", sid, None),
                _artifact_path(spec, "methyl_run_status_json", sid, None),
                _artifact_path(spec, "methyl_modkit_log", sid, None),
                _artifact_path(spec, "methyl_modkit_modified_bases_log", sid, None),
            ]
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="methylation",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params={**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    resources=_module_resources(
                        manifest,
                        "methylation",
                        "methylation",
                        {**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    ),
                    runner_key="methylation",
                )
            )
            edges.append((upstream_task_for_sample(sid), task_id))
            if sid in qc_tasks:
                edges.append((qc_tasks[sid], task_id))
            methylation_tasks[sid] = task_id

                                                                           
    if _module_enabled(manifest, "mtdna"):
        mtdna_cfg = (manifest.get("modules") or {}).get("mtdna") or {}
        if not (mtdna_cfg.get("reference_fa_path") or "").strip():
            raise RuntimeError("mtdna requires modules.mtdna.reference_fa_path in manifest.")
        params = _merge_params(spec.modules.modules["mtdna"].params, manifest["modules"]["mtdna"])
        mtdna_extract_tasks: dict[str, str] = {}
        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            analysis_bam_host, analysis_bai_host = analysis_paths_for_sample(sid)
            extract_task_id = _make_task_id("mtdna_extract", sid)
            bam_path = f"data/samples/{sid}/mt/reads.mito.bam"
            nodes.append(
                TaskDef(
                    task_id=extract_task_id,
                    module_name="mtdna",
                    scope_key=sid,
                    inputs=[
                        analysis_bam_host,
                        analysis_bai_host,
                    ],
                    outputs=[bam_path],
                    params={**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    resources=_module_resources(
                        manifest,
                        "mtdna",
                        "mtdna_extract",
                        {**params, "analysis_bam_host": analysis_bam_host, "analysis_bai_host": analysis_bai_host},
                    ),
                    runner_key="mtdna_extract",
                )
            )
            edges.append((upstream_task_for_sample(sid), extract_task_id))
            if sid in qc_tasks:
                edges.append((qc_tasks[sid], extract_task_id))
            mtdna_extract_tasks[sid] = extract_task_id

        for sid in sample_ids:
            _ensure_not_aborted(run_id)
            task_id = _make_task_id("mtdna", sid)
            bam_path = f"data/samples/{sid}/mt/reads.mito.bam"
            inputs = [bam_path]
            outputs = [
                _artifact_path(spec, "mtdna_vcf_gz", sid, None),
                _artifact_path(spec, "mtdna_vcf_tbi", sid, None),
                _artifact_path(spec, "mtdna_heteroplasmy_tsv_gz", sid, None),
                _artifact_path(spec, "mtdna_summary_json", sid, None),
            ]
            nodes.append(
                TaskDef(
                    task_id=task_id,
                    module_name="mtdna",
                    scope_key=sid,
                    inputs=inputs,
                    outputs=outputs,
                    params=params,
                    resources=_module_resources(manifest, "mtdna", "mtdna", params),
                    runner_key="mtdna",
                )
            )
            edges.append((mtdna_extract_tasks[sid], task_id))
            if sid in qc_tasks:
                edges.append((qc_tasks[sid], task_id))
            mtdna_tasks[sid] = task_id

                      
    if _module_enabled(manifest, "compare"):
        params = _merge_params(spec.modules.modules["compare"].params, manifest["modules"]["compare"])
        task_id = _make_task_id("compare", cohort_scope_key)
        inputs: list[str] = []
        for sid in sample_ids:
            if _module_enabled(manifest, "snv"):
                inputs.append(_artifact_path(spec, "snv_vcf_gz", sid, None))
        if _module_enabled(manifest, "sv"):
            callers = ["pbsv"]
            if "pbsv" in callers:
                inputs.append(_artifact_path(spec, "sv_vcf_gz", None, cohort_id))
                inputs.append(_artifact_path(spec, "sv_vcf_tbi", None, cohort_id))
        outputs = [
            _artifact_path(spec, "compare_within_mouse_tsv_glob", None, cohort_id),
        ]
        nodes.append(
            TaskDef(
                task_id=task_id,
                module_name="compare",
                scope_key=cohort_scope_key,
                inputs=inputs,
                outputs=outputs,
                params=params,
                resources=_module_resources(manifest, "compare", "compare", params),
                runner_key="compare",
            )
        )
        if _module_enabled(manifest, "snv"):
            _add_edges(edges, snv_tasks.values(), task_id)
        if _module_enabled(manifest, "sv") and sv_tasks_for_compare:
            _add_edges(edges, sv_tasks_for_compare, task_id)
        if _module_enabled(manifest, "cnv"):
            _add_edges(edges, cnv_tasks.values(), task_id)
        if _module_enabled(manifest, "tr"):
            _add_edges(edges, tr_tasks.values(), task_id)
        if _module_enabled(manifest, "methylation"):
            _add_edges(edges, methylation_tasks.values(), task_id)
        if _module_enabled(manifest, "mtdna"):
            _add_edges(edges, mtdna_tasks.values(), task_id)

                                                                                            
                                                                                                        
    if _module_enabled(manifest, "qc"):
        report_task_id = _make_task_id("report", cohort_scope_key)
        report_inputs: list[str] = []
        for sid in sample_ids:
            report_inputs.append(_artifact_path(spec, "qc_sanity_json", sid, None))
        if _module_enabled(manifest, "snv"):
            for sid in sample_ids:
                report_inputs.append(_artifact_path(spec, "snv_vcf_gz", sid, None))
        if _module_enabled(manifest, "sv"):
            callers = ["pbsv"]
            if "pbsv" in callers:
                for sid in sample_ids:
                    report_inputs.append(f"data/samples/{sid}/sv/pbsv/{sid}.sv.vcf.gz")
                    report_inputs.append(f"data/samples/{sid}/sv/pbsv/{sid}.sv.vcf.gz.tbi")
        if _module_enabled(manifest, "tr"):
            for sid in sample_ids:
                report_inputs.append(_artifact_path(spec, "tr_vcf_gz", sid, None))
        report_outputs = [
            _artifact_path(spec, "report_summary_json", None, cohort_id),
            _artifact_path(spec, "report_summary_md", None, cohort_id),
        ]
        nodes.append(
            TaskDef(
                task_id=report_task_id,
                module_name="report",
                scope_key=cohort_scope_key,
                inputs=report_inputs,
                outputs=report_outputs,
                params={},
                resources=_module_resources(manifest, "report", "report", {}),
                runner_key="report",
            )
        )
        _add_edges(edges, list(qc_tasks.values()), report_task_id)
        if _module_enabled(manifest, "snv"):
            _add_edges(edges, snv_tasks.values(), report_task_id)
        if _module_enabled(manifest, "sv"):
            _add_edges(edges, list(sv_sample_index_tasks.values()), report_task_id)
        if _module_enabled(manifest, "tr"):
            _add_edges(edges, list(tr_tasks.values()), report_task_id)
                                                                                                         
        if _module_enabled(manifest, "compare"):
            _add_edges(edges, [_make_task_id("compare", cohort_scope_key)], report_task_id)

                      
    total_mem = _system_total_mem_gb()
    for t in nodes:
        mem = int(t.resources.get("mem_gb") or 1)
        if mem > total_mem:
            raise RuntimeError(
                f"Task {t.task_id} requests {mem} GB, exceeds system total {total_mem} GB."
            )
                                                                     
    nodes_sorted = sorted(nodes, key=lambda n: n.task_id)
    edges_sorted = sorted(edges)
    raw = json.dumps({"nodes": [n.model_dump() for n in nodes_sorted], "edges": edges_sorted}, sort_keys=True)
    determinism_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return TaskGraph(nodes=nodes_sorted, edges=edges_sorted, determinism_hash=determinism_hash)


                            
                    
                                                  
def write_task_graph(run_dir: Path, graph: TaskGraph) -> None:
    out = run_dir / "_internal" / "task_graph.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(graph.model_dump(), indent=2) + "\n", encoding="utf-8")


                               
                       
                                                 
def calculate_total_eta(manifest: dict[str, Any], graph: TaskGraph, concurrency_factor: float = 2.0) -> float:
    from .utils.timing_heuristics import calculate_total_eta as _eta
    return _eta(manifest, graph, concurrency_factor)
