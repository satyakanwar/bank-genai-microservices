"""Transaction-service tests with an in-memory fake of account-service that honours
the same contract (ownership data, idempotency key, insufficient funds)."""
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import clients
from app.core.database import SessionLocal
from app.core.errors import AppError
from app.models import OutboxEvent
from tests.conftest import INTERNAL, auth


class FakeAccountService:
    def __init__(self):
        self.accounts = {
            1: {"id": 1, "account_number": "100000000011", "owner_user_id": 1, "status": "ACTIVE", "balance": Decimal(0)},
            2: {"id": 2, "account_number": "100000000022", "owner_user_id": 2, "status": "ACTIVE", "balance": Decimal(0)},
            3: {"id": 3, "account_number": "200000000033", "owner_user_id": 1, "status": "ACTIVE", "balance": Decimal(0)},
        }
        self.applied = {}
        self.calls = 0
        self.fail_next_with_timeout = False

    async def get_account(self, account_id):
        if account_id not in self.accounts:
            raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found")
        return dict(self.accounts[account_id])

    async def get_account_by_number(self, number):
        for a in self.accounts.values():
            if a["account_number"] == number:
                return dict(a)
        raise AppError(404, "DESTINATION_NOT_FOUND", "Destination account not found")

    async def apply_movement(self, key, mtype, amount, src=None, dst=None):
        self.calls += 1
        if self.fail_next_with_timeout:
            self.fail_next_with_timeout = False
            raise AppError(504, "UPSTREAM_TIMEOUT", "account-service did not respond in time")
        if key in self.applied:
            return self.applied[key]
        amount = Decimal(amount)
        if src and self.accounts[src]["balance"] < amount:
            raise AppError(422, "INSUFFICIENT_FUNDS", "Insufficient balance")
        if src:
            self.accounts[src]["balance"] -= amount
        if dst:
            self.accounts[dst]["balance"] += amount
        res = {"source_balance_after": str(self.accounts[src]["balance"]) if src else None,
               "dest_balance_after": str(self.accounts[dst]["balance"]) if dst else None}
        self.applied[key] = res
        return res


@pytest.fixture
def fake(monkeypatch):
    f = FakeAccountService()
    for name in ("get_account", "get_account_by_number", "apply_movement"):
        monkeypatch.setattr(clients, name, getattr(f, name))
    return f


async def _deposit(client, user=1, account=1, amount="1000.00", rid=None):
    body = {"account_id": account, "amount": amount}
    if rid:
        body["requestId"] = rid
    return await client.post("/transactions/deposit", json=body, headers=auth(user))


async def test_deposit_and_withdraw(client, fake):
    r = await _deposit(client)
    assert r.status_code == 201 and Decimal(r.json()["dest_balance_after"]) == Decimal("1000.00")
    r = await client.post("/transactions/withdraw", json={"account_id": 1, "amount": "300"}, headers=auth(1))
    assert r.status_code == 201 and Decimal(r.json()["source_balance_after"]) == Decimal("700.00")


async def test_withdraw_above_balance_rejected_with_clear_message(client, fake):
    await _deposit(client, amount="100")
    r = await client.post("/transactions/withdraw", json={"account_id": 1, "amount": "100.01"}, headers=auth(1))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "INSUFFICIENT_FUNDS"
    assert fake.accounts[1]["balance"] == Decimal("100")


async def test_transfer_success_updates_both_balances(client, fake):
    await _deposit(client, amount="1000")
    r = await client.post("/transactions/transfer", json={"requestId": "req-transfer-001", "source_account_id": 1,
                                                           "dest_account_number": "100000000022", "amount": "400"},
                          headers=auth(1))
    assert r.status_code == 201, r.text
    assert fake.accounts[1]["balance"] == Decimal("600") and fake.accounts[2]["balance"] == Decimal("400")


async def test_duplicate_request_id_never_double_debits(client, fake):
    await _deposit(client, amount="1000")
    body = {"requestId": "req-dup-000001", "source_account_id": 1, "dest_account_number": "100000000022", "amount": "250"}
    r1 = await client.post("/transactions/transfer", json=body, headers=auth(1))
    r2 = await client.post("/transactions/transfer", json=body, headers=auth(1))
    r3 = await client.post("/transactions/transfer", json=body, headers=auth(1))
    assert r1.status_code == r2.status_code == r3.status_code == 201
    assert r2.json()["replayed"] is True and r1.json()["id"] == r2.json()["id"]
    assert fake.accounts[1]["balance"] == Decimal("750") and fake.accounts[2]["balance"] == Decimal("250")


async def test_request_id_reuse_with_different_payload_conflicts(client, fake):
    await _deposit(client, amount="1000")
    body = {"requestId": "req-reuse-0001", "source_account_id": 1, "dest_account_number": "100000000022", "amount": "10"}
    await client.post("/transactions/transfer", json=body, headers=auth(1))
    r = await client.post("/transactions/transfer", json={**body, "amount": "20"}, headers=auth(1))
    assert r.status_code == 409 and r.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


