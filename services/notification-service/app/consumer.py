"""RabbitMQ consumer with bounded retries and a dead-letter queue.

Topology
  exchange  bank.events (topic)  --transaction.# / user.#-->  queue notification-service.events
  queue notification-service.events  --x-dead-letter-exchange-->  bank.events.dlx (fanout)
  bank.events.dlx  -->  queue notification-service.dlq
A failing message is re-published with x-retry-count+1 (up to MAX_RETRIES) after a
back-off; then it is rejected (requeue=False) and RabbitMQ dead-letters it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os

import aio_pika

from app.core.database import SessionLocal
from app.core.logging import correlation_id_var
from app.models import FailedEvent
from app.processor import process_event

logger = logging.getLogger("consumer")
EXCHANGE = os.getenv("EVENT_EXCHANGE", "bank.events")
DLX = f"{EXCHANGE}.dlx"
QUEUE = "notification-service.events"
DLQ = "notification-service.dlq"
MAX_RETRIES = int(os.getenv("NOTIFICATION_MAX_RETRIES", "3"))
RETRY_DELAY = float(os.getenv("NOTIFICATION_RETRY_DELAY_SECONDS", "2"))


async def handle_message(message, channel_publish, session_factory=SessionLocal) -> str:
    """Process one message. Returns 'ack', 'retry' or 'dead-letter' (for tests and logs)."""
    retries = int((message.headers or {}).get("x-retry-count", 0))
    token = correlation_id_var.set(message.correlation_id or "-")
    try:
        payload = json.loads(message.body)
        async with session_factory() as session:
            created = await process_event(session, message.routing_key, payload, message.correlation_id)
        logger.info("event consumed", extra={"extra_fields": {"event": message.routing_key, "created": created}})
        await message.ack()
        return "ack"
    except Exception as exc:
        if retries < MAX_RETRIES:
            await asyncio.sleep(RETRY_DELAY * (2 ** retries))
            await channel_publish(message.body, message.routing_key, retries + 1, message.correlation_id,
                                  message.message_id)
            await message.ack()
            logger.warning("event retry scheduled", extra={"extra_fields": {"retry": retries + 1, "error": str(exc)}})
            return "retry"
        async with session_factory() as session:
            session.add(FailedEvent(event_id=message.message_id, routing_key=message.routing_key,
                                    payload=message.body.decode(errors="replace")[:5000], error=str(exc)[:500],
                                    retry_count=retries))
            await session.commit()
        await message.reject(requeue=False)  # -> dead-letter exchange -> DLQ
        logger.error("event dead-lettered", extra={"extra_fields": {"event": message.routing_key, "error": str(exc)}})
        return "dead-letter"
    finally:
        correlation_id_var.reset(token)


async def run_consumer() -> None:
    url = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
    while True:
        try:
            conn = await aio_pika.connect_robust(url, timeout=10)
            async with conn:
                channel = await conn.channel()
                await channel.set_qos(prefetch_count=10)
                exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
                dlx = await channel.declare_exchange(DLX, aio_pika.ExchangeType.FANOUT, durable=True)
                dlq = await channel.declare_queue(DLQ, durable=True)
                await dlq.bind(dlx)
                queue = await channel.declare_queue(QUEUE, durable=True, arguments={"x-dead-letter-exchange": DLX})
                for key in ("transaction.#", "user.#"):
                    await queue.bind(exchange, routing_key=key)

                async def republish(body, routing_key, retry, correlation_id, message_id):
                    await exchange.publish(aio_pika.Message(
                        body=body, content_type="application/json", delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                        correlation_id=correlation_id, message_id=message_id, headers={"x-retry-count": retry}),
                        routing_key=routing_key)

                logger.info("consumer started", extra={"extra_fields": {"queue": QUEUE}})
                async with queue.iterator() as it:
                    async for message in it:
                        await handle_message(message, republish)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("broker connection failed, retrying", extra={"extra_fields": {"error": str(exc)}})
            await asyncio.sleep(5)
