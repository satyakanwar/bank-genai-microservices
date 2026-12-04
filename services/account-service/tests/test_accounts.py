from decimal import Decimal

import pytest

from app import services
from app.services import _luhn_check_digit, generate_account_number
from tests.conftest import INTERNAL, auth


@pytest.fixture(autouse=True)
def fake_customer_service(monkeypatch):
    async def _fake(user_id):
        if user_id == 404:
            from app.core.errors import AppError
            raise AppError(409, "PROFILE_REQUIRED", "Create your customer profile before opening an account")
        return {"id": user_id * 10}
    monkeypatch.setattr("app.routers.accounts.fetch_customer_profile", _fake)


async def _open(client, user=1, kind="SAVINGS"):
    r = await client.post("/accounts", json={"account_type": kind}, headers=auth(user))
    assert r.status_code == 201, r.text
    return r.json()


def test_account_number_format_and_luhn():
    n = generate_account_number("CURRENT")
    assert len(n) == 12 and n.startswith("20") and _luhn_check_digit(n[:-1]) == n[-1]


async def test_open_savings_and_current_with_zero_balance(client):
    s = await _open(client, 1, "SAVINGS")
    c = await _open(client, 1, "CURRENT")
    assert Decimal(s["balance"]) == 0 and Decimal(c["balance"]) == 0
    assert s["account_number"] != c["account_number"] and s["account_number"].startswith("10")
    r = await client.get("/accounts", headers=auth(1))
    assert len(r.json()) == 2


async def test_profile_required(client):
    r = await client.post("/accounts", json={"account_type": "SAVINGS"}, headers=auth(404))
    assert r.status_code == 409 and r.json()["error"]["code"] == "PROFILE_REQUIRED"


async def test_ownership_403_for_other_customer(client):
    a = await _open(client, 1)
    assert (await client.get(f"/accounts/{a['id']}", headers=auth(2))).status_code == 403
    assert (await client.get(f"/accounts/{a['id']}/balance", headers=auth(2))).status_code == 403
    assert (await client.get(f"/accounts/{a['id']}", headers=auth(1))).status_code == 200


async def test_admin_cannot_open_customer_account(client):
    r = await client.post("/accounts", json={"account_type": "SAVINGS"}, headers=auth(5, "ADMIN"))
    assert r.status_code == 403


async def _move(client, **body):
    return await client.post("/internal/accounts/movements", json=body, headers=INTERNAL)


async def test_movements_deposit_withdraw_transfer_atomic_and_idempotent(client):
    a, b = await _open(client, 1), await _open(client, 2)
    r = await _move(client, idempotency_key="dep-00000001", movement_type="DEPOSIT", amount="1000.00",
                    dest_account_id=a["id"])
    assert r.status_code == 200 and Decimal(r.json()["dest_balance_after"]) == Decimal("1000.00")

    r = await _move(client, idempotency_key="wd-000000001", movement_type="WITHDRAWAL", amount="5000",
                    source_account_id=a["id"])
    assert r.status_code == 422 and r.json()["error"]["code"] == "INSUFFICIENT_FUNDS"

    body = dict(idempotency_key="tr-000000001", movement_type="TRANSFER", amount="250.50",
                source_account_id=a["id"], dest_account_id=b["id"])
    r1 = await _move(client, **body)
    r2 = await _move(client, **body)  # replay
    assert r1.status_code == r2.status_code == 200 and r2.json()["replayed"] is True
    bal_a = (await client.get(f"/accounts/{a['id']}/balance", headers=auth(1))).json()["balance"]
    bal_b = (await client.get(f"/accounts/{b['id']}/balance", headers=auth(2))).json()["balance"]
    assert Decimal(bal_a) == Decimal("749.50") and Decimal(bal_b) == Decimal("250.50")


async def test_failed_transfer_changes_nothing(client):
    a, b = await _open(client, 1), await _open(client, 2)
    await _move(client, idempotency_key="dep-00000002", movement_type="DEPOSIT", amount="100", dest_account_id=a["id"])
    r = await _move(client, idempotency_key="tr-000000002", movement_type="TRANSFER", amount="100.01",
                    source_account_id=a["id"], dest_account_id=b["id"])
    assert r.status_code == 422
    assert Decimal((await client.get(f"/accounts/{b['id']}", headers=auth(2))).json()["balance"]) == 0
    assert Decimal((await client.get(f"/accounts/{a['id']}", headers=auth(1))).json()["balance"]) == 100


async def test_movement_validation(client):
    a = await _open(client, 1)
    r = await _move(client, idempotency_key="tr-000000003", movement_type="TRANSFER", amount="1",
                    source_account_id=a["id"], dest_account_id=a["id"])
    assert r.status_code == 422
    r = await _move(client, idempotency_key="dep-00000003", movement_type="DEPOSIT", amount="-5", dest_account_id=a["id"])
    assert r.status_code == 422


async def test_internal_requires_token(client):
    r = await client.post("/internal/accounts/movements", json={})
    assert r.status_code == 403
