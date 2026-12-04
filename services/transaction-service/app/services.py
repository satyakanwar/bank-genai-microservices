"""Money-movement orchestration (saga keyed by requestId).

1. Look up request_id. COMPLETED -> return the stored result (no second debit).
   FAILED -> return the stored failure. PENDING -> resume.
2. Validate ownership of the source account and the destination details.
3. Persist a PENDING transaction (unique request_id stops concurrent duplicates).
4. Ask account-service to move balances with idempotency_key = request_id.
   account-service updates both balances in ONE DB transaction, so the transfer is
   atomic, and it ignores replays of the same key.
5. Write immutable ledger entries + outbox event + COMPLETED status in one commit.
If step 4 times out the transaction stays PENDING; retrying the same request_id
safely resumes it because step 4 is idempotent.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import clients
from app.core.errors import AppError
from app.core.logging import correlation_id_var
from app.core.security import CurrentUser
from app.models import LedgerEntry, OutboxEvent, Transaction
from app.schemas import TransactionOut

EVENT_KEYS = {"DEPOSIT": "transaction.deposit.completed", "WITHDRAWAL": "transaction.withdrawal.completed",
              "TRANSFER": "transaction.transfer.completed"}


def new_request_id() -> str:
    return uuid.uuid4().hex


async def _get_by_request(session: AsyncSession, request_id: str) -> Transaction | None:
    return (await session.execute(select(Transaction).where(Transaction.request_id == request_id))).scalar_one_or_none()


async def _balances_for(session: AsyncSession, txn: Transaction) -> dict:
    rows = (await session.execute(select(LedgerEntry).where(LedgerEntry.transaction_id == txn.id))).scalars().all()
    out = {}
    for e in rows:
        if e.account_id == txn.source_account_id and e.entry_type == "DEBIT":
            out["source_balance_after"] = e.balance_after
        if e.account_id == txn.dest_account_id and e.entry_type == "CREDIT":
            out["dest_balance_after"] = e.balance_after
    return out


async def to_out(session: AsyncSession, txn: Transaction, replayed: bool = False) -> TransactionOut:
    return TransactionOut.model_validate(txn).model_copy(update={**await _balances_for(session, txn),
                                                                 "replayed": replayed})


def _same_payload(txn: Transaction, txn_type: str, amount: Decimal, src: int | None, dst: int | None) -> bool:
    return (txn.txn_type == txn_type and Decimal(txn.amount) == amount
            and txn.source_account_id == src and (dst is None or txn.dest_account_id == dst))


async def execute(session: AsyncSession, user: CurrentUser, *, txn_type: str, request_id: str, amount: Decimal,
                  source_account_id: int | None = None, dest_account_id: int | None = None,
                  dest_account_number: str | None = None, description: str | None = None) -> TransactionOut:
    amount = Decimal(amount).quantize(Decimal("0.01"))

    # --- 1. idempotency check -------------------------------------------------
    existing = await _get_by_request(session, request_id)
    if existing is not None:
        return await _handle_existing(session, user, existing, txn_type, amount, source_account_id, dest_account_id)

    # --- 2. validation via account-service -----------------------------------
    src = dst = None
    if source_account_id is not None:
        src = await clients.get_account(source_account_id)
        if src["owner_user_id"] != user.user_id:
            raise AppError(403, "FORBIDDEN", "You can only move money from your own account")
    if txn_type == "DEPOSIT":
        dst = await clients.get_account(dest_account_id)
        if dst["owner_user_id"] != user.user_id:
            raise AppError(403, "FORBIDDEN", "You can only deposit into your own account")
    elif txn_type == "TRANSFER":
        dst = (await clients.get_account_by_number(dest_account_number) if dest_account_number
               else await clients.get_account(dest_account_id))
        if dst["id"] == src["id"]:
            raise AppError(422, "SAME_ACCOUNT", "Source and destination accounts must be different")
    for acc in (src, dst):
        if acc and acc["status"] != "ACTIVE":
            raise AppError(409, "ACCOUNT_INACTIVE", f"Account {acc['account_number']} is not active")

    # --- 3. PENDING record ------------------------------------------------------
    txn = Transaction(request_id=request_id, user_id=user.user_id, txn_type=txn_type, status="PENDING",
                      amount=amount, description=description,
                      source_account_id=src["id"] if src else None, dest_account_id=dst["id"] if dst else None,
                      source_account_number=src["account_number"] if src else None,
                      dest_account_number=dst["account_number"] if dst else None)
    session.add(txn)
    try:
        await session.commit()
    except IntegrityError:  # concurrent duplicate request_id
        await session.rollback()
        existing = await _get_by_request(session, request_id)
        return await _handle_existing(session, user, existing, txn_type, amount, source_account_id, dest_account_id)
    await session.refresh(txn)
    return await _complete(session, txn, src_owner=src["owner_user_id"] if src else None,
                           dst_owner=dst["owner_user_id"] if dst else None)


async def _handle_existing(session, user, txn, txn_type, amount, src, dst) -> TransactionOut:
    if txn.user_id != user.user_id:
        raise AppError(409, "IDEMPOTENCY_KEY_CONFLICT", "This requestId has already been used")
    if not _same_payload(txn, txn_type, amount, src, dst):
        raise AppError(409, "IDEMPOTENCY_KEY_REUSED", "This requestId was already used for a different request")
    if txn.status == "COMPLETED":
        return await to_out(session, txn, replayed=True)
    if txn.status == "FAILED":
        raise AppError(422, "TRANSACTION_FAILED", txn.failure_reason or "Transaction failed")
    # PENDING: resume (account-service ignores the duplicate key if it already applied it)
    src_acc = await clients.get_account(txn.source_account_id) if txn.source_account_id else None
    dst_acc = await clients.get_account(txn.dest_account_id) if txn.dest_account_id else None
    return await _complete(session, txn, src_owner=src_acc["owner_user_id"] if src_acc else None,
                           dst_owner=dst_acc["owner_user_id"] if dst_acc else None, replayed=True)


async def _complete(session: AsyncSession, txn: Transaction, src_owner: int | None, dst_owner: int | None,
                    replayed: bool = False) -> TransactionOut:
    # --- 4. atomic, idempotent balance movement ----------------------------------
    try:
        mv = await clients.apply_movement(txn.request_id, txn.txn_type, txn.amount,
                                          txn.source_account_id, txn.dest_account_id)
    except AppError as exc:
        if exc.status_code in (404, 409, 422):  # business rejection -> FAILED, never retried
            txn.status, txn.failure_reason = "FAILED", exc.message
            await session.commit()
        raise  # 5xx/timeouts leave the txn PENDING so the client can safely retry

    # --- 5. ledger + event + COMPLETED in one local transaction -------------------
    cat_out = {"WITHDRAWAL": "WITHDRAWAL", "TRANSFER": "TRANSFER_OUT"}
    cat_in = {"DEPOSIT": "DEPOSIT", "TRANSFER": "TRANSFER_IN"}
    if txn.source_account_id:
        session.add(LedgerEntry(transaction_id=txn.id, account_id=txn.source_account_id,
                                account_number=txn.source_account_number, owner_user_id=src_owner,
                                entry_type="DEBIT", category=cat_out[txn.txn_type], amount=txn.amount,
                                balance_after=Decimal(mv["source_balance_after"]),
                                counterparty_account_number=txn.dest_account_number, description=txn.description))
    if txn.dest_account_id:
        session.add(LedgerEntry(transaction_id=txn.id, account_id=txn.dest_account_id,
                                account_number=txn.dest_account_number, owner_user_id=dst_owner,
                                entry_type="CREDIT", category=cat_in[txn.txn_type], amount=txn.amount,
                                balance_after=Decimal(mv["dest_balance_after"]),
                                counterparty_account_number=txn.source_account_number, description=txn.description))
    txn.status = "COMPLETED"
    txn.completed_at = datetime.now(timezone.utc)
    event_id = uuid.uuid4().hex
    payload = {"event_id": event_id, "event_type": EVENT_KEYS[txn.txn_type],
               "occurred_at": txn.completed_at.isoformat(), "transaction_id": txn.id, "request_id": txn.request_id,
               "txn_type": txn.txn_type, "amount": str(txn.amount), "initiator_user_id": txn.user_id,
               "source_account_number": txn.source_account_number, "dest_account_number": txn.dest_account_number,
               "source_owner_user_id": src_owner, "dest_owner_user_id": dst_owner,
               "source_balance_after": mv.get("source_balance_after"), "dest_balance_after": mv.get("dest_balance_after")}
    session.add(OutboxEvent(event_id=event_id, routing_key=EVENT_KEYS[txn.txn_type],
                            payload=json.dumps(payload), correlation_id=correlation_id_var.get()))
    await session.commit()
    await session.refresh(txn)
    return await to_out(session, txn, replayed=replayed)
