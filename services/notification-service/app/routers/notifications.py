from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import CurrentUser, get_current_user, require_admin
from app.models import FailedEvent, Notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    event_type: str
    title: str
    message: str
    channel: str
    is_read: bool
    created_at: datetime | None


@router.get("", response_model=list[NotificationOut])
async def my_notifications(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                           unread_only: bool = False, limit: int = Query(50, ge=1, le=200)):
    q = select(Notification).where(Notification.user_id == user.user_id)
    if unread_only:
        q = q.where(Notification.is_read.is_(False))
    return (await session.execute(q.order_by(desc(Notification.created_at), desc(Notification.id)).limit(limit))).scalars().all()


@router.get("/unread-count")
async def unread_count(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    n = (await session.execute(select(func.count()).select_from(Notification).where(
        Notification.user_id == user.user_id, Notification.is_read.is_(False)))).scalar_one()
    return {"unread": n}


@router.patch("/{notification_id}/read", response_model=NotificationOut)
async def mark_read(notification_id: int, user: CurrentUser = Depends(get_current_user),
                    session: AsyncSession = Depends(get_session)):
    n = await session.get(Notification, notification_id)
    if n is None or n.user_id != user.user_id:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    await session.commit()
    return n


@router.post("/read-all")
async def read_all(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    res = await session.execute(update(Notification).where(Notification.user_id == user.user_id,
                                                           Notification.is_read.is_(False)).values(is_read=True))
    await session.commit()
    return {"updated": res.rowcount}


@router.get("/admin/stats")
async def admin_stats(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Notification.event_type, func.count()).group_by(Notification.event_type))).all()
    failed = (await session.execute(select(func.count()).select_from(FailedEvent))).scalar_one()
    return {"by_event_type": {k: c for k, c in rows}, "dead_lettered": failed}
