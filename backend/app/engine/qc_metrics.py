from __future__ import annotations

import json
from pathlib import Path
from typing import Any


                                 
                        
                                                            
def _parse_samtools_stats(stats_path: Path) -> dict[str, Any]:
    mapped = None
    total = None
    for line in stats_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.startswith("SN"):
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        key = parts[1].strip().rstrip(":")
        val = parts[2].strip()
        if key == "reads mapped":
            try:
                mapped = int(val)
            except ValueError:
                pass
        if key == "raw total sequences":
            try:
                total = int(val)
            except ValueError:
                pass
    mapped_pct = None
    if mapped is not None and total:
        mapped_pct = mapped / total
    return {"mapped_pct": mapped_pct}


                                   
                          
                                                                          
def _parse_mosdepth_summary(summary_path: Path) -> dict[str, Any]:
    mean_depth = None
    for line in summary_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if parts[0] != "total":
            continue
        if len(parts) >= 4:
            try:
                mean_depth = float(parts[3])
            except ValueError:
                pass
    return {"mean_depth": mean_depth}


                                  
                                                         
                                                                   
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


                                       
                              
                                                                 
def _parse_mosdepth_global_dist(dist_path: Path) -> dict[str, Any]:
    pct_20x = None
    for line in dist_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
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
            pct_20x = frac
            break
    return {"pct_20x": pct_20x}


                           
                   
                                                     
def write_qc_sanity(run_dir: Path, sample_id: str, thresholds: dict[str, Any] | None) -> None:
    qc_dir = run_dir / "data" / "samples" / sample_id / "qc"
    stats_path = qc_dir / "samtools_stats.txt"
    summary_path = _mosdepth_summary_path(qc_dir)
    dist_path = _mosdepth_dist_path(qc_dir)

    data: dict[str, Any] = {
        "sample_id": sample_id,
        "metrics": {},
        "thresholds": thresholds or {},
        "passes": None,
    }

    if stats_path.exists():
        data["metrics"].update(_parse_samtools_stats(stats_path))
    if summary_path and summary_path.exists():
        data["metrics"].update(_parse_mosdepth_summary(summary_path))
    if dist_path and dist_path.exists():
        data["metrics"].update(_parse_mosdepth_global_dist(dist_path))

    passes = True
    if thresholds:
        mean_min = thresholds.get("mean_depth_min")
        pct20_min = thresholds.get("pct_20x_min")
        mean_depth = data["metrics"].get("mean_depth")
        pct_20x = data["metrics"].get("pct_20x")
        if mean_min is not None and mean_depth is not None and mean_depth < mean_min:
            passes = False
        if pct20_min is not None and pct_20x is not None and pct_20x < pct20_min:
            passes = False
    data["passes"] = passes if thresholds else None

    out_path = qc_dir / "qc_sanity.json"
    out_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
