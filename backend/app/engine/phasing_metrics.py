from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


                                      
                             
                                                           
def _parse_phasing_summary_tsv(path: Path) -> dict[str, Any] | None:
    if not path.exists() or not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="ignore").strip()
    except Exception:
        return None
                                                                               
    first_line = text.splitlines()[0] if text else ""
    sep = "\t" if "\t" in first_line else ","
    lines = text.splitlines()
    if not lines or len(lines) < 2:
        return None

    header = [c.strip().lower() for c in lines[0].split(sep)]
    chrom_col = "chromosome" if "chromosome" in header else ("chrom" if "chrom" in header else None)

                                                                                    
    row: dict[str, str] | None = None
    for i in range(1, len(lines)):
        parts = lines[i].split(sep)
        if len(parts) < len(header):
            parts.extend([""] * (len(header) - len(parts)))
        r = dict(zip(header, parts[: len(header)]))
        if chrom_col and str(r.get(chrom_col, "")).strip().lower() == "all":
            row = r
            break
    if row is None:
        values = lines[1].split(sep)
        if len(values) < len(header):
            values.extend([""] * (len(header) - len(values)))
        row = dict(zip(header, values[: len(header)]))

                      
                                             
                                                               
    def _float(key: str, default: float | None = None) -> float | None:
        aliases = [key, key.replace("_", ""), key.replace("-", "_")]
        for k in aliases:
            if k in row:
                try:
                    return float(str(row[k]).strip())
                except ValueError:
                    pass
        return default

                    
                                           
                                                                
    def _int(key: str, default: int | None = None) -> int | None:
        v = _float(key)
        if v is not None:
            return int(v)
        return default

                                                                           
                                                                                              
    phased = (
        _int("num_phased")
        or _int("phased_variants")
        or _int("phased")
        or _int("n_phased")
    )
    total = (
        _int("num_heterozygous")
        or _int("total_variants")
        or _int("total")
        or _int("n_variants")
        or _int("n_total")
    )
    phased_pct_val = _float("phased_pct")
    if phased is not None and total is not None and total > 0:
        phased_pct = phased / total
    elif phased_pct_val is not None:
        phased_pct = phased_pct_val / 100.0 if phased_pct_val > 1 else phased_pct_val
    else:
        phased_pct = None

                                  
    n_blocks = (
        _int("num_blocks")
        or _int("n_blocks")
        or _int("n_phase_blocks")
        or _int("blocks")
    )

                                                                                     
                                                                                         
    ng50: float | None = None
    for key in ("block_ng50", "block_ngc50", "ng50", "ngc50", "haplotype_ng50"):
        v = _float(key)
        if v is not None:
            ng50 = v
            break

                                                                      
    switch_err_pct = _float("switch_err_pct") or _float("switch_error_rate")

    out: dict[str, Any] = {}
    if phased_pct is not None:
        out["phased_pct"] = round(phased_pct, 2)
    if n_blocks is not None:
        out["n_blocks"] = n_blocks
    if ng50 is not None:
        out["ng50"] = round(ng50, 0)
    if switch_err_pct is not None:
        out["switch_err_pct"] = round(switch_err_pct, 2)
    if not out:
        return None
    return out


                                    
                           
                                                   
def _compute_n50_from_blocks(path: Path) -> float | None:
    if not path.exists() or not path.is_file():
        return None

    try:
        if str(path).endswith(".gz"):
            fh = gzip.open(path, "rt", encoding="utf-8", errors="ignore")
        else:
            fh = path.open("rt", encoding="utf-8", errors="ignore")
    except Exception:
        return None

    try:
        text = fh.read().strip()
    finally:
        fh.close()

    if not text:
        return None
    lines = text.splitlines()
    if len(lines) < 2:
        return None

    first_line = lines[0]
    sep = "\t" if "\t" in first_line else ","
    header = [c.strip().lower() for c in first_line.split(sep)]
    try:
        start_idx = header.index("start")
        end_idx = header.index("end")
    except ValueError:
        return None

    lengths: list[int] = []
    for line in lines[1:]:
        if not line.strip():
            continue
        parts = line.split(sep)
        if len(parts) <= max(start_idx, end_idx):
            continue
        try:
            start = int(parts[start_idx])
            end = int(parts[end_idx])
        except ValueError:
            continue
        length = end - start + 1
        if length > 0:
            lengths.append(length)

    if not lengths:
        return None

    lengths.sort(reverse=True)
    total = sum(lengths)
    if total <= 0:
        return None
    half = total / 2.0
    running = 0
    for L in lengths:
        running += L
        if running >= half:
            return float(L)
    return None


                                          
                                  
                                                                  
def collect_phasing_sample_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    phasing_enabled = bool((manifest.get("modules") or {}).get("phasing", {}).get("enabled"))
    if not phasing_enabled:
        return {}
    samples = manifest.get("samples", [])
    if not samples:
        return {}

    sample_metrics: dict[str, dict[str, Any]] = {}
    for s in samples:
        sid = s.get("sample_id") or s.get("bam_path") or "unknown"
        if not sid or sid == "unknown":
            continue
        phasing_dir = run_dir / "data" / "samples" / sid / "phasing"
        summary_path = phasing_dir / "summary.tsv"
        parsed = _parse_phasing_summary_tsv(summary_path)
        if not parsed:
            continue

                                                                                   
        blocks_path = phasing_dir / "blocks.tsv"
        if not blocks_path.exists():
            gz = blocks_path.with_suffix(blocks_path.suffix + ".gz")                 
            if gz.exists():
                blocks_path = gz
        n50 = _compute_n50_from_blocks(blocks_path) if blocks_path.exists() else None
        if n50 is not None:
            parsed["n50"] = round(n50, 0)

        sample_metrics[str(sid)] = {"phasing": parsed}
    return sample_metrics


                                              
                                                                      
                                                                               
def aggregate_phasing_into_run_summary(run_dir: Path, manifest: dict[str, Any]) -> None:
    metrics = collect_phasing_sample_metrics(run_dir, manifest)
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
            logger.warning("phasing_metrics: failed to parse %s: %s; not rewriting", summary_path, e)
            return
    if not isinstance(existing, dict):
        logger.warning("phasing_metrics: %s is not a JSON object; not rewriting", summary_path)
        return

    existing.setdefault("sample_metrics", {})
    for sid, m in metrics.items():
        if sid not in existing["sample_metrics"]:
            existing["sample_metrics"][sid] = {}
        existing["sample_metrics"][sid].update(m)

    summary_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
