"""Bearer-token auth. Defense-in-depth behind Tailscale — every request must carry
`Authorization: Bearer <KORA_TOKEN>`.

Uses FastAPI's HTTPBearer security scheme so the token requirement shows up as an
"Authorize" button in the /docs page and in the generated OpenAPI spec.
"""
from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import config

# auto_error=False so we return our own 401 (with a clear message) instead of 403.
_bearer = HTTPBearer(auto_error=False, description="Kora API token (KORA_TOKEN)")


async def require_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """FastAPI dependency: reject any request without the exact bearer token."""
    supplied = credentials.credentials if credentials else ""
    # Constant-time compare to avoid leaking token length/content via timing.
    if not supplied or not secrets.compare_digest(supplied, config.token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token.",
        )
