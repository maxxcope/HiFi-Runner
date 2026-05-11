from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


                       
                                               
                        
# Return the standard UTC timestamp format used in compare outputs.
def utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


                      
              
                                           
# Write formatted JSON to disk, creating parent folders when needed.
def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
