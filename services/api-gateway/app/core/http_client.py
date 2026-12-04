"""Outbound REST client for service-to-service calls: timeouts, correlation ID, internal token."""
from __future__ import annotations

import os
from typing import Any

import httpx

from .errors import AppError
from .logging import correlation_id_var

DEFAULT_TIMEOUT = float(os.getenv("HTTP_CLIENT_TIMEOUT_SECONDS", "5"))


def internal_headers(extra: dict | None = None) -> dict:
    headers = {"X-Correlation-ID": correlation_id_var.get(),
               "X-Internal-Token": os.getenv("INTERNAL_SERVICE_TOKEN", "")}
    if extra:
        headers.update(extra)
    return headers


async def call_service(method: str, url: str, *, json: Any = None, params: dict | None = None,
                       timeout: float | None = None, service: str = "downstream") -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=timeout or DEFAULT_TIMEOUT) as client:
            return await client.request(method, url, json=json, params=params, headers=internal_headers())
    except httpx.TimeoutException:
        raise AppError(504, "UPSTREAM_TIMEOUT", f"{service} did not respond in time")
    except httpx.HTTPError:
        raise AppError(503, "UPSTREAM_UNAVAILABLE", f"{service} is unavailable")
