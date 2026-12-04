"""Token validation against auth-service with a short positive cache."""
from __future__ import annotations

import hashlib
import time

import httpx

from app.config import settings
from app.core.errors import AppError
from app.core.logging import correlation_id_var

_cache: dict[str, tuple[float, dict]] = {}


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def forget(token: str) -> None:
    _cache.pop(_key(token), None)


async def validate_token(token: str) -> dict:
    k = _key(token)
    hit = _cache.get(k)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.post(f"{settings.auth_url}/auth/validate",
                                  headers={"Authorization": f"Bearer {token}",
                                           "X-Correlation-ID": correlation_id_var.get()})
    except httpx.HTTPError:
        raise AppError(503, "AUTH_UNAVAILABLE", "Authentication service is unavailable")
    if r.status_code != 200:
        msg = r.json().get("error", {}).get("message", "Invalid token") if r.content else "Invalid token"
        raise AppError(401, "UNAUTHORIZED", msg)
    identity = r.json()
    _cache[k] = (time.monotonic() + settings.token_cache_seconds, identity)
    if len(_cache) > 10000:
        _cache.clear()
    return identity
