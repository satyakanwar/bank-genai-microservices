"""Account business logic: number generation and atomic, idempotent balance movements."""
from __future__ import annotations

import os
import secrets
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.http_client import call_service
from app.models import Account, BalanceMovement
from app.schemas import MovementOut, MovementRequest

TYPE_PREFIX = {"SAVINGS": "10", "CURRENT": "20"}


def _luhn_check_digit(number: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            d = d - 9 if d > 9 else d
        total += d
    return str((10 - total % 10) % 10)


def generate_account_number(account_type: str) -> str:
    """12 digits: 2-digit type prefix + 9 random digits + Luhn check digit."""
    body = TYPE_PREFIX[account_type] + "".join(str(secrets.randbelow(10)) for _ in range(9))
    return body + _luhn_check_digit(body)


async def fetch_customer_profile(user_id: int) -> dict:
    """Account opening requires a customer profile (owned by customer-service)."""
    base = os.getenv("CUSTOMER_SERVICE_URL", "http://customer-service:8000")
    resp = await call_service("GET", f"{base}/internal/customers/by-user/{user_id}", service="customer-service")
    if resp.status_code == 404:
        raise AppError(409, "PROFILE_REQUIRED", "Create your customer profile before opening an account")
    if resp.status_code != 200:
        raise AppError(502, "UPSTREAM_ERROR", "Could not verify customer profile")
    return resp.json()


async def apply_movement(session: AsyncSession, req: MovementRequest) -> MovementOut:
    """Apply a balance movement atomically and idempotently.

    * Idempotency: if the key was already applied, return the original result unchanged.
    * Atomicity: both balances change inside ONE database transaction.
    * Concurrency: rows are locked with SELECT ... FOR UPDATE in ascending id order
      (consistent lock ordering prevents deadlocks between opposite transfers).
    """
    existing = (await session.execute(
        select(BalanceMovement).where(BalanceMovement.idempotency_key == req.idempotency_key))).scalar_one_or_none()
    if existing:
        return MovementOut.model_validate(existing).model_copy(update={"replayed": True})

    ids = sorted({i for i in (req.source_account_id, req.dest_account_id) if i})
    rows = (await session.execute(
        select(Account).where(Account.id.in_(ids)).order_by(Account.id).with_for_update())).scalars().all()
    accounts = {a.id: a for a in rows}
    for i in ids:
        if i not in accounts:
            raise AppError(404, "ACCOUNT_NOT_FOUND", f"Account {i} not found")
        if accounts[i].status != "ACTIVE":
            raise AppError(409, "ACCOUNT_INACTIVE", f"Account {accounts[i].account_number} is not active")

    amount = Decimal(req.amount).quantize(Decimal("0.01"))
    src = accounts.get(req.source_account_id) if req.source_account_id else None
    dst = accounts.get(req.dest_account_id) if req.dest_account_id else None
    if src is not None:
        if src.balance < amount:
            raise AppError(422, "INSUFFICIENT_FUNDS",
                           f"Insufficient balance: available {src.balance:.2f}, requested {amount:.2f}")
        src.balance = src.balance - amount
    if dst is not None:
        dst.balance = dst.balance + amount

    movement = BalanceMovement(idempotency_key=req.idempotency_key, movement_type=req.movement_type, amount=amount,
                               source_account_id=src.id if src else None, dest_account_id=dst.id if dst else None,
                               source_balance_after=src.balance if src else None,
                               dest_balance_after=dst.balance if dst else None)
    session.add(movement)
    try:
        await session.commit()
    except IntegrityError:
        # A concurrent request with the same key won the race: return its result.
        await session.rollback()
        existing = (await session.execute(
            select(BalanceMovement).where(BalanceMovement.idempotency_key == req.idempotency_key))).scalar_one()
        return MovementOut.model_validate(existing).model_copy(update={"replayed": True})
    await session.refresh(movement)
    return MovementOut.model_validate(movement)
