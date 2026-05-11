from __future__ import annotations

import os
import json
import re
import shlex
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from .path_mapping import build_runtime_path_mapper
from .runner import RunnerSpec, run_runner_spec


                      
                                             
                                        
def _image_map() -> dict[str, str]:
    return {
        "methylation": "quay.io/biocontainers/ont-modkit:0.6.0--hcdda2d0_0",
    }


                                    
                           
                                                       
def _parse_mm_value_to_codes(mm_val: str) -> list[str]:
    codes: list[str] = []
    for segment in mm_val.split(";"):
        segment = segment.strip()
        if not segment:
            continue
        code = segment.split(",")[0].strip()
        if code and code[0:1] in "ACGTN":
            codes.append(code)
    return codes


                                    
                                                           
                                                                                       
def _discover_mm_codes_pysam(bam_path: Path, max_reads: int) -> tuple[int, list[tuple[int, str]]]:
    import pysam                       

    tag_count = 0
    code_counts: Counter[str] = Counter()
    with pysam.AlignmentFile(str(bam_path), "rb") as bam:
        for i, read in enumerate(bam):
            if i >= max_reads:
                break
            has_mm_ml = read.has_tag("ML") or read.has_tag("MM")
            if not has_mm_ml:
                continue
            tag_count += 1
            if read.has_tag("MM"):
                mm_val = read.get_tag("MM")
                if isinstance(mm_val, bytes):
                    mm_val = mm_val.decode("utf-8", errors="replace")
                for code in _parse_mm_value_to_codes(str(mm_val)):
                    code_counts[code] += 1
    sorted_codes = sorted(
        [(c, code) for code, c in code_counts.items()],
        key=lambda x: (-x[0], x[1]),
    )
    return tag_count, sorted_codes


                                          
                                 
                                                              
def _parse_mm_codes_from_sam_lines(sam_lines: list[str]) -> tuple[int, list[tuple[int, str]]]:
    tag_count = 0
    code_counts: Counter[str] = Counter()
    for line in sam_lines:
        if not line.strip():
            continue
        parts = line.split("\t")
        has_mm_ml = False
        for i in range(11, len(parts)):
            f = parts[i]
            if f.startswith("MM:Z:"):
                has_mm_ml = True
                val = f[5:]
                for code in _parse_mm_value_to_codes(val):
                    code_counts[code] += 1
                break
            if f.startswith("ML:B:"):
                has_mm_ml = True
                break
        if has_mm_ml:
            tag_count += 1
    sorted_codes = sorted(
        [(c, code) for code, c in code_counts.items()],
        key=lambda x: (-x[0], x[1]),
    )
    return tag_count, sorted_codes


                              
                     
                                                                          
def _run_tag_discovery(run_dir: Path, sample_id: str, analysis_bam_host: str) -> tuple[int, Path, list[str]]:
    data_root = run_dir / "data"
    methyl_dir = data_root / "samples" / sample_id / "methyl"
    methyl_dir.mkdir(parents=True, exist_ok=True)
    discovered_path = methyl_dir / "discovered_mod_groups.tsv"

    bam_host = Path(analysis_bam_host).expanduser()
    if not bam_host.exists():
        raise RuntimeError(f"Methylation: analysis BAM not found at {bam_host}")

    max_reads = 50000
    try:
        tag_count, code_list = _discover_mm_codes_pysam(bam_host, max_reads)
    except Exception:
        samtools = shutil.which("samtools") or "samtools"
        cmd = f"{samtools} view {shlex.quote(str(bam_host))} | head -n {max_reads}"
        proc = subprocess.run(
            ["bash", "-c", cmd],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(data_root),
        )
        sam_text = (proc.stdout or "").strip()
        sam_lines = sam_text.splitlines() if sam_text else []
        tag_count, code_list = _parse_mm_codes_from_sam_lines(sam_lines)

    (methyl_dir / "tag_count.txt").write_text(str(tag_count) + "\n", encoding="utf-8")
    discovered_path.write_text(
        "\n".join(f"{c}\t{code}" for c, code in code_list) + ("\n" if code_list else ""),
        encoding="utf-8",
    )
    codes = [code for _, code in code_list]
    return tag_count, discovered_path, codes


                                      
                                                             
                                                                           
