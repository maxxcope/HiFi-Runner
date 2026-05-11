from __future__ import annotations

from ..modules.within_mouse import run_within_mouse_scope
from ..types import CompareContext


                     
             
                                      
# Delegate within-mouse scope execution to the module implementation.
def run_scope(context: CompareContext) -> dict:
    return run_within_mouse_scope(context)
