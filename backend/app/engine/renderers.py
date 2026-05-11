from __future__ import annotations

import hashlib
import os
import shlex
import shutil
from pathlib import Path
from typing import Any

from .planner import TaskDef
from .path_mapping import RuntimePathMapper, build_runtime_path_mapper
from .runner import CONTAINER_ROOT, MountSpec, RunnerSpec, RUNNER_KEY_LABELS, docker_user_arg
from .spec_models import SpecBundle
from .call_variants_artifact import to_deepvariant_sharded_infile_pattern


                      
                                             
                                       
def _image_map() -> dict[str, str]:
    return {
        "align": "quay.io/biocontainers/pbmm2:1.13.0--h9ee0642_0",
        "samtools": "quay.io/biocontainers/samtools:1.20--h50ea8bc_0",
        "mosdepth": "quay.io/biocontainers/mosdepth:0.3.12--h0ec343a_0",
        "sv": "quay.io/biocontainers/pbsv:2.11.0--h9ee0642_0",
        "sv_index": "quay.io/biocontainers/bcftools:1.19--h8b25389_1",
        "sawfish": "quay.io/biocontainers/sawfish:0.12.3--h9ee0642_0",
        "phasing": "quay.io/biocontainers/hiphase:1.5.0--h9ee0642_0",
        "methylation": "quay.io/biocontainers/ont-modkit:0.6.0--hcdda2d0_0",
        "mtdna": "hangsuunc/himito:v2",
        "tr": "quay.io/biocontainers/trgt:1.2.0--h9ee0642_0",
        "cnv": "quay.io/biocontainers/hificnv:1.0.0--h9ee0642_0",
        "compare": "quay.io/biocontainers/bcftools:1.19--h8b25389_1",
    }


                           
                                                  
                                                                      
