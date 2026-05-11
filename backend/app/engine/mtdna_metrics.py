from __future__ import annotations

import gzip
import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

                                                   
_MITO_CONTIG_PATTERNS = (
    "chrM", "chrMT", "MT", "M",
    "NC_005089.1", "NC_012920.1", "NC_001807.4", "NC_021151.1",
    "mitochondrion",
)


                           
                     
                                                                                
def _is_mito_contig(name: str) -> bool:
    n = (name or "").strip()
    if not n:
        return False
    n_lower = n.lower()
    n_plain = n_lower.removeprefix("chr") if n_lower.startswith("chr") else n_lower
    for pat in _MITO_CONTIG_PATTERNS:
        if pat.lower() in n_lower or (pat.lower().replace("chr", "") in n_plain):
            return True
    if re.match(r"^NC_\d+\.\d+$", n):
        return True
    return False


                                     
                            
                                                                      
def _parse_mosdepth_mito_mean(qc_dir: Path) -> float | None:
    for name in ("mosdepth.summary.txt", "mosdepth.mosdepth.summary.txt"):
        p = qc_dir / name
        if not p.exists():
            continue
        try:
            for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                if not line.strip() or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) < 4:
                    continue
                contig = parts[0].strip()
                if not _is_mito_contig(contig):
                    continue
                mean = float(parts[3])
                if mean > 0:
                    return round(mean, 2)
                return mean                         
        except Exception as e:
            logger.debug("mtdna_metrics: mosdepth parse failed: %s", e)
    return None


                                            
                                   
                                                                          
