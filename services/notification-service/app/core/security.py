"""JWT verification and identity dependencies shared by downstream services.

Defense in depth: the gateway validates tokens (including revocation) but every
service verifies the JWT signature again, so a request that bypasses the gateway
on the internal network is still rejected.
"""
from __future__ import annotations

import hmac
import os
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

JWT_ALGORITHM = "HS256"
bearer = HTTPBearer(auto_error=False)


def _jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET is not configured")
    return secret


@dataclass(frozen=True)
class CurrentUser:
    user_id: int
    email: str
    role: str
    token: str

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, _jwt_secret(), algorithms=[JWT_ALGORITHM],
                          options={"require": ["sub", "exp", "role", "jti"]})
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")


async def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> CurrentUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    claims = decode_token(creds.credentials)
    return CurrentUser(user_id=int(claims["sub"]), email=claims.get("email", ""),
                       role=claims["role"], token=creds.credentials)


async def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator role required")
    return user


async def require_customer(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role != "CUSTOMER":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Customer role required")
    return user


async def require_internal(x_internal_token: str | None = Header(default=None)) -> None:
    """Service-to-service authentication using a shared internal token."""
    expected = os.getenv("INTERNAL_SERVICE_TOKEN")
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "INTERNAL_SERVICE_TOKEN not configured")
    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Internal access only")
