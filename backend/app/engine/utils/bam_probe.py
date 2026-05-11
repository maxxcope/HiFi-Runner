from __future__ import annotations

import hashlib
import shlex
import shutil
import subprocess
from pathlib import Path


                
                                       
                                        
# Run an external command and return stdout, raising on failure.
def _run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{res.stderr.strip()}")
    return res.stdout


                              
                                                      
                             
# Check whether samtools is available on PATH.
def samtools_available() -> bool:
    return shutil.which("samtools") is not None


                                  
                          
                                          
# Compute a stable BAM-header signature from @SQ name/length pairs.
def compute_bam_header_sig(bam_path: Path) -> str:
    header = _run(["samtools", "view", "-H", str(bam_path)])
    sq_lines: list[str] = []
    for line in header.splitlines():
        if not line.startswith("@SQ"):
            continue
        parts = line.split("\t")
        sn = None
        ln = None
        for part in parts:
            if part.startswith("SN:"):
                sn = part[3:]
            elif part.startswith("LN:"):
                ln = part[3:]
        if sn is not None and ln is not None:
            sq_lines.append(f"SN:{sn}\tLN:{ln}")
                                                                                   
    joined = "\n".join(sq_lines)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


                                           
                                   
                                               
# Compute a reference signature from FAI contig names and lengths.
def compute_ref_header_sig_from_fai(fai_path: Path) -> str:
    lines: list[str] = []
    for row in fai_path.read_text(encoding="utf-8").splitlines():
        if not row.strip():
            continue
        parts = row.split("\t")
        if len(parts) < 2:
            continue
        name, length = parts[0], parts[1]
        lines.append(f"SN:{name}\tLN:{length}")
    joined = "\n".join(lines)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


                                                                                                          
_MITO_CONTIG_PATTERNS = (
    "chrM",
    "chrMT",
    "MT",
    "M",
    "NC_005089.1",          
    "NC_012920.1",          
    "NC_001807.4",                 
    "NC_021151.1",                 
    "mitochondrion",
)


                              
                      
                                       
# Detect the mitochondrial contig name used in a BAM file.
def detect_mito_contig(bam_path: Path) -> str | None:
    if not bam_path.exists() or not bam_path.is_file():
        return None
    try:
        out = _run(["samtools", "idxstats", str(bam_path)])
        for line in out.strip().splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            contig = parts[0].strip()
            if contig in ("*", ""):
                continue
            try:
                mapped = int(parts[2])
            except ValueError:
                continue
            if mapped <= 0:
                continue
            for pattern in _MITO_CONTIG_PATTERNS:
                if contig == pattern:
                    return contig
                                                                                  
            if contig.startswith("NC_") and len(parts) >= 2:
                                                                                          
                try:
                    length = int(parts[1])
                    if 16000 <= length <= 17000:                       
                        return contig
                except ValueError:
                    pass
    except Exception:
        pass
    return None


                             
                     
                                                        
# Probe BAM alignments for MM/ML modification tags.
def detect_mm_ml_tags(bam_path: Path, max_records: int = 1000) -> bool:
                                                                 
    quoted = shlex.quote(str(bam_path))
    cmd = f"samtools view {quoted} | head -n {int(max_records)}"
    out = _run(["bash", "-lc", cmd])
    return ("\tMM:Z:" in out) or ("\tML:B:" in out)
