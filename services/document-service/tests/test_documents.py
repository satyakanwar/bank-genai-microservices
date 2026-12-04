"""Document-service tests. Azure Blob is replaced by an in-memory fake with the same
interface for unit tests; tests/test_blob_integration.py exercises real Azure."""
import pytest

from app import blob_store as blob_module
from app.blob_store import BlobStore
from app.core.errors import AppError
from app.routers import documents
from tests.conftest import INTERNAL, auth

ADMIN = auth(9, "ADMIN")


class FakeBlob:
    container = "bank-policies"
    configured = True

    def __init__(self):
        self.blobs = {}

    async def upload(self, name, data, content_type, metadata):
        self.blobs[name] = (data, metadata)
        return f"https://fake.blob/{self.container}/{name}"

    async def delete(self, name):
        return self.blobs.pop(name, None) is not None

    async def list(self):
        return [{"name": n, "size": len(d)} for n, (d, _) in self.blobs.items()]


@pytest.fixture(autouse=True)
def fake_blob(monkeypatch):
    fb = FakeBlob()
    monkeypatch.setattr(documents, "blob_store", fb)
    calls = []

    async def fake_trigger(names):
        calls.append(names)

    async def fake_call(*a, **k):
        calls.append(("call", a[1]))
    monkeypatch.setattr(documents, "trigger_ingestion", fake_trigger)
    monkeypatch.setattr(documents, "call_service", fake_call)
    fb.calls = calls
    return fb


def _file(name="Savings Terms.txt", data=b"Minimum balance is INR 5,000.", ctype="text/plain"):
    return {"file": (name, data, ctype)}


async def test_admin_upload_creates_blob_and_triggers_ingestion(client, fake_blob):
    r = await client.post("/documents", files=_file(), headers=ADMIN)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["action"] == "CREATED" and body["document"]["name"] == "savings-terms.txt"
    assert body["document"]["ingestion_status"] == "QUEUED"
    assert "savings-terms.txt" in fake_blob.blobs and fake_blob.calls == [["savings-terms.txt"]]


async def test_customer_cannot_upload(client):
    assert (await client.post("/documents", files=_file(), headers=auth(1))).status_code == 403
    assert (await client.get("/documents", headers=auth(1))).status_code == 403


async def test_reupload_same_content_unchanged_changed_content_new_version(client, fake_blob):
    await client.post("/documents", files=_file(), headers=ADMIN)
    r = await client.post("/documents", files=_file(), headers=ADMIN)
    assert r.json()["action"] == "UNCHANGED" and r.json()["document"]["version"] == 1
    r = await client.post("/documents", files=_file(data=b"Minimum balance is INR 10,000."), headers=ADMIN)
    assert r.json()["action"] == "UPDATED" and r.json()["document"]["version"] == 2


@pytest.mark.parametrize("name,data,ctype,code", [
    ("malware.exe", b"MZ..", "application/octet-stream", 415),
    ("fake.pdf", b"not a pdf", "application/pdf", 415),
    ("fake.docx", b"hello", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 415),
    ("mismatch.pdf", b"%PDF-1.4", "image/png", 415),
    ("empty.txt", b"", "text/plain", 422),
    ("latin.txt", "caf\xe9".encode("latin-1"), "text/plain", 415),
])
async def test_validation(client, name, data, ctype, code):
    r = await client.post("/documents", files=_file(name, data, ctype), headers=ADMIN)
    assert r.status_code == code, r.text


async def test_size_limit(client, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "0.0001")
    r = await client.post("/documents", files=_file(data=b"x" * 500), headers=ADMIN)
    assert r.status_code == 413


async def test_list_get_delete(client, fake_blob):
    await client.post("/documents", files=_file(), headers=ADMIN)
    assert len((await client.get("/documents", headers=ADMIN)).json()) == 1
    assert (await client.get("/documents/savings-terms.txt", headers=ADMIN)).status_code == 200
    assert (await client.delete("/documents/savings-terms.txt", headers=ADMIN)).status_code == 204
    assert "savings-terms.txt" not in fake_blob.blobs
    assert (await client.get("/documents", headers=ADMIN)).json() == []
    assert (await client.delete("/documents/savings-terms.txt", headers=ADMIN)).status_code == 404


async def test_internal_ingestion_status_update(client):
    await client.post("/documents", files=_file(), headers=ADMIN)
    r = await client.patch("/internal/documents/savings-terms.txt/ingestion",
                           json={"ingestion_status": "INGESTED", "chunk_count": 7}, headers=INTERNAL)
    assert r.status_code == 200 and r.json()["chunk_count"] == 7 and r.json()["last_ingested_at"]


async def test_not_configured_azure_gives_clear_setup_error():
    store = BlobStore(connection_string="", container="bank-policies")
    with pytest.raises(AppError) as exc:
        await store.upload("a.txt", b"x", "text/plain", {})
    assert exc.value.status_code == 503 and exc.value.code == "AZURE_STORAGE_NOT_CONFIGURED"
    assert blob_module.BlobStore(connection_string="<set-locally-never-commit>").configured is False
