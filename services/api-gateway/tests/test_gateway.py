import os

os.environ.setdefault("JWT_SECRET", "x" * 40)

import httpx  # noqa: E402
import pytest  # noqa: E402

from app import auth, main  # noqa: E402
from app.config import required_role, settings  # noqa: E402
from app.ratelimit import SlidingWindowLimiter  # noqa: E402


class Recorder:
    def __init__(self):
        self.requests = []

    def handler(self, request: httpx.Request):
        self.requests.append(request)
        return httpx.Response(200, json={"ok": True, "path": request.url.path})


@pytest.fixture
def upstream(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(main, "_client", httpx.AsyncClient(transport=httpx.MockTransport(rec.handler)))
    monkeypatch.setattr(main, "limiter", SlidingWindowLimiter(1000))

    async def fake_validate(token):
        if token == "customer":
            return {"user_id": 1, "role": "CUSTOMER", "email": "c@x.com"}
        if token == "admin":
            return {"user_id": 9, "role": "ADMIN", "email": "a@x.com"}
        from app.core.errors import AppError
        raise AppError(401, "UNAUTHORIZED", "Invalid token")
    monkeypatch.setattr(auth, "validate_token", fake_validate)
    return rec


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://gw") as c:
        yield c


def test_routing_table():
    assert settings.route("/accounts/5/statement")[0] == "transaction-service"
    assert settings.route("/accounts/5")[0] == "account-service"
    assert settings.route("/ai/chat")[0] == "ai-assistant-service"
    assert settings.route("/unknown") is None


def test_role_rules():
    assert required_role("POST", "/documents") == "ADMIN"
    assert required_role("POST", "/ai/ingest") == "ADMIN"
    assert required_role("GET", "/customers") == "ADMIN"
    assert required_role("GET", "/customers/me") is None
    assert required_role("POST", "/transactions/transfer") == "CUSTOMER"


async def test_public_routes_need_no_token(client, upstream):
    r = await client.post("/auth/login", json={})
    assert r.status_code == 200 and upstream.requests[0].url.path == "/auth/login"


async def test_protected_route_401_without_token(client, upstream):
    r = await client.get("/accounts")
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"
    assert upstream.requests == []


async def test_invalid_token_401(client, upstream):
    assert (await client.get("/accounts", headers={"Authorization": "Bearer nope"})).status_code == 401


async def test_valid_token_forwards_with_correlation_and_identity(client, upstream):
    r = await client.get("/accounts", headers={"Authorization": "Bearer customer", "X-Correlation-ID": "cid-123"})
    assert r.status_code == 200 and r.headers["X-Correlation-ID"] == "cid-123"
    fwd = upstream.requests[0]
    assert fwd.headers["X-Correlation-ID"] == "cid-123" and fwd.headers["X-User-Id"] == "1"


async def test_rbac_customer_cannot_reach_admin_routes(client, upstream):
    h = {"Authorization": "Bearer customer"}
    assert (await client.post("/documents", headers=h)).status_code == 403
    assert (await client.post("/ai/ingest", headers=h)).status_code == 403
    assert (await client.post("/documents", headers={"Authorization": "Bearer admin"})).status_code == 200


async def test_internal_routes_not_exposed(client, upstream):
    r = await client.get("/accounts/internal/accounts/1", headers={"Authorization": "Bearer admin"})
    assert r.status_code == 404
    assert (await client.get("/internal/accounts/1")).status_code == 404


async def test_spoofed_internal_token_header_stripped(client, upstream):
    await client.get("/accounts", headers={"Authorization": "Bearer customer", "X-Internal-Token": "evil"})
    assert "x-internal-token" not in upstream.requests[0].headers


async def test_rate_limit_429(client, upstream, monkeypatch):
    monkeypatch.setattr(main, "limiter", SlidingWindowLimiter(2))
    h = {"Authorization": "Bearer customer"}
    codes = [(await client.get("/accounts", headers=h)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_upstream_down_returns_503(client, monkeypatch):
    def boom(request):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(main, "_client", httpx.AsyncClient(transport=httpx.MockTransport(boom)))
    r = await client.post("/auth/login", json={})
    assert r.status_code == 503 and r.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


async def test_gateway_health(client):
    assert (await client.get("/health")).status_code == 200
