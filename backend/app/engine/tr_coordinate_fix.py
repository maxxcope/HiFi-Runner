
from __future__ import annotations

from pathlib import Path


                                 
                                                        
                                                              
# Read contig names from a reference FAI file.
def _ref_contigs_from_fai(fai_path: Path) -> list[str] | None:
    if not fai_path.exists():
        return None
    contigs: list[str] = []
    for line in fai_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        part = line.split("\t")[0].strip()
        if part:
            contigs.append(part)
    return contigs if contigs else None


                        
                                               
                                                           
# Read contig names from a BED file while skipping metadata lines.
def _bed_contigs(bed_path: Path) -> list[str] | None:
    if not bed_path.exists():
        return None
    contigs: list[str] = []
    for line in bed_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.lstrip().startswith("#") or line.lstrip().startswith("track"):
            continue
        part = line.split("\t")[0].strip()
        if part:
            contigs.append(part)
    return contigs if contigs else None


                      
                                             
                                                                     
# Check whether all contig names share a given prefix.
def _all_match(contigs: list[str], prefix: str) -> bool:
    return len(contigs) > 0 and all(c.startswith(prefix) for c in contigs)


                                      
                                                             
                                                                                     
# Filter BED rows to contigs present in the active reference.
def _filter_bed_to_ref_contigs(bed_path: Path, ref_contigs: list[str], out_path: Path) -> int:
    ref_set = frozenset(ref_contigs)
    written = 0
    lines = bed_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    out_lines: list[str] = []
    for line in lines:
        if line.lstrip().startswith("#") or line.lstrip().startswith("track"):
            out_lines.append(line)
            continue
        parts = line.split("\t")
        if len(parts) < 1:
            continue
        chrom = parts[0].strip()
        if chrom not in ref_set:
            continue
        out_lines.append(line)
        written += 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return written


                                           
                                  
# Rewrite BED chromosome names when reference and catalog use different naming schemes.
def _normalize_tr_bed_for_reference(
    run_dir: Path,
    ref_fai_path: Path,
    bed_path: Path,
    out_path: Path,
) -> bool:
    ref_contigs = _ref_contigs_from_fai(ref_fai_path)
    bed_contigs = _bed_contigs(bed_path)
    if not ref_contigs or not bed_contigs:
        return False
    ref_nc = _all_match(ref_contigs, "NC_")
    ref_chr = _all_match(ref_contigs, "chr")
    bed_nc = _all_match(bed_contigs, "NC_")
    bed_chr = _all_match(bed_contigs, "chr")
                                                                       
    if not ((ref_nc and bed_chr) or (ref_chr and bed_nc)):
        return False
                                                                  
    ref_sorted = sorted(set(ref_contigs))
    bed_sorted = sorted(set(bed_contigs))
    if len(ref_sorted) != len(bed_sorted):
        return False
                                                                                   
    bed_to_ref = dict(zip(bed_sorted, ref_sorted))
                          
    lines = bed_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    out_lines: list[str] = []
    for line in lines:
        if line.lstrip().startswith("#") or line.lstrip().startswith("track"):
            out_lines.append(line)
            continue
        parts = line.split("\t")
        if len(parts) < 1:
            out_lines.append(line)
            continue
        bed_chrom = parts[0].strip()
        ref_chrom = bed_to_ref.get(bed_chrom)
        if ref_chrom is not None:
            parts[0] = ref_chrom
            out_lines.append("\t".join(parts))
        else:
            out_lines.append(line)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return True


                                              
                                      
                                                      
# Prepare a TR catalog path that is compatible with the run reference contigs.
def ensure_tr_catalog_coordinate_match(run_dir: Path) -> Path | None:
    run_dir = run_dir.expanduser()
    ref_fai = run_dir / "reference" / "reference.fasta.fai"
    bed = run_dir / "reference" / "tr_catalog.bed"
    filtered_bed = run_dir / "reference" / "tr_catalog_filtered.bed"
    normalized_bed = run_dir / "reference" / "tr_catalog_normalized.bed"

    ref_contigs = _ref_contigs_from_fai(ref_fai)
    if not ref_contigs or not bed.exists():
        return None

                                                                 
    bed_contigs_set = frozenset(_bed_contigs(bed) or [])
    ref_set = frozenset(ref_contigs)
    needs_filter = bool(bed_contigs_set - ref_set)
    bed_input = bed
    if needs_filter:
                                                                
        _filter_bed_to_ref_contigs(bed, ref_contigs, filtered_bed)
        bed_input = filtered_bed

    if _normalize_tr_bed_for_reference(run_dir, ref_fai, bed_input, normalized_bed):
        return Path("reference") / "tr_catalog_normalized.bed"
    if bed_input != bed:
        return Path("reference") / "tr_catalog_filtered.bed"
    return None
