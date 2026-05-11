from __future__ import annotations

import threading

_ABORT_LOCK = threading.Lock()
_ABORT_BY_RUN_ID: dict[str, threading.Event] = {}


                          
                                                 
                                                       
# Return the abort event object associated with a run id.
def _event_for_run(run_id: str) -> threading.Event:
    with _ABORT_LOCK:
        ev = _ABORT_BY_RUN_ID.get(run_id)
        if ev is None:
            ev = threading.Event()
            _ABORT_BY_RUN_ID[run_id] = ev
        return ev


                         
                                                 
                                       
# Mark a run as aborted.
def request_abort(run_id: str) -> None:
    _event_for_run(run_id).set()


                       
                                               
                                                
# Clear any prior abort signal for a run.
def clear_abort(run_id: str) -> None:
    with _ABORT_LOCK:
        ev = _ABORT_BY_RUN_ID.get(run_id)
        if ev is not None:
            ev.clear()


                           
                                                   
                                           
# Read the current abort signal state for a run.
def abort_requested(run_id: str) -> bool:
    with _ABORT_LOCK:
        ev = _ABORT_BY_RUN_ID.get(run_id)
        return bool(ev and ev.is_set())
