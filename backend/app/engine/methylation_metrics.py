from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


                                  
                         
                                                       
def _parse_methylation_bed(path: Path) -> dict[str, Any] | None:
    if not path.exists() or not path.is_file():
        return None
    if path.stat().st_size == 0:
        return None

    scores: list[float] = []
    try:
        opener = gzip.open if path.suffix == ".gz" or path.name.endswith(".bed.gz") else open
        with opener(path, "rt", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) < 4:
                    continue
                try:
                                                                          
                    if len(parts) >= 11:
                        pct = float(parts[10])
                    else:
                        pct = float(parts[3])                           
                    if 0 <= pct <= 100:
                        scores.append(pct)
                except (ValueError, IndexError):
                    continue
    except Exception:
        return None

    if not scores:
        return None

    mean_pct = sum(scores) / len(scores)
    sites_m = len(scores) / 1_000_000

    return {
        "cpg_methylation_pct": round(mean_pct, 2),
        "cpg_sites_m": round(sites_m, 4),
    }


                                         
                                
def _parse_methylation_sample_dir(
    methyl_dir: Path, sample_id: str, tags_expected: bool
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "cpg_methylation_pct": None,
        "cpg_sites_m": None,
        "cpg_5mc_absent": None,
        "failure_reason": None,
    }

                          
                                                 
                                                   
    def _try_parse(p: Path) -> dict[str, Any] | None:
        if p.exists():
            return _parse_methylation_bed(p)
        return None

    primary = methyl_dir / f"{sample_id}_methylation.bed"
    five_mc = methyl_dir / "5mC.bedmethyl"
    parsed = _try_parse(primary)
    if parsed is None:
        parsed = _try_parse(five_mc)
    if parsed is None:
        for p in methyl_dir.glob("*_methylation.bed"):
            parsed = _try_parse(p)
            if parsed is not None:
                break
    if parsed is None:
        for p in methyl_dir.glob("mod_*.bedmethyl"):
            parsed = _try_parse(p)
            if parsed is not None:
                break
    if parsed is None:
        for p in (
            methyl_dir / "methylation.combined.bed.gz",
            methyl_dir / "methylation.combined.bed",
            methyl_dir / "cpg_sites.bed.gz",
        ):
            parsed = _try_parse(p)
            if parsed is not None:
                break
    if parsed is None:
        gm_path = methyl_dir / "global_metrics.json"
        if gm_path.exists():
            try:
                data = json.loads(gm_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    g5 = data.get("cpg_methylation_pct")
                    cpg = data.get("cpg_sites_m")
                    failure = data.get("failure_reason")
                    cpg_absent = data.get("cpg_5mc_absent")
                    if g5 is not None and cpg is not None:
                        parsed = {"cpg_methylation_pct": float(g5), "cpg_sites_m": float(cpg)}
                    if cpg_absent is not None:
                        result["cpg_5mc_absent"] = bool(cpg_absent)
                    if failure is not None and parsed is None:
                        result["cpg_methylation_pct"] = None
                        result["cpg_sites_m"] = None
                        result["failure_reason"] = str(failure)
                        return result
            except Exception:
                pass

    if parsed is not None:
        result["cpg_methylation_pct"] = parsed["cpg_methylation_pct"]
        result["cpg_sites_m"] = parsed["cpg_sites_m"]
        result.pop("failure_reason", None)
    elif tags_expected:
        primary_bed = methyl_dir / f"{sample_id}_methylation.bed"
        any_bed = primary_bed.exists() or any(methyl_dir.glob("*_methylation.bed"))
        result["failure_reason"] = (
            "empty_output" if any_bed else "no_methylation_artifact"
        )
    else:
        result["failure_reason"] = "no_tags_detected"

    return result


                                              
                                      
                                                                      
def collect_methylation_sample_metrics(run_dir: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    methylation_enabled = bool((manifest.get("modules") or {}).get("methylation", {}).get("enabled"))
    if not methylation_enabled:
        return {}
    samples = manifest.get("samples", [])
    if not samples:
        return {}

    sample_metrics: dict[str, dict[str, Any]] = {}
    for s in samples:
        sid = s.get("sample_id") or s.get("bam_path") or "unknown"
        if not sid or sid == "unknown":
            continue
        tags_expected = bool((s.get("tags") or {}).get("MM_ML_present"))
        methyl_dir = run_dir / "data" / "samples" / sid / "methyl"
        parsed = _parse_methylation_sample_dir(methyl_dir, sid, tags_expected)
        sample_metrics[str(sid)] = {"methylation": parsed}
    return sample_metrics


                                    
                                                            
def audit_methylation_output(
    run_dir: Path, manifest: dict[str, Any]
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    methylation_enabled = bool((manifest.get("modules") or {}).get("methylation", {}).get("enabled"))
    if not methylation_enabled:
        return findings
    for s in manifest.get("samples", []):
        sid = s.get("sample_id") or "unknown"
        if not sid or sid == "unknown":
            continue
        tags_expected = bool((s.get("tags") or {}).get("MM_ML_present"))
        if not tags_expected:
            continue
        methyl_dir = run_dir / "data" / "samples" / sid / "methyl"
        bed_path = methyl_dir / f"{sid}_methylation.bed"
        if not bed_path.exists():
            findings.append({
                "sample_id": sid, "ok": False,
                "message": "tags_expected but methylation BED missing",
            })
            continue
        try:
            n = sum(1 for line in bed_path.read_text().splitlines() if line.strip() and not line.startswith("#"))
        except Exception:
            n = 0
        if n == 0:
            findings.append({
                "sample_id": sid, "ok": False,
                "message": "tags_expected but BED has 0 data rows",
            })
        else:
            findings.append({"sample_id": sid, "ok": True, "message": f"BED has {n} rows"})
    return findings


                                                  
                                                                          
                                                                                
def aggregate_methylation_into_run_summary(run_dir: Path, manifest: dict[str, Any]) -> None:
    metrics = collect_methylation_sample_metrics(run_dir, manifest)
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
            logger.warning("methylation_metrics: failed to parse %s: %s; not rewriting", summary_path, e)
            return
    if not isinstance(existing, dict):
        logger.warning("methylation_metrics: %s is not a JSON object; not rewriting", summary_path)
        return

    existing.setdefault("sample_metrics", {})
    for sid, m in metrics.items():
        if sid not in existing["sample_metrics"]:
            existing["sample_metrics"][sid] = {}
        existing["sample_metrics"][sid].update(m)

    summary_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