def _discovered_codes_from_tsv(discovered_path: Path) -> list[str]:
    codes: list[str] = []
    if not discovered_path.exists():
        return codes
    for line in discovered_path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t")
        code = (parts[1] if len(parts) >= 2 else parts[0]).strip()
        if code and re.match(r"^[ACGTN][:+\-.a-zA-Z0-9?]+$", code):
            codes.append(code)
    return codes


                              
                     
def _run_modkit_pileup(
    manifest: dict[str, Any],
    run_dir: Path,
    sample_id: str,
    mod_arg: str | None,
    out_bed: Path,
    log_path: Path,
    backend: str,
    threads: int,
    extra_args: list[str],
    stderr_path: Path | None = None,
    modified_bases_log_path: Path | None = None,
    analysis_bam_host: str | None = None,
    memory_limit_gb: int | None = None,
) -> tuple[int, int]:
    data_root = run_dir / "data"
    methyl_dir = data_root / "samples" / sample_id / "methyl"
    if not analysis_bam_host:
        raise RuntimeError("Methylation: analysis_bam_host is required.")
    bam_host = Path(analysis_bam_host).expanduser()
    ref_host = run_dir / "reference" / "reference.fasta"

    mapper = build_runtime_path_mapper(manifest, run_dir, [str(bam_host)])
    bam_in = str(bam_host) if backend == "none" else mapper.host_to_container(str(bam_host))
    out_in = str(out_bed) if backend == "none" else f"/data/samples/{sample_id}/methyl/{out_bed.name}"
    ref_in = str(ref_host) if backend == "none" else "/reference/reference.fasta"
    log_in = str(log_path) if backend == "none" else f"/data/samples/{sample_id}/methyl/{log_path.name}"

    cmd = [
        "modkit",
        "pileup",
        bam_in,
        out_in,
        "--reference",
        ref_in,
        "--threads",
        str(threads),
        "--log-filepath",
        log_in,
    ]
    if mod_arg is not None:
        cmd.extend(["--modified-bases", mod_arg])
    cmd += extra_args

    if modified_bases_log_path is not None:
        modified_bases_log_path.parent.mkdir(parents=True, exist_ok=True)
        with modified_bases_log_path.open("a", encoding="utf-8") as f:
            f.write(f"--modified-bases {repr(mod_arg)}\n")

    if backend == "none":
        if stderr_path is not None:
            stderr_path.parent.mkdir(parents=True, exist_ok=True)
            with open(stderr_path, "w", encoding="utf-8") as stderr_file:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    cwd=str(data_root),
                )
                stderr_file.write(proc.stderr or "")
        else:
            proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(data_root))
        rows = _count_bed_rows(out_bed)
        return proc.returncode, rows
    else:
        spec = RunnerSpec(
            backend="docker",
            image=_image_map()["methylation"],
            command=cmd,
            mounts=mapper.mounts(),
            workdir="/data",
            env={},
            run_root=str(run_dir),
            task_id=f"methylation_modkit__{sample_id}",
            runner_key="methylation",
            memory_limit_gb=memory_limit_gb,
        )
        stdout_p = run_dir / "logs" / "tasks" / f"methylation_{sample_id}_modkit.stdout.log"
        stderr_p = stderr_path if stderr_path is not None else (
            run_dir / "logs" / "tasks" / f"methylation_{sample_id}_modkit.stderr.log"
        )
        stderr_p.parent.mkdir(parents=True, exist_ok=True)
        rc = run_runner_spec(spec, stdout_p, stderr_p)
        rows = _count_bed_rows(out_bed)
        return rc, rows


                                   
                          
