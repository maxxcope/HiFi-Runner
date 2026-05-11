from __future__ import annotations

import os
import secrets
from typing import Optional

from fastapi import Request

API_TOKEN_ENV = "HIFIRUNNER_API_TOKEN"
API_TOKEN_HEADER = "X-HiFiRunner-Token"


                         
                    
                     
# Read the configured API token from the environment.
def get_api_token() -> str:
    return os.environ.get(API_TOKEN_ENV, "")


                       
                  
                                                     
# Check whether a request path is part of the API surface.
def is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


                        
                   
                                                      
# Allow unauthenticated API access only from local loopback addresses.
def is_localhost(host: Optional[str]) -> bool:
    return host in {"127.0.0.1", "::1"}


                                     
                                
                                                                      
# Authorize API access by token when set, otherwise by localhost client check.
def is_authorized_api_request(request: Request) -> bool:
    token = get_api_token()
    if token:
        header = request.headers.get(API_TOKEN_HEADER)
        if header is None:
            return False
        return secrets.compare_digest(header, token)
    client_host = request.client.host if request.client else None
    return is_localhost(client_host)
