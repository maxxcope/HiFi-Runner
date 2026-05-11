from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


                         
                                                
                                                           
def _find_cnv_vcf(cnv_dir: Path) -> Path | None:
    if not cnv_dir.is_dir():
        return None
    matches = sorted(cnv_dir.glob("hificnv.*.vcf.gz"))
    return matches[0] if matches else None


                       
              
                                                          
def _parse_info(info_str: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in info_str.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


                                  
                         
                                                                     
def _parse_cnv_vcf_summary(vcf_path: Path) -> dict[str, Any]:
    segments = 0
    gains = 0
    losses = 0
    mb_affected = 0.0

                           
                                                  
                                                       
    def _safe_float(s: str | None) -> float | None:
        if s is None:
            return None
        try:
            return float(s)
        except (ValueError, TypeError):
            return None

                         
                                                
                                                  
    def _safe_int(s: str | None) -> int | None:
        if s is None:
            return None
        try:
            return int(float(s))
        except (ValueError, TypeError):
            return None

    try:
        with gzip.open(vcf_path, "rt", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                parts = line.strip().split("\t")
                if len(parts) < 8:
                    continue
                segments += 1
                chrom, pos_str, _ref, _alt = parts[0], parts[1], parts[3], parts[4]
                info = _parse_info(parts[7])

                try:
                    pos = int(pos_str)
                except (ValueError, TypeError):
                    pos = 0

                end = _safe_int(info.get("END"))
                svlen = _safe_float(info.get("SVLEN"))
                if end is not None:
                    length_bp = end - pos
                elif svlen is not None:
                    length_bp = int(abs(svlen))
                else:
                    length_bp = 0
                if length_bp > 0:
                    mb_affected += length_bp / 1e6

                svtype = (info.get("SVTYPE") or "").strip().upper()
                cn = _safe_float(info.get("CN"))

                if svtype == "DUP":
                    gains += 1
                elif svtype == "DEL":
                    losses += 1
                elif cn is not None:
                    if cn > 2:
                        gains += 1
                    elif cn < 2:
                        losses += 1
    except (OSError, gzip.BadGzipFile) as e:
        logger.warning("cnv_metrics: failed to read VCF %s: %s", vcf_path, e)
        return {
            "segments": 0,
            "gains": 0,
            "losses": 0,
            "mb_affected": 0.0,
        }

    return {
        "segments": segments,
        "gains": gains,
        "losses": losses,
        "mb_affected": round(mb_affected, 4),
    }


                                      
                              
                                                               
def collect_cnv_sample_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    run_dir = run_dir.expanduser()
    cnv_enabled = bool((manifest.get("modules") or {}).get("cnv", {}).get("enabled"))
    if not cnv_enabled:
        return {}

    samples = manifest.get("samples") or []
    sample_ids = [s.get("sample_id") for s in samples if s.get("sample_id")]
    if not sample_ids:
        return {}

    sample_metrics: dict[str, dict[str, Any]] = {}
    for sid in sample_ids:
        sid = str(sid)
        cnv_dir = run_dir / "data" / "samples" / sid / "cnv"
        vcf_path = _find_cnv_vcf(cnv_dir)
        if vcf_path is None:
            continue
        summary = _parse_cnv_vcf_summary(vcf_path)
        summary["sample_id"] = sid
        cnv_dir.mkdir(parents=True, exist_ok=True)
        summary_path = cnv_dir / "summary.json"
        try:
            summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        except OSError as e:
            logger.warning("cnv_metrics: failed to write %s: %s", summary_path, e)
        sample_metrics[sid] = {"cnv": summary}
    return sample_metrics


                                          
                                                                  
                                                                        
def aggregate_cnv_into_run_summary(run_dir: Path, manifest: dict[str, Any]) -> None:
    metrics = collect_cnv_sample_metrics(run_dir, manifest)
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
            logger.warning("cnv_metrics: failed to parse %s: %s; not rewriting", summary_path, e)
            return
    if not isinstance(existing, dict):
        logger.warning("cnv_metrics: %s is not a JSON object; not rewriting", summary_path)
        return

    existing.setdefault("sample_metrics", {})
    for sid, m in metrics.items():
        if sid not in existing["sample_metrics"]:
            existing["sample_metrics"][sid] = {}
        existing["sample_metrics"][sid].update(m)

    summary_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
