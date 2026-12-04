from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from app.blob_store import blob_store
from app.core.app_factory import create_app
from app.core.database import check_db
from app.routers.documents import internal, router

logger = logging.getLogger("document-service")


@asynccontextmanager
async def lifespan(_app):
    if blob_store.configured:
        try:
            await blob_store.ensure_container()
        except Exception as exc:
            logger.error("could not reach Azure Blob Storage", extra={"extra_fields": {"error": str(exc)[:200]}})
    else:
        logger.warning("AZURE_STORAGE_CONNECTION_STRING not set: uploads will return a setup error")
    yield


app = create_app("document-service", "Bank policy documents in Azure Blob Storage (ADMIN only)", lifespan,
                 readiness={"database": check_db})
app.include_router(router)
app.include_router(internal)


@app.get("/health/azure", tags=["health"])
async def azure_status():
    return {"blob_storage_configured": blob_store.configured, "container": blob_store.container}
