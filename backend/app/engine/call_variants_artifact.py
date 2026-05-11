from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


CALL_VARIANTS_NUM_SHARDS_DEFAULT = 16


@dataclass(frozen=True)
class ResolveResult:

    satisfied: bool
    form: str | None                                             
    paths: tuple[Path, ...]                                    


                                        
                                
# Resolve whichever DeepVariant call_variants output form is present on disk.
def resolve_call_variants_output(
    run_dir: Path,
    single_file_rel: str,
    num_shards: int = CALL_VARIANTS_NUM_SHARDS_DEFAULT,
) -> ResolveResult:
    run_dir = run_dir.expanduser().resolve()
    single_path = (run_dir / single_file_rel).resolve()
    if not single_path.is_relative_to(run_dir):
        return ResolveResult(satisfied=False, form=None, paths=())

                                                                                                                            
    inter_dir = single_path.parent
    base = single_path.name.removesuffix(".tfrecord.gz")                          
    shard_paths = [
        inter_dir / f"{base}-{i:05d}-of-{num_shards:05d}.tfrecord.gz"
        for i in range(num_shards)
    ]
    shard_like_paths = sorted(inter_dir.glob(f"{base}-*-of-*.tfrecord.gz"))
    shards_exist = [p for p in shard_paths if p.exists()]
    all_shards_exist = len(shards_exist) == num_shards
    single_exists = single_path.exists()

    if all_shards_exist:
        return ResolveResult(satisfied=True, form="sharded", paths=tuple(shard_paths))
    if shard_like_paths:
        return ResolveResult(satisfied=True, form="any_shard", paths=(shard_like_paths[0],))
    if single_exists:
        return ResolveResult(satisfied=True, form="single", paths=(single_path,))
    return ResolveResult(satisfied=False, form=None, paths=())


                                                 
                                                                         
                                                                           
# Convert a concrete TFRecord file path to DeepVariant's sharded @N pattern.
def to_deepvariant_sharded_infile_pattern(path: str | Path, num_shards: int) -> str:
    p = Path(path)
    name = p.name
    suffix = ".tfrecord.gz"
    if not name.endswith(suffix):
        raise ValueError(
            f"Expected DeepVariant TFRecord ending with {suffix}, got {name!r}"
        )
    base = name[: -len(suffix)]
                                                                                        
    shard_tag = f"-00000-of-{num_shards:05d}"
    if base.endswith(shard_tag):
        base = base[: -len(shard_tag)]
    new_name = f"{base}@{num_shards}{suffix}"
    return str(p.with_name(new_name))


                                         
                                    
                                                                                  
# Identify task input paths that refer to call_variants TFRecord output.
def is_call_variants_output_input(rel_path: str) -> bool:
    return (
        "snv/intermediate/call_variants_output.tfrecord.gz" in rel_path
        and rel_path.endswith("call_variants_output.tfrecord.gz")
    )