async def test_timeout_leaves_pending_and_retry_completes_once(client, fake):
    await _deposit(client, amount="500")
    body = {"requestId": "req-timeout-01", "source_account_id": 1, "dest_account_number": "100000000022", "amount": "100"}
    fake.fail_next_with_timeout = True
    r1 = await client.post("/transactions/transfer", json=body, headers=auth(1))
    assert r1.status_code == 504
    r2 = await client.post("/transactions/transfer", json=body, headers=auth(1))
    assert r2.status_code == 201 and r2.json()["status"] == "COMPLETED"
    assert fake.accounts[1]["balance"] == Decimal("400")


async def test_cross_customer_source_account_rejected(client, fake):
    r = await client.post("/transactions/transfer", json={"requestId": "req-cross-0001", "source_account_id": 1,
                                                           "dest_account_number": "100000000022", "amount": "1"},
                          headers=auth(2))
    assert r.status_code == 403
    assert (await _deposit(client, user=2, account=1)).status_code == 403


async def test_invalid_destination_and_same_account(client, fake):
    await _deposit(client, amount="100")
    r = await client.post("/transactions/transfer", json={"requestId": "req-dest-00001", "source_account_id": 1,
                                                           "dest_account_number": "999999999999", "amount": "1"},
                          headers=auth(1))
    assert r.status_code == 404 and r.json()["error"]["code"] == "DESTINATION_NOT_FOUND"
    r = await client.post("/transactions/transfer", json={"requestId": "req-same-00001", "source_account_id": 1,
                                                           "dest_account_number": "100000000011", "amount": "1"},
                          headers=auth(1))
    assert r.status_code == 422


async def test_amount_validation(client, fake):
    assert (await _deposit(client, amount="-5")).status_code == 422
    assert (await _deposit(client, amount="0")).status_code == 422
    assert (await _deposit(client, amount="1.234")).status_code == 422


async def test_statement_newest_first_with_running_balance_and_filter(client, fake):
    await _deposit(client, amount="1000")
    await client.post("/transactions/withdraw", json={"account_id": 1, "amount": "200"}, headers=auth(1))
    await client.post("/transactions/transfer", json={"requestId": "req-stmt-00001", "source_account_id": 1,
                                                       "dest_account_number": "100000000022", "amount": "300"},
                      headers=auth(1))
    r = await client.get("/accounts/1/statement", headers=auth(1))
    assert r.status_code == 200
    s = r.json()
    assert [e["category"] for e in s["entries"]] == ["TRANSFER_OUT", "WITHDRAWAL", "DEPOSIT"]
    assert [Decimal(e["balance_after"]) for e in s["entries"]] == [Decimal("500"), Decimal("800"), Decimal("1000")]
    assert Decimal(s["closing_balance"]) == Decimal("500")
    today = date.today()
    r = await client.get(f"/accounts/1/statement?from={today + timedelta(days=1)}", headers=auth(1))
    assert r.json()["entries"] == [] and Decimal(r.json()["opening_balance"]) == Decimal("500")
    r = await client.get(f"/accounts/1/statement?from={today - timedelta(days=1)}&to={today}", headers=auth(1))
    assert len(r.json()["entries"]) == 3


async def test_statement_of_other_customer_forbidden(client, fake):
    assert (await client.get("/accounts/2/statement", headers=auth(1))).status_code == 403


async def test_completed_transfer_writes_outbox_event_without_waiting(client, fake):
    await _deposit(client, amount="100")
    await client.post("/transactions/transfer", json={"requestId": "req-event-0001", "source_account_id": 1,
                                                       "dest_account_number": "100000000022", "amount": "50"},
                      headers=auth(1))
    async with SessionLocal() as s:
        events = (await s.execute(select(OutboxEvent).order_by(OutboxEvent.id))).scalars().all()
    keys = [e.routing_key for e in events]
    assert keys == ["transaction.deposit.completed", "transaction.transfer.completed"]
    payload = json.loads(events[-1].payload)
    assert payload["dest_owner_user_id"] == 2 and payload["amount"] == "50.00"
    assert all(e.published_at is None for e in events)  # relay publishes asynchronously


async def test_history_only_own_entries_and_internal_tool_scope(client, fake):
    await _deposit(client, amount="100")
    await _deposit(client, user=2, account=2, amount="70")
    mine = (await client.get("/transactions", headers=auth(1))).json()
    assert all(e["account_id"] in (1, 3) for e in mine) and len(mine) == 1
    r = await client.get("/internal/transactions/recent?user_id=2&account_id=1&limit=3", headers=INTERNAL)
    assert r.status_code == 200 and r.json() == []  # user 2 cannot see account 1 data
    assert (await client.get("/internal/transactions/recent?user_id=1&account_id=1")).status_code == 403


async def test_summary(client, fake):
    await _deposit(client, amount="100")
    await client.post("/transactions/withdraw", json={"account_id": 1, "amount": "30"}, headers=auth(1))
    s = (await client.get("/transactions/summary", headers=auth(1))).json()
    assert Decimal(s["total_income"]) == 100 and Decimal(s["total_expense"]) == 30
