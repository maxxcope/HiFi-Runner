from __future__ import annotations

from pathlib import Path
from typing import Any

from .compare_runtime import run_compare_runtime


                       
               
                                               
# Run cohort compare processing through the runtime compare pipeline.
def run_compare(manifest: dict[str, Any], run_dir: Path, backend: str) -> None:
    run_compare_runtime(manifest, run_dir, backend)
