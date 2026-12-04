"""Turns domain events into notification records (pure logic, broker-agnostic)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification


def _mask(acc: str | None) -> str:
    return f"XXXX{acc[-4:]}" if acc else "your account"


def _inr(amount: str) -> str:
    return f"₹{Decimal(amount):,.2f}"


def build_notifications(routing_key: str, p: dict) -> list[dict]:
    if routing_key == "transaction.transfer.completed":
        out = [{"user_id": p["source_owner_user_id"], "title": "Transfer sent",
                "message": f"{_inr(p['amount'])} transferred from {_mask(p['source_account_number'])} to "
                           f"{_mask(p['dest_account_number'])}. Available balance: {_inr(p['source_balance_after'])}."}]
        if p.get("dest_owner_user_id") and p["dest_owner_user_id"] != p["source_owner_user_id"]:
            out.append({"user_id": p["dest_owner_user_id"], "title": "Money received",
                        "message": f"{_inr(p['amount'])} received in {_mask(p['dest_account_number'])} from "
                                   f"{_mask(p['source_account_number'])}."})
        elif p.get("dest_owner_user_id"):
            out.append({"user_id": p["dest_owner_user_id"], "title": "Money received",
                        "message": f"{_inr(p['amount'])} received in {_mask(p['dest_account_number'])}. "
                                   f"Balance: {_inr(p['dest_balance_after'])}."})
        return out
    if routing_key == "transaction.deposit.completed":
        return [{"user_id": p["dest_owner_user_id"], "title": "Deposit successful",
                 "message": f"{_inr(p['amount'])} deposited into {_mask(p['dest_account_number'])}. "
                            f"Balance: {_inr(p['dest_balance_after'])}."}]
    if routing_key == "transaction.withdrawal.completed":
        return [{"user_id": p["source_owner_user_id"], "title": "Withdrawal successful",
                 "message": f"{_inr(p['amount'])} withdrawn from {_mask(p['source_account_number'])}. "
                            f"Balance: {_inr(p['source_balance_after'])}."}]
    if routing_key == "user.login":
        return [{"user_id": p["user_id"], "title": "New sign-in",
                 "message": "A new sign-in to your account was recorded. If this was not you, contact the bank."}]
    raise ValueError(f"Unsupported event type: {routing_key}")


async def process_event(session: AsyncSession, routing_key: str, payload: dict, correlation_id: str | None) -> int:
    """Idempotently store notifications for an event. Returns the number of new records."""
    event_id = payload.get("event_id")
    if not event_id:
        raise ValueError("Event has no event_id")
    created = 0
    for n in build_notifications(routing_key, payload):
        exists = (await session.execute(select(Notification.id).where(
            Notification.event_id == event_id, Notification.user_id == n["user_id"]))).first()
        if exists:
            continue
        session.add(Notification(event_id=event_id, event_type=routing_key, correlation_id=correlation_id, **n))
        created += 1
    try:
        await session.commit()
    except IntegrityError:  # concurrent duplicate delivery
        await session.rollback()
        return 0
    return created
