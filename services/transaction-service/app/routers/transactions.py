from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clients
from app.core.database import get_session
from app.core.security import CurrentUser, get_current_user, require_admin, require_customer, require_internal
from app.models import LedgerEntry, Transaction
from app.schemas import (DepositRequest, LedgerEntryOut, StatementOut, TransactionOut, TransferRequest,
                         WithdrawRequest)
from app.services import execute, new_request_id, to_out

router = APIRouter(tags=["transactions"])
internal = APIRouter(prefix="/internal/transactions", tags=["internal"], dependencies=[Depends(require_internal)])


@router.post("/transactions/deposit", response_model=TransactionOut, status_code=201)
async def deposit(body: DepositRequest, user: CurrentUser = Depends(require_customer),
                  session: AsyncSession = Depends(get_session)):
    return await execute(session, user, txn_type="DEPOSIT", request_id=body.request_id or new_request_id(),
                         amount=body.amount, dest_account_id=body.account_id, description=body.description)


@router.post("/transactions/withdraw", response_model=TransactionOut, status_code=201)
async def withdraw(body: WithdrawRequest, user: CurrentUser = Depends(require_customer),
                   session: AsyncSession = Depends(get_session)):
    return await execute(session, user, txn_type="WITHDRAWAL", request_id=body.request_id or new_request_id(),
                         amount=body.amount, source_account_id=body.account_id, description=body.description)


@router.post("/transactions/transfer", response_model=TransactionOut, status_code=201)
async def transfer(body: TransferRequest, user: CurrentUser = Depends(require_customer),
                   session: AsyncSession = Depends(get_session)):
    return await execute(session, user, txn_type="TRANSFER", request_id=body.request_id, amount=body.amount,
                         source_account_id=body.source_account_id, dest_account_id=body.dest_account_id,
                         dest_account_number=body.dest_account_number, description=body.description)


@router.get("/transactions", response_model=list[LedgerEntryOut])
async def history(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                  account_id: int | None = None, category: str | None = None,
                  limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    """The caller's own ledger lines across all their accounts, newest first."""
    q = select(LedgerEntry).where(LedgerEntry.owner_user_id == user.user_id)
    if account_id:
        q = q.where(LedgerEntry.account_id == account_id)
    if category:
        q = q.where(LedgerEntry.category == category)
    q = q.order_by(desc(LedgerEntry.created_at), desc(LedgerEntry.id)).limit(limit).offset(offset)
    return (await session.execute(q)).scalars().all()


@router.get("/transactions/summary")
async def summary(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                  days: int = Query(30, ge=1, le=365)):
    """Income/expense totals and a daily series for the dashboard chart (computed from the ledger)."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (await session.execute(select(LedgerEntry).where(
        LedgerEntry.owner_user_id == user.user_id, LedgerEntry.created_at >= since))).scalars().all()
    series: dict[str, dict[str, Decimal]] = defaultdict(lambda: {"credits": Decimal(0), "debits": Decimal(0)})
    income = expense = Decimal(0)
    for e in rows:
        key = e.created_at.date().isoformat()
        if e.entry_type == "CREDIT":
            income += e.amount
            series[key]["credits"] += e.amount
        else:
            expense += e.amount
            series[key]["debits"] += e.amount
    daily = [{"date": d, "credits": str(v["credits"]), "debits": str(v["debits"])} for d, v in sorted(series.items())]
    return {"days": days, "total_income": str(income), "total_expense": str(expense),
            "transaction_count": len(rows), "daily": daily}


@router.get("/transactions/admin/recent", response_model=list[TransactionOut])
async def admin_recent(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session),
                       limit: int = Query(50, le=200)):
    rows = (await session.execute(select(Transaction).order_by(desc(Transaction.id)).limit(limit))).scalars().all()
    return [TransactionOut.model_validate(t) for t in rows]


@router.get("/transactions/admin/stats")
async def admin_stats(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Transaction.txn_type, Transaction.status, func.count(),
                                         func.coalesce(func.sum(Transaction.amount), 0))
                                  .group_by(Transaction.txn_type, Transaction.status))).all()
    return {"breakdown": [{"type": t, "status": s, "count": c, "volume": str(v)} for t, s, c, v in rows]}


@router.get("/transactions/{transaction_id}", response_model=TransactionOut)
async def get_transaction(transaction_id: int, user: CurrentUser = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    txn = await session.get(Transaction, transaction_id)
    if txn is None:
        raise HTTPException(404, "Transaction not found")
    involved = (await session.execute(select(func.count()).select_from(LedgerEntry).where(
        LedgerEntry.transaction_id == txn.id, LedgerEntry.owner_user_id == user.user_id))).scalar_one()
    if not user.is_admin and txn.user_id != user.user_id and not involved:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this transaction")
    return await to_out(session, txn)


@router.get("/accounts/{account_id}/statement", response_model=StatementOut)
async def statement(account_id: int, user: CurrentUser = Depends(get_current_user),
                    session: AsyncSession = Depends(get_session),
                    from_date: date | None = Query(default=None, alias="from"),
                    to_date: date | None = Query(default=None, alias="to")):
    """Statement with optional date filter; newest first; each line carries the running balance."""
    account = await clients.get_account(account_id)
    if not user.is_admin and account["owner_user_id"] != user.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this account")
    if from_date and to_date and from_date > to_date:
        raise HTTPException(422, "'from' must be on or before 'to'")
    q = select(LedgerEntry).where(LedgerEntry.account_id == account_id)
    start = datetime.combine(from_date, time.min, tzinfo=timezone.utc) if from_date else None
    end = datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=timezone.utc) if to_date else None
    if start:
        q = q.where(LedgerEntry.created_at >= start)
    if end:
        q = q.where(LedgerEntry.created_at < end)
    entries = (await session.execute(q.order_by(desc(LedgerEntry.created_at), desc(LedgerEntry.id)))).scalars().all()

    opening = Decimal("0.00")
    if start:
        prev = (await session.execute(select(LedgerEntry).where(
            LedgerEntry.account_id == account_id, LedgerEntry.created_at < start)
            .order_by(desc(LedgerEntry.created_at), desc(LedgerEntry.id)).limit(1))).scalar_one_or_none()
        opening = prev.balance_after if prev else Decimal("0.00")
    closing = entries[0].balance_after if entries else opening
    credits = sum((e.amount for e in entries if e.entry_type == "CREDIT"), Decimal("0.00"))
    debits = sum((e.amount for e in entries if e.entry_type == "DEBIT"), Decimal("0.00"))
    return StatementOut(account_id=account_id, account_number=account["account_number"], from_date=from_date,
                        to_date=to_date, opening_balance=opening, closing_balance=closing,
                        total_credits=credits, total_debits=debits,
                        entries=[LedgerEntryOut.model_validate(e) for e in entries])


# ---- Internal: used by ai-assistant-service's get_recent_transactions tool -----------
@internal.get("/recent", response_model=list[LedgerEntryOut])
async def internal_recent(user_id: int, account_id: int, limit: int = Query(3, ge=1, le=20),
                          session: AsyncSession = Depends(get_session)):
    """Returns entries only if they belong to user_id (scoped data access)."""
    q = (select(LedgerEntry).where(LedgerEntry.owner_user_id == user_id, LedgerEntry.account_id == account_id)
         .order_by(desc(LedgerEntry.created_at), desc(LedgerEntry.id)).limit(limit))
    return (await session.execute(q)).scalars().all()