def _parse_max_heteroplasmy_from_tsv(tsv_path: Path) -> float | None:
    if not tsv_path.exists():
        return None
    try:
        opener = gzip.open if str(tsv_path).endswith(".gz") else open
        with opener(tsv_path, "rt", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except Exception:
        return None
    max_vaf = 0.0
    for line in lines[1:]:               
        parts = line.strip().split("\t")
        if len(parts) >= 5:
            try:
                v = float(parts[4])
                if v > max_vaf:
                    max_vaf = v
            except ValueError:
                pass
    return round(max_vaf, 4) if max_vaf > 0 else (0.0 if lines else None)


                               
                                                      
                                                         
def _count_vcf_variants(vcf_path: Path) -> int:
    if not vcf_path.exists() or not vcf_path.is_file():
        return 0
    try:
        opener = gzip.open if vcf_path.suffix == ".gz" or str(vcf_path).endswith(".vcf.gz") else open
        with opener(vcf_path, "rt", encoding="utf-8", errors="ignore") as f:
            count = sum(1 for line in f if line.strip() and not line.startswith("#"))
        return count
    except Exception:
        return 0


                               
                      
                                                       
def _compute_mean_depth(bam_path: Path) -> float:
    if not bam_path.exists() or not bam_path.is_file():
        return 0.0
    try:
        result = subprocess.run(
            ["samtools", "depth", "-a", str(bam_path)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            return 0.0
        lines = [l for l in result.stdout.strip().splitlines() if l]
        if not lines:
            return 0.0
        total = 0
        count = 0
        for line in lines:
            parts = line.split("\t")
            if len(parts) >= 3:
                try:
                    total += int(parts[2])
                    count += 1
                except ValueError:
                    pass
        return total / count if count > 0 else 0.0
    except Exception:
        return 0.0


                                        
                               
                                                             
def _parse_mean_depth_from_stats(stats_path: Path) -> float:
    if not stats_path.exists() or not stats_path.is_file():
        return 0.0
    try:
        text = stats_path.read_text(encoding="utf-8", errors="ignore")
                                                     
        if stats_path.suffix == ".json":
            data = json.loads(text)
            if isinstance(data, dict):
                for key in ("mean_depth", "mean_depth_coverage", "depth", "avg_depth"):
                    v = data.get(key)
                    if v is not None:
                        return float(v)
                                                                    
        for line in text.splitlines():
            if "mean_depth" in line.lower() or "depth" in line.lower():
                parts = re.split(r"[\s\t:,]+", line)
                for i, p in enumerate(parts):
                    if p.lower() in ("mean_depth", "depth", "avg_depth", "coverage"):
                        if i + 1 < len(parts):
                            try:
                                return float(parts[i + 1])
                            except ValueError:
                                pass
                                       
            try:
                return float(line.strip())
            except ValueError:
                pass
    except Exception:
        pass
    return 0.0


                                   
                          
                                                         
def _parse_mtdna_sample_dir(mt_dir: Path) -> dict[str, Any]:
    skip_path = mt_dir / "mtdna_soft_skip.json"
    if skip_path.is_file():
        try:
            raw = json.loads(skip_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("kind") == "mtdna_extract_soft_skip":
                msg = (raw.get("message") or "").strip() or (
                    "No mitochondrial contig found; mtDNA calling was skipped."
                )
                return {
                    "het_variants": None,
                    "max_het_pct": None,
                    "mean_depth": None,
                    "failure_reason": None,
                    "status": "warning",
                    "warning": msg,
                }
        except Exception:
            pass

    result: dict[str, Any] = {
        "het_variants": None,
        "max_het_pct": None,
        "mean_depth": None,
        "failure_reason": None,
    }
    failures: list[str] = []

    if not mt_dir.exists() or not mt_dir.is_dir():
        result["failure_reason"] = "mt_dir_missing"
        return result

    qc_dir = mt_dir.parent / "qc"

                              
    vcf_candidates: list[Path] = [
        mt_dir / "variants.vcf.gz",
        mt_dir / "variants.vcf",
        mt_dir / "mito.vcf.gz",
        mt_dir / "mito.vcf",
        mt_dir / "final_assembly.vcf.gz",
        mt_dir / "final_assembly.vcf",
    ]
    try:
        for sub in mt_dir.iterdir():
            if sub.is_dir():
                vcf_candidates.extend([
                    sub / "variants.vcf.gz",
                    sub / "variants.vcf",
                    sub / "final_assembly.vcf.gz",
                    sub / "final_assembly.vcf",
                ])
    except OSError:
        pass
    for vcf in vcf_candidates:
        if vcf.exists():
            result["het_variants"] = _count_vcf_variants(vcf)
            break
    if result["het_variants"] is None:
        failures.append("no_vcf_found")

                                                             
    het_tsv = mt_dir / "heteroplasmy.tsv.gz"
    if het_tsv.exists():
        v = _parse_max_heteroplasmy_from_tsv(het_tsv)
        if v is not None:
            result["max_het_pct"] = v
    if result["max_het_pct"] is None:
        summary_path = mt_dir / "summary.json"
        if summary_path.exists():
            try:
                data = json.loads(summary_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("max_het_pct") is not None:
                    result["max_het_pct"] = float(data["max_het_pct"])
            except Exception:
                pass
    if result["max_het_pct"] is None and het_tsv.exists():
        result["max_het_pct"] = 0.0                               
    elif result["max_het_pct"] is None:
        failures.append("no_heteroplasmy_file")

                                                                             
    depth_val = _parse_mosdepth_mito_mean(qc_dir)
    if depth_val is not None:
        result["mean_depth"] = depth_val
    if result["mean_depth"] is None:
        stats_candidates = [
            mt_dir / "summary.json",
            mt_dir / "stats.json",
            mt_dir / "stats.tsv",
            mt_dir / "coverage_summary.txt",
            mt_dir / "summary.tsv",
        ]
        try:
            for sub in mt_dir.iterdir():
                if sub.is_dir():
                    stats_candidates.extend([
                        sub / "summary.json",
                        sub / "stats.json",
                        sub / "stats.tsv",
                    ])
        except OSError:
            pass
        for sp in stats_candidates:
            if sp.exists():
                d = _parse_mean_depth_from_stats(sp)
                if d > 0:
                    result["mean_depth"] = round(d, 1)
                    break
    if result["mean_depth"] is None:
        for bam in (
            mt_dir / "aligned.bam",
            mt_dir / "reads_vs_assembly.bam",
            mt_dir / "assembly.bam",
            mt_dir / "mt.bam",
        ):
            if bam.exists():
                d = _compute_mean_depth(bam)
                if d > 0:
                    result["mean_depth"] = round(d, 1)
                    break
    if result["mean_depth"] is None:
        try:
            for bam in mt_dir.rglob("*.bam"):
                d = _compute_mean_depth(bam)
                if d > 0:
                    result["mean_depth"] = round(d, 1)
                    break
        except OSError:
            pass
    if result["mean_depth"] is None:
        failures.append("mean_depth_unavailable")

                                                  
    summary_path = mt_dir / "summary.json"
    if summary_path.exists():
        try:
            data = json.loads(summary_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if data.get("het_variants") is not None:
                    result["het_variants"] = int(data["het_variants"])
                if data.get("max_het_pct") is not None:
                    result["max_het_pct"] = float(data["max_het_pct"])
                if data.get("mean_depth") is not None and data["mean_depth"] is not None:
                    result["mean_depth"] = float(data["mean_depth"])
        except Exception:
            pass

    if failures:
        result["failure_reason"] = "; ".join(failures)
    else:
        result.pop("failure_reason", None)                         

    return result


                                        
                                
                                                              
def collect_mtdna_sample_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    mtdna_enabled = bool((manifest.get("modules") or {}).get("mtdna", {}).get("enabled"))
    if not mtdna_enabled:
        return {}
    samples = manifest.get("samples", [])
    if not samples:
        return {}

    sample_metrics: dict[str, dict[str, Any]] = {}
    for s in samples:
        sid = s.get("sample_id") or s.get("bam_path") or "unknown"
        if not sid or sid == "unknown":
            continue
        mt_dir = run_dir / "data" / "samples" / sid / "mt"
        parsed = _parse_mtdna_sample_dir(mt_dir)
        sample_metrics[str(sid)] = {"mtdna": parsed}
    return sample_metrics


                                            
                                                                    
                                                                            
def aggregate_mtdna_into_run_summary(run_dir: Path, manifest: dict[str, Any]) -> None:
    metrics = collect_mtdna_sample_metrics(run_dir, manifest)
    if not metrics:
        return

    reports_dir = run_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_path = reports_dir / "summary.json"

    existing: dict[str, Any] = {}
    if summary_path.exists():
        try:
            existing = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning("mtdna_metrics: failed to parse %s: %s; not rewriting", summary_path, e)
            return
    if not isinstance(existing, dict):
        logger.warning("mtdna_metrics: %s is not a JSON object; not rewriting", summary_path)
        return

    existing.setdefault("sample_metrics", {})
    for sid, m in metrics.items():
        if sid not in existing["sample_metrics"]:
            existing["sample_metrics"][sid] = {}
        existing["sample_metrics"][sid].update(m)

    summary_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
