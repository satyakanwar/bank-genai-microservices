"""Common FastAPI app wiring: logging, correlation IDs, error handlers, /health."""
from __future__ import annotations

import os
from collections.abc import Awaitable, Callable

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from .errors import register_error_handlers
from .logging import configure_logging
from .middleware import CorrelationIdMiddleware


def create_app(service_name: str, description: str, lifespan=None,
               readiness: dict[str, Callable[[], Awaitable[bool]]] | None = None) -> FastAPI:
    configure_logging(service_name, os.getenv("LOG_LEVEL", "INFO"))
    app = FastAPI(title=service_name, description=description, version="1.0.0", lifespan=lifespan)
    app.add_middleware(CorrelationIdMiddleware)
    register_error_handlers(app)

    @app.get("/health", tags=["health"])
    async def health():
        checks = {}
        for name, fn in (readiness or {}).items():
            try:
                checks[name] = "up" if await fn() else "down"
            except Exception:
                checks[name] = "down"
        healthy = all(v == "up" for v in checks.values())
        return JSONResponse(status_code=200 if healthy else 503,
                            content={"service": service_name, "status": "UP" if healthy else "DEGRADED",
                                     "checks": checks})

    return app
