from tests.conftest import INTERNAL, auth

PROFILE = {"full_name": "Asha Rao", "email": "asha@example.com", "phone": "9876543210",
           "date_of_birth": "1995-04-12", "address_line": "12 MG Road", "city": "Bengaluru",
           "postal_code": "560001"}


async def test_create_and_view_own_profile(client):
    r = await client.post("/customers", json=PROFILE, headers=auth(1))
    assert r.status_code == 201 and r.json()["kyc_status"] == "PENDING"
    me = await client.get("/customers/me", headers=auth(1))
    assert me.status_code == 200 and me.json()["user_id"] == 1


async def test_duplicate_profile_conflict(client):
    await client.post("/customers", json=PROFILE, headers=auth(1))
    assert (await client.post("/customers", json=PROFILE, headers=auth(1))).status_code == 409


async def test_validation_rejects_bad_phone_and_minor(client):
    assert (await client.post("/customers", json={**PROFILE, "phone": "12345"}, headers=auth(1))).status_code == 422
    assert (await client.post("/customers", json={**PROFILE, "date_of_birth": "2015-01-01"}, headers=auth(1))).status_code == 422


async def test_cross_customer_access_denied(client):
    a = (await client.post("/customers", json=PROFILE, headers=auth(1))).json()
    r = await client.get(f"/customers/{a['id']}", headers=auth(2))
    assert r.status_code == 403
    assert (await client.get(f"/customers/{a['id']}", headers=auth(99, "ADMIN"))).status_code == 200


async def test_update_profile(client):
    await client.post("/customers", json=PROFILE, headers=auth(1))
    r = await client.put("/customers/me", json={"city": "Mysuru"}, headers=auth(1))
    assert r.status_code == 200 and r.json()["city"] == "Mysuru"


async def test_admin_kyc_update_and_customer_cannot(client):
    c = (await client.post("/customers", json=PROFILE, headers=auth(1))).json()
    assert (await client.patch(f"/customers/{c['id']}/kyc", json={"kyc_status": "VERIFIED"}, headers=auth(1))).status_code == 403
    r = await client.patch(f"/customers/{c['id']}/kyc", json={"kyc_status": "VERIFIED"}, headers=auth(9, "ADMIN"))
    assert r.status_code == 200 and r.json()["kyc_status"] == "VERIFIED"


async def test_unauthenticated_401(client):
    assert (await client.get("/customers/me")).status_code == 401


async def test_internal_lookup_requires_internal_token(client):
    await client.post("/customers", json=PROFILE, headers=auth(1))
    assert (await client.get("/internal/customers/by-user/1")).status_code == 403
    assert (await client.get("/internal/customers/by-user/1", headers=INTERNAL)).status_code == 200
