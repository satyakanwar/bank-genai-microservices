from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import CurrentUser, get_current_user, require_admin, require_customer, require_internal
from app.models import Account
from app.schemas import AccountCreate, AccountOut, BalanceOut, MovementOut, MovementRequest
from app.services import apply_movement, fetch_customer_profile, generate_account_number

router = APIRouter(prefix="/accounts", tags=["accounts"])
internal = APIRouter(prefix="/internal/accounts", tags=["internal"], dependencies=[Depends(require_internal)])


async def _owned_account(session: AsyncSession, account_id: int, user: CurrentUser) -> Account:
    account = await session.get(Account, account_id)
    if account is None:
        raise HTTPException(404, "Account not found")
    if not user.is_admin and account.owner_user_id != user.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this account")
    return account


@router.post("", response_model=AccountOut, status_code=201)
async def open_account(body: AccountCreate, user: CurrentUser = Depends(require_customer),
                       session: AsyncSession = Depends(get_session)):
    profile = await fetch_customer_profile(user.user_id)
    for _ in range(5):  # retry on the (very unlikely) account-number collision
        account = Account(account_number=generate_account_number(body.account_type), owner_user_id=user.user_id,
                          customer_id=profile["id"], account_type=body.account_type)
        session.add(account)
        try:
            await session.commit()
            await session.refresh(account)
            return account
        except IntegrityError:
            await session.rollback()
    raise HTTPException(500, "Could not generate a unique account number")


@router.get("", response_model=list[AccountOut])
async def my_accounts(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    q = select(Account).where(Account.owner_user_id == user.user_id).order_by(Account.id)
    return (await session.execute(q)).scalars().all()


@router.get("/admin/all", response_model=list[AccountOut])
async def all_accounts(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    return (await session.execute(select(Account).order_by(Account.id))).scalars().all()


@router.get("/admin/stats")
async def account_stats(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(
        select(Account.account_type, func.count(), func.coalesce(func.sum(Account.balance), 0))
        .group_by(Account.account_type))).all()
    return {"by_type": {t: {"count": c, "total_balance": str(b)} for t, c, b in rows}}


@router.get("/{account_id}", response_model=AccountOut)
async def get_account(account_id: int, user: CurrentUser = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    return await _owned_account(session, account_id, user)


@router.get("/{account_id}/balance", response_model=BalanceOut)
async def get_balance(account_id: int, user: CurrentUser = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    a = await _owned_account(session, account_id, user)
    return BalanceOut(account_id=a.id, account_number=a.account_number, balance=a.balance, currency=a.currency)


# ---- Internal (used by transaction-service and ai-assistant-service) ---------------
@internal.get("/{account_id}", response_model=AccountOut)
async def internal_get(account_id: int, session: AsyncSession = Depends(get_session)):
    account = await session.get(Account, account_id)
    if account is None:
        raise HTTPException(404, "Account not found")
    return account


@internal.get("/by-number/{account_number}", response_model=AccountOut)
async def internal_by_number(account_number: str, session: AsyncSession = Depends(get_session)):
    account = (await session.execute(select(Account).where(Account.account_number == account_number))).scalar_one_or_none()
    if account is None:
        raise HTTPException(404, "Account not found")
    return account


@internal.get("/by-owner/{user_id}", response_model=list[AccountOut])
async def internal_by_owner(user_id: int, session: AsyncSession = Depends(get_session)):
    return (await session.execute(select(Account).where(Account.owner_user_id == user_id))).scalars().all()


@internal.post("/movements", response_model=MovementOut)
async def internal_movement(body: MovementRequest, session: AsyncSession = Depends(get_session)):
    return await apply_movement(session, body)
