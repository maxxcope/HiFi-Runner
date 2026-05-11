from __future__ import annotations

from typing import Any


                               
                                                      
                                                          
# Escape backslashes and quotes for a quoted YAML scalar.
def _yaml_escape_string(s: str) -> str:
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


                      
                
                                                                        
# Treat primitive JSON-like values as scalar YAML nodes.
def _is_scalar(x: Any) -> bool:
    return x is None or isinstance(x, (bool, int, float, str))


                        
                                               
                                                    
# Render one scalar value into YAML text.
def _dump_scalar(x: Any) -> str:
    if x is None:
        return "null"
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, (int, float)):
        return str(x)
    if isinstance(x, str):
        return _yaml_escape_string(x)
    raise TypeError(f"Unsupported scalar type: {type(x)}")


                     
                                             
                                                 
# Recursively serialize dict/list structures into a minimal YAML format.
def dump_yaml(data: Any, indent: int = 0) -> str:
    sp = "  " * indent
    if _is_scalar(data):
        return sp + _dump_scalar(data)

    if isinstance(data, list):
        if not data:
            return sp + "[]"
        lines: list[str] = []
        for item in data:
            if _is_scalar(item):
                lines.append(sp + "- " + _dump_scalar(item))
            else:
                lines.append(sp + "-")
                lines.append(dump_yaml(item, indent + 1))
        return "\n".join(lines)

    if isinstance(data, dict):
        if not data:
            return sp + "{}"
        lines: list[str] = []
                                                                          
        for k, v in data.items():
            if not isinstance(k, str):
                raise TypeError("Only string keys are supported in YAML output.")
            if _is_scalar(v):
                lines.append(f"{sp}{k}: {_dump_scalar(v)}")
            else:
                lines.append(f"{sp}{k}:")
                lines.append(dump_yaml(v, indent + 1))
        return "\n".join(lines)

    raise TypeError(f"Unsupported YAML type: {type(data)}")

