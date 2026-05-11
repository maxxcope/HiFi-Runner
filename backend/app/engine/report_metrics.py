
from __future__ import annotations

import gzip
import json
import logging
import time
from pathlib import Path
from typing import Any

                               
_TS = frozenset("AG")
_TV_PAIRS = frozenset({("A", "C"), ("A", "T"), ("G", "C"), ("G", "T"), ("C", "A"), ("C", "G"), ("T", "A"), ("T", "G")})

logger = logging.getLogger(__name__)


                                                
                                                                       
                                                                          
def _pct_q20_from_samtools_stats_ffq_lfq(text: str) -> float | None:
    ge20 = 0
    total = 0
    for line in text.splitlines():
        if not (line.startswith("FFQ\t") or line.startswith("LFQ\t")):
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        for i in range(2, len(parts)):
            q = i - 2
            try:
                c = int(parts[i])
            except ValueError:
                continue
            total += c
            if q >= 20:
                ge20 += c
    if total <= 0:
        return None
    return ge20 / total


                                            
                                   
                                                                  
def _parse_samtools_stats_for_report(stats_path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {
        "mapped_pct": None,
        "reads_m": None,
        "dup_pct": None,
        "mean_read_kb": None,
        "pct_q20": None,
    }
    text = stats_path.read_text(encoding="utf-8", errors="ignore")
    mapped = None
    total = None
    duplicated = None
    avg_len = None
    bases_qual_gte_20 = None
    total_bases = None
    for line in text.splitlines():
        if not line.startswith("SN"):
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        key = parts[1].strip().rstrip(":")
        val = parts[2].strip()
        try:
            if key in ("reads mapped", "mapped"):
                mapped = int(val)
            elif key == "raw total sequences":
                total = int(val)
            elif key in ("reads duplicated", "duplicates"):
                duplicated = int(val)
            elif key == "average length":
                avg_len = float(val)
            elif key == "bases with quality >= 20":
                bases_qual_gte_20 = int(val)
            elif key == "total length":
                total_bases = int(val)
        except ValueError:
            pass
    if mapped is not None and total and total > 0:
        out["mapped_pct"] = mapped / total
    if total is not None:
        out["reads_m"] = round(total / 1_000_000, 4)
    if duplicated is not None and total and total > 0:
        out["dup_pct"] = duplicated / total
    if avg_len is not None:
        out["mean_read_kb"] = round(avg_len / 1000.0, 2)
    if bases_qual_gte_20 is not None and total_bases and total_bases > 0:
        out["pct_q20"] = bases_qual_gte_20 / total_bases
    elif out["pct_q20"] is None:
        pq = _pct_q20_from_samtools_stats_ffq_lfq(text)
        if pq is not None:
            out["pct_q20"] = pq
    return out


                                  
                                                         
                                                                
def _mosdepth_summary_path(qc_dir: Path) -> Path | None:
    for name in ("mosdepth.summary.txt", "mosdepth.mosdepth.summary.txt"):
        p = qc_dir / name
        if p.exists():
            return p
    return None


                               
                                                      
                                                             
def _mosdepth_dist_path(qc_dir: Path) -> Path | None:
    for name in ("mosdepth.global.dist.txt", "mosdepth.mosdepth.global.dist.txt"):
        p = qc_dir / name
        if p.exists():
            return p
    return None


                                                   
                                          
                                                                                          
def _parse_mosdepth_summary_contig_agnostic(summary_path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"mean_depth": None, "pct_20x": None}
    total_mean = None
    weighted_sum = 0.0
    total_length = 0
    for line in summary_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        contig = parts[0].strip()
        try:
            length = int(parts[1])
            bases = int(parts[2])
            mean = float(parts[3])
        except (ValueError, IndexError):
            continue
        if contig == "total":
            total_mean = mean
            break
        weighted_sum += mean * length
        total_length += length
    if total_mean is not None:
        out["mean_depth"] = round(total_mean, 2)
    elif total_length > 0:
        out["mean_depth"] = round(weighted_sum / total_length, 2)
    return out


                                       
                              
                                                                 
def _parse_mosdepth_global_dist(dist_path: Path) -> dict[str, Any]:
    pct_20x_total = None
    pct_20x_fallback = None
    for line in dist_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        row_label = parts[0].strip()
        cutoff: float | None = None
        frac: float | None = None
                               
                                         
                                                    
        try:
            first = float(parts[0])
        except ValueError:
            first = None
        try:
            second = float(parts[1]) if len(parts) >= 3 else None
        except ValueError:
            second = None
        try:
            last = float(parts[-1])
        except ValueError:
            last = None

        if first is not None and last is not None:
            cutoff = first
            frac = last
        elif first is None and second is not None and last is not None:
            cutoff = second
            frac = last

        if cutoff == 20 and frac is not None:
                                                                    
            if row_label == "total":
                pct_20x_total = frac
                break
                                                                                    
            if pct_20x_fallback is None:
                pct_20x_fallback = frac
    return {"pct_20x": pct_20x_total if pct_20x_total is not None else pct_20x_fallback}


                                        
                                
                                                                 
def collect_alignment_qc_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    run_dir = run_dir.expanduser()
    samples = manifest.get("samples", [])
    sample_metrics: dict[str, dict[str, Any]] = {}
    for s in samples:
        sid = s.get("sample_id")
        if not sid:
            continue
        qc_dir = run_dir / "data" / "samples" / sid / "qc"
        stats_path = qc_dir / "samtools_stats.txt"
        summary_path = _mosdepth_summary_path(qc_dir)
        dist_path = _mosdepth_dist_path(qc_dir)

        align: dict[str, Any] = {"mapped_pct": 0.0, "mean_depth": 0.0}
        qc: dict[str, Any] = {
            "mean_cov": None,
            "pct_20x": None,
            "reads_m": None,
            "pct_q20": None,
            "dup_pct": None,
            "mean_read_kb": None,
        }

        if stats_path.exists():
            st = _parse_samtools_stats_for_report(stats_path)
            if st.get("mapped_pct") is not None:
                align["mapped_pct"] = round(st["mapped_pct"], 4)
            for k in ("reads_m", "dup_pct", "mean_read_kb", "pct_q20"):
                if st.get(k) is not None:
                    qc[k] = st[k] if isinstance(st[k], (int, float)) else None

        if summary_path and summary_path.exists():
            md = _parse_mosdepth_summary_contig_agnostic(summary_path)
            if md.get("mean_depth") is not None:
                align["mean_depth"] = md["mean_depth"]
                qc["mean_cov"] = md["mean_depth"]

        if dist_path and dist_path.exists():
            dd = _parse_mosdepth_global_dist(dist_path)
            if dd.get("pct_20x") is not None:
                qc["pct_20x"] = round(dd["pct_20x"], 4)

        sample_metrics[str(sid)] = {"align": align, "qc": qc}
    return sample_metrics


                        
                                               
                                                    
def _iter_vcf_gz(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
        for line in f:
                                                               
            if line.lstrip().startswith("#"):
                continue
            yield line


                               
                      
                                                   
def _parse_snv_vcf_line(line: str) -> dict[str, Any] | None:
    parts = line.rstrip("\n").split("\t")
    if len(parts) < 8:
        return None
    ref = parts[3]
    alt = parts[4]
    info = parts[7]
                                                        
    if len(parts) >= 10:
        fmt = parts[8].split(":")
        vals = parts[9].split(":")
        gt_idx = next((i for i, x in enumerate(fmt) if x == "GT"), None)
        gq_idx = next((i for i, x in enumerate(fmt) if x == "GQ"), None)
        gt = vals[gt_idx] if gt_idx is not None and gt_idx < len(vals) else None
        gq = int(vals[gq_idx]) if gq_idx is not None and gq_idx < len(vals) else None
    else:
        gt, gq = None, None
                                                 
    is_snv = len(ref) == 1 and len(alt) == 1 and alt != "."
    is_indel = not is_snv and alt != "." and (len(ref) != 1 or len(alt) != 1)
    return {
        "snv": is_snv,
        "indel": is_indel,
        "ref": ref,
        "alt": alt,
        "gt": gt,
        "gq": gq,
    }


                                      
                              
                                                               
def collect_snv_sample_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    run_dir = run_dir.expanduser()
    snv_enabled = bool((manifest.get("modules") or {}).get("snv", {}).get("enabled"))
    if not snv_enabled:
        return {}
    samples = manifest.get("samples", [])
    sample_metrics: dict[str, dict[str, Any]] = {}
    for s in samples:
        sid = s.get("sample_id")
        if not sid:
            continue
        vcf_path = run_dir / "data" / "samples" / sid / "snv" / "deepvariant.vcf.gz"
        if not vcf_path.exists():
            sample_metrics[str(sid)] = {
                "snv": {"snvs": 0, "indels": 0, "ts_tv": 0.0, "het": 0, "hom": 0, "gq50": 0},
            }
            continue
        snvs = 0
        indels = 0
        het = 0
        hom = 0
        gq50 = 0
        transitions = 0
        transversions = 0
        for line in _iter_vcf_gz(vcf_path):
            rec = _parse_snv_vcf_line(line)
            if not rec:
                continue
            if rec["snv"]:
                snvs += 1
                r, a = rec["ref"].upper(), rec["alt"].upper()
                if r in _TS and a in _TS and r != a:
                    transitions += 1
                elif (r, a) in _TV_PAIRS:
                    transversions += 1
            if rec["indel"]:
                indels += 1
            gt = rec.get("gt") or ""
            if gt in ("0/1", "1/0", "0|1", "1|0"):
                het += 1
            elif gt in ("1/1", "1|1"):
                hom += 1
            if (rec.get("gq") or 0) >= 50:
                gq50 += 1
        ts_tv = round(transitions / transversions, 2) if transversions else 0.0
        sample_metrics[str(sid)] = {
            "snv": {
                "snvs": snvs,
                "indels": indels,
                "ts_tv": ts_tv,
                "het": het,
                "hom": hom,
                "gq50": gq50,
            },
        }
    return sample_metrics


                       
                 
                                                                 
def _get_svtype(info: str) -> str | None:
    for field in info.split(";"):
        if field.startswith("SVTYPE="):
            return field.split("=", 1)[1].strip()
    return None


                                                     
                                            
                                                                        
def _collect_sv_counts_from_single_sample_vcf(vcf_path: Path) -> dict[str, int]:
    counts = {"del": 0, "ins": 0, "inv": 0, "dup": 0, "bnd": 0}
    with gzip.open(vcf_path, "rt", encoding="utf-8", errors="ignore") as f:
        sample_col = 9
        for line in f:
            if line.startswith("#CHROM"):
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 10:
                    return counts
                sample_col = 9
                continue
            if line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) <= sample_col or len(parts) < 8:
                continue
            info = parts[7]
            svtype = (_get_svtype(info) or "").upper()
            if not svtype:
                alt = parts[4]
                if alt.startswith("<") and alt.endswith(">"):
                    svtype = alt[1:-1].upper()
            key = svtype.lower() if svtype in ("DEL", "INS", "INV", "DUP", "BND") else None
            if not key:
                continue
            fmt_sample = parts[sample_col]
            if fmt_sample in (".", "./.", ".|."):
                continue
            gt = fmt_sample.split(":", 1)[0]
            if gt in ("0/0", "0|0", "."):
                continue
            counts[key] += 1
    return counts


                                         
                                
                                                                                  
def _parse_sv_vcf_header_and_iter(path: Path, samples: list[str]):
    with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
        sample_col_idx: dict[str, int] = {}
        for line in f:
            if line.startswith("#CHROM"):
                parts = line.rstrip("\n").split("\t")
                for i, h in enumerate(parts):
                    if h in samples:
                        sample_col_idx[h] = i
                                                                                                     
                if not sample_col_idx and len(samples) == 1 and len(parts) >= 10:
                    sample_col_idx = {samples[0]: 9}
                                                                                
                                                                  
                if not sample_col_idx:
                    vcf_sample_cols = max(0, len(parts) - 9)
                    if vcf_sample_cols == len(samples) and vcf_sample_cols > 0:
                        sample_col_idx = {sid: 9 + idx for idx, sid in enumerate(samples)}
                break
        for line in f:
            if line.startswith("#"):
                continue
            yield sample_col_idx, line


                                     
                             
                                                           
def collect_sv_sample_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    run_dir = run_dir.expanduser()
    sv_cfg = (manifest.get("modules") or {}).get("sv") or {}
    if not sv_cfg.get("enabled"):
        return {}
    samples = [s.get("sample_id") for s in manifest.get("samples", []) if s.get("sample_id")]

                                                                                           
                                                                                  
                                                                                        
    sample_metrics: dict[str, dict[str, Any]] = {}
    missing_samples: list[str] = []
    for sid in samples:
        sid_str = str(sid)
        vcf_path = run_dir / f"data/samples/{sid_str}/sv/pbsv/{sid_str}.sv.vcf.gz"
        if vcf_path.exists():
            sample_metrics[sid_str] = {"sv": _collect_sv_counts_from_single_sample_vcf(vcf_path)}
        else:
            missing_samples.append(sid_str)

    if not missing_samples:
        return sample_metrics

    cohort_counts: dict[str, dict[str, int]] | None = None
    cohort_id = (manifest.get("run") or {}).get("cohort_id") or "cohort"
                                                                       
    for rel in (
        f"data/cohort/{cohort_id}/sv/pbsv/pbsv.sv.vcf.gz",
        "data/cohort/sv/pbsv/pbsv.sv.vcf.gz",
    ):
        vcf_path = run_dir / rel
        if not vcf_path.exists():
            continue
        counts: dict[str, dict[str, int]] = {
            str(sid): {"del": 0, "ins": 0, "inv": 0, "dup": 0, "bnd": 0} for sid in samples
        }
        sample_col_idx: dict[str, int] = {}
        used_row_positional_fallback = False
        for col_idx, line in _parse_sv_vcf_header_and_iter(vcf_path, [str(sid) for sid in samples]):
            if col_idx:
                sample_col_idx = col_idx
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 8:
                continue
                                                                                   
                                                                          
            if not sample_col_idx and len(samples) > 0 and len(parts) >= (9 + len(samples)):
                sample_col_idx = {str(sid): 9 + idx for idx, sid in enumerate(samples)}
                used_row_positional_fallback = True
            info = parts[7]
            svtype = (_get_svtype(info) or "").upper()
            if not svtype:
                alt = parts[4]
                if alt.startswith("<") and alt.endswith(">"):
                    svtype = alt[1:-1].upper()
            key = svtype.lower() if svtype in ("DEL", "INS", "INV", "DUP", "BND") else None
            if not key:
                continue
            for sid, col in sample_col_idx.items():
                if col < len(parts) and parts[col] not in (".", "./.", ".|."):
                    gt = parts[col].split(":")[0]
                    if gt not in ("0/0", "0|0", "."):
                        if key in counts.get(sid, {}):
                            counts[sid][key] += 1
        if used_row_positional_fallback:
            logger.warning("SV metrics parser used row-positional sample fallback for %s", vcf_path)
        cohort_counts = counts
        break

    if cohort_counts is not None:
        for sid in missing_samples:
            sample_metrics[sid] = {"sv": dict(cohort_counts.get(sid, {"del": 0, "ins": 0, "inv": 0, "dup": 0, "bnd": 0}))}
        return sample_metrics

                                                                              
                                                                                       
    if sample_metrics:
        for sid in missing_samples:
            sample_metrics[sid] = {"sv": {"del": 0, "ins": 0, "inv": 0, "dup": 0, "bnd": 0}}
        return sample_metrics
    return {}


                         
                   
                                                                             
def _get_info_val(info: str, key: str) -> str | None:
    for field in info.split(";"):
        if field.startswith(key + "="):
            return field.split("=", 1)[1].strip()
    return None


                                     
                             
                                                           
def collect_tr_sample_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    run_dir = run_dir.expanduser()
                               
                                                                        
                                                                                    
    is_run_root = (run_dir / "data" / "samples").exists()
    tr_enabled = bool((manifest.get("modules") or {}).get("tr", {}).get("enabled"))
    if not tr_enabled:
        return {}
    samples_raw = manifest.get("samples", [])
    if isinstance(samples_raw, dict):
        samples = list(samples_raw.values())
        samples_type = "dict"
    elif isinstance(samples_raw, list):
        samples = samples_raw
        samples_type = "list"
    else:
        samples = []
        samples_type = type(samples_raw).__name__
    logger.info("TR summary: manifest samples type=%s count=%d", samples_type, len(samples))
    sample_metrics: dict[str, dict[str, Any]] = {}
    for idx, s in enumerate(samples):
        sid = None
        if isinstance(s, dict):
            sid = s.get("sample_id")
        elif isinstance(s, str) and s:
                                                                                  
            sid = s
        if sid is None and isinstance(samples_raw, dict):
                                                    
            try:
                sid = list(samples_raw.keys())[idx]
            except Exception:
                sid = None
        if not sid:
            continue
        sid = str(sid)
        if is_run_root:
            vcf_path = run_dir / "data" / "samples" / sid / "tr" / "trgt.vcf.gz"
        else:
                                                                              
            vcf_path = run_dir / "tr" / "trgt.vcf.gz"
        logger.info("TR summary: sid=%s vcf_path=%s", sid, vcf_path)
        if not vcf_path.exists():
            sample_metrics[sid] = {
                "tr": {
                    "loci": 0,
                    "expansions": 0,
                    "contractions": 0,
                    "expansion_contraction_status": "unsupported",
                    "message": "trgt.vcf.gz missing",
                }
            }
            continue
        try:
            loci = 0
            called_loci = 0
            missing_gt_loci = 0
            expansions = 0
            contractions = 0
            expansion_contraction_computed = False
            for line in _iter_vcf_gz(vcf_path):
                                                                       
                loci += 1
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 10:
                    continue
                ref = parts[3]
                info = parts[7]
                fmt = parts[8].split(":")
                vals = parts[9].split(":")
                gt_idx = next((i for i, x in enumerate(fmt) if x == "GT"), None)
                gt = vals[gt_idx] if gt_idx is not None and gt_idx < len(vals) else "."
                                                                  
                                                                                 
                if gt in (".", "./.", ".|."):
                    missing_gt_loci += 1
                    continue
                called_loci += 1
                ref_len: int | None = None
                rl = _get_info_val(info, "RL")
                if rl is not None:
                    try:
                        ref_len = int(rl)
                    except ValueError:
                        pass
                if ref_len is None:
                    ref_len = len(ref)

                                           
                                  
                                                              
                def _parse_int_list(raw: str) -> list[int]:
                    out: list[int] = []
                    for token in (raw or "").split(","):
                        token = token.strip()
                        if not token or token == ".":
                            continue
                        try:
                            out.append(int(token))
                        except ValueError:
                            continue
                    return out

                al_vals: list[int] = []
                                                                                             
                for fmt_name in ("AL", "ALEN"):
                    idx = next((i for i, x in enumerate(fmt) if x == fmt_name), None)
                    if idx is None or idx >= len(vals):
                        continue
                    al_vals = _parse_int_list(vals[idx])
                    if al_vals:
                        break
                diff_val = None
                diff_idx = next((i for i, x in enumerate(fmt) if x == "DIFF"), None)
                if diff_idx is not None and diff_idx < len(vals):
                    raw = vals[diff_idx]
                    if "," in raw:
                        raw = raw.split(",")[0]
                    if raw and raw != ".":
                        try:
                            diff_val = int(raw)
                        except ValueError:
                            pass
                if diff_val is not None:
                    expansion_contraction_computed = True
                    if diff_val > 0:
                        expansions += 1
                    elif diff_val < 0:
                        contractions += 1
                elif al_vals and ref_len is not None:
                    expansion_contraction_computed = True
                    if max(al_vals) > ref_len:
                        expansions += 1
                    if min(al_vals) < ref_len:
                        contractions += 1
            tr_block: dict[str, Any] = {"loci": loci}
            if expansion_contraction_computed:
                tr_block["expansions"] = expansions
                tr_block["contractions"] = contractions
            else:
                                                                                                                   
                tr_block["expansions"] = 0
                tr_block["contractions"] = 0
            sample_metrics[sid] = {"tr": tr_block}
            logger.info(
                "TR summary: sid=%s loci=%d called=%d missing_gt=%d expansions=%d contractions=%d computed=%s",
                sid,
                loci,
                called_loci,
                missing_gt_loci,
                tr_block.get("expansions", 0),
                tr_block.get("contractions", 0),
                expansion_contraction_computed,
            )
        except Exception as e:                
            logger.warning("TR summary parse failed for sample %s: %s", sid, e, exc_info=True)
            sample_metrics[sid] = {
                "tr": {
                    "expansion_contraction_status": "parse_error",
                    "status": "parse_error",
                    "message": f"TR VCF parse error: {e}",
                    "loci": None,
                    "expansions": None,
                    "contractions": None,
                },
            }
    return sample_metrics


                                
                        
                                                                            
def merge_sample_metrics(*per_module: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for d in per_module:
        for sid, blocks in d.items():
            if sid not in merged:
                merged[sid] = {}
            for block_name, block_data in blocks.items():
                merged[sid][block_name] = block_data
    return merged


                        
                                               
                                         
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                        
                                               
                                                                         
def _sv_vcf_path(run_dir: Path, manifest: dict[str, Any]) -> Path | None:
    cohort_id = (manifest.get("run") or {}).get("cohort_id") or "cohort"
    for rel in (
        f"data/cohort/{cohort_id}/sv/pbsv/pbsv.sv.vcf.gz",
        "data/cohort/sv/pbsv/pbsv.sv.vcf.gz",
    ):
        p = run_dir / rel
        if p.exists():
            return p
    return None


                                                     
                                            
def _collect_within_mouse_sv_metrics_from_vcf(
    run_dir: Path,
    manifest: dict[str, Any],
    sample_metrics: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    sv_cfg = (manifest.get("modules") or {}).get("sv") or {}
    if not sv_cfg.get("enabled"):
        return {}

    vcf_path = _sv_vcf_path(run_dir, manifest)
    if not vcf_path:
        return {}

    samples = manifest.get("samples", []) or []
    sid_to_mouse: dict[str, str] = {}
    mouse_to_sids: dict[str, list[str]] = {}
    for s in samples:
        sid = s.get("sample_id")
        mid = s.get("mouse_id")
        if not sid or not mid:
            continue
        sid = str(sid)
        mid = str(mid)
        sid_to_mouse[sid] = mid
        mouse_to_sids.setdefault(mid, []).append(sid)

                                                
    mouse_to_sids = {mid: sids for mid, sids in mouse_to_sids.items() if len(sids) >= 2}
    if not mouse_to_sids:
        return {}

    all_sids = sorted(sid_to_mouse.keys())
    shared_counts: dict[str, int] = {mid: 0 for mid in mouse_to_sids}
    private_by_sample: dict[str, dict[str, int]] = {
        mid: {sid: 0 for sid in sids} for mid, sids in mouse_to_sids.items()
    }

    sample_col_idx: dict[str, int] = {}
    used_row_positional_fallback = False
    try:
        for col_idx, line in _parse_sv_vcf_header_and_iter(vcf_path, all_sids):
            if col_idx:
                sample_col_idx = col_idx
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            if not sample_col_idx and len(all_sids) > 0 and len(parts) >= (9 + len(all_sids)):
                sample_col_idx = {sid: 9 + idx for idx, sid in enumerate(all_sids)}
                used_row_positional_fallback = True
            present_sids: set[str] = set()
            for sid, col in sample_col_idx.items():
                if col >= len(parts):
                    continue
                fmt_sample = parts[col]
                if fmt_sample in (".", "./.", ".|."):
                    continue
                gt = fmt_sample.split(":", 1)[0]
                if gt in ("0/0", "0|0", "."):
                    continue
                present_sids.add(sid)
            if not present_sids:
                continue

                                                                       
            per_mouse: dict[str, set[str]] = {}
            for sid in present_sids:
                mid = sid_to_mouse.get(sid)
                if not mid or mid not in mouse_to_sids:
                    continue
                per_mouse.setdefault(mid, set()).add(sid)

            for mid, sids_present in per_mouse.items():
                mouse_sids = mouse_to_sids[mid]
                if len(mouse_sids) < 2:
                    continue
                if len(sids_present) == len(mouse_sids):
                    shared_counts[mid] += 1
                elif len(sids_present) == 1:
                    only_sid = next(iter(sids_present))
                    if only_sid in private_by_sample[mid]:
                        private_by_sample[mid][only_sid] += 1
    except FileNotFoundError:
        return {}
    if used_row_positional_fallback:
        logger.warning("SV compare parser used row-positional sample fallback for %s", vcf_path)

                                                                             
    out: dict[str, Any] = {}
    for mid, sids in mouse_to_sids.items():
        shared = shared_counts.get(mid, 0)
        priv_by_sample = private_by_sample.get(mid, {})
        private_total = sum(priv_by_sample.values())

        per_sample_counts: dict[str, int] = {}
        for sid in sids:
            sv = (sample_metrics.get(sid, {}) or {}).get("sv") or {}
            total = 0
            if isinstance(sv, dict):
                for k in ("del", "ins", "inv", "dup", "bnd"):
                    v = sv.get(k)
                    if isinstance(v, int):
                        total += v
            per_sample_counts[sid] = total
        min_count = min(per_sample_counts.values()) if per_sample_counts else 0
        sum_count = sum(per_sample_counts.values()) if per_sample_counts else 0

        if shared > min_count or private_total > sum_count:
            logger.warning(
                "SV compare sanity check failed for mouse %s shared=%s private_total=%s counts=%s",
                mid,
                shared,
                private_total,
                per_sample_counts,
            )
            out[mid] = {
                "samples": sids,
                "sv": {
                    "error": "sanity_check_failed",
                    "shared": shared,
                    "private_total": private_total,
                    "private_by_sample": priv_by_sample,
                    "per_sample_sv_counts": per_sample_counts,
                    "bounds": {"shared_le_min": min_count, "private_total_le_sum": sum_count},
                },
            }
        else:
            out[mid] = {
                "samples": sids,
                "sv": {
                    "shared": shared,
                    "private_total": private_total,
                    "private_by_sample": priv_by_sample,
                },
            }
    return out


                                      
                             
                                                               
def _read_compare_results_json(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "data" / "cohort" / "compare" / "compare_results.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("Failed to parse canonical compare results %s: %s", path, e)
        return None
    if not isinstance(payload, dict):
        return None
    return payload


                                        
                                                               
                                                                                
def _within_mouse_from_canonical(payload: dict[str, Any]) -> dict[str, Any] | None:
    allowed_statuses = {"disabled", "not_configured", "not_implemented", "ok", "error"}

                                        
                               
                                                                         
    def _normalize_module_status(block: dict[str, Any]) -> dict[str, Any]:
        status = str(block.get("status") or "").strip()
        if status and status not in allowed_statuses:
            out = dict(block)
            out["status"] = "ok"
            if "reason_code" not in out:
                out["reason_code"] = f"legacy_status_{status}"
            if "reason" not in out:
                out["reason"] = f"Legacy status normalized to ok: {status}"
            return out
        return block

    compat = payload.get("compat_within_mouse")
    if isinstance(compat, dict) and compat:
        out_compat: dict[str, Any] = {}
        for scope_id, row in compat.items():
            if not isinstance(row, dict):
                continue
            row_out = {"samples": row.get("samples") or []}
            for module_key in ("snv", "sv", "tr", "methylation", "mtdna"):
                module_block = row.get(module_key)
                if isinstance(module_block, dict):
                    row_out[module_key] = _normalize_module_status(module_block)
            out_compat[str(scope_id)] = row_out
        return out_compat if out_compat else None
    scopes = payload.get("scopes") or {}
    within = scopes.get("within_mouse") or {}
    units = within.get("units") or {}
    if not isinstance(units, dict):
        return None
    out: dict[str, Any] = {}
    for scope_id, unit in units.items():
        if not isinstance(unit, dict):
            continue
        row: dict[str, Any] = {"samples": unit.get("samples") or []}
        modules = unit.get("modules") or {}
        if isinstance(modules, dict):
            for module_key in ("snv", "sv", "tr", "methylation", "mtdna"):
                block = modules.get(module_key)
                if isinstance(block, dict):
                    row[module_key] = _normalize_module_status(block)
        out[str(scope_id)] = row
    return out if out else None


                                    
                                                           
                                                                         
def _pedigree_from_canonical(payload: dict[str, Any]) -> dict[str, Any] | None:
    scopes = payload.get("scopes") or {}
    pedigree = scopes.get("pedigree") or {}
    units = pedigree.get("units") or {}
    if not isinstance(units, dict):
        return None
    out: dict[str, Any] = {}
    for unit_id, unit in units.items():
        if not isinstance(unit, dict):
            continue
        row: dict[str, Any] = {
            "relationship": unit.get("relationship") or {},
            "tissue": unit.get("tissue"),
            "samples": unit.get("samples") or {},
        }
        modules = unit.get("modules") or {}
        if isinstance(modules, dict):
            for module_key in ("snv", "sv", "cnv", "tr", "methylation", "mtdna"):
                block = modules.get(module_key)
                if isinstance(block, dict):
                    row[module_key] = block
        out[str(unit_id)] = row
    return out if out else None


                                                
                                        
def collect_within_mouse_compare_metrics(
    run_dir: Path, manifest: dict[str, Any], sample_metrics: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    canonical = _read_compare_results_json(run_dir)
    canonical_within: dict[str, Any] = {}
    if canonical is not None:
        parsed = _within_mouse_from_canonical(canonical)
        if isinstance(parsed, dict):
            canonical_within = parsed
            has_sv_aggregates = any(
                isinstance((row or {}).get("sv"), dict)
                and all(k in (row.get("sv") or {}) for k in ("shared", "private_total", "private_by_sample"))
                for row in canonical_within.values()
                if isinstance(row, dict)
            )
            if has_sv_aggregates:
                return canonical_within

    compare_cfg = (manifest.get("modules") or {}).get("compare") or {}
    if not bool(compare_cfg.get("within_mouse")):
        return None
    within = dict(canonical_within)
    sv_from_vcf = _collect_within_mouse_sv_metrics_from_vcf(run_dir, manifest, sample_metrics)
    if isinstance(sv_from_vcf, dict):
        for mouse_id, row in sv_from_vcf.items():
            if not isinstance(row, dict):
                continue
            block = within.setdefault(mouse_id, {})
            if "samples" not in block and isinstance(row.get("samples"), list):
                block["samples"] = row["samples"]
            sv_row = row.get("sv")
            if isinstance(sv_row, dict):
                                                                          
                                                                                      
                if sv_row.get("error"):
                    continue
                existing_sv = block.get("sv")
                if isinstance(existing_sv, dict):
                    merged_sv = dict(existing_sv)
                                                                                      
                    for k in ("shared", "private_total", "private_by_sample", "artifact_path", "expected_samples", "artifact_samples", "per_sample_sv_counts", "bounds"):
                        if k in sv_row:
                            merged_sv[k] = sv_row[k]
                    block["sv"] = merged_sv
                else:
                    block["sv"] = dict(sv_row)

    within_dir = run_dir / "data" / "cohort" / "compare" / "within_mouse"
    logger.info(
        "Compare metrics: run_dir=%s within_dir=%s exists=%s",
        run_dir,
        within_dir,
        within_dir.exists(),
    )
    if within_dir.exists():
        for module_key in ("tr", "methylation", "mtdna"):
            pattern = f"within_mouse_*__{module_key}.summary.json"
            matched = list(within_dir.glob(pattern))
            logger.info(
                "Compare summaries: module=%s pattern=%s found=%s",
                module_key,
                pattern,
                [path.name for path in matched],
            )
            for path in matched:
                name = path.name
                prefix = "within_mouse_"
                if not name.startswith(prefix):
                    continue
                rest = name[len(prefix) :]
                mouse_id, _, _ = rest.partition("__")
                if not mouse_id:
                    continue
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except Exception as e:
                    logger.warning("Failed to parse compare summary JSON %s: %s", path, e)
                    continue
                if not isinstance(data, dict):
                    continue
                                                                                  
                data = dict(data)
                data.pop("mouse_id", None)
                data.pop("module", None)
                status = str(data.get("status") or "").strip()
                allowed_statuses = {"disabled", "not_configured", "not_implemented", "ok", "error"}
                if status and status not in allowed_statuses:
                    data["status"] = "ok"
                    if "reason_code" not in data:
                        data["reason_code"] = f"legacy_status_{status}"
                    if "reason" not in data:
                        data["reason"] = f"Legacy status normalized to ok: {status}"
                block = within.setdefault(mouse_id, {})
                if "samples" not in block:
                    samples = data.get("samples")
                    if isinstance(samples, list):
                        block["samples"] = samples
                block[module_key] = data
                logger.info("Merged compare metrics: module=%s mouse_id=%s path=%s", module_key, mouse_id, path)

    return within if within else None


                                
                        
                                                         
def write_report_summary(run_dir: Path, manifest: dict[str, Any]) -> None:
    run_dir = run_dir.expanduser()
    cohort_id = (manifest.get("run") or {}).get("cohort_id") or "cohort"
    compare_cfg = (manifest.get("modules") or {}).get("compare") or {}
    within_mouse = bool(compare_cfg.get("within_mouse"))
    pedigree_classify = bool(compare_cfg.get("pedigree_classify"))
    snv_enabled = bool((manifest.get("modules") or {}).get("snv", {}).get("enabled"))
    sv_enabled = bool((manifest.get("modules") or {}).get("sv", {}).get("enabled"))

    summary: dict[str, Any] = {
        "run_id": (manifest.get("run") or {}).get("run_id", ""),
        "cohort_id": cohort_id,
        "generated_utc": _utc_now_iso(),
        "within_mouse_enabled": within_mouse,
        "pedigree_classify": pedigree_classify,
        "snv_enabled": snv_enabled,
        "sv_enabled": sv_enabled,
    }
    alignment_qc = collect_alignment_qc_metrics(run_dir, manifest)
    snv_metrics = collect_snv_sample_metrics(run_dir, manifest)
    sv_metrics = collect_sv_sample_metrics(run_dir, manifest)
    tr_metrics = collect_tr_sample_metrics(run_dir, manifest)
    from .phasing_metrics import collect_phasing_sample_metrics
    from .methylation_metrics import collect_methylation_sample_metrics
    from .mtdna_metrics import collect_mtdna_sample_metrics
    from .cnv_metrics import collect_cnv_sample_metrics
    phasing_metrics = collect_phasing_sample_metrics(run_dir, manifest)
    methylation_metrics = collect_methylation_sample_metrics(run_dir, manifest)
    mtdna_metrics = collect_mtdna_sample_metrics(run_dir, manifest)
    cnv_metrics = collect_cnv_sample_metrics(run_dir, manifest)
                                                                                     
    summary["sample_metrics"] = merge_sample_metrics(
        alignment_qc,
        snv_metrics,
        sv_metrics,
        tr_metrics,
        phasing_metrics,
        methylation_metrics,
        mtdna_metrics,
        cnv_metrics,
    )
                                                                                            
    compare_results = _read_compare_results_json(run_dir)
    compare_within = collect_within_mouse_compare_metrics(run_dir, manifest, summary["sample_metrics"])
    compare_pedigree = _pedigree_from_canonical(compare_results) if compare_results else None
    compare_metrics: dict[str, Any] = {}
    if compare_results and isinstance(compare_results.get("scopes"), dict):
        compare_metrics["scopes"] = compare_results["scopes"]
    if compare_within:
        compare_metrics["within_mouse"] = compare_within
    if compare_pedigree:
        compare_metrics["pedigree"] = compare_pedigree
    if compare_metrics:
        summary["compare_metrics"] = compare_metrics
    reports_dir = run_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
                                                                                       
    mean_depths = []
    for sm in summary.get("sample_metrics", {}).values():
        align = sm.get("align") or {}
        qc = sm.get("qc") or {}
        depth = align.get("mean_depth") or qc.get("mean_cov")
        if depth is not None:
            mean_depths.append(float(depth))
    low_coverage = bool(mean_depths and min(mean_depths) < 0.1)
    md_lines = [
        "# HiFiRunner summary",
        f"- run_id: {summary['run_id']}",
        f"- cohort_id: {summary['cohort_id']}",
        f"- within_mouse: {summary['within_mouse_enabled']}",
        f"- pedigree_classify: {summary['pedigree_classify']}",
        f"- snv_enabled: {summary['snv_enabled']}",
        f"- sv_enabled: {summary['sv_enabled']}",
    ]
    if low_coverage:
        md_lines.append("")
        md_lines.append(
            "**Data Quality Note:** Extremely low coverage detected. "
            "Metrics for Phasing, mtDNA, and Methylation may be under-represented or zeroed due to sampling limits."
        )
    (reports_dir / "summary.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
