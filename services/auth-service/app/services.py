"""Auth business logic: password hashing, token issue, revocation, admin seeding."""
from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import correlation_id_var
from app.core.security import JWT_ALGORITHM
from app.models import OutboxEvent, RevokedToken, User

logger = logging.getLogger("auth")


def token_ttl_minutes() -> int:
    return int(os.getenv("JWT_EXPIRES_MINUTES", "60"))


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=int(os.getenv("BCRYPT_ROUNDS", "12")))).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def issue_token(user: User) -> tuple[str, int]:
    ttl = token_ttl_minutes() * 60
    now = datetime.now(timezone.utc)
    claims = {"sub": str(user.id), "email": user.email, "role": user.role, "name": user.full_name,
              "jti": uuid.uuid4().hex, "iat": now, "exp": now + timedelta(seconds=ttl), "iss": "auth-service"}
    return jwt.encode(claims, os.environ["JWT_SECRET"], algorithm=JWT_ALGORITHM), ttl


async def is_revoked(session: AsyncSession, jti: str) -> bool:
    return (await session.get(RevokedToken, jti)) is not None


async def revoke(session: AsyncSession, claims: dict) -> None:
    if await is_revoked(session, claims["jti"]):
        return
    session.add(RevokedToken(jti=claims["jti"], user_id=int(claims["sub"]),
                             expires_at=datetime.fromtimestamp(claims["exp"], tz=timezone.utc)))
    await session.commit()


def add_event(session: AsyncSession, routing_key: str, payload: dict) -> None:
    event_id = uuid.uuid4().hex
    payload = {"event_id": event_id, "event_type": routing_key,
               "occurred_at": datetime.now(timezone.utc).isoformat(), **payload}
    session.add(OutboxEvent(event_id=event_id, routing_key=routing_key, payload=json.dumps(payload),
                            correlation_id=correlation_id_var.get()))


async def seed_admin(session_factory) -> None:
    """Controlled admin provisioning: the first ADMIN comes from environment variables."""
    email, password = os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
    if not email or not password:
        logger.warning("ADMIN_EMAIL/ADMIN_PASSWORD not set; no admin seeded")
        return
    async with session_factory() as session:
        existing = (await session.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
        if existing:
            return
        session.add(User(email=email.lower(), full_name=os.getenv("ADMIN_NAME", "Bank Administrator"),
                         password_hash=hash_password(password), role="ADMIN"))
        await session.commit()
        logger.info("admin user seeded")
