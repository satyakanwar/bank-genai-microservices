"""Shared test fixtures: isolated SQLite DB per test, ASGI client, JWT helper.

Unit/integration tests run against SQLite for speed; set TEST_DATABASE_URL to a
PostgreSQL URL to run the same tests against Postgres.
"""
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_tmp}/test.db")
os.environ["JWT_SECRET"] = "unit-test-secret-key-that-is-long-enough-123"
os.environ["INTERNAL_SERVICE_TOKEN"] = "unit-test-internal-token"
os.environ["EVENTS_ENABLED"] = "false"
os.environ.setdefault("BCRYPT_ROUNDS", "4")

import httpx  # noqa: E402
import jwt  # noqa: E402
import pytest  # noqa: E402

from app.core.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
async def _db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def make_token(user_id: int = 1, role: str = "CUSTOMER", email: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "role": role, "email": email or f"u{user_id}@test.com",
                       "jti": uuid.uuid4().hex, "iat": now, "exp": now + timedelta(minutes=10)},
                      os.environ["JWT_SECRET"], algorithm="HS256")


def auth(user_id: int = 1, role: str = "CUSTOMER") -> dict:
    return {"Authorization": f"Bearer {make_token(user_id, role)}"}


INTERNAL = {"X-Internal-Token": "unit-test-internal-token"}
