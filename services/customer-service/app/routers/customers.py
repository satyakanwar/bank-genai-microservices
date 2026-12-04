from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import CurrentUser, get_current_user, require_admin, require_customer, require_internal
from app.models import Customer
from app.schemas import CustomerCreate, CustomerOut, CustomerUpdate, KycUpdate

router = APIRouter(prefix="/customers", tags=["customers"])
internal = APIRouter(prefix="/internal/customers", tags=["internal"], dependencies=[Depends(require_internal)])


async def _by_user(session: AsyncSession, user_id: int) -> Customer | None:
    return (await session.execute(select(Customer).where(Customer.user_id == user_id))).scalar_one_or_none()


@router.post("", response_model=CustomerOut, status_code=201)
async def create_profile(body: CustomerCreate, user: CurrentUser = Depends(require_customer),
                         session: AsyncSession = Depends(get_session)):
    if await _by_user(session, user.user_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Customer profile already exists")
    customer = Customer(user_id=user.user_id, **body.model_dump())
    customer.email = customer.email.lower()
    session.add(customer)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Customer profile already exists")
    await session.refresh(customer)
    return customer


@router.get("/me", response_model=CustomerOut)
async def my_profile(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    customer = await _by_user(session, user.user_id)
    if customer is None:
        raise HTTPException(404, "Customer profile not found. Please create your profile first.")
    return customer


@router.put("/me", response_model=CustomerOut)
async def update_profile(body: CustomerUpdate, user: CurrentUser = Depends(require_customer),
                         session: AsyncSession = Depends(get_session)):
    customer = await _by_user(session, user.user_id)
    if customer is None:
        raise HTTPException(404, "Customer profile not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(customer, k, v)
    await session.commit()
    await session.refresh(customer)
    return customer


@router.get("", response_model=list[CustomerOut])
async def list_customers(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session),
                         kyc_status: str | None = Query(default=None), limit: int = Query(100, le=500),
                         offset: int = Query(0, ge=0)):
    q = select(Customer).order_by(Customer.id).limit(limit).offset(offset)
    if kyc_status:
        q = q.where(Customer.kyc_status == kyc_status)
    return (await session.execute(q)).scalars().all()


@router.get("/stats")
async def customer_stats(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Customer.kyc_status, func.count()).group_by(Customer.kyc_status))).all()
    by = {k: c for k, c in rows}
    return {"total": sum(by.values()), "by_kyc_status": by}


@router.get("/{customer_id}", response_model=CustomerOut)
async def get_customer(customer_id: int, user: CurrentUser = Depends(get_current_user),
                       session: AsyncSession = Depends(get_session)):
    customer = await session.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(404, "Customer not found")
    if not user.is_admin and customer.user_id != user.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only access your own profile")
    return customer


@router.patch("/{customer_id}/kyc", response_model=CustomerOut)
async def update_kyc(customer_id: int, body: KycUpdate, _: CurrentUser = Depends(require_admin),
                     session: AsyncSession = Depends(get_session)):
    customer = await session.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(404, "Customer not found")
    customer.kyc_status, customer.kyc_remarks = body.kyc_status, body.kyc_remarks
    customer.kyc_updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(customer)
    return customer


@internal.get("/by-user/{user_id}", response_model=CustomerOut)
async def internal_by_user(user_id: int, session: AsyncSession = Depends(get_session)):
    customer = await _by_user(session, user_id)
    if customer is None:
        raise HTTPException(404, "Customer profile not found")
    return customer
