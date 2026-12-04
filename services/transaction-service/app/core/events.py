"""RabbitMQ publishing via the transactional-outbox pattern.

Business code writes an OutboxEvent row in the SAME database transaction as the
business change. A background relay publishes pending rows to the topic exchange.
So the HTTP request never waits for the broker, and an event is never lost if
RabbitMQ is temporarily down (it is published when the broker comes back).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone

import aio_pika
from sqlalchemy import select

logger = logging.getLogger("events")
EXCHANGE = os.getenv("EVENT_EXCHANGE", "bank.events")


class EventPublisher:
    def __init__(self, url: str | None = None) -> None:
        self.url = url or os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
        self._conn: aio_pika.abc.AbstractRobustConnection | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None

    async def _ensure(self) -> aio_pika.abc.AbstractExchange:
        if self._exchange is None or self._conn is None or self._conn.is_closed:
            self._conn = await aio_pika.connect_robust(self.url, timeout=5)
            channel = await self._conn.channel(publisher_confirms=True)
            self._exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
        return self._exchange

    async def publish(self, routing_key: str, payload: dict, correlation_id: str, event_id: str) -> None:
        exchange = await self._ensure()
        message = aio_pika.Message(
            body=json.dumps(payload, default=str).encode(),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            correlation_id=correlation_id,
            message_id=event_id,
            headers={"x-retry-count": 0},
        )
        await exchange.publish(message, routing_key=routing_key)

    async def close(self) -> None:
        if self._conn and not self._conn.is_closed:
            await self._conn.close()


async def outbox_relay(session_factory, outbox_model, publisher: EventPublisher,
                       interval: float = 1.0, batch: int = 50) -> None:
    """Forever: publish unpublished outbox rows, mark them published."""
    while True:
        try:
            async with session_factory() as session:
                rows = (await session.execute(
                    select(outbox_model).where(outbox_model.published_at.is_(None))
                    .order_by(outbox_model.id).limit(batch))).scalars().all()
                for row in rows:
                    await publisher.publish(row.routing_key, json.loads(row.payload),
                                            row.correlation_id, row.event_id)
                    row.published_at = datetime.now(timezone.utc)
                    await session.commit()
                    logger.info("event published", extra={"extra_fields": {
                        "event": row.routing_key, "event_id": row.event_id}})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # broker down: keep rows pending, retry later
            logger.warning("outbox relay could not publish", extra={"extra_fields": {"error": str(exc)}})
            await asyncio.sleep(5)
        await asyncio.sleep(interval)
