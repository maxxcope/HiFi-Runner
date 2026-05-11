
from __future__ import annotations

import gzip
import json
import logging
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

                                                                                                 
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt              
except ImportError:
    plt = None                            

MATPLOTLIB_REQUIRED_MSG = (
    "Plot generation requires matplotlib. Install it in the backend environment: pip install matplotlib"
)

                                                                             
         
                                                                             


                        
                                               
                                       
def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                      
                                              
                                     
def safe_mkdir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


                            
                    
                                                       
def write_index_json(out_dir: Path, module_key: str, sample_id: str, plots: list[dict[str, Any]]) -> None:
    index = {
        "module_key": module_key,
        "sample_id": sample_id,
        "generated_utc": _utc_now_iso(),
        "plots": plots,
    }
    (out_dir / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")


                           
                  
                                                                    
def _read_tsv_lines(path: Path, skip_comments: bool = True) -> list[list[str]]:
    if not path.exists() or not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
        rows = []
        for line in text.splitlines():
            line = line.strip()
            if not line or (skip_comments and line.startswith("#")):
                continue
            rows.append(line.split("\t"))
        return rows
    except Exception:
        return []


                        
                                               
                                                    
def _iter_vcf_gz(path: Path):
    if not path.exists() or not path.is_file():
        return
    try:
        with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                yield line
    except Exception:
        pass


                                                                             
                                                        
                                                                             

_MODULE_ALIGNMENT = "alignment"


                                    
                           
                                                                         
def _parse_samtools_stats_sn(stats_path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in stats_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.startswith("SN\t"):
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        key = parts[1].strip().rstrip(":")
        try:
            out[key] = int(parts[2].strip())
        except ValueError:
            pass
    return out


                                    
                           
                                                              
def _parse_samtools_stats_rl(stats_path: Path) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    in_rl = False
    for line in stats_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("RL\t"):
            in_rl = True
            parts = line.split("\t")
            if len(parts) >= 3:
                try:
                    length = int(parts[1])
                    count = int(parts[2])
                    pairs.append((length, count))
                except ValueError:
                    pass
            continue
        if in_rl and line.startswith("#") or (line and not line.startswith("RL\t") and "\t" in line and not line.split("\t")[0].isdigit()):
                                                             
            break
        if in_rl and "\t" in line:
            parts = line.split("\t")
            if len(parts) >= 3 and parts[0].strip().isdigit():
                try:
                    length = int(parts[0])
                    count = int(parts[1])
                    pairs.append((length, count))
                except ValueError:
                    pass
    return pairs


                                    
                                                            
def generate_alignment_plots(
    run_dir: Path,
    sample_id: str,
    out_dir: Path,
    summary: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    qc_dir = run_dir / "data" / "samples" / sample_id / "qc"
    stats_path = qc_dir / "samtools_stats.txt"
    if not stats_path.exists():
                                                                              
        if summary:
            sm = (summary.get("sample_metrics") or {}).get(sample_id) or {}
            align = sm.get("align") or {}
            qc_sm = sm.get("qc") or {}
            mp = align.get("mapped_pct")
            md = align.get("mean_depth")
            if md is None:
                md = qc_sm.get("mean_cov")
            if mp is not None or md is not None:
                try:
                    fig, ax = plt.subplots(figsize=(5, 3))
                    labels: list[str] = []
                    values: list[float] = []
                    if mp is not None:
                        labels.append("Mapped fraction")
                        values.append(float(mp) * 100.0 if float(mp) <= 1.0 else float(mp))
                    if md is not None:
                        labels.append("Mean depth")
                        values.append(float(md))
                    ax.bar(labels, values, color=["#2563eb", "#06b6d4"][: len(values)])
                    ax.set_title("Alignment (from report summary)")
                    ax.set_ylabel("Value")
                    plt.tight_layout()
                    fname = "alignment_from_summary.png"
                    fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
                    plt.close(fig)
                    plots.append({
                        "plot_id": "alignment_from_summary",
                        "title": "Alignment summary",
                        "caption": "Mapped % and mean depth from reports/summary.json (samtools stats not found)",
                        "filename": fname,
                        "source_files": ["reports/summary.json"],
                    })
                except Exception as e:
                    logger.warning("Alignment fallback plot for sample %s failed: %s", sample_id, e)
        return plots
    rel_src = f"data/samples/{sample_id}/qc/samtools_stats.txt"
    try:
        sn = _parse_samtools_stats_sn(stats_path)
                                                                         
        mapped = sn.get("reads mapped", sn.get("mapped", 0))
        total = sn.get("raw total sequences", 0)
        unmapped = total - mapped if total else 0
        secondary = sn.get("reads secondary", 0)
        supp = sn.get("reads supplementary", 0)
        if total or mapped or unmapped or secondary or supp:
            fig, ax = plt.subplots(figsize=(5, 3))
            labels = []
            values = []
            if mapped:
                labels.append("mapped")
                values.append(mapped)
            if unmapped:
                labels.append("unmapped")
                values.append(unmapped)
            if secondary:
                labels.append("secondary")
                values.append(secondary)
            if supp:
                labels.append("supplementary")
                values.append(supp)
            if labels and values:
                ax.bar(labels, values, color=["#2563eb", "#94a3b8", "#f59e0b", "#ef4444"][: len(labels)])
                ax.set_title("Mapping summary")
                ax.set_ylabel("Read count")
                plt.tight_layout()
                fname = "mapping_summary.png"
                fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
                plt.close(fig)
                plots.append({
                    "plot_id": "mapping_summary",
                    "title": "Mapping summary",
                    "caption": "Mapped / unmapped / secondary / supplementary from samtools stats",
                    "filename": fname,
                    "source_files": [rel_src],
                })
                                               
        rl_pairs = _parse_samtools_stats_rl(stats_path)
        if rl_pairs:
            lengths = [p[0] for p in rl_pairs]
            counts = [p[1] for p in rl_pairs]
            fig, ax = plt.subplots(figsize=(5, 3))
            ax.bar(lengths, counts, width=max(1, (max(lengths) - min(lengths)) / max(len(lengths), 1) * 0.8), color="#06b6d4", alpha=0.8)
            ax.set_title("Read length distribution")
            ax.set_xlabel("Length (bp)")
            ax.set_ylabel("Count")
            plt.tight_layout()
            fname = "read_length_hist.png"
            fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
            plt.close(fig)
            plots.append({
                "plot_id": "read_length_hist",
                "title": "Read length distribution",
                "caption": "From samtools stats RL section",
                "filename": fname,
                "source_files": [rel_src],
            })
    except Exception as e:
        logger.warning("Alignment plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                                                              
                                                                                 
                                                                             

_MODULE_QC = "qc"


                               
                                                      
                                                                
def _mosdepth_dist_path(qc_dir: Path) -> Path | None:
    for name in ("mosdepth.global.dist.txt", "mosdepth.mosdepth.global.dist.txt"):
        p = qc_dir / name
        if p.exists():
            return p
    return None


                                  
                                                         
                                                                  
def _mosdepth_summary_path(qc_dir: Path) -> Path | None:
    for name in ("mosdepth.summary.txt", "mosdepth.mosdepth.summary.txt"):
        p = qc_dir / name
        if p.exists():
            return p
    return None


                                           
                                  
                                                                           
def _parse_mosdepth_row_cutoff_frac(parts: list[str]) -> tuple[float, float] | None:
    if len(parts) < 2:
        return None
    try:
        first = float(parts[0].replace(",", "."))
    except (ValueError, TypeError):
        first = None
    try:
        second = float(parts[1].replace(",", ".")) if len(parts) >= 3 else None
    except (ValueError, TypeError):
        second = None
    try:
        last = float(parts[-1].replace(",", "."))
    except (ValueError, TypeError):
        last = None
    if first is not None and last is not None:
        c, f = first, last
    elif first is None and second is not None and last is not None:
        c, f = second, last
    else:
        return None
    if f > 1.5:
        f = f / 100.0
    if c < 0 or f < 0 or f > 1.05:
        return None
    return (c, f)


                                                
                                                                       
                                                                               
def _mosdepth_cumulative_pairs_from_dist(dist_path: Path) -> tuple[list[float], list[float]]:
    rows_raw: list[list[str]] = []
    try:
        text = dist_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return [], []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        rows_raw.append(line.split("\t"))
    if not rows_raw:
        return [], []
    has_total = any(len(r) >= 1 and r[0].strip().lower() == "total" for r in rows_raw)
    depth_fracs: dict[float, list[float]] = defaultdict(list)
    for parts in rows_raw:
        if has_total and parts[0].strip().lower() != "total":
            continue
        pp = _parse_mosdepth_row_cutoff_frac(parts)
        if pp:
            depth_fracs[pp[0]].append(pp[1])
    if not depth_fracs:
        for parts in rows_raw:
            pp = _parse_mosdepth_row_cutoff_frac(parts)
            if pp:
                depth_fracs[pp[0]].append(pp[1])
    if not depth_fracs:
        return [], []
    cutoffs = sorted(depth_fracs.keys())
    fracs = [sum(depth_fracs[d]) / len(depth_fracs[d]) for d in cutoffs]
    return cutoffs, fracs


                             
                                                     
                                                            
def generate_qc_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    qc_dir = Path(run_dir) / "data" / "samples" / sample_id / "qc"
    if not qc_dir.exists():
        logger.warning("QC plots skipped for sample %s: qc dir does not exist: %s", sample_id, qc_dir)
        return plots
    dist_path = _mosdepth_dist_path(qc_dir)
    if not dist_path:
        logger.warning("QC plots skipped for sample %s: mosdepth dist file not found in %s", sample_id, qc_dir)
        return plots
    logger.info("QC plots: using dist %s for sample %s", dist_path, sample_id)
    rel_dist = f"data/samples/{sample_id}/qc/{dist_path.name}"
    try:
        cutoffs, fractions = _mosdepth_cumulative_pairs_from_dist(dist_path)
        if len(cutoffs) < 2:
            logger.warning(
                "QC plots skipped for sample %s: could not parse cumulative coverage from %s",
                sample_id,
                dist_path,
            )
            return plots

                                                                                          
                                                                                         
        depths_hist: list[float] = []
        fracs_hist: list[float] = []
        for i in range(len(cutoffs) - 1):
            d_lo, f_lo = cutoffs[i], fractions[i]
            d_hi, f_hi = cutoffs[i + 1], fractions[i + 1]
            if d_hi - d_lo <= 1.01:                                
                frac_at_d = f_lo - f_hi
                if frac_at_d >= 0:
                    depths_hist.append(d_lo)
                    fracs_hist.append(frac_at_d)
        if not depths_hist:
                                                                          
            depths_hist = cutoffs
            fracs_hist = fractions
        fig, ax = plt.subplots(figsize=(5, 3))
        if len(depths_hist) <= 80 and depths_hist and all(isinstance(x, (int, float)) for x in depths_hist):
            ax.bar(depths_hist, fracs_hist, width=0.8, color="#2563eb", alpha=0.8, edgecolor="none")
        else:
            ax.plot(depths_hist, fracs_hist, color="#2563eb", linewidth=1.5)
        ax.set_title("Coverage histogram")
        ax.set_xlabel("Depth")
        ax.set_ylabel("Fraction of bases")
        ax.set_ylim(0, max(fracs_hist) * 1.05 if fracs_hist else 1.05)
        plt.tight_layout()
        fname = "coverage_hist.png"
        fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
        plt.close(fig)
        plots.append({
            "plot_id": "coverage_hist",
            "title": "Coverage histogram",
            "caption": "mosdepth coverage distribution (from *.dist.txt)",
            "filename": fname,
            "source_files": [rel_dist],
        })

                                                                    
        fig2, ax2 = plt.subplots(figsize=(5, 3))
        ax2.plot(cutoffs, fractions, color="#059669", linewidth=2)
        ax2.set_title("Cumulative coverage (fraction ≥ depth)")
        ax2.set_xlabel("Depth")
        ax2.set_ylabel("Fraction of bases ≥ depth")
        ax2.set_ylim(0, 1.05)
        plt.tight_layout()
        fname2 = "cumulative_coverage.png"
        fig2.savefig(out_dir / fname2, dpi=100, bbox_inches="tight")
        plt.close(fig2)
        plots.append({
            "plot_id": "cumulative_coverage",
            "title": "Cumulative coverage",
            "caption": "Fraction of genome with depth ≥ X (from mosdepth dist)",
            "filename": fname2,
            "source_files": [rel_dist],
        })

                                                                                               
        summary_path = _mosdepth_summary_path(qc_dir)
        if summary_path and summary_path.exists():
            sum_rows = _read_tsv_lines(summary_path)
            chroms: list[str] = []
            means: list[float] = []
            for row in sum_rows:
                if len(row) < 4 or row[0].strip().lower() == "total":
                    continue
                try:
                    chroms.append(row[0].strip()[:14])
                    means.append(float(row[3]))
                except ValueError:
                    continue
            if chroms and means:
                fig3, ax3 = plt.subplots(figsize=(min(12, max(6, len(chroms) * 0.35)), 3))
                ax3.bar(range(len(chroms)), means, color="#8b5cf6", alpha=0.8, edgecolor="none")
                ax3.set_xticks(range(len(chroms)))
                ax3.set_xticklabels(chroms, rotation=45, ha="right")
                ax3.set_title("Mean coverage by chromosome")
                ax3.set_ylabel("Mean depth")
                ax3.set_xlabel("Chromosome / contig")
                plt.tight_layout()
                fname3 = "depth_by_chrom.png"
                fig3.savefig(out_dir / fname3, dpi=100, bbox_inches="tight")
                plt.close(fig3)
                plots.append({
                    "plot_id": "depth_by_chrom",
                    "title": "Mean coverage by chromosome",
                    "caption": "Per-contig mean depth from mosdepth summary",
                    "filename": fname3,
                    "source_files": [f"data/samples/{sample_id}/qc/{summary_path.name}"],
                })
    except Exception as e:
        logger.warning("QC plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                             
                                                                             

_MODULE_SNV = "snv"


                              
                                                      
                                                             
def generate_snv_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    vcf_path = run_dir / "data" / "samples" / sample_id / "snv" / "deepvariant.vcf.gz"
    if not vcf_path.exists():
        return plots
    rel_src = f"data/samples/{sample_id}/snv/deepvariant.vcf.gz"
    snp_count = 0
    indel_count = 0
    af_vals: list[float] = []
    dp_vals: list[int] = []
    try:
        for line in _iter_vcf_gz(vcf_path):
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 10:
                continue
            ref, alt = parts[3], parts[4]
            fmt = parts[8].split(":")
            vals = parts[9].split(":")
                  
            if len(ref) == 1 and len(alt) == 1 and alt != ".":
                snp_count += 1
            elif alt != ".":
                indel_count += 1
                                       
            af = None
            af_idx = next((i for i, x in enumerate(fmt) if x == "AF"), None)
            if af_idx is not None and af_idx < len(vals):
                try:
                    af = float(vals[af_idx].split(",")[0])
                except (ValueError, IndexError):
                    pass
            if af is None:
                ad_idx = next((i for i, x in enumerate(fmt) if x == "AD"), None)
                if ad_idx is not None and ad_idx < len(vals):
                    try:
                        ad = vals[ad_idx].split(",")
                        ref_c, alt_c = int(ad[0]), int(ad[1]) if len(ad) > 1 else 0
                        total = ref_c + alt_c
                        af = alt_c / total if total else 0
                    except (ValueError, IndexError):
                        pass
            if af is not None and 0 <= af <= 1:
                af_vals.append(af)
                
            dp_idx = next((i for i, x in enumerate(fmt) if x == "DP"), None)
            if dp_idx is not None and dp_idx < len(vals):
                try:
                    dp_vals.append(int(vals[dp_idx]))
                except ValueError:
                    pass
        if snp_count or indel_count:
            fig, ax = plt.subplots(figsize=(4, 3))
            ax.bar(["SNP", "INDEL"], [snp_count, indel_count], color=["#2563eb", "#f59e0b"])
            ax.set_title("Variant counts")
            ax.set_ylabel("Count")
            plt.tight_layout()
            fname = "variant_counts.png"
            fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
            plt.close(fig)
            plots.append({
                "plot_id": "variant_counts",
                "title": "Variant counts",
                "caption": "SNP vs INDEL from DeepVariant VCF",
                "filename": fname,
                "source_files": [rel_src],
            })
        if af_vals:
            fig2, ax2 = plt.subplots(figsize=(5, 3))
            ax2.hist(af_vals, bins=min(50, max(10, len(af_vals) // 5)), color="#059669", alpha=0.7, edgecolor="white")
            ax2.set_title("VAF distribution")
            ax2.set_xlabel("Allele frequency")
            ax2.set_ylabel("Count")
            plt.tight_layout()
            fname2 = "vaf_hist.png"
            fig2.savefig(out_dir / fname2, dpi=100, bbox_inches="tight")
            plt.close(fig2)
            plots.append({
                "plot_id": "vaf_hist",
                "title": "VAF distribution",
                "caption": "Allele frequency from FORMAT/AF or AD",
                "filename": fname2,
                "source_files": [rel_src],
            })
        if dp_vals:
            fig3, ax3 = plt.subplots(figsize=(5, 3))
            ax3.hist(dp_vals, bins=min(50, max(10, len(dp_vals) // 5)), color="#7c3aed", alpha=0.7, edgecolor="white")
            ax3.set_title("Depth (DP) distribution")
            ax3.set_xlabel("DP")
            ax3.set_ylabel("Count")
            plt.tight_layout()
            fname3 = "dp_hist.png"
            fig3.savefig(out_dir / fname3, dpi=100, bbox_inches="tight")
            plt.close(fig3)
            plots.append({
                "plot_id": "dp_hist",
                "title": "DP distribution",
                "caption": "Depth from FORMAT/DP",
                "filename": fname3,
                "source_files": [rel_src],
            })
    except Exception as e:
        logger.warning("SNV plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
            
                                                                             

_MODULE_TRGT = "trgt"


                             
                                                     
                                                            
def generate_tr_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    vcf_path = run_dir / "data" / "samples" / sample_id / "tr" / "trgt.vcf.gz"
    if not vcf_path.exists():
        return plots
    rel_src = f"data/samples/{sample_id}/tr/trgt.vcf.gz"
    pass_count = 0
    nocall_count = 0
    lengths: list[int] = []
    deltas: list[int] = []
    try:
        for line in _iter_vcf_gz(vcf_path):
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 10:
                continue
            info = parts[7]
            fmt = parts[8].split(":")
            vals = parts[9].split(":")
            gt_idx = next((i for i, x in enumerate(fmt) if x == "GT"), None)
            gt = vals[gt_idx] if gt_idx is not None and gt_idx < len(vals) else "."
            if gt in (".", "./.", ".|."):
                nocall_count += 1
                continue
            pass_count += 1
            ref_len = len(parts[3])
            rl = None
            for f in info.split(";"):
                if f.startswith("RL="):
                    try:
                        rl = int(f.split("=", 1)[1])
                        break
                    except ValueError:
                        pass
            if rl is not None:
                ref_len = rl
            alen_val = None
            diff_val = None
            alen_idx = next((i for i, x in enumerate(fmt) if x == "ALEN"), None)
            if alen_idx is not None and alen_idx < len(vals):
                try:
                    alen_val = int(vals[alen_idx].split(",")[0])
                except (ValueError, IndexError):
                    pass
            diff_idx = next((i for i, x in enumerate(fmt) if x == "DIFF"), None)
            if diff_idx is not None and diff_idx < len(vals):
                try:
                    diff_val = int(vals[diff_idx].split(",")[0])
                except (ValueError, IndexError):
                    pass
            if alen_val is not None:
                lengths.append(alen_val)
            if diff_val is not None:
                deltas.append(diff_val)
            elif alen_val is not None and ref_len is not None:
                deltas.append(alen_val - ref_len)
        if pass_count or nocall_count:
            fig, ax = plt.subplots(figsize=(4, 3))
            ax.bar(["PASS", "nocall"], [pass_count, nocall_count], color=["#059669", "#94a3b8"])
            ax.set_title("Loci call status")
            ax.set_ylabel("Count")
            plt.tight_layout()
            fname = "loci_call_status.png"
            fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
            plt.close(fig)
            plots.append({
                "plot_id": "loci_call_status",
                "title": "Loci call status",
                "caption": "PASS vs nocall loci",
                "filename": fname,
                "source_files": [rel_src],
            })
        if lengths:
            fig2, ax2 = plt.subplots(figsize=(5, 3))
            ax2.hist(lengths, bins=min(40, max(10, len(lengths) // 3)), color="#0d9488", alpha=0.7, edgecolor="white")
            ax2.set_title("Repeat length distribution")
            ax2.set_xlabel("Allele length")
            ax2.set_ylabel("Count")
            plt.tight_layout()
            fname2 = "repeat_length_hist.png"
            fig2.savefig(out_dir / fname2, dpi=100, bbox_inches="tight")
            plt.close(fig2)
            plots.append({
                "plot_id": "repeat_length_hist",
                "title": "Repeat length distribution",
                "caption": "Called allele lengths from TRGT",
                "filename": fname2,
                "source_files": [rel_src],
            })
        if deltas:
            abs_deltas = [(abs(d), d) for d in deltas]
            abs_deltas.sort(reverse=True)
            top_n = abs_deltas[:15]
            if top_n:
                fig3, ax3 = plt.subplots(figsize=(5, 3))
                labels = [f"L{i+1}" for i in range(len(top_n))]
                ax3.barh(labels, [d[1] for d in top_n], color=["#059669" if d[1] > 0 else "#dc2626" for d in top_n])
                ax3.set_title("Top |Δ| repeat loci")
                ax3.set_xlabel("Δ vs ref")
                plt.tight_layout()
                fname3 = "top_delta_loci.png"
                fig3.savefig(out_dir / fname3, dpi=100, bbox_inches="tight")
                plt.close(fig3)
                plots.append({
                    "plot_id": "top_delta_loci",
                    "title": "Top |Δ| loci",
                    "caption": "Largest expansion/contraction vs ref",
                    "filename": fname3,
                    "source_files": [rel_src],
                })
    except Exception as e:
        logger.warning("TRGT plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                                          
                                                                             

_MODULE_METHYLATION = "methylation"


                                 
                                                        
                                                                                     
def _methylation_bed_path(methyl_dir: Path, sample_id: str) -> Path | None:
    primary = methyl_dir / f"{sample_id}_methylation.bed"
    if primary.exists():
        return primary
    for p in methyl_dir.glob("*_methylation.bed"):
        return p
    for name in ("methylation.combined.bed.gz", "methylation.combined.bed", "cpg_sites.bed.gz"):
        p = methyl_dir / name
        if p.exists():
            return p
    return None


                                 
                                                         
                                                                
def generate_methyl_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    methyl_dir = run_dir / "data" / "samples" / sample_id / "methyl"
    bed_path = _methylation_bed_path(methyl_dir, sample_id)
    if not bed_path:
        return plots
    rel_src = f"data/samples/{sample_id}/methyl/{bed_path.name}"
    pct_vals: list[float] = []
    depth_vals: list[int] = []
    try:
        opener = gzip.open if (bed_path.suffix == ".gz" or str(bed_path).endswith(".bed.gz")) else open
        with opener(bed_path, "rt", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 11:
                    try:
                        pct_vals.append(float(parts[10]))
                        if len(parts) >= 10:
                            depth_vals.append(int(parts[9]))
                    except (ValueError, IndexError):
                        pass
                elif len(parts) >= 4:
                    try:
                        pct_vals.append(float(parts[3]))
                    except (ValueError, IndexError):
                        pass
        if not pct_vals and not depth_vals:
            return plots
                             
        mean_pct = sum(pct_vals) / len(pct_vals) if pct_vals else 0
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.bar(["CpG methylation"], [mean_pct], color="#7c3aed", width=0.5)
        ax.set_ylabel("%")
        ax.set_ylim(0, 100)
        ax.set_title("CpG methylation")
        plt.tight_layout()
        fname = "global_methylation.png"
        fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
        plt.close(fig)
        plots.append({
            "plot_id": "global_methylation",
            "title": "CpG methylation",
            "caption": "Mean CpG methylation % across CpG sites",
            "filename": fname,
            "source_files": [rel_src],
        })
        if pct_vals:
            fig2, ax2 = plt.subplots(figsize=(5, 3))
            ax2.hist(pct_vals, bins=min(50, max(10, len(pct_vals) // 5)), color="#a855f7", alpha=0.7, edgecolor="white")
            ax2.set_title("Methyl fraction distribution")
            ax2.set_xlabel("% modified")
            ax2.set_ylabel("CpG sites")
            plt.tight_layout()
            fname2 = "methyl_fraction_hist.png"
            fig2.savefig(out_dir / fname2, dpi=100, bbox_inches="tight")
            plt.close(fig2)
            plots.append({
                "plot_id": "methyl_fraction_hist",
                "title": "Methyl fraction distribution",
                "caption": "Histogram across CpG sites",
                "filename": fname2,
                "source_files": [rel_src],
            })
        if depth_vals:
            fig3, ax3 = plt.subplots(figsize=(5, 3))
            ax3.hist(depth_vals, bins=min(50, max(10, len(depth_vals) // 5)), color="#6366f1", alpha=0.7, edgecolor="white")
            ax3.set_title("Coverage at CpG sites")
            ax3.set_xlabel("Depth")
            ax3.set_ylabel("Sites")
            plt.tight_layout()
            fname3 = "coverage_hist.png"
            fig3.savefig(out_dir / fname3, dpi=100, bbox_inches="tight")
            plt.close(fig3)
            plots.append({
                "plot_id": "coverage_hist",
                "title": "Coverage at CpG sites",
                "caption": "Depth distribution across CpG sites",
                "filename": fname3,
                "source_files": [rel_src],
            })
    except Exception as e:
        logger.warning("Methylation plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                              
                                                                             

_MODULE_MTDNA = "mtdna"


                                
                                                        
                                                                  
def generate_mtdna_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    mt_dir = run_dir / "data" / "samples" / sample_id / "mt"
    if not mt_dir.exists():
        return plots
                                                                       
    depth_file: Path | None = None
    for name in ("depth.txt", "coverage.depth.txt", "chrM.depth.txt", "mt.depth.txt"):
        p = mt_dir / name
        if p.exists():
            depth_file = p
            break
    if not depth_file:
        for sub in mt_dir.iterdir():
            if sub.is_dir():
                for name in ("depth.txt", "coverage.depth.txt"):
                    p = sub / name
                    if p.exists():
                        depth_file = p
                        break
                if depth_file:
                    break
    if depth_file:
        try:
            rows = _read_tsv_lines(depth_file)
            poss: list[int] = []
            depths: list[int] = []
            for row in rows:
                if len(row) < 3:
                    continue
                try:
                    poss.append(int(row[1]))
                    depths.append(int(row[2]))
                except ValueError:
                    continue
            if poss and depths:
                fig, ax = plt.subplots(figsize=(8, 2.5))
                ax.fill_between(poss, depths, alpha=0.5, color="#0d9488")
                ax.plot(poss, depths, color="#0f766e", linewidth=0.8)
                ax.set_title("mtDNA depth track")
                ax.set_xlabel("Position")
                ax.set_ylabel("Depth")
                plt.tight_layout()
                rel = str(depth_file.relative_to(run_dir)) if run_dir in depth_file.parents else depth_file.name
                fname = "mt_depth_track.png"
                fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
                plt.close(fig)
                plots.append({
                    "plot_id": "mt_depth_track",
                    "title": "mtDNA depth track",
                    "caption": "Depth across chrM from existing depth file",
                    "filename": fname,
                    "source_files": [rel],
                })
        except Exception as e:
            logger.warning("mtDNA depth track for sample %s failed: %s", sample_id, e)
                                                                                  
    het_vals: list[float] = []
    for jpath in (mt_dir / "summary.json", mt_dir / "stats.json"):
        if not jpath.exists():
            continue
        try:
            data = json.loads(jpath.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if "heteroplasmy" in data and isinstance(data["heteroplasmy"], list):
                    for h in data["heteroplasmy"]:
                        if isinstance(h, (int, float)):
                            het_vals.append(float(h))
                        elif isinstance(h, dict) and "pct" in h:
                            het_vals.append(float(h["pct"]))
                if "max_het_pct" in data and data["max_het_pct"] is not None:
                    het_vals.append(float(data["max_het_pct"]))
        except Exception:
            pass
    if not het_vals:
                                          
        for tpath in mt_dir.glob("*.tsv"):
            rows = _read_tsv_lines(tpath)
            if not rows:
                continue
            header = rows[0]
            hi = next((i for i, h in enumerate(header) if "het" in h.lower() or "pct" in h.lower()), None)
            if hi is not None:
                for row in rows[1:]:
                    if hi < len(row):
                        try:
                            het_vals.append(float(row[hi]))
                        except ValueError:
                            pass
            if het_vals:
                break
    if het_vals:
        try:
            fig, ax = plt.subplots(figsize=(5, 3))
            ax.hist(het_vals, bins=min(25, max(5, len(het_vals))), color="#0d9488", alpha=0.7, edgecolor="white")
            ax.set_title("Heteroplasmy distribution")
            ax.set_xlabel("Heteroplasmy %")
            ax.set_ylabel("Count")
            plt.tight_layout()
            fname = "heteroplasmy_hist_or_bar.png"
            fig.savefig(out_dir / fname, dpi=100, bbox_inches="tight")
            plt.close(fig)
            plots.append({
                "plot_id": "heteroplasmy_hist_or_bar",
                "title": "Heteroplasmy distribution",
                "caption": "From Himito heteroplasmy table / summary",
                "filename": fname,
                "source_files": [f"data/samples/{sample_id}/mt/summary.json"],
            })
        except Exception as e:
            logger.warning("mtDNA heteroplasmy plot for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                     
                                                                             

_MODULE_SV = "sv"


                          
                                                 
                                                        
def _vcf_info_dict(info: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in info.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


                                
                                                       
                                                       
def _open_vcf_text_lines(path: Path):
    if str(path).endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
            yield from f
    else:
        with path.open("rt", encoding="utf-8", errors="replace") as f:
            yield from f


                             
                                                     
                                                              
def generate_sv_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    sv_dir = run_dir / "data" / "samples" / sample_id / "sv" / "pbsv"
    vcf_path: Path | None = None
    for name in (f"{sample_id}.sv.vcf.gz", f"{sample_id}.sv.vcf"):
        p = sv_dir / name
        if p.exists():
            vcf_path = p
            break
    if not vcf_path:
        return plots
    rel = f"data/samples/{sample_id}/sv/pbsv/{vcf_path.name}"
    svlen_list: list[int] = []
    svtype_counts: dict[str, int] = defaultdict(int)
    try:
        for line in _open_vcf_text_lines(vcf_path):
            if line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 8:
                continue
            info = _vcf_info_dict(parts[7])
            svt = (info.get("SVTYPE") or "UNK").strip().upper()
            svtype_counts[svt] += 1
            sl = info.get("SVLEN")
            if sl:
                try:
                    svlen_list.append(int(abs(float(sl.split(",")[0]))))
                except (ValueError, IndexError):
                    pass
            else:
                try:
                    pos = int(parts[1])
                except ValueError:
                    pos = 0
                end = info.get("END")
                if end:
                    try:
                        ei = int(end)
                        if ei > pos:
                            svlen_list.append(ei - pos)
                    except ValueError:
                        pass
    except Exception as e:
        logger.warning("SV plots: failed reading VCF for sample %s: %s", sample_id, e)
        return plots
    try:
        if svtype_counts:
            labels = list(svtype_counts.keys())
            vals = [svtype_counts[k] for k in labels]
            fig, ax = plt.subplots(figsize=(5, 3))
            ax.bar(labels, vals, color="#7c3aed", alpha=0.85)
            ax.set_title("SV counts by type (pbsv)")
            ax.set_ylabel("Count")
            plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
            plt.tight_layout()
            fn = "sv_svtype_counts.png"
            fig.savefig(out_dir / fn, dpi=100, bbox_inches="tight")
            plt.close(fig)
            plots.append({
                "plot_id": "sv_svtype_counts",
                "title": "SV types",
                "caption": "Record counts by SVTYPE in pbsv VCF",
                "filename": fn,
                "source_files": [rel],
            })
        if svlen_list:
            fig2, ax2 = plt.subplots(figsize=(5, 3))
            ax2.hist(svlen_list, bins=min(40, max(8, len(svlen_list) // 3)), color="#a855f7", alpha=0.8, edgecolor="white")
            ax2.set_title("SV length distribution")
            ax2.set_xlabel("Length (bp)")
            ax2.set_ylabel("Count")
            plt.tight_layout()
            fn2 = "sv_length_hist.png"
            fig2.savefig(out_dir / fn2, dpi=100, bbox_inches="tight")
            plt.close(fig2)
            plots.append({
                "plot_id": "sv_length_hist",
                "title": "SV length distribution",
                "caption": "Absolute SVLEN (or END−POS) from pbsv VCF",
                "filename": fn2,
                "source_files": [rel],
            })
    except Exception as e:
        logger.warning("SV plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                         
                                                                             

_MODULE_CNV = "cnv"


                             
                                                    
                                                               
def _find_hificnv_vcf(cnv_dir: Path) -> Path | None:
    if not cnv_dir.is_dir():
        return None
    matches = sorted(cnv_dir.glob("hificnv.*.vcf.gz"))
    return matches[0] if matches else None


                              
                                                      
                                                               
def generate_cnv_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    cnv_dir = run_dir / "data" / "samples" / sample_id / "cnv"
    vcf_path = _find_hificnv_vcf(cnv_dir)
    if not vcf_path:
        return plots
    rel = f"data/samples/{sample_id}/cnv/{vcf_path.name}"
    gains = 0
    losses = 0
    seg_lens: list[int] = []
    try:
        with gzip.open(vcf_path, "rt", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                parts = line.strip().split("\t")
                if len(parts) < 8:
                    continue
                info = _vcf_info_dict(parts[7])
                try:
                    pos = int(parts[1])
                except ValueError:
                    pos = 0
                end = info.get("END")
                svlen = info.get("SVLEN")
                length_bp = 0
                if end:
                    try:
                        length_bp = int(end) - pos
                    except ValueError:
                        pass
                elif svlen:
                    try:
                        length_bp = int(abs(float(svlen)))
                    except ValueError:
                        pass
                if length_bp > 0:
                    seg_lens.append(length_bp)
                svt = (info.get("SVTYPE") or "").strip().upper()
                cn_s = info.get("CN")
                cn: float | None = None
                if cn_s is not None:
                    try:
                        cn = float(cn_s)
                    except ValueError:
                        pass
                if svt == "DUP" or (cn is not None and cn > 2):
                    gains += 1
                elif svt == "DEL" or (cn is not None and cn < 2):
                    losses += 1
    except Exception as e:
        logger.warning("CNV plots: failed reading VCF for sample %s: %s", sample_id, e)
        return plots
    try:
        if gains or losses:
            fig, ax = plt.subplots(figsize=(4, 3))
            ax.bar(["Gain / DUP", "Loss / DEL"], [gains, losses], color=["#16a34a", "#dc2626"])
            ax.set_title("HiFiCNV segments")
            ax.set_ylabel("Count")
            plt.tight_layout()
            fn = "cnv_gain_loss.png"
            fig.savefig(out_dir / fn, dpi=100, bbox_inches="tight")
            plt.close(fig)
            plots.append({
                "plot_id": "cnv_gain_loss",
                "title": "CNV gains vs losses",
                "caption": "From HiFiCNV VCF (SVTYPE / CN)",
                "filename": fn,
                "source_files": [rel],
            })
        if seg_lens:
            fig2, ax2 = plt.subplots(figsize=(5, 3))
            ax2.hist(seg_lens, bins=min(30, max(8, len(seg_lens) // 4)), color="#059669", alpha=0.8, edgecolor="white")
            ax2.set_title("CNV segment lengths")
            ax2.set_xlabel("bp")
            plt.tight_layout()
            fn2 = "cnv_segment_len_hist.png"
            fig2.savefig(out_dir / fn2, dpi=100, bbox_inches="tight")
            plt.close(fig2)
            plots.append({
                "plot_id": "cnv_segment_len",
                "title": "Segment length distribution",
                "caption": "Segment size from HiFiCNV VCF",
                "filename": fn2,
                "source_files": [rel],
            })
    except Exception as e:
        logger.warning("CNV plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                         
                                                                             

_MODULE_PHASING = "phasing"


                                  
                                                         
                                                                     
def _phasing_block_lengths(blocks_path: Path) -> list[int]:
    lengths: list[int] = []
    try:
        if str(blocks_path).endswith(".gz"):
            fh = gzip.open(blocks_path, "rt", encoding="utf-8", errors="ignore")
        else:
            fh = blocks_path.open("rt", encoding="utf-8", errors="ignore")
    except OSError:
        return lengths
    try:
        text = fh.read()
    finally:
        fh.close()
    lines = text.strip().splitlines()
    if len(lines) < 2:
        return lengths
    sep = "\t" if "\t" in lines[0] else ","
    header = [c.strip().lower() for c in lines[0].split(sep)]
    try:
        si = header.index("start")
        ei = header.index("end")
    except ValueError:
        return lengths
    for line in lines[1:]:
        parts = line.split(sep)
        if len(parts) <= max(si, ei):
            continue
        try:
            s, e = int(parts[si]), int(parts[ei])
        except ValueError:
            continue
        if e >= s:
            lengths.append(e - s + 1)
    return lengths


                                  
                                                          
                                                                   
def generate_phasing_plots(run_dir: Path, sample_id: str, out_dir: Path) -> list[dict[str, Any]]:
    plots: list[dict[str, Any]] = []
    pdir = run_dir / "data" / "samples" / sample_id / "phasing"
    summary_path = pdir / "summary.tsv"
    blocks_path = pdir / "blocks.tsv"
    if not blocks_path.exists():
        gz = pdir / "blocks.tsv.gz"
        if gz.exists():
            blocks_path = gz
    rel_summary = f"data/samples/{sample_id}/phasing/summary.tsv"
    rel_blocks = f"data/samples/{sample_id}/phasing/{blocks_path.name}" if blocks_path.exists() else rel_summary

    lengths = _phasing_block_lengths(blocks_path) if blocks_path.exists() else []
    try:
        if lengths:
            fig, ax = plt.subplots(figsize=(5, 3))
            ax.hist(lengths, bins=min(40, max(8, len(lengths) // 4)), color="#2563eb", alpha=0.8, edgecolor="white")
            ax.set_title("Phase block lengths (HiPhase)")
            ax.set_xlabel("Block length (bp)")
            ax.set_ylabel("Count")
            plt.tight_layout()
            fn = "phasing_block_length_hist.png"
            fig.savefig(out_dir / fn, dpi=100, bbox_inches="tight")
            plt.close(fig)
            plots.append({
                "plot_id": "phasing_block_hist",
                "title": "Phase block lengths",
                "caption": "From phasing/blocks.tsv",
                "filename": fn,
                "source_files": [rel_blocks],
            })
        if summary_path.exists():
            from .phasing_metrics import _parse_phasing_summary_tsv

            parsed = _parse_phasing_summary_tsv(summary_path)
            if parsed:
                phased_pct = parsed.get("phased_pct")
                n_blocks = parsed.get("n_blocks")
                ng50 = parsed.get("ng50")
                xs: list[str] = []
                ys: list[float] = []
                if phased_pct is not None:
                    pp = float(phased_pct)
                    xs.append("Phased %")
                    ys.append(pp * 100.0 if pp <= 1.0 else pp)
                if n_blocks is not None:
                    xs.append("Blocks")
                    ys.append(float(n_blocks))
                if ng50 is not None:
                    xs.append("NG50 (bp)")
                    ys.append(float(ng50))
                if xs:
                    fig2, ax2 = plt.subplots(figsize=(5, 3))
                    ax2.bar(xs, ys, color="#0d9488", alpha=0.85)
                    ax2.set_title("Phasing summary")
                    plt.setp(ax2.get_xticklabels(), rotation=20, ha="right")
                    plt.tight_layout()
                    fn2 = "phasing_summary_bars.png"
                    fig2.savefig(out_dir / fn2, dpi=100, bbox_inches="tight")
                    plt.close(fig2)
                    plots.append({
                        "plot_id": "phasing_summary",
                        "title": "Phasing summary",
                        "caption": "From phasing/summary.tsv",
                        "filename": fn2,
                        "source_files": [rel_summary],
                    })
    except Exception as e:
        logger.warning("Phasing plots for sample %s failed: %s", sample_id, e)
    return plots


                                                                             
                                               
                                                                             

                              
                                                      
                                                              
def generate_all_plots(run_dir: Path, manifest: dict[str, Any], summary: dict[str, Any]) -> None:
    if plt is None:
        raise RuntimeError(MATPLOTLIB_REQUIRED_MSG)
    run_dir = Path(run_dir).expanduser().resolve()
    reports_plots = run_dir / "reports" / "plots"
    samples = manifest.get("samples", [])
    if not samples:
        return
    logger.info("Generating plots for run_dir=%s, samples=%s", run_dir, [s.get("sample_id") for s in samples])
    for s in samples:
        sample_id = str(s.get("sample_id") or "").strip()
        if not sample_id:
            continue
                                                                 
        try:
            out = reports_plots / sample_id / _MODULE_ALIGNMENT
            safe_mkdir(out)
            plots = generate_alignment_plots(run_dir, sample_id, out, summary)
            write_index_json(out, _MODULE_ALIGNMENT, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module alignment for sample %s failed: %s", sample_id, e)
            
        try:
            out = reports_plots / sample_id / _MODULE_QC
            safe_mkdir(out)
            plots = generate_qc_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_QC, sample_id, plots)
            if plots:
                logger.info("QC: wrote %s plots for sample %s", len(plots), sample_id)
        except Exception as e:
            logger.warning("Plot module qc for sample %s failed: %s", sample_id, e)
             
        try:
            out = reports_plots / sample_id / _MODULE_SNV
            safe_mkdir(out)
            plots = generate_snv_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_SNV, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module snv for sample %s failed: %s", sample_id, e)
                   
        try:
            out = reports_plots / sample_id / _MODULE_SV
            safe_mkdir(out)
            plots = generate_sv_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_SV, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module sv for sample %s failed: %s", sample_id, e)
                       
        try:
            out = reports_plots / sample_id / _MODULE_CNV
            safe_mkdir(out)
            plots = generate_cnv_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_CNV, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module cnv for sample %s failed: %s", sample_id, e)
              
        try:
            out = reports_plots / sample_id / _MODULE_TRGT
            safe_mkdir(out)
            plots = generate_tr_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_TRGT, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module trgt for sample %s failed: %s", sample_id, e)
                           
        try:
            out = reports_plots / sample_id / _MODULE_PHASING
            safe_mkdir(out)
            plots = generate_phasing_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_PHASING, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module phasing for sample %s failed: %s", sample_id, e)
                     
        try:
            out = reports_plots / sample_id / _MODULE_METHYLATION
            safe_mkdir(out)
            plots = generate_methyl_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_METHYLATION, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module methylation for sample %s failed: %s", sample_id, e)
               
        try:
            out = reports_plots / sample_id / _MODULE_MTDNA
            safe_mkdir(out)
            plots = generate_mtdna_plots(run_dir, sample_id, out)
            write_index_json(out, _MODULE_MTDNA, sample_id, plots)
        except Exception as e:
            logger.warning("Plot module mtdna for sample %s failed: %s", sample_id, e)
