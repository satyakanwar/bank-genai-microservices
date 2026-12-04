"""API Gateway: single entry point, JWT validation, RBAC, rate limiting, correlation IDs, routing."""
from __future__ import annotations

import asyncio

import httpx
from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from app import auth
from app.config import PUBLIC_ROUTES, required_role, settings
from app.core.app_factory import create_app
from app.core.errors import AppError, error_body
from app.core.logging import correlation_id_var
from app.ratelimit import SlidingWindowLimiter

app = create_app("api-gateway", "Single entry point for the AI-enabled retail bank")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Correlation-ID", "Retry-After"])

limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)
login_limiter = SlidingWindowLimiter(settings.login_rate_limit_per_minute)
HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "host",
              "content-length", "proxy-authorization", "proxy-authenticate"}
_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=settings.upstream_timeout)
    return _client


@app.get("/health/services", tags=["health"])
async def services_health():
    """Aggregated readiness of every downstream service (used in the demo)."""
    async def probe(name, url):
        try:
            r = await client().get(f"{url}/health", timeout=3)
            return name, r.json().get("status", "UNKNOWN") if r.status_code in (200, 503) else "DOWN"
        except Exception:
            return name, "DOWN"
    results = dict(await asyncio.gather(*(probe(n, u) for n, u in settings.services().items())))
    ok = all(v == "UP" for v in results.values())
    return JSONResponse(status_code=200 if ok else 503, content={"gateway": "UP", "services": results})


def _err(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=error_body(code, message), headers=headers)


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def proxy(full_path: str, request: Request):
    path = "/" + full_path
    method = request.method
    if path.startswith("/internal") or "/internal/" in path:
        return _err(404, "NOT_FOUND", "Route not found")
    target = settings.route(path)
    if target is None:
        return _err(404, "NOT_FOUND", "Route not found")
    service_name, base_url = target
    client_ip = request.client.host if request.client else "unknown"

    # --- authentication ---------------------------------------------------------
    identity = None
    token = None
    if (method, path) not in PUBLIC_ROUTES:
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            return _err(401, "UNAUTHORIZED", "Missing bearer token", {"WWW-Authenticate": "Bearer"})
        token = header.split(" ", 1)[1].strip()
        try:
            identity = await auth.validate_token(token)
        except AppError as e:
            return _err(e.status_code, e.code, e.message)
        role = required_role(method, path)
        if role and identity["role"] != role:
            return _err(403, "FORBIDDEN", f"{role} role required for this operation")

    # --- rate limiting -----------------------------------------------------------
    if (method, path) == ("POST", "/auth/login"):
        allowed, retry = login_limiter.check(f"login:{client_ip}")
    else:
        allowed, retry = limiter.check(f"user:{identity['user_id']}" if identity else f"ip:{client_ip}")
    if not allowed:
        return _err(429, "RATE_LIMITED", "Too many requests. Please slow down.", {"Retry-After": str(retry)})

    # --- forward -------------------------------------------------------------------
    if int(request.headers.get("content-length") or 0) > settings.max_body_bytes:
        return _err(413, "PAYLOAD_TOO_LARGE", "Request body too large")
    body = await request.body()
    spoofable = {"x-internal-token", "x-user-id", "x-user-role", "x-correlation-id", "x-forwarded-for"}
    headers = {k.lower(): v for k, v in request.headers.items()
               if k.lower() not in HOP_BY_HOP and k.lower() not in spoofable}  # never let clients spoof these
    headers["x-correlation-id"] = correlation_id_var.get()
    headers["x-forwarded-for"] = client_ip
    if identity:
        headers["x-user-id"], headers["x-user-role"] = str(identity["user_id"]), identity["role"]
    try:
        upstream = await client().request(method, f"{base_url}{path}", params=request.query_params,
                                          content=body, headers=headers)
    except httpx.TimeoutException:
        return _err(504, "GATEWAY_TIMEOUT", f"{service_name} did not respond in time")
    except httpx.HTTPError:
        return _err(503, "SERVICE_UNAVAILABLE", f"{service_name} is unavailable")

    if path == "/auth/logout" and upstream.status_code == 204 and token:
        auth.forget(token)
    resp_headers = {k: v for k, v in upstream.headers.items()
                    if k.lower() not in HOP_BY_HOP and k.lower() != "content-encoding"}
    resp_headers["X-Correlation-ID"] = correlation_id_var.get()
    return Response(content=upstream.content, status_code=upstream.status_code, headers=resp_headers)