def _write_cpg_filtered_bed(
    unfiltered_bed: Path,
    out_bed: Path,
    cpg_sites: dict[str, set[int]],
) -> int:
    out_bed.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with out_bed.open("w", encoding="utf-8") as w:
        w.write("track name=methylation\n")
        if not unfiltered_bed.exists():
            return 0
        with unfiltered_bed.open("r", encoding="utf-8", errors="ignore") as r:
            for line in r:
                if not line.strip() or line.startswith("#"):
                    continue
                p = line.split("\t")
                if len(p) < 11:
                    continue
                try:
                    chrom = p[0]
                    start = int(p[1])
                    pct = float(p[10])
                except (ValueError, IndexError):
                    continue
                if not (0 <= pct <= 100):
                    continue
                if chrom not in cpg_sites or start not in cpg_sites[chrom]:
                    continue
                w.write(line if line.endswith("\n") else line + "\n")
                n += 1
    return n


                           
                                                  
                                                    
def _count_bed_rows(path: Path) -> int:
    if not path.exists():
        return 0
    n = 0
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                n += 1
    return n


                                         
                                   
                                                                  
def _get_cpg_sites_from_reference(ref_fasta: Path) -> dict[str, set[int]]:
    cpg: dict[str, set[int]] = {}
    if not ref_fasta.exists():
        return cpg
    seq: list[str] = []
    chrom = ""
    with ref_fasta.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.rstrip("\n\r")
            if line.startswith(">"):
                if chrom and seq:
                    s = "".join(seq).upper()
                    cpg[chrom] = set()
                    for i in range(len(s) - 1):
                        if s[i] == "C" and s[i + 1] == "G":
                            cpg[chrom].add(i)
                chrom = line[1:].split()[0]
                seq = []
            else:
                seq.append(line)
        if chrom and seq:
            s = "".join(seq).upper()
            cpg[chrom] = set()
            for i in range(len(s) - 1):
                if s[i] == "C" and s[i + 1] == "G":
                    cpg[chrom].add(i)
    return cpg


                                         
                                
def _compute_cpg_metrics_from_bed(
    bed_path: Path, cpg_sites: dict[str, set[int]]
) -> dict[str, Any] | None:
    if not bed_path.exists() or not cpg_sites:
        return None
    scores: list[float] = []
    with bed_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split("\t")
            if len(p) < 11:
                continue
            try:
                chrom = p[0]
                start = int(p[1])
                pct = float(p[10])
            except (ValueError, IndexError):
                continue
            if chrom not in cpg_sites or start not in cpg_sites[chrom]:
                continue
            if 0 <= pct <= 100:
                scores.append(pct)
    if not scores:
        return None
    return {
        "cpg_methylation_pct": round(sum(scores) / len(scores), 2),
        "cpg_sites_m": round(len(scores) / 1_000_000, 4),
    }


                           
                   
