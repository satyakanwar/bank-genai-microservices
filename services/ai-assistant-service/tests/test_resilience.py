from qdrant_client import AsyncQdrantClient

from app import deps
from app.rag.vector_store import VectorStore
from tests.conftest import auth


async def test_vector_db_down_returns_503_not_500(client, monkeypatch):
    dead = VectorStore(collection="x", client=AsyncQdrantClient(url="http://127.0.0.1:1", timeout=1))
    monkeypatch.setattr(deps, "vector_store", lambda: dead)
    r = await client.get("/ai/admin/vector-stats", headers=auth(1, "ADMIN"))
    assert r.status_code == 503 and r.json()["error"]["code"] == "VECTOR_DB_UNAVAILABLE"
