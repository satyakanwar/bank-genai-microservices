"""Qdrant vector store wrapper (cosine similarity, payload metadata, upserts)."""
from __future__ import annotations

import logging

from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qm

from app.config import settings

logger = logging.getLogger("qdrant")


class VectorStore:
    def __init__(self, url: str | None = None, collection: str | None = None, client: AsyncQdrantClient | None = None):
        self.collection = collection or settings.qdrant_collection
        self.client = client or AsyncQdrantClient(url=url or settings.qdrant_url, timeout=30)

    async def ensure_collection(self, dim: int) -> None:
        if not await self.client.collection_exists(self.collection):
            await self.client.create_collection(
                self.collection, vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE))
            for field_name in ("document_name", "content_hash", "page_number"):
                schema = qm.PayloadSchemaType.INTEGER if field_name == "page_number" else qm.PayloadSchemaType.KEYWORD
                await self.client.create_payload_index(self.collection, field_name, field_schema=schema)
            logger.info("qdrant collection created", extra={"extra_fields": {"collection": self.collection, "dim": dim}})

    async def upsert(self, points: list[qm.PointStruct]) -> None:
        if points:
            await self.client.upsert(self.collection, points=points, wait=True)

    async def delete_document(self, document_name: str, keep_hash: str | None = None) -> None:
        """Delete a document's vectors; with keep_hash, delete only OUTDATED versions."""
        if not await self.client.collection_exists(self.collection):
            return
        must = [qm.FieldCondition(key="document_name", match=qm.MatchValue(value=document_name))]
        must_not = [qm.FieldCondition(key="content_hash", match=qm.MatchValue(value=keep_hash))] if keep_hash else []
        await self.client.delete(self.collection, points_selector=qm.FilterSelector(
            filter=qm.Filter(must=must, must_not=must_not)), wait=True)

    async def count(self, document_name: str | None = None) -> int:
        if not await self.client.collection_exists(self.collection):
            return 0
        flt = qm.Filter(must=[qm.FieldCondition(key="document_name", match=qm.MatchValue(value=document_name))]) \
            if document_name else None
        return (await self.client.count(self.collection, count_filter=flt, exact=True)).count

    async def search(self, vector: list[float], top_k: int, threshold: float | None = None) -> list[dict]:
        if not await self.client.collection_exists(self.collection):
            return []
        res = await self.client.query_points(self.collection, query=vector, limit=top_k, with_payload=True,
                                             score_threshold=threshold)
        return [{**(p.payload or {}), "score": float(p.score), "point_id": str(p.id)} for p in res.points]

    async def stats(self) -> dict:
        if not await self.client.collection_exists(self.collection):
            return {"collection": self.collection, "exists": False, "points": 0, "documents": {}}
        info = await self.client.get_collection(self.collection)
        docs: dict[str, int] = {}
        offset = None
        while True:
            pts, offset = await self.client.scroll(self.collection, limit=256, offset=offset, with_payload=["document_name"])
            for p in pts:
                name = (p.payload or {}).get("document_name", "?")
                docs[name] = docs.get(name, 0) + 1
            if offset is None:
                break
        vec = info.config.params.vectors
        return {"collection": self.collection, "exists": True, "points": sum(docs.values()),
                "vector_size": getattr(vec, "size", None), "distance": str(getattr(vec, "distance", "")),
                "status": str(info.status), "documents": docs}

    async def healthy(self) -> bool:
        try:
            await self.client.get_collections()
            return True
        except Exception:
            return False
