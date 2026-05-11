from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

from ...runner import CONTAINER_ROOT, MountSpec, RunnerSpec, run_runner_spec
from ..io import write_json
from ..types import CompareContext

_BCFTOOLS_IMAGE = "quay.io/biocontainers/bcftools:1.19--h8b25389_1"


                         
                
                                                                   
# Execute a bcftools command with the runtime backend used by compare tasks.
def _run_bcftools(run_dir: Path, backend: str, cmd: str) -> int:
    spec = RunnerSpec(
        backend=backend,
        image=_BCFTOOLS_IMAGE if backend != "none" else None,
        command=["bash", "-lc", cmd],
        mounts=[
            MountSpec(host_path=str(run_dir / "data"), container_path="/data"),
            MountSpec(host_path=str(run_dir / "reference"), container_path="/reference"),
        ],
        workdir="/data" if backend != "none" else str(run_dir),
        env={},
        docker_extra_args=None,
        run_root=str(run_dir),
    )
    return run_runner_spec(
        spec,
        run_dir / "logs" / "tasks" / "compare.stdout.log",
        run_dir / "logs" / "tasks" / "compare.stderr.log",
    )


                         
                                                
                                                                
# Convert host VCF paths into command paths visible inside the runtime container.
def _vcf_cmd_path(run_dir: Path, p: Path, data_root: str, internal_root: str) -> str:
    p = p.resolve()
    data_dir = (run_dir / "data").resolve()
    internal_dir = (run_dir / "_internal" / "compare").resolve()
    try:
        rel = p.relative_to(data_dir)
        rel_str = rel.as_posix()
        return f"{data_root}/{rel_str}"
    except ValueError:
        pass
    try:
        rel = p.relative_to(internal_dir)
        rel_str = rel.as_posix()
        return f"{internal_root}/{rel_str}"
    except ValueError:
        pass
    return str(p)

                              
                                                     
                                                    
# Count non-header records in a VCF text file.
def _count_vcf_records(path: Path) -> int:
    if not path.exists():
        return 0
    count = 0
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.startswith("#"):
                continue
            count += 1
    return count


                                      
                                                             
                                                                
# Read shared-count output from bcftools isec result files.
def _count_isec_shared_records(out_dir: Path) -> int:
    for name in ("0002.vcf", "0000.vcf", "0001.vcf"):
        p = out_dir / name
        if p.exists():
            return _count_vcf_records(p)
    return 0


                         
                   
                                                                             
# Extract a single INFO value by key from a VCF INFO column.
def _get_info_val(info: str, key: str) -> str | None:
    for field in info.split(";"):
        if field.startswith(key + "="):
            return field.split("=", 1)[1].strip()
    return None


                         
                
                                                        
# Yield variant rows from plain or gzipped VCF files.
def _parse_vcf_gz(path: Path):
    if not path.exists():
        return
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("#"):
                continue
            yield line.rstrip("\n")


                            
                                                   
                                                        
# Build exact SV keys used for within-mouse sharing calculations.
def _sv_variant_keys(path: Path) -> set[tuple[str, str, str, str]]:
    out: set[tuple[str, str, str, str]] = set()
    for line in _parse_vcf_gz(path):
        parts = line.split("\t")
        if len(parts) < 5:
            continue
        chrom, pos, _vid, ref, alt = parts[:5]
        out.add((chrom, pos, ref, alt))
    return out


                                
                                                       
                                                                           
