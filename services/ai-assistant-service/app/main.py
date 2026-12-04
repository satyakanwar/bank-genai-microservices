from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Request
from fastapi.responses import JSONResponse
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from app import deps, prompts
from app.core.errors import error_body
from app.config import settings
from app.core.app_factory import create_app
from app.core.database import check_db
from app.routers.admin import router as admin_router
from app.routers.ai import internal, router

logger = logging.getLogger("ai-assistant")


@asynccontextmanager
async def lifespan(_app):
    loaded = prompts.available()
    logger.info("prompt templates loaded", extra={"extra_fields": {"prompts": [f"{p['name']}@{p['version']}" for p in loaded]}})
    if not settings.azure_openai_configured:
        logger.warning("Azure OpenAI not configured: /ai/chat will return AI_NOT_CONFIGURED until .env is set")
    if not settings.blob_configured:
        logger.warning("Azure Blob Storage not configured: /ai/ingest will return AZURE_STORAGE_NOT_CONFIGURED")
    yield


async def _qdrant_ok() -> bool:
    return await deps.vector_store().healthy()


app = create_app("ai-assistant-service", "Azure OpenAI assistant: RAG, function calling, guardrails, audit", lifespan,
                 readiness={"database": check_db, "qdrant": _qdrant_ok})
app.include_router(router)
app.include_router(admin_router)
app.include_router(internal)


@app.exception_handler(ResponseHandlingException)
@app.exception_handler(UnexpectedResponse)
async def _qdrant_unavailable(_: Request, exc: Exception):
    logger.error("vector database error", extra={"extra_fields": {"error": str(exc)[:200]}})
    return JSONResponse(status_code=503, content=error_body(
        "VECTOR_DB_UNAVAILABLE", "The vector database (Qdrant) is unavailable. Please try again shortly."))


@app.get("/health/azure", tags=["health"])
async def azure_status():
    return {"azure_openai_configured": settings.azure_openai_configured,
            "chat_deployment": settings.chat_deployment or None,
            "embedding_deployment": settings.embedding_deployment or None,
            "blob_storage_configured": settings.blob_configured}
