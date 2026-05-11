
from __future__ import annotations

import re

                                                   
_IDENTICAL_LINE_CAP = 100

                                                                                  
_SEQUENCE_DIAG_CAP = 50

                                                                                 
_SEQUENCE_LINE_RE = re.compile(r"^[\s>@]*([ACGTNacgtn]+)$")


                           
                                                   
                              
# Trim noisy stderr output while preserving actionable error context.
def sanitize_stderr(text: str) -> str:
    if not text:
        return text
    raw = text.splitlines(keepends=True)
    if not raw:
        return text
    lines = [_cap_sequence_diagnostic(ln) for ln in raw]
                                                                       
    out: list[str] = []
    i = 0
    while i < len(lines):
        key = lines[i].rstrip("\n\r")
        j = i + 1
        while j < len(lines) and lines[j].rstrip("\n\r") == key:
            j += 1
        n = j - i
        if n > _IDENTICAL_LINE_CAP:
            out.extend(lines[i : i + _IDENTICAL_LINE_CAP])
            out.append(f"... [{n - _IDENTICAL_LINE_CAP}] additional identical errors truncated.\n")
        else:
            out.extend(lines[i:j])
        i = j
    return "".join(out)


                                    
                                                           
                                                                
# Shorten long raw-sequence diagnostic lines in stderr output.
def _cap_sequence_diagnostic(line: str) -> str:
    if len(line) <= _SEQUENCE_DIAG_CAP:
        return line
    stripped = line.rstrip("\n\r")
    match = _SEQUENCE_LINE_RE.match(stripped)
    if match:
                                                                 
        seq = match.group(1)
        if len(seq) > _SEQUENCE_DIAG_CAP:
            capped = seq[: _SEQUENCE_DIAG_CAP] + "..."
            if line.endswith("\n"):
                return capped + "\n"
            return capped
    return line