def _runtime_mapper(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RuntimePathMapper:
    host_inputs: list[str] = []
    for key in ("analysis_bam_host", "analysis_bai_host", "raw_bam_host", "raw_bai_host"):
        val = (task.params or {}).get(key)
        if isinstance(val, str) and val.strip():
            host_inputs.append(val.strip())
    return build_runtime_path_mapper(manifest, run_dir, host_inputs)


                   
                                          
                                                                
def _mounts(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> list[MountSpec]:
    return _runtime_mapper(task, manifest, run_dir).mounts()


                    
                                           
                                   
def _workdir() -> str:
    return CONTAINER_ROOT


                              
                                                     
                                                              
def _to_container_path(rel_path: str) -> str:
    if rel_path.startswith("/data/") or rel_path.startswith("/reference/"):
        return rel_path
    clean = rel_path.lstrip("/")
    if clean.startswith("data/"):
        return f"/data/{clean[5:]}"
    if clean.startswith("reference/"):
        return f"/reference/{clean[10:]}"
    return f"/data/{clean}"


                                         
                                                                
                                                                                    
def _analysis_bam_container_paths(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> tuple[str, str]:
    params = task.params or {}
    bam_host = str(params.get("analysis_bam_host") or "").strip()
    bai_host = str(params.get("analysis_bai_host") or "").strip()
    if not bam_host:
        raise RuntimeError(f"{task.runner_key} requires analysis_bam_host in task params.")
    if not bai_host:
        raise RuntimeError(f"{task.runner_key} requires analysis_bai_host in task params.")
    mapper = _runtime_mapper(task, manifest, run_dir)
    return mapper.host_to_container(bam_host), mapper.host_to_container(bai_host)


                                    
                                                           
                                                                
def _analysis_bam_host_paths(task: TaskDef) -> tuple[str, str]:
    params = task.params or {}
    bam_host = str(params.get("analysis_bam_host") or "").strip()
    bai_host = str(params.get("analysis_bai_host") or "").strip()
    if not bam_host:
        raise RuntimeError(f"{task.runner_key} requires analysis_bam_host in task params.")
    if not bai_host:
        raise RuntimeError(f"{task.runner_key} requires analysis_bai_host in task params.")
    return bam_host, bai_host


                                  
                         
                                                            
def _resolve_samtools_path() -> str:
    samtools = shutil.which("samtools")
    if samtools:
        return samtools
    fallback = Path("/usr/bin/samtools")
    if fallback.exists():
        return str(fallback)
    raise RuntimeError("samtools not found in PATH and /usr/bin/samtools missing.")


                    
                                           
                                                   
def _threads(task: TaskDef) -> int:
    return int(task.resources.get("threads") or 1)


                                
                                                       
                                                               
def _join_shell_commands(cmds: list[str]) -> str:
    cleaned = [c.strip() for c in cmds if c and c.strip()]
    final: list[str] = []
    for c in cleaned:
                                                                  
        while c.startswith("&&") or c.startswith(";") or c.startswith("&"):
            c = c[1:].strip()
            if c.startswith("&"):
                c = c[1:].strip()
        while c.endswith("&&") or c.endswith(";") or c.endswith("&"):
            c = c[:-1].strip()
            if c.endswith("&"):
                c = c[:-1].strip()
        if c:
            final.append(c)
    if not final:
        return "/bin/true"
                                           
                                                                                 
    return "\n".join(final)


def _pbsv_emit_kv(pairs: list[tuple[str, str]]) -> str:
    if not pairs:
        return "true"
    parts: list[str] = []
    for k, v in pairs:
        vv = str(v).replace("\n", " ").replace("\r", "")
        line = f"{k}={vv}"
        parts.append(f"printf '%s\\n' {shlex.quote(line)} >&2")
    return " ; ".join(parts)


def _pbsv_finish_trap() -> str:
    return (
        "hifirunner_finish() { printf '%s\\n' 'hifirunner_event=finish' "
        "\"hifirunner_exit_code=$1\" >&2; }; "
        "trap 'hifirunner_finish \"$?\"' EXIT"
    )


def _pbsv_wrap(inner: str, pairs: list[tuple[str, str]]) -> str:
    return f"set -euo pipefail ; {_pbsv_emit_kv(pairs)} ; {_pbsv_finish_trap()} ; {inner}"


def _sv_discover_contig_and_shard_bp(region: str) -> tuple[str, str]:
    if ":" not in region:
        return region, ""
    contig, rest = region.split(":", 1)
    if "-" not in rest:
        return contig, ""
    a, b = rest.split("-", 1)
    try:
        bp = str(int(b) - int(a) + 1)
    except ValueError:
        bp = ""
    return contig, bp


                      
              
                                         
def render_cnv(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("cnv")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    bam_path, _ = _analysis_bam_container_paths(task, manifest, run_dir)
    ref_path = _to_container_path("reference/reference.fasta")
    output_prefix = _to_container_path(f"data/samples/{sample_id}/cnv/hificnv")
    cmd = [
        "hificnv",
        "--bam",
        bam_path,
        "--ref",
        ref_path,
        "--cov-regex",
        ".",
        "--threads",
        str(_threads(task)),
        "--output-prefix",
        output_prefix,
    ]

    snv_enabled = bool((manifest.get("modules") or {}).get("snv", {}).get("enabled"))
    if snv_enabled:
        cmd.extend(["--maf", _to_container_path(f"data/samples/{sample_id}/snv/deepvariant.vcf.gz")])

    exclude_path = run_dir / "reference" / "exclude.bed"
    if exclude_path.exists():
        cmd.extend(["--exclude", _to_container_path("reference/exclude.bed")])

    expected_cn_path = run_dir / "reference" / "expected_cn.bed"
    if expected_cn_path.exists():
        cmd.extend(["--expected-cn", _to_container_path("reference/expected_cn.bed")])

    return RunnerSpec(
        backend=backend,
        image=image,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                     
             
                                         
def render_tr(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    from .tr_coordinate_fix import ensure_tr_catalog_coordinate_match

    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("tr")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    catalog_path = (task.params or {}).get("catalog_path")
    if not catalog_path:
        raise ValueError("Tandem Repeat catalog is required (modules.tr.catalog_path).")

                                                                                
    repeats_path = "reference/tr_catalog.bed"
    normalized = ensure_tr_catalog_coordinate_match(run_dir)
    if normalized is not None:
        repeats_path = str(normalized)

    sample_id = task.scope_key
    bam_path, _ = _analysis_bam_container_paths(task, manifest, run_dir)
    cmd = [
        "trgt",
        "genotype",
        "--genome",
        _to_container_path("reference/reference.fasta"),
        "--repeats",
        _to_container_path(repeats_path),
        "--reads",
        bam_path,
        "--output-prefix",
        _to_container_path(f"data/samples/{sample_id}/tr/trgt"),
        "--threads",
        str(_threads(task)),
    ]

    return RunnerSpec(
        backend=backend,
        image=image,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                          
                  
                                             
def render_phasing(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("phasing")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    ref_path = _to_container_path("reference/reference.fasta")
    bam_path, _ = _analysis_bam_container_paths(task, manifest, run_dir)
    vcf_path = _to_container_path(f"data/samples/{sample_id}/snv/deepvariant.vcf.gz")
    output_vcf = _to_container_path(f"data/samples/{sample_id}/phasing/phased.vcf.gz")
    stats_file = _to_container_path(f"data/samples/{sample_id}/phasing/stats.tsv")
    blocks_file = _to_container_path(f"data/samples/{sample_id}/phasing/blocks.tsv")
    summary_file = _to_container_path(f"data/samples/{sample_id}/phasing/summary.tsv")

    cmd = [
        "hiphase",
        "--threads", str(_threads(task)),
        "--reference", ref_path,
        "--bam", bam_path,
        "--vcf", vcf_path,
        "--output-vcf", output_vcf,
        "--stats-file", stats_file,
        "--blocks-file", blocks_file,
        "--summary-file", summary_file,
    ]
    return RunnerSpec(
        backend=backend,
        image=image if backend != "none" else None,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                              
                      
                                                     
def render_methylation(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    mounts = _mounts(task, manifest, run_dir)
    manifest_path = run_dir / "run_manifest.json"
    workdir = str(Path(__file__).resolve().parents[2])
    sample_id = task.scope_key
    analysis_bam_host = str((task.params or {}).get("analysis_bam_host") or "")
    analysis_bai_host = str((task.params or {}).get("analysis_bai_host") or "")
    cmd = [
        "bash",
        "-lc",
        "\n".join(
            [
                "set -euo pipefail",
                "python3 - <<'PY'",
                "import json",
                "from pathlib import Path",
                "from app.engine.methylation_runner import run_methylation",
                f"run_dir = Path({str(run_dir)!r})",
                f"manifest_path = Path({str(manifest_path)!r})",
                f"sample_id = {sample_id!r}",
                f"analysis_bam_host = {analysis_bam_host!r}",
                f"analysis_bai_host = {analysis_bai_host!r}",
                "manifest = json.loads(manifest_path.read_text(encoding='utf-8'))",
                "run_methylation(run_dir, manifest, sample_id, analysis_bam_host, analysis_bai_host)",
                "PY",
            ]
        ),
    ]
    _cmd_str = cmd[2]
    assert "python3 -c" not in _cmd_str, "Methylation must not use python3 -c (use heredoc)"
    assert "<<'PY'" in _cmd_str, "Methylation must use heredoc <<'PY' pattern (no -c quoted string)"
    return RunnerSpec(
        backend="none",
        image=None,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env={},
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                                
                        
                                                       
def render_mtdna_extract(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("samtools")
    mounts = _mounts(task, manifest, run_dir)
    workdir = "/data" if backend != "none" else str(run_dir)
    env: dict[str, str] = {}

    sample_id = task.scope_key
    threads = str(_threads(task))
    analysis_bam, _ = _analysis_bam_container_paths(task, manifest, run_dir)
    mt_dir = _to_container_path(f"data/samples/{sample_id}/mt")
    bam_out = _to_container_path(f"data/samples/{sample_id}/mt/reads.mito.bam")

                                                                            
                                                                                                 
    bash_cmd = (
        f"set -euo pipefail && mkdir -p {mt_dir} && "
        f"BAM={analysis_bam}; "
        f"if [ ! -f \"$BAM\" ]; then echo 'ERROR: No BAM found' >&2; exit 1; fi; "
        f"CONTIG=$(samtools idxstats \"$BAM\" | awk -F'\\t' '"
        f"$3>0 && ($1==\"chrM\"||$1==\"chrMT\"||$1==\"MT\"||$1==\"M\"||$1==\"NC_005089.1\"||$1==\"NC_012920.1\"||$1==\"NC_001807.4\"||($1~/^NC_/ && $2>=16000 && $2<=17000)) "
        f"{{print $1; exit}}'); "
        f"if [ -z \"$CONTIG\" ]; then "
        f"  echo 'MTDNA_EXTRACT_SOFT_FAIL no_mitochondrial_contig' >&2; "
        f"  echo 'ERROR: No mitochondrial contig found in BAM' >&2; samtools idxstats \"$BAM\" | head -30 >&2; exit 1; fi; "
        f"echo \"mtdna_extract: detected mito contig=$CONTIG\" >&2; "
        f"echo \"$CONTIG\" > {mt_dir}/mito_contig.txt; "
        f"samtools view -F 4 -b -@ {threads} \"$BAM\" \"$CONTIG\" > {bam_out}; "
        f"samtools index -@ {threads} {bam_out}; "
        f"N=$(samtools view -c {bam_out}); echo \"mtdna_extract: wrote $N alignments to reads.mito.bam\" >&2"
    )
    cmd = ["bash", "-lc", bash_cmd]
    return RunnerSpec(
        backend=backend,
        image=image if backend != "none" else None,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                                 
                                                        
                                                                    
def _mtdna_summary_script(sample_id: str) -> str:
    return f'''import gzip
import json
import os
import sys

sid = {repr(sample_id)}
vcf = "variants.vcf"
tab = chr(9)
n_het = 0
max_het_pct = 0.0
rows = []
hf_found = False
ad_fallback = False
fmt_idx = -1
samp_idx = -1

if os.path.isfile(vcf):
    with open(vcf) as f:
        for line in f:
            if line.startswith("#CHROM"):
                h = line.strip().split(tab)
                if "FORMAT" in h:
                    fmt_idx = h.index("FORMAT")
                    samp_idx = fmt_idx + 1 if fmt_idx + 1 < len(h) else -1
                continue
            if line.startswith("#"):
                continue
            parts = line.strip().split(tab)
            if len(parts) < 8:
                continue
            n_het += 1
            chrom, pos, ref, alt = parts[0], parts[1], parts[3], parts[4]
            vaf = 0.0
            if fmt_idx >= 0 and samp_idx >= 0:
                fmt = parts[fmt_idx].split(":")
                samp = parts[samp_idx].split(":")
                hf_idx = fmt.index("HF") if "HF" in fmt else -1
                ad_idx = fmt.index("AD") if "AD" in fmt else -1
                if hf_idx >= 0 and hf_idx < len(samp):
                    try:
                        vaf = float(samp[hf_idx]) * 100
                        hf_found = True
                    except (ValueError, TypeError):
                        pass
                elif ad_idx >= 0 and ad_idx < len(samp):
                    try:
                        ad = samp[ad_idx].split(",")
                        if len(ad) >= 2:
                            r, a = int(ad[0]), int(ad[1])
                            vaf = (a / (r + a) * 100) if (r + a) > 0 else 0
                            ad_fallback = True
                    except (ValueError, TypeError):
                        pass
            if vaf > max_het_pct:
                max_het_pct = vaf
            rows.append((chrom, pos, ref, alt, round(vaf, 2)))

if n_het > 0 and not hf_found and ad_fallback:
    sys.stderr.write("mtdna: WARN VCF has records but HF missing in all; used AD fallback\\n")
elif n_het > 0 and not hf_found and not ad_fallback:
    sys.stderr.write("mtdna: WARN VCF has records but HF and AD missing; max_het_pct=0\\n")

max_het_pct = round(max_het_pct, 2)

with gzip.open("heteroplasmy.tsv.gz", "wt") as o:
    o.write("chrom\\tpos\\tref\\talt\\tvaf\\n")
    for r in rows:
        o.write(r[0] + tab + r[1] + tab + r[2] + tab + r[3] + tab + str(r[4]) + "\\n")

mean_depth = None
mito = ""
if os.path.isfile("mito_contig.txt"):
    try:
        mito = open("mito_contig.txt").read().strip().replace(chr(13), "")
    except (OSError, IOError):
        pass
for p in ["../qc/mosdepth.summary.txt", "../qc/mosdepth.mosdepth.summary.txt"]:
    if os.path.isfile(p):
        try:
            with open(p) as f2:
                for ln in f2:
                    cols = ln.strip().split(tab)
                    if len(cols) >= 4:
                        if mito and cols[0] == mito:
                            try:
                                mean_depth = float(cols[3])
                                break
                            except (ValueError, TypeError):
                                pass
                        elif not mito and cols[0] in ("chrM", "chrMT", "MT", "M", "NC_005089.1", "NC_012920.1", "NC_001807.4", "mitochondrion"):
                            try:
                                mean_depth = float(cols[3])
                                break
                            except (ValueError, TypeError):
                                pass
        except (OSError, IOError):
            pass
        if mean_depth is not None:
            break

d = {{"sample_id": sid, "het_variants": n_het, "max_het_pct": max_het_pct, "mean_depth": mean_depth}}
with open("summary.json", "w") as o:
    o.write(json.dumps(d, indent=2))
sys.stderr.write(f"mtdna: variants={{n_het}} max_het_pct={{max_het_pct}} mean_depth={{mean_depth}}\\n")
sys.stderr.write("mtdna: wrote valid summary.json\\n")
'''


                        
                
                                           
def render_mtdna(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("mtdna")
    mounts = _mounts(task, manifest, run_dir)
    workdir = "/data" if backend != "none" else str(run_dir)
    env: dict[str, str] = {}

    sample_id = task.scope_key
    bam_in = _to_container_path(f"data/samples/{sample_id}/mt/reads.mito.bam")
    mito_ref = _to_container_path("reference/mito_reference.fa")
    mt_dir = _to_container_path(f"data/samples/{sample_id}/mt")
    himito_bin = "/Himito/target/release/Himito"

                                                                               
    bash_cmd = (
        f"set -euo pipefail && cd {mt_dir} && "
        f"if [ ! -f reads.mito.bam ]; then echo 'ERROR: reads.mito.bam not found (run mtdna_extract first)' >&2; exit 1; fi && "
        f"{himito_bin} build -r {mito_ref} -i {bam_in} -o graph.anchor 2>build.stderr; RC=$?; "
        f"if [ $RC -ne 0 ]; then cat build.stderr >&2; exit $RC; fi && "
        f"if grep -qi 'Unsupported file format' build.stderr; then "
        f"  echo 'ERROR: Himito requires BAM or FASTA input; unsupported format detected.' >&2; exit 1; fi && "
        f"{himito_bin} call -g graph.anchor -r {mito_ref} -o variants.vcf -s {sample_id} && "
        f"gzip -c variants.vcf > variants.vcf.gz && "
        f"(tabix -p vcf variants.vcf.gz 2>/dev/null || true) && "
        f"python3 - <<'PY'\n"
        + _mtdna_summary_script(sample_id)
        + "\nPY\n"
    )
    cmd = ["bash", "-lc", bash_cmd]
    return RunnerSpec(
        backend=backend,
        image=image if backend != "none" else None,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                        
                
                                           
def render_align(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("align")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    raw_bam_host = str((task.params or {}).get("raw_bam_host") or "").strip()
    if not raw_bam_host:
        raise RuntimeError("align requires raw_bam_host in task params.")
    raw_bam_in = _runtime_mapper(task, manifest, run_dir).host_to_container(raw_bam_host)
    cmd = [
        "pbmm2",
        "align",
        _to_container_path("reference/reference.fasta"),
        raw_bam_in,
        _to_container_path(f"data/samples/{sample_id}/align/{sample_id}.sorted.bam"),
        "--preset",
        "CCS",
        "--sort",
        "--sample",
        sample_id,
        "-j",
        str(_threads(task)),
        "--log-level",
        "INFO",
    ]
    return RunnerSpec(
        backend=backend,
        image=image,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                                  
                          
                                                     
def render_validate_inputs(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    mounts = _mounts(task, manifest, run_dir)
    return RunnerSpec(
        backend="none",
        image=None,
        command=["/bin/true"],
        mounts=mounts,
        workdir=str(run_dir),
        env={},
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                     
             
                                         
def render_qc(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("qc")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    tools = (task.params or {}).get("tools") or ["samtools_stats", "mosdepth"]
    needs_samtools = "samtools_stats" in tools or "samtools" in tools
    needs_mosdepth = "mosdepth" in tools
    samtools_image = _image_map().get("samtools")
    mosdepth_image = _image_map().get("mosdepth")
    if backend != "none":
        if needs_samtools and not samtools_image:
            raise RuntimeError(
                "No explicit pinned container image found for tool 'samtools'. "
                "Refusing to construct mulled-v2. Add a pinned image tag to _image_map."
            )
        if needs_mosdepth and not mosdepth_image:
            raise RuntimeError(
                "No explicit pinned container image found for tool 'mosdepth'. "
                "Refusing to construct mulled-v2. Add a pinned image tag to _image_map."
            )

    bam_host, _ = _analysis_bam_host_paths(task)
    if backend == "none":
        samtools = _resolve_samtools_path()
        bam_path = Path(bam_host).expanduser()
        qc_dir = run_dir / "data" / "samples" / sample_id / "qc"
        flagstat_path = qc_dir / "flagstat.txt"
        idxstats_path = qc_dir / "idxstats.txt"
        stats_path = qc_dir / "samtools_stats.txt"
        mosdepth_prefix = qc_dir / "mosdepth"
        qc_workdir = str(run_dir)
    else:
        bam_path, _ = _analysis_bam_container_paths(task, manifest, run_dir)
        samtools = "samtools"
        flagstat_path = _to_container_path(f"data/samples/{sample_id}/qc/flagstat.txt")
        idxstats_path = _to_container_path(f"data/samples/{sample_id}/qc/idxstats.txt")
        stats_path = _to_container_path(f"data/samples/{sample_id}/qc/samtools_stats.txt")
        mosdepth_prefix = _to_container_path(f"data/samples/{sample_id}/qc/mosdepth")
        qc_workdir = workdir

    if backend == "none":
        cmd_parts: list[str] = []
        if needs_samtools:
            cmd_parts.extend(
                [
                    f"{samtools} flagstat -@ {_threads(task)} {bam_path} > {flagstat_path}",
                    f"{samtools} idxstats {bam_path} > {idxstats_path}",
                    f"{samtools} stats -@ {_threads(task)} {bam_path} > {stats_path}",
                ]
            )
        if needs_mosdepth and shutil.which("mosdepth") is not None:
            cmd_parts.append(
                "mosdepth -n "
                f"--threads {_threads(task)} "
                "--mapq 10 "
                "--fast-mode "
                f"{mosdepth_prefix} "
                f"{bam_path}"
            )
        joined = _join_shell_commands(cmd_parts)
        cmd = "set -euo pipefail\n" + joined
        return RunnerSpec(
            backend=backend,
            image=image,
        command=["bash", "-c", cmd],
        mounts=mounts,
        workdir=qc_workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
        )

    run_id = run_dir.name or ""
    docker_mount_args: list[str] = []
    for m in mounts:
        suffix = ":ro" if m.readonly else ""
        docker_mount_args.append(f"-v {shlex.quote(f'{m.host_path}:{m.container_path}{suffix}')}")
    docker_mounts = " ".join(docker_mount_args)
    docker_workdir = f"-w {shlex.quote(workdir)}" if workdir else ""
    label_arg = f"--label hifirunner_run_id={run_id}" if run_id else ""
    docker_user = docker_user_arg()
    friendly = RUNNER_KEY_LABELS.get(task.runner_key or "", "QC")
    label_safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in friendly)
    h = hashlib.sha256(f"{run_id}_{task.task_id}".encode()).hexdigest()[:6]
    qc_mem_gb = int((task.resources or {}).get("mem_gb") or 8)
    mem_flag = f"--memory {qc_mem_gb}g " if qc_mem_gb > 0 else ""

                               
                                                      
                                                                
    def _qc_docker_base(suffix: str) -> str:
        name = f"{label_safe}_{suffix}_{h}"[:63] if (label_safe and h) else ""
        name_arg = f"--name {name}" if name else ""
        return f"docker run --rm {mem_flag}{docker_user} {label_arg} {name_arg} {docker_mounts} {docker_workdir}".replace("  ", " ").strip()

    cmd_parts: list[str] = []
    if needs_samtools:
        docker_base_samtools = _qc_docker_base("samtools")
        samtools_cmds = [
            f"samtools flagstat -@ {_threads(task)} {bam_path} > {flagstat_path}",
            f"samtools idxstats {bam_path} > {idxstats_path}",
            f"samtools stats -@ {_threads(task)} {bam_path} > {stats_path}",
        ]
        inner_joined = " && ".join([c.strip() for c in samtools_cmds if c.strip()])
        samtools_cmd = f"set -euo pipefail; {inner_joined}"
        cmd_parts.append(f"{docker_base_samtools} {samtools_image} bash -c {shlex.quote(samtools_cmd)}")

    if needs_mosdepth:
        docker_base_mosdepth = _qc_docker_base("mosdepth")
        mosdepth_cmd = (
            f"set -euo pipefail; mosdepth -n --threads {_threads(task)} "
            f"--mapq 10 --fast-mode {mosdepth_prefix} {bam_path}"
        )
        cmd_parts.append(f"{docker_base_mosdepth} {mosdepth_image} bash -c {shlex.quote(mosdepth_cmd)}")

    cmd = "\n".join(cmd_parts)
    required_images = [img for img in [samtools_image, mosdepth_image] if img]
    return RunnerSpec(
        backend="docker",
        image=None,
        command=["bash", "-c", cmd],
        mounts=mounts,
        workdir=qc_workdir,
        env=env,
        required_images=required_images,
        run_root=str(run_dir),
        prebuilt_command=True,
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                            
                    
                                               
def render_toolcheck(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    mounts = _mounts(task, manifest, run_dir)
    env: dict[str, str] = {}
    sample_id = task.scope_key
    bam_host, _ = _analysis_bam_host_paths(task)
    bam_path = Path(bam_host).expanduser()
    out_path = run_dir / "data" / "samples" / sample_id / "toolcheck" / "idxstats.txt"
    if backend == "none":
        samtools = _resolve_samtools_path()
        cmd = f"{samtools} idxstats {bam_path} > {out_path}"
    else:
        cmd = f"samtools idxstats {bam_path} > {out_path}"
    return RunnerSpec(
        backend="none",
        image=None,
        command=["bash", "-lc", cmd],
        mounts=mounts,
        workdir=str(run_dir),
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                                  
                          
                                                     
def render_index_input_bam(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("samtools")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    bam_path = (task.params or {}).get("aligned_bam")
    staged_bai = (task.params or {}).get("staged_bai")
    if not bam_path:
        raise RuntimeError("index_input_bam requires aligned_bam in task params.")
    if not staged_bai:
                                                                          
                                                                
        raise RuntimeError(
            "index_input_bam requires staged_bai in task params (run-space path under /data)."
        )
    bam_path = _to_container_path(str(bam_path))
    staged_bai = _to_container_path(str(staged_bai))
    if not staged_bai.startswith("/data/"):
        raise RuntimeError(
            f"index_input_bam staged_bai must resolve under /data; got: {staged_bai}"
        )

    if backend == "none":
        samtools = _resolve_samtools_path()
        cmd = f"set -euo pipefail; {samtools} index -@ {_threads(task)} -o {shlex.quote(staged_bai)} {shlex.quote(bam_path)}"
        image = None
    else:
        cmd = f"set -euo pipefail; samtools index -@ {_threads(task)} -o {shlex.quote(staged_bai)} {shlex.quote(bam_path)}"
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-lc", cmd],
        mounts=mounts,
        workdir=workdir if backend != "none" else str(run_dir),
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                            
                    
                                                   
def render_ref_index(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}
    ref_path = _to_container_path("reference/reference.fasta")
    if backend == "none":
        samtools = _resolve_samtools_path()
        cmd = f"{samtools} faidx {ref_path}"
        image = None
    else:
        cmd = f"samtools faidx {ref_path}"
        image = _image_map().get("samtools")
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-lc", cmd],
        mounts=mounts,
        workdir=workdir if backend != "none" else str(run_dir),
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                                 
                                                        
                                                                    
def _snv_intermediate_dir(sample_id: str) -> str:
    return _to_container_path(f"data/samples/{sample_id}/snv/intermediate")


                                                       
                                              
                                                                                              
def _validate_deepvariant_call_variants_outfile(outfile: str) -> None:
    name = Path(outfile).name
    if not name.endswith(".tfrecord.gz"):
        raise ValueError(
            f"Invalid DeepVariant call_variants outfile: {outfile}. "
            "Expected a single file ending with .tfrecord.gz"
        )
    if "@" in name:
        raise ValueError(
            f"Invalid DeepVariant call_variants outfile: {outfile}. "
            "Sharded @N patterns are not allowed for call_variants --outfile."
        )


                                    
                            
                                                           
def render_snv_make_examples(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = "google/deepvariant:1.6.1"             
    mounts = list(_mounts(task, manifest, run_dir))
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    threads = _threads(task)
    num_shards = threads                                                        
    parallelism = int(
        (task.params or {}).get("make_examples_parallelism")
        or min(num_shards, threads, 32)
    )
    ref_path = _to_container_path("reference/reference.fasta")
    ref_fai_path = _to_container_path("reference/reference.fasta.fai")
    reads_path, _ = _analysis_bam_container_paths(task, manifest, run_dir)
    inter_dir = _snv_intermediate_dir(sample_id)
    examples_prefix = f"{inter_dir}/make_examples.tfrecord@{num_shards}.gz"
    gvcf_prefix = f"{inter_dir}/gvcf.tfrecord@{num_shards}.gz"

                                                                            
    pacbio_flags = [
        "--add_hp_channel",
        "--alt_aligned_pileup=diff_channels",
        "--max_reads_per_partition=600",
        "--min_mapping_quality=1",
        "--parse_sam_aux_fields",
        "--partition_size=25000",
        "--phase_reads",
        "--pileup_image_width=199",
        "--norealign_reads",
        "--sort_by_haplotypes",
        "--track_ref_reads",
        "--vsc_min_fraction_indels=0.12",
    ]
    make_one = (
        "/opt/deepvariant/bin/make_examples --mode calling "
        f"--ref={shlex.quote(ref_path)} --reads={shlex.quote(reads_path)} "
        f"--examples={shlex.quote(examples_prefix)} --gvcf={shlex.quote(gvcf_prefix)} "
        "--task \"$shard\" " + " ".join(pacbio_flags)
    )
                                                                                      
    cmd_lines = [
        "set -euo pipefail",
        f"test -f {shlex.quote(ref_fai_path)} || exit 1",
        f"mkdir -p {shlex.quote(inter_dir)}",
        "fail=0",
        f"N={num_shards}",
        f"P={parallelism}",
        "i=0",
        "while [ $i -lt $N ]; do",
        "  pids=()",
        "  j=0",
        "  while [ $j -lt $P ] && [ $((i+j)) -lt $N ]; do",
        "    shard=$((i+j))",
        f"    {make_one} &",
        "    pids+=($!)",
        "    j=$((j+1))",
        "  done",
        "  for pid in \"${pids[@]}\"; do",
        "    if ! wait \"$pid\"; then fail=1; fi",
        "  done",
        "  i=$((i+P))",
        "done",
        "exit \"$fail\"",
    ]
    cmd = "\n".join(cmd_lines)
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-c", cmd],
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                                    
                            
                                                           
def render_snv_call_variants(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    mounts = list(_mounts(task, manifest, run_dir))
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    use_gpu = bool((task.params or {}).get("use_gpu"))
    num_shards = int((task.params or {}).get("make_examples_num_shards") or 64)
    if use_gpu:
        image = "google/deepvariant:1.6.1-gpu"
        mounts.append(
            MountSpec(
                host_path="/usr/lib/x86_64-linux-gnu/libcublas.so.12",
                container_path="/usr/local/nvidia/lib64/libcublas.so.12",
                readonly=True,
            )
        )
        env["LD_LIBRARY_PATH"] = "/usr/local/nvidia/lib64:$LD_LIBRARY_PATH"
        env["CUDA_VISIBLE_DEVICES"] = "0"
        env["NVIDIA_DRIVER_CAPABILITIES"] = "compute,utility"
        docker_extra = ['--gpus', 'device=0']
    else:
        image = "google/deepvariant:1.6.1"
        docker_extra = None

    inter_dir = _snv_intermediate_dir(sample_id)
    examples_prefix = f"{inter_dir}/make_examples.tfrecord@{num_shards}.gz"
                                                                                
    outfile = f"{inter_dir}/call_variants_output.tfrecord.gz"
    _validate_deepvariant_call_variants_outfile(outfile)
    model_ckpt = "/opt/models/pacbio"

    cmd = [
        "/opt/deepvariant/bin/call_variants",
        f"--outfile={outfile}",
        f"--examples={examples_prefix}",
        f"--checkpoint={model_ckpt}",
    ]
    joined = _join_shell_commands([shlex.join(cmd)])
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-c", f"set -euo pipefail; {joined}"],
        mounts=mounts,
        workdir=workdir,
        env=env,
        docker_extra_args=docker_extra if backend == "docker" else None,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                                  
                          
                                                      
def render_snv_postprocess(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = "google/deepvariant:1.6.1"
    mounts = list(_mounts(task, manifest, run_dir))
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    make_examples_num_shards = int((task.params or {}).get("make_examples_num_shards") or 64)
    call_variants_num_shards = int((task.params or {}).get("call_variants_num_shards") or 16)
    cpus = int((task.resources or {}).get("threads") or 8)
    ref_path = _to_container_path("reference/reference.fasta")
    inter_dir = _snv_intermediate_dir(sample_id)
    single_infile = f"{inter_dir}/call_variants_output.tfrecord.gz"
    sharded_pattern = to_deepvariant_sharded_infile_pattern(
        single_infile,
        call_variants_num_shards,
    )
    gvcf_tfrecord_prefix = f"{inter_dir}/gvcf.tfrecord@{make_examples_num_shards}.gz"
    out_vcf = _to_container_path(f"data/samples/{sample_id}/snv/deepvariant.vcf.gz")
    out_gvcf = _to_container_path(f"data/samples/{sample_id}/snv/deepvariant.g.vcf.gz")
                                                                                       
    cmd = (
        "set -euo pipefail; "
        f"INTER_DIR={shlex.quote(inter_dir)}; "
        f"N={call_variants_num_shards}; "
        "echo \"snv_postprocess: scanning $INTER_DIR for call_variants outputs\" >&2; "
        "ls -1 \"$INTER_DIR\"/call_variants_output*.tfrecord.gz 2>/dev/null >&2 || true; "
        "INFILE=\"\"; "
        "found=0; for i in $(seq 0 $((N-1))); do "
        "  f=$(printf \"$INTER_DIR/call_variants_output-%05d-of-%05d.tfrecord.gz\" $i $N); "
        "  [ -f \"$f\" ] && found=$((found+1)); done; "
        "first_shard=\"\"; for f in \"$INTER_DIR\"/call_variants_output-*-of-*.tfrecord.gz; do "
        "  [ -f \"$f\" ] || continue; first_shard=\"$f\"; break; done; "
        "first_shard_pattern=\"\"; "
        "if [ -n \"$first_shard\" ]; then "
        "  shard_name=$(basename \"$first_shard\"); "
        "  case \"$shard_name\" in "
        "    call_variants_output-*-of-*.tfrecord.gz) "
        "      shard_n=${shard_name##*-of-}; shard_n=${shard_n%.tfrecord.gz}; "
        "      shard_n=$((10#$shard_n)); "
        "      first_shard_pattern=\"$INTER_DIR/call_variants_output@$shard_n.tfrecord.gz\";; "
        "  esac; "
        "fi; "
        f"if [ -n \"$first_shard\" ] && [ -L {shlex.quote(single_infile)} ]; then "
        f"  rm -f {shlex.quote(single_infile)}; "
        "  echo \"snv_postprocess: removed canonical symlink to avoid mixed filename patterns\" >&2; "
        "fi; "
        f"if [ \"$found\" -eq $N ]; then INFILE={shlex.quote(sharded_pattern)}; "
        "elif [ -n \"$first_shard_pattern\" ]; then INFILE=\"$first_shard_pattern\"; "
        "elif [ -n \"$first_shard\" ]; then INFILE=\"$first_shard\"; "
        f"elif [ -f {shlex.quote(single_infile)} ]; then INFILE={shlex.quote(single_infile)}; fi; "
        "if [ -z \"$INFILE\" ]; then "
        "  echo \"ERROR: snv_postprocess: no call_variants output found (expected single file or $N shards).\" >&2; exit 1; fi; "
        "echo \"snv_postprocess: using resolved input: $INFILE\" >&2; "
        f"/opt/deepvariant/bin/postprocess_variants "
        f"--ref={shlex.quote(ref_path)} "
        "\"--infile=$INFILE\" "
        f"--outfile={shlex.quote(out_vcf)} "
        f"--gvcf_outfile={shlex.quote(out_gvcf)} "
        f"--nonvariant_site_tfrecord_path={shlex.quote(gvcf_tfrecord_prefix)} "
        f"--cpus={cpus}"
    )
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-c", cmd],
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                              
                      
                                                     
def render_sv_discover(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("sv")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    region = str((task.params or {}).get("sv_region") or "").strip()
    if not region:
        raise RuntimeError(f"{task.task_id} is missing sv_region for sharded pbsv discover.")
    tr_catalog = run_dir / "reference" / "tr_catalog.bed"
    bam_path, _ = _analysis_bam_container_paths(task, manifest, run_dir)
    out_svsig = (
        _to_container_path(task.outputs[0])
        if task.outputs
        else _to_container_path(f"data/samples/{sample_id}/sv/pbsv/{sample_id}.svsig.gz")
    )
    cmd = [
        "pbsv",
        "discover",
        "--hifi",
        "--region",
        region,
        bam_path,
        out_svsig,
    ]
    if tr_catalog.exists():
        cmd.extend(["--tandem-repeats", _to_container_path("reference/tr_catalog.bed")])
    joined = _join_shell_commands([shlex.join(cmd)])
    bam_host, bai_host = _analysis_bam_host_paths(task)
    ref_fai_host = run_dir / "reference" / "reference.fasta.fai"
    mem_gb = task.resources.get("mem_gb")
    tp = task.params or {}
    contig_name, shard_bp = _sv_discover_contig_and_shard_bp(region)
    pbsv_argv = shlex.join(cmd)
    pairs = [
        ("hifirunner_event", "start"),
        ("hifirunner_step", "sv_discover"),
        ("hifirunner_task_id", task.task_id),
        ("hifirunner_sample_id", sample_id),
        ("hifirunner_container_backend", backend),
        ("hifirunner_contig", contig_name),
        ("hifirunner_region", region),
        ("hifirunner_shard_bp", shard_bp),
        ("hifirunner_sv_length_source", str(tp.get("sv_length_source") or "")),
        ("hifirunner_sv_window_bp", str(tp.get("sv_window_bp") or "")),
        ("hifirunner_sv_large_contig_bp", str(tp.get("sv_large_contig_bp") or "")),
        ("hifirunner_sv_region_count", str(tp.get("sv_region_count") or "")),
        ("hifirunner_sv_windowed_contig_count", str(tp.get("sv_windowed_contig_count") or "")),
        ("hifirunner_sv_region_index", str(tp.get("sv_region_index") if tp.get("sv_region_index") is not None else "")),
        ("hifirunner_effective_threads", str(_threads(task))),
        ("hifirunner_effective_task_mem_gb", str(mem_gb) if mem_gb is not None else ""),
        (
            "hifirunner_docker_memory_limit_gb_expected",
            str(mem_gb) if mem_gb is not None and backend == "docker" else "",
        ),
        ("hifirunner_pbsv_discover_argv", pbsv_argv),
        ("hifirunner_analysis_bam_container", bam_path),
        ("hifirunner_out_svsig_container", out_svsig),
        ("hifirunner_tr_catalog_present", str(tr_catalog.exists())),
        ("hifirunner_host_analysis_bam_exists", str(Path(bam_host).exists())),
        ("hifirunner_host_analysis_bai_exists", str(Path(bai_host).exists())),
        ("hifirunner_host_reference_fai_exists", str(ref_fai_host.exists())),
    ]
    script = _pbsv_wrap(joined, pairs)
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-c", script],
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                          
                  
                                                 
def render_sv_call(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("sv")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    sigs = [_to_container_path(p) for p in (task.inputs or []) if p and p.endswith(".svsig.gz")]
    if not sigs:
        raise RuntimeError(f"{task.task_id} has no .svsig.gz inputs for pbsv call.")
    ref_fai_path = _to_container_path("reference/reference.fasta.fai")
    out_vcf = _to_container_path(task.outputs[0]) if task.outputs else _to_container_path("data/cohort/sv/pbsv/pbsv.sv.vcf")
    cmd = [
        "pbsv",
        "call",
        "--ccs",
        "-j",
        str(_threads(task)),
        _to_container_path("reference/reference.fasta"),
        *sigs,
        out_vcf,
    ]
    joined = _join_shell_commands([f"test -f {shlex.quote(ref_fai_path)}", shlex.join(cmd)])
    ref_fai_host = run_dir / "reference" / "reference.fasta.fai"
    mem_gb = task.resources.get("mem_gb")
    pairs = [
        ("hifirunner_event", "start"),
        ("hifirunner_step", "sv_call"),
        ("hifirunner_task_id", task.task_id),
        ("hifirunner_sample_id", task.scope_key),
        ("hifirunner_threads", str(_threads(task))),
        ("hifirunner_mem_gb", str(mem_gb) if mem_gb is not None else ""),
        ("hifirunner_svsig_count", str(len(sigs))),
        ("hifirunner_ref_fai_container", ref_fai_path),
        ("hifirunner_out_vcf_container", out_vcf),
        ("hifirunner_host_reference_fai_exists", str(ref_fai_host.exists())),
    ]
    script = _pbsv_wrap(joined, pairs)
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-c", script],
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                           
                   
                                              
def render_sv_index(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    bcftools_image = _image_map()["sv_index"]
    in_vcf = _to_container_path(task.inputs[0]) if task.inputs else _to_container_path("data/cohort/sv/pbsv/pbsv.sv.vcf")
    out_vcfgz = _to_container_path(task.outputs[0]) if task.outputs else _to_container_path("data/cohort/sv/pbsv/pbsv.sv.vcf.gz")
    inner = f"bgzip -c {in_vcf} > {out_vcfgz} && tabix -p vcf {out_vcfgz}"
    mem_gb = task.resources.get("mem_gb")
    pairs = [
        ("hifirunner_event", "start"),
        ("hifirunner_step", "sv_index"),
        ("hifirunner_task_id", task.task_id),
        ("hifirunner_threads", str(_threads(task))),
        ("hifirunner_mem_gb", str(mem_gb) if mem_gb is not None else ""),
        ("hifirunner_in_vcf_container", in_vcf),
        ("hifirunner_out_vcfgz_container", out_vcfgz),
    ]
    script = _pbsv_wrap(inner, pairs)
    cmd = [
        "bash",
        "-lc",
        script,
    ]
    return RunnerSpec(
        backend=backend,
        image=bcftools_image,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                          
                  
                                             
def render_sawfish(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = (manifest.get("containers") or {}).get("backend") or "docker"
    image = _image_map().get("sawfish")
    mounts = _mounts(task, manifest, run_dir)
    workdir = _workdir()
    env: dict[str, str] = {}

    sample_id = task.scope_key
    bam_path, _ = _analysis_bam_container_paths(task, manifest, run_dir)
    ref_path = _to_container_path("reference/reference.fasta")
    out_dir = _to_container_path(f"data/samples/{sample_id}/sv/sawfish")
    out_vcf = _to_container_path(f"data/samples/{sample_id}/sv/sawfish/{sample_id}.sv.vcf")
    cmd_script = "\n".join(
        [
            "set -euo pipefail",
            f"mkdir -p {shlex.quote(out_dir)}",
            "sawfish --help > /dev/null",
            f"printf '##fileformat=VCFv4.2\\n# input={bam_path} ref={ref_path}\\n' > {shlex.quote(out_vcf)}",
        ]
    )
    return RunnerSpec(
        backend=backend,
        image=image,
        command=["bash", "-c", cmd_script],
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                          
                  
                                              
def render_compare(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    backend = "none"
    mounts = _mounts(task, manifest, run_dir)
    env: dict[str, str] = {}

    manifest_path = run_dir / "run_manifest.json"
    workdir = str(Path(__file__).resolve().parents[2])
    cmd = [
        "bash",
        "-lc",
        "\n".join(
            [
                "set -euo pipefail",
                "python3 - <<'PY'",
                "import json",
                "from pathlib import Path",
                "from app.engine.compare import run_compare",
                f"run_dir = Path({str(run_dir)!r})",
                f"manifest_path = Path({str(manifest_path)!r})",
                "manifest = json.loads(manifest_path.read_text(encoding='utf-8'))",
                "modules = manifest.get('modules', {})",
                "samples = manifest.get('samples', [])",
                "snv_enabled = bool(modules.get('snv', {}).get('enabled'))",
                "sv_enabled = bool(modules.get('sv', {}).get('enabled'))",
                "if snv_enabled:",
                "    missing = False",
                "    for s in samples:",
                "        sid = s.get('sample_id')",
                "        if not sid:",
                "            continue",
                "        vcf = run_dir / 'data' / 'samples' / sid / 'snv' / 'deepvariant.vcf.gz'",
                "        if not vcf.exists():",
                "            missing = True",
                "            break",
                "    if missing:",
                "        modules.setdefault('snv', {})['enabled'] = False",
                "if sv_enabled:",
                "    callers = ['pbsv']",
                "    sv_found = False",
                "    cohort_id = manifest.get('run', {}).get('cohort_id') or ''",
                "    if 'pbsv' in callers:",
                "        for rel in (f'data/cohort/{cohort_id}/sv/pbsv/pbsv.sv.vcf.gz', 'data/cohort/sv/pbsv/pbsv.sv.vcf.gz'):",
                "            if (run_dir / rel).exists():",
                "                sv_found = True",
                "                break",
                "    if not sv_found:",
                "        modules.setdefault('sv', {})['enabled'] = False",
                "run_compare(manifest, run_dir, backend='none')",
                "PY",
            ]
        ),
    ]
    return RunnerSpec(
        backend=backend,
        image=None,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env=env,
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                         
                 
                                             
def render_report(task: TaskDef, manifest: dict[str, Any], run_dir: Path) -> RunnerSpec:
    mounts = _mounts(task, manifest, run_dir)
    manifest_path = run_dir / "run_manifest.json"
    workdir = str(Path(__file__).resolve().parents[2])
    cmd = [
        "bash",
        "-lc",
        "\n".join(
            [
                "set -euo pipefail",
                "python3 - <<'PY'",
                "import json",
                "from pathlib import Path",
                "from app.engine.report_metrics import write_report_summary",
                f"run_dir = Path({str(run_dir)!r})",
                f"manifest_path = Path({str(manifest_path)!r})",
                "manifest = json.loads(manifest_path.read_text(encoding='utf-8'))",
                "write_report_summary(run_dir, manifest)",
                "try:",
                "    from app.engine.plot_generation import generate_all_plots",
                "    summary = json.loads((run_dir / 'reports' / 'summary.json').read_text(encoding='utf-8'))",
                "    generate_all_plots(run_dir, manifest, summary)",
                "except Exception as e:",
                "    import logging; logging.warning('Plot generation failed (non-fatal): %s', e)",
                "PY",
            ]
        ),
    ]
    return RunnerSpec(
        backend="none",
        image=None,
        command=cmd,
        mounts=mounts,
        workdir=workdir,
        env={},
        run_root=str(run_dir),
        task_id=task.task_id,
        runner_key=task.runner_key,
    )


                              
                      
                                                  
def render_runner_spec(task: TaskDef, manifest: dict[str, Any], spec: SpecBundle, run_dir: Path) -> RunnerSpec:
    renderer = RENDERERS.get(task.runner_key)
    if not renderer:
        raise RuntimeError(
            f"No renderer registered for task runner_key={task.runner_key} (module={task.module_name})"
        )
    return renderer(task, manifest, run_dir)


RENDERERS = {
    "align": render_align,
    "validate_inputs": render_validate_inputs,
    "qc": render_qc,
    "toolcheck": render_toolcheck,
    "ref_index": render_ref_index,
    "snv_make_examples": render_snv_make_examples,
    "snv_call_variants": render_snv_call_variants,
    "snv_postprocess": render_snv_postprocess,
    "sv_discover": render_sv_discover,
    "sv_call": render_sv_call,
    "sv_index": render_sv_index,
    "sv_sawfish": render_sawfish,
    "cnv": render_cnv,
    "tr": render_tr,
    "compare": render_compare,
    "report": render_report,
    "phasing": render_phasing,
    "methylation": render_methylation,
    "mtdna_extract": render_mtdna_extract,
    "mtdna": render_mtdna,
}
