from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import OutboxEvent, User
from tests.conftest import auth

USER = {"email": "asha@example.com", "password": "Secret123", "full_name": "Asha Rao"}


async def test_register_success_and_password_is_hashed(client):
    r = await client.post("/auth/register", json=USER)
    assert r.status_code == 201
    assert r.json()["role"] == "CUSTOMER"
    async with SessionLocal() as s:
        u = (await s.execute(select(User))).scalar_one()
        assert u.password_hash != USER["password"] and u.password_hash.startswith("$2")


async def test_register_duplicate_email_conflict(client):
    await client.post("/auth/register", json=USER)
    r = await client.post("/auth/register", json=USER)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CONFLICT"


async def test_register_weak_password_rejected(client):
    r = await client.post("/auth/register", json={**USER, "password": "abcdefgh"})
    assert r.status_code == 422


async def test_login_success_returns_jwt_and_queues_login_event(client):
    await client.post("/auth/register", json=USER)
    r = await client.post("/auth/login", json={"email": USER["email"], "password": USER["password"]})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"].count(".") == 2
    async with SessionLocal() as s:
        ev = (await s.execute(select(OutboxEvent))).scalar_one()
        assert ev.routing_key == "user.login"


async def test_login_invalid_password(client):
    await client.post("/auth/register", json=USER)
    r = await client.post("/auth/login", json={"email": USER["email"], "password": "Wrong1234"})
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Invalid email or password"


async def test_protected_endpoint_401_without_token_200_with_token(client):
    assert (await client.get("/auth/me")).status_code == 401
    await client.post("/auth/register", json=USER)
    tok = (await client.post("/auth/login", json={"email": USER["email"], "password": USER["password"]})).json()["access_token"]
    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200 and r.json()["email"] == USER["email"]


async def test_invalid_jwt_rejected(client):
    r = await client.get("/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401


async def test_validate_and_logout_revokes_token(client):
    await client.post("/auth/register", json=USER)
    tok = (await client.post("/auth/login", json={"email": USER["email"], "password": USER["password"]})).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert (await client.post("/auth/validate", headers=h)).status_code == 200
    assert (await client.post("/auth/logout", headers=h)).status_code == 204
    r = await client.post("/auth/validate", headers=h)
    assert r.status_code == 401 and "revoked" in r.json()["error"]["message"]


async def test_admin_endpoints_require_admin(client):
    assert (await client.get("/auth/admin/users", headers=auth(1, "CUSTOMER"))).status_code == 403
    assert (await client.get("/auth/admin/users", headers=auth(1, "ADMIN"))).status_code == 200


async def test_customer_cannot_create_admin(client):
    r = await client.post("/auth/admin/users", json=USER, headers=auth(1, "CUSTOMER"))
    assert r.status_code == 403


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["service"] == "auth-service"