def run_methylation(
    run_dir: Path,
    manifest: dict[str, Any],
    sample_id: str,
    analysis_bam_host: str,
    analysis_bai_host: str,
) -> None:
    run_dir = Path(run_dir).expanduser()
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    data_root = run_dir / "data"
    methyl_dir = data_root / "samples" / sample_id / "methyl"
    methyl_dir.mkdir(parents=True, exist_ok=True)
    logs_tasks = run_dir / "logs" / "tasks"

    params = (manifest.get("modules") or {}).get("methylation") or {}
    extra = params.get("extra_args") or []
    if isinstance(extra, str):
        extra = [x.strip() for x in extra.split() if x.strip()]
    else:
        extra = [str(x) for x in extra if x]
    adv = (params.get("advanced_flags") or "").strip()
    if adv:
        extra = extra + [x for x in adv.split() if x]
    threads = int(params.get("threads") or 16)
    methylation_mem_gb = int(params.get("mem_gb") or 16)

                                                                                 
    _ = analysis_bai_host                                                     
    tag_count, discovered_path, codes = _run_tag_discovery(run_dir, sample_id, analysis_bam_host)
    out_bed = methyl_dir / f"{sample_id}_methylation.bed"
    gm_path = methyl_dir / "global_metrics.json"
    status_path = methyl_dir / "methylation_run_status.json"
    ref_fasta = run_dir / "reference" / "reference.fasta"
    cpg_sites = _get_cpg_sites_from_reference(ref_fasta)
    modified_bases_log = methyl_dir / "modkit_modified_bases.log"
    if modified_bases_log.exists():
        modified_bases_log.write_text("", encoding="utf-8")

    if tag_count == 0:
        out_bed.write_text("track name=methylation\n", encoding="utf-8")
        gm_path.write_text(
            json.dumps(
                {
                    "cpg_methylation_pct": None,
                    "cpg_sites_m": None,
                    "cpg_5mc_absent": None,
                    "channels": [],
                    "failure_reason": "no_mm_ml_tags",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        status_path.write_text(
            json.dumps({"discovered_codes": [], "mods": []}, indent=2) + "\n",
            encoding="utf-8",
        )
        return

                                                                             
    unfiltered_bed = methyl_dir / f".{sample_id}.unfiltered.tmp.bedmethyl"
    unfiltered_log = methyl_dir / "modkit_unfiltered.log"
    unfiltered_stderr = logs_tasks / f"methylation_{sample_id}_modkit_unfiltered_probe.stderr.log"
    ec_probe = 1
    unfiltered_rows = 0
    cpg_rows = 0
    warning_message: str | None = None
    try:
        ec_probe, unfiltered_rows = _run_modkit_pileup(
            manifest,
            run_dir,
            sample_id,
            None,
            unfiltered_bed,
            unfiltered_log,
            backend,
            threads,
            extra,
            stderr_path=unfiltered_stderr,
            modified_bases_log_path=modified_bases_log,
            analysis_bam_host=analysis_bam_host,
            memory_limit_gb=methylation_mem_gb if backend == "docker" else None,
        )

        if unfiltered_rows == 0:
            warning_message = (
                f"Methylation warning: MM/ML tags present (tag_count={tag_count}) but unfiltered probe pileup produced 0 rows. "
                f"Check {unfiltered_stderr} and modkit logs in {methyl_dir}."
            )

                                                    
        cpg_rows = _write_cpg_filtered_bed(unfiltered_bed, out_bed, cpg_sites)
    finally:
                                                           
        try:
            if unfiltered_bed.exists():
                os.remove(unfiltered_bed)
        except OSError:
            pass

    status_list: list[dict[str, Any]] = [
        {
            "mod": "(unfiltered_transient)",
            "unfiltered_rows": unfiltered_rows,
            "cpg_rows": cpg_rows,
            "exit_code": ec_probe,
            "warning": warning_message,
            "modkit_log_path": str(unfiltered_log),
            "stderr_log_path": str(unfiltered_stderr),
            "final_output_bed": str(out_bed),
        }
    ]

    status_path.write_text(
        json.dumps(
            {
                "discovery_source": str(discovered_path),
                "discovered_codes": codes,
                "mods": status_list,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    total_rows = cpg_rows
    gm_data: dict[str, Any] = {
        "cpg_methylation_pct": None,
        "cpg_sites_m": None,
        "cpg_5mc_absent": None,
        "channels": [{"mod": s["mod"], "rows": s["cpg_rows"]} for s in status_list],
        "failure_reason": None,
    }

    if total_rows > 0 and cpg_sites:
                                                     
        cpg_metrics = _compute_cpg_metrics_from_bed(out_bed, cpg_sites)
        if cpg_metrics:
            gm_data["cpg_methylation_pct"] = cpg_metrics["cpg_methylation_pct"]
            gm_data["cpg_sites_m"] = cpg_metrics["cpg_sites_m"]
            gm_data["cpg_5mc_absent"] = False
    else:
        if tag_count > 0 and total_rows > 0:
            gm_data["cpg_5mc_absent"] = True

    if total_rows == 0 and tag_count > 0:
        gm_data["failure_reason"] = "no_cpg_rows"
        if warning_message:
            gm_data["warning"] = warning_message

    gm_path.write_text(json.dumps(gm_data, indent=2) + "\n", encoding="utf-8")
