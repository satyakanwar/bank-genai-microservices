"""Correlation-ID middleware: reads or creates X-Correlation-ID and logs every request."""
from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from .logging import correlation_id_var

CORRELATION_HEADER = "X-Correlation-ID"
logger = logging.getLogger("http")


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cid = request.headers.get(CORRELATION_HEADER) or str(uuid.uuid4())
        token = correlation_id_var.set(cid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed = round((time.perf_counter() - start) * 1000, 1)
            response.headers[CORRELATION_HEADER] = cid
            logger.info("request", extra={"extra_fields": {
                "method": request.method, "path": request.url.path,
                "status": response.status_code, "duration_ms": elapsed}})
            return response
        finally:
            correlation_id_var.reset(token)
