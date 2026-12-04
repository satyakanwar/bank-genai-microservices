"""REST client for account-service (the owner of balances)."""
from __future__ import annotations

import os
from decimal import Decimal

from app.core.errors import AppError
from app.core.http_client import call_service


def _base() -> str:
    return os.getenv("ACCOUNT_SERVICE_URL", "http://account-service:8000")


async def get_account(account_id: int) -> dict:
    r = await call_service("GET", f"{_base()}/internal/accounts/{account_id}", service="account-service")
    if r.status_code == 404:
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found")
    if r.status_code != 200:
        raise AppError(502, "UPSTREAM_ERROR", "account-service error")
    return r.json()


async def get_account_by_number(number: str) -> dict:
    r = await call_service("GET", f"{_base()}/internal/accounts/by-number/{number}", service="account-service")
    if r.status_code == 404:
        raise AppError(404, "DESTINATION_NOT_FOUND", "Destination account not found")
    if r.status_code != 200:
        raise AppError(502, "UPSTREAM_ERROR", "account-service error")
    return r.json()


async def apply_movement(idempotency_key: str, movement_type: str, amount: Decimal,
                         source_account_id: int | None = None, dest_account_id: int | None = None) -> dict:
    body = {"idempotency_key": idempotency_key, "movement_type": movement_type, "amount": str(amount),
            "source_account_id": source_account_id, "dest_account_id": dest_account_id}
    r = await call_service("POST", f"{_base()}/internal/accounts/movements", json=body,
                           timeout=10, service="account-service")
    if r.status_code == 200:
        return r.json()
    err = r.json().get("error", {}) if r.headers.get("content-type", "").startswith("application/json") else {}
    raise AppError(r.status_code if r.status_code < 500 else 502, err.get("code", "MOVEMENT_FAILED"),
                   err.get("message", "Balance update failed"))
