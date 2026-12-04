from __future__ import annotations

import asyncio
import contextlib
import os
from contextlib import asynccontextmanager

from app.core.app_factory import create_app
from app.core.database import SessionLocal, check_db
from app.core.events import EventPublisher, outbox_relay
from app.models import OutboxEvent
from app.routers.auth import internal, router
from app.services import seed_admin


@asynccontextmanager
async def lifespan(_app):
    await seed_admin(SessionLocal)
    publisher, task = None, None
    if os.getenv("EVENTS_ENABLED", "true").lower() == "true":
        publisher = EventPublisher()
        task = asyncio.create_task(outbox_relay(SessionLocal, OutboxEvent, publisher))
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await publisher.close()


app = create_app("auth-service", "Registration, login, JWT issue/validation, roles", lifespan,
                 readiness={"database": check_db})
app.include_router(router)
app.include_router(internal)
