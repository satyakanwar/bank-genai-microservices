from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import CurrentUser, decode_token, get_current_user, require_admin, require_internal
from app.models import User
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut, ValidateResponse
from app.services import add_event, hash_password, is_revoked, issue_token, revoke, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
internal = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal)])


async def _create_user(session: AsyncSession, body: RegisterRequest, role: str) -> User:
    user = User(email=body.email.lower(), full_name=body.full_name,
                password_hash=hash_password(body.password), role=role)
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    await session.refresh(user)
    return user


@router.post("/register", response_model=UserOut, status_code=201)
async def register(body: RegisterRequest, session: AsyncSession = Depends(get_session)):
    """Self-registration always creates a CUSTOMER. Admins are provisioned separately."""
    return await _create_user(session, body, "CUSTOMER")


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, session: AsyncSession = Depends(get_session)):
    user = (await session.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    # Same message for unknown email and wrong password to avoid user enumeration
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is disabled")
    user.last_login_at = datetime.now(timezone.utc)
    add_event(session, "user.login", {"user_id": user.id, "email": user.email, "role": user.role})
    await session.commit()
    token, ttl = issue_token(user)
    return TokenResponse(access_token=token, expires_in=ttl, user=UserOut.model_validate(user))


@router.post("/logout", status_code=204)
async def logout(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await revoke(session, decode_token(user.token))


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    db_user = await session.get(User, user.user_id)
    if db_user is None:
        raise HTTPException(404, "User not found")
    return db_user


@router.post("/validate", response_model=ValidateResponse)
async def validate(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Used by the API gateway: signature + expiry + revocation + active-user check."""
    claims = decode_token(user.token)
    if await is_revoked(session, claims["jti"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token has been revoked")
    db_user = await session.get(User, user.user_id)
    if db_user is None or not db_user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User is not active")
    return ValidateResponse(valid=True, user_id=db_user.id, email=db_user.email, role=db_user.role, jti=claims["jti"])


# ---- Admin -----------------------------------------------------------------
@router.post("/admin/users", response_model=UserOut, status_code=201)
async def create_admin(body: RegisterRequest, _: CurrentUser = Depends(require_admin),
                       session: AsyncSession = Depends(get_session)):
    """Controlled admin provisioning: only an existing ADMIN can create another ADMIN."""
    return await _create_user(session, body, "ADMIN")


@router.get("/admin/users", response_model=list[UserOut])
async def list_users(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    return (await session.execute(select(User).order_by(User.id))).scalars().all()


@router.get("/admin/stats")
async def stats(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(User.role, func.count()).group_by(User.role))).all()
    return {"users_by_role": {r: c for r, c in rows}}


# ---- Internal (service-to-service) ----------------------------------------
@internal.get("/users/{user_id}", response_model=UserOut)
async def get_user_internal(user_id: int, session: AsyncSession = Depends(get_session)):
    db_user = await session.get(User, user_id)
    if db_user is None:
        raise HTTPException(404, "User not found")
    return db_user