# Group samples by mouse id and keep only groups with at least two samples.
def _within_mouse_groups(samples: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_mouse: dict[str, list[dict[str, Any]]] = {}
    for s in samples:
        mid = s.get("mouse_id")
        if not mid:
            continue
        by_mouse.setdefault(str(mid), []).append(s)
                                                                      
    return {mid: grp for mid, grp in by_mouse.items() if len(grp) >= 2}


                                      
                                                             
                                                                                    
# Summarize within-mouse TR sharing and per-sample differences.
def _summarize_tr_within_mouse(run_dir: Path, manifest: dict[str, Any], mouse_id: str, group: list[dict[str, Any]]) -> dict[str, Any] | None:
    tr_cfg = (manifest.get("modules") or {}).get("tr") or {}
    if not tr_cfg.get("enabled"):
        return None
    sids = [str(s.get("sample_id")) for s in group if s.get("sample_id")]
    if len(sids) < 2:
        return None
    loci: dict[tuple[str, str, str, str], dict[str, int]] = {}
    for sid in sids:
        vcf_path = run_dir / "data" / "samples" / sid / "tr" / "trgt.vcf.gz"
        if not vcf_path.exists():
            continue
        for line in _parse_vcf_gz(vcf_path):
            parts = line.split("\t")
            if len(parts) < 10:
                continue
            chrom, pos, _vid, ref, alt, _qual, _flt, info, fmt, sample_fmt = parts[:10]
            fmt_keys = fmt.split(":")
            fmt_vals = sample_fmt.split(":")
            try:
                gt_idx = fmt_keys.index("GT")
            except ValueError:
                gt_idx = -1
            gt = fmt_vals[gt_idx] if gt_idx >= 0 and gt_idx < len(fmt_vals) else "."
            if gt in (".", "./.", ".|."):
                continue
            ref_len: int | None = None
            rl = _get_info_val(info, "RL")
            if rl is not None:
                try:
                    ref_len = int(rl)
                except ValueError:
                    ref_len = None
            if ref_len is None:
                ref_len = len(ref)
            alen_val: int | None = None
            diff_val: int | None = None
            try:
                alen_idx = fmt_keys.index("ALEN")
            except ValueError:
                alen_idx = -1
            if alen_idx >= 0 and alen_idx < len(fmt_vals):
                raw = fmt_vals[alen_idx].split(",")[0]
                try:
                    alen_val = int(raw)
                except ValueError:
                    alen_val = None
            try:
                diff_idx = fmt_keys.index("DIFF")
            except ValueError:
                diff_idx = -1
            if diff_idx >= 0 and diff_idx < len(fmt_vals):
                raw = fmt_vals[diff_idx].split(",")[0]
                try:
                    diff_val = int(raw)
                except ValueError:
                    diff_val = None
            if diff_val is not None:
                allele_len = ref_len + diff_val
            elif alen_val is not None:
                allele_len = alen_val
            else:
                allele_len = ref_len
            key = (chrom, pos, ref, alt)
            loci.setdefault(key, {})[sid] = allele_len
    if not loci:
        payload = {
            "samples": sids,
            "status": "ok",
            "reason_code": "no_callable_loci",
            "reason": "No callable loci available for within-mouse TR comparison.",
        }
        write_json(
            run_dir / "data" / "cohort" / "compare" / "within_mouse" / f"within_mouse_{mouse_id}__tr.summary.json",
            {"mouse_id": mouse_id, "module": "tr", **payload},
        )
        return payload
    shared_loci = 0
    private_by_sample: dict[str, int] = {sid: 0 for sid in sids}
    diff_loci = 0
    diff_by_sample: dict[str, int] = {sid: 0 for sid in sids}
    all_sids = set(sids)
    for per_sample in loci.values():
        present = set(per_sample.keys())
        if present == all_sids:
            shared_loci += 1
            vals = list(per_sample.values())
            if vals and max(vals) - min(vals) >= 1:
                diff_loci += 1
                median = sorted(vals)[len(vals) // 2]
                for sid, v in per_sample.items():
                    if abs(v - median) >= 1:
                        diff_by_sample[sid] += 1
        elif len(present) == 1:
            only_sid = next(iter(present))
            private_by_sample[only_sid] += 1
    payload = {
        "samples": sids,
        "status": "ok",
        "shared_loci": shared_loci,
        "private_total": sum(private_by_sample.values()),
        "private_by_sample": private_by_sample,
    }
    if diff_loci:
        payload["diff_loci"] = diff_loci
        payload["diff_by_sample"] = diff_by_sample
    write_json(
        run_dir / "data" / "cohort" / "compare" / "within_mouse" / f"within_mouse_{mouse_id}__tr.summary.json",
        {"mouse_id": mouse_id, "module": "tr", **payload},
    )
    return payload


                                               
                                                                      
                                                                                             
# Summarize within-mouse methylation site overlap and differential burden.
def _summarize_methylation_within_mouse(run_dir: Path, manifest: dict[str, Any], mouse_id: str, group: list[dict[str, Any]]) -> dict[str, Any] | None:
    meth_cfg = (manifest.get("modules") or {}).get("methylation") or {}
    if not meth_cfg.get("enabled"):
        return None
    sids = [str(s.get("sample_id")) for s in group if s.get("sample_id")]
    if len(sids) < 2:
        return None
    sites: dict[tuple[str, int], dict[str, float]] = {}
    saw_unrecognized_format = False

                                
                                                       
                                                                   
    def _candidate_paths(sample_id: str) -> list[Path]:
        mdir = run_dir / "data" / "samples" / sample_id / "methyl"
        return [
            mdir / f"{sample_id}_methylation.bed",
            mdir / "methylation.combined.bed.gz",
            mdir / "methylation.combined.bed",
            mdir / "cpg_sites.bed.gz",
        ]

                                     
                                                            
                                                                   
    def _classify_methyl_file(path: Path) -> str:
        opener = gzip.open if str(path).endswith(".gz") else open
        modkit_hits = 0
        legacy_hits = 0
        try:
            with opener(path, "rt", encoding="utf-8", errors="ignore") as f:
                for raw in f:
                    line = raw.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 11:
                        try:
                            val = float(parts[10])
                            if 0.0 <= val <= 100.0:
                                modkit_hits += 1
                        except ValueError:
                            pass
                    for col_idx in (3, 4):
                        if len(parts) > col_idx:
                            try:
                                val = float(parts[col_idx])
                                if 0.0 <= val <= 100.0:
                                    legacy_hits += 1
                                    break
                            except ValueError:
                                pass
                    if modkit_hits + legacy_hits >= 20:
                        break
        except OSError:
            return "unknown"
        if legacy_hits > 0:
            return "legacy"
        if modkit_hits > 0:
            return "modkit"
        return "unknown"

    for sid in sids:
        path: Path | None = None
        for p in _candidate_paths(sid):
            if p.exists():
                path = p
                break
        if not path:
            continue
        fmt_kind = _classify_methyl_file(path)
        if fmt_kind == "unknown":
            saw_unrecognized_format = True
            continue
        opener = gzip.open if str(path).endswith(".gz") else open
        try:
            with opener(path, "rt", encoding="utf-8", errors="ignore") as f:
                for raw in f:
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
                    try:
                        if fmt_kind == "modkit" and len(parts) >= 11:
                            pct = float(parts[10])
                        elif fmt_kind == "legacy":
                            pct = float(parts[4]) if len(parts) >= 5 else float(parts[3])
                    except ValueError:
                        pct = None
                    if pct is None or not (0.0 <= pct <= 100.0):
                        continue
                    sites.setdefault((chrom, start), {})[sid] = pct
        except OSError:
            continue
    if not sites:
        reason_code = "unrecognized_methylation_format" if saw_unrecognized_format else "no_cpg_sites"
        payload = {
            "samples": sids,
            "status": "ok",
            "reason_code": reason_code,
            "reason": reason_code,
        }
        write_json(
            run_dir / "data" / "cohort" / "compare" / "within_mouse" / f"within_mouse_{mouse_id}__methylation.summary.json",
            {"mouse_id": mouse_id, "module": "methylation", **payload},
        )
        return payload
    shared_sites = 0
    private_by_sample: dict[str, int] = {sid: 0 for sid in sids}
    diff_sites = 0
    diff_by_sample: dict[str, int] = {sid: 0 for sid in sids}
    all_sids = set(sids)
    diff_threshold = 20.0
    for per_sample in sites.values():
        present = set(per_sample.keys())
        if present == all_sids:
            shared_sites += 1
            vals = list(per_sample.values())
            if vals and max(vals) - min(vals) >= diff_threshold:
                diff_sites += 1
                median = sorted(vals)[len(vals) // 2]
                for sid, v in per_sample.items():
                    if abs(v - median) >= diff_threshold:
                        diff_by_sample[sid] += 1
        elif len(present) == 1:
            only_sid = next(iter(present))
            private_by_sample[only_sid] += 1
    payload = {
        "samples": sids,
        "status": "ok",
        "shared_sites": shared_sites,
        "private_total": sum(private_by_sample.values()),
        "private_by_sample": private_by_sample,
    }
    if diff_sites:
        payload["diff_sites"] = diff_sites
        payload["diff_by_sample"] = diff_by_sample
    write_json(
        run_dir / "data" / "cohort" / "compare" / "within_mouse" / f"within_mouse_{mouse_id}__methylation.summary.json",
        {"mouse_id": mouse_id, "module": "methylation", **payload},
    )
    return payload


                                         
                                                                
                                                                                         
# Summarize within-mouse mtDNA variant sharing patterns.
def _summarize_mtdna_within_mouse(run_dir: Path, manifest: dict[str, Any], mouse_id: str, group: list[dict[str, Any]]) -> dict[str, Any] | None:
    mt_cfg = (manifest.get("modules") or {}).get("mtdna") or {}
    if not mt_cfg.get("enabled"):
        return None
    sids = [str(s.get("sample_id")) for s in group if s.get("sample_id")]
    if len(sids) < 2:
        return None
    variants: dict[tuple[str, str, str, str], set[str]] = {}
    for sid in sids:
        mt_dir = run_dir / "data" / "samples" / sid / "mt"
        vcf_path = None
        for name in ("variants.vcf.gz", "variants.vcf"):
            p = mt_dir / name
            if p.exists():
                vcf_path = p
                break
        if not vcf_path:
            continue
        for line in _parse_vcf_gz(vcf_path):
            parts = line.split("\t")
            if len(parts) < 5:
                continue
            chrom, pos, _vid, ref, alt = parts[:5]
            variants.setdefault((chrom, pos, ref, alt), set()).add(sid)
    if not variants:
        payload = {
            "samples": sids,
            "status": "ok",
            "reason_code": "no_mtdna_calls",
            "reason": "No mtDNA calls available for within-mouse comparison.",
            "mode": "presence_absence",
        }
        write_json(
            run_dir / "data" / "cohort" / "compare" / "within_mouse" / f"within_mouse_{mouse_id}__mtdna.summary.json",
            {"mouse_id": mouse_id, "module": "mtdna", **payload},
        )
        return payload
    shared_variants = 0
    private_by_sample: dict[str, int] = {sid: 0 for sid in sids}
    all_sids = set(sids)
    for present in variants.values():
        if present == all_sids:
            shared_variants += 1
        elif len(present) == 1:
            only_sid = next(iter(present))
            private_by_sample[only_sid] += 1
    payload = {
        "samples": sids,
        "status": "ok",
        "shared_variants": shared_variants,
        "private_total": sum(private_by_sample.values()),
        "private_by_sample": private_by_sample,
        "mode": "presence_absence",
    }
    write_json(
        run_dir / "data" / "cohort" / "compare" / "within_mouse" / f"within_mouse_{mouse_id}__mtdna.summary.json",
        {"mouse_id": mouse_id, "module": "mtdna", **payload},
    )
    return payload


                                  
                          
                                          
# Build within-mouse compare outputs for all eligible mice in the run.
def run_within_mouse_scope(context: CompareContext) -> dict[str, Any]:
    manifest = context.manifest
    run_dir = context.run_dir.expanduser()
    backend = context.backend
    samples = manifest.get("samples", [])
    compare_cfg = (manifest.get("modules") or {}).get("compare") or {}
    enabled = bool(compare_cfg.get("within_mouse"))
    if not enabled:
        return {"status": "disabled", "reason_code": "scope_disabled", "reason": "compare.within_mouse=false", "units": {}}

    cohort_id = manifest["run"]["cohort_id"]
    data_root = str(run_dir / "data") if backend == "none" else CONTAINER_ROOT
    internal_root = str(run_dir / "_internal" / "compare") if backend == "none" else (CONTAINER_ROOT + "/_internal/compare")
    ref_fasta = str(run_dir / "reference" / "reference.fasta") if backend == "none" else "/reference/reference.fasta"

    snv_enabled = bool((manifest.get("modules") or {}).get("snv", {}).get("enabled"))
    sv_cfg = (manifest.get("modules") or {}).get("sv", {}) or {}
    sv_enabled = bool(sv_cfg.get("enabled"))
                                              
    callers = ["pbsv"]

    if snv_enabled:
        for s in samples:
            sid = s["sample_id"]
            cmd = (
                "set -o pipefail; "
                f"bcftools norm -f {ref_fasta} -m -any "
                f"{data_root}/samples/{sid}/snv/deepvariant.vcf.gz "
                "| bcftools sort "
                "| bgzip -c "
                f"> {data_root}/samples/{sid}/snv/normalized.vcf.gz"
            )
            if _run_bcftools(run_dir, backend, cmd) != 0:
                raise RuntimeError(f"bcftools norm failed for {sid}")
            if _run_bcftools(run_dir, backend, f"tabix -p vcf {data_root}/samples/{sid}/snv/normalized.vcf.gz") != 0:
                raise RuntimeError(f"tabix failed for {sid}")

    sv_per_sample: dict[str, Path] = {}
    if sv_enabled:
        tmp_dir = run_dir / "_internal" / "compare"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        per_sample_vcfs: dict[str, list[Path]] = {s["sample_id"]: [] for s in samples if s.get("sample_id")}
        if "pbsv" in callers:
            cohort_vcf = None
            cohort_vcf_rel = None
            for rel in (
                f"data/cohort/{cohort_id}/sv/pbsv/pbsv.sv.vcf.gz",
                "data/cohort/sv/pbsv/pbsv.sv.vcf.gz",
            ):
                p = run_dir / rel
                if p.exists():
                    cohort_vcf = p
                    cohort_vcf_rel = rel                                           
                    break
            for s in samples:
                sid = s["sample_id"]
                                                                                  
                                                                     
                sample_pbsv = run_dir / "data" / "samples" / sid / "sv" / "pbsv" / f"{sid}.sv.vcf.gz"
                if sample_pbsv.exists():
                    per_sample_vcfs.setdefault(sid, []).append(sample_pbsv)
                    continue
                if cohort_vcf is None:
                    continue
                vcf_for_cmd = cohort_vcf_rel[5:]                
                out_vcf = tmp_dir / f"{sid}.pbsv.vcf.gz"
                cmd = (
                    f"set -o pipefail; bcftools view --force-samples -s {sid} {data_root}/{vcf_for_cmd} "
                    f"| bgzip -c > {internal_root}/{sid}.pbsv.vcf.gz"
                )
                if _run_bcftools(run_dir, backend, cmd) != 0:
                    raise RuntimeError(f"bcftools view failed for sv sample {sid}")
                if _run_bcftools(run_dir, backend, f"tabix -p vcf {internal_root}/{sid}.pbsv.vcf.gz") != 0:
                    raise RuntimeError(f"tabix failed for sv sample {sid}")
                per_sample_vcfs.setdefault(sid, []).append(out_vcf)
        for sid, vcfs in per_sample_vcfs.items():
            if not vcfs:
                continue
            if len(vcfs) == 1:
                sv_per_sample[sid] = vcfs[0]
                continue
            inputs = " ".join([f"{internal_root}/{p.name}" for p in vcfs])
            combined = tmp_dir / f"{sid}.sv.vcf.gz"
            cmd = f"set -o pipefail; bcftools concat -a {inputs} | bcftools sort | bgzip -c > {internal_root}/{sid}.sv.vcf.gz"
            if _run_bcftools(run_dir, backend, cmd) != 0:
                raise RuntimeError(f"bcftools concat failed for sv sample {sid}")
            if _run_bcftools(run_dir, backend, f"tabix -p vcf {internal_root}/{sid}.sv.vcf.gz") != 0:
                raise RuntimeError(f"tabix failed for sv sample {sid}")
            sv_per_sample[sid] = combined

    within_dir = run_dir / "data" / "cohort" / "compare" / "within_mouse"
    within_dir.mkdir(parents=True, exist_ok=True)
    by_mouse = _within_mouse_groups(samples)
    units_payload: dict[str, Any] = {}
    for mouse_id, group in by_mouse.items():
        rows: list[str] = ["sample_a\tsample_b\tsnv_shared\tsv_shared"]
        snv_pairs: list[dict[str, Any]] = []
        sv_pairs: list[dict[str, Any]] = []
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a = group[i]["sample_id"]
                b = group[j]["sample_id"]
                snv_shared = 0
                sv_shared = 0
                if snv_enabled:
                    out_dir = run_dir / "_internal" / "compare" / f"isec_snv_{a}_{b}"
                    cmd = (
                        f"bcftools isec -p {internal_root}/isec_snv_{a}_{b} -n=2 "
                        f"{data_root}/samples/{a}/snv/normalized.vcf.gz "
                        f"{data_root}/samples/{b}/snv/normalized.vcf.gz"
                    )
                    if _run_bcftools(run_dir, backend, cmd) != 0:
                        raise RuntimeError(f"bcftools isec failed for {a} vs {b}")
                    snv_shared = _count_isec_shared_records(out_dir)
                if sv_enabled and a in sv_per_sample and b in sv_per_sample:
                    out_dir = run_dir / "_internal" / "compare" / f"isec_sv_{a}_{b}"
                    a_sv = sv_per_sample[a]
                    b_sv = sv_per_sample[b]
                    a_arg = _vcf_cmd_path(run_dir, a_sv, data_root, internal_root)
                    b_arg = _vcf_cmd_path(run_dir, b_sv, data_root, internal_root)
                    cmd = (
                        f"bcftools isec -p {internal_root}/isec_sv_{a}_{b} -n=2 "
                        f"{a_arg} "
                        f"{b_arg}"
                    )
                    if _run_bcftools(run_dir, backend, cmd) != 0:
                        raise RuntimeError(f"bcftools isec failed for sv {a} vs {b}")
                    sv_shared = _count_isec_shared_records(out_dir)
                rows.append(f"{a}\t{b}\t{snv_shared}\t{sv_shared}")
                snv_pairs.append({"sample_a": a, "sample_b": b, "shared": snv_shared})
                sv_pairs.append({"sample_a": a, "sample_b": b, "shared": sv_shared})
        (within_dir / f"within_mouse_{mouse_id}.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")

        modules_payload: dict[str, Any] = {}
        if snv_enabled:
            modules_payload["snv"] = {"status": "ok", "pairwise_shared": snv_pairs}
        if sv_enabled:
            group_sids = [str(s.get("sample_id")) for s in group if s.get("sample_id")]
            sv_keys_by_sample: dict[str, set[tuple[str, str, str, str]]] = {}
            for sid in group_sids:
                p = sv_per_sample.get(sid)
                if p is not None and p.exists():
                    sv_keys_by_sample[sid] = _sv_variant_keys(p)
                else:
                    sv_keys_by_sample[sid] = set()
            all_keys: set[tuple[str, str, str, str]] = set()
            for keys in sv_keys_by_sample.values():
                all_keys.update(keys)
            private_by_sample: dict[str, int] = {sid: 0 for sid in group_sids}
            shared_all = 0
            for key in all_keys:
                present = [sid for sid in group_sids if key in sv_keys_by_sample[sid]]
                if len(present) == len(group_sids) and len(group_sids) > 0:
                    shared_all += 1
                elif len(present) == 1:
                    private_by_sample[present[0]] += 1
                                                                              
            if len(group_sids) == 2 and sv_pairs:
                shared_pair = int(sv_pairs[0].get("shared") or 0)
                shared_all = shared_pair
                a_sid, b_sid = group_sids[0], group_sids[1]
                private_by_sample[a_sid] = max(0, len(sv_keys_by_sample[a_sid]) - shared_pair)
                private_by_sample[b_sid] = max(0, len(sv_keys_by_sample[b_sid]) - shared_pair)
            modules_payload["sv"] = {
                "status": "ok",
                "pairwise_shared": sv_pairs,
                "shared": shared_all,
                "private_total": sum(private_by_sample.values()),
                "private_by_sample": private_by_sample,
                "per_sample_sv_counts": {sid: len(sv_keys_by_sample[sid]) for sid in group_sids},
            }
        tr = _summarize_tr_within_mouse(run_dir, manifest, mouse_id, group)
        if tr is not None:
            modules_payload["tr"] = tr
        meth = _summarize_methylation_within_mouse(run_dir, manifest, mouse_id, group)
        if meth is not None:
            modules_payload["methylation"] = meth
        mt = _summarize_mtdna_within_mouse(run_dir, manifest, mouse_id, group)
        if mt is not None:
            modules_payload["mtdna"] = mt
        units_payload[mouse_id] = {
            "scope_type": "within_mouse",
            "scope_id": mouse_id,
            "samples": [str(s.get("sample_id")) for s in group if s.get("sample_id")],
            "modules": modules_payload,
        }
    if not units_payload:
        return {
            "status": "not_configured",
            "reason_code": "no_eligible_units",
            "reason": "No within-mouse units with two or more samples were found.",
            "units": {},
        }
    return {"status": "ok", "units": units_payload}
