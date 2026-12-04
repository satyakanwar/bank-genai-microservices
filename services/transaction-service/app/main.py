from __future__ import annotations

import asyncio
import contextlib
import os
from contextlib import asynccontextmanager

from app.core.app_factory import create_app
from app.core.database import SessionLocal, check_db
from app.core.events import EventPublisher, outbox_relay
from app.models import OutboxEvent
from app.routers.transactions import internal, router


@asynccontextmanager
async def lifespan(_app):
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


app = create_app("transaction-service", "Deposit, withdraw, idempotent transfer, statements, immutable ledger",
                 lifespan, readiness={"database": check_db})
app.include_router(router)
app.include_router(internal)
