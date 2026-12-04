from __future__ import annotations

import asyncio
import contextlib
import os
from contextlib import asynccontextmanager

from app.consumer import run_consumer
from app.core.app_factory import create_app
from app.core.database import check_db
from app.routers.notifications import router


@asynccontextmanager
async def lifespan(_app):
    task = None
    if os.getenv("EVENTS_ENABLED", "true").lower() == "true":
        task = asyncio.create_task(run_consumer())
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = create_app("notification-service", "Consumes banking events from RabbitMQ and records notifications",
                 lifespan, readiness={"database": check_db})
app.include_router(router)
