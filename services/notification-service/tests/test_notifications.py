import json

import pytest
from sqlalchemy import select

from app import consumer
from app.core.database import SessionLocal
from app.models import FailedEvent, Notification
from tests.conftest import auth

TRANSFER = {"event_id": "evt-1", "amount": "250.00", "source_account_number": "100000000011",
            "dest_account_number": "100000000022", "source_owner_user_id": 1, "dest_owner_user_id": 2,
            "source_balance_after": "750.00", "dest_balance_after": "250.00"}


class FakeMessage:
    def __init__(self, routing_key, payload, retries=0):
        self.routing_key = routing_key
        self.body = json.dumps(payload).encode() if not isinstance(payload, bytes) else payload
        self.headers = {"x-retry-count": retries}
        self.correlation_id = "cid-test"
        self.message_id = payload.get("event_id") if isinstance(payload, dict) else None
        self.acked = self.rejected = False

    async def ack(self):
        self.acked = True

    async def reject(self, requeue=False):
        self.rejected = True


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(consumer, "RETRY_DELAY", 0)


async def _noop_publish(*a):
    _noop_publish.calls.append(a)


_noop_publish.calls = []


async def test_transfer_event_consumed_and_persisted_for_both_parties(client):
    msg = FakeMessage("transaction.transfer.completed", TRANSFER)
    assert await consumer.handle_message(msg, _noop_publish) == "ack" and msg.acked
    r1 = (await client.get("/notifications", headers=auth(1))).json()
    r2 = (await client.get("/notifications", headers=auth(2))).json()
    assert r1[0]["title"] == "Transfer sent" and "XXXX0022" in r1[0]["message"]
    assert r2[0]["title"] == "Money received"


async def test_duplicate_delivery_is_idempotent():
    for _ in range(3):
        await consumer.handle_message(FakeMessage("transaction.transfer.completed", TRANSFER), _noop_publish)
    async with SessionLocal() as s:
        assert len((await s.execute(select(Notification))).scalars().all()) == 2


async def test_login_and_deposit_events():
    await consumer.handle_message(FakeMessage("user.login", {"event_id": "e2", "user_id": 5}), _noop_publish)
    await consumer.handle_message(FakeMessage("transaction.deposit.completed", {
        "event_id": "e3", "amount": "10", "dest_account_number": "100000000011", "dest_owner_user_id": 5,
        "dest_balance_after": "10"}), _noop_publish)
    async with SessionLocal() as s:
        titles = sorted(n.title for n in (await s.execute(select(Notification))).scalars().all())
    assert titles == ["Deposit successful", "New sign-in"]


async def test_failing_message_is_retried_then_dead_lettered():
    _noop_publish.calls.clear()
    bad = {"event_id": "bad-1"}  # missing fields -> processing error
    r = await consumer.handle_message(FakeMessage("transaction.transfer.completed", bad, retries=0), _noop_publish)
    assert r == "retry" and _noop_publish.calls[0][2] == 1
    msg = FakeMessage("transaction.transfer.completed", bad, retries=consumer.MAX_RETRIES)
    assert await consumer.handle_message(msg, _noop_publish) == "dead-letter" and msg.rejected
    async with SessionLocal() as s:
        assert (await s.execute(select(FailedEvent))).scalar_one().retry_count == consumer.MAX_RETRIES


async def test_mark_read_and_cannot_touch_others(client):
    await consumer.handle_message(FakeMessage("transaction.transfer.completed", TRANSFER), _noop_publish)
    n = (await client.get("/notifications", headers=auth(1))).json()[0]
    assert (await client.patch(f"/notifications/{n['id']}/read", headers=auth(2))).status_code == 404
    assert (await client.patch(f"/notifications/{n['id']}/read", headers=auth(1))).json()["is_read"] is True
    assert (await client.get("/notifications/unread-count", headers=auth(1))).json()["unread"] == 0


async def test_requires_auth(client):
    assert (await client.get("/notifications")).status_code == 401
